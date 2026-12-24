"""Dados das telas do dashboard: indicadores, alertas, mapa, busca global e ficha do evento.

Só leitura. Cada indicador sai com definição, origem e período, para que a tela não precise
inventar explicação. 'conexao' usa sempre dict_row.
"""

import unicodedata
from datetime import date, timedelta

import psycopg

from src import inteligencia, operacao, territorio

SEMANAS = 12
# Publicação mais antiga que isto deixa de ser alerta e passa a ser consulta.
VALIDADE_DO_ALERTA = 90
RELEVANCIA_DE_ALERTA = 4
PRAZO_CURTO = 15
POR_GRUPO = 6

# A data do acontecimento é a de publicação; sem ela, vale a da coleta.
DIA = "(coalesce(e.publicado_em AT TIME ZONE 'UTC', e.coletado_em AT TIME ZONE 'America/Sao_Paulo'))::date"
VALIDO = "e.tipo = 'acontecimento' AND e.validacao <> 'descartado'"

_COM_ACENTO = "áàâãäéèêëíìîïóòôõöúùûüçñ"
_SEM_ACENTO = "aaaaaeeeeiiiiooooouuuucn"


def sem_acento(texto: str) -> str:
    """Mesma regra de 'sql_sem_acento', para o termo digitado."""
    return texto.strip().lower().translate(str.maketrans(_COM_ACENTO, _SEM_ACENTO))


def sql_sem_acento(coluna: str) -> str:
    """'coluna' é sempre um texto fixo do código, nunca algo digitado."""
    return f"translate(lower({coluna}), '{_COM_ACENTO}', '{_SEM_ACENTO}')"


# --- Painel executivo ----------------------------------------------------------------

