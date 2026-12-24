"""Consultas de leitura usadas pelo dashboard."""

import psycopg

from src import expansao, operacao, painel, territorio

EMPRESAS_DO_EVENTO = """
    (SELECT string_agg(c.nome, ', ' ORDER BY c.nome) FROM evento_empresas l
     JOIN concorrentes c ON c.id = l.empresa_id WHERE l.evento_id = e.id)
"""
CIDADES_DO_EVENTO = """
    (SELECT string_agg(m.nome || ' (' || m.uf || ')', ', ' ORDER BY m.nome)
     FROM evento_cidades l JOIN municipios m ON m.codigo = l.municipio WHERE l.evento_id = e.id)
"""
CAMPOS_INSIGHT = """
    i.id, i.briefing_id, i.o_que_mudou, i.por_que_importa, i.area_dona,
    i.acao_recomendada, i.prioridade, i.confianca, i.referencias, i.evento_id,
    i.o_que_aconteceu, i.envolvidos, i.oportunidade, i.ameaca, i.hipotese,
    e.titulo AS evento_titulo, e.relevancia, f.nome AS fonte
"""


def _com_evidencias(campo: str) -> str:
    """Uma lista do JSON importado, com os eventos citados em cada item. 'campo' é texto fixo."""
    return f"""
        (SELECT coalesce(jsonb_agg(r || jsonb_build_object('evidencias', (
                    SELECT jsonb_agg(jsonb_build_object('id', e.id, 'titulo', e.titulo,
                                                        'url', e.url) ORDER BY e.id)
                    FROM eventos e WHERE r->'eventos' @> to_jsonb(e.id)))
                    ORDER BY ordem), '[]')
         FROM jsonb_array_elements(coalesce(json_original->'{campo}', '[]'))
              WITH ORDINALITY AS t (r, ordem)) AS {campo}"""


def resumo(conexao: psycopg.Connection) -> dict:
    totais = conexao.execute(
        """
        SELECT count(*) AS eventos,
               count(*) FILTER (WHERE exportado_em IS NULL) AS nao_exportados,
               (SELECT count(*) FROM briefings) AS briefings,
               (SELECT max(finalizada_em) FROM execucoes
                 WHERE tipo = 'coleta' AND status = 'sucesso') AS ultima_coleta,
               -- Preenchido quando a coleta mais recente parou antes de chegar às fontes.
               (SELECT CASE WHEN fonte_id IS NULL AND status = 'falha' THEN mensagem_erro END
                 FROM execucoes WHERE tipo = 'coleta' ORDER BY id DESC LIMIT 1) AS coleta_interrompida,
               (SELECT max(finalizada_em) FROM execucoes
                 WHERE tipo = 'exportacao') AS ultima_exportacao,
               (SELECT max(importado_em) FROM briefings) AS ultima_importacao
        FROM eventos WHERE tipo = 'acontecimento' AND validacao <> 'descartado'
        """
    ).fetchone()
    categorias = conexao.execute(
        """
        SELECT categoria, count(*) AS total FROM eventos
        WHERE tipo = 'acontecimento' AND validacao <> 'descartado'
        GROUP BY categoria ORDER BY total DESC
        """
    ).fetchall()
    if not totais["coleta_interrompida"] and operacao.interrompida(conexao):
        totais["coleta_interrompida"] = "A coleta parou antes de terminar. Tente de novo."
    return {**totais, "categorias": categorias}


