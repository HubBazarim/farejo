"""Leitura das fontes públicas. Nenhuma função deste módulo acessa o banco."""

import hashlib
import io
import ipaddress
import json
import re
import socket
import tempfile
import time
import unicodedata
import xml.etree.ElementTree as ET
import zipfile
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from urllib.parse import parse_qsl, quote_plus, urlencode, urljoin, urlsplit, urlunsplit

import feedparser
import pymupdf
import requests
from bs4 import BeautifulSoup

AGENTE = "Mozilla/5.0 (compatible; Farejo/1.0)"
LIMITE_CONTEUDO = 100_000
LIMITE_DOWNLOAD = 60 * 1024 * 1024
LIMITE_XML = 400 * 1024 * 1024
TEMPO_MAXIMO_DOWNLOAD = 180
# Depois de semanas sem coleta, um feed é lido até aqui para alcançar a última leitura.
MAXIMO_DE_PAGINAS = 12
PAUSA_ENTRE_BUSCAS = 1
PAUSA_ENTRE_MATERIAS = 1

MESES = {
    nome: numero
    for numero, nome in enumerate(
        ("janeiro", "fevereiro", "marco", "abril", "maio", "junho", "julho",
         "agosto", "setembro", "outubro", "novembro", "dezembro"),
        start=1,
    )
}


class ErroColeta(Exception):
    """Falha esperada ao ler uma fonte, com mensagem própria para o usuário."""


@dataclass
class Item:
    titulo: str
    url: str
    conteudo: str = ""
    publicado_em: datetime | None = None
    # Busca detalhes do item; só é chamada quando ele ainda não está no banco.
    completar: Callable[["Item"], None] | None = None
    # Descarta o item se, depois de completado, a data continuar desconhecida.
    exige_data: bool = False
    # Identidade própria, para acontecimentos distintos com o mesmo título e endereço.
    chave: str = ""
    # Código do IBGE, quando o fato é uma mudança em loja de cidade conhecida.
    municipio: int | None = None
    # Dados para as fichas de estudo, de documento oficial e de processo do INPI.
    estudo: dict | None = None
    documento: dict | None = None
    processo: dict | None = None

    @property
    def hash_dedup(self) -> str:
        """SHA-256 da URL normalizada com o título sem acentos ou caixa."""
        base = f"{normalizar_url(self.url)}\n{normalizar_texto(self.titulo)}"
        if self.chave:
            base += f"\n{self.chave}"
        return hashlib.sha256(base.encode()).hexdigest()


# --- Normalização -----------------------------------------------------------

def normalizar_texto(texto: str) -> str:
    """Remove acentos, caixa e pontuação, preservando a separação de palavras."""
    sem_acento = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return " ".join(re.findall(r"[a-z0-9+]+", sem_acento.lower()))


def normalizar_url(url: str) -> str:
    """Descarta fragmento e parâmetros de rastreamento, que não mudam o conteúdo."""
    partes = urlsplit(url.strip())
    parametros = [
        (chave, valor)
        for chave, valor in parse_qsl(partes.query, keep_blank_values=True)
        if not chave.lower().startswith("utm_") and chave.lower() not in {"fbclid", "gclid"}
    ]
    return urlunsplit(
        ("https", partes.netloc.lower(), partes.path.rstrip("/"), urlencode(parametros), "")
    )


def limpar_html(trecho: str) -> str:
    if "<" not in trecho and "&" not in trecho:
        return " ".join(trecho.split())
    sopa = BeautifulSoup(trecho, "html.parser")
    for inutil in sopa(["script", "style"]):
        inutil.decompose()
    return " ".join(sopa.get_text(" ").split())


def contem_termo(texto: str, termos: list[str]) -> bool:
    """Procura palavras ou expressões inteiras, ignorando acentos e caixa."""
    alvo = f" {normalizar_texto(texto)} "
    return any(f" {normalizar_texto(termo)} " in alvo for termo in termos)


CPF_PONTUADO = re.compile(r"(?<![\d.])\d{3}\.\d{3}\.\d{3}-\d{2}(?!\d)")
# Junto de letras, barras ou outros números, pode ser parte de um endereço ou processo.
CPF_CORRIDO = re.compile(r"(?<![\w/.=-])\d{11}(?![\w/=-])")
CPF_OCULTO = "[CPF oculto]"


def ocultar_cpf(texto: str | None) -> str | None:
    """Troca números de CPF por um aviso. Sem pontuação, só os que têm dígito verificador válido."""
    if not texto:
        return texto
    texto = CPF_PONTUADO.sub(CPF_OCULTO, texto)
    return CPF_CORRIDO.sub(lambda a: CPF_OCULTO if _cpf_valido(a[0]) else a[0], texto)


def _cpf_valido(numero: str) -> bool:
    if len(set(numero)) == 1:
        return False
    for tamanho in (9, 10):
        soma = sum(int(n) * peso for n, peso in zip(numero, range(tamanho + 1, 1, -1)))
        if soma * 10 % 11 % 10 != int(numero[tamanho]):
            return False
    return True


def data_por_extenso(texto: str) -> datetime | None:
    """Extrai datas como '22 de novembro de 2010'. Não estima datas parciais."""
    achado = re.search(r"\b(\d{1,2})o? de ([a-z]+) de (\d{4})\b", normalizar_texto(texto))
    if not achado or achado[2] not in MESES:
        return None
    try:
        return datetime(int(achado[3]), MESES[achado[2]], int(achado[1]), tzinfo=UTC)
    except ValueError:
        return None


# --- Rede -------------------------------------------------------------------

def baixar(
    url: str,
    limite: int = LIMITE_DOWNLOAD,
    formulario: dict[str, str] | None = None,
    corpo: dict | None = None,
) -> bytes:
    """Baixa um endereço com limites de tempo e tamanho e até duas novas tentativas.

    'formulario' e 'corpo' (JSON) enviam uma busca por POST, para fontes que só respondem assim.
    """
    for espera in (3, 8, None):
        try:
            return _baixar_uma_vez(url, limite, formulario, corpo)
        except requests.HTTPError as erro:
            codigo = erro.response.status_code
            if codigo < 500 or espera is None:
                raise ErroColeta(f"A fonte respondeu HTTP {codigo}.") from erro
        except requests.RequestException as erro:
            if espera is None:
                raise ErroColeta("Não foi possível conectar à fonte.") from erro
        time.sleep(espera)
    raise AssertionError("inalcançável")


