"""Dados estruturados: municípios, unidades das redes, perfis de franquia e dólar.

Diferente das notícias, estes dados são comparados ao longo do tempo. As mudanças
(unidade nova, anunciada ou retirada do site) viram eventos.
"""

import hashlib
import json
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta

import psycopg
from bs4 import BeautifulSoup

from src import minha_empresa, territorio
from src.coletores import ErroColeta, Item, baixar, baixar_inicio, normalizar_texto
from src.indicadores import gravar_serie

logger = logging.getLogger("uvicorn.error")

IBGE = "https://servicodados.ibge.gov.br/api"
VALIDADE_MUNICIPIOS_DIAS = 30
MINIMO_DA_LISTA_ANTERIOR = 0.6

DDD_UF = {
    uf: ddds.split()
    for uf, ddds in {
        "SP": "11 12 13 14 15 16 17 18 19", "RJ": "21 22 24", "ES": "27 28",
        "MG": "31 32 33 34 35 37 38", "PR": "41 42 43 44 45 46", "SC": "47 48 49",
        "RS": "51 53 54 55", "DF": "61", "GO": "61 62 64", "TO": "63", "MT": "65 66",
        "MS": "67", "AC": "68", "RO": "69", "BA": "71 73 74 75 77", "SE": "79",
        "PE": "81 87", "AL": "82", "PB": "83", "RN": "84", "CE": "85 88", "PI": "86 89",
        "PA": "91 93 94", "AM": "92 97", "RR": "95", "AP": "96", "MA": "98 99",
    }.items()
}


@dataclass
class Unidade:
    chave: str
    nome: str
    cidade: str
    ufs: list[str]
    situacao: str = "aberta"


# --- Leitura das listas de unidades -----------------------------------------

def _ler_html(dados: bytes) -> BeautifulSoup:
    # Trechos sem codificação declarada fariam a biblioteca adivinhar e errar acentos.
    return BeautifulSoup(dados.decode("utf-8", "replace"), "html.parser")


def ler_unidades_formula_animal(dados: bytes, uf: str) -> list[Unidade]:
    """Lê a resposta da busca pública de unidades, feita por estado."""
    sopa = _ler_html(dados)
    lojas = []
    for caixa in sopa.select(".box-1"):
        titulo, endereco = caixa.find("h2"), caixa.select_one(".endereco")
        nome = " ".join(titulo.get_text().split()) if titulo else ""
        local = " ".join(endereco.get_text().split()) if endereco else ""
        if nome:
            if not re.search(rf"[–-]\s+{uf}\b", nome):
                raise ErroColeta("A busca de unidades devolveu outro estado.")
            lojas.append((nome, "anunciada" if "breve" in local.lower() else "aberta", local))
    total = re.search(r"(\d+) unidades?", sopa.get_text(" "))
    if int(total[1] if total else 0) != len(lojas):
        raise ErroColeta("A busca de unidades mudou de formato.")
    # O site embaralha a ordem; ordenar mantém a mesma chave para lojas de nome igual.
    unidades: list[Unidade] = []
    repetidos: dict[str, int] = {}
    for nome, situacao, _ in sorted(lojas, key=lambda loja: (loja[0], loja[1], loja[2])):
        repetidos[nome] = repetidos.get(nome, 0) + 1
        chave = f"{normalizar_texto(nome)} {repetidos[nome]}"
        cidade = re.split(r"\s+[–-]\s+[A-Z]{2}\b", nome)[0]
        unidades.append(Unidade(chave, nome, cidade, [uf], situacao))
    return unidades


def ler_unidades_drogavet(dados: bytes) -> list[Unidade]:
    """A lista não traz o estado; o DDD do telefone ajuda a identificar a cidade."""
    lista = _ler_html(dados).find(id="unidades-list")
    unidades = []
    for item in lista.find_all("li") if lista else []:
        nome = " ".join(item.get_text().split())
        anunciada = "EM BREVE" in nome.upper()
        limpo = re.sub(r"\s*\(\s*EM BREVE\s*\)", "", nome, flags=re.IGNORECASE).strip()
        if not limpo:
            continue
        ddd = re.search(r"\((\d{2})\)", item.get("data-telefone") or item.get("data-whatsapp") or "")
        ufs = [uf for uf, ddds in DDD_UF.items() if ddd and ddd[1] in ddds]
        exterior = "/" in limpo  # "ASSUNÇÃO/ PARAGUAI" é a única forma usada para outro país.
        limpo = re.sub(r"\s*/\s*(.+)", r" (\1)", limpo)
        cidade = "" if exterior else re.sub(r"\(.*?\)", "", limpo).strip()
        unidades.append(
            Unidade(normalizar_texto(limpo), limpo.title(), cidade, ufs,
                    "anunciada" if anunciada else "aberta")
        )
    return unidades


