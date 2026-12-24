"""Vigia páginas de franquia e de apresentação das empresas e guarda o trecho de antes e o de depois.

A primeira leitura é só a base de comparação e não gera aviso. As regras estão em
docs/metodologia.md.
"""

import hashlib
import json
import logging
import re
import time
from datetime import date
from difflib import SequenceMatcher

import psycopg
from bs4 import BeautifulSoup, NavigableString
from psycopg.types.json import Jsonb

from src.coletores import ErroColeta, Item, baixar, normalizar_texto, ocultar_cpf

logger = logging.getLogger("uvicorn.error")

TIPOS = {"franquia": "franquia", "apresentacao": "apresentação"}

# Partes que se repetem no site inteiro ou que não são texto da empresa.
FORA_DO_TEXTO = ("script", "style", "svg", "template", "iframe", "noscript", "head", "header", "nav",
                 "footer", "form", "select", "button")
# Avisos de cookies, janelas de conversa e depoimentos, que trazem nomes de pessoas.
SEM_INTERESSE = re.compile(
    r"cookie|consent|lgpd|whatsapp|joinchat|chat-?box|breadcrumb|testimonial|depoiment|\bmenu\b"
    r"|related-posts|blog-post|sr-only|screen-reader", re.I)
BLOCOS = ("address article aside blockquote br dd div dl dt fieldset figcaption figure h1 h2 h3 h4 h5"
          " h6 hr li main ol p section summary table td th tr ul").split()
# Contadores, avisos e assinaturas que mudam sozinhos ou não dizem nada sobre a empresa.
RUIDO = re.compile(
    r"\bcookies\b|direitos reservados|all rights reserved|online agora|atendimento online"
    r"|^ir para o conteúdo$|última hora|^\d+ cadastros?$", re.I)
# Quem assina um depoimento: a linha de cima traz o nome da pessoa.
ASSINATURA = re.compile(r"^(?:multi)?franquead[oa]s?\s*[·|–-]", re.I)
CONTATO = re.compile(r"[\w.+-]+@[\w-]+\.\w|\[email|\(?\b\d{2}\)?\s?9?\d{4}[-\s]\d{4}\b|\bCEP\b")
DATA = re.compile(
    r"\b\d{1,2}/\d{1,2}/\d{2,4}\b|\b\d{1,2}º? de [a-zç]+ de \d{4}\b|(?:©|copyright)\s*\d{4}"
    r"|\b(?:january|february|march|april|may|june|july|august|september|october|november|december)"
    r" \d{1,2}, \d{4}\b", re.I)
VALOR = re.compile(
    r"\$|€|\d\s*%|\d[\d.,]*\s*(?:k|mil|milhão|milhões|million|meses|months|m²|unidades|lojas|franquias)\b",
    re.I)

PALAVRAS_DE_UM_TRECHO = 3
PALAVRAS_DE_UMA_PAGINA = 40
MINIMO_DA_LEITURA_ANTERIOR = 0.25
TEXTO_CURTO = 60
MAXIMO_NO_EVENTO = 8
TAMANHO_DO_TRECHO = 600
ESPERA_DA_CONFERENCIA = 5


# --- Leitura ----------------------------------------------------------------

def ler_linhas(dados: bytes) -> list[str]:
    """O texto da página, um bloco por linha, sem menu, rodapé, avisos, contatos nem repetições."""
    sopa = BeautifulSoup(dados, "html.parser")
    for inutil in sopa(FORA_DO_TEXTO):
        # Alguns sites põem o título e a chamada principal dentro de 'header'.
        if inutil.name != "header" or not inutil.find("h1"):
            inutil.decompose()
    for no in sopa.find_all(True):
        if no.attrs and SEM_INTERESSE.search(" ".join([*no.get("class", []), no.get("id") or ""])) \
                and no.name not in ("html", "body", "main"):
            no.decompose()
    for ligacao in sopa.find_all("a"):
        # Link com frase inteira faz parte do texto; os outros são botões, menus e chamadas.
        if not _dentro_de_frase(ligacao):
            ligacao.decompose()
    for no in sopa.find_all(BLOCOS):
        no.insert_before("\n")
        no.insert_after("\n")
    lidas: list[str] = []
    for linha in sopa.get_text().split("\n"):
        linha = " ".join(linha.replace("\u200b", "").replace("\x00", "").split())
        if ASSINATURA.search(linha):
            lidas = lidas[:-1]
        elif _chave(linha) and not CONTATO.search(linha) and not RUIDO.search(linha):
            lidas.append(ocultar_cpf(linha))
    return list({_chave(linha): linha for linha in reversed(lidas)}.values())[::-1]


