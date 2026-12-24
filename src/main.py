"""Aplicação FastAPI do Farejo."""

import logging
import os
import threading
from collections.abc import Iterator
from datetime import date
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlsplit

import psycopg
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from psycopg.rows import dict_row
from pydantic import BaseModel, Field

from src import (
    analise,
    battlecard,
    consultas,
    estabelecimentos,
    expansao,
    fichas,
    indicadores,
    inteligencia,
    mercado,
    minha_empresa,
    operacao,
    oportunidades,
    paginas,
    painel,
    planilhas,
    portfolio,
    robustez,
    territorio,
    vagas,
    verificacao,
)
from src.coleta import (
    ColetaEmAndamento,
    ErroCatalogo,
    carregar_catalogo,
    migracoes_pendentes,
    executar_coleta,
    registrar_interrupcao,
    trocar_empresa,
)
from src.excel import TIPO_XLSX
from src.folha import TIPO_PDF

logger = logging.getLogger("uvicorn.error")

PASTA_ESTATICA = Path(__file__).resolve().parent / "static"
TABELAS_ESPERADAS = (
    "briefings",
    "concorrentes",
    "documento_normas",
    "documentos",
    "escassez",
    "estabelecimentos",
    "estudos",
    "evento_cidades",
    "evento_empresas",
    "evento_temas",
    "eventos",
    "execucoes",
    "fontes",
    "historico",
    "indicadores",
    "insights",
    "lote_eventos",
    "lotes",
    "migracoes",
    "minha_empresa",
    "mudancas_pagina",
    "municipios",
    "normas",
    "oportunidades",
    "paginas",
    "processos_inpi",
    "produtos",
    "publicacoes",
    "redes",
    "resumos",
    "rodadas",
    "series",
    "unidades",
    "vagas",
)

Categoria = Literal[
    "concorrencia", "regulatorio", "propriedade_intelectual", "suprimentos", "mercado",
    "desenvolvimento",
]
Area = Literal[
    "expansao", "comercial", "marketing", "pd", "suprimentos", "regulatorio", "estrategia",
]


def separar_lista(valor: str) -> list[str]:
    return [item.strip() for item in valor.split(",") if item.strip()]


def configurar_cors(aplicacao: FastAPI, ambiente: str, origens: str) -> None:
    """Libera só as origens listadas. As telas saem da própria aplicação e não precisam disso.

    Liberar todo o localhost deixaria qualquer outro programa deste computador ler os dados.
    """
    if ambiente not in ("development", "production"):
        raise ValueError("APP_ENV deve ser 'development' ou 'production'.")
    lista = separar_lista(origens)
    if "*" in lista or (
        ambiente == "production" and any(not o.startswith("https://") for o in lista)
    ):
        raise ValueError("CORS_ORIGINS aceita só endereços completos; em produção, com https.")
    if not lista:
        return
    aplicacao.add_middleware(
        CORSMiddleware,
        allow_origins=lista,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type"],
    )


# A estrutura do banco é preparada antes, por src/preparar.py; /health/db aponta o que falta.
app = FastAPI(title="Farejo", version="2.0.0")


@app.middleware("http")
async def proteger_navegador(request: Request, call_next):
    """Barra gravações vindas de outros sites e restringe o que a página carrega."""
    origem = request.headers.get("origin")
    if (
        request.method not in ("GET", "HEAD", "OPTIONS")
        and origem
        and urlsplit(origem).netloc != request.headers.get("host")
    ):
        return JSONResponse(status_code=403, content={"erros": ["Origem não permitida."]})

    resposta = await call_next(request)
    resposta.headers["X-Content-Type-Options"] = "nosniff"
    resposta.headers["Referrer-Policy"] = "no-referrer"
    if not request.url.path.startswith(("/docs", "/redoc")):
        resposta.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data:; object-src 'none'; "
            "base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
        )
    # Depois de uma atualização, o navegador confere cada arquivo em vez de usar a cópia antiga.
    resposta.headers.setdefault(
        "Cache-Control", "no-store" if request.url.path.startswith("/api") else "no-cache"
    )
    return resposta


