"""O que cada empresa anuncia: formas farmacêuticas, produtos, preços e substâncias.

Guarda o estado atual de cada item. O banco anota o valor anterior quando algo muda, e as
mudanças dos concorrentes viram eventos.
"""

import html
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from urllib.parse import parse_qs, unquote, urlsplit

import psycopg
from bs4 import BeautifulSoup

from src.coletores import ErroColeta, Item, baixar, normalizar_texto
from src.expansao import MINIMO_DA_LISTA_ANTERIOR

LEITURAS_DA_VITRINE = 8
MAXIMO_DE_EVENTOS = 8
MAXIMO_DE_PAGINAS = 15
GRUPOS = {"forma_farmaceutica": "forma farmacêutica", "produto": "produto",
          "substancia": "substância"}


@dataclass
class Produto:
    nome: str
    detalhes: str | None = None
    preco: Decimal | None = None
    moeda: str | None = None
    url: str | None = None

    @property
    def chave(self) -> str:
        return normalizar_texto(self.nome)


# --- Leitura dos catálogos --------------------------------------------------

def _html(dados: bytes) -> BeautifulSoup:
    return BeautifulSoup(dados.decode("utf-8", "replace"), "html.parser")


def _texto(no) -> str:
    return " ".join(no.get_text(" ").split())


def ler_formula_animal(dados: bytes) -> list[Produto]:
    return [Produto(_texto(t)) for t in _html(dados).select("h2._f18._700")]


def ler_drogavet(dados: bytes) -> list[Produto]:
    """O mapa do site traz uma página por forma. O endereço não tem acentos."""
    enderecos = re.findall(r"<loc>\s*(https://www\.drogavet\.com\.br/forma/([a-z0-9-]+)/)\s*</loc>",
                           dados.decode("utf-8", "replace"))
    return [Produto(nome.replace("-", " ").capitalize(), url=url) for url, nome in enderecos]


def ler_vet_formula(dados: bytes) -> list[Produto]:
    """As formas são os títulos entre a apresentação e as perguntas frequentes."""
    titulos = [_texto(t) for t in _html(dados).find_all(["h1", "h2", "h3", "h4"])]
    normais = [normalizar_texto(t) for t in titulos]
    try:
        inicio = next(i for i, t in enumerate(normais) if t.startswith("qualidade em medicamentos"))
        fim = next(i for i, t in enumerate(normais) if i > inicio and t.startswith("perguntas"))
    except StopIteration as erro:
        raise ErroColeta("O catálogo mudou de formato.") from erro
    return [Produto(t) for t in titulos[inicio + 1 : fim] if t]


def ler_up_vet_formas(dados: bytes) -> list[Produto]:
    return [Produto(_texto(t)) for t in _html(dados).select(".boxManipulado h3")]


def ler_up_vet_linha(dados: bytes) -> list[Produto]:
    produtos = []
    for caixa in _html(dados).select(".product"):
        titulo, valor = caixa.select_one(".product-title"), caixa.select_one(".amount")
        preco = re.fullmatch(r"R\$ ?(\d+\.\d{2})", _texto(valor)) if valor else None
        if titulo:
            nome = re.sub(r"\s*-\s*A PARTIR DE$", "", _texto(titulo))
            produtos.append(Produto(nome, "Preço inicial (“a partir de”)" if preco else None,
                                    Decimal(preco[1]) if preco else None, "BRL" if preco else None))
    return produtos


def ler_loja_vet_formula(dados: bytes) -> list[Produto]:
    """A loja mostra dois valores: o atual e o antigo, que fica zerado quando não há desconto."""
    produtos = []
    for caixa in _html(dados).select(".js-item-product"):
        titulo, valor = caixa.select_one(".js-item-name"), caixa.select_one(".js-price-display")
        preco = re.fullmatch(r"R\$ ?([\d.]+,\d{2})", _texto(valor)) if valor else None
        ligacao = caixa.select_one("a[href]")
        if titulo and _texto(titulo):
            produtos.append(Produto(
                _texto(titulo), preco=Decimal(preco[1].replace(".", "").replace(",", ".")) if preco else None,
                moeda="BRL" if preco else None, url=ligacao["href"] if ligacao else None))
    return produtos


def ler_wedgewood(dados: bytes) -> list[Produto]:
    """O mapa do site lista cada apresentação; aqui elas são reunidas por substância."""
    formas: dict[str, set[str]] = {}
    for endereco in re.findall(rb"<loc>\s*(https://www\.wedgewood\.com/products/[^<\s]+)", dados):
        partes = urlsplit(html.unescape(endereco.decode("utf-8", "replace")))
        nome = partes.path.split("/")[2]
        formas.setdefault(nome, set()).update(parse_qs(partes.query).get("form", []))
    return [
        # O site separa as substâncias de uma combinação com "|" e, às vezes, com vírgula.
        Produto(re.sub(r",\s*", ", ", unquote(nome).replace("-", " ").replace("|", " + "))
                .capitalize(),
                ", ".join(sorted(lista)) or None,
                url=f"https://www.wedgewood.com/products/{nome}/")
        for nome, lista in formas.items()
    ]