def listar_eventos(
    conexao: psycopg.Connection,
    busca: str | None,
    categoria: str | None,
    concorrente_id: int | None,
    situacao: str | None,
    dias: int | None,
    limite: int,
    pular: int,
    tipo: str = "acontecimento",
    relevancia: int | None = None,
    area: str | None = None,
    tema: str | None = None,
    ordem: str = "recentes",
    fonte: int | None = None,
    pais: str | None = None,
    uf: str | None = None,
    cidade: int | None = None,
    validacao: str | None = None,
) -> dict:
    filtros = ["e.tipo = %(tipo)s"]
    if relevancia:
        filtros.append("e.relevancia >= %(relevancia)s")
    if area:
        filtros.append("%(area)s = ANY(e.areas)")
    if tema:
        filtros.append(
            "EXISTS (SELECT 1 FROM evento_temas t"
            " WHERE t.evento_id = e.id AND t.tema = %(tema)s)"
        )
    if busca:
        filtros.append(
            f"strpos({painel.sql_sem_acento("e.titulo || ' ' || coalesce(e.conteudo, '')")},"
            " %(busca)s) > 0"
        )
    if categoria:
        filtros.append("e.categoria = %(categoria)s")
    if concorrente_id:
        filtros.append(
            "EXISTS (SELECT 1 FROM evento_empresas l"
            " WHERE l.evento_id = e.id AND l.empresa_id = %(concorrente_id)s)"
        )
    if fonte:
        filtros.append("e.fonte_id = %(fonte)s")
    if pais:
        filtros.append("f.pais = %(pais)s")
    if uf:
        filtros.append(
            "EXISTS (SELECT 1 FROM evento_cidades l JOIN municipios m ON m.codigo = l.municipio"
            " WHERE l.evento_id = e.id AND m.uf = %(uf)s)"
        )
    if cidade:
        filtros.append(
            "EXISTS (SELECT 1 FROM evento_cidades l"
            " WHERE l.evento_id = e.id AND l.municipio = %(cidade)s)"
        )
    # O descartado fica fora dos números; por isso, só aparece na lista quando é pedido.
    filtros.append("e.validacao = %(validacao)s" if validacao else "e.validacao <> 'descartado'")
    if situacao == "novos":
        filtros.append("e.exportado_em IS NULL")
    elif situacao == "exportados":
        filtros.append("e.exportado_em IS NOT NULL")
    if dias:
        filtros.append(
            "coalesce(e.publicado_em, e.coletado_em) >= now() - make_interval(days => %(dias)s)"
        )
    parametros = {
        "busca": busca and painel.sem_acento(busca),
        "categoria": categoria,
        "concorrente_id": concorrente_id,
        "dias": dias,
        "limite": limite,
        "pular": pular,
        "tipo": tipo,
        "relevancia": relevancia,
        "area": area,
        "tema": tema,
        "fonte": fonte,
        "pais": pais,
        "uf": uf,
        "cidade": cidade,
        "validacao": validacao,
    }
    ordenar = "e.relevancia DESC NULLS LAST, " if ordem == "relevantes" else ""
    # Só textos fixos deste módulo entram no SQL; os valores vão como parâmetros.
    onde = " AND ".join(filtros)
    total = conexao.execute(
        f"SELECT count(*) AS total FROM eventos e JOIN fontes f ON f.id = e.fonte_id"
        f" WHERE {onde}", parametros
    ).fetchone()["total"]
    itens = conexao.execute(
        f"""
        SELECT e.id, e.titulo, left(e.conteudo, 600) AS trecho, e.url, e.categoria,
               e.publicado_em, e.coletado_em, e.exportado_em, e.validacao, e.validacao_nota,
               f.pais,
               EXISTS (SELECT 1 FROM insights i WHERE i.evento_id = e.id) AS analisado,
               -- O resumo mais recente feito na análise, quando existe.
               (SELECT r.resumo FROM resumos r WHERE r.evento_id = e.id
                ORDER BY r.briefing_id DESC LIMIT 1) AS resumo,
               f.nome AS fonte, {EMPRESAS_DO_EVENTO} AS concorrente,
               {CIDADES_DO_EVENTO} AS cidades,
               e.relevancia, e.relevancia_motivos, e.areas,
               ARRAY(SELECT t.tema FROM evento_temas t WHERE t.evento_id = e.id
                     ORDER BY t.onde = 'texto', t.tema) AS temas,
               d.orgao, d.numero, d.natureza, d.situacao AS situacao_norma, d.vigencia_em,
               d.prazo_em, d.regra, s.evidencia, s.evidencia_regra, s.especies
        FROM eventos e
        JOIN fontes f ON f.id = e.fonte_id
        LEFT JOIN documentos d ON d.evento_id = e.id
        LEFT JOIN estudos s ON s.evento_id = e.id
        WHERE {onde}
        ORDER BY {ordenar}coalesce(e.publicado_em, e.coletado_em) DESC, e.id DESC
        LIMIT %(limite)s OFFSET %(pular)s
        """,
        parametros,
    ).fetchall()
    return {"total": total, "itens": itens}


