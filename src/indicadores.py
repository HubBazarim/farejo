"""Indicadores do mercado: inflação, juros, importações, saúde animal, franquias e escassez.

Cada série guarda unidade, período, método e se o número é oficial ou estimativa do setor.
"""

import json
import re
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation

import psycopg
from bs4 import BeautifulSoup

from src.coletores import ErroColeta, Item, baixar, normalizar_texto

MESES_DE_IMPORTACAO = 25  # Dois anos, mais o mês que permite comparar.
MAXIMO_DE_EVENTOS = 10


def gravar_serie(
    conexao: psycopg.Connection, fonte: dict, serie: dict, valores: dict[date, Decimal]
) -> int:
    if not valores:
        raise ErroColeta(f"A fonte não trouxe valores para “{serie['titulo']}”.")
    with conexao.transaction(), conexao.cursor() as cursor:
        cursor.execute(
            """
            INSERT INTO series (nome, titulo, grupo, unidade, periodicidade, natureza, metodologia,
                                fonte_id)
            VALUES (%(nome)s, %(titulo)s, %(grupo)s, %(unidade)s, %(periodicidade)s, %(natureza)s,
                    %(metodologia)s, (SELECT id FROM fontes WHERE nome = %(fonte)s))
            ON CONFLICT (nome) DO UPDATE SET
                titulo = EXCLUDED.titulo, grupo = EXCLUDED.grupo, unidade = EXCLUDED.unidade,
                periodicidade = EXCLUDED.periodicidade, natureza = EXCLUDED.natureza,
                metodologia = EXCLUDED.metodologia, fonte_id = EXCLUDED.fonte_id,
                atualizado_em = now()
            """,
            {**serie, "fonte": fonte["nome"]},
        )
        cursor.executemany(
            """
            INSERT INTO indicadores (nome, data, valor) VALUES (%s, %s, %s)
            ON CONFLICT (nome, data) DO UPDATE SET valor = EXCLUDED.valor
            """,
            [(serie["nome"], dia, valor) for dia, valor in valores.items()],
        )
    return len(valores)


# --- Banco Central ----------------------------------------------------------

def coletar_bcb(conexao: psycopg.Connection, fonte: dict) -> tuple[int, list[Item]]:
    fim = date.today()
    inicio = fim - timedelta(days=760)
    total = 0
    for serie in fonte["series"]:
        dados = baixar(
            f"{fonte['url']}bcdata.sgs.{serie['codigo']}/dados?formato=json"
            f"&dataInicial={inicio:%d/%m/%Y}&dataFinal={fim:%d/%m/%Y}"
        )
        total += gravar_serie(
            conexao, fonte, {"grupo": "economia", "natureza": "oficial", **serie}, ler_bcb(dados)
        )
    return total, []


def ler_bcb(dados: bytes) -> dict[date, Decimal]:
    try:
        lidos = {
            datetime.strptime(linha["data"], "%d/%m/%Y").date(): Decimal(linha["valor"])
            for linha in json.loads(dados)
        }
    except (ValueError, KeyError, TypeError, InvalidOperation) as erro:
        raise ErroColeta("Resposta inesperada do Banco Central.") from erro
    # A taxa de juros vem repetida até a próxima reunião: datas futuras não são fatos.
    return {dia: valor for dia, valor in lidos.items() if dia <= date.today()}


# --- Importações (Comex Stat) -----------------------------------------------