def _dentro_de_frase(ligacao) -> bool:
    no = ligacao
    while no.parent and no.parent.name in ("b", "em", "i", "span", "strong", "u"):
        no = no.parent
    return any(isinstance(vizinho, NavigableString) and vizinho.strip()
               for vizinho in (no.previous_sibling, no.next_sibling))


def _chave(linha: str) -> str:
    """O que identifica a linha. Data, caixa, acento e pontuação não contam como mudança."""
    # "+" e "%" mudam o sentido de um número, e a normalização os apagaria.
    linha = DATA.sub(" ", linha).replace("%", " por cento ").replace("+", " mais ")
    return normalizar_texto(linha).strip()


def _conta_palavras(linhas: list[str]) -> int:
    return sum(len(linha.split()) for linha in linhas)


# --- Comparação -------------------------------------------------------------

def comparar(antes: list[str], depois: list[str]) -> list[dict]:
    """Trechos que mudaram: [{antes, depois, perto}]. Mudar de lugar na página não é mudança."""
    velhas, novas = {_chave(x) for x in antes}, {_chave(x) for x in depois}
    sairam = [i for i, x in enumerate(antes) if _chave(x) not in novas and _tem_sentido(x)]
    entraram = [i for i, x in enumerate(depois) if _chave(x) not in velhas and _tem_sentido(x)]
    trechos = []
    for i in sairam:
        par = max(entraram, key=lambda j: _parecidas(antes[i], depois[j]), default=None)
        if par is not None and _parecidas(antes[i], depois[par]) >= 0.5:
            entraram.remove(par)
            trechos.append(_trecho(antes[i], depois[par], depois, par))
        else:
            trechos.append(_trecho(antes[i], None, antes, i))
    trechos += [_trecho(None, depois[j], depois, j) for j in entraram]
    # Valores primeiro: são o que mais interessa a quem lê.
    return sorted(trechos, key=lambda t: not mudou_valor(t))


def _tem_sentido(linha: str) -> bool:
    return len(linha.split()) >= PALAVRAS_DE_UM_TRECHO or any(c.isdigit() for c in linha)


def _parecidas(a: str, b: str) -> float:
    """De 0 a 1. Trocar só os números não torna a frase outra: "R$ 300-500k" e "R$ 350-600k"."""
    a, b = _chave(a), _chave(b)
    iguais = SequenceMatcher(None, a.split(), b.split()).ratio()
    sem_numeros = SequenceMatcher(None, *(re.sub(r"\d+", "0", x).split() for x in (a, b))).ratio()
    return 0.7 * sem_numeros + 0.3 * iguais


def _trecho(antes: str | None, depois: str | None, linhas: list[str], posicao: int) -> dict:
    # "R$ 100 mil" sozinho não diz nada: os vizinhos na página explicam do que se trata.
    curto = len((depois or antes).split()) < 6
    perto = " / ".join(linhas[max(0, posicao - 1):posicao] + linhas[posicao + 1:posicao + 2])
    cortar = lambda x: x and x[:TAMANHO_DO_TRECHO]  # noqa: E731
    return {"antes": cortar(antes), "depois": cortar(depois), "perto": cortar(perto) if curto else None}