def painel(conexao: psycopg.Connection, temas: list[dict], dias: int) -> dict:
    hoje = date.today()
    inicio = hoje - timedelta(days=dias - 1)
    totais = conexao.execute(
        f"""
        SELECT count(*) AS todos, min({DIA}) AS desde,
               count(*) FILTER (WHERE {DIA} >= %(inicio)s) AS novos,
               count(*) FILTER (WHERE {DIA} >= %(inicio)s AND e.relevancia >= 4) AS relevantes,
               count(*) FILTER (WHERE {DIA} >= %(inicio)s AND d.evento_id IS NOT NULL)
                   AS regulatorios,
               count(*) FILTER (WHERE s.evento_id IS NOT NULL) AS estudos,
               count(*) FILTER (WHERE {DIA} >= %(inicio)s AND s.evento_id IS NOT NULL)
                   AS estudos_novos,
               count(*) FILTER (WHERE {DIA} >= %(inicio)s AND f.pais <> 'BR') AS exterior
        FROM eventos e JOIN fontes f ON f.id = e.fonte_id
        LEFT JOIN documentos d ON d.evento_id = e.id
        LEFT JOIN estudos s ON s.evento_id = e.id
        WHERE {VALIDO}
        """,
        {"inicio": inicio},
    ).fetchone()
    redes = conexao.execute(
        """
        SELECT (SELECT count(*) FROM concorrentes WHERE ativo AND NOT minha(nome)) AS empresas,
               count(DISTINCT r.nome) AS mapeadas,
               count(u.id) FILTER (WHERE u.situacao = 'aberta') AS abertas,
               count(u.id) FILTER (WHERE u.situacao = 'anunciada') AS anunciadas,
               min(r.mapeada_desde) AS desde
        FROM redes r LEFT JOIN unidades u ON u.rede = r.nome
        WHERE NOT minha(r.nome) AND r.mapeada_desde IS NOT NULL
        """
    ).fetchone()
    fontes = conexao.execute(
        """
        SELECT count(*) AS total,
               count(*) FILTER (WHERE u.status = 'sucesso') AS funcionando,
               max(u.finalizada_em) AS ultima
        FROM fontes f LEFT JOIN LATERAL (
            SELECT status, finalizada_em FROM execucoes x
            WHERE x.fonte_id = f.id AND x.tipo = 'coleta' ORDER BY x.id DESC LIMIT 1) u ON TRUE
        WHERE f.ativa
        """
    ).fetchone()
    quadro = territorio.carregar(conexao)
    formas = inteligencia.formas(conexao)["so_concorrentes"]
    avisos = alertas(conexao)
    comparacao = inteligencia.tendencias(conexao, temas, dias)["total"]
    comparaveis = {
        campo: comparacao["brasil"][campo] + comparacao["exterior"][campo]
        for campo in ("atual", "anterior")
    }
    periodo = f"últimos {dias} dias"

    def indicador(valor: object, definicao: str, origem: str, quando: str, **extra: object) -> dict:
        return {"valor": valor, "definicao": definicao, "origem": origem, "periodo": quando, **extra}

    return {
        "dias": dias, "inicio": inicio, "fim": hoje,
        "indicadores": {
            "eventos": indicador(
                totais["todos"], "Acontecimentos guardados, sem repetição e sem os panoramas "
                "calculados pelo Farejo.", "Todas as fontes de publicações",
                f"desde {totais['desde']:%d/%m/%Y}" if totais["desde"] else "sem coleta"),
            "novos": indicador(
                totais["novos"], "Acontecimentos publicados no período. Sem data de publicação, "
                "vale a da coleta.", "Todas as fontes de publicações", periodo,
                comparacao={**comparaveis, "sentido": inteligencia.sentido(
                    comparaveis["atual"], comparaveis["anterior"])}),
            "relevantes": indicador(
                totais["relevantes"], "Acontecimentos do período com nota 4 ou 5 de relevância.",
                "Regra de relevância do Farejo", periodo),
            "alertas": indicador(
                len(avisos["itens"]), "Itens que pedem leitura: nota alta, prazo aberto ou fonte com "
                "problema.", "Regra de alertas do Farejo",
                f"últimos {VALIDADE_DO_ALERTA} dias", criticos=avisos["criticos"]),
            "concorrentes": indicador(
                redes["empresas"], "Empresas acompanhadas, no Brasil e no exterior.",
                "Catálogo de fontes", "hoje", com_lista=redes["mapeadas"]),
            "unidades": indicador(
                redes["abertas"], "Lojas abertas nas listas públicas das redes"
                f"{' concorrentes' if quadro.empresa else ''}. "
                "Lojas “em breve” são contadas à parte.", "Sites das redes",
                "última coleta", anunciadas=redes["anunciadas"], redes=redes["mapeadas"]),
            "regulatorio": indicador(
                totais["regulatorios"], "Documentos e avisos de órgãos reguladores.",
                "MAPA e FDA", periodo),
            "estudos": indicador(
                totais["estudos_novos"], "Estudos científicos sobre fórmulas veterinárias.",
                "PubMed", periodo, em_um_ano=totais["estudos"]),
            "exterior": indicador(
                totais["exterior"], "Acontecimentos de fontes de fora do Brasil.",
                "Fontes dos EUA e internacionais", periodo),
            "oportunidades": indicador(
                min(len(quadro.novas), territorio.INVESTIGAR) if quadro.neutro else len(quadro.novas),
                (f"As {territorio.INVESTIGAR} primeiras do índice neutro. {quadro.aviso} "
                 if quadro.neutro else
                 f"Cidades sem unidade da {quadro.empresa} e com porte para investigar. ")
                + "É hipótese, não recomendação de abertura.", "IBGE, MAPA e sites das redes",
                "última coleta", formas=len(formas)),
            "fontes": indicador(
                fontes["funcionando"], "Fontes que responderam por completo na última coleta.",
                "Registro de execuções", "última coleta", total=fontes["total"],
                ultima=fontes["ultima"]),
        },
        "semanas": semanas(conexao),
        "alertas": avisos["itens"][:5],
    }