def ler_unidades_vet_formula(dados: bytes) -> list[Unidade]:
    unidades = []
    for item in _ler_html(dados).select("ul.pg-lojas li"):
        titulo, endereco = item.find("h2"), item.find("p")
        if not titulo:
            continue
        nome = " ".join(titulo.get_text().split())
        siglas = re.findall(r"\b[A-Z]{2}\b", endereco.get_text(" ") if endereco else "")
        ufs = [sigla for sigla in siglas if sigla in DDD_UF][-1:]
        unidades.append(Unidade(normalizar_texto(nome), nome, nome, ufs))
    return unidades


def ler_cidades_up_vet(dados: bytes) -> list[tuple[str, str]]:
    """Devolve (código, cidade) das opções do seletor de um estado."""
    opcoes = _ler_html(dados).find_all("option")
    return [
        (opcao["value"], " ".join(opcao.get_text().split()))
        for opcao in opcoes
        if (opcao.get("value") or "").isdigit()
    ]


def ler_unidades_up_vet(dados: bytes, cidade: str, uf: str) -> list[Unidade]:
    """Lê as lojas de uma cidade. Uma cidade pode estar no seletor sem ter loja."""
    unidades = []
    for caixa in _ler_html(dados).select(".boxUnidade"):
        titulo = caixa.select_one("h3[data-idunidade]")
        nome = " ".join(titulo.get_text().split()) if titulo else ""
        # A rede lista junto a fábrica e o laboratório de análises.
        if not nome or re.search(r"fabricacao|centro de analises", normalizar_texto(nome)):
            continue
        anunciada = "breve" in caixa.get_text(" ").lower()
        unidades.append(
            Unidade(titulo["data-idunidade"], nome, cidade, [uf],
                    "anunciada" if anunciada else "aberta")
        )
    return unidades


def baixar_unidades(fonte: dict) -> list[Unidade]:
    leitor = fonte["leitor"]
    if leitor == "formula_animal":
        return [
            unidade
            for uf in DDD_UF
            for unidade in ler_unidades_formula_animal(
                baixar(fonte["url_busca"], formulario={"estado": uf, "cidade": ""}), uf
            )
        ]
    if leitor == "up_vet":
        return [
            unidade
            for uf in DDD_UF
            for codigo, cidade in ler_cidades_up_vet(baixar(fonte["url_por_estado"] + uf))
            for unidade in ler_unidades_up_vet(baixar(fonte["url_por_cidade"] + codigo), cidade, uf)
        ]
    return LEITORES_UNIDADES[leitor](baixar(fonte["url"]))


LEITORES_UNIDADES = {
    "drogavet": ler_unidades_drogavet,
    "vet_formula": ler_unidades_vet_formula,
}


class Localizador:
    """Encontra o município pelo nome. Na dúvida, prefere não identificar."""

    APELIDOS = {"belem do para": "belem"}

    def __init__(self, municipios: list[tuple]):
        self.por_nome: dict[str, list[tuple]] = {}
        for codigo, nome, uf, populacao in municipios:
            self.por_nome.setdefault(normalizar_texto(nome), []).append(
                (populacao or 0, codigo, uf)
            )

    def codigo(self, cidade: str, ufs: list[str]) -> int | None:
        nome = normalizar_texto(cidade)
        candidatos = self.por_nome.get(self.APELIDOS.get(nome, nome), [])
        if ufs:
            candidatos = [c for c in candidatos if c[2] in ufs]
        candidatos = sorted(candidatos, reverse=True)
        if not candidatos:
            return None
        # Cidades homônimas sem estado: só decide se uma for muito maior.
        if len(candidatos) > 1 and candidatos[0][0] < 5 * candidatos[1][0]:
            return None
        return candidatos[0][1]


# --- Coletores com gravação própria -----------------------------------------
# Cada um devolve (registros lidos, eventos a gravar).

