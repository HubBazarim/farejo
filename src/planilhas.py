"""As sete planilhas. Só leitura; os números vêm das mesmas funções das telas.

Cada função 'aba_*' monta uma aba; cada exportação escolhe as suas. 'conexao' usa dict_row.
"""

from collections.abc import Callable, Sequence
from datetime import date, datetime

import psycopg

from src import (
    consultas,
    estabelecimentos,
    indicadores,
    inteligencia,
    mercado,
    minha_empresa,
    nomes,
    oportunidades,
    paginas,
    painel,
    perfil,
    portfolio,
    robustez,
    territorio,
    vagas,
)
from src.excel import FUSO, Coluna, Link, Livro, dia_publicado

MAXIMO_DE_EVENTOS = 5_000
MAXIMO_DE_LINHAS = 20_000
ULTIMA_COLETA = "situação na última coleta"
SETOR = "Nenhuma escolhida: visão do setor"
SITUACOES = {
    nomes.SITUACOES["vigente"]: "bom", nomes.SITUACOES["em_consulta"]: "atencao",
    nomes.SITUACOES["consulta_encerrada"]: "neutro", nomes.SITUACOES["revogada"]: "ruim",
}
GRAUS = {"Alta": "bom", "Média": "atencao", "Baixa": "ruim"}
LIMITES = [
    "Só há dados públicos, lidos das fontes listadas. Confira a fonte original antes de decidir.",
    "Não encontrar um concorrente, uma norma ou uma notícia não prova que não exista.",
    "Lojas abertas, lojas “em breve”, números declarados e registros no MAPA usam métodos "
    "diferentes e não devem ser somados.",
    "O índice das cidades e a nota de relevância são regras exploratórias: indicam o que olhar "
    "primeiro, e não o que decidir.",
    "Estudos e patentes são sinais iniciais, e não indicação de uso clínico.",
]


def _nome(tabela: dict[str, str], chave: str | None) -> str | None:
    return None if chave is None else tabela.get(chave, chave)


def _nomes(tabela: dict[str, str], chaves: Sequence[str] | None) -> str:
    return ", ".join(tabela.get(chave, chave) for chave in chaves or [])


def _fracao(porcento: float | None) -> float | None:
    """53 vira 0,53, que o Excel mostra como 53%."""
    return None if porcento is None else float(porcento) / 100


def _livro(
    conexao: psycopg.Connection, titulo: str, sobre: str, periodo: str,
    extras: Sequence[tuple[str, object]] = (), **opcoes,
) -> Livro:
    ultima = conexao.execute(
        "SELECT max(finalizada_em) AS quando FROM execucoes"
        " WHERE tipo = 'coleta' AND status IN ('sucesso', 'parcial')"
    ).fetchone()["quando"]
    return Livro(titulo, sobre, [("Empresa", minha_empresa.nome(conexao) or SETOR), ("Período analisado", periodo),
                                 ("Última coleta", ultima), *extras],
                 **opcoes)


# --- Indicadores ------------------------------------------------------------------------

INDICADORES = {
    "eventos": "Total guardado", "novos": "Novos acontecimentos", "relevantes": "Relevantes",
    "alertas": "Alertas", "concorrentes": "Concorrentes acompanhados",
    "unidades": "Lojas concorrentes abertas", "regulatorio": "Publicações regulatórias",
    "estudos": "Estudos científicos", "exterior": "Sinais do exterior",
    "oportunidades": "Cidades para investigar", "fontes": "Fontes funcionando",
}


def _complementos(indicadores_: dict) -> dict[str, str]:
    """O que acompanha cada número no dashboard."""
    i = indicadores_
    comparacao = i["novos"]["comparacao"]
    return {
        "novos": f"Nas fontes comparáveis: {comparacao['atual']}, antes "
                 f"{comparacao['anterior']} ({nomes.SENTIDOS[comparacao['sentido']].lower()})",
        "alertas": nomes.plural(i["alertas"]["criticos"], "crítico", "críticos"),
        "concorrentes": f"{i['concorrentes']['com_lista']} têm lista pública de lojas",
        "unidades": f"Mais {i['unidades']['anunciadas']} em breve, contadas à parte",
        "estudos": nomes.plural(i["estudos"]["em_um_ano"], "guardado", "guardados") + " ao todo",
        "oportunidades": f"Mais {i['oportunidades']['formas']} formas que só concorrentes anunciam",
        "fontes": f"De {i['fontes']['total']} fontes ativas",
    }


def aba_mercado(livro: Livro, respostas: list[dict]) -> None:
    livro.tabela(
        "Leitura do mercado", "Leitura do mercado",
        [Coluna("Pergunta", 26), Coluna("Número", 14), Coluna("O que é", 34), Coluna("Conclusão", 62),
         Coluna("Comparação", 56), Coluna("Fonte", 34), Coluna("Data do dado", 16),
         Coluna("Lido em", 17, "datahora"), Coluna("O que não diz", 62)],
        [[r["pergunta"], r["valor"] or "Sem dado", r["unidade"], r["conclusao"] or r["falta"],
          r["comparacao"], r["fonte"], r["referencia"], r["lido_em"],
          " ".join(filter(None, (r["aviso"], r["limite"])))] for r in respostas],
        sobre="As seis perguntas da tela inicial", fonte="indicada em cada linha",
        periodo="indicado em cada linha",
    )


def aba_oportunidades(livro: Livro, dados: dict) -> None:
    regras = {r["chave"]: r for r in dados["regras"]}
    ordem = list(oportunidades.SITUACOES)
    livro.tabela(
        "Oportunidades", "Oportunidades encontradas por regras",
        [Coluna("Situação", 13), Coluna("Tipo", 30), Coluna("Sinal", 58), Coluna("Prova", 62),
         Coluna("Ação sugerida", 52), Coluna("Área", 14), Coluna("Prazo", 12, "data"),
         Coluna("Observação", 40), Coluna("Decidida em", 17, "datahora"), Coluna("Sinal ainda aparece", 12),
         Coluna("O que não prova", 50), Coluna("Fonte", 30)],
        [[oportunidades.SITUACOES[i["situacao"]], regras[i["regra"]]["nome"], i["sinal"],
          "; ".join(f"{rotulo}: {valor}" for rotulo, valor in i["prova"]), i["acao"],
          nomes.AREAS[regras[i["regra"]]["area"]], i["prazo_em"], i["nota"], i["decidida_em"],
          "Sim" if i["ativo"] else "Não", regras[i["regra"]]["limite"], regras[i["regra"]]["fonte"]]
         for i in sorted(dados["itens"], key=lambda i: ordem.index(i["situacao"]))],
        sobre="Sinais que pedem uma decisão, com a prova e uma ação sugerida", periodo=ULTIMA_COLETA,
        fonte="indicada em cada linha",
        limites="São sinais para conferir, não recomendação de abrir loja, lançar produto ou tratar animais.",
        vazio="Nenhum sinal encontrado pelas regras.",
    )


def aba_indicadores(livro: Livro, dados: dict) -> None:
    complementos = _complementos(dados["indicadores"])
    livro.tabela(
        "Indicadores", "Indicadores",
        [Coluna("Indicador", 30), Coluna("Valor", 12, "inteiro"), Coluna("Complemento", 46),
         Coluna("O que mede", 62), Coluna("Origem", 34), Coluna("Período", 22)],
        [[INDICADORES[nome], i["valor"], complementos.get(nome), i["definicao"], i["origem"],
          i["periodo"]] for nome, i in dados["indicadores"].items()],
        sobre="Os números das publicações e da coleta, com definição e origem", fonte="cálculos do Farejo",
        periodo=f"{dados['inicio']:%d/%m/%Y} a {dados['fim']:%d/%m/%Y}, salvo quando indicado",
    )


def aba_semanas(livro: Livro, dados: dict) -> None:
    semanas = dados["semanas"]
    livro.tabela(
        "Publicações por semana", "Publicações por semana",
        [Coluna("Início", 13, "data"), Coluna("Fim", 13, "data"),
         *(Coluna(nome, 17, "inteiro") for nome in nomes.CATEGORIAS.values()),
         Coluna("Total", 11, "inteiro"), Coluna("Fontes já lidas", 13, "inteiro"),
         Coluna("Fontes hoje", 13, "inteiro")],
        [[s["semana"], s["fim"], *(s["categorias"].get(c, 0) for c in nomes.CATEGORIAS),
          sum(s["categorias"].values()), s["fontes_lidas"], s["fontes"]] for s in semanas],
        sobre="Quantidade por categoria e quantas fontes já eram lidas",
        periodo=f"{semanas[0]['semana']:%d/%m/%Y} a {dados['fim']:%d/%m/%Y}",
        fonte="todas as fontes de publicações",
        limites="Mais fontes trazem mais publicações: compare as semanas olhando a coluna “Fontes "
                "já lidas”. A semana atual ainda não terminou.",
        condicoes={"Total": "escala"},
    )