def _abrir(metodo: str, url: str, **envio) -> requests.Response:
    """Confere o endereço e cada redirecionamento, para nunca chegar à rede interna."""
    if not destino_publico(url):
        raise ErroColeta("O endereço da fonte não é permitido.")
    sessao = requests.Session()
    for _ in range(6):
        resposta = sessao.request(
            metodo, url, headers={"User-Agent": AGENTE}, timeout=(10, 40), stream=True,
            allow_redirects=False, **envio,
        )
        destino = sessao.get_redirect_target(resposta)
        if destino is None:
            return resposta
        resposta.close()
        url = urljoin(url, destino)
        if not destino_publico(url):
            raise ErroColeta("A fonte redirecionou para um endereço não permitido.")
        if resposta.status_code in (301, 302, 303):
            metodo, envio = "GET", {}
    raise ErroColeta("A fonte redirecionou vezes demais.")


def endereco_aceito(url: str) -> bool:
    """Confere só o texto do endereço, sem usar a rede. Vale para o arquivo de catálogo."""
    partes = urlsplit(url)
    nome = (partes.hostname or "").rstrip(".")
    if partes.scheme not in ("http", "https") or not nome or partes.username:
        return False
    try:
        return ipaddress.ip_address(nome).is_global
    except ValueError:
        return "." in nome and not nome.endswith((".localhost", ".local", ".internal"))


def destino_publico(url: str) -> bool:
    partes = urlsplit(url)
    if partes.scheme not in ("http", "https") or not partes.hostname:
        return False
    try:
        enderecos = socket.getaddrinfo(partes.hostname, None)
    except OSError as erro:
        # Sem internet ou site fora do ar: é falha de conexão, e vale tentar de novo.
        raise requests.ConnectionError("Endereço não encontrado.") from erro
    return all(ipaddress.ip_address(e[4][0].split("%")[0]).is_global for e in enderecos)


def _baixar_uma_vez(
    url: str, limite: int, formulario: dict[str, str] | None, corpo: dict | None
) -> bytes:
    inicio = time.monotonic()
    with _abrir(
        "POST" if formulario or corpo else "GET", url, data=formulario, json=corpo
    ) as resposta:
        resposta.raise_for_status()
        dados = bytearray()
        for bloco in resposta.iter_content(64 * 1024):
            dados += bloco
            if len(dados) > limite:
                raise ErroColeta("O arquivo da fonte excede o tamanho permitido.")
            if time.monotonic() - inicio > TEMPO_MAXIMO_DOWNLOAD:
                raise ErroColeta("A fonte demorou demais para responder.")
    return bytes(dados)


def baixar_inicio(url: str, limite: int) -> bytes:
    """Lê só o começo de uma página muito grande."""
    try:
        with _abrir("GET", url) as resposta:
            resposta.raise_for_status()
            dados = bytearray()
            for bloco in resposta.iter_content(64 * 1024):
                dados += bloco
                if len(dados) >= limite:
                    break
    except requests.RequestException as erro:
        raise ErroColeta("Não foi possível ler a página.") from erro
    return bytes(dados)


# --- Feeds RSS e Atom -------------------------------------------------------

def coletar_feed(fonte: dict, desde: date | None) -> list[Item]:
    """Lê as páginas configuradas e segue além delas até alcançar a última leitura."""
    itens: list[Item] = []
    vistos: set[str] = set()
    for pagina in range(1, MAXIMO_DE_PAGINAS + 1):
        datas = [item.publicado_em.date() for item in itens if item.publicado_em]
        alcancou = desde is None or not datas or min(datas) <= desde
        if pagina > fonte.get("paginas", 1) and alcancou:
            break
        # "paged" é a paginação padrão dos feeds do WordPress.
        url = fonte["url"] if pagina == 1 else f"{fonte['url']}?paged={pagina}"
        try:
            lidos = [item for item in ler_feed(baixar(url)) if item.url not in vistos]
        except ErroColeta:
            if pagina == 1:
                raise
            break  # O feed tem menos páginas do que o máximo configurado.
        if not lidos:
            break  # O site ignora a paginação e devolve sempre a mesma página.
        itens += lidos
        vistos |= {item.url for item in lidos}
    return _abrir_materias(itens, fonte)


def _abrir_materias(itens: list[Item], fonte: dict) -> list[Item]:
    """Quando o feed só traz um trecho e o site permite, a matéria é lida na própria página."""
    if seletor := fonte.get("texto_em"):
        for item in itens:
            item.completar = lambda item: completar_materia(item, seletor)
    return itens


def completar_materia(item: Item, seletor: str) -> None:
    time.sleep(PAUSA_ENTRE_MATERIAS)
    aplicar_materia(item, baixar(item.url), seletor)


def aplicar_materia(item: Item, dados: bytes, seletor: str) -> None:
    """Troca o trecho do feed pelo texto da matéria, sem comentários nem botões."""
    corpo = BeautifulSoup(dados, "html.parser").select_one(seletor)
    for inutil in corpo.select("script, style, form, button, [class*=comment]") if corpo else ():
        inutil.decompose()
    texto = " ".join(corpo.get_text(" ").split()) if corpo else ""
    if len(texto) < len(item.conteudo):
        raise ErroColeta("A página da matéria mudou de formato.")
    item.conteudo = texto


def coletar_busca(fonte: dict, desde: date | None) -> list[Item]:
    """Busca do próprio site, em feed, por cada empresa. Só fica o que cita uma delas."""
    itens: dict[str, Item] = {}
    for posicao, termo in enumerate(fonte["buscas"]):
        if posicao:
            time.sleep(PAUSA_ENTRE_BUSCAS)
        for item in ler_busca(baixar(f"{fonte['url']}?s={quote_plus(termo)}&feed=rss2")):
            if contem_termo(f"{item.titulo} {item.conteudo}", fonte["termos_concorrentes"]):
                itens.setdefault(item.url, item)
    return _abrir_materias(list(itens.values()), fonte)


