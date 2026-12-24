"""Battlecards por cidade e por empresa, montados só com o que foi coletado.

Cada afirmação traz o tipo (fato, hipótese ou item a investigar) e a base que a sustenta.
Nada aqui supõe falha de concorrente: a ausência de informação aparece como ausência.
'conexao' usa sempre dict_row.
"""

import psycopg

from src import consultas, inteligencia, nomes, perfil, robustez, territorio

MAXIMO_DE_EVENTOS = 15
# Unidade própria a menos desta distância pede conferência do território contratado.
VIZINHANCA_KM = territorio.DISTANCIA_PLENA_KM
SINAIS = {
    "sem_presenca": "Sem unidade própria",
    "investigar": f"Entre as {territorio.INVESTIGAR} primeiras do índice",
    "baixa_cobertura": "Cobertura própria baixa em relação à rede",
    "concorrencia_elevada": "Presença competitiva elevada",
}


def da_cidade(conexao: psycopg.Connection, codigo: int) -> dict | None:
    quadro = territorio.carregar(conexao)
    cidade = quadro.cidades.get(codigo)
    if cidade is None:
        return None
    km, vizinha = quadro.mais_proxima(cidade)
    cidade.setdefault("distancia_km", None if km is None else round(km))
    cidade.setdefault("mais_proxima", vizinha and f"{vizinha['nome']} ({vizinha['uf']})")

    lojas = conexao.execute(
        """
        SELECT u.rede, minha(r.nome) AS propria, u.nome, u.situacao, u.primeira_vista, u.aberta_desde,
               r.mapeada_desde, r.url_unidades
        FROM unidades u JOIN redes r ON r.nome = u.rede
        WHERE u.municipio = %s ORDER BY minha(r.nome) DESC, u.rede, u.nome
        """,
        (codigo,),
    ).fetchall()
    registros = conexao.execute(
        """
        SELECT e.registro, e.nome, e.tipo, e.confianca, e.metodo, e.situacao,
               e.situacao_cadastral, e.empresa_aberta_em, c.nome AS empresa, e.autorizacoes
        FROM estabelecimentos e LEFT JOIN concorrentes c ON c.id = e.empresa_id
        WHERE e.municipio = %s
        ORDER BY array_position(ARRAY['rede', 'veterinaria', 'mista', 'industria',
                                      'nao_identificado'], e.tipo), e.nome
        """,
        (codigo,),
    ).fetchall()
    vagas = conexao.execute(
        """
        SELECT v.cargo, v.publicada_em, v.url, c.nome AS empresa
        FROM vagas v LEFT JOIN concorrentes c ON c.id = v.empresa_id
        WHERE v.municipio = %s ORDER BY v.publicada_em DESC LIMIT 20
        """,
        (codigo,),
    ).fetchall()
    eventos = conexao.execute(
        """
        SELECT e.id, e.titulo, e.url, e.publicado_em, e.coletado_em, f.nome AS fonte, l.motivo,
               e.relevancia
        FROM evento_cidades l JOIN eventos e ON e.id = l.evento_id JOIN fontes f ON f.id = e.fonte_id
        WHERE l.municipio = %s AND e.validacao <> 'descartado'
        ORDER BY coalesce(e.publicado_em, e.coletado_em) DESC, e.id DESC LIMIT %s
        """,
        (codigo, MAXIMO_DE_EVENTOS),
    ).fetchall()
    historico = conexao.execute(
        """
        SELECT h.alterado_em, h.tabela, coalesce(u.rede || ': ' || u.nome, r.nome, m.nome) AS item,
               h.campo, h.valor_anterior, h.valor_novo
        FROM historico h
        LEFT JOIN unidades u ON h.tabela = 'unidades' AND u.id::text = h.chave
        LEFT JOIN estabelecimentos r ON h.tabela = 'estabelecimentos' AND r.id::text = h.chave
        LEFT JOIN municipios m ON h.tabela = 'municipios' AND m.codigo::text = h.chave
        WHERE %s IN (u.municipio, r.municipio, m.codigo) ORDER BY h.id DESC LIMIT 30
        """,
        (codigo,),
    ).fetchall()

    concorrentes = _concorrentes(conexao, lojas, registros)
    portfolio = _comparar_formas(conexao, concorrentes)
    resumo = quadro.resumo(cidade)
    return {
        "cidade": resumo,
        "sinais": [SINAIS[s] for s in resumo["sinais"]],
        "empresa": quadro.empresa,
        "ranking": {"posicao": cidade.get("posicao"), "total": len(quadro.novas),
                    "minimo_clinicas": quadro.minimo, "pesos": quadro.pesos_mostrados(),
                    "neutro": quadro.neutro, "aviso": quadro.aviso,
                    "criterios": territorio.CRITERIOS,
                    "firmeza": robustez.da_cidade(quadro, codigo)},
        "lojas": lojas,
        "registros": registros,
        "concorrentes": concorrentes,
        "portfolio": portfolio,
        "vagas": vagas,
        "eventos": eventos,
        "historico": historico,
        "analise": _analisar(quadro, cidade, consultas.anos_ibge(conexao), lojas, registros, vagas,
                             portfolio),
        "fontes": _fontes(conexao),
        "limites": [
            "Não encontrar um concorrente não prova que ele não exista: só entram redes com "
            "lista pública de lojas e estabelecimentos registrados no MAPA.",
            "O índice é exploratório. Os pesos são hipóteses e não medem vendas nem lucro.",
            quadro.aviso or "A distância é em linha reta entre os centros dos municípios, e não por "
            "estrada.",
        ],
    }


