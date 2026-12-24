"""Posicionamento, condições de franquia e preços, com as palavras de cada empresa.

Lê o texto já guardado das páginas vigiadas e os números do Portal do Franchising. Cada item sai com
o trecho, a fonte e a data. O que não foi achado sai sem prova, com o motivo. As regras estão em
docs/metodologia.md. 'conexao' usa sempre dict_row.
"""

import re
from typing import NamedTuple

import psycopg

LIMITES = ("É o que a empresa diz de si. O Farejo não confere se é verdade, e “não informado” quer dizer "
           "que o dado não foi achado nas páginas lidas.")
TEXTO_MAXIMO = 260
POSICIONAMENTOS = 3
PALAVRAS_DE_UM_ROTULO = 6
PALAVRAS_DE_UM_TITULO = 3
DIAS_PARA_AVISAR = 365

DINHEIRO = r"R\$\s*\d|\b\d[\d.,]*\s*(?:mil|milhão|milhões)\b|\d\s*k\b"
TEMPO = r"\d\s*(?:meses|anos)\b"
PORCENTO = r"\d\s*%"
# Números do mercado, e não da empresa.
DO_SETOR = r"setor pet|mercado (?:pet|brasileiro)|no brasil por ano"


class Condicao(NamedTuple):
    chave: str
    nome: str
    assunto: str
    valor: str | None = None
    fora: str | None = None
    maximo: int = 3
    # Também procura na página de apresentação.
    apresentacao: bool = False
    # Só aparece quando existe: não faz sentido cobrar de todas as redes.
    opcional: bool = False


CONDICOES = [
    Condicao("investimento", "Investimento inicial", r"investimento", DINHEIRO,
             r"transição|conversão|retorno|" + DO_SETOR),
    Condicao("taxas", "Royalties e taxas",
             r"\broyal\w+|taxas? de (?:franquia|propaganda|publicidade|marketing)"
             r"|valores .*(?:após o cadastro|sob consulta)"),
    Condicao("retorno", "Prazo de retorno", r"retorno|payback", TEMPO, DO_SETOR),
    Condicao("faturamento", "Faturamento por loja", r"faturamento", DINHEIRO, DO_SETOR),
    Condicao("margem", "Lucro e margem", r"lucratividade|margem|lucro", PORCENTO, DO_SETOR),
    Condicao("modelo", "Tamanho da loja e da cidade", r"m²|habitantes", r"\d", maximo=4),
    Condicao("territorio", "Exclusividade de território",
             r"exclusividade territorial|território exclusivo"),
    Condicao("perfil", "Quem pode ser franqueado",
             r"formação (?:acadêmica|superior)|preferencialmente farmac|precisa ser farmac"
             r"|horas semanais"),
    Condicao("conversao", "Conversão de uma farmácia pronta", r"transição de marca|conversão de",
             DINHEIRO, maximo=1, opcional=True),
    Condicao("unidades", "Unidades que diz ter", r"(?:franquias|lojas|unidades|franqueados)\b",
             r"\d\+?\s*(?:franquias|lojas|unidades|franqueados)\b", r"%", 2, True),
]
# A empresa falando do próprio lugar no mercado.
POSICAO = re.compile(
    r"\bpioneir|\blíder|\buma das maiores|\bmaior rede|\búnica (?:rede|franquia)|\bprimeira criada"
    r"|(?:100%|exclusivamente|totalmente) veterin|\blargest\b"
    r"|veterinary-exclusive|unlike traditional", re.I)
# "Ser a maior rede do mundo" é a visão de futuro, e não a posição de hoje.
VISAO = re.compile(r"^ser\b", re.I)
# Quem fala na primeira pessoa é um franqueado ou cliente, e não a empresa.
DEPOIMENTO = re.compile(r"\b(?:eu|meu|minha|meus|minhas)\b", re.I)
FRASES = re.compile(r"(?<=[.!?])\s+(?=[A-ZÀ-Ú“\"])")


# --- Leitura do texto ---------------------------------------------------------------------

def achar(linhas: list[str], condicao: Condicao) -> list[dict]:
    """Trechos que tratam da condição, como estão na página: [{texto, perto}]."""
    assunto = re.compile(condicao.assunto, re.I)
    valor = re.compile(condicao.valor, re.I) if condicao.valor else None
    fora = re.compile(condicao.fora, re.I) if condicao.fora else None
    achados = []
    for i, linha in enumerate(linhas):
        seguinte = linhas[i + 1] if i + 1 < len(linhas) else ""
        if _e_destaque(linha) and _e_rotulo(seguinte):
            # Destaque da página: o número em uma linha e o que ele mede na outra.
            candidatos = [(f"{linha} {seguinte}", None)]
        else:
            candidatos = [(frase, _titulo_acima(linhas, i)) for frase in FRASES.split(linha)]
        for texto, perto in candidatos:
            if assunto.search(texto) and (valor is None or valor.search(texto)) \
                    and not (fora and fora.search(texto)) and not DEPOIMENTO.search(texto):
                achados.append({"texto": _cortar(texto), "perto": perto})
    return list({a["texto"].casefold(): a for a in reversed(achados)}.values())[::-1][:condicao.maximo]


def posicionamento(linhas: list[str]) -> list[dict]:
    """Frases da página de apresentação em que a empresa diz que lugar ocupa."""
    frases = [frase for linha in linhas for frase in FRASES.split(linha)]
    return [{"texto": _cortar(f), "perto": None} for f in dict.fromkeys(frases)
            if len(f.split()) >= 5 and POSICAO.search(f) and not VISAO.search(f)][:POSICIONAMENTOS]