def ler_busca(dados: bytes) -> list[Item]:
    """Uma busca sem resultado devolve um feed válido e vazio, e não um erro."""
    if not re.search(rb"<rss|<feed", dados[:2_000]):
        raise ErroColeta("A busca do site mudou de formato.")
    return ler_feed(dados)


def ler_feed(dados: bytes) -> list[Item]:
    feed = feedparser.parse(dados)
    if feed.bozo and not feed.entries:
        raise ErroColeta("O conteúdo recebido não é um feed válido.")

    itens = []
    for entrada in feed.entries:
        # Alguns feeds entregam a marcação CDATA como se fosse texto.
        titulo = limpar_html(re.sub(r"<!\[CDATA\[|\]\]>", "", entrada.get("title", "")))
        url = entrada.get("link", "")
        if not titulo or not url.lower().startswith(("http://", "https://")):
            continue
        corpo = entrada["content"][0]["value"] if entrada.get("content") else ""
        corpo = re.sub(r"<!\[CDATA\[|\]\]>", "", corpo or entrada.get("summary", ""))
        data = entrada.get("published_parsed") or entrada.get("updated_parsed")
        itens.append(
            Item(
                titulo=titulo,
                url=url,
                # O WordPress acrescenta uma assinatura em inglês ao fim de cada resumo.
                conteudo=re.sub(
                    r"\s*The post .{1,400} appeared first on .{1,200}$",
                    "",
                    limpar_html(corpo),
                ),
                publicado_em=datetime(*data[:6], tzinfo=UTC) if data else None,
            )
        )
    return itens


# --- MAPA -------------------------------------------------------------------

def coletar_mapa(fonte: dict, desde: date | None) -> list[Item]:
    return ler_mapa(baixar(fonte["url"]), fonte["url"])


def ler_mapa(dados: bytes, url_pagina: str) -> list[Item]:
    """Lista os documentos publicados dentro da pasta de ofícios do MAPA."""
    pagina = BeautifulSoup(dados, "html.parser").find(id="content")
    if pagina is None:
        raise ErroColeta("A página do MAPA mudou de estrutura.")

    itens: dict[str, Item] = {}
    prefixo = url_pagina.rstrip("/") + "/"
    for link in pagina.find_all("a", href=True):
        url = urljoin(prefixo, link["href"])
        titulo = " ".join(link.get_text(" ").split())
        titulo = re.sub(r"\bn\s+[oº°]\s+", "nº ", titulo)
        if not url.startswith(prefixo) or ".pdf" not in url.lower():
            continue
        if len(titulo) < 8:
            # O site às vezes divide o link em pedaços; o nome do arquivo é completo.
            arquivo = url.removeprefix(prefixo).lower().split(".pdf")[0]
            titulo = re.sub(r"[-_]+", " ", arquivo).strip().capitalize()
        itens.setdefault(
            url,
            Item(
                titulo=titulo,
                url=url,
                publicado_em=data_por_extenso(titulo),
                completar=completar_oficio,
            ),
        )
    if not itens:
        raise ErroColeta("Nenhum documento encontrado na página do MAPA.")
    return list(itens.values())


# O SEI insere a assinatura onde a página termina: o ofício pode continuar depois dela.
ASSINATURAS_SEI = re.compile(
    r"Documento assinado eletronicamente por .{1,400}?(?:de 13 de novembro de 2020 ?\.|$)"
    r"|A autenticidade deste documento pode ser conferida .{1,400}?CRC [0-9A-F]{6,8} ?\.?"
)


def completar_oficio(item: Item) -> None:
    aplicar_texto_oficio(item, ler_pdf(baixar(item.url.removesuffix("/view"))))


def aplicar_texto_oficio(item: Item, texto: str) -> None:
    """Acrescenta assunto, data da assinatura e texto, quando o PDF os traz."""
    assinaturas = re.findall(
        r"assinado eletronicamente por.{1,200}?, em (\d{2}/\d{2}/\d{4})", texto
    )
    if assinaturas and item.publicado_em is None:
        datas = [datetime.strptime(data, "%d/%m/%Y") for data in assinaturas]
        item.publicado_em = max(datas).replace(tzinfo=UTC)

    # O cabeçalho institucional e as assinaturas não informam nada útil.
    texto = " ".join(ASSINATURAS_SEI.sub(" ", texto).split())
    assunto = re.search(
        r"Assunto:\s*(.+?)(?=\s+(?:Prezad|Senhor|Car[oa]s?\b|Em virtude|\d{1,2}\.\s+[A-Z])|$)",
        texto,
    )
    if assunto:
        texto = texto[assunto.start() :]
        if assunto[1].lower() not in item.titulo.lower():
            item.titulo = f"{item.titulo}: {assunto[1][:300].rstrip('. ')}"
    item.conteudo = texto


def ler_pdf(dados: bytes) -> str:
    """Extrai o texto; devolve vazio se não for PDF ou se for só imagem."""
    if not dados.startswith(b"%PDF"):
        return ""
    try:
        with pymupdf.open(stream=dados, filetype="pdf") as documento:
            texto = " ".join(pagina.get_text() for pagina in documento)
    except (pymupdf.FileDataError, RuntimeError, ValueError):
        return ""
    return " ".join(texto.split())


# --- Propostas de norma e consultas públicas --------------------------------

def coletar_consultas(fonte: dict, desde: date | None) -> list[Item]:
    """Consultas do ano. No começo do ano, lê também as do ano anterior, ainda abertas."""
    hoje = date.today()
    itens = ler_consultas(baixar(f"{fonte['url']}/{hoje.year}"), hoje) if hoje.month > 3 else []
    if hoje.month <= 3:
        itens = ler_consultas(baixar(f"{fonte['url']}/{hoje.year - 1}"), hoje)
        try:
            itens += ler_consultas(baixar(f"{fonte['url']}/{hoje.year}"), hoje)
        except ErroColeta:
            pass  # A página do ano só é criada com a primeira consulta.
    return itens