def coletar_municipios(conexao: psycopg.Connection, fonte: dict) -> tuple[int, list[Item]]:
    total, idade, com_mapa = conexao.execute(
        "SELECT count(*), CURRENT_DATE - min(atualizado_em)::date, count(latitude)"
        " FROM municipios"
    ).fetchone()
    if com_mapa and idade < VALIDADE_MUNICIPIOS_DIAS:
        return total, []

    agregados = f"{IBGE}/v3/agregados"
    # Tabela 9510 (Cadastro Central de Empresas), divisão 75: atividades veterinárias.
    clinicas = ler_serie(baixar(
        f"{agregados}/9510/periodos/all/variaveis/706?localidades=N6[all]"
        "&classificacao=12762[117711]"
    ))
    populacao = ler_serie(baixar(f"{agregados}/6579/periodos/-1/variaveis/9324?localidades=N6[all]"))
    pib = ler_serie(baixar(f"{agregados}/5938/periodos/-1/variaveis/37?localidades=N6[all]"))
    # Tabela 10295 (Censo): rendimento domiciliar mensal por pessoa, em média.
    renda = ler_serie(baixar(f"{agregados}/10295/periodos/-1/variaveis/13431?localidades=N6[all]"))
    # Tabela 4709 (Censo): variação média da população por ano, de 2010 a 2022.
    ritmo = ler_serie(
        baixar(f"{agregados}/4709/periodos/-1/variaveis/10605?localidades=N6[all]"), _decimal
    )
    centros = ler_centros(baixar(
        f"{IBGE}/v3/malhas/paises/BR?formato=application/vnd.geo%2Bjson"
        "&intrarregiao=municipio&qualidade=minima"
    ))
    localidades = json.loads(baixar(f"{IBGE}/v1/localidades/municipios?view=nivelado"))

    anos = sorted({ano for serie in clinicas.values() for ano in serie})
    if not anos or len(localidades) < 5_000:
        raise ErroColeta("O IBGE devolveu dados incompletos.")
    antes, agora = anos[0], anos[-1]
    ultimo = lambda serie: next(iter(serie.values()), None)  # noqa: E731
    linhas = [
        {
            "codigo": m["municipio-id"],
            "nome": m["municipio-nome"],
            "uf": m["UF-sigla"],
            "regiao": m["regiao-imediata-nome"],
            "populacao": ultimo(populacao.get(m["municipio-id"], {})),
            "pib": ultimo(pib.get(m["municipio-id"], {})),
            "clinicas": clinicas.get(m["municipio-id"], {}).get(agora),
            "clinicas_antes": clinicas.get(m["municipio-id"], {}).get(antes),
            "ano": int(agora),
            "ano_antes": int(antes),
            "renda": ultimo(renda.get(m["municipio-id"], {})),
            "ano_renda": next((int(ano) for ano in renda.get(m["municipio-id"], {})), None),
            "ritmo": ultimo(ritmo.get(m["municipio-id"], {})),
            "latitude": centros.get(m["municipio-id"], (None, None))[0],
            "longitude": centros.get(m["municipio-id"], (None, None))[1],
        }
        for m in localidades
    ]
    with conexao.transaction(), conexao.cursor() as cursor:
        cursor.executemany(
            """
            INSERT INTO municipios (codigo, nome, uf, regiao_imediata, populacao, pib_mil_reais,
                                    clinicas, clinicas_antes, ano_clinicas, ano_antes,
                                    renda_por_pessoa, ano_renda, crescimento_populacao,
                                    latitude, longitude)
            VALUES (%(codigo)s, %(nome)s, %(uf)s, %(regiao)s, %(populacao)s, %(pib)s,
                    %(clinicas)s, %(clinicas_antes)s, %(ano)s, %(ano_antes)s, %(renda)s,
                    %(ano_renda)s, %(ritmo)s, %(latitude)s, %(longitude)s)
            ON CONFLICT (codigo) DO UPDATE SET
                nome = EXCLUDED.nome, uf = EXCLUDED.uf,
                regiao_imediata = EXCLUDED.regiao_imediata, populacao = EXCLUDED.populacao,
                pib_mil_reais = EXCLUDED.pib_mil_reais, clinicas = EXCLUDED.clinicas,
                clinicas_antes = EXCLUDED.clinicas_antes, ano_clinicas = EXCLUDED.ano_clinicas,
                ano_antes = EXCLUDED.ano_antes, renda_por_pessoa = EXCLUDED.renda_por_pessoa,
                ano_renda = EXCLUDED.ano_renda,
                crescimento_populacao = EXCLUDED.crescimento_populacao,
                latitude = EXCLUDED.latitude, longitude = EXCLUDED.longitude,
                atualizado_em = now()
            """,
            linhas,
        )
    return len(linhas), []