configurar_cors(
    app,
    os.environ.get("APP_ENV", "development"),
    os.environ.get("CORS_ORIGINS", ""),
)
# Recusa nomes de host desconhecidos, o que impede ataques de DNS rebinding.
app.add_middleware(
    TrustedHostMiddleware,
    allowed_hosts=separar_lista(os.environ.get("ALLOWED_HOSTS", "localhost,127.0.0.1")),
)


# --- Erros: detalhes no log, mensagem simples para quem usa -----------------

@app.exception_handler(analise.ErroAnalise)
def tratar_erro_analise(_: Request, erro: analise.ErroAnalise) -> JSONResponse:
    return JSONResponse(status_code=422, content={"erros": erro.problemas})


@app.exception_handler(ErroCatalogo)
def tratar_erro_catalogo(_: Request, erro: ErroCatalogo) -> JSONResponse:
    logger.error("Catálogo inválido: %s", erro)
    return JSONResponse(status_code=500, content={"erros": [
        "O arquivo config/catalogo.json está com erro. Corrija-o ou recupere a versão anterior."
    ]})


@app.exception_handler(minha_empresa.EscolhaInvalida)
def tratar_escolha_invalida(_: Request, erro: minha_empresa.EscolhaInvalida) -> JSONResponse:
    return JSONResponse(status_code=422, content={"erros": [str(erro)]})


@app.exception_handler(vagas.VagaInvalida)
def tratar_vaga_invalida(_: Request, erro: vagas.VagaInvalida) -> JSONResponse:
    return JSONResponse(status_code=422, content={"erros": [str(erro)]})


@app.exception_handler(oportunidades.DecisaoInvalida)
@app.exception_handler(verificacao.VerificacaoInvalida)
def tratar_registro_invalido(_: Request, erro: ValueError) -> JSONResponse:
    return JSONResponse(status_code=422, content={"erros": [str(erro)]})


@app.exception_handler(RequestValidationError)
def tratar_pedido_invalido(_: Request, erro: RequestValidationError) -> JSONResponse:
    logger.info("Pedido inválido: %s", [(e["loc"], e["type"]) for e in erro.errors()])
    return JSONResponse(status_code=422, content={"erros": ["Pedido inválido."]})


@app.exception_handler(psycopg.Error)
def tratar_erro_banco(_: Request, erro: psycopg.Error) -> JSONResponse:
    logger.error("Falha no banco de dados", exc_info=erro)
    return JSONResponse(status_code=503, content={"erros": ["Banco de dados indisponível."]})


# --- Saúde ------------------------------------------------------------------

def listar_tabelas() -> set[str]:
    """Conecta usando as variáveis PG* do ambiente e lista as tabelas do projeto."""
    with psycopg.connect() as conexao:
        linhas = conexao.execute(
            "SELECT tablename FROM pg_tables WHERE schemaname = 'public'"
        ).fetchall()
    return {linha[0] for linha in linhas}


@app.get("/health", tags=["saúde"])
def saude() -> dict[str, str]:
    """Informa que a aplicação está no ar, sem consultar o banco."""
    return {"status": "ok"}


@app.get("/health/db", tags=["saúde"])
def saude_banco() -> JSONResponse:
    """Testa a conexão com o PostgreSQL, a presença das tabelas e as migrações."""
    try:
        existentes = listar_tabelas()
        ausentes = [nome for nome in TABELAS_ESPERADAS if nome not in existentes]
        pendentes = [] if ausentes else migracoes_pendentes()
    except psycopg.Error:
        # O detalhe técnico fica só no log do servidor.
        logger.exception("Falha ao consultar o PostgreSQL")
        return JSONResponse(
            status_code=503,
            content={"status": "erro", "mensagem": "Banco de dados indisponível."},
        )

    if ausentes or pendentes:
        logger.error("Faltam no banco: %s", ", ".join(ausentes + pendentes))
        return JSONResponse(
            status_code=503,
            content={"status": "erro", "mensagem": "Estrutura do banco incompleta."},
        )

    return JSONResponse(content={"status": "ok", "tabelas": list(TABELAS_ESPERADAS)})