def ler_consultas(dados: bytes, hoje: date) -> list[Item]:
    itens = []
    for bloco in BeautifulSoup(dados, "html.parser").select("article.tileItem"):
        link, resumo = bloco.select_one("a.url"), bloco.select_one(".description")
        if not link:
            continue
        titulo = " ".join(link.get_text(" ").split())
        periodo = " ".join(resumo.get_text(" ").split()) if resumo else ""
        datas = [
            date(int(ano), int(mes), int(dia))
            for dia, mes, ano in re.findall(r"(\d{2})[./](\d{2})[./](\d{4})", periodo)
        ]
        inicio, prazo = (datas + [None, None])[:2]
        aviso = ""
        if inicio and prazo and prazo < inicio:
            # Erro de digitação do órgão: não cabe ao Farejo adivinhar a data certa.
            aviso, prazo = " O término publicado é anterior ao início; confira na página.", None
        situacao = "nao_identificada"
        if prazo:
            situacao = "em_consulta" if prazo >= hoje else "consulta_encerrada"
        itens.append(
            Item(
                titulo=titulo,
                url=link["href"],
                conteudo=f"Consulta pública do MAPA. {periodo or 'Período não informado'}.{aviso}",
                publicado_em=datetime(inicio.year, inicio.month, inicio.day, tzinfo=UTC)
                if inicio else None,
                documento={"natureza": "consulta_publica", "situacao": situacao,
                           "inicio_em": inicio, "prazo_em": prazo},
            )
        )
    if not itens:
        raise ErroColeta("Nenhuma consulta encontrada na página do MAPA.")
    return itens


def coletar_atos(fonte: dict, desde: date | None) -> list[Item]:
    return ler_atos(baixar(fonte["url"]), fonte["url"])


def ler_atos(dados: bytes, url_pagina: str) -> list[Item]:
    """Minutas de norma sobre produtos veterinários abertas a contribuições."""
    pagina = BeautifulSoup(dados, "html.parser").find(id="content")
    if pagina is None:
        raise ErroColeta("A página do MAPA mudou de estrutura.")
    itens = []
    for linha in pagina.find_all("tr"):
        link = linha.find("a", href=True)
        if not link or not link["href"].startswith(url_pagina.rstrip("/") + "/"):
            continue
        titulo = " ".join(link.get_text(" ").split())
        data = re.search(r"(\d{2})/(\d{2})/(\d{4})", linha.get_text(" "))
        itens.append(
            Item(
                titulo=titulo,
                url=link["href"],
                publicado_em=datetime(int(data[3]), int(data[2]), int(data[1]), tzinfo=UTC)
                if data else None,
                completar=completar_ato,
                # A página não informa o prazo; por isso, a situação fica em aberto.
                documento={"natureza": "proposta" if contem_termo(titulo, ["minuta"])
                           else "nao_identificada", "situacao": "nao_identificada",
                           "inicio_em": None, "prazo_em": None},
            )
        )
    return itens  # Sem propostas em consulta, a página fica vazia, e isso não é falha.


def completar_ato(item: Item) -> None:
    item.conteudo = ler_pdf(baixar(item.url.removesuffix("/view"))) or (
        "O órgão publicou o documento sem texto pesquisável. É preciso abrir o arquivo para ler."
    )


# --- openFDA ----------------------------------------------------------------

def coletar_openfda(fonte: dict, desde: date | None) -> list[Item]:
    return ler_openfda(baixar(fonte["url"]))


def ler_openfda(dados: bytes) -> list[Item]:
    try:
        registros = json.loads(dados)["results"]
    except (ValueError, KeyError) as erro:
        raise ErroColeta("Resposta inesperada da openFDA.") from erro

    itens = []
    for registro in registros:
        numero = registro["recall_number"]
        itens.append(
            Item(
                titulo=f"Recall {numero}: {registro['recalling_firm']}",
                url=f'https://api.fda.gov/drug/enforcement.json?search=recall_number:"{numero}"',
                conteudo=(
                    f"Produto: {registro['product_description']} "
                    f"Motivo: {registro['reason_for_recall']} "
                    f"Classificação: {registro['classification']}. "
                    f"Situação: {registro['status']}."
                ),
                publicado_em=datetime.strptime(registro["report_date"], "%Y%m%d").replace(
                    tzinfo=UTC
                ),
            )
        )
    return itens


# --- Guias e propostas da FDA -------------------------------------------------

DIAS_DO_FEDERAL_REGISTER = 365
CAMPOS_DO_FEDERAL_REGISTER = (
    "document_number", "title", "type", "action", "comments_close_on", "publication_date",
    "effective_on", "dates", "abstract", "html_url", "docket_ids",
)
MESES_EM_INGLES = ("January February March April May June July August September October November"
                   " December").split()
PRAZO_EM_INGLES = re.compile(rf"\bby ({'|'.join(MESES_EM_INGLES)}) (\d{{1,2}}), (\d{{4}})")
# Depois do assunto, o título repete o tipo do documento, que o Farejo já diz em português.
FIM_DO_ASSUNTO = re.compile(
    r";\s*(?:(?:Revised )?Draft Guidance|Guidance for|Extension of Comment|Reopening of|Availability"
    r"|Agency Information Collection).*$", re.I | re.S)
PRORROGACAO = re.compile(r"\b(?:extension|reopening) of (?:the )?comment period", re.I)


def coletar_federal_register(fonte: dict, desde: date | None) -> list[Item]:
    """Um ano de documentos, sempre: uma prorrogação muda o prazo de outro já lido."""
    inicio = date.today() - timedelta(days=DIAS_DO_FEDERAL_REGISTER)
    parametros = [("conditions[publication_date][gte]", inicio.isoformat()), ("per_page", "1000"),
                  ("order", "newest"), *(("fields[]", campo) for campo in CAMPOS_DO_FEDERAL_REGISTER)]
    return ler_federal_register(baixar(f"{fonte['url']}&{urlencode(parametros)}"))


def ler_federal_register(dados: bytes) -> list[Item]:
    """Diário oficial dos EUA. Minuta é sempre proposta; guia final orienta e não obriga."""
    try:
        resposta = json.loads(dados)
        registros = resposta["results"]
        if resposta["count"] > len(registros):
            raise ErroColeta("O Federal Register devolveu só parte dos documentos.")
        lidos = [_ler_registro_da_fda(r) for r in registros
                 # Consulta sobre o tempo gasto em formulários, sem efeito na regra.
                 if not r["title"].startswith("Agency Information Collection")]
    except (ValueError, KeyError, TypeError) as erro:
        raise ErroColeta("Resposta inesperada do Federal Register.") from erro

    for extensao in (r for r in lidos if r["prorroga"]):
        originais = [r for r in lidos if r["processos"] & extensao["processos"] and not r["prorroga"]
                     and r["natureza"] in ("proposta", "consulta_publica")
                     and r["publicado"] < extensao["publicado"]]
        if originais and extensao["prazo"]:
            original = max(originais, key=lambda r: r["publicado"])
            original["prazo"] = max(original["prazo"] or extensao["prazo"], extensao["prazo"])
            # O prazo é da proposta; este documento só avisa que ele mudou.
            extensao["natureza"] = "comunicado"
    return [_item_da_fda(r) for r in lidos]


