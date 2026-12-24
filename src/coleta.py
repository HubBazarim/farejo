"""Orquestra a coleta: catálogo -> coletores -> eventos no PostgreSQL.

Pela linha de comando: docker compose exec app python -m src.coleta
"""

import hashlib
import json
import logging
import sys
from collections import Counter
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import urlsplit

import psycopg
from psycopg.rows import dict_row

from src import (
    classificacao,
    coletores,
    estabelecimentos,
    expansao,
    indicadores,
    ligacoes,
    minha_empresa,
    operacao,
    paginas,
    portfolio,
)
from src.coletores import ErroColeta, Item

logger = logging.getLogger("uvicorn.error")

RAIZ = Path(__file__).resolve().parent.parent
ARQUIVO_CATALOGO = RAIZ / "config" / "catalogo.json"
PASTA_MIGRACOES = RAIZ / "database" / "migracoes"
# Números arbitrários que identificam as travas no PostgreSQL.
TRAVA_COLETA = operacao.TRAVA_COLETA
TRAVA_ESQUEMA = 7_301_002
# Neste prazo, o mesmo título no mesmo site é a mesma notícia.
PRAZO_DA_MESMA_NOTICIA = timedelta(days=3)
# Coletores que comparam dados e gravam as próprias tabelas.
COLETORES_DE_DADOS = (
    expansao.COLETORES | estabelecimentos.COLETORES | portfolio.COLETORES | indicadores.COLETORES
    | paginas.COLETORES
)
PANORAMAS = estabelecimentos.PANORAMAS + portfolio.PANORAMAS + indicadores.PANORAMAS

# Coletores que entregam tudo o que a fonte lista, antes do filtro: dá para contar os descartes.
LISTAM_TUDO = {"feed", "mapa", "consultas", "atos", "federal_register"}

# Todas são tratadas do mesmo jeito. Qual delas é a de quem usa fica no banco: 'minha_empresa'.
TIPOS_DE_EMPRESA = ("franquia", "farmacia_local", "referencia_global", "outro")

# O que aconteceu com cada item lido.
NOVO, REPETIDO, FORA_DA_REGRA = "novo", "repetido", "fora da regra"


class ColetaEmAndamento(Exception):
    """Outra coleta ainda não terminou."""


def evoluir_banco() -> None:
    """Aplica, em ordem e uma única vez, as migrações que faltam. É tudo ou nada."""
    with psycopg.connect() as conexao:
        conexao.execute("SELECT pg_advisory_xact_lock(%s)", (TRAVA_ESQUEMA,))
        conexao.execute(
            """
            CREATE TABLE IF NOT EXISTS migracoes (
                arquivo     TEXT PRIMARY KEY,
                aplicada_em TIMESTAMPTZ NOT NULL DEFAULT now()
            )
            """
        )
        aplicadas = {linha[0] for linha in conexao.execute("SELECT arquivo FROM migracoes")}
        for arquivo in sorted(PASTA_MIGRACOES.glob("*.sql")):
            if arquivo.name not in aplicadas:
                conexao.execute(arquivo.read_text(encoding="utf-8"))
                conexao.execute("INSERT INTO migracoes (arquivo) VALUES (%s)", (arquivo.name,))
                logger.info("Migração aplicada: %s", arquivo.name)


def migracoes_pendentes() -> list[str]:
    """Migrações que deveriam estar no banco e não estão: a última atualização falhou."""
    with psycopg.connect() as conexao:
        aplicadas = {linha[0] for linha in conexao.execute("SELECT arquivo FROM migracoes")}
    return sorted(a.name for a in PASTA_MIGRACOES.glob("*.sql") if a.name not in aplicadas)


class ErroCatalogo(ValueError):
    """O arquivo de catálogo, que pode ser editado à mão, está com erro."""


def carregar_catalogo(caminho: Path = ARQUIVO_CATALOGO) -> dict:
    try:
        return _ler_catalogo(caminho)
    except (OSError, KeyError, TypeError, ValueError) as erro:
        raise ErroCatalogo(f"{type(erro).__name__}: {erro}") from erro