def aba_series(livro: Livro, conexao: psycopg.Connection) -> None:
    livro.tabela(
        "Economia e setor", "Economia e setor",
        [Coluna("Indicador", 44), Coluna("Último valor", 16, "decimal2"), Coluna("Unidade", 20),
         Coluna("Data do valor", 14, "data"), Coluna("Variação em um ano", 14, "variacao"),
         Coluna("Natureza", 20), Coluna("Fonte", 36, "link"), Coluna("Metodologia", 64),
         Coluna("Atualizado em", 17, "datahora")],
        [[s["titulo"], s["valor"], s["unidade"], s["data"], _fracao(s["variacao"]),
          "Dado oficial" if s["natureza"] == "oficial" else "Estimativa do setor",
          Link(s["fonte"] or "", s["url"]), s["metodologia"], s["atualizado_em"]]
         for s in indicadores.listar_series(conexao)],
        sobre="Câmbio, juros, importações, saúde animal e franquias", cor="financeiro",
        periodo="último valor publicado de cada série", fonte="indicada em cada linha",
        limites="Estimativas do setor não são dados oficiais. A variação só aparece quando há valor "
                "de cerca de um ano antes.",
        condicoes={"Natureza": {"Dado oficial": "bom", "Estimativa do setor": "atencao"}},
    )


# --- Eventos ----------------------------------------------------------------------------

def aba_eventos(livro: Livro, itens: list[dict], periodo: str, limites: str = "") -> None:
    livro.tabela(
        "Eventos", "Eventos",
        [Coluna("Publicado em", 13, "data"), Coluna("Título", 62, "link"),
         Coluna("Relevância", 12, "ano"), Coluna("Categoria", 20), Coluna("Fonte", 32),
         Coluna("País da fonte", 16), Coluna("Áreas", 24), Coluna("Temas", 32),
         Coluna("Empresas citadas", 24), Coluna("Cidades citadas", 26),
         Coluna("Motivos da nota", 48), Coluna("Tipo de documento", 26), Coluna("Situação", 28),
         Coluna("Prazo", 13, "data"), Coluna("Tipo de estudo", 24), Coluna("Verificação", 18),
         Coluna("Observação da verificação", 44),
         Coluna("Coletado em", 17, "datahora"), Coluna("Trecho", 70)],
        [[dia_publicado(e["publicado_em"]), Link(e["titulo"], e["url"]), e["relevancia"],
          _nome(nomes.CATEGORIAS, e["categoria"]), e["fonte"], _nome(nomes.PAISES, e["pais"]),
          _nomes(nomes.AREAS, e["areas"]), e["temas"], e["concorrente"], e["cidades"],
          "; ".join(e["relevancia_motivos"] or []), _nome(nomes.NATUREZAS, e["natureza"]),
          _nome(nomes.SITUACOES, e["situacao_norma"]), e["prazo_em"] or "",
          _nome(nomes.EVIDENCIAS, e["evidencia"]), _nome(nomes.VALIDACOES, e["validacao"]),
          e["validacao_nota"],
          e["coletado_em"], e["trecho"]] for e in itens],
        sobre="Acontecimentos publicados pelas fontes, com nota, ligações e endereço",
        periodo=periodo, fonte="indicada em cada linha", limites=limites,
        condicoes={"Relevância": "nota", "Situação": SITUACOES},
        vazio="Nenhum evento com esses filtros.",
    )


def _periodo_dos(itens: list[dict], dias: int | None = None) -> str:
    if dias:
        return nomes.plural(dias, "último dia", "últimos dias") if dias == 1 else f"últimos {dias} dias"
    datas = [dia_publicado(e["publicado_em"]) or e["coletado_em"].date() for e in itens]
    if not datas:
        return "todo o histórico"
    return f"{min(datas):%d/%m/%Y} a {max(datas):%d/%m/%Y}"


def _listar_eventos(conexao: psycopg.Connection, filtros: dict) -> dict:
    return consultas.listar_eventos(conexao, **filtros, limite=MAXIMO_DE_EVENTOS, pular=0)


SEM_FILTRO = {"busca": None, "categoria": None, "concorrente_id": None, "situacao": None, "dias": None}


# --- Concorrentes ------------------------------------------------------------------------

def _tamanho(empresa: dict) -> tuple:
    return empresa["abertas"] is None, -(empresa["abertas"] or 0), empresa["nome"]


def aba_concorrentes(livro: Livro, quadro: dict):
    # Quem publica a lista de lojas vem primeiro, para o gráfico da capa.
    empresas = sorted(quadro["empresas"], key=_tamanho)
    metodos = quadro["metodos"]
    aba = livro.tabela(
        "Concorrentes", "Empresas lado a lado",
        [Coluna("Empresa", 24, "link"), Coluna("Tipo", 24), Coluna("Lojas abertas", 12, "inteiro"),
         Coluna("Em breve", 12, "inteiro"), Coluna("Unidades declaradas", 13, "inteiro"),
         Coluna("Declarado em", 13, "data"), Coluna("Registros no MAPA", 13, "inteiro"),
         Coluna("Cidades", 11, "inteiro"), Coluna("Estados", 11, "inteiro"),
         Coluna("Cidades em comum", 13, "inteiro"), Coluna("Formas anunciadas", 13, "inteiro"),
         Coluna("Menor preço", 13, "reais2"), Coluna("Maior preço", 13, "reais2"),
         Coluna("Investimento mínimo", 16, "reais"), Coluna("Vagas em 90 dias", 12, "inteiro"),
         Coluna("Eventos em 90 dias", 12, "inteiro"), Coluna("Acompanhada desde", 15, "data")],
        [[Link(e["nome"], e["site"]), "Minha empresa" if e["propria"] else _nome(nomes.TIPOS, e["tipo"]), e["abertas"], e["anunciadas"],
          e["unidades_declaradas"], e["declarado_em"], e["registros_mapa"], e["cidades"],
          e["estados"], None if e["propria"] else e["cidades_em_comum"], e["formas"],
          (e["precos"] or {}).get("menor"), (e["precos"] or {}).get("maior"),
          e["investimento_minimo"], e["vagas_90_dias"], e["eventos_90_dias"], e["mapeada_desde"]]
         for e in empresas],
        sobre="Tamanho, território, portfólio e movimento de cada rede", cor="concorrencia",
        periodo=ULTIMA_COLETA, fonte="sites das redes, Portal do Franchising e MAPA",
        limites=f"Lojas abertas: {metodos['abertas']} Unidades declaradas: "
                f"{metodos['unidades_declaradas']} Registros: {metodos['registros_mapa']}",
        condicoes={"Lojas abertas": "escala"},
    )
    return aba, sum(e["abertas"] is not None for e in empresas)


def aba_lojas(livro: Livro, conexao: psycopg.Connection) -> None:
    linhas = conexao.execute(
        """
        SELECT u.rede, u.nome, u.situacao, u.primeira_vista, r.url_unidades,
               m.nome AS cidade, m.uf, m.regiao_imediata
        FROM unidades u JOIN redes r ON r.nome = u.rede
        LEFT JOIN municipios m ON m.codigo = u.municipio
        ORDER BY minha(r.nome) DESC, u.rede, m.uf, m.nome, u.nome
        """
    ).fetchall()
    livro.tabela(
        "Lojas das redes", "Lojas das redes",
        [Coluna("Rede", 22), Coluna("Loja", 40), Coluna("Situação", 15), Coluna("Cidade", 28),
         Coluna("Estado", 10, "centro"), Coluna("Região", 28), Coluna("Vista pela 1ª vez", 14, "data"),
         Coluna("Fonte", 48, "link")],
        [[u["rede"], u["nome"], nomes.LOJAS[u["situacao"]], u["cidade"] or "Fora do Brasil ou não "
          "identificada", u["uf"], u["regiao_imediata"], u["primeira_vista"],
          Link(u["url_unidades"] or "", u["url_unidades"])] for u in linhas],
        sobre="Todas as lojas nas listas públicas, abertas ou em breve", cor="concorrencia",
        periodo=ULTIMA_COLETA, fonte="sites das redes",
        limites="“Vista pela 1ª vez” é a data em que o Farejo leu a loja, e não a da inauguração. "
                "Sair do site não prova que a loja fechou.",
        condicoes={"Situação": {"Aberta": "bom", "Em breve": "atencao", "Saiu do site": "ruim"}},
    )