def _ler_registro_da_fda(r: dict) -> dict:
    titulo, acao = " ".join(r["title"].split()), r["action"] or ""
    publicado = date.fromisoformat(r["publication_date"])
    informado = r["comments_close_on"] and date.fromisoformat(r["comments_close_on"])
    prazo = informado
    if not prazo or prazo < publicado:
        # A API às vezes traz a data errada; o texto do próprio documento tem a certa.
        achado = PRAZO_EM_INGLES.search(" ".join((r["dates"] or "").split()))
        prazo = achado and date(int(achado[3]), MESES_EM_INGLES.index(achado[1]) + 1, int(achado[2]))
        if prazo and prazo < publicado:
            prazo = None

    prorroga = bool(PRORROGACAO.search(f"{acao} {titulo}"))
    if re.search(r"\bwithdraw", f"{acao} {titulo}", re.I) or "petition" in acao.lower():
        natureza, nome = "comunicado", "comunicado"
    elif re.search(r"\bdraft guidance", titulo, re.I):
        natureza, nome = "proposta", "minuta de guia"
    elif r["type"] == "Proposed Rule":
        natureza, nome = "proposta", "proposta de regra"
    elif re.search(r"\bguidance for", titulo, re.I):
        natureza, nome = "orientacao_tecnica", "guia"
    elif r["type"] == "Rule":
        natureza, nome = "norma", "regra"
    elif prazo:
        natureza, nome = "consulta_publica", "consulta"
    else:
        natureza, nome = "comunicado", "comunicado"
    return {
        "numero": r["document_number"], "assunto": FIM_DO_ASSUNTO.sub("", titulo), "url": r["html_url"],
        "publicado": publicado, "vigencia": r["effective_on"], "resumo": r["abstract"] or "",
        "processos": {p for d in r["docket_ids"] or [] for p in re.findall(r"FDA-[\w-]+", d)},
        "prazo": prazo, "prazo_publicado": prazo, "natureza": natureza,
        "nome": "prazo prorrogado" if prorroga else nome, "prorroga": prorroga,
    }


EFEITO_DO_DOCUMENTO = {
    "proposta": "É uma proposta: não obriga ninguém.",
    "consulta_publica": "É uma consulta: não obriga ninguém.",
    "orientacao_tecnica": "É um guia: mostra o que a FDA pensa hoje e não tem força de lei.",
}


def _item_da_fda(r: dict) -> Item:
    # O texto guarda o prazo da publicação. O atual fica na ficha, que muda com a prorrogação.
    partes = [
        f"Documento da FDA publicado em {r['publicado']:%d/%m/%Y}. Vale para os EUA, e não para o Brasil.",
        EFEITO_DO_DOCUMENTO.get(r["natureza"]),
        r["prazo_publicado"] and f"Prazo de comentários nesta publicação: {r['prazo_publicado']:%d/%m/%Y}.",
        r["vigencia"] and f"Data de vigência informada: {date.fromisoformat(r['vigencia']):%d/%m/%Y}.",
        r["processos"] and f"Processo em regulations.gov: {', '.join(sorted(r['processos']))}.",
        r["resumo"] and f"Resumo oficial, em inglês: {' '.join(r['resumo'].split())}",
    ]
    prazo = r["prazo"]
    situacao = "nao_identificada"
    if prazo and r["natureza"] in ("proposta", "consulta_publica"):
        situacao = "em_consulta" if prazo >= date.today() else "consulta_encerrada"
    return Item(
        titulo=f"FDA, {r['nome']}: {r['assunto']}", url=r["url"],
        conteudo=" ".join(parte for parte in partes if parte),
        publicado_em=datetime(r["publicado"].year, r["publicado"].month, r["publicado"].day, tzinfo=UTC),
        documento={"natureza": r["natureza"], "situacao": situacao, "numero": r["numero"],
                   "inicio_em": r["publicado"] if prazo else None, "prazo_em": prazo},
    )


# --- INPI -------------------------------------------------------------------

def coletar_inpi(fonte: dict, desde: date | None) -> list[Item]:
    """Lê as edições semanais de marcas ainda não processadas.

    'desde' é a data da última coleta bem-sucedida. A edição do próprio dia é
    relida, pois pode ter sido publicada depois daquela coleta.
    """
    itens: list[Item] = []
    for _, url in escolher_edicoes(baixar_edicoes(fonte["url"]), fonte, desde):
        itens += ler_marcas(baixar(url), url, fonte["termos_concorrentes"])
    return itens


def coletar_patentes(fonte: dict, desde: date | None) -> list[Item]:
    """Pedidos e concessões de patentes de medicamentos com uso em animais."""
    itens: list[Item] = []
    for data, url in escolher_edicoes(baixar_edicoes(fonte["url"], "P"), fonte, desde):
        itens += ler_patentes(baixar(url), url, data)
    return itens


def escolher_edicoes(
    edicoes: list[tuple[date, str]], fonte: dict, desde: date | None
) -> list[tuple[date, str]]:
    """Na primeira leitura, só as mais novas; depois, todas desde a última coleta."""
    if desde is None:
        return edicoes[: fonte.get("edicoes", 4)]
    return [edicao for edicao in edicoes if edicao[0] >= desde]


# Publicação do pedido, entrada no país, deferimento e concessão.
DESPACHOS_PATENTE = ("1.3", "3.1", "3.2", "9.1", "16.1")
USO_ANIMAL = re.compile(
    r"\b(veterinari\w*|anima(?:l|is)|caes|cao|gatos?|canin\w+|felin\w+|equin\w+|cavalos?|pets?)\b"
)
# Classe A23K: alimentos para animais. Ela sozinha não basta, porque um remédio também pode citá-la.
CLASSE_RACAO = "A23K"
RACAO = re.compile(r"\b(racao|racoes|zootecnic[oa]s?)\b")
ALIMENTO = re.compile(r"\b(aliment\w*|dietas?|nutricion\w*|digestibilidade)\b")
MEDICAMENTO = re.compile(r"\b(medicament|farmaceutic|veterinari|\w*parasit|vacina)")


