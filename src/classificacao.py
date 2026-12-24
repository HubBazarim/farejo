"""Classifica o que foi coletado: temas, situação normativa, tipo de evidência e relevância.

Não usa IA. Cada resultado sai de uma regra escrita e guarda o motivo, para que qualquer
pessoa possa conferir ou discordar. As regras estão em docs/metodologia.md. Tudo é refeito a
cada coleta, a partir dos textos gravados: mudar um tema no catálogo vale também para o passado.
"""

import re
from datetime import date, timedelta

import psycopg

from src.coletores import normalizar_texto

# Só o começo do texto entra na busca de temas: anexos longos falam de tudo.
TEXTO_LIDO = 6_000
TEXTO_CURTO = 600
AREAS = ("expansao", "comercial", "marketing", "pd", "suprimentos", "regulatorio", "estrategia")
AREA_DA_CATEGORIA = {
    "regulatorio": "regulatorio", "desenvolvimento": "pd", "suprimentos": "suprimentos",
}
# Coletores em que o evento é uma mudança percebida nos próprios dados da empresa.
MOVIMENTOS = {"unidades": "expansao", "catalogo": "comercial", "registros_mapa": "expansao",
              "paginas": "comercial"}
# Uma orientação técnica explica regra que já existe; por isso não soma ponto.
NATUREZAS_QUE_MUDAM_REGRA = {
    "proposta": "proposta de norma", "consulta_publica": "consulta pública",
    "norma": "norma publicada", "recall": "recall",
}

# Um recall de fora pode atingir insumo vendido aqui; uma regra de fora, não.
REGRAS = ("proposta", "consulta_publica", "norma", "orientacao_tecnica")


# --- Temas --------------------------------------------------------------------

def preparar_temas(catalogo: dict) -> list[dict]:
    return [
        {**tema, "termos": [f" {normalizar_texto(termo)} " for termo in tema["termos"]]}
        for tema in catalogo.get("temas", [])
    ]


def achar_temas(titulo: str, conteudo: str, temas: list[dict]) -> dict[str, str]:
    """{tema: 'titulo' ou 'texto'}. No texto longo, uma menção solta não basta."""
    alvo = f" {normalizar_texto(titulo)} "
    texto = f" {normalizar_texto(conteudo[:TEXTO_LIDO])} "
    minimo = 1 if len(conteudo) <= TEXTO_CURTO else 2
    achados = {}
    for tema in temas:
        if any(termo in alvo for termo in tema["termos"]):
            achados[tema["nome"]] = "titulo"
        elif not tema.get("so_titulo") and sum(
            texto.count(termo) for termo in tema["termos"]
        ) >= minimo:
            achados[tema["nome"]] = "texto"
    return achados


# --- Documentos oficiais --------------------------------------------------------

_OFICIO = r"Of[ií]cio[\s-]*(?:Circular)?\s*n[º°o.]*\s*\d+\s*[/-]\s*\d{4}(?:\s*[/-]\s*[A-Z_\d]+)*"
REVOGA = re.compile(
    rf"(?:torna(?:r|-se|ndo)?\s+sem\s+efeito|fica\s+revogado|revoga(?:-se)?)\s+(?:o\s+)?({_OFICIO})",
    re.I,
)
# O convite para discutir uma proposta não é a proposta.
REUNIAO = re.compile(r"^\s*(?:reuni[aã]o|encontro)\b", re.I)
PROPOSTA = re.compile(r"\bpropostas? de (?:portaria|instru|decreto|roteiro)|\bminuta\b", re.I)
NORMA_NOVA = re.compile(
    r"\bpublica[cç][aã]o\b.*\b(?:portaria|instru[cç][aã]o normativa|decreto|lei)\b"
    r"|\b(?:portaria|instru[cç][aã]o normativa|decreto|lei)\b.*\bpublica[cç][aã]o\b", re.I | re.S)
ORIENTACAO = re.compile(
    r"\b(?:orienta|esclareci|procedimento|fluxo|permite|ado[cç][aã]o|rito|altera[cç]|lista de lmr"
    r"|exig[eê]ncia|regras)", re.I)
VIGENCIA_PROPRIA = re.compile(
    r"este of[ií]cio[\s-]*circular entra em vigor na data de sua publica[cç][aã]o", re.I)
MESES = {m: n for n, m in enumerate(
    "janeiro fevereiro marco abril maio junho julho agosto setembro outubro novembro dezembro"
    .split(), 1)}
