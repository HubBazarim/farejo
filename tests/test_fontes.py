"""Testa os coletores com amostras no formato real das fontes, sem internet."""

import json
import os
import tempfile
import unittest
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

import psycopg
from psycopg.rows import dict_row

from src import (
    coleta, coletores, consultas, estabelecimentos, expansao, indicadores, ligacoes, portfolio,
    vagas,
)
from src.coletores import ErroColeta
from src.portfolio import Produto
from tests.test_ciclo import ESQUEMA

BANCO_TESTE = "farejo_teste_fontes"
HOJE = date.today()
CABECALHO = ("UNIDADE_DA_FEDERACAO;MUNICIPIO;NUMERO_REGISTRO_ESTABELECIMENTO;STATUS_DO_REGISTRO;"
             "CNPJ;RAZAO_SOCIAL;NOME_FANTASIA;AREA_ATUACAO;ATIVIDADE;CLASSIFICACAO;"
             "CARACTERISTICA_ADICIONAL")
FONTE_MAPA = {"nome": "MAPA", "url": "https://mapa.test", "avisos": [],
              "empresas": [{"nome": "Rede B", "termos": ["rede b"]}]}


def setUpModule():
    global ambiente
    with psycopg.connect(autocommit=True) as conexao:
        conexao.execute(f"DROP DATABASE IF EXISTS {BANCO_TESTE} WITH (FORCE)")
        conexao.execute(f"CREATE DATABASE {BANCO_TESTE}")
    ambiente = patch.dict(os.environ, {"PGDATABASE": BANCO_TESTE})
    ambiente.start()
    with psycopg.connect(autocommit=True) as conexao:
        conexao.execute(ESQUEMA.read_text(encoding="utf-8"))
    coleta.evoluir_banco()


def tearDownModule():
    ambiente.stop()
    with psycopg.connect(autocommit=True) as conexao:
        conexao.execute(f"DROP DATABASE IF EXISTS {BANCO_TESTE} WITH (FORCE)")


def arquivo_mapa(*linhas: str) -> bytes:
    return "\ufeff".encode() + "\n".join((CABECALHO, *linhas)).encode()


def registro(numero, nome, situacao="Ativo", cidade="Média", uf="SP", cnpj="1" * 14, grupo=""):
    return (f"{uf};{cidade};{numero};{situacao};{cnpj};{nome};{nome};PRODUTO VETERINÁRIO;"
            f"MANIPULADOR;PRODUTO FARMACÊUTICO;{grupo}")