def _concorrentes(conexao: psycopg.Connection, lojas: list[dict], registros: list[dict]) -> list:
    """Empresas presentes na cidade, com o que elas mesmas divulgam."""
    presentes: dict[str, dict] = {}
    for loja in lojas:
        if loja["propria"] or loja["situacao"] == "removida":
            continue
        dados = presentes.setdefault(loja["rede"], {"abertas": 0, "anunciadas": 0, "registros": 0})
        dados["abertas" if loja["situacao"] == "aberta" else "anunciadas"] += 1
    for registro in registros:
        if registro["empresa"] and registro["situacao"] == "ativo":
            dados = presentes.setdefault(
                registro["empresa"], {"abertas": 0, "anunciadas": 0, "registros": 0}
            )
            dados["registros"] += 1
    if not presentes:
        return []
    analises = {c["nome"]: c["battlecard"] for c in consultas.listar_concorrentes(conexao)}
    anunciadas: dict[str, list[str]] = {}
    for forma in inteligencia.formas(conexao)["formas"]:
        for empresa in forma["empresas"]:
            anunciadas.setdefault(empresa, []).append(forma["forma"])
    linhas = conexao.execute(
        """
        SELECT c.id, c.nome, c.tipo, c.site,
               coalesce((SELECT jsonb_agg(p.nome ORDER BY p.nome) FROM produtos p
                         WHERE p.empresa_id = c.id AND p.grupo = 'produto'
                           AND p.situacao = 'no_site'), '[]') AS produtos,
               (SELECT jsonb_agg(m ORDER BY m->>'data' DESC) FROM (
                    SELECT jsonb_build_object('titulo', e.titulo, 'url', e.url, 'data',
                               (coalesce(e.publicado_em, e.coletado_em)
                                AT TIME ZONE 'UTC')::date) AS m
                    FROM evento_empresas l JOIN eventos e ON e.id = l.evento_id
                    WHERE l.empresa_id = c.id AND e.validacao <> 'descartado'
                    ORDER BY coalesce(e.publicado_em, e.coletado_em) DESC LIMIT 3) x) AS movimentos
        FROM concorrentes c WHERE c.nome = ANY(%s) AND NOT minha(c.nome) ORDER BY c.nome
        """,
        (list(presentes),),
    ).fetchall()
    return [
        {**linha, **presentes[linha["nome"]], "formas": anunciadas.get(linha["nome"], []),
         "movimentos": linha["movimentos"] or [],
         # Posicionamento e diferenciais dependem de leitura humana ou de IA; sem ela, ficam vazios.
         "analise_ia": analises.get(linha["nome"])}
        for linha in linhas
    ]