PRAZO_DE_CONTRIBUICAO = re.compile(
    r"(?:contribui[cç][oõ]es|coment[aá]rios|considera[cç][oõ]es|sugest[oõ]es|prazo)"
    r"[^.]{0,120}?at[eé] (?:o dia |a data de )?"
    r"(?:(\d{1,2})[/.](\d{1,2})[/.](\d{4})|(\d{1,2})[º°]? de ([a-zç]+) de (\d{4}))", re.I)


def chave_do_documento(numero: str) -> str:
    """'Ofício-Circular nº 2/2025/CGIPE' e 'Ofício Circular n° 2-2025-CGIPE' são o mesmo."""
    return re.sub(r"\bn(?:o|r)?\b", " ", normalizar_texto(re.sub(r"[º°/_.-]", " ", numero))).replace(
        "  ", " ").strip()


def prazo_de_contribuicao(texto: str) -> date | None:
    achado = PRAZO_DE_CONTRIBUICAO.search(" ".join(texto.split()))
    if not achado:
        return None
    dia, mes, ano = achado[1] or achado[4], achado[2] or achado[5], achado[3] or achado[6]
    try:
        return date(int(ano), int(mes) if mes.isdigit() else MESES[normalizar_texto(mes)], int(dia))
    except (KeyError, ValueError):
        return None


def classificar_documento(
    titulo: str, conteudo: str, natureza: str, prazo: date | None, hoje: date
) -> dict:
    """Natureza e situação de um documento. 'natureza' é a informada pela própria fonte."""
    assunto = titulo.split(":", 1)[-1]
    regra = None
    if natureza == "nao_identificada":
        if re.search(r"\brecalls?\b", titulo, re.I):
            natureza, regra = "recall", "o título informa um recall"
        elif REUNIAO.search(assunto):
            natureza, regra = "comunicado", "o documento convida para uma reunião"
        elif PROPOSTA.search(assunto):
            natureza, regra = "proposta", "o título fala em proposta ou minuta"
        elif ORIENTACAO.search(assunto) and not re.search(r"^\s*publica[cç]", assunto, re.I):
            natureza, regra = "orientacao_tecnica", "o assunto traz orientação ou procedimento"
        elif NORMA_NOVA.search(assunto):
            natureza, regra = "norma", "o documento comunica a publicação de uma norma"
        else:
            natureza, regra = "comunicado", "o assunto não traz regra nem orientação"
    else:
        regra = "natureza informada pela página do órgão"

    vigencia = None
    if natureza in ("proposta", "consulta_publica"):
        prazo = prazo or prazo_de_contribuicao(conteudo)
        if prazo:
            situacao = "em_consulta" if prazo >= hoje else "consulta_encerrada"
            regra += f"; contribuições até {prazo:%d/%m/%Y}"
        else:
            situacao = "nao_identificada"
            regra += "; o prazo não foi encontrado"
    elif natureza in ("recall", "comunicado"):
        situacao = "nao_se_aplica"
        regra += "; informa um fato e não cria regra"
    elif VIGENCIA_PROPRIA.search(" ".join(conteudo.split())):
        situacao, vigencia = "vigente", "publicacao"
        regra += "; o texto diz que vale desde a publicação"
    else:
        situacao = "publicada"
        regra += "; não foi encontrada revogação entre os documentos coletados"
    revoga = sorted({
        " ".join(achado.split()) for achado in REVOGA.findall(" ".join(f"{titulo} {conteudo}".split()))
    })
    return {"natureza": natureza, "situacao": situacao, "vigencia": vigencia, "prazo": prazo,
            "regra": regra, "revoga": revoga}


# --- Normas citadas ---------------------------------------------------------------