def semanas(conexao: psycopg.Connection, total: int = SEMANAS) -> list[dict]:
    """Publicações por semana e quantas fontes já eram lidas nela.

    Sem a segunda contagem, uma fonte que entrou no mês passado pareceria uma alta do mercado.
    """
    segunda = date.today() - timedelta(days=date.today().weekday())
    return conexao.execute(
        f"""
        WITH lidas AS (
            SELECT f.id, f.cobertura_desde FROM fontes f
            WHERE f.ativa AND f.cobertura_desde IS NOT NULL
        )
        SELECT s::date AS semana, (s + interval '6 days')::date AS fim,
               coalesce((SELECT jsonb_object_agg(c.categoria, c.total) FROM (
                   SELECT e.categoria, count(*) AS total FROM eventos e
                   WHERE {VALIDO} AND e.publicado_em IS NOT NULL
                     AND {DIA} BETWEEN s::date AND s::date + 6
                   GROUP BY e.categoria) c), '{{}}') AS categorias,
               (SELECT count(*) FROM lidas WHERE cobertura_desde <= s::date) AS fontes_lidas,
               (SELECT count(*) FROM lidas) AS fontes
        FROM generate_series(%s::timestamp, %s::timestamp, interval '7 days') AS s ORDER BY s
        """,
        (segunda - timedelta(weeks=total - 1), segunda),
    ).fetchall()


# --- Alertas --------------------------------------------------------------------------

def alertas(conexao: psycopg.Connection) -> dict:
    """Um alerta por assunto. Documentos do mesmo órgão com o mesmo prazo viram um só."""
    linhas = conexao.execute(
        f"""
        SELECT e.id, e.titulo, e.categoria, e.relevancia, e.relevancia_motivos, e.publicado_em,
               e.coletado_em, f.nome AS fonte, d.orgao, d.prazo_em, d.situacao,
               d.prazo_em - CURRENT_DATE AS dias_restantes
        FROM eventos e JOIN fontes f ON f.id = e.fonte_id
        LEFT JOIN documentos d ON d.evento_id = e.id
        WHERE {VALIDO} AND coalesce(d.situacao, '') <> 'revogada'
          AND (d.situacao = 'em_consulta'
               OR (e.relevancia >= %s AND {DIA} >= CURRENT_DATE - %s))
        -- Com a mesma nota, a proposta aberta representa os documentos que falam do prazo dela.
        ORDER BY e.relevancia DESC NULLS LAST, (d.situacao = 'em_consulta') DESC NULLS LAST,
                 {DIA} DESC, e.id
        """,
        (RELEVANCIA_DE_ALERTA, VALIDADE_DO_ALERTA),
    ).fetchall()
    itens: list[dict] = []
    por_prazo: dict[tuple, dict] = {}
    for linha in linhas:
        aberto = linha["situacao"] == "em_consulta"
        curto = aberto and linha["dias_restantes"] <= PRAZO_CURTO
        chave = (linha["orgao"], linha["prazo_em"]) if linha["prazo_em"] else None
        if chave in por_prazo:
            por_prazo[chave]["relacionados"].append({"id": linha["id"], "titulo": linha["titulo"]})
            continue
        item = {
            "chave": f"evento:{linha['id']}",
            "tipo": "prazo" if aberto else "acontecimento",
            "nivel": "critico" if curto or linha["relevancia"] == 5 else "alto",
            "evento_id": linha["id"], "titulo": linha["titulo"], "categoria": linha["categoria"],
            "fonte": linha["fonte"], "relevancia": linha["relevancia"],
            "publicado_em": linha["publicado_em"], "coletado_em": linha["coletado_em"],
            "prazo_em": linha["prazo_em"] if aberto else None,
            "dias_restantes": linha["dias_restantes"] if aberto else None,
            "motivo": "; ".join(linha["relevancia_motivos"]), "relacionados": [],
        }
        if chave:
            por_prazo[chave] = item
        itens.append(item)
    for fonte in conexao.execute(
        """
        SELECT f.id, f.nome, f.categoria, u.status, u.mensagem_erro, u.iniciada_em, u.id AS execucao
        FROM fontes f JOIN LATERAL (
            SELECT * FROM execucoes x WHERE x.fonte_id = f.id AND x.tipo = 'coleta'
            ORDER BY x.id DESC LIMIT 1) u ON TRUE
        WHERE f.ativa AND u.status IN ('falha', 'parcial') ORDER BY f.nome
        """
    ).fetchall():
        itens.append({
            # A chave não muda enquanto a fonte segue com o mesmo problema: um aviso só.
            "chave": f"fonte:{fonte['id']}:{fonte['status']}", "tipo": "fonte",
            "nivel": "critico" if fonte["status"] == "falha" else "alto", "evento_id": None,
            "titulo": f"{fonte['nome']}: "
                      + ("não respondeu" if fonte["status"] == "falha" else "leitura incompleta"),
            "categoria": fonte["categoria"], "fonte": fonte["nome"], "relevancia": None,
            "publicado_em": None, "coletado_em": fonte["iniciada_em"], "prazo_em": None,
            "dias_restantes": None, "motivo": fonte["mensagem_erro"] or "", "relacionados": [],
        })
    itens += [
        {"chave": a["chave"], "tipo": "operacao", "nivel": "alto" if a["tipo"] == "backup" else "critico",
         "evento_id": None, "titulo": a["titulo"], "categoria": None, "fonte": None,
         "relevancia": None, "publicado_em": None, "coletado_em": a["ultima"], "prazo_em": None,
         "dias_restantes": None, "motivo": a["motivo"], "relacionados": []}
        for a in operacao.avisos(conexao)
    ]
    itens.sort(key=lambda a: a["nivel"] != "critico")
    return {
        "itens": itens,
        "criticos": sum(a["nivel"] == "critico" for a in itens),
        "regra": f"Entram acontecimentos com nota {RELEVANCIA_DE_ALERTA} ou 5 dos últimos "
                 f"{VALIDADE_DO_ALERTA} dias, consultas públicas abertas, fontes com problema "
                 f"e coleta interrompida, ou coleta ou backup parado há mais de {operacao.PRAZO_EM_DIAS} dias. É crítico: "
                 f"nota 5, prazo de até {PRAZO_CURTO} dias, fonte sem resposta e coleta interrompida ou atrasada.",
    }