def mudou_valor(trecho: dict) -> bool:
    antes, depois = trecho["antes"], trecho["depois"]
    if antes and depois:
        return (_tem_valor(antes) or _tem_valor(depois)) and (
            re.findall(r"\d+", antes) != re.findall(r"\d+", depois))
    return _tem_valor(antes or depois)


def _tem_valor(linha: str) -> bool:
    # Um número quase sozinho, como "+170", é destaque da página. Um ano sozinho é só uma data.
    destaque = len(linha.split()) <= 5 and re.search(r"\d", re.sub(r"\b(?:19|20)\d\d\b", "", linha))
    return bool(VALOR.search(linha) or destaque)


def _estabilizar(primeira: list[str], segunda: list[str], anterior: list[str]) -> list[str]:
    """Junta duas leituras seguidas. O que só aparece em uma delas é conteúdo sorteado."""
    vistas_agora = {_chave(x) for x in primeira} & {_chave(x) for x in segunda}
    alguma_vez = {_chave(x) for x in primeira} | {_chave(x) for x in segunda}
    antigas = {_chave(x) for x in anterior}
    estaveis = [x for x in segunda if _chave(x) in vistas_agora or _chave(x) in antigas]
    sorteadas = [x for x in anterior if _chave(x) in alguma_vez and _chave(x) not in
                 {_chave(e) for e in estaveis}]
    return estaveis + sorteadas


# --- Gravação ---------------------------------------------------------------

def coletar_paginas(conexao: psycopg.Connection, fonte: dict) -> tuple[int, list[Item]]:
    empresa_id = conexao.execute(
        "SELECT id FROM concorrentes WHERE nome = %s", (fonte["concorrente"],)
    ).fetchone()[0]
    lidas, itens = 0, []
    for tipo, url in fonte["paginas"].items():
        try:
            item = _acompanhar(conexao, empresa_id, fonte["concorrente"], tipo, url)
        except ErroColeta as erro:
            # Página fora do ar ou vazia não é mudança: a base de comparação continua a mesma.
            logger.warning("Página de %s da %s: %s", tipo, fonte["concorrente"], erro)
            fonte["avisos"].append(f"Página de {TIPOS[tipo]} não foi lida: {erro}")
            continue
        lidas += 1
        itens += [item] if item else []
    if not lidas:
        raise ErroColeta("; ".join(fonte["avisos"]) or "Nenhuma página pôde ser lida.")
    return lidas, itens


def _ler(url: str, minimo: float) -> list[str]:
    linhas = ler_linhas(baixar(url))
    if _conta_palavras(linhas) < minimo:
        raise ErroColeta("a página veio vazia ou incompleta.")
    return linhas


def _acompanhar(
    conexao: psycopg.Connection, empresa_id: int, empresa: str, tipo: str, url: str
) -> Item | None:
    guardada = conexao.execute(
        "SELECT id, linhas, lida_em FROM paginas WHERE empresa_id = %s AND tipo = %s AND url = %s",
        (empresa_id, tipo, url),
    ).fetchone()
    if guardada is None:
        conexao.execute(
            "INSERT INTO paginas (empresa_id, tipo, url, linhas) VALUES (%s, %s, %s, %s)",
            (empresa_id, tipo, url, _ler(url, PALAVRAS_DE_UMA_PAGINA)),
        )
        return None

    pagina_id, anterior, lida_antes = guardada
    minimo = max(PALAVRAS_DE_UMA_PAGINA, _conta_palavras(anterior) * MINIMO_DA_LEITURA_ANTERIOR)
    linhas = _ler(url, minimo)
    trechos = comparar(anterior, linhas)
    if trechos:
        time.sleep(ESPERA_DA_CONFERENCIA)
        linhas = _estabilizar(linhas, _ler(url, minimo), anterior)
        trechos = comparar(anterior, linhas)
    conexao.execute(
        "UPDATE paginas SET linhas = %s, lida_em = now() WHERE id = %s", (linhas, pagina_id)
    )
    if not trechos:
        return None
    item = _evento(empresa, tipo, url, trechos, lida_antes.date())
    conexao.execute(
        """
        INSERT INTO mudancas_pagina (pagina_id, comparada_com, trechos, valores, hash_dedup)
        VALUES (%s, %s, %s, %s, %s) ON CONFLICT (hash_dedup) DO NOTHING
        """,
        (pagina_id, lida_antes, Jsonb(trechos), any(map(mudou_valor, trechos)), item.hash_dedup),
    )
    return item


