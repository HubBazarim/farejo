"""Desenha páginas A4 em PDF: faixa de título, números, tabelas e listas com links.

Usa o pymupdf, que o projeto já tem para ler PDFs. Não conhece o conteúdo; quem decide o que
escrever é 'fichas.py'.
"""

import re
from collections.abc import Sequence
from datetime import datetime

import pymupdf

from src.excel import FUSO, Link

LARGURA, ALTURA = pymupdf.paper_size("a4")
MARGEM = 42
UTIL = LARGURA - 2 * MARGEM
FIM = ALTURA - 50
ENTRELINHA = 1.36
TIPO_PDF = "application/pdf"


def _rgb(cor: str) -> tuple[float, float, float]:
    return tuple(int(cor[i:i + 2], 16) / 255 for i in (0, 2, 4))


GRAFITE, MARCA, BRANCO = _rgb("181B1E"), _rgb("C2AE7E"), (1, 1, 1)
TEXTO, SUAVE, LINHA, FUNDO = _rgb("1F2428"), _rgb("5B646B"), _rgb("D5D9DC"), _rgb("F4F5F6")
LIGACAO = _rgb("1F56A8")
# Versões escuras das cores do dashboard, legíveis no papel.
CORES = {
    "expansao": _rgb("0A6D62"), "concorrencia": _rgb("9A4A08"), "regulatorio": _rgb("1F56A8"),
    "financeiro": _rgb("26692E"), "geral": _rgb("74590C"),
}
_ENDERECO = re.compile(r"https?://[^\s\"<>]+", re.IGNORECASE)