# --- Leitura ----------------------------------------------------------------

def abrir_leitura() -> Iterator[psycopg.Connection]:
    with psycopg.connect(row_factory=dict_row) as conexao:
        yield conexao


def abrir_gravacao() -> Iterator[psycopg.Connection]:
    with psycopg.connect() as conexao:
        yield conexao


Leitura = Annotated[psycopg.Connection, Depends(abrir_leitura)]
Gravacao = Annotated[psycopg.Connection, Depends(abrir_gravacao, scope="function")]


@app.get("/api/resumo", tags=["dashboard"])
def obter_resumo(conexao: Leitura) -> dict:
    return {**consultas.resumo(conexao), "coletando": _coleta_ativa.locked() or operacao.coletando(conexao)}


@app.get("/api/minha-empresa", tags=["dashboard"])
def obter_minha_empresa(conexao: Leitura) -> dict:
    """De que empresa é a visão do mercado e quais podem ser escolhidas."""
    return minha_empresa.situacao(conexao, carregar_catalogo())


class PedidoEmpresa(BaseModel):
    # Vazio: ver o setor inteiro, sem escolher nenhuma.
    empresa: str | None = Field(max_length=120)


@app.post("/api/minha-empresa", tags=["operação"])
def escolher_minha_empresa(pedido: PedidoEmpresa) -> dict:
    """Troca o ponto de vista e refaz notas e panoramas. Não apaga nada."""
    try:
        trocar_empresa(pedido.empresa)
    except ColetaEmAndamento as erro:
        raise HTTPException(
            status_code=409, detail="Há uma coleta em andamento. Espere ela terminar para trocar."
        ) from erro
    with psycopg.connect() as conexao:
        return minha_empresa.situacao(conexao, carregar_catalogo())


Validacao = Literal["nao_verificado", "confirmado", "divergente", "descartado"]


def ler_filtros(
    busca: Annotated[str | None, Query(max_length=100, pattern=r"^[^\x00]*$")] = None,
    categoria: Categoria | None = None,
    concorrente: Annotated[int | None, Query(ge=1, lt=2**63)] = None,
    situacao: Literal["novos", "exportados"] | None = None,
    dias: Annotated[int | None, Query(ge=1, le=3650)] = None,
    tipo: Literal["acontecimento", "panorama"] = "acontecimento",
    relevancia: Annotated[int | None, Query(ge=1, le=5)] = None,
    area: Area | None = None,
    tema: Annotated[str | None, Query(max_length=80, pattern=r"^[^\x00]*$")] = None,
    ordem: Literal["recentes", "relevantes"] = "recentes",
    fonte: Annotated[int | None, Query(ge=1, lt=2**63)] = None,
    pais: Annotated[str | None, Query(pattern=r"^[A-Z]{2,3}$")] = None,
    uf: Annotated[str | None, Query(pattern=r"^[A-Z]{2}$")] = None,
    cidade: Annotated[int | None, Query(ge=1, lt=2**31)] = None,
    validacao: Validacao | None = None,
) -> dict:
    """Os filtros da tela de eventos, iguais na lista e na planilha."""
    return {
        "busca": busca, "categoria": categoria, "concorrente_id": concorrente,
        "situacao": situacao, "dias": dias, "tipo": tipo, "relevancia": relevancia, "area": area,
        "tema": tema, "ordem": ordem, "fonte": fonte, "pais": pais, "uf": uf, "cidade": cidade,
        "validacao": validacao,
    }


Filtros = Annotated[dict, Depends(ler_filtros)]


@app.get("/api/eventos", tags=["dashboard"])
def obter_eventos(
    conexao: Leitura,
    filtros: Filtros,
    limite: Annotated[int, Query(ge=1, le=100)] = 40,
    pular: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
) -> dict:
    return consultas.listar_eventos(conexao, **filtros, limite=limite, pular=pular)


