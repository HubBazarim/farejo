"""Farmácias e outros estabelecimentos que manipulam para animais.

A base é a lista oficial de registros do MAPA (SIPEAGRO). O cadastro do CNPJ completa cada
registro com a atividade econômica, que separa a farmácia veterinária da farmácia humana que
também atende animais.

Se o site do MAPA estiver fora do ar, o arquivo baixado à mão pode ser importado:
    docker compose cp arquivo.csv app:/tmp/mapa.csv
    docker compose exec app python -m src.estabelecimentos /tmp/mapa.csv
"""

import csv
import json
import logging
import re
import sys
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

import psycopg

from src import minha_empresa
from src.coletores import ErroColeta, Item, baixar, contem_termo, normalizar_texto
from src.expansao import MINIMO_DA_LISTA_ANTERIOR, Localizador

logger = logging.getLogger("uvicorn.error")

COLUNAS = {
    "UNIDADE_DA_FEDERACAO", "MUNICIPIO", "NUMERO_REGISTRO_ESTABELECIMENTO", "STATUS_DO_REGISTRO",
    "CNPJ", "RAZAO_SOCIAL", "NOME_FANTASIA", "ATIVIDADE", "CARACTERISTICA_ADICIONAL",
}
CNAE_HUMANA = "4771702"  # Farmácia com manipulação de fórmulas.
CNAE_VETERINARIA = "4771704"  # Comércio de medicamentos veterinários.
EMPRESARIO_INDIVIDUAL = 2135  # Natureza jurídica em que a razão social é o nome da pessoa.
NOME_OMITIDO = "Empresário individual (nome omitido)"
MAXIMO_DE_EVENTOS = 12
# Um aviso com esta frase não é ligado a nenhuma empresa em 'ligacoes.py'.
SEM_PROVA_DE_REDE = "Nome parecido com o de uma rede não prova que a farmácia é dela"

# Sem um destes sinais, a razão social pode ser o nome de uma pessoa e não é gravada. "ME" e
# "EPP" não bastam: também acompanham o nome do empresário individual.
SINAL_DE_EMPRESA = re.compile(
    r"\b(ltda|ltd|limitada|eireli|slu|cia|unipessoal|sociedade|associacao|fundacao"
    r"|instituto|universidade|cooperativa|grupo|holding|vet|pet|pets|animal|animais"
    r"|s a|botica|(farm|pharm|phorm|manip|formul|drog|comerc|industr|produt|labor|magistr"
    r"|veterin|homeop|quimic|medicament|nutri|clinic|hospit|distrib|servic|bio)\w*)\b"
)
SINAL_VETERINARIO = re.compile(r"\b(vet|vets|pet|pets|animal|animais|animale|veterin\w*)\b|\w+vet\b")
SINAL_DE_INDUSTRIA = re.compile(r"\b(industria\w*|laboratorios?|fabrica\w*)\b")
SINAL_DE_FARMACIA = re.compile(
    r"\b(farm\w*|manip\w*|magistr\w*|drog\w*|homeop\w*|boticas?)\b|farma\b|ph[ao]rm|formula"
)


# --- Lista do MAPA ----------------------------------------------------------

def coletar_registros(conexao: psycopg.Connection, fonte: dict) -> tuple[int, list[Item]]:
    registros = ler_registros(baixar(fonte["url"]))
    return len(registros), gravar_registros(conexao, fonte, registros)