class Folha:
    def __init__(self, titulo: str, sobre: str, etiquetas: Sequence[str]):
        self.agora = datetime.now(FUSO)
        self.fontes = {False: pymupdf.Font("helv"), True: pymupdf.Font("hebo")}
        self.doc = pymupdf.open()
        self.doc.set_metadata({"title": titulo, "author": "Farejo",
                               "creator": "Farejo"})
        self.titulo = titulo
        self._pagina()
        altura = 82 + (18 if etiquetas else 0)
        self.pagina.draw_rect((0, 0, LARGURA, altura), color=None, fill=GRAFITE)
        self.pagina.draw_rect((0, altura, LARGURA, altura + 3), color=None, fill=MARCA)
        self.escrever(titulo, MARGEM, 24, UTIL, 21, negrito=True, cor=BRANCO)
        self.escrever(sobre, MARGEM, 53, UTIL, 9.5, cor=_rgb("C9CED2"))
        if etiquetas:
            self.escrever(". ".join(etiquetas), MARGEM, 72, UTIL, 9.5, negrito=True,
                          cor=_rgb("ECE3D0"))
        self.y = altura + 18

    # --- Texto ---

    def _limpar(self, texto: str) -> str:
        """Troca por espaço o que a fonte não desenha, para não sair um quadrado vazio."""
        fonte = self.fontes[False]
        return "".join(c if c == "\n" or fonte.has_glyph(ord(c)) else " " for c in texto)

    def quebrar(self, texto: str, largura: float, tamanho: float, negrito: bool = False) -> list[str]:
        fonte = self.fontes[negrito]
        linhas = []
        for paragrafo in self._limpar(texto).split("\n"):
            atual = ""
            for palavra in paragrafo.split():
                tentativa = f"{atual} {palavra}" if atual else palavra
                if fonte.text_length(tentativa, tamanho) <= largura:
                    atual = tentativa
                    continue
                if atual:
                    linhas.append(atual)
                while fonte.text_length(palavra, tamanho) > largura and len(palavra) > 1:
                    corte = len(palavra) - 1
                    while corte > 1 and fonte.text_length(palavra[:corte], tamanho) > largura:
                        corte -= 1
                    linhas.append(palavra[:corte])
                    palavra = palavra[corte:]
                atual = palavra
            linhas.append(atual)
        return linhas

    def altura(self, texto: str | Link, largura: float, tamanho: float, negrito: bool = False) -> float:
        texto = texto.texto if isinstance(texto, Link) else texto
        return len(self.quebrar(texto, largura, tamanho, negrito)) * tamanho * ENTRELINHA

    def escrever(
        self, texto: str | Link, x: float, y: float, largura: float, tamanho: float,
        negrito: bool = False, cor: tuple = TEXTO, direita: bool = False,
    ) -> float:
        """Escreve com quebra de linha a partir do topo 'y' e devolve onde o texto termina."""
        url = None
        if isinstance(texto, Link):
            url = texto.url if texto.url and _ENDERECO.fullmatch(texto.url) else None
            texto, cor = texto.texto, LIGACAO if url else cor
        fonte = self.fontes[negrito]
        lapis = pymupdf.TextWriter(self.pagina.rect)
        for linha in self.quebrar(texto, largura, tamanho, negrito):
            comprimento = fonte.text_length(linha, tamanho)
            inicio = x + largura - comprimento if direita else x
            if linha:
                lapis.append((inicio, y + tamanho), linha, font=fonte, fontsize=tamanho)
                if url:
                    area = pymupdf.Rect(inicio, y, inicio + comprimento, y + tamanho * ENTRELINHA)
                    self.pagina.insert_link({"kind": pymupdf.LINK_URI, "from": area, "uri": url})
            y += tamanho * ENTRELINHA
        lapis.write_text(self.pagina, color=cor)
        return y

    # --- Páginas ---

    def _pagina(self) -> None:
        self.pagina = self.doc.new_page(width=LARGURA, height=ALTURA)
        self.y = MARGEM

    def reservar(self, altura: float) -> bool:
        """Muda de página se o próximo trecho não couber nesta."""
        if self.y + altura <= FIM or self.y <= MARGEM:
            return False
        self._pagina()
        return True

    # --- Partes ---

    def secao(self, nome: str, nota: str = "", minimo: float = 60) -> None:
        nota_alta = self.altura(nota, UTIL, 8.5) + 4 if nota else 0
        self.reservar(30 + nota_alta + minimo)
        self.y += 8
        self.escrever(nome, MARGEM, self.y, UTIL, 13, negrito=True)
        self.y += 20
        self.pagina.draw_line((MARGEM, self.y), (LARGURA - MARGEM, self.y), color=MARCA, width=1.2)
        self.y += 6
        if nota:
            self.y = self.escrever(nota, MARGEM, self.y, UTIL, 8.5, cor=SUAVE) + 4

    def numeros(self, itens: Sequence[tuple[str, str, str]], por_linha: int = 3) -> None:
        largura = UTIL / por_linha
        for inicio in range(0, len(itens), por_linha):
            for coluna, (nome, valor, contexto) in enumerate(itens[inicio:inicio + por_linha]):
                x = MARGEM + coluna * largura
                self.pagina.draw_line((x, self.y), (x, self.y + 48), color=MARCA, width=2)
                self.escrever(nome, x + 9, self.y, largura - 16, 8.5, cor=SUAVE)
                self.escrever(valor, x + 9, self.y + 12, largura - 16, 17, negrito=True)
                self.escrever(contexto, x + 9, self.y + 37, largura - 16, 8, cor=SUAVE)
            self.y += 62

    def paragrafo(self, texto: str | Link, tamanho: float = 9.5, cor: tuple = TEXTO) -> None:
        self.reservar(self.altura(texto, UTIL, tamanho))
        self.y = self.escrever(texto, MARGEM, self.y, UTIL, tamanho, cor=cor) + 4

    def bloco(self, nome: str, explicacao: str, tom: str, itens: Sequence[tuple[str, str]]) -> None:
        """Rótulo colorido à esquerda; à direita, cada afirmação com a base que a sustenta."""
        lado, x = 128, MARGEM + 144
        largura = UTIL - 144
        cor = CORES[tom]

        def rotulo() -> float:
            fim = self.escrever(nome, MARGEM + 9, self.y, lado - 9, 11, negrito=True, cor=cor)
            return self.escrever(explicacao, MARGEM + 9, fim + 1, lado - 9, 8, cor=SUAVE)

        self.reservar(64)
        topo, fim_do_rotulo = self.y, rotulo()
        for texto, base in itens or [("Nada a registrar.", "")]:
            alto = self.altura(texto, largura, 9.5) + (self.altura(base, largura, 8) if base else 0)
            if self.y + alto > FIM:
                self._barra(topo, max(self.y, fim_do_rotulo), cor)
                self._pagina()
                topo, fim_do_rotulo = self.y, rotulo()
            self.y = self.escrever(texto, x, self.y, largura, 9.5)
            if base:
                self.y = self.escrever(base, x, self.y, largura, 8, cor=SUAVE)
            self.y += 7
        self.y = max(self.y, fim_do_rotulo + 4)
        self._barra(topo, self.y - 5, cor)
        self.y += 8

    def _barra(self, topo: float, fim: float, cor: tuple) -> None:
        self.pagina.draw_line((MARGEM, topo), (MARGEM, fim), color=cor, width=3)

    def tabela(
        self, colunas: Sequence[tuple[str, float]], linhas: Sequence[Sequence[str | Link]],
        numericas: Sequence[int] = (), tamanho: float = 8.5,
    ) -> None:
        """'colunas' traz nome e fração da largura. O cabeçalho se repete em cada página."""
        larguras = [fracao * UTIL for _, fracao in colunas]

        def cabecalho() -> None:
            alto = max(self.altura(nome, larg - 10, 8, True)
                       for (nome, _), larg in zip(colunas, larguras, strict=True)) + 8
            self.pagina.draw_rect((MARGEM, self.y, LARGURA - MARGEM, self.y + alto), color=None,
                                  fill=FUNDO)
            x = MARGEM
            for i, ((nome, _), larg) in enumerate(zip(colunas, larguras, strict=True)):
                self.escrever(nome, x + 5, self.y + 3, larg - 10, 8, negrito=True, cor=SUAVE,
                              direita=i in numericas)
                x += larg
            self.y += alto

        self.reservar(48)
        cabecalho()
        for valores in linhas:
            alto = max(self.altura(v, larg - 10, tamanho)
                       for v, larg in zip(valores, larguras, strict=True)) + 7
            if self.reservar(alto):
                cabecalho()
            x = MARGEM
            for i, (valor, larg) in enumerate(zip(valores, larguras, strict=True)):
                self.escrever(valor, x + 5, self.y + 3, larg - 10, tamanho, direita=i in numericas)
                x += larg
            self.y += alto
            self.pagina.draw_line((MARGEM, self.y), (LARGURA - MARGEM, self.y), color=LINHA,
                                  width=0.5)
        self.y += 8

    def barras(self, itens: Sequence[tuple[str, float, float, str]], tom: str) -> None:
        """Cada item: nome, valor, máximo e o texto do valor."""
        for nome, valor, maximo, texto in itens:
            self.reservar(18)
            self.escrever(nome, MARGEM, self.y, 215, 9)
            trilho = pymupdf.Rect(MARGEM + 225, self.y + 3, MARGEM + 425, self.y + 10)
            self.pagina.draw_rect(trilho, color=None, fill=_rgb("E4E7E9"))
            if valor > 0:
                cheio = pymupdf.Rect(trilho.x0, trilho.y0,
                                     trilho.x0 + trilho.width * min(valor / maximo, 1), trilho.y1)
                self.pagina.draw_rect(cheio, color=None, fill=CORES[tom])
            self.escrever(texto, MARGEM + 430, self.y, UTIL - 430, 9, direita=True)
            self.y += 16
        self.y += 6

    def fechar(self) -> bytes:
        total = len(self.doc)
        for numero, pagina in enumerate(self.doc, 1):
            self.pagina = pagina
            self.escrever(f"{self.titulo}. Exportado em {self.agora:%d/%m/%Y %H:%M}",
                          MARGEM, ALTURA - 34, 380, 8, cor=SUAVE)
            self.escrever(f"Página {numero} de {total}", LARGURA - MARGEM - 100, ALTURA - 34, 100, 8,
                          cor=SUAVE, direita=True)
        self.doc.subset_fonts()
        dados = self.doc.tobytes(garbage=4, deflate=True)
        self.doc.close()
        return dados