def ler_serie(dados: bytes, converter: Callable | None = None) -> dict[int, dict]:
    """Converte a resposta do IBGE em {município: {ano: valor}}."""
    converter = converter or _numero
    try:
        series = json.loads(dados)[0]["resultados"][0]["series"]
        return {
            int(s["localidade"]["id"]): {ano: converter(v) for ano, v in s["serie"].items()}
            for s in series
        }
    except (ValueError, KeyError, IndexError, TypeError) as erro:
        raise ErroColeta("Resposta inesperada do IBGE.") from erro


def _numero(valor: str | None) -> int | None:
    # No IBGE, "-" é zero; "...", ".." e "X" são dados não divulgados.
    if valor == "-":
        return 0
    return round(float(valor)) if valor and re.fullmatch(r"\d+(\.\d+)?", valor) else None


def _decimal(valor: str | None) -> float | None:
    if valor == "-":
        return 0.0
    return float(valor) if valor and re.fullmatch(r"-?\d+(\.\d+)?", valor) else None


def ler_centros(dados: bytes) -> dict[int, tuple[float, float]]:
    """{município: (latitude, longitude)} do centro do maior trecho do território."""
    centros = {}
    try:
        for area in json.loads(dados)["features"]:
            forma = area["geometry"]
            trechos = forma["coordinates"]
            if forma["type"] == "Polygon":
                trechos = [trechos]
            maior = 0.0
            for contorno in (trecho[0] for trecho in trechos):
                dobro = soma_x = soma_y = 0.0
                for (x1, y1), (x2, y2) in zip(contorno, contorno[1:] + contorno[:1]):
                    cruzado = x1 * y2 - x2 * y1
                    dobro += cruzado
                    soma_x += (x1 + x2) * cruzado
                    soma_y += (y1 + y2) * cruzado
                if abs(dobro) > maior:
                    maior = abs(dobro)
                    centros[int(area["properties"]["codarea"])] = (
                        round(soma_y / (3 * dobro), 5), round(soma_x / (3 * dobro), 5)
                    )
    except (ValueError, KeyError, IndexError, TypeError) as erro:
        raise ErroColeta("O mapa do IBGE mudou de formato.") from erro
    return centros


def coletar_unidades(conexao: psycopg.Connection, fonte: dict) -> tuple[int, list[Item]]:
    lidas = {u.chave: u for u in baixar_unidades(fonte)}
    if not lidas:
        raise ErroColeta("Nenhuma unidade encontrada na página da rede.")
    return len(lidas), gravar_unidades(conexao, fonte, list(lidas.values()))


