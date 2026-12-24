"""Testes dos coletores com amostras locais, sem acesso à internet."""

import io
import json
import unittest
import zipfile
from datetime import UTC, date, datetime, timedelta

import pymupdf

from src import coletores, ligacoes
from src.coleta import carregar_catalogo
from src.coletores import ErroColeta, Item

RSS = """<?xml version="1.0"?><rss version="2.0"
 xmlns:content="http://purl.org/rss/1.0/modules/content/"><channel><title>x</title>
<item><title>Nova &amp; unidade</title><link>https://site.test/a/?utm_source=rss</link>
<pubDate>Tue, 22 Dec 2026 20:18:20 +0000</pubDate>
<description>resumo</description>
<content:encoded><![CDATA[<p>Texto <b>completo</b></p><script>x()</script>]]></content:encoded></item>
<item><title>Sem data</title><link>https://site.test/b</link>
<description>Resumo. The post Sem data appeared first on Site .</description></item>
<item><title>Link perigoso</title><link>javascript:alert(1)</link></item>
</channel></rss>""".encode()

URL_MAPA = "https://www.gov.br/pasta"
MAPA = """<div id="content">
<a href="https://www.gov.br/pasta/a.pdf">Ofício Circular n <sup>o</sup> 01/2012/DFIP, de 04 de
 janeiro de 2012</a>
<a href="https://www.gov.br/pasta/b.pdf/view">Ofício-Circular nº 6-2026 - Portaria 837-2025</a>
<a href="https://facebook.com/share?u=https://www.gov.br/pasta/a.pdf">Compartilhe no Facebook</a>
<a href="https://www.gov.br/pasta/b.pdf/view">Ofício-Circular nº 6-2026 - Portaria 837-2025</a>
<a href="https://www.gov.br/pasta/oficio-no-5-2024.pdf">O</a>
<a href="https://www.gov.br/pasta/#">Copiar link</a>
</div>""".encode()

MARCAS = """<?xml version="1.0" encoding="UTF-8"?><revista numero="2920" data="22/12/2026">
<processo numero="1"><despachos><despacho nome="Deferimento"/></despachos><titulares>
<titular nome-razao-social="DROGAVET FRANCHISING LTDA"/></titulares><marca><nome>ABC</nome></marca>
</processo>
<processo numero="2"><marca><nome>PETMIX</nome></marca><lista-classe-nice><classe-nice codigo="44">
<especificacao>Farmácia de manipulação veterinária; banho</especificacao></classe-nice>
</lista-classe-nice></processo>
<processo numero="3"><marca><nome>OUTRA</nome></marca><lista-classe-nice><classe-nice codigo="35">
<especificacao>manipulação de metais; produtos veterinários</especificacao></classe-nice>
</lista-classe-nice></processo></revista>""".encode()


def compactar(dados: bytes) -> bytes:
    arquivo = io.BytesIO()
    with zipfile.ZipFile(arquivo, "w") as pacote:
        pacote.writestr("RM2920.xml", dados)
    return arquivo.getvalue()


class TestNormalizacao(unittest.TestCase):
    def test_mesma_noticia_gera_o_mesmo_hash(self):
        original = Item("Portaria nº 1: Manipulação", "https://site.test/a")
        variante = Item("PORTARIA Nº 1 - manipulacao", "http://SITE.test/a/?utm_medium=x#topo")
        self.assertEqual(original.hash_dedup, variante.hash_dedup)
        self.assertNotEqual(original.hash_dedup, Item("Outra", "https://site.test/a").hash_dedup)

    def test_parametros_que_identificam_a_pagina_sao_mantidos(self):
        self.assertNotEqual(
            Item("x", "https://s.test/?id=1").hash_dedup,
            Item("x", "https://s.test/?id=2").hash_dedup,
        )

    def test_termo_so_casa_com_palavra_inteira(self):
        self.assertTrue(coletores.contem_termo("A Vet Fórmula cresceu", ["vet formula"]))
        self.assertTrue(coletores.contem_termo("Rede Up + Vet", ["up + vet"]))
        self.assertFalse(coletores.contem_termo("competição", ["pet"]))

    def test_data_por_extenso(self):
        self.assertEqual(
            coletores.data_por_extenso("de 1º de março de 2026"), datetime(2026, 3, 1, tzinfo=UTC)
        )
        self.assertIsNone(coletores.data_por_extenso("31 de fevereiro de 2026"))
        self.assertIsNone(coletores.data_por_extenso("Ofício nº 6-2026"))