def aba_formas(livro: Livro, conexao: psycopg.Connection) -> None:
    quadro = inteligencia.formas(conexao)
    empresas = [e["nome"] for e in quadro["empresas"]]
    minha = next((e["nome"] for e in quadro["empresas"] if e["propria"]), None)

    def leitura(forma: dict) -> str:
        if not minha:
            return ""
        if forma["rivais"] and not forma["propria"]:
            return "Só concorrentes anunciam"
        return f"Só a {minha} anuncia" if forma["propria"] and not forma["rivais"] else ""

    livro.tabela(
        "Formas farmacêuticas", "Quem anuncia cada forma farmacêutica",
        [Coluna("Forma", 30), *(Coluna(nome, 17, "centro") for nome in empresas),
         Coluna("Concorrentes que anunciam" if minha else "Redes que anunciam", 16, "inteiro"),
         Coluna("Produtos na referência dos EUA", 18, "inteiro"), Coluna("Leitura", 38)],
        [[f["forma"], *("Sim" if nome in f["empresas"] else "" for nome in empresas),
          len(f["rivais"]), f["produtos_exterior"],
          leitura(f)]
         for f in quadro["formas"]],
        sobre="Nomes padronizados, a partir do site de cada rede", cor="inovacao",
        periodo=ULTIMA_COLETA, fonte="sites das redes e catálogo da Wedgewood",
        limites=quadro["limites"],
        condicoes={**{nome: {"Sim": "bom"} for nome in empresas},
                   "Leitura": {"Só concorrentes anunciam": "atencao"}},
    )


def aba_produtos(livro: Livro, conexao: psycopg.Connection) -> None:
    itens = portfolio.listar(conexao, None, None, MAXIMO_DE_LINHAS)["itens"]
    livro.tabela(
        "Produtos e preços", "Produtos e preços publicados",
        [Coluna("Empresa", 24), Coluna("Grupo", 22), Coluna("Nome", 58, "link"),
         Coluna("Preço", 13, "decimal2"), Coluna("Moeda", 10, "centro"), Coluna("Situação", 16),
         Coluna("Visto pela 1ª vez", 14, "data"), Coluna("Visto por último", 14, "data")],
        [[p["empresa"], _nome(nomes.GRUPOS, p["grupo"]), Link(p["nome"], p["url"]), p["preco"],
          p["moeda"], "No site" if p["situacao"] == "no_site" else "Saiu do site",
          p["primeira_vista"], p["ultima_vista"]] for p in itens],
        sobre="O que cada empresa mostra no próprio site", cor="inovacao", periodo=ULTIMA_COLETA,
        fonte="sites das empresas",
        limites="Só a Up + Vet e a loja da Vet Fórmula mostram preço. Nenhum site informa se o produto está "
                "disponível. Substâncias vêm do catálogo da Wedgewood, dos EUA.",
        condicoes={"Situação": {"Saiu do site": "ruim"}},
    )


def aba_condicoes(livro: Livro, conexao: psycopg.Connection) -> None:
    empresas = conexao.execute(
        "SELECT id, nome, tipo, site FROM concorrentes WHERE ativo ORDER BY NOT minha(nome), nome"
    ).fetchall()
    linhas = []
    for empresa in empresas:
        ficha = perfil.da_empresa(conexao, empresa)
        itens = [{"nome": "Como se apresenta", "provas": ficha["posicionamento"],
                  "falta": ficha["falta_posicionamento"]}, *ficha["condicoes"]]
        for item in itens:
            linhas += [[empresa["nome"], item["nome"],
                        f"{p['perto']}: {p['texto']}" if p["perto"] else p["texto"],
                        Link(p["fonte"], p["url"]), p["data"]] for p in item["provas"]] \
                or [[empresa["nome"], item["nome"], item["falta"], None, None]]
    livro.tabela(
        "Condições das redes", "Como cada empresa se apresenta e o que pede de quem abre uma loja",
        [Coluna("Empresa", 24), Coluna("Item", 32), Coluna("O que a empresa informa", 90),
         Coluna("Fonte", 24, "link"), Coluna("Data", 14, "data")],
        linhas,
        sobre="Trechos do site de cada rede e números do Portal do Franchising", cor="concorrencia",
        periodo=ULTIMA_COLETA, fonte="sites das empresas e Portal do Franchising", limites=perfil.LIMITES,
    )


def aba_paginas(livro: Livro, conexao: psycopg.Connection) -> None:
    dados = paginas.listar(conexao, None, MAXIMO_DE_LINHAS)
    livro.tabela(
        "Mudanças nas páginas", "O que as empresas mudaram nas páginas de franquia e apresentação",
        [Coluna("Percebida em", 14, "data"), Coluna("Empresa", 24), Coluna("Página", 18, "link"),
         Coluna("Antes", 60), Coluna("Depois", 60), Coluna("Ao lado, na página", 40),
         Coluna("Comparada com", 14, "data")],
        [[m["percebida_em"], m["empresa"], Link(paginas.TIPOS[m["tipo"]].capitalize(), m["url"]),
          t["antes"] or "Não estava na página", t["depois"] or "Saiu da página", t["perto"],
          m["comparada_com"]] for m in dados["mudancas"] for t in m["trechos"]],
        sobre="Trecho de antes e trecho de depois, como publicados", cor="concorrencia",
        periodo="desde a primeira leitura de cada página", fonte="sites das empresas",
        limites=f"{nomes.plural(len(dados['paginas']), 'página vigiada', 'páginas vigiadas')}. A primeira "
                "leitura é só a base de comparação. Um texto novo no site não prova que a prática mudou.",
        vazio="Nenhuma mudança percebida desde a primeira leitura.",
    )


def aba_vagas(livro: Livro, conexao: psycopg.Connection) -> None:
    empresa = minha_empresa.nome(conexao)
    livro.tabela(
        "Vagas", "Vagas registradas",
        [Coluna("Publicada em", 13, "data"), Coluna("Cargo", 46, "link"), Coluna("Empresa", 24),
         Coluna("Cidade", 28), Coluna("Estado", 10, "centro"),
         Coluna("A rede já tem loja lá", 16, "centro"),
         *([Coluna(f"A {empresa} tem loja lá", 16, "centro")] if empresa else [])],
        [[v["publicada_em"], Link(v["cargo"], v["url"]), v["empresa"] or "Não informada",
          v["cidade"], v["uf"], "Não sabemos" if v["ela_tem"] is None else v["ela_tem"],
          *([v["temos"]] if empresa else [])]
         for v in vagas.listar(conexao)],
        sobre="Sinais de interesse em uma cidade", cor="concorrencia", periodo="todo o histórico",
        fonte="registro manual, a partir dos portais de vagas",
        limites="Uma vaga indica interesse em uma cidade, mas não confirma abertura de loja.",
        vazio="Nenhuma vaga registrada. Os portais não permitem leitura automática.",
    )


# --- Território -----------------------------------------------------------------------------

FIRMEZA = {"firme": "Firme no topo", "depende": "Depende dos pesos", "fora": "Fora do topo",
           None: "Lista curta demais"}


def aba_ranking(livro: Livro, quadro: territorio.Territorio):
    criterios, pesos = territorio.CRITERIOS, quadro.pesos_mostrados()
    firmeza = {c["codigo"]: c for c in robustez.simular(quadro)}
    aba = livro.tabela(
        "Expansão", "Cidades para investigar" if quadro.neutro
        else f"Cidades sem unidade da {quadro.empresa} para investigar",
        [Coluna("Posição", 10, "ano"), Coluna("Cidade", 26), Coluna("Estado", 10, "centro"),
         Coluna("Índice", 11, "inteiro"), Coluna("Clínicas veterinárias", 13, "inteiro"),
         Coluna("Crescimento em dois anos", 14, "variacao"), Coluna("População", 13, "inteiro"),
         Coluna("Renda por pessoa", 13, "reais"), Coluna("PIB por pessoa", 13, "reais"),
         Coluna("Clínicas por 10 mil hab.", 13, "decimal2"),
         Coluna("Concorrentes encontrados", 14, "inteiro"), Coluna("Redes na cidade", 26),
         Coluna("Farmácias humanas autorizadas", 15, "inteiro"),
         *([] if quadro.neutro else [Coluna("Unidade própria mais próxima", 26),
                                     Coluna("Distância (km)", 12, "inteiro")]),
         *(Coluna(f"Pontos: {criterios[c].lower()} (até {f'{peso:g}'.replace('.', ',')})", 17, "decimal")
           for c, peso in pesos.items()),
         Coluna("Com outros pesos, de", 13, "ano"), Coluna("Com outros pesos, até", 13, "ano"),
         Coluna(f"Entre as {territorio.INVESTIGAR} primeiras (% dos sorteios)", 16, "porcento"),
         Coluna("Firmeza", 20)],
        [[c["posicao"], c["nome"], c["uf"], c["indice"], c["clinicas"], _fracao(c["crescimento"]),
          c["populacao"], c["renda_por_pessoa"], c["pib_por_pessoa"], c["densidade"],
          c["concorrentes"], c["redes_rivais"] or "Nenhuma encontrada", c["mistas"],
          *([] if quadro.neutro else [c["mais_proxima"], c["distancia_km"]]),
          *(c["composicao"][k] for k in pesos),
          firmeza[c["codigo"]]["de"], firmeza[c["codigo"]]["ate"],
          _fracao(firmeza[c["codigo"]]["entre_10"]), FIRMEZA[firmeza[c["codigo"]]["leitura"]]]
         for c in quadro.novas],
        sobre="Cidades com clínicas contadas pelo IBGE" if quadro.neutro
        else f"Só entram cidades com {quadro.minimo} clínicas ou mais, segundo o IBGE",
        cor="expansao", periodo=ULTIMA_COLETA, fonte="IBGE, MAPA e sites das redes",
        limites=(f"{quadro.aviso} " if quadro.neutro else "") +
                "Índice exploratório, de 0 a 100. Os pesos são hipóteses e não medem vendas nem "
                "lucro. Não encontrar um concorrente não prova que ele não exista. A firmeza testa só os "
                "pesos, sorteados entre metade e uma vez e meia do valor.",
        condicoes={"Índice": "escala", "Firmeza": {FIRMEZA["firme"]: "bom",
                                                   FIRMEZA["depende"]: "atencao"}},
    )
    return aba, len(quadro.novas)