LEITORES: dict[str, Callable[[bytes], list[Produto]]] = {
    "formula_animal": ler_formula_animal,
    "drogavet": ler_drogavet,
    "vet_formula": ler_vet_formula,
    "up_vet_formas": ler_up_vet_formas,
    "up_vet_linha": ler_up_vet_linha,
    "vet_formula_loja": ler_loja_vet_formula,
    "wedgewood": ler_wedgewood,
}


def baixar_catalogo(fonte: dict) -> list[Produto]:
    ler = LEITORES[fonte["leitor"]]
    produtos = {p.chave: p for p in ler(baixar(fonte["url"])) if p.chave}
    if fonte.get("vitrine_sorteada"):
        # O site mostra dez produtos ao acaso; várias leituras juntam a linha inteira.
        repetidas = 0
        for _ in range(LEITURAS_DA_VITRINE - 1):
            time.sleep(1)
            antes = len(produtos)
            produtos |= {p.chave: p for p in ler(baixar(fonte["url"])) if p.chave}
            repetidas = repetidas + 1 if len(produtos) == antes else 0
            if repetidas == 3:
                break
    if fonte.get("url_seguinte"):
        # A lista continua em outras páginas; termina quando uma não traz nada de novo.
        for numero in range(2, MAXIMO_DE_PAGINAS + 1):
            time.sleep(1)
            antes = len(produtos)
            pagina = baixar(fonte["url_seguinte"].replace("{pagina}", str(numero)))
            produtos |= {p.chave: p for p in ler(pagina) if p.chave and p.chave not in produtos}
            if len(produtos) == antes:
                break
    if not produtos:
        raise ErroColeta("Nenhum item encontrado no catálogo.")
    return list(produtos.values())


# --- Gravação ---------------------------------------------------------------

def coletar_catalogo(conexao: psycopg.Connection, fonte: dict) -> tuple[int, list[Item]]:
    lidos = baixar_catalogo(fonte)
    return len(lidos), gravar_catalogo(conexao, fonte, lidos)


def gravar_catalogo(
    conexao: psycopg.Connection, fonte: dict, lidos: list[Produto]
) -> list[Item]:
    empresa, grupo = fonte["concorrente"], fonte["grupo"]
    empresa_id = conexao.execute(
        "SELECT id FROM concorrentes WHERE nome = %s", (empresa,)
    ).fetchone()[0]
    anteriores = {
        linha[0]: linha[1:]
        for linha in conexao.execute(
            "SELECT chave, nome, detalhes, preco, situacao FROM produtos"
            " WHERE empresa_id = %s AND grupo = %s",
            (empresa_id, grupo),
        )
    }
    no_site = sum(antes[3] == "no_site" for antes in anteriores.values())
    if len(lidos) < no_site * MINIMO_DA_LISTA_ANTERIOR:
        raise ErroColeta("O catálogo veio incompleto; nada foi alterado.")

    mudancas: list[str] = []
    with conexao.transaction():
        for p in lidos:
            antes = anteriores.get(p.chave)
            if antes is None:
                mudancas.append(f"incluiu {p.nome}" + (f", {_preco(p.preco)}" if p.preco else ""))
            elif antes[3] == "removido":
                mudancas.append(f"voltou a anunciar {p.nome}")
            elif p.preco and antes[2] and p.preco != antes[2]:
                mudancas.append(
                    f"mudou o preço de {p.nome} de {_preco(antes[2])} para {_preco(p.preco)}"
                )
            elif (p.detalhes or "") != (antes[1] or ""):
                mudancas.append(f"mudou as apresentações de {p.nome}")
        with conexao.cursor() as cursor:
            cursor.executemany(
                """
                INSERT INTO produtos (empresa_id, grupo, chave, nome, detalhes, preco, moeda, url)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (empresa_id, grupo, chave) DO UPDATE SET
                    nome = EXCLUDED.nome, detalhes = EXCLUDED.detalhes, preco = EXCLUDED.preco,
                    moeda = EXCLUDED.moeda, url = EXCLUDED.url, situacao = 'no_site',
                    ultima_vista = CURRENT_DATE
                """,
                [(empresa_id, grupo, p.chave, p.nome, p.detalhes, p.preco, p.moeda,
                  p.url or fonte["url"]) for p in lidos],
            )
        # Numa vitrine sorteada, faltar em um dia não prova que o item saiu.
        for (nome,) in conexao.execute(
            """
            UPDATE produtos SET situacao = 'removido'
            WHERE empresa_id = %s AND grupo = %s AND situacao = 'no_site' AND chave <> ALL(%s)
              AND ultima_vista <= CURRENT_DATE - %s::int
            RETURNING nome
            """,
            (empresa_id, grupo, [p.chave for p in lidos], fonte.get("tolerancia_dias", 0)),
        ).fetchall():
            mudancas.append(f"retirou do site {nome}")
    return _eventos(fonte, mudancas) if anteriores else []