def _ler_catalogo(caminho: Path) -> dict:
    catalogo = json.loads(caminho.read_text(encoding="utf-8"))
    nomes = {concorrente["nome"] for concorrente in catalogo["concorrentes"]}
    for concorrente in catalogo["concorrentes"]:
        if concorrente["tipo"] not in TIPOS_DE_EMPRESA:
            raise ValueError(f"Tipo de empresa inválido: {concorrente['nome']}")
    for fonte in catalogo["fontes"]:
        for campo, valor in fonte.items():
            if campo.startswith("url") and not coletores.endereco_aceito(valor):
                raise ValueError(f"Endereço não permitido em {fonte['nome']}, campo {campo}")
        if fonte["coletor"] not in coletores.COLETORES | COLETORES_DE_DADOS:
            raise ValueError(f"Coletor desconhecido no catálogo: {fonte['coletor']}")
        if fonte.get("concorrente") and fonte["concorrente"] not in nomes:
            raise ValueError(f"Concorrente não cadastrado: {fonte['concorrente']}")
        redes = {*fonte.get("redes", {}), *([fonte["rede"]] if "rede" in fonte else [])}
        if redes - nomes:
            raise ValueError(f"Rede não cadastrada como empresa: {sorted(redes - nomes)}")
        if fonte["coletor"] == "catalogo" and (
            fonte.get("leitor") not in portfolio.LEITORES
            or fonte.get("grupo") not in portfolio.GRUPOS
            or not fonte.get("concorrente")
        ):
            raise ValueError(f"Catálogo sem empresa, grupo ou leitor válido: {fonte['nome']}")
        if fonte["coletor"] == "paginas":
            if not fonte.get("concorrente") or not fonte["paginas"] or (
                    fonte["paginas"].keys() - paginas.TIPOS):
                raise ValueError(f"Páginas sem empresa ou com tipo inválido: {fonte['nome']}")
            if not all(map(coletores.endereco_aceito, fonte["paginas"].values())):
                raise ValueError(f"Endereço não permitido em {fonte['nome']}, campo paginas")
    for tema in catalogo.get("temas", []):
        if tema["area"] not in classificacao.AREAS or tema["peso"] not in (0, 1, 2):
            raise ValueError(f"Tema com área ou peso inválido: {tema['nome']}")
    return catalogo


def sincronizar_catalogo(conexao: psycopg.Connection, catalogo: dict) -> None:
    """Espelha o catálogo no banco. O que saiu dele é desativado, nunca apagado."""
    with conexao.transaction():
        for concorrente in catalogo["concorrentes"]:
            conexao.execute(
                """
                INSERT INTO concorrentes (nome, tipo, site) VALUES (%(nome)s, %(tipo)s, %(site)s)
                ON CONFLICT (nome) DO UPDATE
                SET tipo = EXCLUDED.tipo, site = EXCLUDED.site, ativo = TRUE
                """,
                concorrente,
            )
        conexao.execute(
            "UPDATE concorrentes SET ativo = FALSE WHERE nome <> ALL(%s)",
            ([c["nome"] for c in catalogo["concorrentes"]],),
        )
        nomes = [f["nome"] for f in catalogo["fontes"]]
        for fonte in catalogo["fontes"]:
            # Fonte renomeada no catálogo: o endereço é o mesmo, e o histórico continua dela.
            conexao.execute(
                """
                UPDATE fontes SET nome = %(nome)s
                WHERE url = %(url)s AND nome <> ALL(%(nomes)s)
                  AND NOT EXISTS (SELECT 1 FROM fontes WHERE nome = %(nome)s)
                """,
                {"nome": fonte["nome"], "url": fonte["url"], "nomes": nomes},
            )
            conexao.execute(
                """
                INSERT INTO fontes (nome, url, formato, categoria, concorrente_id,
                                    metodo, origem, orgao, pais)
                VALUES (%(nome)s, %(url)s, %(formato)s, %(categoria)s,
                        (SELECT id FROM concorrentes WHERE nome = %(concorrente)s),
                        %(coletor)s, %(origem)s, %(orgao)s, %(pais)s)
                ON CONFLICT (nome) DO UPDATE
                SET url = EXCLUDED.url, formato = EXCLUDED.formato,
                    categoria = EXCLUDED.categoria,
                    concorrente_id = EXCLUDED.concorrente_id, metodo = EXCLUDED.metodo,
                    origem = EXCLUDED.origem, orgao = EXCLUDED.orgao, pais = EXCLUDED.pais,
                    ativa = TRUE
                """,
                {"concorrente": None, "origem": None, "orgao": None, "pais": "BR", **fonte},
            )
        conexao.execute(
            "UPDATE fontes SET ativa = FALSE WHERE nome <> ALL(%s)",
            (nomes,),
        )