def e_de_racao(titulo: str, classes: list[str]) -> bool:
    """Ração e aditivo de ração não interessam a uma farmácia; na dúvida, a patente fica."""
    texto = normalizar_texto(titulo)
    if MEDICAMENTO.search(texto):
        return False
    com_classe = any(c.startswith(CLASSE_RACAO) for c in classes)
    return bool(classes and classes[0].startswith(CLASSE_RACAO) or RACAO.search(texto)
                or com_classe and ALIMENTO.search(texto))


def ler_patentes(dados: bytes, url: str, data: date) -> list[Item]:
    try:
        with zipfile.ZipFile(io.BytesIO(dados)) as pacote:
            interno = next(i for i in pacote.infolist() if i.filename.lower().endswith(".xml"))
            if interno.file_size > LIMITE_XML:
                raise ErroColeta("O XML do INPI excede o tamanho permitido.")
            raiz = ET.fromstring(pacote.read(interno))
    except (zipfile.BadZipFile, StopIteration, ET.ParseError) as erro:
        raise ErroColeta("O arquivo do INPI está corrompido ou mudou de formato.") from erro

    itens = []
    for despacho in raiz.iter("despacho"):
        titulo = (despacho.findtext(".//titulo[@inid='54']") or "").strip()
        classes = [c.text or "" for c in despacho.iter("classificacao-internacional")]
        if (
            despacho.findtext("codigo") not in DESPACHOS_PATENTE
            or not any(c.startswith(("A61K", "A61D", "A61P")) for c in classes)
            or not USO_ANIMAL.search(normalizar_texto(titulo))
            or e_de_racao(titulo, classes)
        ):
            continue
        numero = despacho.findtext(".//numero") or "sem número"
        situacao = despacho.findtext("titulo") or ""
        titulares = ", ".join(
            t.findtext("nome-completo") or "" for t in despacho.iter("titular")
        )
        itens.append(
            Item(
                titulo=f"Patente {numero}: {titulo.capitalize()}",
                url=f"{url}#{numero.replace(' ', '')}",
                conteudo=(
                    f"Situação: {situacao}. Titular: {titulares or 'não informado'}. "
                    f"Classificação: {', '.join(classes)}."
                ),
                publicado_em=datetime(data.year, data.month, data.day, tzinfo=UTC),
                processo={"tipo": "patente", "numero": numero, "nome": titulo.capitalize(),
                          "titulares": titulares or None, "classes": classes,
                          "situacao": situacao or None},
            )
        )
    return itens


def baixar_edicoes(url: str, prefixo: str = "RM") -> list[tuple[date, str]]:
    """O INPI às vezes devolve a página sem a tabela; uma nova tentativa costuma bastar."""
    try:
        return listar_edicoes(baixar(url), url, prefixo)
    except ErroColeta:
        time.sleep(5)
        return listar_edicoes(baixar(url), url, prefixo)


def listar_edicoes(
    dados: bytes, url_pagina: str, prefixo: str = "RM"
) -> list[tuple[date, str]]:
    """Devolve (data, URL do ZIP), da edição mais nova para a mais antiga."""
    edicoes = []
    for linha in BeautifulSoup(dados, "html.parser").find_all("tr"):
        link = linha.find("a", href=re.compile(rf"/{prefixo}\d+\.zip$"))
        data = re.search(r"\b\d{4}-\d{2}-\d{2}\b", linha.get_text(" "))
        if link and data:
            edicoes.append((date.fromisoformat(data[0]), urljoin(url_pagina, link["href"])))
    if not edicoes:
        raise ErroColeta("Nenhuma edição encontrada na página do INPI.")
    return sorted(edicoes, reverse=True)


def ler_marcas(dados: bytes, url: str, termos: list[str]) -> list[Item]:
    """Seleciona processos de concorrentes ou de manipulação veterinária."""
    try:
        with zipfile.ZipFile(io.BytesIO(dados)) as pacote:
            interno = next(i for i in pacote.infolist() if i.filename.lower().endswith(".xml"))
            if interno.file_size > LIMITE_XML:
                raise ErroColeta("O XML do INPI excede o tamanho permitido.")
            with tempfile.TemporaryFile() as temporario, pacote.open(interno) as origem:
                while bloco := origem.read(1024 * 1024):
                    temporario.write(bloco)
                temporario.seek(0)
                return list(_filtrar_processos(temporario, url, termos))
    except (zipfile.BadZipFile, StopIteration, ET.ParseError, ValueError) as erro:
        raise ErroColeta("O arquivo do INPI está corrompido ou mudou de formato.") from erro


def _filtrar_processos(arquivo, url: str, termos: list[str]) -> Iterator[Item]:
    publicado_em = None
    for evento, elemento in ET.iterparse(arquivo, events=("start", "end")):
        if evento == "start":
            if elemento.tag == "revista":
                publicado_em = datetime.strptime(elemento.get("data", ""), "%d/%m/%Y").replace(
                    tzinfo=UTC
                )
            continue
        if elemento.tag != "processo":
            continue

        marca = (elemento.findtext("marca/nome") or "").strip()
        titulares = ", ".join(
            t.get("nome-razao-social", "") for t in elemento.iter("titular")
        )
        especificacao = "; ".join(e.text or "" for e in elemento.iter("especificacao"))

        if contem_termo(f"{marca} | {titulares}", termos) or _manipulacao_veterinaria(
            especificacao
        ):
            numero = elemento.get("numero")
            despachos = "; ".join(d.get("nome", "") for d in elemento.iter("despacho"))
            classes = ", ".join(
                c.get("codigo", "") for c in elemento.iter("classe-nice")
            )
            yield Item(
                titulo=f"Marca {marca or f'de {titulares}'} (processo {numero}): {despachos}",
                url=f"{url}#processo-{numero}",
                conteudo=(
                    f"Titular: {titulares or 'não informado'}. Despacho: {despachos}. "
                    f"Classe Nice: {classes or 'não informada'}. "
                    f"Especificação: {especificacao or 'não informada'}"
                ),
                publicado_em=publicado_em,
                processo={"tipo": "marca", "numero": numero, "nome": marca or None,
                          "titulares": titulares or None,
                          "classes": classes.split(", ") if classes else [],
                          "situacao": despachos or None},
            )
        elemento.clear()