def gravar_unidades(
    conexao: psycopg.Connection, fonte: dict, lidas: list[Unidade]
) -> list[Item]:
    """Compara com a leitura anterior e devolve as mudanças como eventos."""
    rede = fonte["rede"]
    municipios = conexao.execute("SELECT codigo, nome, uf, populacao FROM municipios").fetchall()
    if not municipios:
        raise ErroColeta("Os municípios do IBGE ainda não foram carregados.")
    localizador = Localizador(municipios)
    rotulos = {codigo: f"{nome} ({uf})" for codigo, nome, uf, _ in municipios}

    mudancas = []
    with conexao.transaction():
        conexao.execute(
            """
            INSERT INTO redes (nome, url_unidades) VALUES (%s, %s)
            ON CONFLICT (nome) DO UPDATE SET url_unidades = EXCLUDED.url_unidades
            """,
            (rede, fonte["url"]),
        )
        primeira_leitura = conexao.execute(
            "SELECT mapeada_desde IS NULL FROM redes WHERE nome = %s", (rede,)
        ).fetchone()[0]
        anteriores = dict(
            conexao.execute(
                "SELECT chave, situacao FROM unidades WHERE rede = %s", (rede,)
            ).fetchall()
        )
        ativas = sum(situacao != "removida" for situacao in anteriores.values())
        if len(lidas) < ativas * MINIMO_DA_LISTA_ANTERIOR:
            # Queda brusca costuma ser página quebrada, não fechamento em massa.
            raise ErroColeta("A lista de unidades veio incompleta; nada foi alterado.")

        for unidade in lidas:
            municipio = localizador.codigo(unidade.cidade, unidade.ufs)
            if municipio is None:
                logger.info("%s: cidade não identificada em '%s'", rede, unidade.nome)
            conexao.execute(
                """
                INSERT INTO unidades (rede, chave, nome, municipio, situacao, aberta_desde)
                VALUES (%(rede)s, %(chave)s, %(nome)s, %(municipio)s, %(situacao)s,
                        CASE WHEN %(situacao)s = 'aberta' THEN CURRENT_DATE END)
                ON CONFLICT (rede, chave) DO UPDATE
                SET nome = EXCLUDED.nome, municipio = EXCLUDED.municipio,
                    situacao = EXCLUDED.situacao, ultima_vista = CURRENT_DATE,
                    -- Loja que sumiu do site e voltou não é uma abertura nova.
                    aberta_desde = coalesce(unidades.aberta_desde, EXCLUDED.aberta_desde)
                """,
                {"rede": rede, "chave": unidade.chave, "nome": unidade.nome,
                 "municipio": municipio, "situacao": unidade.situacao},
            )
            antes = anteriores.get(unidade.chave)
            if antes != unidade.situacao:
                verbo = "anunciou" if unidade.situacao == "anunciada" else "abriu"
                mudancas.append(
                    (verbo, rotulos.get(municipio, unidade.nome), unidade.nome, unidade.chave,
                     municipio)
                )

        sumidas = [
            chave for chave, situacao in anteriores.items()
            if situacao != "removida" and chave not in {u.chave for u in lidas}
        ]
        for nome, chave, municipio in conexao.execute(
            """
            UPDATE unidades SET situacao = 'removida' WHERE rede = %s AND chave = ANY(%s)
            RETURNING nome, chave, municipio
            """,
            (rede, sumidas),
        ).fetchall():
            mudancas.append(("retirou do site", nome, nome, chave, municipio))
        conexao.execute(
            "UPDATE redes SET mapeada_desde = coalesce(mapeada_desde, CURRENT_DATE) WHERE nome = %s",
            (rede,),
        )

    if primeira_leitura:
        return []
    hoje = f"{date.today():%d/%m/%Y}"
    return [
        Item(
            titulo=f"{rede} {verbo} unidade: {local} ({hoje})",
            url=fonte.get("url_publica", fonte["url"]),
            conteudo=f"Mudança percebida em {hoje} na lista pública de unidades da {rede}: "
                     f"{verbo} a unidade {nome}.",
            # Duas lojas da mesma cidade podem mudar no mesmo dia: são dois eventos.
            chave=chave,
            municipio=municipio,
        )
        for verbo, local, nome, chave, municipio in mudancas
    ]


def coletar_perfis(conexao: psycopg.Connection, fonte: dict) -> tuple[int, list[Item]]:
    """Lê os números que cada rede declara ao Portal do Franchising."""
    lidos = 0
    for rede, pagina in fonte["redes"].items():
        url = f"{fonte['url'].rstrip('/')}/{pagina}/"
        try:
            # Estas páginas chegam a 28 MB de imagens embutidas; os dados vêm no início.
            perfil = ler_perfil(baixar_inicio(url, 300_000))
        except ErroColeta as erro:
            logger.warning("Perfil de %s indisponível: %s", rede, erro)
            fonte["avisos"].append(f"Perfil da rede {rede} indisponível; mantido o valor anterior")
            continue
        conexao.execute(
            """
            INSERT INTO redes (nome, unidades_declaradas, investimento_minimo, declarado_em,
                               url_perfil, fundada_em, franquia_desde, abf_desde)
            VALUES (%(rede)s, %(unidades)s, %(investimento)s, %(data)s, %(url)s, %(fundada)s,
                    %(franquia)s, %(abf)s)
            ON CONFLICT (nome) DO UPDATE SET
                unidades_declaradas = EXCLUDED.unidades_declaradas,
                investimento_minimo = EXCLUDED.investimento_minimo,
                declarado_em = EXCLUDED.declarado_em, url_perfil = EXCLUDED.url_perfil,
                fundada_em = EXCLUDED.fundada_em, franquia_desde = EXCLUDED.franquia_desde,
                abf_desde = EXCLUDED.abf_desde
            """,
            {**perfil, "rede": rede, "url": url},
        )
        lidos += 1
    if not lidos:
        raise ErroColeta("Nenhum perfil de franquia pôde ser lido.")
    return lidos, []