def trocar_empresa(empresa: str | None) -> None:
    """Muda o ponto de vista do sistema e refaz o que depende dele: notas e panoramas.

    Nada é apagado. Lotes e análises continuam com a empresa da época.
    """
    catalogo = carregar_catalogo()
    with psycopg.connect() as conexao:
        if not conexao.execute(
            "SELECT pg_try_advisory_xact_lock(%s)", (TRAVA_COLETA,)
        ).fetchone()[0]:
            raise ColetaEmAndamento
        # Na primeira abertura ainda não houve coleta, e as empresas só estão no arquivo.
        sincronizar_catalogo(conexao, catalogo)
        minha_empresa.gravar(conexao, catalogo, empresa)
        classificacao.atualizar(conexao, catalogo)
        conexao.row_factory = dict_row
        expansao.registrar_panoramas(conexao, catalogo["fontes"], PANORAMAS)


def registrar_interrupcao() -> None:
    """Deixa visível uma coleta que parou antes de chegar às fontes."""
    with psycopg.connect() as conexao:
        conexao.execute(
            """
            INSERT INTO execucoes (tipo, status, finalizada_em, mensagem_erro)
            VALUES ('coleta', 'falha', now(), 'A coleta parou antes de terminar. Consulte os logs.')
            """
        )


def executar_coleta(origem: str = "manual") -> dict[str, int]:
    """Percorre todas as fontes. A falha de uma não interrompe as demais.

    'origem' é "manual" ou "agendada" e só serve para o registro.
    """
    catalogo = carregar_catalogo()
    totais = {"fontes": 0, "falhas": 0, "novos": 0}

    with psycopg.connect(autocommit=True) as conexao:
        obtida = conexao.execute(
            "SELECT pg_try_advisory_lock(%s)", (TRAVA_COLETA,)
        ).fetchone()[0]
        if not obtida:
            raise ColetaEmAndamento
        # Com a trava em mãos, uma coleta "em andamento" só pode ser resto de uma
        # execução interrompida (container reiniciado, por exemplo).
        conexao.execute(
            """
            UPDATE execucoes SET status = 'falha', finalizada_em = now(),
                   mensagem_erro = 'Coleta interrompida antes de terminar.'
            WHERE tipo = 'coleta' AND status = 'em_andamento'
            """
        )
        rodada = operacao.iniciar(conexao, "coleta", origem)
        try:
            _percorrer_fontes(conexao, catalogo, totais)
        except Exception:
            operacao.terminar_coleta(
                conexao, rodada, totais, "A coleta parou antes de terminar. Consulte os logs."
            )
            raise
        operacao.terminar_coleta(conexao, rodada, totais)
    return totais


def _percorrer_fontes(
    conexao: psycopg.Connection, catalogo: dict, totais: dict[str, int]
) -> None:
    """Lê cada fonte e refaz o que é calculado. Soma em 'totais' à medida que avança."""
    sincronizar_catalogo(conexao, catalogo)
    for fonte in catalogo["fontes"]:
        totais["fontes"] += 1
        novos = coletar_fonte(conexao, fonte, catalogo)
        if novos is None:
            totais["falhas"] += 1
        else:
            totais["novos"] += novos
    ligacoes.atualizar(conexao, catalogo)
    classificacao.atualizar(conexao, catalogo)
    try:
        with psycopg.connect(row_factory=dict_row) as outra:
            totais["novos"] += expansao.registrar_panoramas(outra, catalogo["fontes"], PANORAMAS)
    except Exception:
        # Os dados coletados já estão gravados; só o quadro resumido fica desatualizado.
        logger.exception("Não foi possível calcular os panoramas")