def aba_reforco(livro: Livro, quadro: territorio.Territorio) -> None:
    linhas = [quadro.resumo(c) for c in quadro.adensar]
    livro.tabela(
        "Onde reforçar", "Cidades com unidade própria",
        [Coluna("Cidade", 26), Coluna("Estado", 10, "centro"), Coluna("Unidades próprias", 12, "inteiro"),
         Coluna("Em breve", 11, "inteiro"), Coluna("Clínicas veterinárias", 13, "inteiro"),
         Coluna("Clínicas por unidade", 13, "inteiro"),
         Coluna("Vezes a mediana da rede", 14, "decimal"),
         Coluna("Concorrentes encontrados", 14, "inteiro"), Coluna("Redes na cidade", 34),
         Coluna("Farmácias humanas autorizadas", 15, "inteiro"), Coluna("Sinal", 30)],
        [[c["nome"], c["uf"], c["proprias"], c["proprias_em_breve"], c["clinicas"],
          c["clinicas_por_unidade"], c["cobertura_relativa"], c["concorrentes"],
          c["redes_rivais"] or "Nenhuma encontrada", c["mistas"],
          "Cobertura baixa" if "baixa_cobertura" in c["sinais"] else ""] for c in linhas],
        sobre=f"Quantas clínicas há para cada unidade da {quadro.empresa or 'empresa'}", cor="expansao", periodo=ULTIMA_COLETA,
        fonte="IBGE, MAPA e sites das redes",
        limites=f"A mediana da rede é de {quadro.clinicas_por_unidade_tipica} clínicas por unidade. "
                "Muitas clínicas por unidade é hipótese de espaço, e não prova de demanda."
        if linhas else "",
        condicoes={"Clínicas por unidade": "escala", "Sinal": {"Cobertura baixa": "atencao"}},
        vazio="Depende das lojas da empresa escolhida, que o Farejo não conhece.",
    )


def aba_estados(livro: Livro, conexao: psycopg.Connection, quadro: territorio.Territorio) -> None:
    evolucao = inteligencia.evolucao(conexao)
    variacoes = {linha["uf"]: linha["variacao"] for linha in evolucao["clinicas"]}
    anos = evolucao["periodo_clinicas"]
    livro.tabela(
        "Estados", "Mercado por estado",
        [Coluna("Estado", 10, "centro"), Coluna("Clínicas veterinárias", 14, "inteiro"),
         Coluna("Variação das clínicas", 14, "variacao"),
         Coluna("Unidades próprias", 13, "inteiro"), Coluna("Próprias em breve", 13, "inteiro"),
         Coluna("Lojas de redes concorrentes", 15, "inteiro"),
         Coluna("Concorrentes em breve", 14, "inteiro"), Coluna("Outras redes no MAPA", 14, "inteiro"),
         Coluna("Farmácias só veterinárias", 15, "inteiro"),
         Coluna("Farmácias humanas autorizadas", 16, "inteiro")],
        [[e["uf"], e["clinicas"], _fracao(variacoes.get(e["uf"])), e["proprias"],
          e["proprias_em_breve"], e["rivais"], e["anunciadas"], e["outras_redes"],
          e["independentes"], e["mistas"]] for e in quadro.estados()],
        sobre="Clínicas, unidades próprias e concorrentes", cor="expansao", periodo=ULTIMA_COLETA,
        fonte="IBGE, MAPA e sites das redes",
        limites="O IBGE só divulga clínicas de parte dos municípios: a soma do estado é um mínimo. "
                f"A variação vai de {anos['antes']} a {anos['agora']} e só usa cidades com os dois "
                "anos.",
        condicoes={"Clínicas veterinárias": "escala"},
    )


def aba_farmacias(livro: Livro, conexao: psycopg.Connection) -> None:
    itens = estabelecimentos.listar(conexao, None, None, None, MAXIMO_DE_LINHAS, 0)["itens"]
    livro.tabela(
        "Farmácias no MAPA", "Manipuladores com registro ativo no MAPA",
        [Coluna("Registro", 14), Coluna("Estabelecimento", 50), Coluna("Cidade", 26),
         Coluna("Estado", 10, "centro"), Coluna("Classificação", 22), Coluna("Rede", 22),
         Coluna("Confiança", 12, "centro"), Coluna("Situação do CNPJ", 14), Coluna("Aberta em", 13, "data"),
         Coluna("Autorizações", 44), Coluna("Como foi classificado", 60)],
        [[e["registro"], e["nome"], e["cidade"], e["uf"], nomes.REGISTROS[e["tipo"]], e["rede"],
          nomes.GRAUS[e["confianca"]], (e["situacao_cadastral"] or "não consultado").capitalize(),
          e["empresa_aberta_em"], e["autorizacoes"], e["metodo"]] for e in itens],
        sobre="Quem pode manipular produtos veterinários", cor="expansao", periodo=ULTIMA_COLETA,
        fonte="MAPA e cadastro do CNPJ",
        limites="A classificação é automática: veja a confiança e o método. Quem não tem registro não "
                "aparece. O nome de empresário individual é omitido.",
        condicoes={"Confiança": GRAUS, "Situação do CNPJ": {
            "Baixada": "ruim", "Inapta": "ruim", "Suspensa": "atencao"}},
    )


# --- Regulatório ----------------------------------------------------------------------------

def aba_documentos(livro: Livro, conexao: psycopg.Connection) -> None:
    linhas = conexao.execute(
        """
        SELECT e.titulo, e.url, e.publicado_em, d.orgao, d.numero, d.natureza, d.situacao,
               d.vigencia_em, d.inicio_em, d.prazo_em, d.regra, e.relevancia, e.areas,
               r.titulo AS revogado_por
        FROM documentos d JOIN eventos e ON e.id = d.evento_id AND e.validacao <> 'descartado'
        LEFT JOIN eventos r ON r.id = d.revogado_por
        ORDER BY e.publicado_em DESC NULLS LAST, e.id DESC
        """
    ).fetchall()
    livro.tabela(
        "Regulatório", "Documentos oficiais",
        [Coluna("Publicado em", 13, "data"), Coluna("Documento", 66, "link"), Coluna("Órgão", 11),
         Coluna("Número", 34), Coluna("Tipo", 28), Coluna("Situação", 32),
         Coluna("Vigência", 13, "data"), Coluna("Início da consulta", 13, "data"),
         Coluna("Prazo", 13, "data"), Coluna("Relevância", 12, "ano"), Coluna("Áreas", 26),
         Coluna("Por que esta situação", 56), Coluna("Cancelado por", 50)],
        [[dia_publicado(d["publicado_em"]), Link(d["titulo"], d["url"]), d["orgao"], d["numero"],
          nomes.NATUREZAS[d["natureza"]], nomes.SITUACOES[d["situacao"]], d["vigencia_em"] or "",
          d["inicio_em"] or "", d["prazo_em"] or "", d["relevancia"], _nomes(nomes.AREAS, d["areas"]),
          d["regra"], d["revogado_por"]] for d in linhas],
        sobre="O que MAPA e FDA publicaram e em que situação está", cor="regulatorio",
        periodo=_periodo_de(d["publicado_em"] for d in linhas), fonte="MAPA e FDA",
        limites="Proposta, minuta e consulta pública não são obrigação em vigor. “Publicada” quer "
                "dizer que não foi encontrada revogação, e não que a vigência foi confirmada.",
        condicoes={"Situação": SITUACOES, "Relevância": "nota"},
    )