@app.get("/api/eventos/{evento_id}", tags=["dashboard"])
def obter_evento(conexao: Leitura, evento_id: int) -> dict:
    """Ficha do acontecimento, com origem, classificação, ligações e análises."""
    ficha = painel.evento(conexao, evento_id) if 0 < evento_id < 2**63 else None
    if ficha is None:
        raise HTTPException(status_code=404, detail="Evento não encontrado.")
    return ficha


@app.get("/api/filtros", tags=["dashboard"])
def obter_filtros(conexao: Leitura) -> dict:
    return painel.filtros(conexao)


@app.get("/api/mercado", tags=["dashboard"])
def obter_mercado(conexao: Leitura) -> list[dict]:
    """As seis perguntas da tela inicial, cada uma com conclusão, comparação, fonte e limite."""
    return mercado.respostas(conexao)


@app.get("/api/painel", tags=["dashboard"])
def obter_painel(conexao: Leitura, dias: Annotated[int, Query(ge=7, le=180)] = 30) -> dict:
    """Indicadores executivos, cada um com definição, origem e período."""
    return painel.painel(conexao, carregar_catalogo()["temas"], dias)


@app.get("/api/oportunidades", tags=["dashboard"])
def obter_oportunidades(conexao: Leitura) -> dict:
    """Sinais encontrados por regras, cada um com prova, ação sugerida e situação."""
    return oportunidades.listar(conexao, carregar_catalogo()["temas"])


@app.get("/api/alertas", tags=["dashboard"])
def obter_alertas(conexao: Leitura) -> dict:
    return painel.alertas(conexao)


@app.get("/api/mapa", tags=["dashboard"])
def obter_mapa(conexao: Leitura) -> dict:
    return painel.mapa(conexao)


@app.get("/api/busca", tags=["dashboard"])
def buscar(
    conexao: Leitura,
    termo: Annotated[str, Query(min_length=2, max_length=80, pattern=r"^[^\x00]*[^\x00\s][^\x00]*$")],
) -> dict:
    """Procura em empresas, cidades, notícias, documentos, estudos, briefings e fontes."""
    return painel.buscar(conexao, termo)


@app.get("/api/inovacao", tags=["dashboard"])
def obter_inovacao(conexao: Leitura) -> dict:
    return painel.inovacao(conexao)


@app.get("/api/comunicacao", tags=["dashboard"])
def obter_comunicacao(conexao: Leitura) -> dict:
    return painel.comunicacao(conexao)


@app.get("/api/qualidade", tags=["dashboard"])
def obter_qualidade(conexao: Leitura) -> dict:
    return painel.qualidade(conexao)


@app.get("/api/operacao", tags=["dashboard"])
def obter_operacao(conexao: Leitura) -> dict:
    """Últimas coletas e backups, agendados ou manuais, e o que está atrasado."""
    return operacao.situacao(conexao)


@app.get("/api/catalogo", tags=["dashboard"])
def obter_catalogo() -> dict:
    """O que está configurado em config/catalogo.json, para consulta."""
    catalogo = carregar_catalogo()
    return {
        "idade_maxima_dias": catalogo["idade_maxima_dias"],
        "concorrentes": [
            {"nome": c["nome"], "tipo": c["tipo"], "termos": c.get("termos", [])}
            for c in catalogo["concorrentes"]
        ],
        "temas": [
            {"nome": t["nome"], "area": t["area"], "peso": t["peso"], "termos": t["termos"]}
            for t in catalogo["temas"]
        ],
    }


@app.get("/api/historico", tags=["dashboard"])
def obter_historico(
    conexao: Leitura,
    tabela: Literal[
        "documentos", "escassez", "estabelecimentos", "eventos", "indicadores", "minha_empresa",
        "municipios", "normas", "oportunidades", "produtos", "redes", "unidades", "vagas",
    ] | None = None,
    limite: Annotated[int, Query(ge=1, le=500)] = 100,
    so_coletas: bool = False,
) -> list[dict]:
    return consultas.listar_historico(conexao, tabela, limite, so_coletas)