def ler_perfil(dados: bytes) -> dict:
    sopa = _ler_html(dados)
    for inutil in sopa(["script", "style"]):
        inutil.decompose()
    texto = " ".join(sopa.get_text(" ").split())
    unidades = re.search(r"NÚMERO DE UNIDADES\s*:?\s*([\d.]+)", texto)
    investimento = re.search(r"VALOR DE INVESTIMENTO\s*a partir de\s*R\$\s*([\d.]+)", texto)
    data = re.search(r"atualizados pela franquia em (\d{2}/\d{2}/\d{4})", texto)
    if not unidades:
        raise ErroColeta("O perfil da franquia mudou de formato.")
    inteiro = lambda achado: int(achado[1].replace(".", "")) if achado else None  # noqa: E731
    ano = lambda rotulo: inteiro(re.search(rotulo + r"\s*:\s*(\d{4})\b", texto))  # noqa: E731
    return {
        "unidades": inteiro(unidades),
        "investimento": inteiro(investimento),
        "data": datetime.strptime(data[1], "%d/%m/%Y").date() if data else None,
        "fundada": ano("Fundação"),
        "franquia": ano(r"Início da franquia [^:]{1,80}?"),
        "abf": ano("Associada ABF desde"),
    }


def coletar_dolar(conexao: psycopg.Connection, fonte: dict) -> tuple[int, list[Item]]:
    """Cotação diária oficial (série 1 do Banco Central), do último ano."""
    fim = date.today()
    inicio = fim - timedelta(days=400)
    dados = baixar(f"{fonte['url']}&dataInicial={inicio:%d/%m/%Y}&dataFinal={fim:%d/%m/%Y}")
    try:
        cotacoes = {
            datetime.strptime(linha["data"], "%d/%m/%Y").date(): linha["valor"]
            for linha in json.loads(dados)
        }
    except (ValueError, KeyError, TypeError) as erro:
        raise ErroColeta("Resposta inesperada do Banco Central.") from erro
    if not cotacoes:
        raise ErroColeta("O Banco Central não devolveu cotações.")
    serie = {
        "nome": "dolar", "titulo": "Dólar comercial, venda", "grupo": "economia",
        "unidade": "R$ por US$", "periodicidade": "diaria", "natureza": "oficial",
        "metodologia": "Série 1 do Banco Central (SGS): cotação de fechamento dos dias úteis.",
    }
    return gravar_serie(conexao, fonte, serie, cotacoes), []


COLETORES = {
    "municipios": coletar_municipios,
    "unidades": coletar_unidades,
    "perfis": coletar_perfis,
    "dolar": coletar_dolar,
}


# --- Análise calculada (sem IA) ---------------------------------------------

def comparar_redes(conexao: psycopg.Connection) -> list[dict]:
    """'conexao' usa dict_row. Sem lojas próprias conhecidas, não há cidades em comum a contar."""
    redes = conexao.execute(
        """
        WITH proprias AS (
            SELECT municipio, bool_or(u.situacao = 'aberta') AS aberta
            FROM unidades u JOIN redes r ON r.nome = u.rede
            WHERE minha(r.nome) AND u.situacao <> 'removida' AND municipio IS NOT NULL
            GROUP BY municipio
        )
        SELECT r.nome, minha(r.nome) AS propria, r.mapeada_desde, r.url_unidades, r.unidades_declaradas,
               r.investimento_minimo, r.declarado_em, r.url_perfil,
               count(u.id) FILTER (WHERE u.situacao = 'aberta') AS abertas,
               count(u.id) FILTER (WHERE u.situacao = 'anunciada') AS anunciadas,
               count(u.id) FILTER (WHERE u.situacao = 'aberta'
                   AND u.aberta_desde > r.mapeada_desde) AS novas,
               count(DISTINCT u.municipio) FILTER (WHERE u.situacao = 'aberta') AS cidades,
               count(DISTINCT m.uf) FILTER (WHERE u.situacao = 'aberta') AS estados,
               count(DISTINCT u.municipio) FILTER (WHERE u.situacao = 'aberta'
                   AND p.aberta) AS cidades_em_comum,
               coalesce(array_agg(DISTINCT m.nome || ' (' || m.uf || ')')
                   FILTER (WHERE u.situacao = 'aberta' AND p.municipio IS NULL
                           AND m.codigo IS NOT NULL), '{}') AS so_ela,
               coalesce(array_agg(DISTINCT coalesce(m.nome || ' (' || m.uf || ')', u.nome))
                   FILTER (WHERE u.situacao = 'anunciada'), '{}') AS cidades_anunciadas
        FROM redes r
        LEFT JOIN unidades u ON u.rede = r.nome
        LEFT JOIN municipios m ON m.codigo = u.municipio
        LEFT JOIN proprias p ON p.municipio = u.municipio
        GROUP BY r.nome
        ORDER BY minha(r.nome) DESC, greatest(count(u.id) FILTER (WHERE u.situacao = 'aberta'),
                                              coalesce(r.unidades_declaradas, 0)) DESC
        """
    ).fetchall()
    if not any(r["propria"] and r["abertas"] + r["anunciadas"] for r in redes):
        for rede in redes:
            rede |= {"cidades_em_comum": None, "so_ela": []}
    return redes


