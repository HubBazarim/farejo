"""Testa as planilhas e o battlecard: abrem, dizem o mesmo que o banco e não executam nada.

Os arquivos são pedidos pela API, como no navegador, e reabertos com outra leitura.
"""

import json
import re
import unittest
import zipfile
from datetime import date
from io import BytesIO

import pymupdf
from openpyxl import Workbook, load_workbook

from src import excel, fichas, folha, planilhas
from src.coleta import carregar_catalogo
from tests import apoio
from tests.apoio import HOJE, pedir

BANCO_TESTE = "farejo_teste_arquivos"
ASSUNTOS = ("completa", "eventos", "concorrentes", "expansao", "regulatorio", "tendencias",
            "briefings")
ATAQUES = ('=HYPERLINK("https://mal.test","clique")', "+1+1", "-2+3", "@SUM(A1:A9)",
           "=cmd|' /C calc'!A0", "\t=1+1")


def setUpModule():
    global ambiente
    ambiente = apoio.criar_banco(BANCO_TESTE)


def tearDownModule():
    apoio.apagar_banco(BANCO_TESTE, ambiente)


class ComArquivos(apoio.ComDados):
    def abrir(self, caminho):
        status, cabecalhos, corpo = pedir(f"/api/{caminho}")
        self.assertEqual(status, 200, corpo[:300])
        self.assertEqual(cabecalhos["content-type"], excel.TIPO_XLSX)
        self.assertRegex(cabecalhos["content-disposition"],
                         r'^attachment; filename="[a-z0-9-]+\.xlsx"$')
        self.assertEqual(cabecalhos["cache-control"], "no-store")
        return load_workbook(BytesIO(corpo)), corpo

    @staticmethod
    def linhas(aba):
        """As linhas da tabela, cada uma como um dicionário pelo nome da coluna."""
        nomes = [c.value for c in aba[excel.CABECALHO] if c.value]
        return [dict(zip(nomes, (c.value for c in linha), strict=False))
                for linha in aba.iter_rows(min_row=excel.CABECALHO + 1, max_col=len(nomes))]

    def importar_briefing(self, evento):
        briefing = self.conexao.execute(
            "INSERT INTO briefings (titulo, periodo_inicio, periodo_fim, conteudo_md,"
            " json_original, hash_importacao, empresa) VALUES ('Semana', '2026-12-01', '2026-12-22',"
            " '## Resumo', %s, repeat('a', 64), 'Rede A') RETURNING id",
            (json.dumps({
                "comparacao": [{"situacao": "novo", "sinal": "+Loja", "explicacao": "Abriu.",
                                "eventos": [evento]}],
                "respostas": [{"pergunta": "expansao", "resposta": "Olhar São José.",
                               "eventos": [evento]}],
                "battlecards": [{"concorrente": "Rede B", "movimento_recente": "Abriu loja.",
                                 "pontos_fortes": ["Capilaridade"], "pontos_fracos": [],
                                 "como_responder": "Visitar clínicas.", "eventos": [evento]}],
            }),),
        ).fetchone()["id"]
        self.conexao.execute(
            "INSERT INTO insights (briefing_id, evento_id, o_que_mudou, por_que_importa, area_dona,"
            " acao_recomendada, prioridade, referencias, confianca, o_que_aconteceu, envolvidos,"
            " ameaca) VALUES (%s, %s, 'Loja nova.', 'Pressiona.', 'estrategia', '=Mapear a praça',"
            " 'alta', '[\"https://e.test\"]', 'indicio', 'Abriu.', '{Rede B,Clínicas}', '-10%%')",
            (briefing, evento))