TIPOS_DE_NORMA = {
    "portaria": "Portaria", "instrucao normativa": "Instrução Normativa",
    "in": "Instrução Normativa", "decreto": "Decreto", "decreto lei": "Decreto-Lei",
    "lei": "Lei", "rdc": "RDC",
}
NORMA = re.compile(
    r"\b(Portaria|Instru[cç][aã]o Normativa|IN|Decreto-Lei|Decreto|Lei|RDC)\b"
    r"(?:\s*[-–]?\s*(?:IN|[A-Z][A-Z_]+(?:/[A-Z_]+)*))?,?\s*(?:n[º°o.]{0,3}\s*)?"
    r"(\d{1,2}\.\d{3}|\d{1,5})"
    r"(?:\s*/\s*(\d{4})|,?\s*de\s*\d{1,2}\s*[º°o]?\s*de\s*[a-zç]+\s*de\s*(\d{4})|,?\s*de\s*(\d{4}))"
)
REVOGACAO_DE_NORMAS = re.compile(r"\bficam? revogad[ao]s?\b:?(.{0,1200}?)(?=\bArt\. ?\d|$)", re.I | re.S)
PUBLICACAO_DE_NORMA = re.compile(
    r"\b(?:publica[cç][aã]o d[ao]|publicada a|publicado o|foi publicada?)\s+(.{0,120})", re.I | re.S)


def ler_normas(texto: str) -> set[tuple[str, int, int]]:
    """Normas citadas com número e ano. Sem o ano, a norma pode ser outra e fica de fora."""
    achadas = set()
    for tipo, numero, *anos in NORMA.findall(" ".join(texto.split())):
        ano = int(next(a for a in anos if a))
        if 1930 <= ano <= date.today().year:
            achadas.add((TIPOS_DE_NORMA[normalizar_texto(tipo)], int(numero.replace(".", "")), ano))
    return achadas


def situacoes_declaradas(texto: str) -> list[tuple[str, str, set]]:
    """(situação, trecho, normas). Uma lista de revogadas vale inteira; de "publicação da
    Portaria X, que atualiza a Instrução Y", só a primeira norma."""
    limpo = " ".join(texto.split())
    achados = []
    for trecho in PUBLICACAO_DE_NORMA.finditer(limpo):
        if primeira := NORMA.search(trecho[1]):
            achados.append(("publicada", trecho[0], ler_normas(primeira[0])))
    # Por último, porque a revogação prevalece sobre a publicação.
    achados += [
        ("revogada", trecho[0][:300], ler_normas(trecho[1]))
        for trecho in REVOGACAO_DE_NORMAS.finditer(limpo)
    ]
    return achados


# --- Estudos ------------------------------------------------------------------------

ESPECIES = {
    "Cães": "dog dogs canine canines", "Gatos": "cat cats feline felines",
    "Equinos": "horse horses equine", "Bovinos": "cattle bovine cow cows calves",
    "Aves": "bird birds avian poultry chickens", "Peixes": "fish trout salmon tilapia",
    "Roedores": "guinea pig pigs rat rats mice mouse hamster",
    "Coelhos": "rabbit rabbits", "Suínos": "swine piglet piglets",
    "Silvestres e exóticos": "wild wildlife zoo exotic reptile reptiles",
}
EVIDENCIAS = (
    ("consolidada", "o PubMed classifica como revisão sistemática, metanálise ou diretriz",
     r"meta analysis|systematic review|practice guideline|guideline", None),
    ("preliminar", "o título ou o resumo fala em piloto, preliminar ou relato de caso",
     r"case reports?", r"\b(pilot|preliminary|case (?:report|series)|proof of concept)\b"),
    ("revisao", "o PubMed ou o título classifica como revisão",
     r"review", r"^(?:advances in|review of|an? (?:review|overview))\b|\ba review\b"),
    ("clinico", "o PubMed classifica como ensaio clínico, ou o resumo descreve estudo prospectivo ou "
     "com animais de tutores",
     r"clinical trial.*|randomized controlled trial.*|clinical study.*|observational study.*",
     r"\bclient owned\b|\bprospective\b.*\b(?:clinical|with)\b|\bclinical trial\b"),
    ("experimental", "o resumo descreve experimento, farmacocinética ou comparação controlada",
     r"comparative study",
     r"\b(?:pharmacokinetics?|in vitro|healthy (?:adult )?\w+|experimental(?:ly)?|"
     r"were (?:randomly )?(?:assigned|treated)|crossover)\b"),
)