# --- Mapa -----------------------------------------------------------------------------

# O ranking neutro tem milhares de cidades: no mapa, elas esconderiam as lojas.
CIDADES_NO_MAPA = 400


def mapa(conexao: psycopg.Connection) -> dict:
    """Cidades com loja de rede ou no ranking, com a posição para desenhar."""
    quadro = territorio.carregar(conexao)
    lojas: dict[int, dict] = {}
    for linha in conexao.execute(
        """
        SELECT u.municipio, u.rede, count(*) FILTER (WHERE u.situacao = 'aberta') AS abertas,
               count(*) FILTER (WHERE u.situacao = 'anunciada') AS anunciadas
        FROM unidades u WHERE u.situacao <> 'removida' AND u.municipio IS NOT NULL
        GROUP BY u.municipio, u.rede ORDER BY u.rede
        """
    ).fetchall():
        lojas.setdefault(linha["municipio"], {})[linha["rede"]] = [
            linha["abertas"], linha["anunciadas"]]
    campos = ("codigo", "nome", "uf", "latitude", "longitude", "clinicas", "populacao", "proprias",
              "proprias_em_breve", "rivais", "anunciadas", "concorrentes")
    return {
        "cidades": [
            {campo: c[campo] for campo in campos}
            | {"indice": c.get("indice"), "posicao": c.get("posicao"),
               "redes": lojas.get(c["codigo"], {})}
            for c in quadro.cidades.values()
            if (c["codigo"] in lojas or 0 < c.get("posicao", 0) <= CIDADES_NO_MAPA)
            and c["latitude"] is not None
        ],
        "estados": quadro.estados(),
        "redes": conexao.execute(
            """
            SELECT r.nome, minha(r.nome) AS propria, r.mapeada_desde,
                   count(u.id) FILTER (WHERE u.situacao <> 'removida' AND u.municipio IS NULL)
                       AS sem_cidade
            FROM redes r LEFT JOIN unidades u ON u.rede = r.nome
            WHERE r.mapeada_desde IS NOT NULL GROUP BY r.nome ORDER BY minha(r.nome) DESC, r.nome
            """
        ).fetchall(),
        "limites": "Só aparecem redes com lista pública de lojas. Não encontrar um concorrente em "
                   "uma cidade não prova que ele não esteja lá."
                   + (f" O mapa mostra as {CIDADES_NO_MAPA} primeiras do ranking; as outras estão na "
                      "lista." if len(quadro.novas) > CIDADES_NO_MAPA else ""),
    }