def _manipulacao_veterinaria(especificacao: str) -> bool:
    """Exige os dois conceitos no mesmo item da especificação, evitando ruído."""
    return any(
        "manipula" in trecho and ("veterinari" in trecho or "farmac" in trecho and "anima" in trecho)
        for trecho in map(normalizar_texto, especificacao.split(";"))
    )


# --- PubMed -----------------------------------------------------------------

def coletar_pubmed(fonte: dict, desde: date | None) -> list[Item]:
    """Estudos do último ano que atendem à busca do catálogo."""
    consulta = urlencode({
        "db": "pubmed", "retmode": "json", "sort": "date", "datetype": "edat",
        "reldate": 365, "retmax": fonte.get("maximo", 30), "term": fonte["busca"],
    })
    try:
        ids = json.loads(baixar(f"{fonte['url']}esearch.fcgi?{consulta}"))["esearchresult"]["idlist"]
    except (ValueError, KeyError) as erro:
        raise ErroColeta("Resposta inesperada do PubMed.") from erro
    if not ids:
        return []
    return ler_pubmed(
        baixar(f"{fonte['url']}efetch.fcgi?db=pubmed&retmode=xml&id={','.join(ids)}")
    )


def ler_pubmed(dados: bytes) -> list[Item]:
    try:
        raiz = ET.fromstring(dados)
    except ET.ParseError as erro:
        raise ErroColeta("Resposta inesperada do PubMed.") from erro
    itens = []
    for artigo in raiz.iter("PubmedArticle"):
        numero = artigo.findtext("MedlineCitation/PMID")
        no_titulo = artigo.find(".//ArticleTitle")
        titulo = " ".join("".join(no_titulo.itertext()).split()) if no_titulo is not None else ""
        if not numero or not titulo:
            continue
        resumo = " ".join(
            " ".join("".join(parte.itertext()).split()) for parte in artigo.iter("AbstractText")
        )
        entrada = artigo.find(".//PubMedPubDate[@PubStatus='pubmed']")
        publicado = None
        if entrada is not None:
            ano, mes, dia = (int(entrada.findtext(c) or 1) for c in ("Year", "Month", "Day"))
            publicado = datetime(ano, mes, dia, tzinfo=UTC)
        itens.append(
            Item(
                titulo=titulo,
                url=f"https://pubmed.ncbi.nlm.nih.gov/{numero}/",
                conteudo=f"Revista: {artigo.findtext('.//Journal/Title') or 'não informada'}. "
                         f"{resumo}".strip(),
                publicado_em=publicado,
                estudo=_ler_estudo(artigo, numero),
            )
        )
    return itens


# Frases em que os autores falam das limitações do próprio estudo, e não do assunto estudado.
LIMITACAO_NO_TEXTO = re.compile(
    r"\b(?:study limitations"
    r"|limitations? (?:of|to|in) (?:this|our|the|the present|the current) (?:study|trial|work|research)"
    r"|(?:main|major|key|primary|important) limitations? (?:include|was|were|is|are)"
    r"|(?:this|our) (?:study|trial) (?:is|was) limited by)\b",
    re.IGNORECASE,
)


def _ler_limitacoes(partes: list[tuple[str, str, str]]) -> str | None:
    """A seção de limitações do resumo ou, sem ela, as frases que tratam disso."""
    secao = [texto for rotulo, _, texto in partes if "LIMITATION" in rotulo]
    if not secao:
        secao = [
            frase for *_, texto in partes for frase in re.split(r"(?<=[.!?])\s+(?=[A-Z])", texto)
            if LIMITACAO_NO_TEXTO.search(frase)
        ]
    return " ".join(secao) or None


def _ler_estudo(artigo: ET.Element, numero: str) -> dict:
    """Ficha bibliográfica. O que o PubMed não informa fica vazio."""
    def textos(caminho: str) -> list[str]:
        achados = (" ".join("".join(no.itertext()).split()) for no in artigo.iterfind(caminho))
        return list(dict.fromkeys(texto for texto in achados if texto))

    # Só o resumo original: o PubMed guarda as traduções à parte, em "OtherAbstract".
    partes = [
        ((parte.get("Label") or "").upper(), parte.get("NlmCategory") or "",
         " ".join("".join(parte.itertext()).split()))
        for parte in artigo.iterfind("MedlineCitation/Article/Abstract/AbstractText")
    ]

    def secao(categoria: str) -> str | None:
        # O PubMed classifica as limitações como conclusão; aqui elas têm campo próprio.
        return " ".join(texto for rotulo, tipo, texto in partes
                        if tipo == categoria and "LIMITATION" not in rotulo) or None

    autores = [
        " ".join(filter(None, (autor.findtext("ForeName"), autor.findtext("LastName"))))
        or autor.findtext("CollectiveName") or ""
        for autor in artigo.iterfind("MedlineCitation/Article/AuthorList/Author")
    ]
    return {
        "pmid": numero,
        "doi": next(iter(textos("PubmedData/ArticleIdList/ArticleId[@IdType='doi']")), None),
        "revista": artigo.findtext(".//Journal/Title"),
        "autores": [autor for autor in autores if autor],
        "instituicao": next(iter(textos(".//AffiliationInfo/Affiliation")), None),
        "tipos": textos(".//PublicationType"),
        "descritores": textos(".//MeshHeading/DescriptorName"),
        "objetivo": secao("OBJECTIVE"),
        "metodologia": secao("METHODS"),
        "resultados": secao("RESULTS"),
        "conclusao": secao("CONCLUSIONS"),
        "limitacoes": _ler_limitacoes(partes),
    }


# --- Páginas de sites -------------------------------------------------------

