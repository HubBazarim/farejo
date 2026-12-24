"""Análises calculadas a partir dos dados coletados, sem IA.

Cada função devolve os números e, junto, o que eles não provam. Os cálculos estão descritos em
docs/metodologia.md. 'conexao' usa sempre dict_row.
"""

import math
import re
from datetime import date, timedelta

import psycopg

from src import expansao, indicadores
from src.classificacao import REGRAS
from src.coletores import normalizar_texto

# Abaixo disto, a diferença entre dois períodos é quase sempre acaso.
MINIMO_PARA_TENDENCIA = 5
ANOS_DE_ABERTURAS = 12

# --- Formas farmacêuticas ------------------------------------------------------

# A primeira regra que servir define a forma. Cada empresa usa os próprios nomes, e a referência
# do exterior usa inglês; sem um nome comum, a comparação acusaria diferenças que não existem.
FORMAS = tuple(
    (nome, re.compile(padrao)) for nome, padrao in (
        ("Floral", r"\bflora(?:l|is)\b"),
        ("Homeopatia", r"homeopat|globulo"),
        ("Gel transdérmico", r"transderm"),
        ("Otológico", r"\botic\b|otologic|\bear\b"),
        ("Oftálmico", r"ophthalmic|oftalmic|colirio"),
        ("Injetável", r"inject|injet"),
        ("Nasal ou inalatório", r"\bnasal\b|inhal"),
        ("Supositório ou enema", r"sup+osit|enema|\brectal\b"),
        ("Filme oral", r"filme oral|oral film"),
        ("Pour-on", r"\bpour on\b"),
        ("Biscoito ou petisco", r"biscoit|petisco|\bchew(?:able)?\b"),
        ("Comprimido", r"tablet|comprimid|\btabs?\b"),
        ("Cápsula", r"capsul"),
        ("Pasta oral", r"\bpastas? (?:ora|aromat)|\boral paste\b"),
        ("Xarope", r"xarope|syrup"),
        ("Calda, sopa ou sorvete", r"\bcalda\b|\bsopa\b|sorvete"),
        ("Pó ou sachê", r"\bpos?\b|sache|\boral powder\b|\btopical powder\b"),
        ("Suspensão", r"suspens"),
        ("Espuma ou mousse", r"espuma|mousse"),
        ("Spray", r"\bsprays?\b"),
        ("Xampu", r"shampoo|xampu"),
        ("Condicionador", r"condicionador|conditioner"),
        ("Lenço ou algodão", r"\blenco|algodao"),
        ("Loção ou emulsão", r"locao|locoes|lotion|emuls"),
        ("Pomada", r"pomada|ointment"),
        ("Creme", r"\bcremes?\b|\bcream\b"),
        ("Gel", r"\bgel\b|\bgeis\b"),
        ("Solução ou gotas", r"soluc|solution|\bgotas\b"),
    )
)


def padronizar_forma(nome: str) -> str | None:
    alvo = normalizar_texto(nome)
    return next((forma for forma, padrao in FORMAS if padrao.search(alvo)), None)