def coletar_fonte(conexao: psycopg.Connection, fonte: dict, catalogo: dict) -> int | None:
    """Coleta uma fonte e registra a execução. Devolve None em caso de falha."""
    fonte_id = conexao.execute(
        "SELECT id FROM fontes WHERE nome = %s", (fonte["nome"],)
    ).fetchone()[0]
    ultima = conexao.execute(
        """
        SELECT max(iniciada_em AT TIME ZONE 'America/Sao_Paulo')::date
        FROM execucoes WHERE fonte_id = %s AND tipo = 'coleta' AND status = 'sucesso'
        """,
        (fonte_id,),
    ).fetchone()[0]
    execucao_id = conexao.execute(
        "INSERT INTO execucoes (fonte_id, tipo) VALUES (%s, 'coleta') RETURNING id", (fonte_id,)
    ).fetchone()[0]

    termos = [termo for c in catalogo["concorrentes"] for termo in c["termos"]]
    # Problemas que não impedem a leitura, mas deixam algo de fora.
    avisos: list[str] = []
    lacuna = None

    def gravar(itens: list[Item]) -> Counter[str]:
        return Counter(
            gravar_evento(conexao, item, fonte, fonte_id, execucao_id, catalogo, avisos)
            for item in itens
        )

    # Só publicações se repetem; listas de lojas, preços e indicadores são comparadas.
    repetidos = lidos = None

    try:
        if fonte["coletor"] in COLETORES_DE_DADOS:
            # Tudo ou nada: se a gravação dos eventos falhar, a mudança que os gerou também
            # é desfeita e volta a ser percebida na próxima coleta.
            with conexao.transaction():
                encontrados, mudancas = COLETORES_DE_DADOS[fonte["coletor"]](
                    conexao, {**fonte, "avisos": avisos, "empresas": catalogo["concorrentes"]}
                )
                novos = gravar(mudancas)[NOVO]
        else:
            itens = coletores.COLETORES[fonte["coletor"]](
                {**fonte, "termos_concorrentes": termos}, ultima
            )
            datas = [item.publicado_em.date() for item in itens if item.publicado_em]
            relevantes = [
                item
                for item in itens
                if coletores.item_relevante(item, fonte, catalogo["idade_maxima_dias"])
            ]
            encontrados = len(relevantes)
            if fonte["coletor"] in LISTAM_TUDO:
                lidos = len(itens)
            if fonte["coletor"] == "feed" and fonte.get("concorrente"):
                _anotar_publicacoes(conexao, fonte_id, itens)
            if fonte["coletor"] == "feed" and ultima and datas and min(datas) > ultima:
                lacuna = (f"Pode faltar algo publicado entre {ultima:%d/%m/%Y} e"
                          f" {min(datas):%d/%m/%Y}: o site não mostra mais esse período.")
            resultado = gravar(relevantes)
            novos, repetidos = resultado[NOVO], resultado[REPETIDO]
            limite = date.today() - timedelta(days=catalogo["idade_maxima_dias"])
            # Algumas datas só são conhecidas depois de abrir cada documento.
            conexao.execute(
                """
                UPDATE fontes SET
                    ultima_publicacao = greatest(ultima_publicacao, %(recente)s,
                        (SELECT max(publicado_em AT TIME ZONE 'UTC')::date FROM eventos
                         WHERE fonte_id = fontes.id)),
                    cobertura_desde = CASE
                        -- O feed já não alcança a última leitura: pode ter faltado algo no meio.
                        WHEN metodo = 'feed' AND %(antiga)s::date > ultima_publicacao
                            THEN %(antiga)s::date
                        ELSE least(cobertura_desde, %(antiga)s::date) END
                WHERE id = %(fonte)s
                """,
                {"recente": max(datas, default=None), "fonte": fonte_id,
                 "antiga": max(min(datas), limite) if datas else None},
            )
    except ErroColeta as erro:
        logger.warning("Coleta de %s falhou: %s", fonte["nome"], erro)
        _finalizar(conexao, execucao_id, "falha", mensagem=str(erro))
        return None
    except Exception:
        logger.exception("Erro inesperado ao coletar %s", fonte["nome"])
        _finalizar(
            conexao, execucao_id, "falha", mensagem="Erro inesperado. Consulte os logs."
        )
        return None

    _finalizar(
        conexao,
        execucao_id,
        # Só o "sucesso" avança a data de onde a próxima coleta continua.
        "parcial" if avisos else "sucesso",
        encontrados=max(encontrados, novos),
        novos=novos,
        repetidos=repetidos,
        lidos=None if lidos is None else max(lidos, encontrados, novos),
        mensagem="; ".join([*avisos, *([lacuna] if lacuna else [])])[:500] or None,
    )
    logger.info("%s: %d relevantes, %d novos", fonte["nome"], encontrados, novos)
    return novos