def listar_briefings(conexao: psycopg.Connection) -> list[dict]:
    return conexao.execute(
        """
        SELECT b.id, b.titulo, b.periodo_inicio, b.periodo_fim, b.importado_em, b.empresa,
               b.empresa IS NOT DISTINCT FROM (SELECT empresa FROM minha_empresa) AS da_escolha,
               count(i.id) AS insights
        FROM briefings b LEFT JOIN insights i ON i.briefing_id = b.id
        GROUP BY b.id ORDER BY b.periodo_fim DESC, b.id DESC
        """
    ).fetchall()


def obter_briefing(conexao: psycopg.Connection, briefing_id: int) -> dict | None:
    briefing = conexao.execute(
        f"""
        SELECT id, titulo, periodo_inicio, periodo_fim, conteudo_md, importado_em, empresa, json_original,
               {_com_evidencias('respostas')}, {_com_evidencias('comparacao')}
        FROM briefings WHERE id = %s
        """,
        (briefing_id,),
    ).fetchone()
    if briefing is None:
        return None
    insights = conexao.execute(
        f"""
        SELECT {CAMPOS_INSIGHT}
        FROM insights i
        JOIN eventos e ON e.id = i.evento_id
        JOIN fontes f ON f.id = e.fonte_id
        WHERE i.briefing_id = %s
        ORDER BY array_position(ARRAY['alta', 'media', 'baixa'], i.prioridade), i.id
        """,
        (briefing_id,),
    ).fetchall()
    urls = {url for insight in insights for url in insight["referencias"]}
    titulos = {
        linha["url"]: linha["titulo"]
        for linha in conexao.execute(
            "SELECT url, titulo FROM eventos WHERE url = ANY(%s) ORDER BY id DESC", (list(urls),)
        )
    }
    for insight in insights:
        insight["referencias"] = [
            {"url": url, "titulo": titulos.get(url, url)} for url in insight["referencias"]
        ]
    resumos = conexao.execute(
        """
        SELECT r.evento_id, r.resumo, r.por_que_importa, r.leitura, e.titulo, e.url, e.categoria,
               e.publicado_em, e.coletado_em, e.relevancia, e.relevancia_motivos, f.nome AS fonte,
               f.pais
        FROM resumos r JOIN eventos e ON e.id = r.evento_id JOIN fontes f ON f.id = e.fonte_id
        WHERE r.briefing_id = %s
        ORDER BY e.relevancia DESC NULLS LAST, coalesce(e.publicado_em, e.coletado_em) DESC, e.id
        """,
        (briefing_id,),
    ).fetchall()
    citados = _eventos_citados(briefing.pop("json_original"))
    # De que arquivos a análise saiu: os lotes criados antes dela com os eventos citados.
    lotes = conexao.execute(
        """
        SELECT l.id, l.criado_em, count(*) AS citados,
               (SELECT count(*) FROM lote_eventos WHERE lote_id = l.id) AS total
        FROM lotes l JOIN lote_eventos e ON e.lote_id = l.id
        WHERE e.evento_id = ANY(%s) AND l.criado_em <= %s
        GROUP BY l.id ORDER BY l.id DESC LIMIT 5
        """,
        (sorted(citados), briefing["importado_em"]),
    ).fetchall()
    return {**briefing, "insights": insights, "resumos": resumos, "lotes": lotes}