class TestFormatos(unittest.TestCase):
    def test_feed(self):
        itens = coletores.ler_feed(RSS)
        self.assertEqual([i.titulo for i in itens], ["Nova & unidade", "Sem data"])
        self.assertEqual(itens[0].conteudo, "Texto completo")
        self.assertEqual(itens[0].publicado_em, datetime(2026, 12, 22, 20, 18, 20, tzinfo=UTC))
        self.assertIsNone(itens[1].publicado_em)
        self.assertEqual(itens[1].conteudo, "Resumo.")

    def test_feed_invalido(self):
        with self.assertRaises(ErroColeta):
            coletores.ler_feed(b"<html><body>erro</body>")

    def test_mapa(self):
        itens = coletores.ler_mapa(MAPA, URL_MAPA)
        self.assertEqual(len(itens), 3)
        self.assertEqual(itens[2].titulo, "Oficio no 5 2024")
        self.assertTrue(itens[0].titulo.startswith("Ofício Circular nº 01/2012"))
        self.assertEqual(itens[0].publicado_em, datetime(2012, 1, 4, tzinfo=UTC))
        self.assertIsNone(itens[1].publicado_em)

    def test_oficio_recebe_assunto_e_data_da_assinatura(self):
        item = Item("Ofício-Circular nº 6-2026", "https://www.gov.br/pasta/b.pdf")
        coletores.aplicar_texto_oficio(
            item,
            "MINISTÉRIO Brasília, na data da assinatura eletrônica. Assunto: Controle especial. "
            "Prezados (as), Informo que. Documento assinado eletronicamente por FULANO, Diretor, "
            "em 27/01/2026, às 10:57",
        )
        self.assertEqual(item.titulo, "Ofício-Circular nº 6-2026: Controle especial")
        self.assertEqual(item.publicado_em, datetime(2026, 1, 27, tzinfo=UTC))
        self.assertTrue(item.conteudo.startswith("Assunto: Controle especial."))
        self.assertNotIn("FULANO", item.conteudo)

    def test_oficio_continua_depois_da_assinatura(self):
        # O SEI põe a assinatura no fim da página, mesmo que o texto siga na próxima.
        item = Item("Ofício-Circular nº 30-2026", "https://www.gov.br/pasta/d.pdf")
        coletores.aplicar_texto_oficio(
            item,
            "Assunto: Publicação da Portaria nº 1600. Senhores(as), Documento assinado "
            "eletronicamente por FULANO, Coordenador, em 19/05/2026, às 15:21, conforme horário "
            "oficial, com fundamento no Decreto nº 10.543, de 13 de novembro de 2020. "
            "A autenticidade deste documento pode ser conferida no site: https://sei.test , "
            "informando o código verificador 52310783 e o código CRC 85B9FDD2. "
            "Comunicamos que a portaria proíbe o registro dos produtos.",
        )
        self.assertIn("proíbe o registro dos produtos", item.conteudo)
        self.assertNotIn("FULANO", item.conteudo)
        self.assertNotIn("verificador", item.conteudo)

    def test_ficha_do_estudo(self):
        [item] = coletores.ler_pubmed("""<PubmedArticleSet><PubmedArticle><MedlineCitation>
          <PMID>42</PMID><Article><Journal><Title>Vet J</Title></Journal>
          <ArticleTitle>Compounded <i>x</i> in cats</ArticleTitle><Abstract>
          <AbstractText Label="METHODS" NlmCategory="METHODS">Ten cats.</AbstractText>
          <AbstractText Label="RESULTS" NlmCategory="RESULTS">Improved.</AbstractText></Abstract>
          <AuthorList><Author><LastName>Silva</LastName><ForeName>Ana</ForeName>
          <AffiliationInfo><Affiliation>USP</Affiliation></AffiliationInfo></Author></AuthorList>
          <PublicationTypeList><PublicationType>Clinical Trial</PublicationType>
          </PublicationTypeList></Article><MeshHeadingList><MeshHeading>
          <DescriptorName>Cats</DescriptorName></MeshHeading></MeshHeadingList></MedlineCitation>
          <PubmedData><ArticleIdList><ArticleId IdType="doi">10.1/x</ArticleId></ArticleIdList>
          </PubmedData></PubmedArticle></PubmedArticleSet>""".encode())
        self.assertEqual(item.estudo, {
            "pmid": "42", "doi": "10.1/x", "revista": "Vet J", "autores": ["Ana Silva"],
            "instituicao": "USP", "tipos": ["Clinical Trial"], "descritores": ["Cats"],
            "objetivo": None, "metodologia": "Ten cats.", "resultados": "Improved.",
            "conclusao": None, "limitacoes": None,
        })

    def test_limitacoes_do_estudo_vem_so_do_que_os_autores_dizem(self):
        def ler(*partes):
            resumo = "".join(
                f'<AbstractText Label="{r}" NlmCategory="{c}">{t}</AbstractText>' for r, c, t in partes)
            [item] = coletores.ler_pubmed(f"""<PubmedArticleSet><PubmedArticle><MedlineCitation>
              <PMID>1</PMID><Article><ArticleTitle>T</ArticleTitle><Abstract>{resumo}</Abstract>
              </Article><OtherAbstract><AbstractText Label="LIMITATIONS">Tradução.</AbstractText>
              </OtherAbstract></MedlineCitation></PubmedArticle></PubmedArticleSet>""".encode())
            return item.estudo["limitacoes"], item.estudo["conclusao"]

        # A seção própria sai da conclusão, onde o PubMed a classifica.
        self.assertEqual(ler(("MAIN LIMITATIONS", "CONCLUSIONS", "Small sample."),
                             ("CONCLUSIONS", "CONCLUSIONS", "It works.")),
                         ("Small sample.", "It works."))
        self.assertEqual(ler(("", "", "Ten cats. The main limitations of the study were bias."))[0],
                         "The main limitations of the study were bias.")
        # Limitações do assunto não são limitações do estudo.
        for texto in ("The limitations of oral delivery are well known.",
                      "However, limitations persist, including formulation quality.",
                      "Patches overcome these limitations of skin permeation."):
            with self.subTest(texto):
                self.assertIsNone(ler(("", "", texto))[0])

    def test_cidade_so_e_ligada_com_o_estado(self):
        cidades = {("natal", "RN"): 1, ("vila velha", "ES"): 2, ("brasilia", "DF"): 3,
                   ("mogi das cruzes", "SP"): 4}
        casos = {
            "Loja nova em Natal (RN)": {1},
            "Promoção de Natal": set(),
            "Prefeitura de Vila Velha/ES e Mogi das Cruzes, SP": {2, 4},
            "Bloco D CEP 70043900 Brasília/DF": set(),
            "Vila Velha (SP)": set(),
        }
        for texto, esperado in casos.items():
            with self.subTest(texto):
                self.assertEqual(ligacoes.citar_cidades(texto, cidades), esperado)

    def test_numero_do_documento(self):
        self.assertEqual(
            ligacoes.numero_do_documento("Ofício-Circular nº 6-2025-COFPV: Orientações"),
            "Ofício-Circular nº 6-2025-COFPV",
        )
        self.assertIsNone(ligacoes.numero_do_documento("Dechra recalls 18 lots"))

    def test_inpi_recupera_edicoes_de_uma_pausa_longa(self):
        edicoes = [(date(2026, 12, 15) - timedelta(weeks=n), f"RM{n}") for n in range(20)]
        fonte = {"edicoes": 4}
        self.assertEqual(len(coletores.escolher_edicoes(edicoes, fonte, None)), 4)
        self.assertEqual(len(coletores.escolher_edicoes(edicoes, fonte, date(2026, 10, 20))), 9)

    def test_mapa_do_site_nao_aponta_para_outro_endereco(self):
        paginas = "".join(
            f"<url><loc>{url}</loc><lastmod>2026-12-10</lastmod></url>"
            for url in ("http://db:5432/formula", "https://outro.test/formula",
                        "https://www.rede.test/formula-nova")
        )
        itens = coletores.ler_sitemap(
            f"<urlset xmlns='s'>{paginas}</urlset>".encode(),
            {"url": "https://rede.test/post-sitemap.xml"}, date(2026, 12, 1),
        )
        self.assertEqual([i.url for i in itens], ["https://www.rede.test/formula-nova"])

    def test_oficio_sem_texto_permanece_como_estava(self):
        item = Item("Ofício nº 1-2026", "https://www.gov.br/pasta/c.pdf")
        coletores.aplicar_texto_oficio(item, "")
        self.assertEqual((item.titulo, item.publicado_em), ("Ofício nº 1-2026", None))

    def test_mapa_com_estrutura_alterada(self):
        for pagina in (b"<p>nada</p>", b'<div id="content"></div>'):
            with self.assertRaises(ErroColeta):
                coletores.ler_mapa(pagina, URL_MAPA)

    def test_pdf(self):
        documento = pymupdf.open()
        documento.new_page().insert_text((72, 72), "Texto do oficio")
        self.assertEqual(coletores.ler_pdf(documento.tobytes()), "Texto do oficio")
        self.assertEqual(coletores.ler_pdf(b"%PDF corrompido"), "")

    def test_openfda(self):
        registro = {
            "recall_number": "D-1-2026", "recalling_firm": "Wedgewood",
            "product_description": "X", "reason_for_recall": "Y", "classification": "Class II",
            "status": "Ongoing", "report_date": "20261014",
        }
        item = coletores.ler_openfda(json.dumps({"results": [registro]}).encode())[0]
        self.assertEqual(item.publicado_em, datetime(2026, 10, 14, tzinfo=UTC))
        self.assertIn("D-1-2026", item.url)
        with self.assertRaises(ErroColeta):
            coletores.ler_openfda(b'{"error": {}}')

    def test_edicoes_do_inpi(self):
        linhas = "".join(
            f"<tr><td>{n}</td><td>{d}</td><td><a href='/txt/RM{n}.zip'>XML</a></td></tr>"
            for n, d in ((2919, "2026-12-15"), (2920, "2026-12-22"))
        )
        edicoes = coletores.listar_edicoes(f"<table>{linhas}</table>".encode(), "https://i.test/rpi/")
        self.assertEqual(edicoes[0], (date(2026, 12, 22), "https://i.test/txt/RM2920.zip"))

    def test_marcas_filtra_concorrente_e_manipulacao_veterinaria(self):
        itens = coletores.ler_marcas(compactar(MARCAS), "https://i.test/RM2920.zip", ["drogavet"])
        self.assertEqual([i.url.rsplit("-")[-1] for i in itens], ["1", "2"])
        self.assertIn("DROGAVET FRANCHISING", itens[0].conteudo)
        self.assertEqual(itens[0].publicado_em, datetime(2026, 12, 22, tzinfo=UTC))

    def test_marcas_corrompidas(self):
        for dados in (b"truncado", compactar(b"<revista><aberto>")):
            with self.assertRaises(ErroColeta):
                coletores.ler_marcas(dados, "https://i.test/x.zip", [])


