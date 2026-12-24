"""Battlecard de uma cidade para levar: em PDF, para ler e imprimir, ou em planilha, para trabalhar.

Recebe pronto o que 'battlecard.da_cidade' montou e não calcula nada de novo. Fato, hipótese e
item a investigar continuam separados nos dois formatos.
"""

import re
from datetime import date, datetime

from src import nomes, robustez
from src.excel import FUSO, Coluna, Link, Livro, dia_publicado
from src.folha import SUAVE, Folha
from src.painel import sem_acento
from src.planilhas import GRAUS, SETOR

# No PDF, as farmácias humanas de uma capital ocupariam páginas; a planilha traz todas.
REGISTROS_NO_PDF = 25
PRODUTOS_NO_PDF = 6
SEM_ANALISE = ("Sem análise importada. Posicionamento, pontos fortes e pontos fracos dependem da "
               "leitura feita no Claude Pro, e o Farejo não os deduz.")
CNPJ = {
    "ativa": "CNPJ ativo", "baixada": "CNPJ baixado", "inapta": "CNPJ inapto",
    "suspensa": "CNPJ suspenso", "nula": "CNPJ nulo",
}
BLOCOS = (
    ("Fatos", "Fato", "Têm fonte.", "financeiro", "fatos"),
    ("Hipóteses", "Hipótese", "Oportunidades e pontos de atenção. Precisam de confirmação.", "geral",
     "hipoteses"),
    ("Recomendações", "Recomendação", "O que investigar antes de decidir.", "regulatorio",
     "investigar"),
)


def nome_do_arquivo(cidade: dict, extensao: str) -> str:
    """Só letras, números e hífen: o nome vai no cabeçalho da resposta."""
    simples = re.sub(r"[^a-z0-9]+", "-", sem_acento(cidade["nome"]).lower()).strip("-")
    return f"battlecard-{simples}-{cidade['uf'].lower()}-{datetime.now(FUSO):%Y-%m-%d}.{extensao}"


def _data(valor: date | datetime | str | None) -> str:
    if valor is None:
        return "Sem data"
    if isinstance(valor, str):
        valor = date.fromisoformat(valor)
    if isinstance(valor, datetime):
        valor = valor.astimezone(FUSO)
    return f"{valor:%d/%m/%Y}"


def _resumo(f: dict) -> str:
    c = f["cidade"]
    texto = f"Battlecard da cidade. Região de {c['regiao_imediata']}."
    if c["mais_proxima"]:
        texto += (f" Unidade da {f['empresa']} mais próxima{', fora da cidade' if c['proprias'] else ''}: "
                  f"{c['mais_proxima']}, a {nomes.numero(c['distancia_km'])} km.")
    return texto


def _numeros(f: dict) -> list[tuple[str, str, str]]:
    """Os seis números do topo da ficha, com o mesmo contexto da tela."""
    c = f["cidade"]

    def valor(campo: str, antes: str = "") -> str:
        return "Sem dado" if c[campo] is None else antes + nomes.numero(c[campo])

    if c["clinicas"] is None:
        clinicas = "O IBGE não divulga"
    elif c["crescimento"] is None:
        clinicas = "Sem base para comparar"
    else:
        clinicas = f"{c['crescimento']:+.0f}% em dois anos"
    taxa = c["crescimento_populacao"]
    if f["ranking"]["neutro"]:
        proprias = "A empresa não publica as lojas"
    elif c["proprias_em_breve"]:
        proprias = f"Mais {c['proprias_em_breve']} em breve"
    elif c.get("clinicas_por_unidade"):
        proprias = f"{nomes.numero(c['clinicas_por_unidade'])} clínicas para cada"
    else:
        proprias = "Nenhuma em breve"
    return [
        ("Clínicas veterinárias", valor("clinicas"), clinicas),
        ("Concorrentes diretos", nomes.numero(c["concorrentes"]),
         "Encontrados. Mais " + nomes.plural(c["mistas"], "farmácia humana", "farmácias humanas")),
        (f"Lojas da {f['empresa']}", "Sem dado" if f["ranking"]["neutro"] else
         nomes.numero(c["proprias"]), proprias) if f["empresa"] else
        ("Lojas de redes", nomes.numero(c["rivais"]),
         f"Mais {c['anunciadas']} em breve" if c["anunciadas"] else "Nenhuma em breve"),
        ("População", valor("populacao"),
         "Sem taxa" if taxa is None else f"{nomes.numero(taxa, 2)}% ao ano entre os Censos"),
        ("Renda por pessoa", valor("renda_por_pessoa", "R$ "), "Por mês, Censo de 2022"),
        ("PIB por pessoa", valor("pib_por_pessoa", "R$ "), "Por ano. Não entra no índice"),
    ]