def formas(conexao: psycopg.Connection) -> dict:
    """Quem anuncia cada forma no Brasil e em quantos produtos ela aparece no exterior."""
    empresas: dict[str, dict] = {}
    matriz = {nome: {"forma": nome, "empresas": {}, "produtos_exterior": 0} for nome, _ in FORMAS}
    fora: list[dict] = []
    for item in conexao.execute(
        """
        SELECT c.nome AS empresa, minha(c.nome) AS propria, p.nome
        FROM produtos p JOIN concorrentes c ON c.id = p.empresa_id
        WHERE p.grupo = 'forma_farmaceutica' AND p.situacao = 'no_site'
        ORDER BY NOT minha(c.nome), c.nome, p.nome
        """
    ).fetchall():
        empresas.setdefault(item["empresa"], {"nome": item["empresa"], "propria": item["propria"]})
        forma = padronizar_forma(item["nome"])
        if forma:
            matriz[forma]["empresas"].setdefault(item["empresa"], []).append(item["nome"])
        else:
            fora.append({"empresa": item["empresa"], "nome": item["nome"]})
    exterior = conexao.execute(
        """
        SELECT c.nome, p.detalhes FROM produtos p JOIN concorrentes c ON c.id = p.empresa_id
        WHERE p.grupo = 'substancia' AND p.situacao = 'no_site' AND p.detalhes IS NOT NULL
        """
    ).fetchall()
    for produto in exterior:
        # Um produto com três tipos de cápsula conta uma vez em "Cápsula".
        for forma in {padronizar_forma(nome) for nome in produto["detalhes"].split(", ")} - {None}:
            matriz[forma]["produtos_exterior"] += 1

    proprias = {nome for nome, e in empresas.items() if e["propria"]}
    linhas = [m for m in matriz.values() if m["empresas"] or m["produtos_exterior"]]
    for linha in linhas:
        linha["rivais"] = sorted(linha["empresas"].keys() - proprias)
        linha["propria"] = bool(linha["empresas"].keys() & proprias)
    return {
        "empresas": list(empresas.values()),
        "formas": linhas,
        # Só faz sentido falar em lacuna quando o próprio catálogo foi lido.
        "so_concorrentes": sorted(
            (m for m in linhas if proprias and m["rivais"] and not m["propria"]),
            key=lambda m: (-len(m["rivais"]), m["forma"]),
        ),
        "so_propria": [m for m in linhas if m["propria"] and not m["rivais"]],
        "nao_classificadas": fora,
        "referencia_exterior": {"empresas": sorted({p["nome"] for p in exterior}),
                                "produtos": len(exterior)},
        "limites": "A lista mostra o que cada site anuncia. Uma forma ausente pode ser feita e "
                   "não divulgada: confirme antes de tratar como lacuna.",
    }


# --- Comparativo -----------------------------------------------------------------

METODOS = {
    "abertas": "Lojas abertas na lista de unidades do site da rede, contadas pelo Farejo.",
    "anunciadas": "Lojas marcadas como “em breve” no site. Não entram em abertas.",
    "unidades_declaradas": "Número informado pela própria rede ao Portal do Franchising, na data "
                           "indicada. Pode incluir contratos assinados.",
    "registros_mapa": "Registros ativos no MAPA, com CNPJ regular, em que o nome da marca "
                      "aparece. Franquia registrada com outro nome fica de fora: é um mínimo.",
    "aberturas": "Ano de abertura do CNPJ dos registros ativos hoje. Quem fechou não aparece.",
    "formas": "Formas farmacêuticas anunciadas no site, com nomes padronizados.",
    "eventos_90_dias": "Acontecimentos dos últimos 90 dias publicados pela empresa ou que a citam.",
}