def _anotar_publicacoes(conexao: psycopg.Connection, fonte_id: int, itens: list[Item]) -> None:
    """Conta tudo o que a empresa publica, inclusive o que o filtro não guarda."""
    with conexao.cursor() as cursor:
        cursor.executemany(
            "INSERT INTO publicacoes VALUES (%s, %s, %s) ON CONFLICT DO NOTHING",
            [(fonte_id, hashlib.sha256(coletores.normalizar_url(item.url).encode()).hexdigest(),
              item.publicado_em.date()) for item in itens if item.publicado_em],
        )


def _finalizar(
    conexao: psycopg.Connection,
    execucao_id: int,
    status: str,
    encontrados: int = 0,
    novos: int = 0,
    repetidos: int | None = None,
    lidos: int | None = None,
    mensagem: str | None = None,
) -> None:
    conexao.execute(
        """
        UPDATE execucoes
        SET status = %s, finalizada_em = now(), itens_encontrados = %s,
            itens_novos = %s, itens_repetidos = %s, itens_lidos = %s, mensagem_erro = %s
        WHERE id = %s
        """,
        (status, encontrados, novos, repetidos, lidos, mensagem, execucao_id),
    )


def gravar_evento(
    conexao: psycopg.Connection,
    item: Item,
    fonte: dict,
    fonte_id: int,
    execucao_id: int | None,
    catalogo: dict,
    avisos: list[str],
) -> str:
    """Grava o item se for inédito. Devolve NOVO, REPETIDO ou FORA_DA_REGRA."""
    _ocultar_cpfs(item)
    # Calculado antes de completar o item, que pode alterar o título.
    hash_dedup = item.hash_dedup
    existente = conexao.execute(
        """
        SELECT id, CASE WHEN conteudo IS NULL THEN exportado_em IS NULL
                        -- Ainda guarda só o trecho que o feed traz.
                        ELSE conteudo = %s END
        FROM eventos WHERE hash_dedup = %s
        """,
        (_limpar_conteudo(item) or None, hash_dedup),
    ).fetchone()
    if existente:
        if item.completar and existente[1]:
            _completar_pendente(conexao, existente[0], item, avisos)
        _gravar_fichas(conexao, existente[0], item, fonte)
        return REPETIDO

    if item.completar:
        _buscar_detalhes(item, avisos)
        # A data só é conhecida agora: páginas antigas reeditadas ficam de fora.
        if (item.exige_data and item.publicado_em is None) or not coletores.item_relevante(
            item, {}, catalogo["idade_maxima_dias"]
        ):
            return FORA_DA_REGRA
        _ocultar_cpfs(item)
    conteudo = _limpar_conteudo(item)
    if conteudo and item.publicado_em and conexao.execute(
        """
        SELECT 1 FROM eventos
        WHERE fonte_id = %s AND titulo = %s AND publicado_em = %s AND conteudo = %s LIMIT 1
        """,
        (fonte_id, item.titulo.replace("\x00", "")[:500], item.publicado_em, conteudo),
    ).fetchone():
        return REPETIDO  # O site publicou a mesma notícia em dois endereços.
    if _mesma_noticia(conexao, item):
        return REPETIDO

    criado = conexao.execute(
        """
        INSERT INTO eventos (fonte_id, execucao_id, titulo, conteudo, url, categoria,
                             hash_dedup, publicado_em)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (hash_dedup) DO NOTHING RETURNING id
        """,
        (
            fonte_id,
            execucao_id,
            item.titulo.replace("\x00", "")[:500],
            conteudo or None,
            item.url,
            fonte["categoria"],
            hash_dedup,
            item.publicado_em,
        ),
    ).fetchone()
    if criado is None:
        return REPETIDO
    if item.municipio:
        conexao.execute(
            "INSERT INTO evento_cidades VALUES (%s, %s, 'unidade')", (criado[0], item.municipio)
        )
    _gravar_fichas(conexao, criado[0], item, fonte)
    return NOVO