def _fora_do_ranking(f: dict) -> str:
    c = f["cidade"]
    if c["proprias"] or c["proprias_em_breve"]:
        texto = f"O índice serve para cidades sem unidade da {f['empresa']}."
        if c.get("cobertura_relativa"):
            texto += (f" Aqui há {nomes.numero(c['clinicas_por_unidade'])} clínicas por unidade, "
                      f"{nomes.numero(c['cobertura_relativa'], 1)} vezes a mediana da rede.")
        return texto
    if c["registros_proprios"]:
        return f"Fora do ranking: o MAPA já tem registro da {f['empresa']} nesta cidade."
    if f["ranking"]["neutro"]:
        return "Fora do ranking: o IBGE não divulga clínicas veterinárias nesta cidade."
    return (f"Fora do ranking, que só inclui cidades com {f['ranking']['minimo_clinicas']} clínicas "
            "ou mais, segundo o IBGE.")


def _peso(valor: float) -> str:
    return nomes.numero(valor, 0 if valor == int(valor) else 1)


def _comparacao(f: dict) -> str:
    comparados = f["portfolio"]["comparados"]
    if not f["empresa"]:
        return "Escolha a sua empresa em Configurações para comparar as formas dela com as da cidade."
    if not comparados:
        return ("Nenhum concorrente encontrado na cidade publica a lista de formas: não há como "
                "comparar.")
    return f"Comparação com os sites de {', '.join(comparados)}. {f['portfolio']['limites']}"


def _cadastro(registro: dict) -> str:
    situacao = CNPJ.get(registro["situacao_cadastral"], "CNPJ não consultado")
    return situacao if registro["situacao"] == "ativo" else f"Saiu da lista do MAPA. {situacao}"


# --- PDF ---------------------------------------------------------------------------------

def em_pdf(f: dict) -> bytes:
    c, ranking = f["cidade"], f["ranking"]
    folha = Folha(nomes.cidade(c), _resumo(f), f["sinais"])
    folha.numeros(_numeros(f))
    folha.paragrafo(f"Visão da empresa: {f['empresa'] or SETOR}", 8.5, SUAVE)

    folha.secao("Leitura da cidade")
    for nome, _, explicacao, tom, chave in BLOCOS:
        folha.bloco(nome, explicacao, tom,
                    [(i["texto"], f"Base: {i['base']}") for i in f["analise"][chave]])

    if c.get("composicao"):
        folha.secao(f"Índice {c['indice']} de 100: {c['posicao']}ª de {ranking['total']} cidades"
                    + ("" if ranking["neutro"] else f" sem unidade da {f['empresa']}"),
                    "Exploratório: os pesos são hipóteses e não medem vendas nem "
                    f"lucro. {robustez.em_frase(ranking['firmeza'])}", minimo=100)
        folha.barras([(ranking["criterios"][k], pontos, ranking["pesos"][k],
                       f"{nomes.numero(pontos, 1)} de {_peso(ranking['pesos'][k])}")
                      for k, pontos in c["composicao"].items()], "expansao")
    else:
        folha.secao("Índice", minimo=20)
        folha.paragrafo(_fora_do_ranking(f))

    folha.secao("Oportunidades de diferenciação", _comparacao(f), minimo=30)
    if f["empresa"] and f["portfolio"]["comparados"]:
        for rotulo, formas in ((f"Só a {f['empresa']} anuncia", f["portfolio"]["so_nos_anunciamos"]),
                               ("Só concorrentes da cidade anunciam",
                                f["portfolio"]["so_eles_anunciam"])):
            folha.paragrafo(f"{rotulo}: {', '.join(formas) or 'nenhuma forma'}.")

    _concorrentes_no_pdf(folha, f)
    _presenca_no_pdf(folha, f)
    _movimentos_no_pdf(folha, f)

    folha.secao("Limites desta ficha", minimo=30)
    for limite in f["limites"]:
        folha.paragrafo(limite)
    folha.secao("Fontes de comprovação")
    folha.tabela([("Fonte", 0.44), ("Endereço", 0.4), ("Lida em", 0.16)],
                 [[x["nome"], Link(x["url"], x["url"]),
                   _data(x["lida_em"]) if x["lida_em"] else "Ainda não lida"] for x in f["fontes"]])
    return folha.fechar()