# --- Busca global ------------------------------------------------------------------------

def buscar(conexao: psycopg.Connection, termo: str) -> dict:
    """Cada registro aparece em um grupo só, sempre apontando para a ficha original."""
    alvo = {"alvo": sem_acento(termo), "limite": POR_GRUPO}

    def contem(*colunas: str) -> str:
        juntas = " || ' ' || ".join(f"coalesce({c}, '')" for c in colunas)
        return f"strpos({sql_sem_acento(juntas)}, %(alvo)s) > 0"

    def procurar(consulta: str) -> tuple[int, list[dict]]:
        # 'consulta' é sempre um texto fixo desta função.
        linhas = conexao.execute(
            f"SELECT *, count(*) OVER () AS total FROM ({consulta}) q LIMIT %(limite)s", alvo
        ).fetchall()
        total = linhas[0]["total"] if linhas else 0
        return total, [{k: v for k, v in linha.items() if k != "total"} for linha in linhas]

    eventos = f"""
        SELECT e.id, e.titulo AS nome, f.nome AS detalhe, e.publicado_em AS data
        FROM eventos e JOIN fontes f ON f.id = e.fonte_id
        LEFT JOIN estudos s ON s.evento_id = e.id LEFT JOIN documentos d ON d.evento_id = e.id
        WHERE {VALIDO} AND {contem("e.titulo", "e.conteudo")} AND %s
        ORDER BY strpos({sql_sem_acento("e.titulo")}, %(alvo)s) = 0,
                 coalesce(e.publicado_em, e.coletado_em) DESC, e.id DESC
    """
    consultas_por_grupo = {
        "empresas": f"""
            SELECT c.id, c.nome, c.tipo AS detalhe, minha(c.nome) AS propria FROM concorrentes c
            WHERE c.ativo AND {contem("c.nome", "c.site")} ORDER BY NOT minha(c.nome), c.nome
        """,
        "cidades": f"""
            SELECT m.codigo AS id, m.nome || ' (' || m.uf || ')' AS nome, m.populacao,
                   m.regiao_imediata AS detalhe
            FROM municipios m WHERE {contem("m.nome")}
            ORDER BY {sql_sem_acento("m.nome")} <> %(alvo)s, m.populacao DESC NULLS LAST, m.codigo
        """,
        "noticias": eventos.replace("%s", "s.evento_id IS NULL AND d.evento_id IS NULL"),
        "documentos": eventos.replace("%s", "d.evento_id IS NOT NULL"),
        "estudos": eventos.replace("%s", "s.evento_id IS NOT NULL AND d.evento_id IS NULL"),
        "briefings": f"""
            SELECT b.id, b.titulo AS nome, b.periodo_fim AS data FROM briefings b
            WHERE {contem("b.titulo", "b.conteudo_md")} ORDER BY b.periodo_fim DESC, b.id DESC
        """,
        "fontes": f"""
            SELECT f.id, f.nome, f.url AS detalhe FROM fontes f
            WHERE f.ativa AND {contem("f.nome", "f.url", "f.orgao")} ORDER BY f.nome
        """,
    }
    grupos = []
    for nome, consulta in consultas_por_grupo.items():
        total, itens = procurar(consulta)
        if total:
            grupos.append({"grupo": nome, "total": total, "itens": itens})
    return {"termo": termo.strip(), "total": sum(g["total"] for g in grupos), "grupos": grupos}


# --- Eventos -------------------------------------------------------------------------------