class TestLeitura(unittest.TestCase):
    def test_registros_do_mapa(self):
        dados = arquivo_mapa(
            registro("SP1", "Vida Farmácia Ltda", grupo="HORMÔNIOS"),
            registro("SP1", "Vida Farmácia Ltda", grupo="CITOSTÁTICOS"),
            registro("SP2", "Bicho Manipulação Ltda", "Cancelado"),
            registro("SP3", "Fulano de Tal", cnpj="12345678901"),
            registro("SP4", "Vacinas Ltda").replace("MANIPULADOR", "FABRICANTE"),
        )
        lidos = estabelecimentos.ler_registros(dados)
        self.assertEqual([(r["registro"], r["situacao"], r["autorizacoes"]) for r in lidos],
                         [("SP1", "ativo", ["Citostáticos", "Hormônios"]), ("SP2", "cancelado", [])])
        for ruim in (b"A;B\n1;2", arquivo_mapa()):
            with self.assertRaises(ErroColeta):
                estabelecimentos.ler_registros(ruim)

    def test_nome_de_pessoa_nao_e_gravado(self):
        nomes = estabelecimentos.nomes_publicaveis
        for pessoa in ("Fulano de Tal", "FULANO DE TAL - ME", "Fulana Souza EPP"):
            self.assertEqual(nomes(pessoa, pessoa),
                             {"razao_social": None, "nome": estabelecimentos.NOME_OMITIDO})
        self.assertEqual(nomes("FULANO DE TAL ME", "Botica Central"),
                         {"razao_social": None, "nome": "Botica Central"})
        self.assertEqual(nomes("Vida Farmácia Ltda", ""),
                         {"razao_social": "Vida Farmácia Ltda", "nome": "Vida Farmácia Ltda"})

    def test_classificacao_dos_estabelecimentos(self):
        redes = [(7, ["rede b"], {10})]
        casos = [
            ("Rede B Manipulação", 10, None, "rede", "alta"),
            ("Rede B Manipulação", 11, None, "rede", "media"),
            ("Vida Farmácia", 10, "4771704", "veterinaria", "alta"),
            ("Vida Farmácia", 10, "4771702", "mista", "alta"),
            ("Vida Pet Farmácia", 10, "4771702", "veterinaria", "media"),
            ("Vida Farmácia", 10, None, "mista", "baixa"),
            ("Biopharma", 10, None, "mista", "baixa"),
            ("Amigo Vet", 10, None, "veterinaria", "media"),
            ("Alfa Ltda", 10, "2122000", "industria", "alta"),
            ("Alfa Ltda", 10, None, "nao_identificado", "baixa"),
        ]
        for nome, municipio, cnae, tipo, confianca in casos:
            with self.subTest(nome=nome, cnae=cnae):
                r = estabelecimentos.classificar(
                    {"nome": nome, "razao_social": None, "municipio": municipio,
                     "cnae_principal": cnae}, redes)
                self.assertEqual((r["tipo"], r["confianca"]), (tipo, confianca))
                self.assertTrue(r["metodo"].startswith("Registro de manipulador no MAPA; "))
                self.assertEqual(r["empresa_id"], 7 if tipo == "rede" else None)

    def test_cnpj_ignora_socios(self):
        lido = estabelecimentos.ler_cnpj(json.dumps({
            "cnae_fiscal": 4771702, "cnaes_secundarios": [{"codigo": 4771704}, {"codigo": 0}],
            "data_inicio_atividade": "2020-01-02", "descricao_situacao_cadastral": "ATIVA",
            "porte": "MICRO EMPRESA", "codigo_natureza_juridica": 2062,
            "qsa": [{"nome_socio": "Fulano de Tal"}],
        }).encode())
        self.assertNotIn("Fulano", str(lido))
        self.assertEqual((lido["cnae_principal"], lido["cnaes_secundarios"], lido["individual"]),
                         ("4771702", ["4771704"], False))
        with self.assertRaises(ErroColeta):
            estabelecimentos.ler_cnpj(b"{}")

    def test_catalogos(self):
        def nomes(leitor, texto):
            return [p.nome for p in portfolio.LEITORES[leitor](texto.encode())]

        self.assertEqual(nomes("formula_animal", '<h2 class="_f40">Topo</h2>'
                               '<h2 class="_f18 _700">Pasta oral</h2>'), ["Pasta oral"])
        self.assertEqual(nomes("drogavet", "<loc>https://www.drogavet.com.br/forma/geis-otologicos/"
                               "</loc><loc>https://www.drogavet.com.br/outra/</loc>"),
                         ["Geis otologicos"])
        self.assertEqual(nomes("vet_formula", "<h2>Topo</h2><h2>Qualidade em medicamentos</h2>"
                               "<h3>Colírio</h3><h2>Perguntas</h2><h3>Fim</h3>"), ["Colírio"])
        self.assertEqual(nomes("up_vet_formas", '<div class="boxManipulado"><h3>Sopa</h3></div>'
                               '<h3>ÁREA DO FRANQUEADO</h3>'), ["Sopa"])
        [produto] = portfolio.ler_up_vet_linha(
            '<div class="product"><h5 class="product-title">BANHO A SECO - 200ML - A PARTIR DE</h5>'
            '<span class="amount">R$ 39.90</span></div>'.encode())
        self.assertEqual((produto.nome, produto.preco, produto.moeda),
                         ("BANHO A SECO - 200ML", Decimal("39.90"), "BRL"))
        base = "<loc>https://www.wedgewood.com/products/acarbose/?sku=A{}&amp;form={}</loc>"
        [produto] = portfolio.ler_wedgewood(
            (base.format(1, "oral+oil") + base.format(2, "capsule")).encode())
        self.assertEqual((produto.nome, produto.detalhes), ("Acarbose", "capsule, oral oil"))
        with self.assertRaises(ErroColeta):
            portfolio.ler_vet_formula(b"<h2>Outro site</h2>")

    def test_vitrine_sorteada_junta_varias_leituras(self):
        paginas = [["A", "B"], ["B", "C"], ["A", "C"], ["B", "A"], ["C", "A"], ["D", "A"]]
        def ler(_):
            return [Produto(n) for n in paginas.pop(0)]
        with (patch.object(portfolio, "baixar"), patch.object(portfolio.time, "sleep"),
              patch.dict(portfolio.LEITORES, {"x": ler})):
            lidos = portfolio.baixar_catalogo({"leitor": "x", "url": "", "vitrine_sorteada": True})
        # Para depois de três leituras seguidas sem novidade.
        self.assertEqual([p.nome for p in lidos], ["A", "B", "C"])

    def test_consultas_publicas(self):
        def bloco(titulo, periodo):
            return (f'<article class="tileItem"><a class="url" href="https://gov.test/{titulo}">'
                    f'{titulo}</a><span class="description">{periodo}</span></article>')

        itens = coletores.ler_consultas(
            (bloco("Aberta", "Início: 10/12/2026 - Término: 10/01/2027")
             + bloco("Fechada", "Início: 14.04.2026 - Término: 29.05.2026")
             + bloco("Trocada", "Início: 16.12.2026 - Término: 15.02.2026")
             + bloco("Vazia", "")).encode(), date(2026, 12, 23))
        self.assertEqual([i.documento["situacao"] for i in itens],
                         ["em_consulta", "consulta_encerrada", "nao_identificada",
                          "nao_identificada"])
        self.assertEqual(itens[0].documento["prazo_em"], date(2027, 1, 10))
        self.assertIsNone(itens[2].documento["prazo_em"])
        self.assertIn("anterior ao início", itens[2].conteudo)

    def test_propostas_de_norma(self):
        base = "https://gov.test/atos"
        pagina = (f'<div id="content"><table><tr><td><a href="{base}/minuta/view">Minuta de Portaria'
                  '</a></td><td>17/11/2026 16h21</td></tr><tr><td><a href="https://outro.test">x</a>'
                  "</td></tr></table></div>")
        [item] = coletores.ler_atos(pagina.encode(), base)
        self.assertEqual((item.documento["natureza"], item.publicado_em),
                         ("proposta", datetime(2026, 11, 17, tzinfo=UTC)))
        with patch.object(coletores, "baixar", return_value=b"%PDF-imagem") as baixar:
            item.completar(item)
        baixar.assert_called_once_with(f"{base}/minuta")
        self.assertIn("sem texto pesquisável", item.conteudo)
        self.assertEqual(coletores.ler_atos(b'<div id="content"></div>', base), [])

    def test_redirecionamento_para_a_rede_interna_e_recusado(self):
        for url in ("http://127.0.0.1/", "http://10.0.0.5/", "http://[::1]/", "file:///etc/passwd",
                    "http://169.254.169.254/"):
            self.assertFalse(coletores.destino_publico(url), url)
        self.assertTrue(coletores.destino_publico("https://8.8.8.8/"))

    def test_indicadores(self):
        futuro = HOJE + timedelta(days=9)
        dados = json.dumps([{"data": "01/11/2026", "valor": "4.82"},
                            {"data": f"{futuro:%d/%m/%Y}", "valor": "13.75"}])
        self.assertEqual(indicadores.ler_bcb(dados.encode()), {date(2026, 11, 1): Decimal("4.82")})

        dados = json.dumps({"data": {"list": [{"coNcm": "96020010", "year": "2026",
            "monthNumber": "11", "metricFOB": "2961228", "metricKG": "140907"}]}})
        self.assertEqual(indicadores.ler_importacoes(dados.encode(), "ncm"),
                         {"96020010": {date(2026, 11, 1): (Decimal(2961228), Decimal(140907))}})

        def tabela(coluna, valor):
            return (f"<table><tr><th>Ano</th><th>{coluna}</th></tr>"
                    f"<tr><td>2025</td><td>{valor}</td></tr></table>")
        faturamento, gatos = indicadores.ler_sindan(
            (tabela("Faturamento · R$ bilhões", "12,859") + tabela("Cães e gatos", "25%")).encode())
        self.assertEqual((faturamento, gatos), ({date(2025, 12, 31): Decimal("12.859")},
                                                {date(2025, 12, 31): Decimal(25)}))
        numeros = indicadores.ler_abf(
            "<p>R$ 301,7 Bilhões em faturamento 202.444 Operações 3.297 Redes</p>".encode())
        self.assertEqual([v[2] for v in numeros.values()],
                         [Decimal("301.7"), Decimal(202444), Decimal(3297)])
        for ler in (indicadores.ler_sindan, indicadores.ler_abf, indicadores.ler_bcb):
            with self.assertRaises(ErroColeta):
                ler(b"<p>mudou</p>")

    def test_catalogo_real_e_valido(self):
        catalogo = coleta.carregar_catalogo()
        self.assertGreaterEqual(len(catalogo["fontes"]), 38)
        for fonte in catalogo["fontes"]:
            self.assertTrue(fonte["origem"], fonte["nome"])