def _concorrentes_no_pdf(folha: Folha, f: dict) -> None:
    folha.secao("Concorrentes identificados", "O que cada empresa divulga e onde aparece. Não "
                "encontrar um concorrente não prova que ele não exista.", minimo=30)
    if not f["concorrentes"]:
        folha.paragrafo("Nenhuma rede acompanhada foi encontrada na cidade.")
        return
    folha.tabela(
        [("Empresa", 0.26), ("Abertas", 0.1), ("Em breve", 0.1), ("Registros no MAPA", 0.12),
         ("Produtos e serviços divulgados", 0.42)],
        [[Link(x["nome"], x["site"]), str(x["abertas"]), str(x["anunciadas"]), str(x["registros"]),
          _divulgado(x)] for x in f["concorrentes"]], numericas=(1, 2, 3))
    for x in f["concorrentes"]:
        analise = x["analise_ia"]
        if not analise:
            continue
        cartao = analise["cartao"]
        folha.bloco(x["nome"], f"Leitura da IA de {_data(analise['periodo_fim'])}. Confira a fonte.",
                    "concorrencia", [
                        ("Pontos fortes: " + "; ".join(cartao.get("pontos_fortes") or ["não citados"]), ""),
                        ("Pontos fracos: " + "; ".join(cartao.get("pontos_fracos") or ["não citados"]), ""),
                        (f"Movimento recente: {cartao['movimento_recente']}", ""),
                        (f"Como responder: {cartao['como_responder']}", "Fontes: " + "; ".join(
                            e["titulo"] for e in analise["evidencias"] or [])),
                    ])
    if not any(x["analise_ia"] for x in f["concorrentes"]):
        folha.paragrafo(SEM_ANALISE, 8.5, SUAVE)


def _divulgado(empresa: dict) -> str:
    partes = []
    if empresa["formas"]:
        partes.append("Formas: " + ", ".join(empresa["formas"]))
    if empresa["produtos"]:
        restantes = len(empresa["produtos"]) - PRODUTOS_NO_PDF
        partes.append("Produtos: " + ", ".join(empresa["produtos"][:PRODUTOS_NO_PDF])
                      + (f" e mais {restantes}, listados na planilha" if restantes > 0 else ""))
    return "\n".join(partes) or "Catálogo não lido"


def _presenca_no_pdf(folha: Folha, f: dict) -> None:
    folha.secao("Presença territorial", minimo=30)
    if f["lojas"]:
        folha.tabela([("Loja de rede", 0.6), ("Situação", 0.18), ("Vista pela 1ª vez", 0.22)],
                     [[f"{x['rede']}: {x['nome']}", nomes.LOJAS[x["situacao"]],
                       _data(x["primeira_vista"])] for x in f["lojas"]])
    else:
        folha.paragrafo("Nenhuma loja das redes com lista pública.")
    registros = f["registros"]
    if not registros:
        folha.paragrafo("Nenhum manipulador registrado no MAPA nesta cidade.")
        return
    folha.tabela(
        [("Registro no MAPA", 0.5), ("Tipo", 0.24), ("Cadastro", 0.26)],
        [[x["nome"], x["empresa"] or nomes.REGISTROS[x["tipo"]], _cadastro(x)]
         for x in registros[:REGISTROS_NO_PDF]])
    if len(registros) > REGISTROS_NO_PDF:
        folha.paragrafo(f"Mostrados {REGISTROS_NO_PDF} de {len(registros)} registros, com redes e "
                        "farmácias só veterinárias primeiro. A planilha traz todos.", 8.5, SUAVE)


def _movimentos(f: dict) -> list[tuple]:
    """Tudo o que aconteceu, em uma lista só: data, tipo, texto com link e origem."""
    linhas = [(dia_publicado(e["publicado_em"]), "Acontecimento", Link(e["titulo"], e["url"]),
               e["fonte"]) for e in f["eventos"]]
    linhas += [(date.fromisoformat(m["data"]), "Movimento de concorrente",
                Link(m["titulo"], m["url"]), x["nome"])
               for x in f["concorrentes"] for m in x["movimentos"]]
    linhas += [(v["publicada_em"], "Vaga", Link(v["cargo"], v["url"]), v["empresa"] or "Não informada")
               for v in f["vagas"]]
    linhas += [(h["alterado_em"].astimezone(FUSO).date(), "Mudança entre coletas",
                f"{h['item']}: {h['campo'].replace('_', ' ')} passou de "
                f"“{h['valor_anterior'] or 'vazio'}” para “{h['valor_novo'] or 'vazio'}”",
                "Histórico do Farejo") for h in f["historico"]]
    return sorted(linhas, key=lambda linha: linha[0] or date.min, reverse=True)