def comparativo(conexao: psycopg.Connection) -> dict:
    redes = {r["nome"]: r for r in expansao.comparar_redes(conexao)}
    anunciadas: dict[str, int] = {}
    for linha in formas(conexao)["formas"]:
        for empresa in linha["empresas"]:
            anunciadas[empresa] = anunciadas.get(empresa, 0) + 1
    empresas = conexao.execute(
        """
        SELECT c.id, c.nome, c.tipo, c.site, minha(c.nome) AS propria,
               (SELECT count(*) FROM estabelecimentos e
                WHERE e.empresa_id = c.id AND e.situacao = 'ativo'
                  AND coalesce(e.situacao_cadastral, 'ativa') = 'ativa') AS registros_mapa,
               (SELECT coalesce(jsonb_object_agg(a.ano, a.total), '{}') FROM (
                    SELECT extract(year FROM e.empresa_aberta_em)::int AS ano, count(*) AS total
                    FROM estabelecimentos e
                    WHERE e.empresa_id = c.id AND e.situacao = 'ativo'
                      AND coalesce(e.situacao_cadastral, 'ativa') = 'ativa'
                      AND e.empresa_aberta_em IS NOT NULL
                    GROUP BY 1) a) AS aberturas,
               (SELECT jsonb_build_object('itens', count(*), 'menor', min(p.preco),
                                          'maior', max(p.preco))
                FROM produtos p WHERE p.empresa_id = c.id AND p.situacao = 'no_site'
                  AND p.preco IS NOT NULL) AS precos,
               (SELECT count(*) FROM vagas v WHERE v.empresa_id = c.id
                  AND v.publicada_em >= CURRENT_DATE - 90) AS vagas_90_dias,
               count(e.id) AS eventos_90_dias, max(e.relevancia) AS maior_relevancia
        FROM concorrentes c
        LEFT JOIN evento_empresas l ON l.empresa_id = c.id
        LEFT JOIN eventos e ON e.id = l.evento_id AND e.tipo = 'acontecimento'
             AND e.validacao <> 'descartado'
             AND coalesce(e.publicado_em, e.coletado_em) >= now() - interval '90 days'
        WHERE c.ativo AND c.tipo <> 'referencia_global'
        GROUP BY c.id ORDER BY NOT minha(c.nome), c.nome
        """
    ).fetchall()
    campos = ("abertas", "anunciadas", "novas", "cidades", "estados", "cidades_em_comum",
              "mapeada_desde", "url_unidades", "unidades_declaradas", "declarado_em", "url_perfil",
              "investimento_minimo")
    for empresa in empresas:
        rede = redes.get(empresa["nome"], {})
        # Zero loja lida é diferente de lista de lojas nunca lida.
        sem_lista = not rede.get("mapeada_desde")
        empresa |= {
            campo: None if sem_lista and campo in campos[:6] else rede.get(campo)
            for campo in campos
        }
        empresa["formas"] = anunciadas.get(empresa["nome"])
        if not empresa["precos"]["itens"]:
            empresa["precos"] = None
    return {"empresas": empresas, "metodos": METODOS}


# --- Tendências --------------------------------------------------------------------

def sentido(atual: int, anterior: int) -> str:
    """Só chama de alta ou queda o que passa da oscilação comum em contagens pequenas."""
    if atual + anterior < MINIMO_PARA_TENDENCIA:
        return "poucos_dados"
    if abs(atual - anterior) <= 1.645 * math.sqrt(atual + anterior):
        return "estavel"
    return "alta" if atual > anterior else "queda"