@app.get("/api/exportacoes", tags=["dashboard"])
def obter_lotes(conexao: Leitura) -> list[dict]:
    return consultas.listar_lotes(conexao)


@app.get("/api/exportacoes/{lote_id}", tags=["dashboard"])
def obter_lote(conexao: Leitura, lote_id: int) -> dict:
    lote = consultas.obter_lote(conexao, lote_id) if 0 < lote_id < 2**63 else None
    if lote is None:
        raise HTTPException(status_code=404, detail="Lote não encontrado.")
    return lote


@app.get("/api/briefings", tags=["dashboard"])
def obter_briefings(conexao: Leitura) -> list[dict]:
    return consultas.listar_briefings(conexao)


@app.get("/api/briefings/{briefing_id}", tags=["dashboard"])
def obter_briefing(conexao: Leitura, briefing_id: int) -> dict:
    briefing = consultas.obter_briefing(conexao, briefing_id) if 0 < briefing_id < 2**63 else None
    if briefing is None:
        raise HTTPException(status_code=404, detail="Briefing não encontrado.")
    return briefing


@app.get("/api/briefings/{briefing_id}/comparacao", tags=["dashboard"])
def comparar_briefings(conexao: Leitura, briefing_id: int, com: int) -> dict:
    """Dois briefings lado a lado, pelo que cada um citou. Conta feita sem IA."""
    comparacao = (
        consultas.comparar_briefings(conexao, briefing_id, com)
        if 0 < briefing_id < 2**63 and 0 < com < 2**63 and briefing_id != com else None
    )
    if comparacao is None:
        raise HTTPException(status_code=404, detail="Escolha dois briefings diferentes que existam.")
    return comparacao


@app.get("/api/concorrentes", tags=["dashboard"])
def obter_concorrentes(conexao: Leitura) -> list[dict]:
    return consultas.listar_concorrentes(conexao)


@app.get("/api/fontes", tags=["dashboard"])
def obter_fontes(conexao: Leitura) -> list[dict]:
    return consultas.listar_fontes(conexao)


@app.get("/api/radar", tags=["dashboard"])
def obter_radar(conexao: Leitura) -> dict:
    return consultas.radar(conexao)


@app.get("/api/expansao", tags=["dashboard"])
def obter_expansao(conexao: Leitura) -> dict:
    quadro = territorio.carregar(conexao)
    return {
        "novas": [quadro.resumo(c) for c in quadro.novas],
        "adensar": [quadro.resumo(c) for c in quadro.adensar],
        "estados": quadro.estados(),
        "pesos": quadro.pesos_mostrados(),
        "neutro": quadro.neutro,
        "aviso": quadro.aviso,
        "criterios": territorio.CRITERIOS,
        "distancia_plena_km": territorio.DISTANCIA_PLENA_KM,
        "minimo_clinicas": quadro.minimo,
        "clinicas_por_unidade_tipica": quadro.clinicas_por_unidade_tipica,
        **consultas.anos_ibge(conexao),
    }


@app.get("/api/expansao/firmeza", tags=["dashboard"])
def obter_firmeza(conexao: Leitura) -> dict:
    """Quanto a posição de cada cidade muda quando os pesos do índice mudam."""
    return robustez.firmeza(territorio.carregar(conexao))


@app.get("/api/cidades/{codigo}", tags=["inteligência"])
def obter_cidade(conexao: Leitura, codigo: int) -> dict:
    """Battlecard da cidade: fatos, hipóteses e o que investigar, com as fontes."""
    cidade = battlecard.da_cidade(conexao, codigo) if 0 < codigo < 2**31 else None
    if cidade is None:
        raise HTTPException(status_code=404, detail="Cidade não encontrada.")
    return cidade


# --- Arquivos ---------------------------------------------------------------

def _baixar(conteudo: bytes, nome: str, tipo: str) -> Response:
    """'nome' só tem letras sem acento, números, ponto e hífen."""
    return Response(conteudo, media_type=tipo,
                    headers={"Content-Disposition": f'attachment; filename="{nome}"'})