def dolar(conexao: psycopg.Connection) -> dict | None:
    """Última cotação e variação em 30, 90 e 365 dias."""
    return conexao.execute(
        """
        WITH atual AS (
            SELECT data, valor FROM indicadores WHERE nome = 'dolar' ORDER BY data DESC LIMIT 1
        )
        SELECT a.data, a.valor::float AS valor,
               (SELECT jsonb_object_agg(d.dias, round((a.valor / i.valor - 1) * 100, 1))
                FROM (VALUES (30), (90), (365)) AS d (dias)
                CROSS JOIN LATERAL (
                    SELECT valor FROM indicadores
                    WHERE nome = 'dolar' AND data <= a.data - d.dias
                    ORDER BY data DESC LIMIT 1
                ) i) AS variacao
        FROM atual a
        """
    ).fetchone()


# --- Panoramas: levam os dados calculados à análise como evento citável ------

def registrar_panoramas(
    conexao: psycopg.Connection, fontes: list[dict], outros: tuple = ()
) -> int:
    """Guarda um retrato por dia de cada tema. 'conexao' usa dict_row."""
    novos = 0
    for coletor, titulo, categoria, montar in (
        ("municipios", "Panorama de expansão: cidades por índice exploratório", "mercado",
         _texto_expansao),
        ("unidades", "Panorama das redes: presença, sobreposição e cidades anunciadas",
         "concorrencia", _texto_redes),
        ("dolar", "Panorama do câmbio: dólar oficial", "suprimentos", _texto_dolar),
        *outros,
    ):
        fonte = next((f for f in fontes if f["coletor"] == coletor), None)
        texto = montar(conexao) if fonte else None
        if texto:
            novos += _gravar_panorama(conexao, fonte, titulo, categoria, texto)
    return novos


def _gravar_panorama(
    conexao: psycopg.Connection, fonte: dict, titulo: str, categoria: str, texto: str
) -> int:
    ultimo = conexao.execute(
        """
        SELECT id, conteudo, exportado_em IS NULL
               AND (publicado_em AT TIME ZONE 'UTC')::date = CURRENT_DATE AS substituivel
        FROM eventos WHERE titulo = %s AND tipo = 'panorama' ORDER BY id DESC LIMIT 1
        """,
        (titulo,),
    ).fetchone()
    if ultimo and ultimo["conteudo"] == texto:
        return 0
    # O instante evita que um quadro igual a outro mais antigo pareça repetido.
    resumo = hashlib.sha256(f"{titulo}\n{datetime.now()}\n{texto}".encode()).hexdigest()
    if ultimo and ultimo["substituivel"]:
        conexao.execute(
            """
            UPDATE eventos SET conteudo = %s, hash_dedup = %s,
                   publicado_em = CURRENT_DATE::timestamp AT TIME ZONE 'UTC',
                   coletado_em = now() WHERE id = %s
            """,
            (texto, resumo, ultimo["id"]),
        )
        return 0
    # Quadros de outros dias, ou já exportados, ficam intactos.
    return conexao.execute(
        """
        INSERT INTO eventos (fonte_id, tipo, titulo, conteudo, url, categoria, hash_dedup,
                             publicado_em)
        SELECT id, 'panorama', %s, %s, %s, %s, %s, CURRENT_DATE::timestamp AT TIME ZONE 'UTC'
        FROM fontes WHERE nome = %s
        ON CONFLICT (hash_dedup) DO NOTHING
        """,
        (titulo, texto, fonte.get("url_publica", fonte["url"]), categoria, resumo, fonte["nome"]),
    ).rowcount