def _mesma_noticia(conexao: psycopg.Connection, item: Item) -> bool:
    """O mesmo site já publicou este título há poucos dias, em outro endereço ou com outro texto.

    Só vale para notícias: documentos, estudos, patentes e mudanças percebidas podem ter título igual.
    """
    if item.publicado_em is None or item.chave or item.documento or item.estudo or item.processo:
        return False
    site, titulo = _site(item.url), coletores.normalizar_texto(item.titulo)
    return any(
        _site(url) == site and coletores.normalizar_texto(antigo) == titulo
        for antigo, url in conexao.execute(
            """
            SELECT titulo, url FROM eventos
            WHERE tipo = 'acontecimento'
              AND publicado_em BETWEEN %(dia)s - %(prazo)s AND %(dia)s + %(prazo)s
            """,
            {"dia": item.publicado_em, "prazo": PRAZO_DA_MESMA_NOTICIA},
        )
    )


def _site(url: str) -> str:
    return (urlsplit(url).hostname or "").removeprefix("www.")


def _ocultar_cpfs(item: Item) -> None:
    item.titulo = coletores.ocultar_cpf(item.titulo)
    item.conteudo = coletores.ocultar_cpf(item.conteudo)
    for ficha in (item.estudo, item.documento, item.processo):
        for campo, valor in (ficha or {}).items():
            if isinstance(valor, str):
                ficha[campo] = coletores.ocultar_cpf(valor)


def _gravar_fichas(
    conexao: psycopg.Connection, evento_id: int, item: Item, fonte: dict
) -> None:
    if item.documento:
        # O órgão pode prorrogar o prazo de uma consulta já conhecida.
        conexao.execute(
            """
            INSERT INTO documentos (evento_id, orgao, numero, natureza, situacao, inicio_em, prazo_em,
                                    natureza_fonte, prazo_fonte)
            VALUES (%(evento)s, %(orgao)s, %(numero)s, %(natureza)s, %(situacao)s, %(inicio_em)s,
                    %(prazo_em)s, nullif(%(natureza)s, 'nao_identificada'), %(prazo_em)s)
            ON CONFLICT (evento_id) DO UPDATE SET
                -- Silêncio da fonte não apaga o que foi deduzido do texto.
                situacao = coalesce(nullif(EXCLUDED.situacao, 'nao_identificada'),
                                    documentos.situacao),
                prazo_em = coalesce(EXCLUDED.prazo_em, documentos.prazo_em),
                natureza_fonte = EXCLUDED.natureza_fonte, prazo_fonte = EXCLUDED.prazo_fonte,
                inicio_em = EXCLUDED.inicio_em, atualizado_em = now()
            """,
            {"numero": None, **item.documento, "evento": evento_id, "orgao": fonte["orgao"]},
        )
    if item.processo:
        conexao.execute(
            """
            INSERT INTO processos_inpi (evento_id, tipo, numero, nome, titulares, classes, situacao)
            VALUES (%(evento)s, %(tipo)s, %(numero)s, %(nome)s, %(titulares)s, %(classes)s,
                    %(situacao)s)
            ON CONFLICT (evento_id) DO NOTHING
            """,
            {**item.processo, "evento": evento_id},
        )
    if item.estudo:
        _gravar_estudo(conexao, evento_id, item.estudo)