def _eventos_citados(original: dict | None) -> set[int]:
    original = original or {}
    citados = {
        evento for campo in ("respostas", "battlecards", "comparacao")
        for item in original.get(campo, []) for evento in item["eventos"]
    }
    for insight in original.get("insights", []):
        citados.update([insight["evento_id"], *insight.get("eventos_relacionados", [])])
    return citados


def comparar_briefings(
    conexao: psycopg.Connection, atual_id: int, anterior_id: int
) -> dict | None:
    """O que cada briefing citou, por área, tema, empresa e acontecimento."""
    lidos = {
        linha["id"]: linha for linha in conexao.execute(
            "SELECT id, titulo, periodo_inicio, periodo_fim, empresa, json_original FROM briefings"
            " WHERE id = ANY(%s)", ([atual_id, anterior_id],)
        )
    }
    if len(lidos) != 2:
        return None
    citados = {id_: _eventos_citados(b.pop("json_original")) for id_, b in lidos.items()}
    agora, antes = citados[atual_id], citados[anterior_id]
    parametros = {"agora": sorted(agora), "antes": sorted(antes)}

    def contar(consulta: str) -> list[dict]:
        # 'consulta' é sempre um texto fixo desta função.
        return conexao.execute(
            f"""
            SELECT nome, count(*) FILTER (WHERE evento = ANY(%(agora)s)) AS agora,
                   count(*) FILTER (WHERE evento = ANY(%(antes)s)) AS antes
            FROM ({consulta}) AS c
            WHERE evento = ANY(%(agora)s) OR evento = ANY(%(antes)s)
            GROUP BY nome ORDER BY 2 DESC, 3 DESC, nome
            """,
            parametros,
        ).fetchall()

    eventos = conexao.execute(
        "SELECT id, titulo, url FROM eventos WHERE id = ANY(%s) ORDER BY relevancia DESC NULLS LAST,"
        " id DESC", (sorted(agora | antes),)
    ).fetchall()
    return {
        "atual": lidos[atual_id], "anterior": lidos[anterior_id],
        "areas": conexao.execute(
            """
            SELECT area_dona AS nome, count(*) FILTER (WHERE briefing_id = %(atual)s) AS agora,
                   count(*) FILTER (WHERE briefing_id = %(anterior)s) AS antes
            FROM insights WHERE briefing_id IN (%(atual)s, %(anterior)s)
            GROUP BY area_dona ORDER BY 2 DESC, 3 DESC, area_dona
            """,
            {"atual": atual_id, "anterior": anterior_id},
        ).fetchall(),
        "temas": contar("SELECT tema AS nome, evento_id AS evento FROM evento_temas"),
        "empresas": contar("SELECT c.nome, l.evento_id AS evento FROM evento_empresas l"
                           " JOIN concorrentes c ON c.id = l.empresa_id"),
        "nos_dois": [e for e in eventos if e["id"] in agora and e["id"] in antes],
        "so_atual": [e for e in eventos if e["id"] not in antes],
        "so_anterior": [e for e in eventos if e["id"] not in agora],
        "limites": "Compara os acontecimentos que cada análise citou. Um assunto citado menos vezes "
                   "pode só ter ficado fora do lote: isso não prova que perdeu força.",
    }