def filtros(conexao: psycopg.Connection) -> dict:
    """Opções dos filtros. Só entram valores que existem nos dados."""
    return {
        "concorrentes": conexao.execute(
            "SELECT id, nome FROM concorrentes WHERE ativo AND NOT minha(nome) ORDER BY nome"
        ).fetchall(),
        "fontes": conexao.execute(
            f"""
            SELECT f.id, f.nome, f.categoria, count(*) AS eventos
            FROM fontes f JOIN eventos e ON e.fonte_id = f.id
            WHERE {VALIDO} GROUP BY f.id ORDER BY f.nome
            """
        ).fetchall(),
        "paises": [linha["pais"] for linha in conexao.execute(
            f"""
            SELECT DISTINCT f.pais FROM fontes f JOIN eventos e ON e.fonte_id = f.id
            WHERE {VALIDO} ORDER BY f.pais
            """
        )],
        "cidades": conexao.execute(
            f"""
            SELECT m.codigo, m.nome, m.uf, count(*) AS eventos
            FROM evento_cidades l JOIN municipios m ON m.codigo = l.municipio
            JOIN eventos e ON e.id = l.evento_id WHERE {VALIDO}
            GROUP BY m.codigo ORDER BY m.nome, m.uf
            """
        ).fetchall(),
    }


def evento(conexao: psycopg.Connection, evento_id: int) -> dict | None:
    """Ficha completa: o que a fonte disse, como foi classificado e a que está ligado."""
    ficha = conexao.execute(
        """
        SELECT e.id, e.titulo, e.conteudo, e.url, e.categoria, e.tipo, e.publicado_em,
               e.coletado_em, e.atualizado_em, e.exportado_em, e.validacao, e.validacao_nota,
               e.validacao_em, e.relevancia,
               e.relevancia_motivos, e.areas, f.id AS fonte_id, f.nome AS fonte, f.pais,
               f.origem, f.metodo, f.url AS fonte_url
        FROM eventos e JOIN fontes f ON f.id = e.fonte_id WHERE e.id = %s
        """,
        (evento_id,),
    ).fetchone()
    if ficha is None:
        return None

    def ler(consulta: str) -> list[dict]:
        return conexao.execute(consulta, (evento_id,)).fetchall()

    def um(consulta: str) -> dict | None:
        return conexao.execute(consulta, (evento_id,)).fetchone()

    return {
        **ficha,
        "temas": ler("SELECT tema, onde FROM evento_temas WHERE evento_id = %s"
                     " ORDER BY onde = 'texto', tema"),
        "empresas": ler("SELECT c.id, c.nome, l.motivo FROM evento_empresas l"
                        " JOIN concorrentes c ON c.id = l.empresa_id"
                        " WHERE l.evento_id = %s ORDER BY c.nome"),
        "cidades": ler("SELECT m.codigo, m.nome, m.uf, l.motivo FROM evento_cidades l"
                       " JOIN municipios m ON m.codigo = l.municipio"
                       " WHERE l.evento_id = %s ORDER BY m.nome"),
        "documento": um("SELECT orgao, numero, natureza, situacao, vigencia_em, inicio_em, prazo_em,"
                        " regra, revogado_por FROM documentos WHERE evento_id = %s"),
        "normas": ler("SELECT n.tipo || ' ' || n.numero || '/' || n.ano AS norma, n.situacao,"
                      " n.evidencia FROM documento_normas l JOIN normas n ON n.id = l.norma_id"
                      " WHERE l.evento_id = %s ORDER BY n.ano DESC, n.numero"),
        "estudo": um("SELECT pmid, doi, revista, autores, instituicao, tipos, objetivo, metodologia,"
                     " resultados, conclusao, limitacoes, evidencia, evidencia_regra, especies"
                     " FROM estudos WHERE evento_id = %s"),
        "inpi": um("SELECT tipo, numero, nome, titulares, classes, situacao"
                   " FROM processos_inpi WHERE evento_id = %s"),
        "mudanca": um("SELECT p.tipo, p.url, m.percebida_em, m.comparada_com, m.trechos, m.valores"
                      " FROM mudancas_pagina m JOIN paginas p ON p.id = m.pagina_id"
                      " JOIN eventos e ON e.hash_dedup = m.hash_dedup WHERE e.id = %s"),
        "resumo": um("SELECT r.briefing_id, r.resumo, r.por_que_importa, r.leitura,"
                     " b.periodo_fim, b.empresa FROM resumos r JOIN briefings b ON b.id = r.briefing_id"
                     " WHERE r.evento_id = %s ORDER BY r.briefing_id DESC LIMIT 1"),
        "analises": ler("SELECT i.id, i.briefing_id, b.titulo AS briefing, b.empresa, i.o_que_mudou,"
                        " i.por_que_importa, i.acao_recomendada, i.area_dona, i.prioridade,"
                        " i.confianca, i.o_que_aconteceu, i.oportunidade, i.ameaca, i.hipotese"
                        " FROM insights i JOIN briefings b ON b.id = i.briefing_id"
                        " WHERE i.evento_id = %s ORDER BY b.periodo_fim DESC, i.id"),
    }


