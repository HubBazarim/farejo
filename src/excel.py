"""Monta arquivos .xlsx com um padrão único: capa, tabelas com filtro, formatos e links.

Nenhum texto vira fórmula: o que veio de fora é gravado sempre como texto. Este módulo não
conhece o banco; quem decide o conteúdo é 'planilhas.py'.

O destino principal é o Google Planilhas. Por isso só entram recursos que ele também lê: nada de
barras dentro das células, fontes do Windows ou rótulos ajustados um a um nos gráficos.
"""

import math
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from io import BytesIO
from zoneinfo import ZoneInfo

from openpyxl import Workbook
from openpyxl.cell import Cell
from openpyxl.chart import BarChart, Reference
from openpyxl.chart.label import DataLabelList
from openpyxl.chart.shapes import GraphicalProperties
from openpyxl.formatting.rule import CellIsRule, ColorScaleRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.hyperlink import Hyperlink
from openpyxl.worksheet.pagebreak import Break
from openpyxl.worksheet.table import Table, TableStyleInfo
from openpyxl.worksheet.worksheet import Worksheet

FUSO = ZoneInfo("America/Sao_Paulo")
TIPO_XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

# As mesmas cores do dashboard.
GRAFITE, CARVAO, MARCA = "181B1E", "2A3036", "C2AE7E"
TEXTO, SUAVE, LINHA = "1F2428", "6D757D", "D5D9DC"
CORES = {
    "expansao": "16B3A2", "concorrencia": "F0761A", "regulatorio": "3B7FE0", "inovacao": "A06EF0",
    "financeiro": "3F9A48", "alerta": "E04A52", "geral": "B9901F", "neutro": "6D757D",
}
# Tom mais forte da escala de cada área, claro o bastante para o número continuar legível.
CLAROS = {
    "expansao": "8FD9D0", "concorrencia": "FBC08F", "regulatorio": "A9C8F5",
    "inovacao": "D3BDF8", "financeiro": "A5D3AA",
}
# Fundo e texto das situações, com contraste para leitura e impressão.
TONS = {
    "bom": ("DDF1DF", "1E5B26"), "atencao": ("FCE8C8", "7A4A00"), "ruim": ("FADADC", "8F1F27"),
    "neutro": ("E8EBED", "454C53"), "forte": ("F0761A", "1A0D02"),
}
FORMATOS = {
    "inteiro": "#,##0", "decimal": "#,##0.0", "decimal2": "#,##0.00", "reais": '"R$" #,##0',
    "reais2": '"R$" #,##0.00', "porcento": "0.0%", "variacao": "+0.0%;-0.0%;0.0%",
    "ano": "0", "data": "dd/mm/yyyy", "datahora": "dd/mm/yyyy hh:mm",
}
# Ausência de dado aparece escrita: célula vazia pareceria zero ou esquecimento.
AUSENTES = {"data": "Sem data", "datahora": "Sem data", "texto": "", "link": "", "centro": ""}
SEM_DADO = "Sem dado"

LIMITE_DA_CELULA = 32_767
LIMITE_DO_LINK = 2_000
LINHAS_NO_MAXIMO = 7
CABECALHO = 5
COLUNAS_DA_CAPA = 8
FONTE = "Arial"  # Existe no Google Planilhas e no Excel.

_ILEGAIS = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")
_ENDERECO = re.compile(r"https?://[^\s\"<>]+", re.IGNORECASE)
_BORDA = Border(bottom=Side(style="thin", color=LINHA))


@dataclass(frozen=True)
class Link:
    texto: str
    url: str | None


@dataclass(frozen=True)
class Coluna:
    nome: str
    largura: int = 16
    tipo: str = "texto"


def limpar(texto: str) -> str:
    """Tira o que o formato .xlsx não aceita e respeita o limite de uma célula."""
    limpo = _ILEGAIS.sub(" ", texto)
    return limpo if len(limpo) <= LIMITE_DA_CELULA else limpo[:LIMITE_DA_CELULA - 1] + "…"