def listar_concorrentes(conexao: psycopg.Connection) -> list[dict]:
    """Traz, de cada concorrente, a atividade e o battlecard mais recente."""
    concorrentes = conexao.execute(
        """
        SELECT c.id, c.nome, c.tipo, c.site, count(e.id) AS eventos,
               max(e.publicado_em) AS ultimo_evento
        FROM concorrentes c
        LEFT JOIN evento_empresas l ON l.empresa_id = c.id
        LEFT JOIN eventos e ON e.id = l.evento_id AND e.validacao <> 'descartado'
        WHERE c.ativo AND NOT minha(c.nome)
        GROUP BY c.id ORDER BY eventos DESC, c.nome
        """
    ).fetchall()
    cartoes = conexao.execute(
        """
        SELECT DISTINCT ON (lower(cartao->>'concorrente'))
               lower(cartao->>'concorrente') AS chave, cartao, b.periodo_fim,
               (SELECT jsonb_agg(jsonb_build_object('id', e.id, 'titulo', e.titulo,
                                                    'url', e.url) ORDER BY e.id)
                FROM eventos e
                WHERE cartao->'eventos' @> to_jsonb(e.id)) AS evidencias
        FROM briefings b, jsonb_array_elements(b.json_original->'battlecards') AS cartao
        -- "Como responder" só serve à empresa para quem a análise foi feita.
        WHERE b.empresa IS NOT DISTINCT FROM (SELECT empresa FROM minha_empresa)
        ORDER BY lower(cartao->>'concorrente'), b.periodo_fim DESC, b.id DESC
        """
    ).fetchall()
    por_nome = {cartao.pop("chave"): cartao for cartao in cartoes}
    return [{**c, "battlecard": por_nome.get(c["nome"].lower())} for c in concorrentes]


def radar(conexao: psycopg.Connection) -> dict:
    """Respostas calculadas direto dos dados, sem IA, para o painel."""
    def ultimos(onde: str, limite: int) -> list[dict]:
        # 'onde' é sempre um texto fixo desta função.
        return conexao.execute(
            f"""
            SELECT e.titulo, e.url, e.publicado_em, e.coletado_em, f.nome AS fonte
            FROM eventos e JOIN fontes f ON f.id = e.fonte_id
            WHERE {painel.VALIDO} AND ({onde})
            ORDER BY coalesce(e.publicado_em, e.coletado_em) DESC, e.id DESC LIMIT %s
            """,
            (limite,),
        ).fetchall()

    quadro = territorio.carregar(conexao)
    return {
        "expansao": [quadro.resumo(c) for c in quadro.novas[:5]],
        "adensar": [quadro.resumo(c) for c in quadro.adensar[:3]],
        "redes": expansao.comparar_redes(conexao),
        "exterior": ultimos(
            """
            f.pais = 'US' OR EXISTS (
                SELECT 1 FROM evento_empresas l JOIN concorrentes c ON c.id = l.empresa_id
                WHERE l.evento_id = e.id AND c.tipo = 'referencia_global')
            """, 4),
        "formulas": ultimos("e.categoria = 'desenvolvimento'", 4),
        "dolar": expansao.dolar(conexao),
    }


def listar_historico(
    conexao: psycopg.Connection, tabela: str | None, limite: int, so_coletas: bool = False
) -> list[dict]:
    """O que mudou, quando e qual era o valor anterior.

    'so_coletas' deixa de fora o que é feito por pessoas: verificações, decisões e troca de empresa.
    """
    return conexao.execute(
        """
        SELECT h.id, h.tabela, h.campo, h.alterado_em,
               coalesce(u.rede || ': ' || u.nome, m.nome || ' (' || m.uf || ')', e.titulo,
                        c.nome || ': ' || p.nome, r.nome || ', ' || r.cidade, v.cargo,
                        n.tipo || ' ' || n.numero || '/' || n.ano,
                        CASE WHEN h.tabela = 'minha_empresa' THEN 'Minha empresa' END, o.sinal,
                        h.chave) AS item,
               left(h.valor_anterior, 600) AS valor_anterior, left(h.valor_novo, 600) AS valor_novo
        FROM historico h
        LEFT JOIN unidades u ON h.tabela = 'unidades' AND u.id::text = h.chave
        LEFT JOIN municipios m ON h.tabela = 'municipios' AND m.codigo::text = h.chave
        LEFT JOIN eventos e ON h.tabela IN ('eventos', 'documentos') AND e.id::text = h.chave
        LEFT JOIN produtos p ON h.tabela = 'produtos' AND p.id::text = h.chave
        LEFT JOIN concorrentes c ON c.id = p.empresa_id
        LEFT JOIN estabelecimentos r ON h.tabela = 'estabelecimentos' AND r.id::text = h.chave
        LEFT JOIN normas n ON h.tabela = 'normas' AND n.id::text = h.chave
        LEFT JOIN vagas v ON h.tabela = 'vagas' AND v.id::text = h.chave
        LEFT JOIN oportunidades o ON h.tabela = 'oportunidades' AND o.id::text = h.chave
        WHERE (%(tabela)s::text IS NULL OR h.tabela = %(tabela)s)
          AND NOT (%(so_coletas)s AND (h.tabela = 'oportunidades'
                                      OR h.campo IN ('validacao', 'validacao_nota', 'empresa')))
        ORDER BY h.id DESC LIMIT %(limite)s
        """,
        {"tabela": tabela, "limite": limite, "so_coletas": so_coletas},
    ).fetchall()