def tendencias(conexao: psycopg.Connection, temas: list[dict], dias: int = 30) -> dict:
    hoje = date.today()
    inicio, base = hoje - timedelta(days=dias), hoje - timedelta(days=2 * dias)
    fontes = conexao.execute(
        """
        SELECT f.id, f.nome, f.pais, f.cobertura_desde,
               coalesce(f.cobertura_desde <= %s, FALSE) AS comparavel
        FROM fontes f
        WHERE f.ativa AND EXISTS (SELECT 1 FROM eventos e
                                  WHERE e.fonte_id = f.id AND e.tipo = 'acontecimento'
                                    AND e.publicado_em IS NOT NULL)
        ORDER BY f.nome
        """,
        (base,),
    ).fetchall()
    contagens = {
        (linha["tema"], linha["brasil"]): linha for linha in conexao.execute(
            """
            WITH lidos AS (
                SELECT e.id, f.pais = 'BR' AS brasil,
                       (e.publicado_em AT TIME ZONE 'UTC')::date > %(inicio)s AS atual,
                       coalesce(f.cobertura_desde <= %(base)s, FALSE) AS comparavel
                FROM eventos e JOIN fontes f ON f.id = e.fonte_id
                WHERE e.tipo = 'acontecimento' AND e.validacao <> 'descartado'
                  AND (e.publicado_em AT TIME ZONE 'UTC')::date > %(base)s
                  AND (e.publicado_em AT TIME ZONE 'UTC')::date <= %(hoje)s
            )
            -- Tema vazio: o total do período, que ajuda a ler os demais.
            SELECT coalesce(t.tema, '') AS tema, l.brasil,
                   count(DISTINCT l.id) FILTER (WHERE l.atual AND l.comparavel) AS atual,
                   count(DISTINCT l.id) FILTER (WHERE NOT l.atual AND l.comparavel) AS anterior,
                   count(DISTINCT l.id) FILTER (WHERE l.atual AND NOT l.comparavel)
                       AS sem_comparacao
            FROM lidos l LEFT JOIN evento_temas t ON t.evento_id = l.id
            GROUP BY GROUPING SETS ((t.tema, l.brasil), (l.brasil))
            HAVING GROUPING(t.tema) = 1 OR t.tema IS NOT NULL
            """,
            {"inicio": inicio, "base": base, "hoje": hoje},
        )
    }
    vazio = {"atual": 0, "anterior": 0, "sem_comparacao": 0}

    def ler(tema: str, brasil: bool) -> dict:
        numeros = {campo: contagens.get((tema, brasil), vazio)[campo] for campo in vazio}
        ha_base = any(f["comparavel"] and (f["pais"] == "BR") == brasil for f in fontes)
        return {**numeros, "sentido": sentido(numeros["atual"], numeros["anterior"])
                if ha_base else "sem_base"}

    linhas = [
        {"tema": t["nome"], "area": t["area"], "brasil": ler(t["nome"], True),
         "exterior": ler(t["nome"], False)}
        for t in temas
    ]
    linhas.sort(key=lambda t: -sum(
        t[onde][campo] for onde in ("brasil", "exterior") for campo in ("atual", "sem_comparacao")
    ))
    return {
        "dias": dias, "inicio": inicio + timedelta(days=1), "base": base + timedelta(days=1),
        "fim": hoje, "temas": linhas,
        "total": {"brasil": ler("", True), "exterior": ler("", False)},
        "fontes": fontes,
        "limites": "Conta publicações coletadas, não a importância do tema no mercado. Só compara "
                   "fontes lidas sem lacunas nos dois períodos.",
    }


# --- Regulatório ---------------------------------------------------------------------