def ler_registros(dados: bytes) -> list[dict]:
    """Um registro ocupa várias linhas do arquivo, uma por grupo de substâncias."""
    linhas = csv.DictReader(dados.decode("utf-8-sig", "replace").splitlines(), delimiter=";")
    if not COLUNAS <= set(linhas.fieldnames or ()):
        raise ErroColeta("O arquivo do MAPA mudou de formato.")
    registros: dict[str, dict] = {}
    for linha in linhas:
        valor = {coluna: " ".join((linha[coluna] or "").split()) for coluna in COLUNAS}
        cnpj = re.sub(r"\D", "", valor["CNPJ"])
        numero = valor["NUMERO_REGISTRO_ESTABELECIMENTO"]
        # Registro em nome de pessoa física (CPF) fica de fora: é dado pessoal.
        if valor["ATIVIDADE"].upper() != "MANIPULADOR" or len(cnpj) != 14 or not numero:
            continue
        registro = registros.setdefault(
            numero,
            {"registro": numero, "cnpj": cnpj, "cidade": valor["MUNICIPIO"],
             "uf": valor["UNIDADE_DA_FEDERACAO"].upper(), "situacao": "cancelado",
             "autorizacoes": set(),
             **nomes_publicaveis(valor["RAZAO_SOCIAL"], valor["NOME_FANTASIA"])},
        )
        if valor["STATUS_DO_REGISTRO"].lower() == "ativo":
            registro["situacao"] = "ativo"
        if valor["CARACTERISTICA_ADICIONAL"]:
            registro["autorizacoes"].add(valor["CARACTERISTICA_ADICIONAL"].capitalize())
    if not registros:
        raise ErroColeta("Nenhum manipulador encontrado no arquivo do MAPA.")
    return [{**r, "autorizacoes": sorted(r["autorizacoes"])} for r in registros.values()]


def nomes_publicaveis(razao_social: str, fantasia: str) -> dict:
    """Descarta o que pode ser nome de pessoa."""
    empresa = bool(SINAL_DE_EMPRESA.search(normalizar_texto(razao_social)))
    if normalizar_texto(fantasia) == normalizar_texto(razao_social) and not empresa:
        fantasia = ""
    razao = razao_social if empresa else None
    return {"razao_social": razao, "nome": fantasia or razao or NOME_OMITIDO}


def classificar(registro: dict, redes: Iterable[tuple[int, list[str], set[int]]]) -> dict:
    """Diz que tipo de estabelecimento é, como se chegou a isso e com que confiança."""
    nome = f"{registro['nome']} | {registro['razao_social'] or ''}"
    texto = normalizar_texto(nome)
    principal = registro.get("cnae_principal")
    veterinario = bool(SINAL_VETERINARIO.search(texto))

    def resultado(tipo: str, confianca: str, metodo: str, empresa: int | None = None) -> dict:
        return {"tipo": tipo, "confianca": confianca, "empresa_id": empresa,
                "metodo": f"Registro de manipulador no MAPA; {metodo}"}

    for empresa, termos, cidades in redes:
        if contem_termo(nome, termos):
            if registro.get("municipio") in cidades:
                return resultado("rede", "alta",
                                 "o nome cita a marca, e a rede lista loja na cidade", empresa)
            # Pode ser uma farmácia sem relação com a rede: há marcas de nome comum.
            return resultado("rede", "media", "o nome cita a marca da rede", empresa)
    if principal == CNAE_VETERINARIA:
        return resultado("veterinaria", "alta",
                         "atividade principal do CNPJ é medicamento veterinário (4771-7/04)")
    if principal == CNAE_HUMANA:
        if veterinario:
            return resultado("veterinaria", "media",
                             "nome ligado a animais, mas CNPJ de farmácia de manipulação (4771-7/02)")
        return resultado("mista", "alta",
                         "atividade principal do CNPJ é farmácia de manipulação (4771-7/02)")
    if principal and 10 <= int(principal[:2]) <= 33:
        return resultado("industria", "alta", "atividade principal do CNPJ é industrial")
    if SINAL_DE_INDUSTRIA.search(texto):
        return resultado("industria", "media", "o nome indica indústria ou laboratório")
    if veterinario:
        return resultado("veterinaria", "media", "o nome é ligado a animais")
    if SINAL_DE_FARMACIA.search(texto):
        return resultado("mista", "baixa", "o nome indica farmácia, sem citar animais")
    return resultado("nao_identificado", "baixa", "nem o nome nem o CNPJ esclarecem o tipo")


