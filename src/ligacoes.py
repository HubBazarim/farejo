"""Liga cada evento às empresas e cidades citadas e abre a ficha dos documentos oficiais.

Tudo é recalculado a partir dos textos gravados. Assim, uma empresa incluída hoje no
catálogo também aparece nos eventos antigos.
"""

import re

import psycopg

from src.coletores import normalizar_texto
from src.estabelecimentos import SEM_PROVA_DE_REDE

UFS = "AC|AL|AM|AP|BA|CE|DF|ES|GO|MA|MG|MS|MT|PA|PB|PE|PI|PR|RJ|RN|RO|RR|RS|SC|SE|SP|TO"
# "Vila Velha (ES)", "Campinas, SP", "Natal/RN" ou "Sorriso - MT". Sem o estado não há
# ligação: nomes como Natal, Vitória e Americana são ambíguos demais.
CIDADE_COM_ESTADO = re.compile(
    r"\b([A-ZÀ-Ú][\wÀ-ú'’]*(?:[ -](?:d[aeo]s?|[A-ZÀ-Ú][\wÀ-ú'’]*)){0,6})"
    rf"\s?(?:\(|/|,\s|[-–]\s?)({UFS})\b"
)
# O endereço do órgão, no rodapé do documento, não diz onde o fato aconteceu.
ENDERECO = re.compile(r"CEP:?\s*[\d.\-]+[\s,–-]*$")
NOME_DE_DOCUMENTO = re.compile(
    r"(?:of[ií]cio|memorando|portaria|instru[cç][aã]o normativa|decreto|resolu[cç][aã]o)\b", re.I
)


def atualizar(conexao: psycopg.Connection, catalogo: dict) -> None:
    with conexao.transaction():
        _ligar(conexao, catalogo)
        _abrir_fichas(conexao)


def _ligar(conexao: psycopg.Connection, catalogo: dict) -> None:
    ids = dict(conexao.execute("SELECT nome, id FROM concorrentes").fetchall())
    termos = [
        (ids[empresa["nome"]], [f" {normalizar_texto(termo)} " for termo in empresa["termos"]])
        for empresa in catalogo["concorrentes"]
    ]
    cidades = {
        (normalizar_texto(nome), uf): codigo
        for codigo, nome, uf in conexao.execute("SELECT codigo, nome, uf FROM municipios")
    }

    empresas_citadas, cidades_citadas = [], []
    for evento, titulo, conteudo in conexao.execute(
        "SELECT id, titulo, coalesce(conteudo, '') FROM eventos WHERE tipo = 'acontecimento'"
    ).fetchall():
        texto = f"{titulo} {conteudo}"
        alvo = f" {normalizar_texto(texto)} "
        if SEM_PROVA_DE_REDE not in conteudo:
            empresas_citadas += [
                (evento, empresa) for empresa, nomes in termos if any(n in alvo for n in nomes)
            ]
        cidades_citadas += [(evento, codigo) for codigo in citar_cidades(texto, cidades)]

    conexao.execute("DELETE FROM evento_empresas")
    conexao.execute(
        """
        INSERT INTO evento_empresas (evento_id, empresa_id, motivo)
        SELECT e.id, f.concorrente_id, 'fonte' FROM eventos e JOIN fontes f ON f.id = e.fonte_id
        WHERE f.concorrente_id IS NOT NULL AND e.tipo = 'acontecimento'
        """
    )
    # A ligação por mudança em loja vem da coleta e não pode ser deduzida do texto.
    conexao.execute("DELETE FROM evento_cidades WHERE motivo <> 'unidade'")
    with conexao.cursor() as cursor:
        cursor.executemany(
            "INSERT INTO evento_empresas VALUES (%s, %s, 'citacao') ON CONFLICT DO NOTHING",
            empresas_citadas,
        )
        cursor.executemany(
            "INSERT INTO evento_cidades VALUES (%s, %s, 'citacao') ON CONFLICT DO NOTHING",
            cidades_citadas,
        )
    _ligar_titulares(conexao)


def _ligar_titulares(conexao: psycopg.Connection) -> None:
    """Marca ou patente cujo dono tem o mesmo nome de um manipulador registrado no MAPA."""
    registrados: dict[str, list[tuple]] = {}
    for razao, empresa, municipio in conexao.execute(
        "SELECT razao_social, empresa_id, municipio FROM estabelecimentos"
        " WHERE razao_social IS NOT NULL"
    ).fetchall():
        registrados.setdefault(nome_da_empresa(razao), []).append((empresa, municipio))
    for evento, titulares in conexao.execute(
        "SELECT evento_id, titulares FROM processos_inpi WHERE titulares IS NOT NULL"
    ).fetchall():
        # Um titular pode ter vírgula no nome ("X, INC."): testa o texto todo e cada parte.
        for nome in {titulares, *titulares.split(",")}:
            for empresa, municipio in registrados.get(nome_da_empresa(nome), []):
                if empresa:
                    conexao.execute("INSERT INTO evento_empresas VALUES (%s, %s, 'titular')"
                                    " ON CONFLICT DO NOTHING", (evento, empresa))
                if municipio:
                    conexao.execute("INSERT INTO evento_cidades VALUES (%s, %s, 'titular')"
                                    " ON CONFLICT DO NOTHING", (evento, municipio))


def nome_da_empresa(nome: str) -> str:
    """Sem a natureza jurídica, que cada cadastro escreve de um jeito."""
    return re.sub(r"( (ltda|me|epp|eireli|s a|sa|ss|s s))+$", "", normalizar_texto(nome))


def citar_cidades(texto: str, cidades: dict[tuple[str, str], int]) -> set[int]:
    """Códigos dos municípios citados junto do estado."""
    achadas = set()
    for achado in CIDADE_COM_ESTADO.finditer(texto):
        if ENDERECO.search(texto[max(0, achado.start() - 40) : achado.start()]):
            continue
        palavras = achado[1].split()
        # O trecho pode trazer palavras antes do nome: "Prefeitura de Vila Velha (ES)".
        for inicio in range(len(palavras)):
            codigo = cidades.get((normalizar_texto(" ".join(palavras[inicio:])), achado[2]))
            if codigo:
                achadas.add(codigo)
                break
    return achadas


def _abrir_fichas(conexao: psycopg.Connection) -> None:
    """Todo evento de fonte oficial ganha uma ficha, com órgão e número."""
    novos = conexao.execute(
        """
        SELECT e.id, f.orgao, e.titulo FROM eventos e JOIN fontes f ON f.id = e.fonte_id
        WHERE f.orgao IS NOT NULL
          AND NOT EXISTS (SELECT 1 FROM documentos d WHERE d.evento_id = e.id)
        """
    ).fetchall()
    for evento, orgao, titulo in novos:
        conexao.execute(
            "INSERT INTO documentos (evento_id, orgao, numero) VALUES (%s, %s, %s)",
            (evento, orgao, numero_do_documento(titulo)),
        )
    conexao.execute(
        "UPDATE documentos SET situacao = 'consulta_encerrada', atualizado_em = now()"
        " WHERE situacao = 'em_consulta' AND prazo_em < CURRENT_DATE"
    )


def numero_do_documento(titulo: str) -> str | None:
    """'Ofício nº 1/2026/CGIPE: Assunto' -> 'Ofício nº 1/2026/CGIPE'."""
    nome = " ".join(titulo.split(":")[0].split())
    return nome if NOME_DE_DOCUMENTO.match(nome) and re.search(r"\d", nome) else None