def _movimentos_no_pdf(folha: Folha, f: dict) -> None:
    linhas = _movimentos(f)
    folha.secao("Movimentos recentes", minimo=30)
    if not linhas:
        folha.paragrafo("Nenhum acontecimento, vaga ou mudança ligados à cidade até agora.")
        return
    folha.tabela([("Data", 0.12), ("Tipo", 0.2), ("O que houve", 0.48), ("Origem", 0.2)],
                 [[_data(quando), tipo, texto, origem] for quando, tipo, texto, origem in linhas])


# --- Planilha ---------------------------------------------------------------------------------

def em_excel(f: dict) -> bytes:
    c, ranking = f["cidade"], f["ranking"]
    lidas = [x["lida_em"] for x in f["fontes"] if x["lida_em"]]
    livro = Livro(nomes.cidade(c), _resumo(f), [
        ("Período analisado", "situação na última coleta"), ("Última coleta", max(lidas, default=None)),
        ("Empresa", f["empresa"] or SETOR), ("Sinais", "; ".join(f["sinais"]) or "nenhum")])
    periodo = "situação na última coleta"
    livro.tabela(
        "Leitura", "Fatos, hipóteses e recomendações",
        [Coluna("Tipo", 18), Coluna("Afirmação", 90), Coluna("Base", 60)],
        [[nome, i["texto"], i["base"]] for _, nome, *_, chave in BLOCOS for i in f["analise"][chave]],
        sobre="O que se sabe, o que se supõe e o que falta confirmar", cor="expansao",
        periodo=periodo, fonte="indicada em cada linha",
        limites="Fatos têm fonte. Hipóteses precisam de confirmação. Recomendações dizem o que "
                "investigar.",
        condicoes={"Tipo": {"Fato": "bom", "Hipótese": "atencao", "Recomendação": "neutro"}},
    )
    livro.tabela(
        "Índice", "Composição do índice",
        [Coluna("Critério", 46), Coluna("Pontos obtidos", 15, "decimal"),
         Coluna("Pontos possíveis", 15, "decimal")],
        [[ranking["criterios"][k], pontos, ranking["pesos"][k]]
         for k, pontos in (c.get("composicao") or {}).items()],
        sobre=f"Índice {c['indice']} de 100, {c['posicao']}ª de {ranking['total']} cidades. "
              f"{robustez.em_frase(ranking['firmeza'])}"
        if c.get("composicao") else "A cidade não entra no ranking", cor="expansao",
        periodo=periodo, fonte="IBGE, MAPA e sites das redes",
        limites="Exploratório: os pesos são hipóteses e não medem vendas nem lucro.",
        condicoes={"Pontos obtidos": "escala"}, vazio=_fora_do_ranking(f),
    )
    livro.tabela(
        "Concorrentes", "Concorrentes identificados",
        [Coluna("Empresa", 26, "link"), Coluna("Tipo", 24), Coluna("Abertas", 11, "inteiro"),
         Coluna("Em breve", 11, "inteiro"), Coluna("Registros no MAPA", 13, "inteiro"),
         Coluna("Formas anunciadas", 60), Coluna("Produtos divulgados", 50),
         Coluna("Pontos fortes (IA)", 44), Coluna("Pontos fracos (IA)", 44),
         Coluna("Como responder (IA)", 50)],
        [[Link(x["nome"], x["site"]), nomes.TIPOS.get(x["tipo"], x["tipo"]), x["abertas"],
          x["anunciadas"], x["registros"], ", ".join(x["formas"]) or "Catálogo não lido",
          ", ".join(x["produtos"]) or "Nenhum lido", *_da_analise(x["analise_ia"])]
         for x in f["concorrentes"]],
        sobre="Presença na cidade e o que cada empresa divulga", cor="concorrencia", periodo=periodo,
        fonte="sites das empresas, MAPA e análises importadas",
        limites=("" if any(x["analise_ia"] for x in f["concorrentes"]) else SEM_ANALISE + " ")
        + "Não encontrar um concorrente não prova que ele não exista.",
        vazio="Nenhuma rede acompanhada foi encontrada na cidade.",
    )
    livro.tabela(
        "Diferenciação", "Formas farmacêuticas comparadas",
        [Coluna("Forma", 40), Coluna("Leitura", 60)],
        [[forma, texto] for chave, texto in (
            ("so_nos_anunciamos", f"Só a {f['empresa']} anuncia: possível diferencial"),
            ("so_eles_anunciam", f"Só concorrentes da cidade anunciam: verificar se a {f['empresa']} oferece"))
         for forma in f["portfolio"][chave]],
        sobre="O que só um dos lados anuncia", cor="inovacao", periodo=periodo,
        fonte="sites das redes", limites=_comparacao(f), vazio="Nenhuma diferença encontrada.",
    )
    livro.tabela(
        "Lojas", "Lojas de redes na cidade",
        [Coluna("Rede", 24), Coluna("Loja", 46), Coluna("Situação", 16),
         Coluna("Vista pela 1ª vez", 14, "data"), Coluna("Fonte", 50, "link")],
        [[x["rede"], x["nome"], nomes.LOJAS[x["situacao"]], x["primeira_vista"],
          Link(x["url_unidades"] or "", x["url_unidades"])] for x in f["lojas"]],
        sobre="Abertas, em breve ou retiradas do site", cor="concorrencia", periodo=periodo,
        fonte="sites das redes", vazio="Nenhuma loja das redes com lista pública.",
        condicoes={"Situação": {"Aberta": "bom", "Em breve": "atencao", "Saiu do site": "ruim"}},
    )
    livro.tabela(
        "Registros no MAPA", "Manipuladores registrados na cidade",
        [Coluna("Registro", 14), Coluna("Estabelecimento", 50), Coluna("Classificação", 22),
         Coluna("Rede", 22), Coluna("Confiança", 12, "centro"), Coluna("Registro no MAPA", 14),
         Coluna("Cadastro", 22), Coluna("Aberta em", 13, "data"), Coluna("Autorizações", 44),
         Coluna("Como foi classificado", 60)],
        [[x["registro"], x["nome"], nomes.REGISTROS[x["tipo"]], x["empresa"],
          nomes.GRAUS[x["confianca"]], x["situacao"].capitalize(), _cadastro(x),
          x["empresa_aberta_em"], x["autorizacoes"], x["metodo"]] for x in f["registros"]],
        sobre="Quem pode manipular produtos veterinários", cor="concorrencia", periodo=periodo,
        fonte="MAPA e cadastro do CNPJ",
        limites="A classificação é automática: veja a confiança e o método. O nome de empresário "
                "individual é omitido.",
        condicoes={"Confiança": GRAUS}, vazio="Nenhum manipulador registrado no MAPA nesta cidade.",
    )
    livro.tabela(
        "Movimentos", "Movimentos recentes",
        [Coluna("Data", 13, "data"), Coluna("Tipo", 26), Coluna("O que houve", 90, "link"),
         Coluna("Origem", 34)],
        _movimentos(f), sobre="Acontecimentos, vagas e mudanças ligados à cidade", periodo="todo o "
        "histórico", fonte="indicada em cada linha",
        vazio="Nenhum acontecimento, vaga ou mudança ligados à cidade até agora.",
    )
    livro.tabela(
        "Fontes", "Fontes de comprovação",
        [Coluna("Fonte", 60), Coluna("Endereço", 80, "link"), Coluna("Lida em", 17, "datahora")],
        [[x["nome"], Link(x["url"], x["url"]), x["lida_em"]] for x in f["fontes"]],
        sobre="De onde saiu cada dado desta ficha", periodo=periodo,
        fonte="registro de execuções do Farejo",
    )
    livro.secao("Números principais")
    livro.numeros(_numeros(f))
    livro.secao("Leitura da cidade")
    livro.lista([(i["texto"], f"{nome}. Base: {i['base']}") for _, nome, *_, chave in BLOCOS
                 for i in f["analise"][chave]], "Nada a registrar.")
    return livro.fechar(f["limites"])


def _da_analise(analise: dict | None) -> tuple[str | None, ...]:
    if not analise:
        return "Sem análise", "Sem análise", "Sem análise"
    cartao = analise["cartao"]
    return ("\n".join(cartao.get("pontos_fortes") or []),
            "\n".join(cartao.get("pontos_fracos") or []), cartao["como_responder"])