def _texto_expansao(conexao: psycopg.Connection) -> str | None:
    quadro = territorio.carregar(conexao)
    if not quadro.novas:
        return None
    anos = conexao.execute(
        "SELECT max(ano_antes) AS antes, max(ano_clinicas) AS agora FROM municipios"
    ).fetchone()
    pesos = ", ".join(
        f"{territorio.CRITERIOS[criterio].lower()} {peso:g}"
        for criterio, peso in quadro.pesos_mostrados().items()
    )
    linhas = [
        f"Fonte: IBGE, estabelecimentos de atividades veterinárias em {anos['agora']} (variação "
        f"desde {anos['antes']}) e renda do Censo, cruzados com as listas públicas de unidades das "
        "redes e com os manipuladores registrados no MAPA. Índice exploratório, de 0 a 100, com "
        f"pesos arbitrados ({pesos}). Não considera ponto comercial, aluguel, contratos de "
        "território nem o desempenho das unidades. Não encontrar concorrente não prova que ele "
        "não exista.",
        f"{quadro.aviso} CIDADES por índice:" if quadro.neutro else
        f"CIDADES SEM UNIDADE DA {quadro.empresa}, com {quadro.minimo} clínicas ou mais (porte que "
        "três em cada quatro cidades da rede alcançam), por índice:",
    ]
    for c in quadro.novas[:25]:
        crescimento = "sem base" if c["crescimento"] is None else f"{c['crescimento']:+d}%"
        renda = c["renda_por_pessoa"]
        linhas.append(
            f"{c['nome']} ({c['uf']}): índice {c['indice']}, {c['clinicas']} clínicas "
            f"({crescimento}), renda por pessoa "
            f"{f'R$ {renda}' if renda is not None else 'não divulgada'}, redes na cidade: "
            f"{c['redes_rivais'] or 'nenhuma encontrada'}, farmácias veterinárias independentes: "
            f"{c['independentes']}, farmácias humanas autorizadas a atender animais: {c['mistas']}"
            + (f", unidade da {quadro.empresa} mais próxima: {c['mais_proxima']}, a "
               f"{c['distancia_km']} km em linha reta;" if c["mais_proxima"] else ";")
        )
    if quadro.neutro:
        return "\n".join(linhas)
    linhas.append(
        f"CIDADES COM UNIDADE DA {quadro.empresa} E MAIS CLÍNICAS POR UNIDADE (a mediana da rede é "
        f"{quadro.clinicas_por_unidade_tipica}):"
    )
    for c in quadro.adensar[:12]:
        linhas.append(
            f"{c['nome']} ({c['uf']}): {c['clinicas']} clínicas para {c['proprias']} unidade(s) "
            f"da empresa aberta(s) e {c['proprias_em_breve']} em breve, "
            f"{c['concorrentes']} concorrente(s) direto(s);"
        )
    return "\n".join(linhas)


def _texto_redes(conexao: psycopg.Connection) -> str | None:
    redes = comparar_redes(conexao)
    if not redes:
        return None
    empresa = minha_empresa.nome(conexao)
    linhas = ["Fonte: listas de unidades dos sites das redes e perfis no Portal do Franchising "
              "(números declarados pelas próprias redes)."]
    for r in redes:
        partes = [f"{r['nome']}{' (a empresa que recebe esta análise)' if r['propria'] else ''}:"]
        if r["mapeada_desde"]:
            partes.append(
                f"{r['abertas']} unidades abertas em {r['cidades']} cidades e {r['estados']} "
                f"estados, {r['anunciadas']} anunciadas, {r['novas']} novas desde "
                f"{r['mapeada_desde']:%d/%m/%Y}."
            )
        if r["unidades_declaradas"] is not None:
            quando = f" em {r['declarado_em']:%d/%m/%Y}" if r["declarado_em"] else ""
            partes.append(f"Declara {r['unidades_declaradas']} unidades{quando}.")
        if r["investimento_minimo"]:
            partes.append(f"Investimento a partir de R$ {r['investimento_minimo']}.")
        if not r["propria"] and r["mapeada_desde"] and r["cidades_em_comum"] is not None:
            partes.append(f"Divide {r['cidades_em_comum']} cidades com a {empresa}.")
        if r["cidades_anunciadas"]:
            partes.append(f"Cidades anunciadas: {', '.join(r['cidades_anunciadas'])}.")
        if not r["propria"] and r["so_ela"]:
            partes.append(f"Está onde a {empresa} não está: {', '.join(r['so_ela'])}.")
        linhas.append(" ".join(partes))
    return "\n".join(linhas)


def _texto_dolar(conexao: psycopg.Connection) -> str | None:
    cotacao = dolar(conexao)
    if not cotacao:
        return None
    variacoes = ", ".join(
        f"{float(valor):+.1f}% em {dias} dias"
        for dias, valor in sorted((cotacao["variacao"] or {}).items(), key=lambda v: int(v[0]))
    )
    return (
        f"Dólar comercial de venda em {cotacao['data']:%d/%m/%Y}: R$ {cotacao['valor']:.4f}. "
        f"Variação: {variacoes}. Afeta insumos farmacêuticos importados; o impacto na rede "
        "depende de contratos e estoques, que não são públicos."
    )