def coletar_sitemap(fonte: dict, desde: date | None) -> list[Item]:
    """Páginas novas ou alteradas, pelo mapa do site que a própria empresa publica."""
    inicio = desde or date.today() - timedelta(days=fonte.get("dias", 90))
    if "partes" not in fonte:
        return ler_sitemap(baixar(fonte["url"]), fonte, inicio)
    # Site grande: o mapa principal aponta para vários menores. Lê só os alterados no período.
    itens = [
        item for parte in ler_indice(baixar(fonte["url"]), fonte, inicio)
        for item in ler_sitemap(baixar(parte), fonte, inicio)
    ]
    return itens[: fonte.get("maximo", 12)]


def ler_indice(dados: bytes, fonte: dict, inicio: date) -> list[str]:
    try:
        raiz = ET.fromstring(dados)
    except ET.ParseError as erro:
        raise ErroColeta("O mapa do site mudou de formato.") from erro
    partes = [
        ((no.findtext("{*}loc") or "").strip(), (no.findtext("{*}lastmod") or "")[:10])
        for no in raiz.findall("{*}sitemap")
    ]
    partes = [(url, alterada) for url, alterada in partes
              if _site(url) == _site(fonte["url"]) and fonte["partes"] in url]
    if not partes:
        raise ErroColeta("O mapa do site mudou de formato.")
    return [url for url, alterada in partes if not alterada or alterada >= inicio.isoformat()]


def ler_sitemap(dados: bytes, fonte: dict, inicio: date) -> list[Item]:
    try:
        raiz = ET.fromstring(dados)
    except ET.ParseError as erro:
        raise ErroColeta("O mapa do site mudou de formato.") from erro
    site = _site(fonte["url"])
    paginas = []
    for no in raiz.findall("{*}url"):
        url = (no.findtext("{*}loc") or "").strip()
        # O mapa só pode apontar para o próprio site, nunca para a rede interna.
        if _site(url) != site:
            continue
        alterada = (no.findtext("{*}lastmod") or "")[:10]
        titulo = re.sub(r"[-_]+", " ", urlsplit(url).path.rstrip("/").rsplit("/", 1)[-1]).strip()
        if not titulo or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", alterada):
            continue
        if date.fromisoformat(alterada) < inicio or not _palavras_permitem(titulo, fonte):
            continue
        paginas.append((alterada, url, titulo.capitalize()))
    paginas.sort(reverse=True)
    return [
        # A data do mapa é a da última edição, não a da publicação.
        Item(titulo=titulo, url=url, completar=completar_pagina, exige_data=True)
        for _, url, titulo in paginas[: fonte.get("maximo", 12)]
    ]


def _site(url: str) -> str:
    return (urlsplit(url).hostname or "").removeprefix("www.")


def coletar_pagina(fonte: dict, desde: date | None) -> list[Item]:
    """Uma página específica acompanhada por ser relevante, como um aviso de recall."""
    item = Item(titulo=fonte["titulo"], url=fonte["url"])
    completar_pagina(item)
    item.titulo = fonte["titulo"]
    if not item.conteudo:
        raise ErroColeta("A página acompanhada está vazia ou mudou de formato.")
    return [item]


def completar_pagina(item: Item) -> None:
    aplicar_pagina(item, baixar(item.url))


def aplicar_pagina(item: Item, dados: bytes) -> None:
    sopa = BeautifulSoup(dados, "html.parser")
    data = sopa.find("meta", property="article:published_time")
    achado = re.search(
        r'"datePublished"\s*:\s*"(\d{4}-\d{2}-\d{2})', dados.decode("utf-8", "replace")
    )
    publicado = (data.get("content", "") if data else "")[:10] or (achado[1] if achado else "")
    if not publicado:
        # Sem marcação própria, vale uma data que esteja sozinha no campo de data da página.
        campos = (no.get_text(strip=True) for no in sopa.select("time, .date"))
        visivel = next((c for c in campos if re.fullmatch(r"\d{2}/\d{2}/\d{4}", c)), "")
        publicado = "-".join(reversed(visivel.split("/")))
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", publicado):
        try:
            item.publicado_em = datetime.fromisoformat(publicado).replace(tzinfo=UTC)
        except ValueError:
            pass  # Uma data impossível, como 31/02, vale o mesmo que nenhuma.
    for inutil in sopa(["script", "style", "svg", "nav", "header", "footer", "form", "noscript"]):
        inutil.decompose()
    cabecalho = sopa.find("h1")
    if cabecalho:
        titulo = " ".join(cabecalho.get_text(" ").split())
        if titulo:
            item.titulo = titulo
        # Tudo que vem antes do título principal é menu.
        texto = " ".join(t.strip() for t in cabecalho.find_all_next(string=True) if t.strip())
        item.conteudo = " ".join(texto.split())


COLETORES: dict[str, Callable[[dict, date | None], list[Item]]] = {
    "feed": coletar_feed,
    "busca": coletar_busca,
    "mapa": coletar_mapa,
    "consultas": coletar_consultas,
    "atos": coletar_atos,
    "openfda": coletar_openfda,
    "federal_register": coletar_federal_register,
    "inpi": coletar_inpi,
    "patentes": coletar_patentes,
    "pubmed": coletar_pubmed,
    "sitemap": coletar_sitemap,
    "pagina": coletar_pagina,
}


# --- Relevância -------------------------------------------------------------

def item_relevante(item: Item, fonte: dict, idade_maxima_dias: int) -> bool:
    limite = datetime.now(UTC) - timedelta(days=idade_maxima_dias)
    if item.publicado_em:
        if item.publicado_em < limite:
            return False
    else:
        # Sem data completa, só descarta quando o título cita apenas anos antigos.
        anos = [int(ano) for ano in re.findall(r"(?<!\d)20\d{2}(?!\d)", item.titulo)]
        if anos and max(anos) < limite.year:
            return False

    # No blog de uma farmácia, todo texto fala em manipulação: só o título diz o assunto.
    texto = item.titulo if fonte.get("so_titulo") else f"{item.titulo} {item.conteudo}"
    return _palavras_permitem(texto, fonte, item.titulo)


def _palavras_permitem(texto: str, fonte: dict, titulo: str | None = None) -> bool:
    """Exige uma das palavras-chave e nenhuma das excluídas (procuradas no título)."""
    if contem_termo(titulo or texto, fonte.get("palavras_excluidas", [])):
        return False
    palavras = fonte.get("palavras_chave")
    return not palavras or contem_termo(texto, palavras)