class TestRelevancia(unittest.TestCase):
    def test_idade_e_palavras_chave(self):
        agora = datetime.now(UTC)
        recente = Item("Mercado pet cresce", "https://s.test/1", publicado_em=agora)
        antigo = Item("Mercado pet", "https://s.test/2", publicado_em=agora - timedelta(days=400))
        fonte = {"palavras_chave": ["mercado pet"]}
        self.assertTrue(coletores.item_relevante(recente, fonte, 365))
        self.assertFalse(coletores.item_relevante(antigo, fonte, 365))
        self.assertFalse(coletores.item_relevante(recente, {"palavras_chave": ["franquia"]}, 365))

    def test_sem_data_usa_apenas_o_ano_do_titulo(self):
        ano = datetime.now(UTC).year
        self.assertTrue(coletores.item_relevante(Item(f"Ofício 6-{ano}", "u"), {}, 365))
        self.assertFalse(coletores.item_relevante(Item("Ofício 6-2012", "u"), {}, 365))
        self.assertTrue(coletores.item_relevante(Item("Sem ano", "u"), {}, 365))


class TestCatalogo(unittest.TestCase):
    def test_catalogo_do_projeto_e_valido(self):
        catalogo = carregar_catalogo()
        self.assertTrue(catalogo["fontes"])
        self.assertTrue(all(f["url"].startswith("https://") for f in catalogo["fontes"]))


if __name__ == "__main__":
    unittest.main()