def _redes(conexao: psycopg.Connection, fonte: dict) -> list[tuple[int, list[str], set[int]]]:
    """Identificação, nomes e cidades com loja de cada empresa do cadastro."""
    empresas = {
        nome: (codigo, set(cidades))
        for codigo, nome, cidades in conexao.execute(
            """
            SELECT c.id, c.nome, coalesce(array_agg(u.municipio)
                       FILTER (WHERE u.municipio IS NOT NULL AND u.situacao <> 'removida'), '{}')
            FROM concorrentes c LEFT JOIN unidades u ON u.rede = c.nome GROUP BY c.id
            """
        )
    }
    return [(empresas[e["nome"]][0], e["termos"], empresas[e["nome"]][1])
            for e in fonte["empresas"] if e["nome"] in empresas]


def gravar_registros(
    conexao: psycopg.Connection, fonte: dict, registros: list[dict]
) -> list[Item]:
    """Compara com a leitura anterior e devolve registros novos e cancelados como eventos."""
    municipios = conexao.execute("SELECT codigo, nome, uf, populacao FROM municipios").fetchall()
    if not municipios:
        raise ErroColeta("Os municípios do IBGE ainda não foram carregados.")
    localizador = Localizador(municipios)
    redes = _redes(conexao, fonte)
    anteriores = {
        linha[0]: linha[1:]
        for linha in conexao.execute(
            "SELECT registro, situacao, cnae_principal, razao_social IS NULL, nome"
            " FROM estabelecimentos"
        )
    }
    listados_antes = sum(a[0] != "fora_da_lista" for a in anteriores.values())
    if len(registros) < listados_antes * MINIMO_DA_LISTA_ANTERIOR:
        raise ErroColeta("A lista do MAPA veio incompleta; nada foi alterado.")

    mudancas = []
    linhas = []
    for registro in registros:
        antes = anteriores.get(registro["registro"])
        if antes:
            registro["cnae_principal"] = antes[1]
            if antes[1] and antes[2]:
                # O CNPJ já mostrou que é empresário individual: o nome continua omitido.
                registro["razao_social"], registro["nome"] = None, antes[3]
        registro["municipio"] = localizador.codigo(registro["cidade"], [registro["uf"]])
        registro = {**registro, **classificar(registro, redes)}
        linhas.append(registro)
        if registro["situacao"] == "ativo" and (antes is None or antes[0] != "ativo"):
            mudancas.append(("Novo manipulador registrado no MAPA", registro))
        elif antes and antes[0] == "ativo" and registro["situacao"] == "cancelado":
            mudancas.append(("Registro de manipulador cancelado no MAPA", registro))

    with conexao.transaction(), conexao.cursor() as cursor:
        cursor.executemany(
            """
            INSERT INTO estabelecimentos (registro, cnpj, nome, razao_social, cidade, uf, municipio,
                situacao, autorizacoes, empresa_id, tipo, confianca, metodo)
            VALUES (%(registro)s, %(cnpj)s, %(nome)s, %(razao_social)s, %(cidade)s, %(uf)s,
                %(municipio)s, %(situacao)s, %(autorizacoes)s, %(empresa_id)s, %(tipo)s,
                %(confianca)s, %(metodo)s)
            ON CONFLICT (registro) DO UPDATE SET
                cnpj = EXCLUDED.cnpj, nome = EXCLUDED.nome, razao_social = EXCLUDED.razao_social,
                cidade = EXCLUDED.cidade, uf = EXCLUDED.uf, municipio = EXCLUDED.municipio,
                situacao = EXCLUDED.situacao, autorizacoes = EXCLUDED.autorizacoes,
                empresa_id = EXCLUDED.empresa_id, tipo = EXCLUDED.tipo,
                confianca = EXCLUDED.confianca, metodo = EXCLUDED.metodo,
                ultima_vista = CURRENT_DATE
            """,
            linhas,
        )
        cursor.execute(
            "UPDATE estabelecimentos SET situacao = 'fora_da_lista'"
            " WHERE situacao <> 'fora_da_lista' AND registro <> ALL(%s)",
            ([r["registro"] for r in registros],),
        )
    return _eventos(fonte, mudancas) if anteriores else []