def _gravar_estudo(conexao: psycopg.Connection, evento_id: int, estudo: dict) -> None:
    """Grava ou atualiza a ficha: o PubMed completa DOI e classificações com o tempo."""
    conexao.execute(
        """
        INSERT INTO estudos (evento_id, pmid, doi, revista, autores, instituicao, tipos,
                             descritores, objetivo, metodologia, resultados, conclusao,
                             limitacoes)
        VALUES (%(evento)s, %(pmid)s, %(doi)s, %(revista)s, %(autores)s, %(instituicao)s,
                %(tipos)s, %(descritores)s, %(objetivo)s, %(metodologia)s, %(resultados)s,
                %(conclusao)s, %(limitacoes)s)
        ON CONFLICT (evento_id) DO UPDATE SET
            doi = EXCLUDED.doi, revista = EXCLUDED.revista, autores = EXCLUDED.autores,
            instituicao = EXCLUDED.instituicao, tipos = EXCLUDED.tipos,
            descritores = EXCLUDED.descritores, objetivo = EXCLUDED.objetivo,
            metodologia = EXCLUDED.metodologia, resultados = EXCLUDED.resultados,
            conclusao = EXCLUDED.conclusao, limitacoes = EXCLUDED.limitacoes, atualizado_em = now()
        """,
        {**estudo, "evento": evento_id},
    )


def _buscar_detalhes(item: Item, avisos: list[str]) -> None:
    try:
        item.completar(item)
    except ErroColeta as erro:
        logger.warning("Detalhes indisponíveis em %s: %s", item.url, erro)
        avisos.append(f"Texto indisponível em “{item.titulo[:80]}”; nova tentativa na próxima coleta")


def _completar_pendente(
    conexao: psycopg.Connection, evento_id: int, item: Item, avisos: list[str]
) -> None:
    """Tenta de novo um evento gravado sem texto, ou só com o trecho do feed."""
    antes = item.conteudo
    _buscar_detalhes(item, avisos)
    _ocultar_cpfs(item)
    if item.conteudo and item.conteudo != antes:
        conexao.execute(
            """
            UPDATE eventos SET titulo = %s, conteudo = %s,
                   publicado_em = coalesce(%s, publicado_em), atualizado_em = now()
            WHERE id = %s
            """,
            (item.titulo.replace("\x00", "")[:500], _limpar_conteudo(item), item.publicado_em,
             evento_id),
        )


def _limpar_conteudo(item: Item) -> str:
    # O PostgreSQL não aceita o caractere nulo, comum em PDFs malformados.
    texto = item.conteudo.replace("\x00", "")
    if len(texto) > coletores.LIMITE_CONTEUDO:
        return texto[: coletores.LIMITE_CONTEUDO] + " [texto cortado]"
    return texto


# Códigos de saída lidos por 'scripts/farejo.ps1'.
SAIDA_SEM_FONTES, SAIDA_EM_ANDAMENTO, SAIDA_ERRO = 1, 2, 3


def principal(argumentos: list[str]) -> int:
    """Coleta pela linha de comando. Com '--agendada', registra que foi automática."""
    try:
        resultado = executar_coleta("agendada" if "--agendada" in argumentos else "manual")
    except ColetaEmAndamento:
        print("Já existe uma coleta em andamento.")
        return SAIDA_EM_ANDAMENTO
    except Exception:
        logger.exception("A coleta foi interrompida")
        registrar_interrupcao()
        return SAIDA_ERRO
    print(
        f"Concluído: {resultado['novos']} eventos novos, "
        f"{resultado['falhas']} de {resultado['fontes']} fontes com falha."
    )
    return SAIDA_SEM_FONTES if resultado["falhas"] == resultado["fontes"] else 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    sys.exit(principal(sys.argv[1:]))