def coletar_importacoes(conexao: psycopg.Connection, fonte: dict) -> tuple[int, list[Item]]:
    try:
        ultimo = json.loads(baixar(f"{fonte['url']}/dates/updated"))["data"]
        fim = date(int(ultimo["year"]), int(ultimo["monthNumber"]), 1)
    except (ValueError, KeyError, TypeError) as erro:
        raise ErroColeta("Resposta inesperada do Comex Stat.") from erro
    meses = fim.year * 12 + fim.month - 1 - (MESES_DE_IMPORTACAO - 1)
    inicio = date(meses // 12, meses % 12 + 1, 1)
    # Com um período que não vai de janeiro a dezembro, a API devolve só os meses que existem
    # em todos os anos. Por isso, pede anos inteiros e descarta o que sobra.
    total = 0
    for nivel in dict.fromkeys(produto["nivel"] for produto in fonte["produtos"]):
        produtos = [p for p in fonte["produtos"] if p["nivel"] == nivel]
        lidos = ler_importacoes(
            baixar(fonte["url"], corpo={
                "flow": "import", "monthDetail": True,
                "period": {"from": f"{inicio.year}-01", "to": f"{fim.year}-12"},
                "filters": [{"filter": nivel, "values": [p["codigo"] for p in produtos]}],
                "details": [nivel], "metrics": ["metricFOB", "metricKG"],
            }),
            nivel,
        )
        for produto in produtos:
            valores = lidos.get(produto["codigo"], {})
            for sufixo, unidade, posicao in (("usd", "US$ FOB", 0), ("kg", "kg", 1)):
                total += gravar_serie(
                    conexao, fonte,
                    {"nome": f"importacao_{produto['codigo']}_{sufixo}",
                     "titulo": f"Importação de {produto['titulo']}", "grupo": "importacao",
                     "unidade": unidade, "periodicidade": "mensal", "natureza": "oficial",
                     "metodologia": f"Comex Stat, código {produto['codigo']}. {produto['nota']}"},
                    {mes: par[posicao] for mes, par in valores.items() if inicio <= mes <= fim},
                )
    return total, []


CODIGOS_COMEX = {"ncm": "coNcm", "heading": "headingCode", "subHeading": "subHeadingCode"}


def ler_importacoes(dados: bytes, nivel: str) -> dict[str, dict[date, tuple[Decimal, Decimal]]]:
    try:
        series: dict[str, dict] = {}
        for linha in json.loads(dados)["data"]["list"]:
            mes = date(int(linha["year"]), int(linha["monthNumber"]), 1)
            series.setdefault(linha[CODIGOS_COMEX[nivel]], {})[mes] = (
                Decimal(linha["metricFOB"]), Decimal(linha["metricKG"])
            )
    except (ValueError, KeyError, TypeError, InvalidOperation) as erro:
        raise ErroColeta("Resposta inesperada do Comex Stat.") from erro
    return series


# --- Associações do setor ---------------------------------------------------

def _decimal(texto: str) -> Decimal:
    return Decimal(texto.replace(".", "").replace(",", "."))


def coletar_sindan(conexao: psycopg.Connection, fonte: dict) -> tuple[int, list[Item]]:
    faturamento, caes_e_gatos = ler_sindan(baixar(fonte["url"]))
    base = {"grupo": "saude_animal", "periodicidade": "anual", "natureza": "estimativa",
            "metodologia": "Levantamento do Sindan com a indústria de saúde animal, todas as "
                           "espécies. Não inclui farmácias de manipulação."}
    return gravar_serie(
        conexao, fonte,
        {**base, "nome": "sindan_faturamento", "unidade": "R$ bilhões",
         "titulo": "Faturamento da indústria de saúde animal"}, faturamento,
    ) + gravar_serie(
        conexao, fonte,
        {**base, "nome": "sindan_caes_gatos", "unidade": "% do faturamento",
         "titulo": "Participação de cães e gatos na saúde animal"}, caes_e_gatos,
    ), []


def ler_sindan(dados: bytes) -> tuple[dict[date, Decimal], dict[date, Decimal]]:
    achadas: dict[str, dict[date, Decimal]] = {}
    for tabela in BeautifulSoup(dados, "html.parser").find_all("table"):
        linhas = [[" ".join(c.get_text(" ").split()) for c in linha.find_all(["th", "td"])]
                  for linha in tabela.find_all("tr")]
        for coluna in ("Faturamento", "Cães e gatos"):
            cabecalho = next((li for li in linhas if li and li[0] == "Ano"), [])
            posicao = next((i for i, c in enumerate(cabecalho) if c.startswith(coluna)), None)
            if posicao is None:
                continue
            achadas[coluna] = {
                date(int(li[0]), 12, 31): _decimal(li[posicao].rstrip("%"))
                for li in linhas
                if len(li) > posicao and re.fullmatch(r"20\d{2}", li[0])
                and re.fullmatch(r"[\d.,]+%?", li[posicao])
            }
    if not achadas.get("Faturamento") or not achadas.get("Cães e gatos"):
        raise ErroColeta("As tabelas do Sindan mudaram de formato.")
    return achadas["Faturamento"], achadas["Cães e gatos"]


def coletar_abf(conexao: psycopg.Connection, fonte: dict) -> tuple[int, list[Item]]:
    total = 0
    for nome, (titulo, unidade, valor) in ler_abf(baixar(fonte["url"])).items():
        anterior = conexao.execute(
            "SELECT data, valor FROM indicadores WHERE nome = %s ORDER BY data DESC LIMIT 1", (nome,)
        ).fetchone()
        # Sem período informado, a data é a da leitura; só um número novo gera outro ponto.
        dia = anterior[0] if anterior and anterior[1] == valor else date.today()
        total += gravar_serie(
            conexao, fonte,
            {"nome": nome, "titulo": titulo, "unidade": unidade, "grupo": "franquias",
             "periodicidade": "nao_informada", "natureza": "estimativa",
             "metodologia": "Pesquisa da ABF com todo o franchising, não só o setor pet. A página "
                            "não informa o período; a data é a da leitura."},
            {dia: valor},
        )
    return total, []


def ler_abf(dados: bytes) -> dict[str, tuple[str, str, Decimal]]:
    texto = " ".join(BeautifulSoup(dados, "html.parser").get_text(" ").split())
    achado = re.search(
        r"R\$ ([\d.,]+) Bilh[õo]es em faturamento ([\d.]+) Opera[çc][õo]es ([\d.]+) Redes", texto, re.I
    )
    if not achado:
        raise ErroColeta("Os números da ABF mudaram de formato.")
    return {
        "abf_faturamento": ("Faturamento das franquias no Brasil", "R$ bilhões", _decimal(achado[1])),
        "abf_operacoes": ("Unidades de franquia no Brasil", "unidades", _decimal(achado[2])),
        "abf_redes": ("Redes de franquia no Brasil", "redes", _decimal(achado[3])),
    }


# --- Escassez (openFDA) -----------------------------------------------------

def coletar_escassez(conexao: psycopg.Connection, fonte: dict) -> tuple[int, list[Item]]:
    registros: list[dict] = []
    while True:
        try:
            pagina = json.loads(baixar(f"{fonte['url']}&limit=1000&skip={len(registros)}"))
            total = pagina["meta"]["results"]["total"]
            registros += pagina["results"]
        except (ValueError, KeyError, TypeError) as erro:
            raise ErroColeta("Resposta inesperada da openFDA.") from erro
        if len(registros) >= total or not pagina["results"]:
            break
    produtos = ler_escassez(registros)
    return len(produtos), gravar_escassez(conexao, fonte, produtos)


def ler_escassez(registros: list[dict]) -> list[dict]:
    """Reúne as apresentações de cada produto."""
    produtos: dict[str, dict] = {}
    for r in registros:
        nome = " ".join(r["generic_name"].split())
        desde, revisado = _data_fda(r.get("initial_posting_date")), _data_fda(r.get("update_date"))
        p = produtos.setdefault(normalizar_texto(nome), {
            "chave": normalizar_texto(nome), "produto": nome, "apresentacoes": 0,
            "motivos": set(), "desde": desde, "revisado_em": revisado})
        p["apresentacoes"] += 1
        p["desde"] = min(filter(None, (p["desde"], desde)), default=None)
        p["revisado_em"] = max(filter(None, (p["revisado_em"], revisado)), default=None)
        if r.get("shortage_reason"):
            p["motivos"].add(r["shortage_reason"])
    if not produtos:
        raise ErroColeta("A openFDA não devolveu produtos em falta.")
    return [{**p, "motivo": "; ".join(sorted(p["motivos"])) or None} for p in produtos.values()]


def _data_fda(texto: str | None) -> date | None:
    try:
        return datetime.strptime(texto or "", "%m/%d/%Y").date()
    except ValueError:
        return None


def gravar_escassez(
    conexao: psycopg.Connection, fonte: dict, produtos: list[dict]
) -> list[Item]:
    anteriores = dict(conexao.execute("SELECT chave, situacao FROM escassez").fetchall())
    with conexao.transaction(), conexao.cursor() as cursor:
        cursor.executemany(
            """
            INSERT INTO escassez (chave, produto, situacao, motivo, apresentacoes, desde, revisado_em)
            VALUES (%(chave)s, %(produto)s, 'em_falta', %(motivo)s, %(apresentacoes)s, %(desde)s,
                    %(revisado_em)s)
            ON CONFLICT (chave) DO UPDATE SET
                situacao = 'em_falta', motivo = EXCLUDED.motivo, desde = EXCLUDED.desde,
                apresentacoes = EXCLUDED.apresentacoes, revisado_em = EXCLUDED.revisado_em,
                ultima_vista = CURRENT_DATE
            """,
            [{k: v for k, v in p.items() if k != "motivos"} for p in produtos],
        )
        encerradas = [
            linha[0] for linha in cursor.execute(
                "UPDATE escassez SET situacao = 'encerrada'"
                " WHERE situacao = 'em_falta' AND chave <> ALL(%s) RETURNING chave",
                ([p["chave"] for p in produtos],),
            ).fetchall()
        ]
    if not anteriores:
        return []
    novas = [p["chave"] for p in produtos if anteriores.get(p["chave"]) != "em_falta"]
    veterinarios = {linha[0]: linha[1] for linha in conexao.execute(_ESCASSEZ_VETERINARIA)}
    hoje = f"{date.today():%d/%m/%Y}"
    return [
        Item(
            titulo=f"FDA: {'falta de' if chave in novas else 'fim da falta de'} "
                   f"{veterinarios[chave]} nos EUA ({hoje})",
            url=fonte["url_publica"],
            conteudo="A substância faz parte do catálogo veterinário da Wedgewood. O aviso vale "
                     "para o mercado dos EUA e não prova falta no Brasil.",
            chave=chave,
        )
        for chave in [*novas, *encerradas] if chave in veterinarios
    ][:MAXIMO_DE_EVENTOS]


# Só interessa a falta de substâncias que uma farmácia veterinária manipula. O catálogo da
# Wedgewood, a maior dos EUA, serve de referência.
_ESCASSEZ_VETERINARIA = """
    SELECT e.chave, min(e.produto) AS produto, min(e.situacao) AS situacao,
           min(e.motivo) AS motivo, min(e.desde) AS desde, max(e.revisado_em) AS revisado_em,
           string_agg(DISTINCT p.nome, ', ') AS substancias
    FROM escassez e JOIN produtos p ON p.grupo = 'substancia' AND p.situacao = 'no_site'
         AND length(p.chave) > 4 AND ' ' || e.chave || ' ' LIKE '% ' || p.chave || ' %'
    GROUP BY e.chave ORDER BY e.chave
"""


COLETORES = {
    "bcb": coletar_bcb,
    "importacoes": coletar_importacoes,
    "sindan": coletar_sindan,
    "abf": coletar_abf,
    "escassez": coletar_escassez,
}


# --- Leitura ----------------------------------------------------------------

def listar_series(conexao: psycopg.Connection) -> list[dict]:
    """Cada série com o último valor, o de um ano antes e os pontos para o gráfico."""
    return conexao.execute(
        """
        SELECT s.nome, s.titulo, s.grupo, s.unidade, s.periodicidade, s.natureza, s.metodologia,
               s.atualizado_em, f.nome AS fonte, f.url, u.data, u.valor, a.data AS data_antes,
               round((u.valor / nullif(a.valor, 0) - 1) * 100, 1) AS variacao,
               (SELECT jsonb_agg(jsonb_build_array(p.data, p.valor) ORDER BY p.data)
                FROM (SELECT data, valor FROM indicadores WHERE nome = s.nome
                      ORDER BY data DESC LIMIT 60) p) AS pontos
        FROM series s LEFT JOIN fontes f ON f.id = s.fonte_id
        JOIN LATERAL (SELECT data, valor FROM indicadores WHERE nome = s.nome
                      ORDER BY data DESC LIMIT 1) u ON TRUE
        LEFT JOIN LATERAL (SELECT data, valor FROM indicadores WHERE nome = s.nome
                             AND data BETWEEN u.data - 375 AND u.data - 355
                           ORDER BY abs(u.data - 365 - data) LIMIT 1) a ON TRUE
        ORDER BY s.grupo, s.titulo, s.unidade
        """
    ).fetchall()


def listar_escassez(conexao: psycopg.Connection) -> list[dict]:
    return conexao.execute(_ESCASSEZ_VETERINARIA).fetchall()


def _numero(valor: Decimal) -> str:
    casas = 0 if abs(valor) >= 1000 else 2
    return f"{valor:,.{casas}f}".replace(",", " ").replace(".", ",").replace(" ", ".")


def _com_unidade(valor: Decimal, unidade: str) -> str:
    """'R$ bilhões' -> 'R$ 12,86 bilhões'; '% ao ano' -> '13,75% ao ano'."""
    if unidade.startswith("%"):
        return f"{_numero(valor)}{unidade}"
    moeda, _, resto = unidade.partition(" ")
    if moeda.endswith("$"):
        return f"{moeda} {_numero(valor)} {resto}"
    return f"{_numero(valor)} {unidade}"


def texto_mercado(conexao: psycopg.Connection) -> str | None:
    series = [s for s in listar_series(conexao) if s["nome"] != "dolar"]
    if not series:
        return None
    partes = []
    for s in series:
        # Taxas já são percentuais: a "variação da variação" confundiria.
        variacao = s["variacao"] if not s["unidade"].startswith("%") else None
        partes.append(
            f"{s['titulo']}: {_com_unidade(s['valor'], s['unidade'])} em {s['data']:%d/%m/%Y}"
            + (f", {variacao:+.1f}% em um ano".replace(".", ",") if variacao is not None else "")
            + f" ({'dado oficial' if s['natureza'] == 'oficial' else 'estimativa do setor'})"
        )
    return (
        "Contexto do mercado. Importações são mensais e não separam uso humano de veterinário, "
        "salvo quando indicado; um mês isolado oscila muito. " + "; ".join(partes) + "."
    )


def texto_escassez(conexao: psycopg.Connection) -> str | None:
    faltas = [e for e in listar_escassez(conexao) if e["situacao"] == "em_falta"]
    if not faltas:
        return None
    lista = "; ".join(
        e["produto"] + (f", desde {e['desde']:%d/%m/%Y}" if e["desde"] else "") for e in faltas
    )
    return (
        f"A FDA lista {len(faltas)} medicamentos em falta nos EUA cuja substância também está no "
        f"catálogo veterinário da Wedgewood: {lista}. O aviso vale para os EUA. Não prova falta no "
        "Brasil, mas pode pressionar o preço do insumo importado."
    )


PANORAMAS = (
    ("sindan", "Panorama do mercado: economia, importações e saúde animal", "mercado",
     texto_mercado),
    ("escassez", "Panorama do abastecimento: substâncias em falta nos EUA", "suprimentos",
     texto_escassez),
)