def _periodo_de(momentos) -> str:
    datas = [dia_publicado(m) for m in momentos if m]
    return f"{min(datas):%d/%m/%Y} a {max(datas):%d/%m/%Y}" if datas else "sem documentos datados"


def aba_normas(livro: Livro, dados: dict) -> None:
    livro.tabela(
        "Normas citadas", "Normas citadas nos documentos",
        [Coluna("Norma", 34), Coluna("Situação", 34), Coluna("Documentos que citam", 13, "inteiro"),
         Coluna("Última citação", 14, "data"), Coluna("Trecho que prova a situação", 90)],
        [[n["norma"], nomes.SITUACOES[n["situacao"]], n["documentos"],
          dia_publicado(n["ultima_citacao"]), n["evidencia"] or "Nenhum trecho encontrado"]
         for n in dados["normas"]],
        sobre="A situação só aparece quando há prova em um documento coletado", cor="regulatorio",
        periodo="todo o histórico", fonte="documentos coletados do MAPA", limites=dados["limites"],
        condicoes={"Situação": SITUACOES},
    )


# --- Tendências e estudos ---------------------------------------------------------------------

def aba_tendencias(livro: Livro, dados: dict) -> None:
    linhas = [
        [t["tema"], nomes.AREAS[t["area"]], onde, t[chave]["atual"], t[chave]["anterior"],
         nomes.SENTIDOS[t[chave]["sentido"]], t[chave]["sem_comparacao"]]
        for t in dados["temas"] for chave, onde in (("brasil", "Brasil"), ("exterior", "Exterior"))
        if any(t[chave][c] for c in ("atual", "anterior", "sem_comparacao"))
    ]
    livro.tabela(
        "Tendências", "Temas em alta e em queda",
        [Coluna("Tema", 36), Coluna("Área", 18), Coluna("Origem", 13),
         Coluna("Período atual", 13, "inteiro"), Coluna("Período anterior", 13, "inteiro"),
         Coluna("Sentido", 22), Coluna("Em fontes sem comparação", 16, "inteiro")],
        linhas, sobre="Publicações por tema em dois períodos seguidos", cor="inovacao",
        periodo=f"{dados['inicio']:%d/%m/%Y} a {dados['fim']:%d/%m/%Y}, comparado aos "
                f"{dados['dias']} dias anteriores",
        fonte="todas as fontes de publicações",
        limites=f"{dados['limites']} Com menos de {inteligencia.MINIMO_PARA_TENDENCIA} publicações, "
                "o Farejo não aponta sentido.",
        condicoes={"Sentido": {"Em alta": "bom", "Em queda": "ruim", "Poucos dados": "neutro",
                               "Sem período anterior": "neutro"}},
        vazio="Nenhuma publicação com tema no período.",
    )


def aba_estudos(livro: Livro, conexao: psycopg.Connection) -> None:
    linhas = conexao.execute(
        f"""
        SELECT e.titulo, e.url, e.publicado_em, e.relevancia, s.*
        FROM estudos s JOIN eventos e ON e.id = s.evento_id WHERE {painel.VALIDO}
        ORDER BY e.publicado_em DESC NULLS LAST, e.id DESC
        """
    ).fetchall()
    livro.tabela(
        "Estudos", "Estudos científicos",
        [Coluna("Publicado em", 13, "data"), Coluna("Título", 60, "link"), Coluna("Revista", 32),
         Coluna("Tipo de evidência", 24), Coluna("Espécies", 20), Coluna("Relevância", 12, "ano"),
         Coluna("Objetivo", 56), Coluna("Metodologia", 56), Coluna("Resultados", 56),
         Coluna("Conclusão", 56), Coluna("Limitações", 56), Coluna("Autores", 40), Coluna("Instituição", 44),
         Coluna("Por que este tipo", 40), Coluna("PMID", 12), Coluna("DOI", 30, "link")],
        [[dia_publicado(s["publicado_em"]), Link(s["titulo"], s["url"]), s["revista"],
          nomes.EVIDENCIAS[s["evidencia"]], s["especies"], s["relevancia"], s["objetivo"],
          s["metodologia"], s["resultados"], s["conclusao"], s["limitacoes"], s["autores"], s["instituicao"],
          s["evidencia_regra"], s["pmid"],
          s["doi"] and Link(s["doi"], f"https://doi.org/{s['doi']}")] for s in linhas],
        sobre="Fórmulas, vias e formas em estudo, com o tipo de evidência", cor="inovacao",
        periodo=_periodo_de(s["publicado_em"] for s in linhas), fonte="PubMed",
        limites="Sinal inicial para avaliação técnica. Não é indicação de uso clínico. Campo vazio "
                "quer dizer que o resumo publicado não separa essa parte.",
        condicoes={"Relevância": "nota"},
    )


def aba_inpi(livro: Livro, dados: dict) -> None:
    livro.tabela(
        "Marcas e patentes", "Marcas e patentes",
        [Coluna("Publicado em", 13, "data"), Coluna("Tipo", 12), Coluna("Nome", 60, "link"),
         Coluna("Número", 20), Coluna("Titulares", 44), Coluna("Situação", 40),
         Coluna("Classes", 30), Coluna("Relevância", 12, "ano")],
        [[dia_publicado(p["publicado_em"]), p["tipo"].capitalize(), Link(p["nome"] or "", p["url"]),
          p["numero"], p["titulares"], p["situacao"], p["classes"], p["relevancia"]]
         for p in dados["inpi"]],
        sobre="Processos do INPI ligados ao negócio", cor="inovacao",
        periodo=_periodo_de(p["publicado_em"] for p in dados["inpi"]), fonte="revistas do INPI",
        limites="Um pedido no INPI não garante lançamento. O link baixa a revista completa; procure "
                "pelo número do processo.",
        condicoes={"Relevância": "nota"},
    )


def aba_faltas(livro: Livro, conexao: psycopg.Connection) -> None:
    livro.tabela(
        "Faltas nos EUA", "Medicamentos em falta nos EUA",
        [Coluna("Produto", 50), Coluna("Substâncias manipuladas para animais", 40),
         Coluna("Desde", 13, "data"), Coluna("Revisado em", 13, "data"), Coluna("Motivo", 70)],
        [[f["produto"], f["substancias"], f["desde"], f["revisado_em"], f["motivo"]]
         for f in indicadores.listar_escassez(conexao) if f["situacao"] == "em_falta"],
        sobre="Substâncias que também são manipuladas para animais", cor="financeiro",
        periodo=ULTIMA_COLETA, fonte="openFDA e catálogo da Wedgewood",
        limites="São avisos dos EUA e não provam falta no Brasil.",
    )


# --- Briefings ---------------------------------------------------------------------------------