def _comparar_formas(conexao: psycopg.Connection, concorrentes: list[dict]) -> dict:
    com_lista = [c for c in concorrentes if c["formas"]]
    quadro = inteligencia.formas(conexao)
    nossas = {m["forma"] for m in quadro["formas"] if m["propria"]}
    delas = {forma for c in com_lista for forma in c["formas"]}
    return {
        "comparados": [c["nome"] for c in com_lista],
        "so_nos_anunciamos": sorted(nossas - delas) if com_lista and nossas else [],
        "so_eles_anunciam": sorted(delas - nossas) if nossas else [],
        "limites": quadro["limites"],
    }


def _analisar(
    quadro: territorio.Territorio, cidade: dict, anos: dict, lojas: list[dict],
    registros: list[dict], vagas: list[dict], portfolio: dict,
) -> dict:
    fatos, hipoteses, investigar = [], [], []

    def anotar(lista: list, texto: str, base: str) -> None:
        lista.append({"texto": texto, "base": base})

    if cidade["clinicas"] is None:
        anotar(investigar, "O IBGE não divulga o número de clínicas desta cidade.", "IBGE")
    else:
        variacao = cidade["crescimento"]
        anotar(fatos, f"{nomes.numero(cidade['clinicas'])} clínicas veterinárias em {anos['ano']}"
               + (f", {variacao:+d}% desde {anos['ano_antes']}" if variacao is not None else "")
               + ".", "IBGE, Cadastro Central de Empresas")
    abertas = [loja for loja in lojas if loja["situacao"] == "aberta"]
    breve = [loja for loja in lojas if loja["situacao"] == "anunciada"]
    empresa = quadro.empresa
    if not quadro.neutro:
        proprias = f"Nenhuma unidade da {empresa} aberta"
        if cidade["proprias"]:
            proprias = nomes.plural(cidade["proprias"], f"unidade da {empresa} aberta",
                                    f"unidades da {empresa} abertas")
        anotar(fatos, f"{proprias} e {cidade['proprias_em_breve'] or 'nenhuma'} em breve.",
               f"Lista de unidades da {empresa}")
    elif empresa:
        anotar(investigar, f"Confirmar se a {empresa} já tem loja aqui.",
               "O Farejo não conhece as lojas dela")
    if cidade["registros_proprios"]:
        anotar(fatos, nomes.plural(cidade["registros_proprios"], "registro", "registros")
               + f" da {empresa} no MAPA.", "MAPA. Um registro não prova que há loja aberta")
    rivais = sorted({loja["rede"] for loja in abertas if not loja["propria"]})
    if rivais:
        anotar(fatos, f"Redes {'concorrentes ' if empresa else ''}com loja aberta: "
               f"{', '.join(rivais)}.",
               "Listas de unidades das redes")
    proximas = sorted({loja["rede"] for loja in breve if not loja["propria"]})
    if proximas:
        anotar(fatos, f"Redes que anunciam abertura: {', '.join(proximas)}.",
               "Listas de unidades das redes")
        anotar(hipoteses, "A disputa pode aumentar quando a loja anunciada abrir.",
               "Loja marcada como “em breve”, sem data")
    if cidade["mistas"]:
        anotar(fatos, f"{nomes.plural(cidade['mistas'], 'farmácia', 'farmácias')} de manipulação "
               "humana com registro para produtos veterinários.", "MAPA e cadastro do CNPJ")

    if "sem_presenca" in quadro.sinais(cidade):
        if cidade["concorrentes"]:
            anotar(hipoteses, f"Há demanda atendida por concorrentes e nenhuma unidade da {empresa}.",
                   nomes.plural(cidade["concorrentes"], "concorrente direto encontrado",
                           "concorrentes diretos encontrados"))
        else:
            anotar(hipoteses, "Pode haver espaço para a primeira farmácia só veterinária.",
                   "Nenhum concorrente direto encontrado, o que não prova que não exista")
    if "baixa_cobertura" in quadro.sinais(cidade):
        anotar(hipoteses, f"Pode caber mais uma unidade da {empresa}.",
               f"{nomes.numero(cidade['clinicas_por_unidade'])} clínicas por unidade; a mediana da rede é "
               f"{quadro.clinicas_por_unidade_tipica}")
    if portfolio["so_nos_anunciamos"]:
        anotar(hipoteses, f"Possíveis diferenciais, por só aparecerem no site da {empresa}: "
               f"{', '.join(portfolio['so_nos_anunciamos'])}.",
               f"Comparação com os sites de {', '.join(portfolio['comparados'])}")

    incertos = [r for r in registros if r["situacao"] == "ativo" and r["tipo"] == "veterinaria"
                and r["confianca"] != "alta"]
    if incertos:
        anotar(investigar, "Confirmar se só atende animais: "
               f"{nomes.plural(len(incertos), 'estabelecimento', 'estabelecimentos')}.",
               "Classificação de confiança média ou baixa")
    irregulares = [r for r in registros if r["situacao"] == "ativo"
                   and r["situacao_cadastral"] not in (None, "ativa")]
    if irregulares:
        anotar(investigar, "Confirmar se ainda funciona: "
               f"{nomes.plural(len(irregulares), 'registro', 'registros')}.",
               "Registro ativo no MAPA com CNPJ baixado, inapto ou suspenso")
    if not cidade["proprias"] and (cidade["distancia_km"] or VIZINHANCA_KM) < VIZINHANCA_KM:
        anotar(investigar, f"Conferir o território contratado da unidade de {cidade['mais_proxima']}.",
               f"Fica a {cidade['distancia_km']} km em linha reta")
    if portfolio["so_eles_anunciam"]:
        anotar(investigar, f"Verificar se a {empresa} oferece, sem divulgar: "
               f"{', '.join(portfolio['so_eles_anunciam'])}.",
               f"Formas anunciadas por concorrentes da cidade e ausentes do site da {empresa}")
    if vagas:
        anotar(investigar, f"Ler {nomes.plural(len(vagas), 'vaga', 'vagas')} da cidade.",
               "Uma vaga é sinal, e não prova de loja nova")
    if cidade["clinicas"]:
        anotar(investigar, "Visitar clínicas da cidade para saber onde elas manipulam hoje.",
               "Nenhuma fonte pública informa isso")
    return {"fatos": fatos, "hipoteses": hipoteses, "investigar": investigar}