def regulatorio(conexao: psycopg.Connection) -> dict:
    def contar(coluna: str) -> list[dict]:
        # 'coluna' é sempre um texto fixo desta função.
        return conexao.execute(
            f"SELECT d.{coluna} AS nome, count(*) AS total FROM documentos d"
            " JOIN eventos e ON e.id = d.evento_id WHERE e.validacao <> 'descartado'"
            f" GROUP BY {coluna} ORDER BY total DESC, nome"
        ).fetchall()

    documentos = """
        SELECT e.id, e.titulo, e.url, e.publicado_em, d.orgao, d.numero, d.natureza, d.situacao,
               d.vigencia_em, d.inicio_em, d.prazo_em, d.prazo_em - CURRENT_DATE AS dias_restantes,
               d.regra, e.relevancia, e.relevancia_motivos, e.areas, f.pais
        FROM documentos d JOIN eventos e ON e.id = d.evento_id AND e.validacao <> 'descartado'
        JOIN fontes f ON f.id = e.fonte_id
    """
    return {
        "por_natureza": contar("natureza"),
        "por_situacao": contar("situacao"),
        "por_orgao": contar("orgao"),
        # Um documento pode afetar mais de uma área: a soma passa do total de documentos.
        "por_area": conexao.execute(
            """
            SELECT a.area AS nome, count(*) AS total
            FROM documentos d JOIN eventos e ON e.id = d.evento_id, unnest(e.areas) AS a (area)
            WHERE e.validacao <> 'descartado'
            GROUP BY a.area ORDER BY total DESC, nome
            """
        ).fetchall(),
        "total": conexao.execute(
            "SELECT count(*) AS n FROM documentos d JOIN eventos e ON e.id = d.evento_id"
            " WHERE e.validacao <> 'descartado'"
        ).fetchone()["n"],
        "por_mes": conexao.execute(
            """
            SELECT to_char(m, 'YYYY-MM') AS mes, count(d.evento_id) AS total
            FROM generate_series(date_trunc('month', CURRENT_DATE::timestamp) - interval '11 months',
                                 CURRENT_DATE, interval '1 month') AS m
            LEFT JOIN eventos e ON date_trunc('month', e.publicado_em AT TIME ZONE 'UTC') = m
                AND e.validacao <> 'descartado'
            LEFT JOIN documentos d ON d.evento_id = e.id
            GROUP BY m ORDER BY m
            """
        ).fetchall(),
        "prazos_abertos": conexao.execute(
            documentos + " WHERE d.situacao = 'em_consulta' ORDER BY d.prazo_em, e.id"
        ).fetchall(),
        "propostas": conexao.execute(
            documentos + " WHERE d.natureza IN ('proposta', 'consulta_publica')"
                         " ORDER BY e.publicado_em DESC NULLS LAST, e.id DESC"
        ).fetchall(),
        "de_fora": conexao.execute(
            documentos + " WHERE f.pais <> 'BR' AND d.natureza = ANY(%s)"
                         " ORDER BY e.publicado_em DESC NULLS LAST, e.id DESC", (list(REGRAS),)
        ).fetchall(),
        "sem_efeito": conexao.execute(
            documentos.replace("SELECT e.id,", "SELECT d.revogado_por, e.id,", 1)
            + " WHERE d.situacao = 'revogada' ORDER BY e.id"
        ).fetchall(),
        "destaques": conexao.execute(
            documentos + " WHERE e.relevancia >= 4"
                         " ORDER BY e.relevancia DESC, e.publicado_em DESC NULLS LAST LIMIT 10"
        ).fetchall(),
        "normas": conexao.execute(
            """
            SELECT n.tipo || ' ' || n.numero || '/' || n.ano AS norma, n.situacao, n.evidencia,
                   n.evidencia_evento, count(l.evento_id) AS documentos,
                   max(e.publicado_em) AS ultima_citacao
            FROM normas n JOIN documento_normas l ON l.norma_id = n.id
            JOIN eventos e ON e.id = l.evento_id WHERE e.validacao <> 'descartado'
            GROUP BY n.id ORDER BY documentos DESC, n.ano DESC, n.numero
            """
        ).fetchall(),
        "limites": "A situação sai do texto dos documentos coletados. “Publicada” quer dizer que "
                   "não foi encontrada revogação aqui, e não que a vigência foi confirmada.",
    }


# --- Exterior ----------------------------------------------------------------------------

def internacional(conexao: psycopg.Connection) -> dict:
    quadro = formas(conexao)
    exterior = "f.pais <> 'BR'"
    return {
        "formas": sorted(
            ({"forma": m["forma"], "produtos_exterior": m["produtos_exterior"],
              "redes_no_brasil": sorted(m["empresas"]), "propria": m["propria"]}
             for m in quadro["formas"] if m["produtos_exterior"]),
            key=lambda m: -m["produtos_exterior"],
        ),
        "referencia": quadro["referencia_exterior"],
        "novidades": _novidades(conexao),
        "faltas": indicadores.listar_escassez(conexao),
        "temas": conexao.execute(
            f"""
            SELECT t.tema, count(*) AS eventos, max(e.publicado_em) AS ultimo
            FROM evento_temas t JOIN eventos e ON e.id = t.evento_id
            JOIN fontes f ON f.id = e.fonte_id
            WHERE {exterior} AND e.validacao <> 'descartado'
            GROUP BY t.tema ORDER BY eventos DESC, t.tema
            """
        ).fetchall(),
        "evidencias": conexao.execute(
            "SELECT evidencia AS nome, count(*) AS total FROM estudos GROUP BY 1 ORDER BY 2 DESC"
        ).fetchall(),
        "eventos": conexao.execute(
            f"""
            SELECT e.id, e.titulo, e.url, e.publicado_em, e.categoria, f.nome AS fonte, f.pais,
                   e.relevancia, e.relevancia_motivos, s.evidencia, s.especies
            FROM eventos e JOIN fontes f ON f.id = e.fonte_id
            LEFT JOIN estudos s ON s.evento_id = e.id
            WHERE {exterior} AND e.tipo = 'acontecimento' AND e.validacao <> 'descartado'
            ORDER BY e.relevancia DESC NULLS LAST, e.publicado_em DESC NULLS LAST, e.id LIMIT 20
            """
        ).fetchall(),
        "limites": "A referência de formas é o catálogo de uma única empresa dos EUA. As faltas "
                   "valem para os EUA. Estudos não autorizam uso clínico.",
    }