def _eventos(fonte: dict, mudancas: list[tuple[str, dict]]) -> list[Item]:
    hoje = f"{date.today():%d/%m/%Y}"
    url = fonte.get("url_publica", fonte["url"])
    if len(mudancas) > MAXIMO_DE_EVENTOS:
        # Uma atualização grande vira um evento só, para não encobrir as outras notícias.
        lista = "; ".join(f"{texto}: {r['nome']}, {r['cidade']} ({r['uf']})" for texto, r in mudancas)
        return [Item(titulo=f"MAPA atualizou {len(mudancas)} registros de manipuladores ({hoje})",
                     url=url, conteudo=f"{SEM_PROVA_DE_REDE}. {lista}", chave=hoje)]
    return [
        Item(
            titulo=f"{texto}: {r['nome']}, {r['cidade']} ({r['uf']})",
            url=url,
            conteudo=f"Mudança percebida em {hoje} na lista de estabelecimentos do SIPEAGRO. "
                     f"Registro {r['registro']}. Substâncias autorizadas: "
                     f"{', '.join(r['autorizacoes']) or 'não informadas'}. Ter registro não prova "
                     f"que a loja já esteja aberta ao público. {_relacao(r)}",
            chave=f"{r['registro']} {hoje}",
            municipio=r["municipio"],
        )
        for texto, r in mudancas
    ]


def _relacao(registro: dict) -> str:
    """O aviso só trata a farmácia como loja de uma rede quando a própria rede lista loja na cidade."""
    if registro["tipo"] != "rede":
        return ""
    if registro["confianca"] == "alta":
        return "O nome cita uma rede acompanhada, e ela lista loja nesta cidade."
    return f"{SEM_PROVA_DE_REDE}: a rede não lista loja nesta cidade."


# --- Cadastro do CNPJ -------------------------------------------------------

def coletar_cnpj(conexao: psycopg.Connection, fonte: dict) -> tuple[int, list[Item]]:
    """Completa uma parte dos registros a cada coleta, para não sobrecarregar o serviço.

    As farmácias do ramo vêm primeiro: a tela inicial depende da data de abertura delas.
    """
    pendentes = conexao.execute(
        """
        SELECT e.id, e.cnpj, e.nome, e.razao_social, e.municipio
        FROM estabelecimentos e LEFT JOIN municipios m ON m.codigo = e.municipio
        WHERE e.situacao = 'ativo' AND (e.cnpj_consultado_em IS NULL
              OR e.cnpj_consultado_em < now() - make_interval(days => %s))
        ORDER BY e.cnpj_consultado_em IS NOT NULL, e.tipo NOT IN ('rede', 'veterinaria'),
                 e.cnpj_consultado_em, m.populacao DESC NULLS LAST, e.id LIMIT %s
        """,
        (fonte.get("validade_dias", 180), fonte.get("maximo", 240)),
    ).fetchall()
    if not pendentes:
        return 0, []

    def consultar(linha: tuple) -> tuple[tuple, dict | None, str | None]:
        try:
            return linha, ler_cnpj(baixar(fonte["url"] + linha[1])), None
        except ErroColeta as erro:
            return linha, None, str(erro)

    with ThreadPoolExecutor(max_workers=3) as grupo:
        respostas = list(grupo.map(consultar, pendentes))
    falhas = [erro for _, _, erro in respostas if erro and "404" not in erro]
    if len(falhas) == len(respostas):
        raise ErroColeta(falhas[0])
    if falhas:
        fonte["avisos"].append(f"{len(falhas)} CNPJs não respondidos; ficam para a próxima coleta")

    redes = _redes(conexao, fonte)
    lidos = 0
    for (codigo, _, nome, razao, municipio), dados, erro in respostas:
        if erro and "404" not in erro:
            continue
        dados = dados or {"cnae_principal": None, "cnaes_secundarios": [], "aberta_em": None,
                          "situacao": "não encontrado", "porte": None, "individual": False}
        if dados.pop("individual"):
            if normalizar_texto(nome) == normalizar_texto(razao or ""):
                nome = NOME_OMITIDO
            razao = None
        registro = {"nome": nome, "razao_social": razao, "municipio": municipio, **dados}
        conexao.execute(
            """
            UPDATE estabelecimentos SET nome = %(nome)s, razao_social = %(razao_social)s,
                cnae_principal = %(cnae_principal)s, cnaes_secundarios = %(cnaes_secundarios)s,
                empresa_aberta_em = %(aberta_em)s, situacao_cadastral = %(situacao)s,
                porte = %(porte)s, cnpj_consultado_em = now(), tipo = %(tipo)s,
                confianca = %(confianca)s, metodo = %(metodo)s, empresa_id = %(empresa_id)s
            WHERE id = %(id)s
            """,
            {**registro, **classificar(registro, redes), "id": codigo},
        )
        lidos += 1
    return lidos, []