def listar_lotes(conexao: psycopg.Connection) -> list[dict]:
    return conexao.execute(
        """
        SELECT l.id, l.criado_em, l.empresa, count(e.evento_id) AS total
        FROM lotes l LEFT JOIN lote_eventos e ON e.lote_id = l.id
        GROUP BY l.id ORDER BY l.id DESC LIMIT 20
        """
    ).fetchall()


def obter_lote(conexao: psycopg.Connection, lote_id: int) -> dict | None:
    return conexao.execute(
        """
        SELECT id, criado_em, empresa, markdown,
               (SELECT count(*) FROM lote_eventos WHERE lote_id = lotes.id) AS total
        FROM lotes WHERE id = %s
        """,
        (lote_id,),
    ).fetchone()


def anos_ibge(conexao: psycopg.Connection) -> dict:
    return conexao.execute(
        """
        SELECT max(ano_clinicas) AS ano, max(ano_antes) AS ano_antes,
               count(clinicas) AS municipios_com_dado FROM municipios
        """
    ).fetchone()


def listar_fontes(conexao: psycopg.Connection) -> list[dict]:
    return conexao.execute(
        f"""
        SELECT f.id, f.nome, f.url, f.categoria, f.origem, f.pais, f.metodo, f.ultima_publicacao,
               f.cobertura_desde, f.orgao,
               (SELECT count(*) FROM execucoes x WHERE x.fonte_id = f.id AND x.tipo = 'coleta')
                   AS leituras,
               (SELECT count(*) FROM execucoes x WHERE x.fonte_id = f.id AND x.tipo = 'coleta'
                  AND x.status = 'sucesso') AS leituras_com_sucesso,
               f.metodo = 'feed' AND f.ultima_publicacao < CURRENT_DATE - 180 AS parada,
               (SELECT count(*) FROM eventos e
                 WHERE e.fonte_id = f.id AND e.tipo = 'acontecimento'
                   AND e.validacao <> 'descartado') AS eventos,
               CASE WHEN u.abandonada THEN 'falha' ELSE u.status END AS status, u.iniciada_em,
               u.itens_encontrados, u.itens_novos, u.itens_repetidos, u.itens_lidos,
               u.itens_lidos - u.itens_novos - u.itens_repetidos AS itens_descartados,
               CASE WHEN u.abandonada THEN 'Leitura interrompida antes de terminar.'
                    ELSE u.mensagem_erro END AS mensagem_erro
        FROM fontes f
        LEFT JOIN LATERAL (
            SELECT x.*, x.status = 'em_andamento' AND NOT {operacao.SQL_COLETANDO} AS abandonada
            FROM execucoes x
            WHERE x.fonte_id = f.id AND x.tipo = 'coleta'
            ORDER BY x.id DESC LIMIT 1
        ) u ON TRUE
        WHERE f.ativa ORDER BY f.categoria, f.nome
        """
    ).fetchall()