def escrever(celula: Cell, valor: object) -> None:
    """Grava o valor com o tipo certo. Texto é sempre texto, mesmo se começar com '='."""
    if isinstance(valor, Link):
        escrever(celula, valor.texto)
        if valor.url and len(valor.url) <= LIMITE_DO_LINK and _ENDERECO.fullmatch(valor.url):
            celula.hyperlink = valor.url
        return
    if isinstance(valor, bool):
        valor = "Sim" if valor else "Não"
    elif isinstance(valor, (list, tuple, set)):
        valor = ", ".join(str(item) for item in valor)
    elif isinstance(valor, datetime):
        valor = valor.astimezone(FUSO).replace(tzinfo=None, microsecond=0)
    if valor is None or isinstance(valor, (int, float, Decimal, date)):
        celula.value = valor
        return
    texto = limpar(str(valor))
    celula.value = texto
    if texto:
        celula.data_type = "s"
        if texto[0] in "=+-@\t\r\n":
            # O Excel mantém como texto mesmo se alguém editar a célula ou salvar em CSV.
            celula.quotePrefix = True


def dia_publicado(quando: datetime | None) -> date | None:
    """Publicações são guardadas à meia-noite UTC; converter o fuso mudaria o dia."""
    return quando and quando.astimezone(UTC).date()