class TestPlanilhas(ComArquivos):
    def test_so_usa_recursos_que_o_google_planilhas_le(self):
        self.evento("Loja nova", nota=4)
        _, corpo = self.abrir("planilhas/completa.xlsx")
        with zipfile.ZipFile(BytesIO(corpo)) as pacote:
            for nome in pacote.namelist():
                if nome.endswith(".xml"):
                    conteudo = pacote.read(nome).decode()
                    self.assertNotIn("dataBar", conteudo, nome)
                    self.assertNotIn("Segoe", conteudo, nome)

    def test_todas_abrem_com_capa_tabelas_e_data(self):
        self.importar_briefing(self.evento("Loja nova", nota=4))
        for assunto in ASSUNTOS:
            with self.subTest(assunto):
                livro, _ = self.abrir(f"planilhas/{assunto}.xlsx")
                capa = livro.worksheets[0]
                self.assertIn("Resumo", capa.title)
                self.assertEqual([capa["A4"].value, capa["A6"].value, capa["A7"].value],
                                 ["Exportado em", "Período analisado", "Última coleta"])
                self.assertEqual(capa["C4"].value.date(), HOJE)
                self.assertTrue(capa["C5"].value)
                # O Google Planilhas só mostra o nome da aba no índice se o link trouxer "display".
                indice = {c.hyperlink.display: c.hyperlink.location for linha in capa.iter_rows() for c in linha
                          if c.hyperlink and c.hyperlink.location}
                self.assertEqual(indice, {aba.title: f"'{aba.title}'!A1" for aba in livro.worksheets[1:]})
                nomes_de_tabela = []
                for aba in livro.worksheets[1:]:
                    self.assertLessEqual(len(aba.title), 31)
                    self.assertEqual(aba.freeze_panes, f"A{excel.CABECALHO + 1}")
                    self.assertRegex(aba["A3"].value, r"^Período: .+ Fonte: .+ Exportado em ")
                    for tabela in aba.tables.values():
                        nomes_de_tabela.append(tabela.displayName)
                        self.assertEqual(tabela.ref.split(":")[1],
                                         aba.cell(aba.max_row, len(tabela.tableColumns)).coordinate)
                        self.assertIsNotNone(tabela.autoFilter)
                self.assertTrue(nomes_de_tabela)
                self.assertEqual(len(nomes_de_tabela), len(set(nomes_de_tabela)))

    def test_completa_tem_as_partes_pedidas_e_cita_o_que_falta(self):
        self.evento("Loja nova", nota=4)
        documento = self.evento("Consulta sobre registro", nota=4)
        self.documento(documento, "em_consulta", 10)
        self.conexao.execute("INSERT INTO evento_temas (evento_id, tema, onde) VALUES (%s, %s, 'titulo')",
                             (documento, carregar_catalogo()["temas"][0]["nome"]))
        livro, _ = self.abrir("planilhas/completa.xlsx")
        for nome in ("Resumo executivo", "Indicadores", "Eventos", "Concorrentes", "Expansão",
                     "Regulatório", "Tendências", "Fontes", "Metodologia"):
            self.assertIn(nome, livro.sheetnames)
        self.assertNotIn("Briefings", livro.sheetnames)
        textos = [c.value for linha in livro["Resumo executivo"] for c in linha
                  if isinstance(c.value, str)]
        self.assertTrue(any(t.startswith("Sem dados nesta data") and "Briefings" in t
                            for t in textos))
        self.assertTrue(any(t.startswith("1. São José (SC): índice ") for t in textos))

    def test_texto_de_fora_nunca_vira_formula(self):
        for i, ataque in enumerate(ATAQUES):
            self.evento(ataque, nota=5, conteudo=ataque, url=f"https://e.test/{i}")
        self.conexao.execute("UPDATE concorrentes SET nome = '=1+1' WHERE nome = 'Rede B'")
        self.conexao.execute("UPDATE municipios SET nome = '@Cidade' WHERE codigo = 2")
        # Com um produto lido, o nome da empresa também vira cabeçalho de coluna.
        self.conexao.execute("INSERT INTO produtos (empresa_id, grupo, chave, nome, url) VALUES"
                             " (2, 'forma_farmaceutica', 'g', 'Gel', 'https://e.test')")
        self.importar_briefing(1)
        for assunto in ASSUNTOS:
            with self.subTest(assunto):
                livro, corpo = self.abrir(f"planilhas/{assunto}.xlsx")
                with zipfile.ZipFile(BytesIO(corpo)) as pacote:
                    for nome in pacote.namelist():
                        self.assertNotIn("externalLink", nome)
                        if nome.startswith("xl/worksheets/sheet"):
                            self.assertNotRegex(pacote.read(nome).decode(), r"<f[ >]")
                for aba in livro:
                    for celula in (c for linha in aba for c in linha):
                        self.assertNotEqual(celula.data_type, "f", celula.coordinate)
                        if isinstance(celula.value, str) and celula.value[:1] in tuple("=+-@"):
                            self.assertTrue(celula.quotePrefix, celula.value)
        titulos = {linha["Título"] for linha in self.linhas(
            self.abrir("planilhas/eventos.xlsx")[0]["Eventos"])}
        # O texto chega inteiro: proteger não é apagar.
        self.assertLessEqual({a for a in ATAQUES if a[0] != "\t"}, titulos)

    def test_nenhuma_parte_do_arquivo_aceita_formula(self):
        livro = excel.Livro("=1", "=2", [("Período", "=3")])
        livro.tabela("Aba", "=4", [excel.Coluna("=5"), excel.Coluna("N", 9, "inteiro")],
                     [["=6", 1]], sobre="=7", periodo="=8", fonte="=9", limites="=10")
        livro.tabela("Vazia", "=11", [excel.Coluna("X")], [], sobre="=12", periodo="x", fonte="y",
                     vazio="=13")
        livro.secao("=14")
        livro.numeros([("=15", "=16", "=17")])
        livro.lista([("=18", "=19")], "")
        aberto = load_workbook(BytesIO(livro.fechar(["=20"])))
        tipos = {c.data_type for aba in aberto for linha in aba for c in linha if c.value}
        self.assertNotIn("f", tipos)

    def test_so_enderecos_da_web_viram_link(self):
        celula = Workbook().active["A1"]
        for url, vale in (("https://a.test/x?y=1", True), ("http://a.test", True),
                          ("javascript:alert(1)", False), ("file:///c:/x", False), (None, False),
                          ('https://a.test/"x', False), ("https://a.test/" + "a" * 2100, False)):
            with self.subTest(url):
                celula.hyperlink = None
                excel.escrever(celula, excel.Link("texto", url))
                self.assertEqual((celula.value, bool(celula.hyperlink)), ("texto", vale))

    def test_texto_longo_e_caracteres_invalidos(self):
        self.assertEqual(excel.limpar("a\x00b\x0bc\ud800d\nfim"), "a b c d\nfim")
        self.assertEqual(len(excel.limpar("a" * 50_000)), excel.LIMITE_DA_CELULA)

    def test_eventos_respeitam_os_filtros_da_tela(self):
        self.evento("Novo e relevante", nota=5)
        self.evento("Novo e comum", nota=2)
        self.evento("Antigo", dias=60, nota=5)
        self.evento("Descartado", nota=5, validacao="descartado")
        self.evento("Do exterior", fonte=2, nota=4)
        for filtros in ("", "dias=30", "relevancia=4&dias=30", "categoria=mercado", "pais=US",
                        "busca=relevante", "ordem=relevantes", "validacao=descartado"):
            with self.subTest(filtros):
                tela = self.obter(f"/api/eventos?limite=100&{filtros}")
                livro, _ = self.abrir(f"planilhas/eventos.xlsx?{filtros}")
                linhas = [] if not tela["total"] else self.linhas(livro["Eventos"])
                self.assertEqual([linha["Título"] for linha in linhas],
                                 [e["titulo"] for e in tela["itens"]])
        capa = self.abrir("planilhas/eventos.xlsx?relevancia=4&dias=30&fonte=2")[0].worksheets[0]
        self.assertEqual(capa["C8"].value, "Período: últimos 30 dias; Relevância: 4 ou mais; "
                                           "Fonte: Journal")
        # Baixar a planilha não marca nada como enviado ao Claude.
        self.assertEqual(self.obter("/api/eventos?situacao=exportados")["total"], 0)

    def test_planilhas_trazem_verificacao_e_limitacoes(self):
        duvida = self.evento("Rede B anuncia loja")
        estudo = self.evento("Gel transdérmico", fonte=2)
        self.conexao.execute(
            "INSERT INTO estudos (evento_id, pmid, evidencia, limitacoes)"
            " VALUES (%s, '7', 'nao_identificada', 'Amostra pequena.')", (estudo,))
        pedir(f"/api/eventos/{duvida}/verificacao",
              {"situacao": "divergente", "nota": "O site da rede diz outra data."})
        livro, _ = self.abrir("planilhas/eventos.xlsx?validacao=divergente")
        [linha] = self.linhas(livro["Eventos"])
        self.assertEqual((linha["Verificação"], linha["Observação da verificação"]),
                         ("Fontes divergem", "O site da rede diz outra data."))
        livro, _ = self.abrir("planilhas/completa.xlsx")
        [linha] = self.linhas(livro["Estudos"])
        self.assertEqual(linha["Limitações"], "Amostra pequena.")
        mudancas = {m["Campo"]: m["Depois"] for m in self.linhas(livro["Histórico"])}
        self.assertEqual(mudancas["verificação"], "Fontes divergem")

    def test_corte_da_lista_e_avisado(self):
        self.assertEqual(planilhas._corte({"total": 2, "itens": [1, 2]}), "")
        self.assertIn("Há 6.000 eventos", planilhas._corte({"total": 6000, "itens": [1]}))

    def test_datas_e_numeros_tem_tipo_e_formato(self):
        self.evento("Meia-noite UTC", dias=3)
        self.evento("Sem data", dias=None)
        aba = self.abrir("planilhas/eventos.xlsx")[0]["Eventos"]
        datas = {linha[1].value: linha[0] for linha in aba.iter_rows(min_row=excel.CABECALHO + 1)}
        publicado = datas["Meia-noite UTC"]
        # O dia é o da publicação, e não o anterior, que sairia da conversão de fuso.
        self.assertEqual((HOJE - publicado.value.date()).days, 3)
        self.assertEqual(publicado.number_format, "dd/mm/yyyy")
        self.assertEqual(datas["Sem data"].value, "Sem data")

        livro, _ = self.abrir("planilhas/expansao.xlsx")
        cidade = livro["Expansão"]
        linha = self.linhas(cidade)[0]
        self.assertEqual((linha["Cidade"], linha["Clínicas veterinárias"], linha["População"]),
                         ("São José", 80, 100_000))
        self.assertAlmostEqual(linha["Crescimento em dois anos"], 0.33)
        self.assertEqual(sum(v for k, v in linha.items() if k.startswith("Pontos")).__round__(),
                         linha["Índice"])

    def test_numeros_iguais_aos_da_tela(self):
        self.evento("Novo", nota=4)
        livro, _ = self.abrir("planilhas/completa.xlsx?dias=30")
        tela = self.obter("/api/painel?dias=30")["indicadores"]
        planilha = {linha["Indicador"]: linha["Valor"] for linha in self.linhas(livro["Indicadores"])}
        self.assertEqual(planilha, {planilhas.INDICADORES[k]: i["valor"] for k, i in tela.items()})
        rede = next(linha for linha in self.linhas(livro["Concorrentes"])
                    if linha["Empresa"] == "Rede B")
        # Abertas, em breve e declaradas ficam em colunas próprias; ausência não é zero.
        self.assertEqual((rede["Lojas abertas"], rede["Em breve"], rede["Unidades declaradas"]),
                         (1, 1, excel.SEM_DADO))

    def test_briefing_importado_aparece_com_as_fontes(self):
        self.importar_briefing(self.evento("Loja nova", nota=4))
        livro, _ = self.abrir("planilhas/briefings.xlsx")
        acao = self.linhas(livro["Recomendações"])[0]
        self.assertEqual((acao["Prioridade"], acao["Área"], acao["Ação recomendada"],
                          acao["Confiança"], acao["Fonte principal"]),
                         ("Prioridade alta", "Estratégia", "=Mapear a praça", "Indício", "Loja nova"))
        self.assertEqual((acao["O que aconteceu"], acao["Envolvidos"], acao["Oportunidade"],
                          acao["Ameaça"], acao["Relevância"]),
                         ("Abriu.", "Rede B\nClínicas", "Não apontada", "-10%", 4))
        sinal = self.linhas(livro["Sinais"])[0]
        self.assertEqual((sinal["Situação"], sinal["Sinal"], sinal["Primeira fonte"]),
                         ("Sinal novo", "+Loja", "Loja nova"))
        self.assertEqual(self.linhas(livro["Respostas"])[0]["Pergunta"], "Onde expandir")
        self.assertEqual(self.linhas(livro["Leitura dos concorrentes"])[0]["Concorrente"], "Rede B")

    def test_banco_vazio_gera_arquivo_com_aviso(self):
        self.conexao.execute("TRUNCATE eventos, execucoes, fontes, concorrentes, redes, unidades,"
                             " municipios, briefings RESTART IDENTITY CASCADE")
        for assunto in ASSUNTOS:
            with self.subTest(assunto):
                self.abrir(f"planilhas/{assunto}.xlsx")
        aba = self.abrir("planilhas/briefings.xlsx")[0]["Briefings"]
        self.assertEqual(aba.cell(excel.CABECALHO + 1, 1).value, "Nenhum briefing importado até agora.")
        self.assertFalse(aba.tables)

    def test_pedidos_invalidos(self):
        for caminho, esperado in {
            "planilhas/outra.xlsx": 422, "planilhas/completa.xlsx?dias=1": 422,
            "planilhas/eventos.xlsx?uf=xx": 422, "planilhas/eventos.xlsx?busca=a%00": 422,
            "cidades/2/battlecard.docx": 422, "cidades/abc/battlecard.pdf": 422,
            "cidades/0/battlecard.pdf": 404, "cidades/99/battlecard.xlsx": 404,
        }.items():
            with self.subTest(caminho):
                status, _, corpo = pedir(f"/api/{caminho}")
                self.assertEqual(status, esperado)
                self.assertNotRegex(corpo.decode(), r"Traceback|psycopg|SELECT")