def abas_briefings(livro: Livro, conexao: psycopg.Connection) -> list[dict]:
    completos = [consultas.obter_briefing(conexao, b["id"])
                 for b in consultas.listar_briefings(conexao)]
    comum = {"cor": "geral", "periodo": "todo o histórico",
             "fonte": "análises do Claude, importadas",
             "vazio": "Nenhum briefing importado até agora."}
    limite = "Análise feita por IA a partir dos eventos citados. Confira a fonte antes de decidir."
    livro.tabela(
        "Briefings", "Briefings",
        [Coluna("Início", 13, "data"), Coluna("Fim", 13, "data"), Coluna("Feito para", 24),
         Coluna("Título", 60),
         Coluna("Resumo", 100), Coluna("Recomendações", 15, "inteiro"),
         Coluna("Importado em", 17, "datahora")],
        [[b["periodo_inicio"], b["periodo_fim"], b["empresa"] or "Setor", b["titulo"], b["conteudo_md"], len(b["insights"]),
          b["importado_em"]] for b in completos],
        sobre="Um por importação, do mais recente ao mais antigo", limites=limite, **comum,
    )
    livro.tabela(
        "Sinais", "O que mudou desde o briefing anterior",
        [Coluna("Fim do período", 13, "data"), Coluna("Situação", 18), Coluna("Sinal", 44),
         Coluna("Explicação", 80), Coluna("Acontecimentos que sustentam", 70),
         Coluna("Primeira fonte", 40, "link")],
        [[b["periodo_fim"], _nome(nomes.SINAIS, c["situacao"]), c["sinal"], c["explicacao"],
          "\n".join(e["titulo"] for e in c["evidencias"] or []), _primeira(c["evidencias"])]
         for b in completos for c in b["comparacao"]],
        sobre="Novo, recorrente, acelerando, perdendo força ou a acompanhar", limites=limite,
        condicoes={"Situação": {nomes.SINAIS["novo"]: "atencao", nomes.SINAIS["acelerando"]: "forte",
                                nomes.SINAIS["perdendo_forca"]: "neutro"}},
        **{**comum, "vazio": "A comparação começa no segundo briefing importado."},
    )
    livro.tabela(
        "Respostas", "Respostas às perguntas da diretoria",
        [Coluna("Fim do período", 13, "data"), Coluna("Pergunta", 28), Coluna("Resposta", 90),
         Coluna("Acontecimentos que sustentam", 70), Coluna("Primeira fonte", 40, "link")],
        [[b["periodo_fim"], _nome(nomes.PERGUNTAS, r["pergunta"]), r["resposta"],
          "\n".join(e["titulo"] for e in r["evidencias"] or []),
          _primeira(r["evidencias"])] for b in completos for r in b["respostas"]],
        sobre="Onde expandir, concorrentes, fórmulas, regras e custos", limites=limite, **comum,
    )
    livro.tabela(
        "Recomendações", "Recomendações",
        [Coluna("Fim do período", 13, "data"), Coluna("Prioridade", 18), Coluna("Área", 16),
         Coluna("O que aconteceu", 50), Coluna("O que mudou", 50), Coluna("Envolvidos", 30),
         Coluna("Por que importa", 50), Coluna("Oportunidade", 44), Coluna("Ameaça", 44),
         Coluna("Ação recomendada", 50), Coluna("Confiança", 24), Coluna("Falta confirmar", 44),
         Coluna("Relevância", 12, "inteiro"), Coluna("Fonte principal", 50, "link"),
         Coluna("Outras fontes", 60)],
        [[b["periodo_fim"], nomes.PRIORIDADES[i["prioridade"]], _nome(nomes.AREAS, i["area_dona"]),
          i["o_que_aconteceu"] or "Não separado nesta análise", i["o_que_mudou"], "\n".join(i["envolvidos"]),
          i["por_que_importa"], i["oportunidade"] or "Não apontada", i["ameaca"] or "Não apontada",
          i["acao_recomendada"], _nome(nomes.CONFIANCA, i["confianca"]) or "Não informada",
          i["hipotese"] or "Nada apontado", i["relevancia"],
          _primeira(i["referencias"]), "\n".join(r["url"] for r in i["referencias"][1:])]
         for b in completos for i in b["insights"]],
        sobre="Fatos, interpretação, hipótese e o que fazer", limites=limite,
        condicoes={"Prioridade": {"Prioridade alta": "ruim", "Prioridade média": "atencao",
                                  "Prioridade baixa": "neutro"}}, **comum,
    )
    livro.tabela(
        "Resumos", "Resumo de cada matéria",
        [Coluna("Fim do período", 13, "data"), Coluna("Publicado em", 13, "data"),
         Coluna("Matéria", 60), Coluna("Resumo", 80), Coluna("Por que importa", 60),
         Coluna("O que foi lido", 22), Coluna("Relevância", 12, "inteiro"), Coluna("Fonte", 34),
         Coluna("Endereço", 44, "link")],
        [[b["periodo_fim"], r["publicado_em"], r["titulo"], r["resumo"], r["por_que_importa"],
          _nome(nomes.LEITURAS, r["leitura"]) or "Não anotado", r["relevancia"], r["fonte"],
          r["url"]] for b in completos for r in b["resumos"]],
        sobre="Da mais relevante para a menos relevante", limites=limite,
        condicoes={"O que foi lido": {nomes.LEITURAS["trecho"]: "atencao",
                                      nomes.LEITURAS["titulo"]: "atencao"}}, **comum,
    )
    cartoes = [c for c in consultas.listar_concorrentes(conexao) if c["battlecard"]]
    livro.tabela(
        "Leitura dos concorrentes", "Leitura dos concorrentes",
        [Coluna("Concorrente", 24), Coluna("Análise de", 13, "data"),
         Coluna("Movimento recente", 60), Coluna("Pontos fortes", 50), Coluna("Pontos fracos", 50),
         Coluna("Como responder", 60), Coluna("Primeira fonte", 44, "link")],
        [[c["nome"], c["battlecard"]["periodo_fim"], c["battlecard"]["cartao"]["movimento_recente"],
          "\n".join(c["battlecard"]["cartao"].get("pontos_fortes", [])),
          "\n".join(c["battlecard"]["cartao"].get("pontos_fracos", [])),
          c["battlecard"]["cartao"]["como_responder"], _primeira(c["battlecard"]["evidencias"])]
         for c in cartoes],
        sobre="A análise mais recente de cada empresa", limites=limite, **comum,
    )
    return completos


def _primeira(evidencias: list[dict] | None) -> Link | None:
    return Link(evidencias[0]["titulo"], evidencias[0]["url"]) if evidencias else None


# --- Operação -------------------------------------------------------------------------------------

def aba_historico(livro: Livro, conexao: psycopg.Connection) -> None:
    livro.tabela(
        "Histórico", "O que mudou entre as coletas",
        [Coluna("Quando", 17, "datahora"), Coluna("O quê", 26), Coluna("Item", 56),
         Coluna("Campo", 22), Coluna("Antes", 50), Coluna("Depois", 50)],
        [[h["alterado_em"], _nome(nomes.TABELAS, h["tabela"]), h["item"],
          nomes.CAMPOS.get(h["campo"], h["campo"].replace("_", " ")),
          *(nomes.VALIDACOES.get(v, v) if h["campo"] == "validacao" else v or "Vazio"
            for v in (h["valor_anterior"], h["valor_novo"]))]
         for h in consultas.listar_historico(conexao, None, MAXIMO_DE_LINHAS)],
        sobre="Valor anterior e valor novo de cada mudança percebida", periodo="todo o histórico",
        fonte="histórico do Farejo", vazio="Nada mudou desde que o acompanhamento começou.",
    )


def aba_fontes(livro: Livro, conexao: psycopg.Connection) -> None:
    livro.tabela(
        "Fontes", "Fontes",
        [Coluna("Fonte", 46, "link"), Coluna("Categoria", 20), Coluna("Origem", 14),
         Coluna("País", 16), Coluna("Situação", 20), Coluna("Última leitura", 17, "datahora"),
         Coluna("Eventos guardados", 12, "inteiro"), Coluna("Leituras", 11, "inteiro"),
         Coluna("Com sucesso", 12, "inteiro"), Coluna("Lidos na última", 12, "inteiro"),
         Coluna("Novos na última", 12, "inteiro"), Coluna("Já guardados", 12, "inteiro"),
         Coluna("Descartados pelo filtro", 13, "inteiro"),
         Coluna("Última publicação", 14, "data"),
         Coluna("Observação", 56)],
        [[Link(f["nome"], f["url"]), _nome(nomes.CATEGORIAS, f["categoria"]),
          (f["origem"] or "").replace("cientifica", "científica").capitalize(),
          _nome(nomes.PAISES, f["pais"]),
          _nome(nomes.EXECUCOES, f["status"]) or "Ainda não lida", f["iniciada_em"], f["eventos"],
          f["leituras"], f["leituras_com_sucesso"],
          *("" if f[campo] is None else f[campo] for campo in
            ("itens_lidos", "itens_novos", "itens_repetidos", "itens_descartados")),
          f["ultima_publicacao"],
          f["mensagem_erro"] or ("Sem publicar há mais de 180 dias" if f["parada"] else "")]
         for f in consultas.listar_fontes(conexao)],
        sobre="De onde vêm os dados e como foi a última leitura", periodo=ULTIMA_COLETA,
        fonte="registro de execuções do Farejo",
        condicoes={"Situação": {"Funcionando": "bom", "Leitura incompleta": "atencao",
                                "Não respondeu": "ruim"}},
    )