# --- Portfólio e inovação ---------------------------------------------------------------------

def inovacao(conexao: psycopg.Connection) -> dict:
    return {
        "estudos": conexao.execute(
            f"""
            SELECT e.id, e.titulo, e.url, e.publicado_em, e.relevancia, s.pmid, s.doi, s.revista,
                   s.evidencia, s.especies
            FROM estudos s JOIN eventos e ON e.id = s.evento_id WHERE {VALIDO}
            ORDER BY e.publicado_em DESC NULLS LAST, e.id DESC
            """
        ).fetchall(),
        "especies": conexao.execute(
            f"""
            SELECT coalesce(x.especie, '') AS especie, count(*) AS estudos
            FROM estudos s JOIN eventos e ON e.id = s.evento_id
            LEFT JOIN LATERAL unnest(s.especies) AS x (especie) ON TRUE
            WHERE {VALIDO} GROUP BY x.especie ORDER BY x.especie IS NULL, estudos DESC, x.especie
            """
        ).fetchall(),
        "evidencias": conexao.execute(
            f"""
            SELECT s.evidencia AS nome, count(*) AS total FROM estudos s
            JOIN eventos e ON e.id = s.evento_id WHERE {VALIDO} GROUP BY 1 ORDER BY 2 DESC, 1
            """
        ).fetchall(),
        "inpi": conexao.execute(
            f"""
            SELECT e.id, e.url, e.publicado_em, p.tipo, p.numero, p.nome, p.titulares, p.classes,
                   p.situacao, e.relevancia
            FROM processos_inpi p JOIN eventos e ON e.id = p.evento_id WHERE {VALIDO}
            ORDER BY e.publicado_em DESC NULLS LAST, e.id DESC
            """
        ).fetchall(),
        # Doze meses, por mês e por origem, para o mapa de calor e a divisão por país.
        "temas": conexao.execute(
            f"""
            SELECT t.tema, to_char({DIA}, 'YYYY-MM') AS mes, f.pais, count(*) AS eventos
            FROM evento_temas t JOIN eventos e ON e.id = t.evento_id
            JOIN fontes f ON f.id = e.fonte_id
            WHERE {VALIDO} AND e.publicado_em IS NOT NULL
              AND {DIA} >= date_trunc('month', CURRENT_DATE) - interval '11 months'
            GROUP BY 1, 2, 3 ORDER BY 1, 2, 3
            """
        ).fetchall(),
    }


# --- Comunicação -----------------------------------------------------------------------------------