class TestBattlecard(ComArquivos):
    def ficha(self, codigo=2):
        return self.obter(f"/api/cidades/{codigo}")

    def pdf(self, codigo=2):
        status, cabecalhos, corpo = pedir(f"/api/cidades/{codigo}/battlecard.pdf")
        self.assertEqual((status, cabecalhos["content-type"]), (200, folha.TIPO_PDF), corpo[:300])
        return pymupdf.open(stream=corpo), cabecalhos

    @staticmethod
    def texto(documento):
        return re.sub(r"\s+", " ", " ".join(p.get_text() for p in documento))

    def test_pdf_traz_as_partes_pedidas_e_separa_fato_de_hipotese(self):
        self.importar_briefing(self.evento("Loja nova", nota=4))
        documento, cabecalhos = self.pdf()
        self.assertIn(f'filename="battlecard-sao-jose-sc-{HOJE}.pdf"',
                      cabecalhos["content-disposition"])
        texto = self.texto(documento)
        for parte in ("São José (SC)", "Fatos", "Hipóteses", "Recomendações", "Índice",
                      "Oportunidades de diferenciação", "Concorrentes identificados",
                      "Presença territorial", "Movimentos recentes", "Limites desta ficha",
                      "Fontes de comprovação", "não prova que ele não exista", "Capilaridade",
                      "Visitar clínicas.", "Rede B: Praia", "Em breve", "Saiu do site"):
            with self.subTest(parte):
                self.assertIn(parte, texto)
        for grupo in self.ficha()["analise"].values():
            for item in grupo:
                self.assertIn(re.sub(r"\s+", " ", item["texto"]), texto)

    def test_pdf_sem_analise_diz_que_nao_ha(self):
        self.assertIn("Sem análise importada", self.texto(self.pdf()[0]))

    def test_pdf_nada_sai_da_pagina_e_links_sao_da_web(self):
        for i in range(60):
            self.conexao.execute(
                "INSERT INTO unidades (rede, chave, nome, municipio, situacao)"
                " VALUES ('Rede B', %s, %s, 2, 'aberta')", (f"x{i}", f"Loja {i} " + "muito longa " * 12))
        documento, _ = self.pdf()
        self.assertGreater(len(documento), 2)
        for pagina in documento:
            self.assertIn(f"Página {pagina.number + 1} de {len(documento)}", pagina.get_text())
            for x0, y0, x1, y1, *_ in pagina.get_text("words"):
                self.assertTrue(0 <= x0 and x1 <= folha.LARGURA - folha.MARGEM + 1
                                and 0 <= y0 and y1 <= folha.ALTURA, (x0, y0, x1, y1))
            for ligacao in pagina.get_links():
                self.assertRegex(ligacao["uri"], r"^https?://")

    def test_muitos_registros_sao_cortados_so_no_pdf_e_com_aviso(self):
        ficha = self.ficha()
        ficha["registros"] = [{
            "registro": f"SC{i}", "nome": f"Farmácia {i}", "tipo": "mista", "confianca": "alta",
            "metodo": "CNAE", "situacao": "ativo", "situacao_cadastral": "ativa",
            "empresa_aberta_em": date(2020, 1, 1), "empresa": None, "autorizacoes": ["Hormônios"],
        } for i in range(40)]
        ficha["fontes"] = []
        texto = self.texto(pymupdf.open(stream=fichas.em_pdf(ficha)))
        self.assertIn(f"Mostrados {fichas.REGISTROS_NO_PDF} de 40 registros", texto)
        self.assertNotIn("Farmácia 39", texto)
        livro = load_workbook(BytesIO(fichas.em_excel(ficha)))
        self.assertEqual(len(self.linhas(livro["Registros no MAPA"])), 40)

    def test_excel_da_cidade(self):
        self.conexao.execute("UPDATE unidades SET nome = '=1+1' WHERE chave = 'a'")
        livro, corpo = self.abrir("cidades/2/battlecard.xlsx")
        tipos = {linha["Tipo"] for linha in self.linhas(livro["Leitura"])}
        self.assertEqual(tipos, {"Fato", "Hipótese", "Recomendação"})
        lojas = {linha["Loja"]: linha["Situação"] for linha in self.linhas(livro["Lojas"])}
        self.assertEqual(lojas, {"=1+1": "Aberta", "Praia": "Em breve", "Antiga": "Saiu do site"})
        with zipfile.ZipFile(BytesIO(corpo)) as pacote:
            for nome in pacote.namelist():
                self.assertNotRegex(pacote.read(nome).decode("utf-8", "ignore"), r"<f>")

    def test_cidade_sem_dados_gera_os_dois_formatos(self):
        self.assertIn("Sem dado", self.texto(self.pdf(3)[0]))
        self.abrir("cidades/3/battlecard.xlsx")

    def test_caractere_que_a_fonte_nao_tem_nao_quebra_o_pdf(self):
        pagina = folha.Folha("Título 薬", "“aspas” – travessão, ação", [])
        pagina.paragrafo("a" * 400)
        documento = pymupdf.open(stream=pagina.fechar())
        self.assertIn("“aspas” – travessão, ação", self.texto(documento))


if __name__ == "__main__":
    unittest.main()