def classificar_estudo(
    titulo: str, tipos: list[str], descritores: list[str], resumo: str
) -> tuple[str, str | None, list[str]]:
    """Tipo de evidência, a regra aplicada e as espécies estudadas."""
    alvo = f"{normalizar_texto(titulo)}"
    corpo = f"{alvo} {normalizar_texto(' '.join(descritores))} {normalizar_texto(resumo)}"
    rotulos = [normalizar_texto(t) for t in tipos]
    evidencia, regra = "nao_identificada", None
    for nome, motivo, tipo, texto in EVIDENCIAS:
        # Descritores como "Prospective Studies" também valem como texto.
        onde = alvo if nome == "revisao" else corpo
        if any(re.fullmatch(tipo, r) for r in rotulos) or (texto and re.search(texto, onde)):
            evidencia, regra = nome, motivo
            break
    # As espécies saem do título e dos descritores; o resumo cita animais só como comparação.
    palavras = set(f"{alvo} {normalizar_texto(' '.join(descritores))}".split())
    especies = [nome for nome, termos in ESPECIES.items() if palavras & set(termos.split())]
    return evidencia, regra, especies


# --- Relevância ------------------------------------------------------------------------

def dar_nota(fatos: dict) -> tuple[int, list[str]]:
    """Nota de 1 a 5 e os motivos. Não considera a data: a mesma notícia mantém a nota."""
    negocio, motivos = 0, []
    if fatos["movimento"]:
        negocio, motivos = 2, ["mudança percebida nos dados de uma empresa acompanhada"]
    else:
        if fatos["empresa"]:
            negocio = 2 if fatos["empresa"] == "titulo" else 1
            motivos.append("empresa acompanhada no título" if negocio == 2
                           else "publicado por empresa acompanhada, ou cita uma delas")
        # Vale o tema mais próximo do negócio; no texto, ele pesa um ponto a menos.
        pontos, tema = max(
            ((t["peso"] - (onde == "texto"), t["nome"]) for t, onde in fatos["temas"]),
            default=(0, None),
        )
        if pontos > 0:
            negocio += pontos
            motivos.append(f"tema {'central' if pontos == 2 else 'relacionado'}: {tema}")
        negocio = min(negocio, 2)

    extras = []
    if fatos["origem"] in ("oficial", "cientifica") or fatos["movimento"]:
        extras.append("fonte primária")
    consequencias = [
        t["consequencia"] for t, onde in fatos["temas"] if onde == "titulo" and "consequencia" in t
    ]
    if fatos.get("so_texto"):
        return 3, [*motivos, *extras, "mudou só o texto da página: a nota não passa de 3"]
    if fatos["movimento"]:
        extras.append("mudou número ou valor na página" if fatos.get("so_texto") is False
                      else "mudança em loja, produto ou registro")
    elif fatos["natureza"] in NATUREZAS_QUE_MUDAM_REGRA:
        extras.append(NATUREZAS_QUE_MUDAM_REGRA[fatos["natureza"]])
    elif consequencias:
        extras.append(consequencias[0])
    if fatos["prazo_aberto"]:
        extras.append("prazo de contribuição aberto")
    if fatos["cidade_propria"]:
        extras.append("cidade com unidade própria")

    if fatos.get("de_fora"):
        motivos = ["regra de fora do Brasil: a nota não passa de 4", *motivos]
    if fatos["revogado"]:
        return min(2, 1 + negocio), [*motivos, "documento já sem efeito: a nota não passa de 2"]
    if not negocio:
        # Longe do negócio, a fonte ou a consequência não bastam.
        return (2 if extras else 1), [*extras, "sem ligação direta com o negócio: a nota não passa de 2"]
    return min(4 if fatos.get("de_fora") else 5, 1 + negocio + len(extras)), motivos + extras


# --- Gravação --------------------------------------------------------------------------

def atualizar(conexao: psycopg.Connection, catalogo: dict) -> None:
    with conexao.transaction():
        _classificar_documentos(conexao)
        _classificar_estudos(conexao)
        _avaliar_eventos(conexao, catalogo)