def _e_destaque(linha: str) -> bool:
    """Um número quase sozinho: "R$ 300-500k", "36 meses", "+120"."""
    return bool(re.search(r"\d", linha)) and len(linha.split()) <= 4


def _e_rotulo(linha: str) -> bool:
    return bool(linha) and not re.search(r"\d", linha) and len(linha.split()) <= PALAVRAS_DE_UM_ROTULO


def _titulo_acima(linhas: list[str], posicao: int) -> str | None:
    """Em uma lista de números, o título é a primeira linha curta sem número acima deles."""
    if len(linhas[posicao].split()) > 8 or not re.search(r"\d", linhas[posicao]):
        return None
    for linha in reversed(linhas[max(0, posicao - 3):posicao]):
        if not re.search(r"\d", linha):
            return linha if len(linha.split()) <= PALAVRAS_DE_UM_TITULO else None
    return None


def _cortar(texto: str) -> str:
    # Marcas de lista saem; "10unidades" vem de partes que o site mostra separadas.
    texto = re.sub(r"(\d)([a-zà-ú]{4,})", r"\1 \2", texto.lstrip("✅❌»•- "))
    return texto if len(texto) <= TEXTO_MAXIMO else texto[:TEXTO_MAXIMO].rsplit(" ", 1)[0] + "…"


# --- Ficha --------------------------------------------------------------------------------

def da_empresa(conexao: psycopg.Connection, empresa: dict) -> dict:
    """'empresa' traz id, nome, tipo e site. Empresa de fora do Brasil não tem condições de franquia."""
    paginas = conexao.execute(
        "SELECT tipo, url, linhas, lida_em FROM paginas WHERE empresa_id = %s ORDER BY tipo DESC, id",
        (empresa["id"],),
    ).fetchall()
    rede = conexao.execute(
        "SELECT *, coalesce(declarado_em < CURRENT_DATE - %s, FALSE) AS antiga FROM redes WHERE nome = %s",
        (DIAS_PARA_AVISAR, empresa["nome"]),
    ).fetchone() or {}
    apresentacao = [p for p in paginas if p["tipo"] == "apresentacao"]
    provas = [_do_site(p, t) for p in apresentacao for t in posicionamento(p["linhas"])]
    return {
        "posicionamento": provas[:POSICIONAMENTOS],
        "falta_posicionamento": None if provas else
        "Não informado na página lida." if apresentacao else "O Farejo não lê página de apresentação "
        "desta empresa.",
        "condicoes": [] if empresa["tipo"] == "referencia_global" else
        [*_condicoes(paginas, rede), _historico(rede), _precos(conexao, empresa)],
    }


def _condicoes(paginas: list[dict], rede: dict) -> list[dict]:
    tem_franquia = any(p["tipo"] == "franquia" for p in paginas)
    linhas = []
    for condicao in CONDICOES:
        provas = [_do_site(p, t) for p in paginas
                  if p["tipo"] == "franquia" or condicao.apresentacao
                  for t in achar(p["linhas"], condicao)][:condicao.maximo]
        provas += _do_portal(condicao.chave, rede)
        if provas or not condicao.opcional:
            falta = "Não informado" if tem_franquia else "Página de franquia não lida"
            linhas.append(_linha(condicao.chave, condicao.nome, provas, falta))
    return linhas


def _linha(chave: str, nome: str, provas: list[dict], falta: str) -> dict:
    return {"chave": chave, "nome": nome, "provas": provas, "falta": None if provas else falta}


def _do_site(pagina: dict, trecho: dict) -> dict:
    return {**trecho, "citacao": True, "fonte": "Site da empresa", "url": pagina["url"],
            "data": pagina["lida_em"].date(), "antiga": False}


def _do_portal(chave: str, rede: dict) -> list[dict]:
    textos = {
        "investimento": rede.get("investimento_minimo") and
        f"A partir de R$ {rede['investimento_minimo']:,}".replace(",", "."),
        "unidades": rede.get("unidades_declaradas") and f"{rede['unidades_declaradas']} unidades",
        "historico": rede and ", ".join(
            f"{nome} {rede[campo]}" for nome, campo in (
                ("fundada em", "fundada_em"), ("franquia desde", "franquia_desde"),
                ("na ABF desde", "abf_desde")) if rede[campo]).capitalize().replace("abf", "ABF"),
    }
    if not textos.get(chave):
        return []
    return [{"texto": textos[chave], "perto": None, "citacao": False, "fonte": "Portal do Franchising",
             "url": rede["url_perfil"], "data": rede["declarado_em"], "antiga": rede["antiga"]}]


def _historico(rede: dict) -> dict:
    return _linha("historico", "Tempo de rede", _do_portal("historico", rede),
                  "Não consta no Portal do Franchising")


def _precos(conexao: psycopg.Connection, empresa: dict) -> dict:
    precos = conexao.execute(
        """
        SELECT count(*) AS itens, min(preco) AS menor, max(preco) AS maior,
               max(ultima_vista) AS data
        FROM produtos
        WHERE empresa_id = %s AND preco IS NOT NULL AND moeda = 'BRL' AND situacao = 'no_site'
        """,
        (empresa["id"],),
    ).fetchone()
    provas = []
    if precos["itens"]:
        reais = [f"R$ {precos[c]:.2f}".replace(".", ",") for c in ("menor", "maior")]
        provas = [{"texto": f"{precos['itens']} produtos, de {reais[0]} a {reais[1]}", "perto": None,
                   "citacao": False, "fonte": "Site da empresa", "url": empresa["site"],
                   "data": precos["data"], "antiga": False}]
    return _linha("precos", "Preços da linha própria", provas, "Nenhum preço publicado foi achado")