@app.get("/api/cidades/{codigo}/battlecard.{formato}", tags=["arquivos"])
def baixar_battlecard(conexao: Leitura, codigo: int, formato: Literal["pdf", "xlsx"]) -> Response:
    """A ficha da cidade em PDF, para ler e imprimir, ou em Excel, para trabalhar."""
    ficha = obter_cidade(conexao, codigo)
    montar, tipo = {
        "pdf": (fichas.em_pdf, TIPO_PDF), "xlsx": (fichas.em_excel, TIPO_XLSX),
    }[formato]
    return _baixar(montar(ficha), fichas.nome_do_arquivo(ficha["cidade"], formato), tipo)


# Vem antes da rota geral, que também casaria com este endereço.
@app.get("/api/planilhas/eventos.xlsx", tags=["arquivos"])
def baixar_eventos(conexao: Leitura, filtros: Filtros) -> Response:
    """Os eventos com os filtros da tela. Só lê: não marca nada como enviado para análise."""
    return _baixar(planilhas.eventos_filtrados(conexao, filtros),
                   planilhas.nome_do_arquivo("eventos"), TIPO_XLSX)


@app.get("/api/planilhas/{assunto}.xlsx", tags=["arquivos"])
def baixar_planilha(
    conexao: Leitura,
    assunto: Literal["completa", "concorrentes", "expansao", "regulatorio", "tendencias",
                     "briefings", "oportunidades"],
    dias: Annotated[int, Query(ge=7, le=180)] = 30,
) -> Response:
    """Uma das exportações em Excel. 'dias' só muda os indicadores e as tendências."""
    temas = carregar_catalogo()["temas"]
    if assunto in ("completa", "tendencias"):
        montar = {"completa": planilhas.completa, "tendencias": planilhas.tendencias_e_estudos}
        conteudo = montar[assunto](conexao, temas, dias)
    elif assunto == "oportunidades":
        conteudo = planilhas.oportunidades_abertas(conexao, temas)
    else:
        montar = {
            "concorrentes": planilhas.concorrentes, "expansao": planilhas.territorial,
            "regulatorio": planilhas.regulatoria, "briefings": planilhas.briefings_e_insights,
        }
        conteudo = montar[assunto](conexao)
    return _baixar(conteudo, planilhas.nome_do_arquivo(assunto), TIPO_XLSX)


@app.get("/api/empresas/{empresa_id}", tags=["inteligência"])
def obter_empresa(conexao: Leitura, empresa_id: int) -> dict:
    """Tudo o que se sabe de uma empresa e os acontecimentos ligados a ela."""
    empresa = battlecard.da_empresa(conexao, empresa_id) if 0 < empresa_id < 2**63 else None
    if empresa is None:
        raise HTTPException(status_code=404, detail="Empresa não encontrada.")
    return empresa


@app.get("/api/comparativo", tags=["inteligência"])
def obter_comparativo(conexao: Leitura) -> dict:
    """Empresas lado a lado, sem somar números de métodos diferentes."""
    return inteligencia.comparativo(conexao)


@app.get("/api/formas", tags=["inteligência"])
def obter_formas(conexao: Leitura) -> dict:
    """Formas farmacêuticas que cada empresa anuncia, com nomes padronizados."""
    return inteligencia.formas(conexao)


@app.get("/api/tendencias", tags=["inteligência"])
def obter_tendencias(
    conexao: Leitura, dias: Annotated[int, Query(ge=7, le=180)] = 30
) -> dict:
    """Temas em alta ou em queda, só com fontes que cobrem os dois períodos."""
    return inteligencia.tendencias(conexao, carregar_catalogo().get("temas", []), dias)


@app.get("/api/regulatorio", tags=["inteligência"])
def obter_regulatorio(conexao: Leitura) -> dict:
    """Documentos oficiais por natureza, situação e órgão, com prazos e normas citadas."""
    return inteligencia.regulatorio(conexao)