def comunicacao(conexao: psycopg.Connection) -> dict:
    """O que cada empresa publica nos próprios canais acompanhados."""
    return {
        "empresas": conexao.execute(
            f"""
            SELECT c.id, c.nome, c.tipo, c.site,
                   (SELECT coalesce(jsonb_agg(jsonb_build_object(
                                'nome', f.nome, 'url', f.url, 'metodo', f.metodo,
                                'ultima_publicacao', f.ultima_publicacao) ORDER BY f.nome), '[]')
                    FROM fontes f WHERE f.concorrente_id = c.id AND f.ativa) AS canais,
                   (SELECT max(f.ultima_publicacao) FROM fontes f
                    WHERE f.concorrente_id = c.id AND f.ativa) AS ultima_publicacao,
                   -- NULL: nenhum canal lido mostra a data de tudo o que a empresa publica.
                   (SELECT count(DISTINCT p.endereco)
                           FILTER (WHERE p.publicado_em >= CURRENT_DATE - 365)
                    FROM publicacoes p JOIN fontes f ON f.id = p.fonte_id
                    WHERE f.concorrente_id = c.id AND f.ativa
                    HAVING count(*) > 0) AS publicacoes_em_um_ano,
                   -- Só quando o site não mostra o ano inteiro.
                   (SELECT min(p.publicado_em)
                    FROM publicacoes p JOIN fontes f ON f.id = p.fonte_id
                    WHERE f.concorrente_id = c.id AND f.ativa
                    HAVING min(p.publicado_em) > CURRENT_DATE - 365) AS publicacoes_desde,
                   (SELECT count(*) FROM produtos p WHERE p.empresa_id = c.id
                      AND p.situacao = 'no_site' AND p.grupo = 'produto') AS produtos,
                   (SELECT count(*) FROM produtos p WHERE p.empresa_id = c.id
                      AND p.situacao = 'no_site' AND p.grupo = 'forma_farmaceutica') AS formas
            FROM concorrentes c WHERE c.ativo ORDER BY NOT minha(c.nome), c.nome
            """
        ).fetchall(),
        "publicacoes": conexao.execute(
            f"""
            SELECT e.id, e.titulo, e.url, e.publicado_em, e.coletado_em, c.id AS empresa_id,
                   c.nome AS empresa, f.nome AS fonte
            FROM eventos e JOIN fontes f ON f.id = e.fonte_id
            JOIN concorrentes c ON c.id = f.concorrente_id
            WHERE {VALIDO} ORDER BY coalesce(e.publicado_em, e.coletado_em) DESC, e.id DESC LIMIT 30
            """
        ).fetchall(),
        "limites": "Conta tudo o que saiu nos canais lidos pelo Farejo, e não só o que foi "
                   "guardado. “Não contado” quer dizer que o site não oferece uma lista com "
                   "datas, e não que a empresa parou. Empresa sem publicação aqui pode estar "
                   "ativa em redes sociais, que não são coletadas.",
    }


# --- Qualidade -----------------------------------------------------------------------------------

def qualidade(conexao: psycopg.Connection) -> dict:
    return conexao.execute(
        """
        SELECT count(*) AS eventos,
               count(*) FILTER (WHERE publicado_em IS NULL) AS sem_data,
               count(*) FILTER (WHERE validacao = 'nao_verificado') AS nao_verificados,
               count(*) FILTER (WHERE validacao = 'confirmado') AS confirmados,
               count(*) FILTER (WHERE validacao = 'divergente') AS divergentes,
               count(*) FILTER (WHERE validacao = 'descartado') AS descartados,
               count(*) FILTER (WHERE EXISTS (
                   SELECT 1 FROM eventos a
                   WHERE a.id < eventos.id AND a.fonte_id = eventos.fonte_id
                     AND a.titulo = eventos.titulo AND a.conteudo = eventos.conteudo
                     AND a.publicado_em = eventos.publicado_em)) AS repetidos,
               (SELECT count(*) FROM estabelecimentos) AS registros_mapa,
               (SELECT count(*) FROM estabelecimentos WHERE situacao <> 'ativo')
                   AS registros_cancelados,
               (SELECT count(*) FROM estabelecimentos WHERE situacao = 'ativo'
                  AND situacao_cadastral IN ('baixada', 'inapta', 'suspensa'))
                   AS registros_sem_cnpj_regular,
               (SELECT count(*) FROM documentos WHERE situacao = 'nao_identificada')
                   AS documentos_sem_situacao,
               (SELECT count(*) FROM normas WHERE situacao = 'nao_identificada')
                   AS normas_sem_situacao,
               (SELECT count(*) FROM municipios WHERE clinicas IS NULL) AS cidades_sem_clinicas,
               (SELECT count(*) FROM municipios) AS cidades,
               (SELECT count(*) FROM execucoes WHERE tipo = 'coleta' AND fonte_id IS NOT NULL)
                   AS leituras,
               (SELECT count(*) FROM execucoes WHERE tipo = 'coleta' AND fonte_id IS NOT NULL
                  AND status = 'sucesso') AS leituras_com_sucesso,
               (SELECT min(iniciada_em) FROM execucoes WHERE tipo = 'coleta') AS leituras_desde
        FROM eventos WHERE tipo = 'acontecimento'
        """
    ).fetchone()