def _classificar_documentos(conexao: psycopg.Connection) -> None:
    hoje = date.today()
    documentos = {}
    for evento, titulo, conteudo, orgao, numero, publicado, natureza, prazo in conexao.execute(
        """
        SELECT d.evento_id, e.titulo, coalesce(e.conteudo, ''), d.orgao, d.numero,
               (e.publicado_em AT TIME ZONE 'UTC')::date,
               coalesce(d.natureza_fonte, 'nao_identificada'), d.prazo_fonte
        FROM documentos d JOIN eventos e ON e.id = d.evento_id ORDER BY e.publicado_em, e.id
        """
    ).fetchall():
        lido = classificar_documento(titulo, conteudo, natureza, prazo, hoje)
        lido |= {
            "evento": evento, "titulo": titulo, "conteudo": conteudo, "orgao": orgao,
            "publicado": publicado, "chave": chave_do_documento(numero) if numero else None,
            "vigencia_em": publicado if lido["vigencia"] else None, "revogado_por": None,
        }
        documentos[evento] = lido

    _emprestar_prazos(list(documentos.values()), hoje)
    por_chave = {d["chave"]: d for d in documentos.values() if d["chave"]}
    for d in documentos.values():
        for citado in d["revoga"]:
            alvo = por_chave.get(chave_do_documento(citado))
            if alvo and alvo is not d:
                alvo |= {"situacao": "revogada", "revogado_por": d["evento"],
                         "regra": "outro documento coletado o declara sem efeito"}
    with conexao.cursor() as cursor:
        cursor.executemany(
            """
            UPDATE documentos SET natureza = %(natureza)s, situacao = %(situacao)s,
                   vigencia_em = %(vigencia_em)s, prazo_em = %(prazo)s, regra = %(regra)s,
                   revoga = %(revoga)s, revogado_por = %(revogado_por)s, atualizado_em = now()
            WHERE evento_id = %(evento)s
              AND (natureza, situacao, vigencia_em, prazo_em, regra, revoga, revogado_por)
                  IS DISTINCT FROM (%(natureza)s, %(situacao)s, %(vigencia_em)s::date,
                                    %(prazo)s::date, %(regra)s, %(revoga)s::text[],
                                    %(revogado_por)s::bigint)
            """,
            list(documentos.values()),
        )
    _gravar_normas(conexao, documentos)


def _emprestar_prazos(documentos: list[dict], hoje: date) -> None:
    """A minuta pode sair sem o prazo, que só consta no ofício que a divulga."""
    def palavras(titulo: str) -> set[str]:
        return {p for p in normalizar_texto(titulo.split(":", 1)[-1]).split() if len(p) > 3}

    for minuta in documentos:
        if minuta["natureza"] != "proposta" or minuta["prazo"] or not minuta["publicado"]:
            continue
        assunto = palavras(minuta["titulo"]) - {"minuta", "sobre"}
        for outro in documentos:
            if (outro["natureza"] == "proposta" and outro["prazo"] and outro["publicado"]
                    and outro["orgao"] == minuta["orgao"] and assunto
                    and assunto <= palavras(outro["titulo"])
                    and abs(outro["publicado"] - minuta["publicado"]) <= timedelta(days=60)):
                aberta = outro["prazo"] >= hoje
                minuta |= {
                    "prazo": outro["prazo"],
                    "situacao": "em_consulta" if aberta else "consulta_encerrada",
                    "regra": f"contribuições até {outro['prazo']:%d/%m/%Y}, segundo o ofício do "
                             "mesmo órgão sobre a mesma proposta",
                }
                break


def _gravar_normas(conexao: psycopg.Connection, documentos: dict[int, dict]) -> None:
    citadas: dict[tuple, dict] = {}
    ligacoes: set[tuple[int, tuple]] = set()
    for evento, d in documentos.items():
        for norma in ler_normas(f"{d['titulo']} {d['conteudo'][:TEXTO_LIDO]}"):
            citadas.setdefault(norma, {"situacao": "nao_identificada", "trecho": None, "evento": None})
            ligacoes.add((evento, norma))
    # Só depois de conhecer todas as citadas: um diário oficial anexado traz normas alheias.
    for evento, d in documentos.items():
        for situacao, trecho, normas in situacoes_declaradas(f"{d['titulo']} {d['conteudo']}"):
            for norma in normas & citadas.keys():
                if citadas[norma]["situacao"] != "revogada":
                    citadas[norma] = {"situacao": situacao, "trecho": trecho, "evento": evento}
    conexao.execute("DELETE FROM documento_normas")
    ids = {}
    for (tipo, numero, ano), dados in sorted(citadas.items()):
        ids[tipo, numero, ano] = conexao.execute(
            """
            INSERT INTO normas (tipo, numero, ano, situacao, evidencia, evidencia_evento)
            VALUES (%s, %s, %s, %s, %s, %s)
            ON CONFLICT (tipo, numero, ano) DO UPDATE SET situacao = EXCLUDED.situacao,
                evidencia = EXCLUDED.evidencia, evidencia_evento = EXCLUDED.evidencia_evento
            RETURNING id
            """,
            (tipo, numero, ano, dados["situacao"], dados["trecho"], dados["evento"]),
        ).fetchone()[0]
    with conexao.cursor() as cursor:
        cursor.executemany(
            "INSERT INTO documento_normas VALUES (%s, %s)",
            [(evento, ids[norma]) for evento, norma in sorted(ligacoes)],
        )