@app.get("/api/internacional", tags=["inteligência"])
def obter_internacional(conexao: Leitura) -> dict:
    return inteligencia.internacional(conexao)


@app.get("/api/evolucao", tags=["inteligência"])
def obter_evolucao(conexao: Leitura) -> dict:
    """Clínicas, aberturas de farmácias e séries do setor ao longo do tempo."""
    return inteligencia.evolucao(conexao)


@app.get("/api/redes", tags=["dashboard"])
def obter_redes(conexao: Leitura) -> list[dict]:
    return expansao.comparar_redes(conexao)


@app.get("/api/estabelecimentos", tags=["dashboard"])
def obter_estabelecimentos(
    conexao: Leitura,
    uf: Annotated[str | None, Query(pattern=r"^[A-Z]{2}$")] = None,
    municipio: Annotated[int | None, Query(ge=1, lt=2**31)] = None,
    tipo: Literal["rede", "veterinaria", "mista", "industria", "nao_identificado"] | None = None,
    limite: Annotated[int, Query(ge=1, le=500)] = 100,
    pular: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
) -> dict:
    """Manipuladores com registro ativo no MAPA, com o método e a confiança da classificação."""
    return estabelecimentos.listar(conexao, uf, municipio, tipo, limite, pular)


@app.get("/api/portfolio", tags=["dashboard"])
def obter_portfolio(
    conexao: Leitura,
    empresa: Annotated[int | None, Query(ge=1, lt=2**63)] = None,
    grupo: Literal["forma_farmaceutica", "produto", "substancia"] | None = None,
    limite: Annotated[int, Query(ge=1, le=2000)] = 500,
) -> dict:
    return portfolio.listar(conexao, empresa, grupo, limite)


@app.get("/api/paginas", tags=["dashboard"])
def obter_paginas(
    conexao: Leitura, empresa: Annotated[int | None, Query(ge=1, lt=2**63)] = None
) -> dict:
    """Páginas vigiadas e o trecho de antes e o de depois de cada mudança."""
    return paginas.listar(conexao, empresa)


@app.get("/api/indicadores", tags=["dashboard"])
def obter_indicadores(conexao: Leitura) -> list[dict]:
    return indicadores.listar_series(conexao)


@app.get("/api/escassez", tags=["dashboard"])
def obter_escassez(conexao: Leitura) -> list[dict]:
    """Faltas nos EUA de substâncias que também são manipuladas para animais."""
    return indicadores.listar_escassez(conexao)


@app.get("/api/vagas", tags=["dashboard"])
def obter_vagas(conexao: Leitura) -> dict:
    return {"vagas": vagas.listar(conexao), "buscas": vagas.BUSCAS}


class PedidoVaga(BaseModel):
    empresa_id: Annotated[int, Field(ge=1, lt=2**63)] | None = None
    cargo: str = Field(min_length=3, max_length=120, pattern=r"^[^\x00-\x1f]*\S[^\x00-\x1f]*$")
    cidade: str = Field(min_length=2, max_length=80, pattern=r"^[^\x00-\x1f]+$")
    uf: str = Field(pattern=r"^[A-Z]{2}$")
    publicada_em: date = Field(ge=date(2020, 1, 1))
    url: str = Field(max_length=500, pattern=r"^https?://[^\s\x00-\x1f]+$")


@app.post("/api/vagas", status_code=201, tags=["operação"])
def registrar_vaga(conexao: Gravacao, pedido: PedidoVaga) -> dict:
    return vagas.registrar(conexao, pedido.model_dump())


class PedidoVerificacao(BaseModel):
    situacao: Validacao
    nota: str = Field(default="", max_length=verificacao.LIMITE_NOTA, pattern=r"^[^\x00-\x1f]*$")