def aba_metodologia(livro: Livro) -> None:
    pesos = "; ".join(f"{territorio.CRITERIOS[c].lower()} ({p})" for c, p in territorio.PESOS.items())
    neutro = ("Sem as lojas próprias, não usa porte mínimo nem distância, e os outros pesos crescem na "
              "mesma proporção.")
    metodos = inteligencia.METODOS
    linhas = [
        ("Índice das cidades", f"Soma de 0 a 100: {pesos}. Só entram cidades sem unidade própria e com "
         f"o porte que três em cada quatro cidades da rede alcançam. {neutro}",
         "Os pesos são hipóteses. Não mede vendas, lucro, aluguel nem território contratado."),
        ("Relevância", "Nota de 1 a 5: 1, mais a ligação com o negócio (0 a 2), mais 1 ponto por fonte "
         "primária, consequência direta, prazo aberto ou cidade com unidade própria.",
         "Sem ligação com o negócio, a nota não passa de 2. Não mede impacto financeiro."),
        ("Alertas", f"Nota {painel.RELEVANCIA_DE_ALERTA} ou 5 nos últimos {painel.VALIDADE_DO_ALERTA} "
         "dias, consulta pública aberta ou fonte com problema.",
         "Os limites são hipóteses de trabalho."),
        ("Oportunidades", " ".join(f"{r['nome']}: {r['como']}" for r in oportunidades.REGRAS.values()),
         "São sinais para conferir. Nenhuma regra mede retorno."),
        ("Lojas abertas", metodos["abertas"], "A lista é a que a rede publica e pode estar atrasada."),
        ("Lojas em breve", metodos["anunciadas"], "O anúncio não garante a abertura."),
        ("Unidades declaradas", metodos["unidades_declaradas"], "Não é conferido pelo Farejo."),
        ("Registros no MAPA", metodos["registros_mapa"], "Quem não tem registro não aparece."),
        ("Formas farmacêuticas", metodos["formas"],
         "Uma forma ausente do site pode ser oferecida e não divulgada."),
        ("Tendências", "Compara dois períodos seguidos, só com fontes lidas sem lacunas nos dois. "
         "Alta ou queda exige diferença maior que a oscilação comum de contagens pequenas.",
         "Conta publicações, e não a importância do tema no mercado."),
        ("Situação dos documentos", "Sai do título e do texto dos documentos coletados.",
         "“Publicada” não quer dizer que a vigência foi confirmada."),
        ("Tipo de evidência", "Sai do tipo de publicação informado pelo PubMed e do texto do resumo.",
         "Não avalia a qualidade do estudo."),
        ("Datas", "A data do acontecimento é a da publicação. Sem ela, vale a da coleta.",
         "Algumas fontes não informam data."),
    ]
    livro.tabela(
        "Metodologia", "Como cada número é calculado",
        [Coluna("Assunto", 26), Coluna("Como é feito", 90), Coluna("O que não prova", 70)], linhas,
        sobre="Resumo das regras; a versão completa está em docs/metodologia.md",
        periodo="regras em uso nesta exportação", fonte="código do Farejo",
    )


# --- As exportações -----------------------------------------------------------------------------------

def completa(conexao: psycopg.Connection, temas: list[dict], dias: int) -> bytes:
    dados = painel.painel(conexao, temas, dias)
    quadro = territorio.carregar(conexao)
    comparativo = inteligencia.comparativo(conexao)
    eventos = _listar_eventos(conexao, SEM_FILTRO)
    livro = _livro(
        conexao, "Farejo", "Relatório completo do mercado de manipulação veterinária",
        f"indicadores de {dados['inicio']:%d/%m/%Y} a {dados['fim']:%d/%m/%Y}; "
        f"eventos de {_periodo_dos(eventos['itens'])}",
        capa="Resumo executivo", pular_vazias=True,
    )
    aba_mercado(livro, mercado.respostas(conexao))
    aba_oportunidades(livro, oportunidades.listar(conexao, temas))
    aba_indicadores(livro, dados)
    aba_eventos(livro, eventos["itens"], _periodo_dos(eventos["itens"]), _corte(eventos))
    redes, com_lista = aba_concorrentes(livro, comparativo)
    aba_condicoes(livro, conexao)
    aba_lojas(livro, conexao)
    aba_formas(livro, conexao)
    aba_produtos(livro, conexao)
    aba_paginas(livro, conexao)
    aba_vagas(livro, conexao)
    ranking, cidades = aba_ranking(livro, quadro)
    aba_reforco(livro, quadro)
    aba_estados(livro, conexao, quadro)
    aba_farmacias(livro, conexao)
    _regulatorio(livro, conexao)
    _tendencias(livro, conexao, temas, dias, dados)
    briefings = abas_briefings(livro, conexao)
    aba_historico(livro, conexao)
    aba_fontes(livro, conexao)
    aba_metodologia(livro)

    complementos = _complementos(dados["indicadores"])
    livro.secao("Números principais")
    livro.numeros([
        (INDICADORES[nome], dados["indicadores"][nome]["valor"],
         complementos.get(nome, dados["indicadores"][nome]["periodo"].capitalize()))
        for nome in ("novos", "relevantes", "alertas", "unidades", "oportunidades", "regulatorio",
                     "estudos", "fontes")
    ])
    # Na capa, só a análise feita para a empresa de agora.
    briefings = [b for b in briefings if b["empresa"] == quadro.empresa]
    if briefings:
        ultimo = briefings[0]
        livro.secao(f"Briefing de {ultimo['periodo_fim']:%d/%m/%Y}: {ultimo['titulo']}")
        livro.lista([(i["acao_recomendada"], f"{nomes.PRIORIDADES[i['prioridade']]}, "
                      f"{nomes.AREAS[i['area_dona']]}") for i in ultimo["insights"][:5]], "")
    livro.secao("O que pede leitura")
    enderecos = {e["id"]: e["url"] for e in eventos["itens"]}
    livro.lista(
        [(Link(a["titulo"], enderecos.get(a["evento_id"])), a["motivo"].capitalize())
         for a in dados["alertas"]], "Nenhum alerta no momento.")
    _capa_cidades(livro, quadro)
    _grafico_redes(livro, redes, com_lista)
    livro.nova_pagina()  # Sem isso, o segundo gráfico sai partido entre duas folhas.
    _grafico_cidades(livro, ranking, cidades)
    return livro.fechar(LIMITES)


def _corte(eventos: dict) -> str:
    """Avisa quando a lista foi cortada, para a ausência não passar despercebida."""
    if eventos["total"] <= len(eventos["itens"]):
        return ""
    return (f"Há {nomes.numero(eventos['total'])} eventos; este arquivo traz os "
            f"{nomes.numero(len(eventos['itens']))} primeiros. Use filtros para ver os demais.")


def _capa_cidades(livro: Livro, quadro: territorio.Territorio) -> None:
    livro.secao("Cidades para investigar primeiro")
    livro.lista(
        [(f"{c['posicao']}. {nomes.cidade(c)}: índice {c['indice']}",
          f"{nomes.plural(c['clinicas'], 'clínica', 'clínicas')}; "
          f"{nomes.plural(c['concorrentes'], 'concorrente encontrado', 'concorrentes encontrados')}")
         for c in quadro.novas[:5]], "Nenhuma cidade no ranking.")


def _grafico_redes(livro: Livro, aba, total: int) -> None:
    livro.secao("Lojas por rede")
    livro.grafico(aba, 1, (3, 4), total, ("concorrencia", "neutro"))


def _grafico_cidades(livro: Livro, aba, total: int) -> None:
    livro.secao("Índice das dez primeiras cidades, de 0 a 100")
    livro.grafico(aba, 2, (4,), min(total, 10), ("expansao",))


def _regulatorio(livro: Livro, conexao: psycopg.Connection) -> dict:
    dados = inteligencia.regulatorio(conexao)
    aba_documentos(livro, conexao)
    aba_normas(livro, dados)
    return dados


def _tendencias(
    livro: Livro, conexao: psycopg.Connection, temas: list[dict], dias: int, dados: dict
) -> dict:
    inovacao = painel.inovacao(conexao)
    aba_tendencias(livro, inteligencia.tendencias(conexao, temas, dias))
    aba_semanas(livro, dados)
    aba_estudos(livro, conexao)
    aba_inpi(livro, inovacao)
    aba_faltas(livro, conexao)
    aba_series(livro, conexao)
    return inovacao


def eventos_filtrados(conexao: psycopg.Connection, filtros: dict) -> bytes:
    eventos = _listar_eventos(conexao, filtros)
    periodo = _periodo_dos(eventos["itens"], filtros.get("dias"))
    livro = _livro(conexao, "Eventos", "Acontecimentos do Farejo, com os filtros da tela", periodo,
                   [("Filtros", _descrever_filtros(conexao, filtros))])
    aba_eventos(livro, eventos["itens"], periodo, _corte(eventos))
    aba_metodologia(livro)
    notas = [e["relevancia"] for e in eventos["itens"] if e["relevancia"]]
    livro.secao("Números principais")
    livro.numeros([
        ("Eventos", eventos["total"], "Com estes filtros"),
        ("Relevantes", sum(n >= 4 for n in notas), "Nota 4 ou 5"),
        ("Fontes", len({e["fonte"] for e in eventos["itens"]}), "Que publicaram algum deles"),
        ("Sem data", sum(e["publicado_em"] is None for e in eventos["itens"]),
         "A fonte não informa; vale a da coleta"),
    ])
    return livro.fechar(LIMITES)