def ler_cnpj(dados: bytes) -> dict:
    """Aproveita só dados da empresa; a lista de sócios é ignorada."""
    try:
        bruto = json.loads(dados)
        return {
            "cnae_principal": str(bruto["cnae_fiscal"]),
            "cnaes_secundarios": [str(c["codigo"]) for c in bruto["cnaes_secundarios"] or []
                                  if c.get("codigo")],
            "aberta_em": bruto["data_inicio_atividade"],
            "situacao": (bruto["descricao_situacao_cadastral"] or "").lower() or None,
            "porte": (bruto["porte"] or "").lower() or None,
            "individual": bruto["codigo_natureza_juridica"] == EMPRESARIO_INDIVIDUAL,
        }
    except (ValueError, KeyError, TypeError) as erro:
        raise ErroColeta("Resposta inesperada do cadastro de CNPJ.") from erro


COLETORES = {"registros_mapa": coletar_registros, "cnpj": coletar_cnpj}


# --- Leitura ----------------------------------------------------------------

def listar(
    conexao: psycopg.Connection, uf: str | None, municipio: int | None, tipo: str | None,
    limite: int, pular: int,
) -> dict:
    filtro = """
        WHERE e.situacao = 'ativo' AND (%(uf)s::text IS NULL OR e.uf = %(uf)s)
          AND (%(municipio)s::int IS NULL OR e.municipio = %(municipio)s)
          AND (%(tipo)s::text IS NULL OR e.tipo = %(tipo)s)
    """
    valores = {"uf": uf, "municipio": municipio, "tipo": tipo, "limite": limite, "pular": pular}
    return {
        "total": conexao.execute(
            f"SELECT count(*) AS total FROM estabelecimentos e {filtro}", valores
        ).fetchone()["total"],
        "itens": conexao.execute(
            f"""
            SELECT e.registro, e.nome, e.cidade, e.uf, e.tipo, e.confianca, e.metodo,
                   e.autorizacoes, e.empresa_aberta_em, e.situacao_cadastral, e.porte,
                   e.primeira_vista, c.nome AS rede
            FROM estabelecimentos e LEFT JOIN concorrentes c ON c.id = e.empresa_id
            {filtro} ORDER BY e.uf, e.cidade, e.nome, e.id LIMIT %(limite)s OFFSET %(pular)s
            """,
            valores,
        ).fetchall(),
    }