@app.post("/api/eventos/{evento_id}/verificacao", tags=["operação"])
def verificar_evento(conexao: Gravacao, evento_id: int, pedido: PedidoVerificacao) -> dict:
    """Registra o que uma pessoa concluiu sobre o acontecimento."""
    if not 0 < evento_id < 2**63 or not verificacao.registrar(
        conexao, evento_id, pedido.situacao, pedido.nota
    ):
        raise HTTPException(status_code=404, detail="Evento não encontrado.")
    return {"situacao": pedido.situacao}


class PedidoDecisao(BaseModel):
    chave: str = Field(min_length=3, max_length=200, pattern=r"^[^\x00-\x1f]+$")
    situacao: Literal["avaliar", "testar", "feito", "descartado"]
    nota: str = Field(default="", max_length=oportunidades.LIMITE_NOTA, pattern=r"^[^\x00-\x1f]*$")


@app.post("/api/oportunidades", tags=["operação"])
def decidir_oportunidade(conexao: Gravacao, pedido: PedidoDecisao) -> dict:
    """Registra o que uma pessoa decidiu sobre a oportunidade."""
    conexao.row_factory = dict_row
    if not oportunidades.decidir(
        conexao, carregar_catalogo()["temas"], pedido.chave, pedido.situacao, pedido.nota
    ):
        raise HTTPException(status_code=404, detail="Oportunidade não encontrada. Atualize a página.")
    return {"situacao": pedido.situacao}


# --- Coleta -----------------------------------------------------------------

_coleta_ativa = threading.Lock()


def _coletar_em_segundo_plano() -> None:
    try:
        executar_coleta()
    except ColetaEmAndamento:
        logger.info("Coleta ignorada: outra já está em andamento.")
    except Exception:
        logger.exception("A coleta foi interrompida")
        try:
            registrar_interrupcao()
        except psycopg.Error:
            logger.exception("Não foi possível registrar a interrupção")
    finally:
        _coleta_ativa.release()


@app.post("/api/coletas", status_code=202, tags=["operação"])
def iniciar_coleta(conexao: Leitura) -> dict:
    """Inicia a coleta em segundo plano. O andamento aparece em /api/resumo."""
    carregar_catalogo()  # Um catálogo com erro é avisado agora, e não depois, em segundo plano.
    # A coleta do Agendador roda em outro processo: só a trava do banco mostra que ela existe.
    if operacao.coletando(conexao) or not _coleta_ativa.acquire(blocking=False):
        raise HTTPException(status_code=409, detail="Já existe uma coleta em andamento.")
    threading.Thread(target=_coletar_em_segundo_plano, daemon=True).start()
    return {"status": "iniciada"}


# --- Análise no Claude Pro --------------------------------------------------

class PedidoExportacao(BaseModel):
    eventos: list[Annotated[int, Field(ge=1, lt=2**63)]] = Field(default=[], max_length=500)
    # Deixa o sistema escolher os eventos novos mais relevantes.
    automatico: bool = False


class PedidoImportacao(BaseModel):
    conteudo: str = Field(max_length=analise.LIMITE_IMPORTACAO)
    confirmar: bool = False


@app.post("/api/exportacoes", tags=["operação"])
def exportar(conexao: Gravacao, leitura: Leitura, pedido: PedidoExportacao) -> dict:
    """Gera o lote Markdown e marca os eventos como exportados."""
    eventos = (
        analise.selecionar_eventos(conexao)
        if pedido.automatico
        else pedido.eventos
    )
    tendencias = inteligencia.tendencias(leitura, carregar_catalogo().get("temas", []), 30)
    markdown, total = analise.exportar_lote(
        conexao, eventos, analise.descrever_tendencias(tendencias)
    )
    return {"markdown": markdown, "total": total}


@app.post("/api/importacoes", tags=["operação"])
def importar(conexao: Gravacao, pedido: PedidoImportacao) -> dict:
    """Confere o JSON do Claude; só grava quando 'confirmar' é verdadeiro."""
    return analise.importar_resultado(conexao, pedido.conteudo, pedido.confirmar)


# Por último: atende o dashboard em "/" sem encobrir as rotas acima.
app.mount("/", StaticFiles(directory=PASTA_ESTATICA, html=True), name="dashboard")