def _classificar_estudos(conexao: psycopg.Connection) -> None:
    for evento, titulo, resumo, tipos, descritores in conexao.execute(
        """
        SELECT s.evento_id, e.titulo, coalesce(e.conteudo, ''), s.tipos, s.descritores
        FROM estudos s JOIN eventos e ON e.id = s.evento_id
        """
    ).fetchall():
        evidencia, regra, especies = classificar_estudo(titulo, tipos, descritores, resumo)
        conexao.execute(
            """
            UPDATE estudos SET evidencia = %s, evidencia_regra = %s, especies = %s
            WHERE evento_id = %s
            """,
            (evidencia, regra, especies, evento),
        )


def _avaliar_eventos(conexao: psycopg.Connection, catalogo: dict) -> None:
    temas = preparar_temas(catalogo)
    por_nome = {tema["nome"]: tema for tema in temas}
    # Uma empresa conta como "no título" quando um dos seus nomes aparece nele.
    nomes = {
        empresa["nome"]: [f" {normalizar_texto(termo)} " for termo in empresa["termos"]]
        for empresa in catalogo["concorrentes"]
    }
    eventos = conexao.execute(
        """
        SELECT e.id, e.titulo, coalesce(e.conteudo, ''), e.categoria, f.origem, f.metodo,
               f.pais, d.natureza, d.situacao = 'em_consulta', d.situacao = 'revogada',
               coalesce((SELECT array_agg(c.nome) FROM evento_empresas l
                         JOIN concorrentes c ON c.id = l.empresa_id
                         WHERE l.evento_id = e.id), '{}'),
               EXISTS (SELECT 1 FROM evento_cidades l JOIN unidades u ON u.municipio = l.municipio
                       JOIN redes r ON r.nome = u.rede
                       WHERE l.evento_id = e.id AND minha(r.nome) AND u.situacao <> 'removida'),
               (SELECT NOT m.valores FROM mudancas_pagina m WHERE m.hash_dedup = e.hash_dedup)
        FROM eventos e JOIN fontes f ON f.id = e.fonte_id
        LEFT JOIN documentos d ON d.evento_id = e.id
        WHERE e.tipo = 'acontecimento'
        """
    ).fetchall()
    gravar, ligacoes = [], []
    for (evento, titulo, conteudo, categoria, origem, metodo, pais, natureza, aberta, revogado,
         empresas, cidade_propria, so_texto) in eventos:
        achados = achar_temas(titulo, conteudo, temas)
        alvo = f" {normalizar_texto(titulo)} "
        citada = any(termo in alvo for nome in empresas for termo in nomes.get(nome, []))
        nota, motivos = dar_nota({
            "movimento": metodo in MOVIMENTOS and bool(empresas),
            "empresa": "titulo" if citada else "texto" if empresas else None,
            "temas": [(por_nome[nome], onde) for nome, onde in achados.items()],
            "origem": origem, "natureza": natureza, "prazo_aberto": bool(aberta),
            "cidade_propria": cidade_propria, "revogado": bool(revogado),
            "de_fora": pais != "BR" and natureza in REGRAS, "so_texto": so_texto,
        })
        areas = {AREA_DA_CATEGORIA.get(categoria), MOVIMENTOS.get(metodo)}
        areas |= {por_nome[nome]["area"] for nome in achados}
        gravar.append({"id": evento, "nota": nota, "motivos": motivos,
                       "areas": [a for a in AREAS if a in areas] or ["estrategia"]})
        ligacoes += [(evento, nome, onde) for nome, onde in achados.items()]
    with conexao.cursor() as cursor:
        cursor.executemany(
            """
            UPDATE eventos SET relevancia = %(nota)s, relevancia_motivos = %(motivos)s,
                   areas = %(areas)s
            WHERE id = %(id)s AND (relevancia, relevancia_motivos, areas)
                  IS DISTINCT FROM (%(nota)s::smallint, %(motivos)s::text[], %(areas)s::text[])
            """,
            gravar,
        )
        cursor.execute("DELETE FROM evento_temas")
        cursor.executemany("INSERT INTO evento_temas VALUES (%s, %s, %s)", ligacoes)