def _preco(valor: Decimal) -> str:
    return f"R$ {valor:.2f}".replace(".", ",")


def _eventos(fonte: dict, mudancas: list[str]) -> list[Item]:
    hoje, empresa = f"{date.today():%d/%m/%Y}", fonte["concorrente"]
    if len(mudancas) > MAXIMO_DE_EVENTOS:
        titulos = [(f"{empresa} mudou {len(mudancas)} itens do catálogo ({GRUPOS[fonte['grupo']]})",
                    "; ".join(mudancas))]
    else:
        titulos = [(f"{empresa} {mudanca}", mudanca) for mudanca in mudancas]
    return [
        Item(titulo=f"{titulo} ({hoje})", url=fonte.get("url_publica", fonte["url"]),
             conteudo=f"Mudança percebida em {hoje} no catálogo público da {empresa}: {texto}.",
             chave=f"{fonte['grupo']} {hoje}")
        for titulo, texto in titulos
    ]


COLETORES = {"catalogo": coletar_catalogo}


# --- Leitura ----------------------------------------------------------------

def listar(
    conexao: psycopg.Connection, empresa: int | None, grupo: str | None, limite: int
) -> dict:
    return {
        "resumo": conexao.execute(
            """
            SELECT c.id AS empresa_id, c.nome AS empresa, p.grupo,
                   count(*) FILTER (WHERE p.situacao = 'no_site') AS itens,
                   count(p.preco) FILTER (WHERE p.situacao = 'no_site') AS com_preco,
                   min(p.preco) FILTER (WHERE p.situacao = 'no_site') AS menor_preco,
                   max(p.preco) FILTER (WHERE p.situacao = 'no_site') AS maior_preco,
                   max(p.ultima_vista) AS lido_em
            FROM produtos p JOIN concorrentes c ON c.id = p.empresa_id
            GROUP BY c.id, p.grupo ORDER BY c.nome, p.grupo
            """
        ).fetchall(),
        "itens": conexao.execute(
            """
            SELECT p.id, c.nome AS empresa, p.grupo, p.nome, p.detalhes, p.preco, p.moeda,
                   p.situacao, p.url, p.primeira_vista, p.ultima_vista
            FROM produtos p JOIN concorrentes c ON c.id = p.empresa_id
            WHERE (%(empresa)s::bigint IS NULL OR p.empresa_id = %(empresa)s)
              AND (%(grupo)s::text IS NULL OR p.grupo = %(grupo)s)
            ORDER BY c.nome, p.grupo, p.nome LIMIT %(limite)s
            """,
            {"empresa": empresa, "grupo": grupo, "limite": limite},
        ).fetchall(),
    }


def texto_panorama(conexao: psycopg.Connection) -> str | None:
    empresas = conexao.execute(
        """
        SELECT c.nome, p.grupo, count(*) AS itens, min(p.preco) AS menor, max(p.preco) AS maior,
               string_agg(p.nome || coalesce(' (' || p.moeda || ' ' || p.preco || ')', ''), ', '
                          ORDER BY p.nome) AS lista
        FROM produtos p JOIN concorrentes c ON c.id = p.empresa_id
        WHERE p.situacao = 'no_site' GROUP BY c.id, p.grupo
        ORDER BY NOT minha(c.nome), c.nome, p.grupo
        """
    ).fetchall()
    if not empresas:
        return None
    partes = [
        f"{e['nome']}, {e['itens']} itens em {GRUPOS[e['grupo']]}"
        + (f": {e['lista']}" if e["grupo"] != "substancia" else "")
        for e in empresas
    ]
    return (
        "Fonte: páginas públicas de cada empresa. A lista mostra o que o site anuncia; a falta de "
        "um item não prova que a empresa não o faça, e cada uma usa nomes próprios para as "
        f"formas. {'. '.join(partes)}. Preços só aparecem quando o próprio site os publica."
    )


PANORAMAS = (
    ("catalogo", "Panorama do portfólio: o que as redes anunciam", "concorrencia", texto_panorama),
)