class TestGravacao(unittest.TestCase):
    def setUp(self):
        self.conexao = psycopg.connect(autocommit=True)
        self.addCleanup(self.conexao.close)
        self.conexao.execute(
            "TRUNCATE eventos, execucoes, fontes, concorrentes, redes, unidades, municipios,"
            " indicadores, series, escassez, historico RESTART IDENTITY CASCADE"
        )
        self.conexao.execute("""
            INSERT INTO concorrentes (nome, tipo) VALUES ('Rede A', 'franquia'), ('Rede B', 'outro');
            INSERT INTO minha_empresa (empresa) VALUES ('Rede A');
            INSERT INTO municipios (codigo, nome, uf, regiao_imediata, populacao)
                VALUES (1, 'Média', 'SP', 'R', 1000), (2, 'Grande', 'SP', 'R', 9000);
            INSERT INTO fontes (nome, url, formato, categoria, orgao)
                VALUES ('MAPA', 'https://mapa.test', 'csv', 'regulatorio', 'MAPA');
        """)

    def ler(self, consulta):
        return self.conexao.execute(consulta).fetchall()

    def historico(self, tabela):
        with psycopg.connect(row_factory=dict_row) as conexao:
            return [(h["item"], h["campo"], h["valor_anterior"], h["valor_novo"])
                    for h in consultas.listar_historico(conexao, tabela, 20)]

    def mapa(self, *linhas):
        return estabelecimentos.gravar_registros(
            self.conexao, FONTE_MAPA, estabelecimentos.ler_registros(arquivo_mapa(*linhas)))

    def test_registros_novos_e_cancelados_viram_eventos(self):
        a, b = registro("SP1", "Vida Farmácia Ltda"), registro("SP2", "Rede B Ltda", cidade="Grande")
        self.assertEqual(self.mapa(a), [])  # A primeira leitura é só o ponto de partida.
        [novo] = self.mapa(a, b)
        self.assertIn("Novo manipulador registrado no MAPA: Rede B Ltda, Grande (SP)", novo.titulo)
        self.assertEqual(novo.municipio, 2)
        self.assertEqual(self.mapa(a, b), [])
        [cancelado] = self.mapa(a, registro("SP2", "Rede B Ltda", "Cancelado", "Grande"))
        self.assertIn("cancelado", cancelado.titulo)
        self.assertEqual(self.historico("estabelecimentos"),
                         [("Rede B Ltda, Grande", "situacao", "ativo", "cancelado")])

    def test_lista_incompleta_do_mapa_nao_altera_nada(self):
        self.mapa(*(registro(f"SP{n}", "Vida Farmácia Ltda") for n in range(10)))
        with self.assertRaises(ErroColeta):
            self.mapa(registro("SP1", "Vida Farmácia Ltda"))
        self.assertEqual(self.ler("SELECT count(*) FROM estabelecimentos WHERE situacao='ativo'"),
                         [(10,)])

    def test_importacao_manual_do_arquivo_oficial(self):
        with tempfile.TemporaryDirectory() as pasta:
            arquivo = Path(pasta) / "mapa.csv"
            arquivo.write_bytes(arquivo_mapa(registro("SP1", "Vida Farmácia Ltda")))
            self.assertEqual(estabelecimentos.importar(arquivo), 1)
            arquivo.write_bytes(b"outra coisa")
            with self.assertRaises(ErroColeta):
                estabelecimentos.importar(arquivo)
        self.assertEqual(self.ler("SELECT nome, municipio, metodo <> '' FROM estabelecimentos"),
                         [("Vida Farmácia Ltda", 1, True)])

    def test_muitas_mudancas_viram_um_evento(self):
        self.mapa(registro("SP0", "Vida Farmácia Ltda"))
        itens = self.mapa(*(registro(f"SP{n}", "Vida Farmácia Ltda") for n in range(20)))
        self.assertEqual(len(itens), 1)
        self.assertIn("19 registros", itens[0].titulo)

    def test_cnpj_completa_a_classificacao(self):
        self.mapa(registro("SP1", "Vida Farmácia Ltda", cnpj="1" * 14),
                  registro("SP2", "Fulana Farmácia", cnpj="2" * 14),
                  registro("SP3", "Terceira Farmácia Ltda", cnpj="3" * 14))

        def baixar(url):
            if url.endswith("3"):
                raise ErroColeta("A fonte respondeu HTTP 503.")
            return json.dumps({
                "cnae_fiscal": 4771704, "cnaes_secundarios": [], "porte": "DEMAIS",
                "data_inicio_atividade": "2025-05-01", "descricao_situacao_cadastral": "ATIVA",
                "codigo_natureza_juridica": 2135 if url.endswith("2") else 2062}).encode()

        fonte = {**FONTE_MAPA, "url": "https://cnpj.test/", "avisos": []}
        with patch.object(estabelecimentos, "baixar", baixar):
            self.assertEqual(estabelecimentos.coletar_cnpj(self.conexao, fonte), (2, []))
        self.assertEqual(len(fonte["avisos"]), 1)
        esperado = [("Vida Farmácia Ltda", "Vida Farmácia Ltda", "veterinaria", "alta"),
                    (estabelecimentos.NOME_OMITIDO, None, "veterinaria", "alta"),
                    ("Terceira Farmácia Ltda", "Terceira Farmácia Ltda", "mista", "baixa")]
        consulta = "SELECT nome, razao_social, tipo, confianca FROM estabelecimentos ORDER BY registro"
        self.assertEqual(self.ler(consulta), esperado)
        # Reler o arquivo do MAPA não desfaz a classificação nem traz o nome de volta.
        self.mapa(registro("SP1", "Vida Farmácia Ltda", cnpj="1" * 14),
                  registro("SP2", "Fulana Farmácia", cnpj="2" * 14),
                  registro("SP3", "Terceira Farmácia Ltda", cnpj="3" * 14))
        self.assertEqual(self.ler(consulta), esperado)
        self.assertEqual(self.ler("SELECT * FROM historico"), [])

    def test_mudancas_do_catalogo(self):
        fonte = {"nome": "C", "url": "https://b.test", "concorrente": "Rede B", "grupo": "produto"}
        def gravar(*produtos):
            return [i.titulo.split(" (")[0] for i in
                    portfolio.gravar_catalogo(self.conexao, fonte, list(produtos))]
        banho = Produto("Banho", preco=Decimal("39.90"), moeda="BRL")
        floral, sopa = Produto("Floral"), Produto("Sopa")
        self.assertEqual(gravar(banho, floral), [])
        self.assertEqual(gravar(banho, floral), [])
        caro = Produto("Banho", preco=Decimal("44.90"), moeda="BRL")
        self.assertEqual(gravar(caro, floral, sopa),
                         ["Rede B mudou o preço de Banho de R$ 39,90 para R$ 44,90",
                          "Rede B incluiu Sopa"])
        self.assertEqual(gravar(caro, floral), ["Rede B retirou do site Sopa"])
        self.assertEqual(gravar(caro, floral, sopa), ["Rede B voltou a anunciar Sopa"])
        self.assertIn(("Rede B: Banho", "preco", "39.90", "44.90"), self.historico("produtos"))
        with self.assertRaises(ErroColeta):
            gravar(caro)
        # Numa vitrine sorteada, a ausência só conta depois da tolerância.
        fonte["tolerancia_dias"] = 14
        self.assertEqual(gravar(caro, floral), [])
        self.conexao.execute("UPDATE produtos SET ultima_vista = ultima_vista - 14")
        self.assertEqual(gravar(caro, floral), ["Rede B retirou do site Sopa"])
        # As mudanças da empresa escolhida também são registradas: a escolha pode mudar depois.
        fonte["concorrente"] = "Rede A"
        gravar(banho)
        self.assertEqual(gravar(banho, sopa), ["Rede A incluiu Sopa"])

    def test_revisao_de_indicador_fica_no_historico(self):
        serie = {"nome": "s", "titulo": "Série", "grupo": "economia", "unidade": "%",
                 "periodicidade": "mensal", "natureza": "oficial", "metodologia": "m"}
        dia = date(2026, 11, 1)
        for valor in ("4.8", "4.8", "4.9"):
            indicadores.gravar_serie(self.conexao, {"nome": "MAPA"}, serie, {dia: Decimal(valor)})
        self.assertEqual(self.historico("indicadores"), [("s 2026-11-01", "valor", "4.8", "4.9")])
        indicadores.gravar_serie(self.conexao, {"nome": "MAPA"}, serie,
                                 {date(2025, 11, 1): Decimal("4.0")})
        with psycopg.connect(row_factory=dict_row) as conexao:
            [lida] = indicadores.listar_series(conexao)
        self.assertEqual((lida["valor"], lida["variacao"]), (Decimal("4.9"), Decimal("22.5")))

    def test_importacoes_pedem_anos_inteiros_e_descartam_o_excesso(self):
        pedidos = []
        def baixar(url, corpo=None):
            if corpo is None:
                return b'{"data": {"year": "2026", "monthNumber": "11"}}'
            pedidos.append(corpo["period"])
            return json.dumps({"data": {"list": [
                {"coNcm": "1", "year": ano, "monthNumber": mes, "metricFOB": "5", "metricKG": "1"}
                for ano, mes in (("2024", "10"), ("2024", "11"), ("2026", "11"))]}}).encode()
        fonte = {"nome": "MAPA", "url": "https://comex.test",
                 "produtos": [{"nivel": "ncm", "codigo": "1", "titulo": "t", "nota": "n"}]}
        with patch.object(indicadores, "baixar", baixar):
            self.assertEqual(indicadores.coletar_importacoes(self.conexao, fonte), (4, []))
        self.assertEqual(pedidos, [{"from": "2024-01", "to": "2026-12"}])
        self.assertEqual(self.ler("SELECT DISTINCT data FROM indicadores ORDER BY 1"),
                         [(date(2024, 11, 1),), (date(2026, 11, 1),)])

    def test_escassez_so_avisa_sobre_substancias_veterinarias(self):
        self.conexao.execute(
            "INSERT INTO produtos (empresa_id, grupo, chave, nome, url)"
            " VALUES (2, 'substancia', 'furosemide', 'Furosemide', 'https://w.test')")
        fonte = {"url_publica": "https://fda.test"}
        def ler(*nomes):
            return indicadores.ler_escassez([
                {"generic_name": n, "initial_posting_date": "04/07/2020", "update_date": "x"}
                for n in nomes])
        def gravar(*nomes):
            return [i.titulo.split(" (")[0] for i in
                    indicadores.gravar_escassez(self.conexao, fonte, ler(*nomes))]
        self.assertEqual(ler("A", "A")[0]["apresentacoes"], 2)
        self.assertEqual(gravar("Cisplatin Injection"), [])
        self.assertEqual(gravar("Cisplatin Injection", "Furosemide Injection", "Outra"),
                         ["FDA: falta de Furosemide Injection nos EUA"])
        self.assertEqual(gravar("Cisplatin Injection"),
                         ["FDA: fim da falta de Furosemide Injection nos EUA"])

    def test_mesma_noticia_em_dois_enderecos_entra_uma_vez(self):
        def gravar(endereco, texto="Mesmo texto"):
            item = coletores.Item("Notícia", f"https://blog.test/{endereco}", texto,
                                  publicado_em=datetime(HOJE.year, HOJE.month, HOJE.day, tzinfo=UTC))
            return coleta.gravar_evento(self.conexao, item, {"categoria": "mercado"}, 1, None,
                                        {"idade_maxima_dias": 365}, [])
        self.assertEqual([gravar("a"), gravar("a"), gravar("a-2"), gravar("a-3", "Texto revisto")],
                         [coleta.NOVO, coleta.REPETIDO, coleta.REPETIDO, coleta.REPETIDO])

    def test_estudo_ja_guardado_recebe_as_limitacoes_na_releitura(self):
        def gravar(limitacoes):
            estudo = {"pmid": "7", "doi": None, "revista": "Vet J", "autores": [], "tipos": [],
                      "instituicao": None, "descritores": [], "objetivo": None, "metodologia": None,
                      "resultados": None, "conclusao": None, "limitacoes": limitacoes}
            item = coletores.Item("Gel", "https://pubmed.test/7", "texto", estudo=estudo,
                                  publicado_em=datetime(HOJE.year, HOJE.month, HOJE.day, tzinfo=UTC))
            return coleta.gravar_evento(self.conexao, item, {"categoria": "desenvolvimento"}, 1, None,
                                        {"idade_maxima_dias": 365}, [])
        self.assertEqual([gravar(None), gravar("Amostra pequena.")], [coleta.NOVO, coleta.REPETIDO])
        self.assertEqual(self.ler("SELECT limitacoes FROM estudos"), [("Amostra pequena.",)])

    def test_ficha_da_consulta_acompanha_o_prazo(self):
        def item(prazo):
            return coletores.Item("Consulta", "https://gov.test/c", "texto", documento={
                "natureza": "consulta_publica", "situacao": "em_consulta",
                "inicio_em": HOJE, "prazo_em": prazo})
        fonte = {"categoria": "regulatorio", "orgao": "MAPA"}
        def gravar(prazo):
            coleta.gravar_evento(self.conexao, item(prazo), fonte, 1, None,
                                 {"idade_maxima_dias": 365}, [])
        gravar(HOJE)
        gravar(HOJE + timedelta(days=30))
        self.assertEqual(self.ler("SELECT prazo_em, situacao FROM documentos"),
                         [(HOJE + timedelta(days=30), "em_consulta")])
        self.conexao.execute("UPDATE documentos SET prazo_em = CURRENT_DATE - 1")
        ligacoes.atualizar(self.conexao, {"concorrentes": []})
        self.assertEqual(self.ler("SELECT situacao FROM documentos"), [("consulta_encerrada",)])

    def test_registro_manual_de_vaga(self):
        vaga = {"empresa_id": 2, "cargo": " Farmacêutico   RT ", "cidade": "media", "uf": "SP",
                "publicada_em": HOJE, "url": "https://vaga.test/1"}
        self.assertTrue(vagas.registrar(self.conexao, vaga)["nova"])
        self.assertFalse(vagas.registrar(self.conexao, {**vaga, "cidade": "Grande"})["nova"])
        with psycopg.connect(row_factory=dict_row) as conexao:
            [lida] = vagas.listar(conexao)
        self.assertEqual((lida["cargo"], lida["empresa"], lida["cidade"], lida["ela_tem"]),
                         ("Farmacêutico RT", "Rede B", "Grande", None))
        for erro in ({"cidade": "Lugar nenhum"}, {"empresa_id": 99},
                     {"publicada_em": HOJE + timedelta(days=1)}):
            with self.assertRaises(vagas.VagaInvalida):
                vagas.registrar(self.conexao, {**vaga, **erro})

    def test_fonte_parada_e_sinalizada(self):
        catalogo = {"concorrentes": [], "idade_maxima_dias": 365, "fontes": [
            {"nome": "Blog", "coletor": "feed", "url": "https://blog.test", "formato": "rss",
             "categoria": "mercado"}]}
        antigo = coletores.Item("Velho", "https://blog.test/1",
                                publicado_em=datetime(2023, 9, 29, tzinfo=UTC))
        coleta.sincronizar_catalogo(self.conexao, catalogo)
        with patch.dict(coletores.COLETORES, {"feed": lambda *_: [antigo]}):
            self.assertEqual(coleta.coletar_fonte(self.conexao, catalogo["fontes"][0], catalogo), 0)
        with psycopg.connect(row_factory=dict_row) as conexao:
            [fonte] = consultas.listar_fontes(conexao)
        self.assertEqual((fonte["parada"], fonte["ultima_publicacao"]), (True, date(2023, 9, 29)))

        # Num documento oficial, a data pode aparecer só depois de abrir o arquivo.
        def completar(item):
            item.publicado_em = datetime(HOJE.year, HOJE.month, HOJE.day, tzinfo=UTC)
        oficio = coletores.Item("Ofício", "https://blog.test/2", "texto", completar=completar)
        with patch.dict(coletores.COLETORES, {"feed": lambda *_: [oficio]}):
            coleta.coletar_fonte(self.conexao, catalogo["fontes"][0], catalogo)
        with psycopg.connect(row_factory=dict_row) as conexao:
            [fonte] = consultas.listar_fontes(conexao)
        self.assertEqual((fonte["parada"], fonte["ultima_publicacao"]), (False, HOJE))

    def test_panoramas_e_consultas_com_banco_vazio_e_preenchido(self):
        def panoramas():
            with psycopg.connect(row_factory=dict_row) as conexao:
                return [montar(conexao) for _, _, _, montar in coleta.PANORAMAS]
        self.assertEqual(panoramas(), [None] * 4)
        self.mapa(registro("SP1", "Vida Farmácia Ltda"))
        self.conexao.execute("UPDATE estabelecimentos SET situacao_cadastral = 'baixada'")
        portfolio.gravar_catalogo(self.conexao, {"concorrente": "Rede B", "grupo": "produto",
            "url": "https://b.test"}, [Produto("Banho", preco=Decimal("39.90"), moeda="BRL")])
        registros, catalogo, mercado, escassez = panoramas()
        self.assertIn("Há 1 registros ativos de manipulador em 1 cidades", registros)
        self.assertIn("1 têm o CNPJ baixado, inapto ou suspenso", registros)
        self.assertIn("Banho (BRL 39.90)", catalogo)
        self.assertEqual((mercado, escassez), (None, None))
        with psycopg.connect(row_factory=dict_row) as conexao:
            lidos = estabelecimentos.listar(conexao, "SP", 1, "mista", 10, 0)
            self.assertEqual((lidos["total"], lidos["itens"][0]["confianca"]), (1, "baixa"))
            self.assertEqual(portfolio.listar(conexao, 2, None, 10)["resumo"][0]["com_preco"], 1)


if __name__ == "__main__":
    unittest.main()