def _novidades(conexao: psycopg.Connection) -> list[dict]:
    """O que entrou e o que saiu do catálogo das referências de fora, desde a primeira leitura."""
    referencias = conexao.execute(
        """
        SELECT c.id, c.nome AS empresa, min(p.primeira_vista) AS desde, max(p.ultima_vista) AS lido_em,
               count(*) FILTER (WHERE p.situacao = 'no_site') AS itens
        FROM produtos p JOIN concorrentes c ON c.id = p.empresa_id
        WHERE c.ativo AND c.tipo = 'referencia_global' GROUP BY c.id ORDER BY c.nome
        """
    ).fetchall()
    for r in referencias:
        mudaram = conexao.execute(
            """
            SELECT nome, url, situacao,
                   CASE WHEN situacao = 'no_site' THEN primeira_vista ELSE ultima_vista END AS quando
            FROM produtos
            WHERE empresa_id = %s AND (situacao = 'removido' OR primeira_vista > %s)
            ORDER BY quando DESC, nome
            """,
            (r.pop("id"), r["desde"]),
        ).fetchall()
        r["entraram"] = [m for m in mudaram if m["situacao"] == "no_site"]
        r["sairam"] = [m for m in mudaram if m["situacao"] == "removido"]
    return referencias


# --- Evolução ---------------------------------------------------------------------------------

def evolucao(conexao: psycopg.Connection) -> dict:
    ano = date.today().year
    return {
        "aberturas": conexao.execute(
            """
            SELECT a.ano,
                   count(e.id) FILTER (WHERE e.tipo = 'rede') AS redes,
                   count(e.id) FILTER (WHERE e.tipo = 'veterinaria') AS veterinarias,
                   count(e.id) FILTER (WHERE e.tipo = 'mista') AS mistas
            FROM generate_series(%s::int, %s::int) AS a (ano)
            LEFT JOIN estabelecimentos e ON extract(year FROM e.empresa_aberta_em) = a.ano
                 AND e.situacao = 'ativo' AND coalesce(e.situacao_cadastral, 'ativa') = 'ativa'
            GROUP BY a.ano ORDER BY a.ano
            """,
            (ano - ANOS_DE_ABERTURAS + 1, ano),
        ).fetchall(),
        "clinicas": conexao.execute(
            """
            -- Só cidades com dado nos dois anos: a lista do IBGE muda, e isso não é crescimento.
            SELECT coalesce(uf, 'Brasil') AS uf, sum(clinicas_antes)::int AS antes,
                   sum(clinicas)::int AS agora, count(*) AS municipios,
                   round((sum(clinicas) * 1.0 / nullif(sum(clinicas_antes), 0) - 1) * 100, 1)
                       AS variacao
            FROM municipios WHERE clinicas IS NOT NULL AND clinicas_antes IS NOT NULL
            GROUP BY ROLLUP (uf) ORDER BY uf IS NOT NULL, agora DESC
            """
        ).fetchall(),
        "periodo_clinicas": conexao.execute(
            "SELECT max(ano_antes) AS antes, max(ano_clinicas) AS agora FROM municipios"
        ).fetchone(),
        "series": indicadores.listar_series(conexao),
        "limites": "As aberturas contam só quem está ativo hoje: anos antigos parecem menores do "
                   f"que foram. {ano} ainda não terminou, e registros novos demoram a aparecer.",
    }