class Livro:
    """Um arquivo: a capa e uma aba por assunto.

    Com 'pular_vazias', assunto sem dados não ganha aba e é citado na capa.
    """

    def __init__(self, titulo: str, sobre: str, identificacao: Sequence[tuple[str, object]],
                 capa: str = "Resumo", pular_vazias: bool = False):
        self.pular_vazias, self.puladas = pular_vazias, []
        self.agora = datetime.now(FUSO)
        self.wb = Workbook()
        self.wb.properties.title = limpar(titulo)
        self.wb.properties.creator = "Farejo"
        self.capa = self.wb.active
        self.capa.title = capa
        self.capa.sheet_view.showGridLines = False
        self.capa.sheet_properties.tabColor = MARCA
        for coluna in range(1, COLUNAS_DA_CAPA + 1):
            self.capa.column_dimensions[get_column_letter(coluna)].width = 17
        self.indice: list[tuple[str, str, int]] = []
        self._linha = 1
        self._faixa_de_titulo(self.capa, COLUNAS_DA_CAPA, titulo, sobre)
        self._linha = 4
        for nome, valor in [("Exportado em", self.agora), *identificacao]:
            self._par(nome, valor)
        self._linha += 1

    # --- Abas ---

    def tabela(
        self, nome: str, titulo: str, colunas: Sequence[Coluna], linhas: Iterable[Sequence],
        *, sobre: str, periodo: str, fonte: str, limites: str = "", cor: str = "geral",
        condicoes: dict[str, str | dict[str, str]] | None = None, vazio: str = "Nenhum registro.",
    ) -> Worksheet | None:
        """Cria a aba com título, período, fonte e uma tabela do Excel com filtro."""
        linhas = [list(linha) for linha in linhas]
        if self.pular_vazias and not linhas:
            self.puladas.append(nome)
            return None
        aba = self.wb.create_sheet(nome)
        aba.sheet_properties.tabColor = CORES[cor]
        aba.sheet_view.showGridLines = False
        total = len(colunas)
        for posicao, coluna in enumerate(colunas, 1):
            aba.column_dimensions[get_column_letter(posicao)].width = coluna.largura
        self._faixa_de_titulo(aba, max(total, 4), titulo, sobre)
        exportado = f"{self.agora:%d/%m/%Y %H:%M}"
        self._nota(aba, 3, max(total, 4),
                   f"Período: {periodo}. Fonte: {fonte}. Exportado em {exportado}.", SUAVE)
        self._nota(aba, 4, max(total, 4), limites, "8A4B08")

        for posicao, coluna in enumerate(colunas, 1):
            celula = aba.cell(CABECALHO, posicao)
            escrever(celula, coluna.nome)
            celula.font = Font(name=FONTE, size=10, bold=True, color="FFFFFF")
            celula.fill = PatternFill("solid", fgColor=CARVAO)
            celula.alignment = Alignment(
                vertical="center", wrap_text=True,
                **({"horizontal": "left", "indent": 1} if coluna.tipo in ("texto", "link")
                   else {"horizontal": "center"}))
        aba.row_dimensions[CABECALHO].height = 6 + 14 * max(
            2, *(math.ceil(1.35 * len(c.nome) / c.largura) for c in colunas))
        aba.freeze_panes = aba.cell(CABECALHO + 1, 1)

        if linhas:
            self._corpo(aba, colunas, linhas)
            ultima = CABECALHO + len(linhas)
            self._estruturar(aba, nome, total, ultima)
            self._condicoes(aba, colunas, ultima, condicoes or {}, cor)
        else:
            celula = aba.cell(CABECALHO + 1, 1)
            escrever(celula, vazio)
            celula.font = Font(name=FONTE, size=10, italic=True, color=SUAVE)
        self._imprimir(aba, max(total, 4), CABECALHO + max(len(linhas), 1))
        self.indice.append((nome, sobre, len(linhas)))
        return aba

    def _corpo(self, aba: Worksheet, colunas: Sequence[Coluna], linhas: list[list]) -> None:
        normal = Font(name=FONTE, size=10, color=TEXTO)
        ligado = Font(name=FONTE, size=10, color="1F56A8", underline="single")
        ausente = Font(name=FONTE, size=10, italic=True, color=SUAVE)
        esquerda = Alignment(vertical="top", wrap_text=True, indent=1)
        centro = Alignment(vertical="top", horizontal="center", wrap_text=True)
        direita = Alignment(vertical="top", horizontal="right")
        for numero, valores in enumerate(linhas, CABECALHO + 1):
            altura = 1
            for posicao, (coluna, valor) in enumerate(zip(colunas, valores, strict=True), 1):
                celula = aba.cell(numero, posicao)
                falta = valor is None
                if falta:
                    valor = AUSENTES.get(coluna.tipo, SEM_DADO)
                escrever(celula, valor)
                celula.font = ligado if celula.hyperlink else ausente if falta else normal
                celula.border = _BORDA
                if coluna.tipo in ("texto", "link"):
                    celula.alignment = esquerda
                    texto = str(celula.value or "")
                    altura = max(altura, sum(
                        math.ceil(max(len(p), 1) / max(coluna.largura - 2, 1))
                        for p in texto.split("\n")))
                else:
                    celula.alignment = centro if coluna.tipo in ("centro", "data", "datahora", "ano") \
                        else direita
                    if coluna.tipo in FORMATOS and not falta:
                        celula.number_format = FORMATOS[coluna.tipo]
            aba.row_dimensions[numero].height = 5 + 14.5 * min(altura, LINHAS_NO_MAXIMO)

    @staticmethod
    def _estruturar(aba: Worksheet, nome: str, total: int, ultima: int) -> None:
        identificador = "tb_" + re.sub(r"\W+", "_", nome.lower(), flags=re.ASCII).strip("_")
        tabela = Table(displayName=identificador,
                       ref=f"A{CABECALHO}:{get_column_letter(total)}{ultima}")
        tabela.tableStyleInfo = TableStyleInfo(name="TableStyleLight1", showRowStripes=False)
        aba.add_table(tabela)

    @staticmethod
    def _condicoes(
        aba: Worksheet, colunas: Sequence[Coluna], ultima: int, condicoes: dict, cor: str
    ) -> None:
        """'nota' destaca 4 e 5; 'escala' escurece com o valor; um dicionário pinta cada situação."""
        nomes = [coluna.nome for coluna in colunas]
        for nome, regra in condicoes.items():
            letra = get_column_letter(nomes.index(nome) + 1)
            area = f"{letra}{CABECALHO + 1}:{letra}{ultima}"
            if regra == "escala":
                aba.conditional_formatting.add(area, ColorScaleRule(
                    start_type="num", start_value=0, start_color="FFFFFF",
                    end_type="max", end_color=CLAROS.get(cor, "E8D9A8")))
                continue
            valores = {5: "forte", 4: "atencao"} if regra == "nota" else regra
            for valor, tom in valores.items():
                fundo, tinta = TONS[tom]
                formula = str(valor) if isinstance(valor, int) else '"' + valor.replace('"', '""') + '"'
                aba.conditional_formatting.add(area, CellIsRule(
                    operator="equal", formula=[formula], font=Font(color=tinta, bold=True),
                    fill=PatternFill(bgColor=fundo, fill_type="solid")))

    @staticmethod
    def _imprimir(aba: Worksheet, colunas: int, ultima: int, capa: bool = False) -> None:
        aba.page_setup.orientation = "portrait" if capa else "landscape"
        aba.page_setup.paperSize = aba.PAPERSIZE_A4
        aba.page_setup.fitToWidth, aba.page_setup.fitToHeight = 1, 0
        aba.sheet_properties.pageSetUpPr.fitToPage = True
        if not capa:
            aba.print_title_rows = f"{CABECALHO}:{CABECALHO}"
        aba.print_area = f"A1:{get_column_letter(colunas)}{ultima}"
        aba.page_margins.left = aba.page_margins.right = 0.4
        aba.page_margins.top = aba.page_margins.bottom = 0.6
        aba.oddFooter.left.text = "Farejo"
        aba.oddFooter.right.text = "Página &P de &N"

    # --- Capa ---

    def nova_pagina(self) -> None:
        """Na impressão, o que vem a seguir começa em outra folha."""
        self.capa.row_breaks.append(Break(id=self._linha))

    def secao(self, nome: str) -> None:
        self._linha += 1
        self._juntar(self._linha, 1, COLUNAS_DA_CAPA)
        celula = self.capa.cell(self._linha, 1)
        escrever(celula, nome)
        celula.font = Font(name=FONTE, size=13, bold=True, color=TEXTO)
        for coluna in range(1, COLUNAS_DA_CAPA + 1):
            self.capa.cell(self._linha, coluna).border = Border(
                bottom=Side(style="medium", color=MARCA))
        self.capa.row_dimensions[self._linha].height = 24
        self._linha += 1

    def numeros(self, itens: Sequence[tuple[str, object, str]]) -> None:
        """Quatro números por linha: nome, valor em destaque e contexto."""
        for inicio in range(0, len(itens), COLUNAS_DA_CAPA // 2):
            for ordem, (nome, valor, contexto) in enumerate(itens[inicio:inicio + 4]):
                coluna = 1 + 2 * ordem
                for deslocamento, (conteudo, fonte, altura) in enumerate((
                    (nome, Font(name=FONTE, size=9, color=SUAVE), 18),
                    (valor, Font(name=FONTE, size=20, bold=True, color=TEXTO), 32),
                    (contexto, Font(name=FONTE, size=9, color=SUAVE), 30),
                )):
                    linha = self._linha + deslocamento
                    self._juntar(linha, coluna, coluna + 1)
                    celula = self.capa.cell(linha, coluna)
                    escrever(celula, SEM_DADO if conteudo is None else conteudo)
                    if isinstance(conteudo, int):
                        celula.number_format = FORMATOS["inteiro"]
                    celula.font = fonte
                    celula.alignment = Alignment(horizontal="left", vertical="top" if deslocamento
                                                 else "bottom", wrap_text=True, indent=1)
                    self.capa.row_dimensions[linha].height = altura
                    for lado in (coluna, coluna + 1):
                        self.capa.cell(linha, lado).fill = PatternFill("solid", fgColor="F4F5F6")
                    self.capa.cell(linha, coluna).border = Border(
                        left=Side(style="thick", color=MARCA))
            self._linha += 4

    def lista(self, itens: Sequence[tuple[object, str]], vazio: str) -> None:
        """Linhas com texto à esquerda, que pode ser link, e detalhe à direita."""
        for conteudo, detalhe in itens or [(vazio, "")]:
            self._juntar(self._linha, 1, 5)
            self._juntar(self._linha, 6, COLUNAS_DA_CAPA)
            esquerda, direita = self.capa.cell(self._linha, 1), self.capa.cell(self._linha, 6)
            escrever(esquerda, conteudo)
            escrever(direita, detalhe)
            esquerda.font = Font(name=FONTE, size=10, color="1F56A8" if esquerda.hyperlink else TEXTO,
                                 underline="single" if esquerda.hyperlink else None)
            direita.font = Font(name=FONTE, size=10, color=SUAVE)
            for celula, largura in ((esquerda, 84), (direita, 50)):
                celula.alignment = Alignment(vertical="top", wrap_text=True)
            linhas = max(math.ceil(len(str(esquerda.value or "")) / 84),
                         math.ceil(len(str(direita.value or "")) / 50), 1)
            self.capa.row_dimensions[self._linha].height = 5 + 14.5 * linhas
            for coluna in range(1, COLUNAS_DA_CAPA + 1):
                self.capa.cell(self._linha, coluna).border = _BORDA
            self._linha += 1

    def grafico(
        self, aba: Worksheet, rotulo: int, valores: Sequence[int], total: int,
        cores: Sequence[str],
    ) -> None:
        """Barras ligadas às células da aba: mudar o número lá muda o desenho aqui.

        O título é a seção da capa, para não disputar espaço com o desenho.
        """
        if not total:
            return
        desenho = BarChart()
        desenho.type, desenho.gapWidth = "bar", 45
        desenho.grouping, desenho.overlap = "stacked", 100
        desenho.roundedCorners = False
        desenho.graphical_properties = GraphicalProperties()
        desenho.graphical_properties.line.noFill = True
        ultima = CABECALHO + total
        for coluna, cor in zip(valores, cores, strict=True):
            desenho.add_data(Reference(aba, min_col=coluna, min_row=CABECALHO, max_row=ultima),
                             titles_from_data=True)
            desenho.series[-1].graphicalProperties.solidFill = CORES[cor]
            desenho.series[-1].graphicalProperties.line.noFill = True
            desenho.series[-1].dLbls = DataLabelList(
                showVal=True, showSerName=False, showCatName=False, showLegendKey=False,
                showPercent=False)
        desenho.set_categories(
            Reference(aba, min_col=rotulo, min_row=CABECALHO + 1, max_row=ultima))
        desenho.x_axis.scaling.orientation = "maxMin"
        # Cada barra leva o próprio número; a escala e as linhas de grade seriam repetição.
        desenho.x_axis.delete, desenho.y_axis.delete = False, True
        desenho.y_axis.majorGridlines = None
        desenho.y_axis.scaling.min = 0
        if len(valores) == 1:
            desenho.legend = None
        else:
            desenho.legend.position = "b"
        self.capa.row_dimensions[self._linha].height = 6  # Respiro: o gráfico cobriria a linha acima.
        self._linha += 1
        desenho.width, desenho.height = 25, 1.6 + 0.75 * total
        self.capa.add_chart(desenho, f"A{self._linha}")
        # A altura padrão de uma linha é 15 pontos, ou 0,53 cm.
        self._linha += math.ceil(desenho.height / 0.53) + 1

    def fechar(self, limites: Sequence[str]) -> bytes:
        self.secao("O que há neste arquivo")
        for nome, sobre, total in self.indice:
            linha = self._linha
            self._juntar(linha, 1, 2)
            self._juntar(linha, 3, 7)
            celula = self.capa.cell(linha, 1, nome)
            # Sem "display", o Google Planilhas troca o nome da aba por um código (#gid=…).
            celula.hyperlink = Hyperlink(ref=celula.coordinate, location=f"'{nome}'!A1", display=nome)
            celula.font = Font(name=FONTE, size=10, color="1F56A8", underline="single")
            descricao = self.capa.cell(linha, 3)
            escrever(descricao, sobre)
            descricao.font = Font(name=FONTE, size=10, color=TEXTO)
            quantidade = self.capa.cell(linha, 8, total)
            quantidade.font = Font(name=FONTE, size=10, color=SUAVE)
            quantidade.number_format = '#,##0 "linhas";;"vazia"' if total != 1 else '0 "linha"'
            quantidade.alignment = Alignment(horizontal="right", vertical="top")
            for coluna in (1, 3):
                self.capa.cell(linha, coluna).alignment = Alignment(vertical="top", wrap_text=True)
            self.capa.row_dimensions[linha].height = 5 + 14.5 * math.ceil(len(sobre) / 84)
            for coluna in range(1, COLUNAS_DA_CAPA + 1):
                self.capa.cell(linha, coluna).border = _BORDA
            self._linha += 1
        if self.puladas:
            self._nota(self.capa, self._linha, COLUNAS_DA_CAPA,
                       f"Sem dados nesta data, por isso sem aba: {', '.join(self.puladas)}.", SUAVE)
            self._linha += 1
        self.secao("Leia antes de usar")
        for texto in limites:
            self._nota(self.capa, self._linha, COLUNAS_DA_CAPA, texto, TEXTO)
            self._linha += 1
        self._imprimir(self.capa, COLUNAS_DA_CAPA, self._linha, capa=True)
        saida = BytesIO()
        self.wb.save(saida)
        return saida.getvalue()

    # --- Partes comuns ---

    def _juntar(self, linha: int, primeira: int, ultima: int) -> None:
        self.capa.merge_cells(start_row=linha, end_row=linha, start_column=primeira,
                              end_column=ultima)

    def _par(self, nome: str, valor: object) -> None:
        self._juntar(self._linha, 1, 2)
        self._juntar(self._linha, 3, COLUNAS_DA_CAPA)
        rotulo, dado = self.capa.cell(self._linha, 1, nome), self.capa.cell(self._linha, 3)
        rotulo.font = Font(name=FONTE, size=10, color=SUAVE)
        rotulo.alignment = Alignment(vertical="top")
        if isinstance(valor, str):
            valor = valor[:1].upper() + valor[1:]
        escrever(dado, "Ainda não houve" if valor is None else valor)
        dado.font = Font(name=FONTE, size=10, bold=True, color=TEXTO)
        dado.alignment = Alignment(horizontal="left", vertical="top", wrap_text=True)
        if isinstance(valor, datetime):
            dado.number_format = FORMATOS["datahora"]
        self.capa.row_dimensions[self._linha].height = 4 + 14.5 * math.ceil(
            len(str(dado.value)) / 100)
        self._linha += 1

    @staticmethod
    def _faixa_de_titulo(aba: Worksheet, colunas: int, titulo: str, sobre: str) -> None:
        for linha, texto, fonte, altura in (
            (1, titulo, Font(name=FONTE, size=16, bold=True, color="FFFFFF"), 34),
            (2, sobre, Font(name=FONTE, size=10, color="C9CED2"), 22),
        ):
            for coluna in range(1, colunas + 1):
                celula = aba.cell(linha, coluna)
                celula.fill = PatternFill("solid", fgColor=GRAFITE)
                if linha == 2:
                    celula.border = Border(bottom=Side(style="thick", color=MARCA))
            celula = aba.cell(linha, 1)
            escrever(celula, texto)
            celula.font = fonte
            celula.alignment = Alignment(vertical="center", indent=1)
            aba.row_dimensions[linha].height = altura

    @staticmethod
    def _nota(aba: Worksheet, linha: int, colunas: int, texto: str, cor: str) -> None:
        aba.merge_cells(start_row=linha, end_row=linha, start_column=1, end_column=colunas)
        celula = aba.cell(linha, 1)
        escrever(celula, texto)
        celula.font = Font(name=FONTE, size=9 if linha in (3, 4) else 10, color=cor)
        celula.alignment = Alignment(vertical="center", wrap_text=True, indent=1)
        largura = sum(aba.column_dimensions[get_column_letter(c)].width or 13
                      for c in range(1, colunas + 1))
        aba.row_dimensions[linha].height = 6 + 13.5 * max(
            math.ceil(1.1 * len(texto) / max(largura, 1)), 1)