def _fontes(conexao: psycopg.Connection) -> list[dict]:
    return conexao.execute(
        """
        SELECT f.nome, f.url, max(x.finalizada_em) AS lida_em
        FROM fontes f LEFT JOIN execucoes x ON x.fonte_id = f.id AND x.tipo = 'coleta'
                                            AND x.status IN ('sucesso', 'parcial')
        WHERE f.ativa AND f.metodo IN ('municipios', 'unidades', 'registros_mapa', 'cnpj',
                                       'catalogo')
        GROUP BY f.id ORDER BY f.nome
        """
    ).fetchall()


def da_empresa(conexao: psycopg.Connection, empresa_id: int) -> dict | None:
    """Relações entre a empresa e os acontecimentos, os temas, as cidades e o INPI."""
    empresa = conexao.execute(
        "SELECT id, nome, tipo, site, minha(nome) AS propria FROM concorrentes WHERE id = %s AND ativo", (empresa_id,)
    ).fetchone()
    if empresa is None:
        return None
    lado_a_lado = inteligencia.comparativo(conexao)
    formas = inteligencia.formas(conexao)["formas"]
    minha = None if empresa["propria"] else conexao.execute(
        "SELECT id, nome, tipo, site FROM concorrentes WHERE minha(nome)").fetchone()
    analises = {c["id"]: c["battlecard"] for c in consultas.listar_concorrentes(conexao)}
    return {
        "empresa": empresa,
        "perfil": perfil.da_empresa(conexao, empresa),
        # As mesmas condições na empresa de quem usa, para ler lado a lado.
        "minhas_condicoes": minha and perfil.da_empresa(conexao, minha)["condicoes"],
        "numeros": next((e for e in lado_a_lado["empresas"] if e["id"] == empresa_id), None),
        "metodos": lado_a_lado["metodos"],
        "formas": [f["forma"] for f in formas if empresa["nome"] in f["empresas"]],
        "lojas_por_estado": conexao.execute(
            """
            SELECT m.uf, count(*) FILTER (WHERE u.situacao = 'aberta') AS abertas,
                   count(*) FILTER (WHERE u.situacao = 'anunciada') AS anunciadas
            FROM unidades u JOIN municipios m ON m.codigo = u.municipio
            WHERE u.rede = %s AND u.situacao <> 'removida' GROUP BY m.uf ORDER BY abertas DESC, m.uf
            """,
            (empresa["nome"],),
        ).fetchall(),
        "eventos": conexao.execute(
            """
            SELECT e.id, e.titulo, e.url, e.publicado_em, e.coletado_em, e.categoria, l.motivo,
                   e.relevancia, e.areas, f.nome AS fonte,
                   ARRAY(SELECT t.tema FROM evento_temas t WHERE t.evento_id = e.id
                         ORDER BY t.tema) AS temas,
                   ARRAY(SELECT m.nome || ' (' || m.uf || ')' FROM evento_cidades k
                         JOIN municipios m ON m.codigo = k.municipio WHERE k.evento_id = e.id
                         ORDER BY m.nome) AS cidades,
                   ARRAY(SELECT c.nome FROM evento_empresas o
                         JOIN concorrentes c ON c.id = o.empresa_id
                         WHERE o.evento_id = e.id AND o.empresa_id <> l.empresa_id
                         ORDER BY c.nome) AS outras_empresas
            FROM evento_empresas l JOIN eventos e ON e.id = l.evento_id
            JOIN fontes f ON f.id = e.fonte_id
            WHERE l.empresa_id = %s AND e.validacao <> 'descartado'
            ORDER BY coalesce(e.publicado_em, e.coletado_em) DESC, e.id DESC LIMIT %s
            """,
            (empresa_id, 2 * MAXIMO_DE_EVENTOS),
        ).fetchall(),
        "temas": conexao.execute(
            """
            SELECT t.tema, count(*) AS eventos FROM evento_empresas l
            JOIN evento_temas t ON t.evento_id = l.evento_id
            JOIN eventos e ON e.id = l.evento_id
            WHERE l.empresa_id = %s AND e.validacao <> 'descartado'
            GROUP BY t.tema ORDER BY eventos DESC, t.tema
            """,
            (empresa_id,),
        ).fetchall(),
        "inpi": conexao.execute(
            """
            SELECT p.tipo, p.numero, p.nome, p.titulares, p.situacao, e.url, l.motivo
            FROM processos_inpi p JOIN evento_empresas l ON l.evento_id = p.evento_id
            JOIN eventos e ON e.id = p.evento_id
            WHERE l.empresa_id = %s AND e.validacao <> 'descartado'
            ORDER BY e.publicado_em DESC NULLS LAST
            """,
            (empresa_id,),
        ).fetchall(),
        "analise_ia": analises.get(empresa_id),
    }