def texto_panorama(conexao: psycopg.Connection) -> str | None:
    total = conexao.execute(
        """
        SELECT count(*) AS ativos, count(DISTINCT municipio) AS cidades,
               count(cnpj_consultado_em) AS consultados,
               count(*) FILTER (WHERE tipo = 'rede') AS redes,
               count(*) FILTER (WHERE tipo = 'veterinaria') AS veterinarias,
               count(*) FILTER (WHERE tipo = 'mista') AS mistas,
               count(*) FILTER (WHERE tipo = 'mista' AND confianca = 'baixa') AS mistas_pelo_nome,
               count(*) FILTER (WHERE tipo = 'industria') AS industrias,
               count(*) FILTER (WHERE tipo = 'nao_identificado') AS outros,
               count(*) FILTER (WHERE tipo <> 'rede'
                   AND empresa_aberta_em >= CURRENT_DATE - 730) AS recentes,
               count(*) FILTER (WHERE situacao_cadastral IN ('baixada', 'inapta', 'suspensa'))
                   AS irregulares
        FROM estabelecimentos WHERE situacao = 'ativo'
        """
    ).fetchone()
    if not total["ativos"]:
        return None
    cidades = conexao.execute(
        """
        SELECT m.nome, m.uf, count(*) AS total, count(*) FILTER (WHERE e.tipo = 'rede') AS redes,
               count(*) FILTER (WHERE e.tipo = 'veterinaria') AS veterinarias,
               count(*) FILTER (WHERE e.tipo = 'mista') AS mistas,
               EXISTS (SELECT 1 FROM unidades u JOIN redes r ON r.nome = u.rede
                       WHERE u.municipio = m.codigo AND minha(r.nome)
                         AND u.situacao <> 'removida') AS temos
        FROM estabelecimentos e JOIN municipios m ON m.codigo = e.municipio
        WHERE e.situacao = 'ativo' GROUP BY m.codigo ORDER BY total DESC, m.nome
        """
    ).fetchall()

    def lista(itens: list[dict]) -> str:
        return "; ".join(
            f"{c['nome']} ({c['uf']}): {c['total']} registros, sendo {c['redes']} de redes, "
            f"{c['veterinarias']} veterinárias e {c['mistas']} mistas" for c in itens
        ) or "nenhuma"

    empresa = minha_empresa.nome(conexao)
    conhecidas = any(c["temos"] for c in cidades)
    return (
        "Fonte: SIPEAGRO, cadastro oficial do MAPA. Cada registro é uma autorização para "
        "manipular, não a prova de uma loja aberta. "
        f"Há {total['ativos']} registros ativos de manipulador em {total['cidades']} cidades: "
        f"{total['redes']} com nome de rede acompanhada, {total['veterinarias']} farmácias "
        f"veterinárias, {total['mistas']} farmácias humanas que também manipulam para animais "
        f"({total['mistas_pelo_nome']} delas deduzidas só pelo nome), "
        f"{total['industrias']} indústrias e {total['outros']} sem tipo definido. "
        "Franquias registradas com outro nome aparecem como veterinárias ou mistas. "
        f"O CNPJ de {total['consultados']} já foi consultado; entre eles, {total['recentes']} "
        "empresas fora das redes foram abertas nos últimos dois anos, e "
        f"{total['irregulares']} têm o CNPJ baixado, inapto ou suspenso, embora o registro no "
        "MAPA continue ativo. "
        f"Cidades com mais registros: {lista(cidades[:10])}."
        + (f" Cidades com mais registros em que a {empresa} não tem nem anuncia unidade: "
           f"{lista([c for c in cidades if not c['temos']][:10])}." if conhecidas else "")
    )


PANORAMAS = (
    ("registros_mapa", "Panorama dos manipuladores registrados no MAPA", "concorrencia",
     texto_panorama),
)


# --- Importação manual ------------------------------------------------------

def importar(caminho: Path) -> int:
    from src.coleta import carregar_catalogo

    catalogo = carregar_catalogo()
    fonte = next(f for f in catalogo["fontes"] if f["coletor"] == "registros_mapa")
    registros = ler_registros(caminho.read_bytes())
    with psycopg.connect(autocommit=True) as conexao:
        gravar_registros(conexao, {**fonte, "empresas": catalogo["concorrentes"]}, registros)
    return len(registros)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Uso: python -m src.estabelecimentos arquivo.csv")
    try:
        print(f"{importar(Path(sys.argv[1]))} registros importados.")
    except (ErroColeta, OSError) as falha:
        sys.exit(f"Não foi possível importar: {falha}")