def _evento(empresa: str, tipo: str, url: str, trechos: list[dict], lida_antes: date) -> Item:
    hoje, nome = f"{date.today():%d/%m/%Y}", TIPOS[tipo]
    titulo = f"{empresa} mudou a página de {nome}"
    primeiro = trechos[0]
    if mudou_valor(primeiro) and primeiro["antes"] and primeiro["depois"] \
            and max(len(primeiro["antes"]), len(primeiro["depois"])) <= TEXTO_CURTO:
        titulo += f": de “{primeiro['antes']}” para “{primeiro['depois']}”"
    partes = [f"Página de {nome} da {empresa}, comparada com a leitura de {lida_antes:%d/%m/%Y}."]
    for t in trechos[:MAXIMO_NO_EVENTO]:
        perto = f" (perto de “{t['perto']}”)" if t["perto"] else ""
        if t["antes"] and t["depois"]:
            partes.append(f"Antes: “{t['antes']}”. Depois: “{t['depois']}”{perto}.")
        else:
            partes.append(f"{'Entrou' if t['depois'] else 'Saiu'}: “{t['depois'] or t['antes']}”{perto}.")
    if len(trechos) > MAXIMO_NO_EVENTO:
        partes.append(f"Mais {len(trechos) - MAXIMO_NO_EVENTO} trechos mudaram.")
    marca = hashlib.sha256(json.dumps(trechos, sort_keys=True).encode()).hexdigest()[:16]
    return Item(titulo=f"{titulo} ({hoje})", url=url, conteudo=" ".join(partes),
                chave=f"pagina {tipo} {marca}")


COLETORES = {"paginas": coletar_paginas}


# --- Consulta ---------------------------------------------------------------

def listar(conexao: psycopg.Connection, empresa: int | None = None, limite: int = 50) -> dict:
    """Páginas vigiadas e as mudanças já percebidas. 'conexao' usa dict_row."""
    filtro = {"empresa": empresa, "limite": limite}
    return {
        "paginas": conexao.execute(
            """
            SELECT p.id, c.id AS empresa_id, c.nome AS empresa, minha(c.nome) AS propria, p.tipo,
                   p.url, p.criada_em, p.lida_em,
                   (SELECT count(*) FROM mudancas_pagina m WHERE m.pagina_id = p.id) AS mudancas
            FROM paginas p JOIN concorrentes c ON c.id = p.empresa_id
            WHERE c.ativo AND (%(empresa)s::bigint IS NULL OR c.id = %(empresa)s)
            ORDER BY propria, c.nome, p.tipo DESC, p.id
            """,
            filtro,
        ).fetchall(),
        "mudancas": conexao.execute(
            """
            SELECT m.id, c.id AS empresa_id, c.nome AS empresa, minha(c.nome) AS propria, p.tipo,
                   p.url, m.percebida_em, m.comparada_com, m.trechos, m.valores, e.id AS evento_id,
                   e.titulo
            FROM mudancas_pagina m JOIN paginas p ON p.id = m.pagina_id
            JOIN concorrentes c ON c.id = p.empresa_id
            JOIN eventos e ON e.hash_dedup = m.hash_dedup AND e.validacao <> 'descartado'
            WHERE %(empresa)s::bigint IS NULL OR c.id = %(empresa)s
            ORDER BY m.percebida_em DESC, m.id DESC LIMIT %(limite)s
            """,
            filtro,
        ).fetchall(),
    }