def _descrever_filtros(conexao: psycopg.Connection, filtros: dict) -> str:
    """Diz em palavras o que foi filtrado, para o arquivo se explicar sozinho."""
    def buscar(consulta: str, valor: int) -> str:
        linha = conexao.execute(consulta, (valor,)).fetchone()
        return linha["nome"] if linha else f"código {valor}"

    leitores: dict[str, tuple[str, Callable]] = {
        "busca": ("Busca", lambda v: f"“{v}”"),
        "dias": ("Período", lambda v: f"últimos {v} dias"),
        "categoria": ("Categoria", nomes.CATEGORIAS.get),
        "relevancia": ("Relevância", lambda v: f"{v} ou mais"),
        "concorrente_id": ("Concorrente", lambda v: buscar(
            "SELECT nome FROM concorrentes WHERE id = %s", v)),
        "fonte": ("Fonte", lambda v: buscar("SELECT nome FROM fontes WHERE id = %s", v)),
        "pais": ("País da fonte", lambda v: nomes.PAISES.get(v, v)),
        "uf": ("Estado citado", str),
        "cidade": ("Cidade citada", lambda v: buscar(
            "SELECT nome || ' (' || uf || ')' AS nome FROM municipios WHERE codigo = %s", v)),
        "area": ("Área", nomes.AREAS.get),
        "tema": ("Tema", str),
        "situacao": ("Enviado para análise",
                     {"novos": "ainda não", "exportados": "já enviado"}.get),
        "validacao": ("Verificação", nomes.VALIDACOES.get),
        "tipo": ("Tipo", {"panorama": "panoramas calculados"}.get),
    }
    partes = [f"{rotulo}: {ler(filtros[campo])}" for campo, (rotulo, ler) in leitores.items()
              if filtros.get(campo) and ler(filtros[campo])]
    return "; ".join(partes) or "Nenhum: todos os acontecimentos"


def concorrentes(conexao: psycopg.Connection) -> bytes:
    comparativo = inteligencia.comparativo(conexao)
    livro = _livro(conexao, "Concorrentes", "Redes acompanhadas, lojas, formas, preços e vagas",
                   ULTIMA_COLETA)
    redes, com_lista = aba_concorrentes(livro, comparativo)
    aba_condicoes(livro, conexao)
    aba_lojas(livro, conexao)
    aba_formas(livro, conexao)
    aba_produtos(livro, conexao)
    aba_paginas(livro, conexao)
    aba_vagas(livro, conexao)
    aba_metodologia(livro)
    rivais = [e for e in comparativo["empresas"] if not e["propria"]]
    lidas = [e for e in rivais if e["abertas"] is not None]
    empresa = minha_empresa.nome(conexao)
    livro.secao("Números principais")
    livro.numeros([
        ("Empresas comparadas", len(rivais), f"No Brasil, sem contar a {empresa}" if empresa else "No Brasil"),
        ("Lojas concorrentes abertas" if empresa else "Lojas abertas", sum(e["abertas"] for e in lidas),
         f"Em {nomes.plural(len(lidas), 'rede', 'redes')} com lista pública"),
        ("Em breve", sum(e["anunciadas"] for e in lidas), "Anunciadas, sem data"),
        ("Formas só de concorrentes", len(inteligencia.formas(conexao)["so_concorrentes"]),
         f"Ausentes do site da {empresa}" if empresa else "Depende da empresa escolhida"),
    ])
    _grafico_redes(livro, redes, com_lista)
    return livro.fechar(LIMITES)


def territorial(conexao: psycopg.Connection) -> bytes:
    quadro = territorio.carregar(conexao)
    livro = _livro(conexao, "Expansão", "Onde investigar, onde reforçar e quem já está em cada cidade",
                   f"{ULTIMA_COLETA}; clínicas do IBGE de {consultas.anos_ibge(conexao)['ano']}")
    ranking, total = aba_ranking(livro, quadro)
    aba_reforco(livro, quadro)
    aba_estados(livro, conexao, quadro)
    aba_lojas(livro, conexao)
    aba_farmacias(livro, conexao)
    aba_metodologia(livro)
    livro.secao("Números principais")
    livro.numeros([
        ("Cidades no ranking", total, "Com clínicas contadas pelo IBGE" if quadro.neutro
         else f"Com porte e sem unidade da {quadro.empresa}"),
        ("Cidades com unidade própria", len(quadro.adensar), "Com clínicas contadas pelo IBGE"),
        ("Cobertura baixa", sum("baixa_cobertura" in quadro.sinais(c) for c in quadro.adensar),
         "Muitas clínicas por unidade"),
        ("Clínicas por unidade", quadro.clinicas_por_unidade_tipica, "Mediana da rede"),
    ])
    _capa_cidades(livro, quadro)
    _grafico_cidades(livro, ranking, total)
    return livro.fechar(LIMITES)


def regulatoria(conexao: psycopg.Connection) -> bytes:
    livro = _livro(conexao, "Regulatório", "Documentos do MAPA e da FDA e normas citadas",
                   "todos os documentos guardados")
    dados = _regulatorio(livro, conexao)
    aba_metodologia(livro)
    livro.secao("Números principais")
    livro.numeros([
        ("Documentos", dados["total"], "MAPA e FDA"),
        ("Prazos abertos", len(dados["prazos_abertos"]), "Consultas que recebem contribuições"),
        ("Propostas e consultas", len(dados["propostas"]), "Ainda não são obrigação"),
        ("Sem efeito", len(dados["sem_efeito"]), "Cancelados por outro documento"),
    ])
    livro.secao("Mais relevantes")
    livro.lista([(Link(d["titulo"], d["url"]), f"Nota {d['relevancia']}. "
                  f"{nomes.NATUREZAS[d['natureza']]}. {nomes.SITUACOES[d['situacao']]}")
                 for d in dados["destaques"][:8]], "Nenhum documento com nota 4 ou 5.")
    return livro.fechar(LIMITES)


def tendencias_e_estudos(conexao: psycopg.Connection, temas: list[dict], dias: int) -> bytes:
    dados = painel.painel(conexao, temas, dias)
    livro = _livro(conexao, "Tendências e estudos", "Temas, pesquisas, marcas, patentes e economia",
                   f"temas de {dados['inicio']:%d/%m/%Y} a {dados['fim']:%d/%m/%Y}; estudos e "
                   "patentes de todo o histórico")
    inovacao = _tendencias(livro, conexao, temas, dias, dados)
    aba_formas(livro, conexao)
    aba_metodologia(livro)
    livro.secao("Números principais")
    livro.numeros([
        ("Estudos", len(inovacao["estudos"]), "Guardados do PubMed"),
        ("Marcas e patentes", len(inovacao["inpi"]), "Nas revistas do INPI lidas"),
        ("Publicações no período", dados["indicadores"]["novos"]["valor"], f"Últimos {dias} dias"),
        ("Fontes comparáveis", dados["indicadores"]["novos"]["comparacao"]["atual"],
         "Publicações em fontes lidas nos dois períodos"),
    ])
    return livro.fechar(LIMITES)


def briefings_e_insights(conexao: psycopg.Connection) -> bytes:
    livro = _livro(conexao, "Briefings e recomendações", "Análises do Claude, importadas",
                   "todo o histórico de análises")
    completos = abas_briefings(livro, conexao)
    recomendacoes = [i for b in completos for i in b["insights"]]
    livro.secao("Números principais")
    livro.numeros([
        ("Briefings", len(completos), "Importados até hoje"),
        ("Recomendações", len(recomendacoes), "Cada uma com fonte"),
        ("Prioridade alta", sum(i["prioridade"] == "alta" for i in recomendacoes),
         "Pedem ação primeiro"),
    ])
    return livro.fechar(LIMITES)


def oportunidades_abertas(conexao: psycopg.Connection, temas: list[dict]) -> bytes:
    dados = oportunidades.listar(conexao, temas)
    livro = _livro(conexao, "Oportunidades", "Sinais que pedem uma decisão, com prova e ação sugerida",
                   ULTIMA_COLETA)
    aba_oportunidades(livro, dados)
    aba_metodologia(livro)
    livro.secao("Números principais")
    livro.numeros([(nome, dados["totais"][situacao], sobre) for (situacao, nome), sobre in zip(
        oportunidades.SITUACOES.items(),
        ("Ainda sem decisão", "Em teste", "Já resolvidas", "Com o motivo registrado"), strict=True)])
    return livro.fechar(LIMITES)


def nome_do_arquivo(assunto: str) -> str:
    return f"farejo-{assunto}-{datetime.now(FUSO):%Y-%m-%d}.xlsx"
