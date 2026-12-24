"""Testa os dados de expansão, o comparativo de redes e o lote estratégico, sem internet."""

import io
import json
import os
import unittest
import zipfile
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from unittest.mock import MagicMock, patch

import psycopg
from psycopg.rows import dict_row

from src import analise, coleta, coletores, consultas, expansao, territorio
from src.coletores import ErroColeta, Item
from src.expansao import Localizador, Unidade
from tests.test_ciclo import ESQUEMA

BANCO_TESTE = "farejo_teste_expansao"
FONTE_PROPRIA = {"nome": "Própria", "rede": "Rede A", "url": "https://a.test",
                 "coletor": "unidades", "leitor": "formula_animal"}
FONTE_RIVAL = {"nome": "Rival", "rede": "Rede B", "url": "https://b.test",
               "coletor": "unidades", "leitor": "drogavet"}


def setUpModule():
    global ambiente
    with psycopg.connect(autocommit=True) as conexao:
        conexao.execute(f"DROP DATABASE IF EXISTS {BANCO_TESTE} WITH (FORCE)")
        conexao.execute(f"CREATE DATABASE {BANCO_TESTE}")
    ambiente = patch.dict(os.environ, {"PGDATABASE": BANCO_TESTE})
    ambiente.start()
    with psycopg.connect(autocommit=True) as conexao:
        conexao.execute(ESQUEMA.read_text(encoding="utf-8"))
        conexao.execute(
            "INSERT INTO fontes (nome, url, formato, categoria)"
            " VALUES ('Antiga', 'https://antiga.test', 'rss', 'mercado')"
        )
    # Duas vezes: a evolução precisa ser repetível e preservar os dados.
    coleta.evoluir_banco()
    coleta.evoluir_banco()


def tearDownModule():
    ambiente.stop()
    with psycopg.connect(autocommit=True) as conexao:
        conexao.execute(f"DROP DATABASE IF EXISTS {BANCO_TESTE} WITH (FORCE)")


class TestLeitores(unittest.TestCase):
    def test_unidades_formula_animal(self):
        def loja(nome, endereco):
            return f"""<div class="box-1"><h2>{nome}</h2><p class="endereco">{endereco}</p></div>"""

        lojas = [loja("Rio de Janeiro &#8211; RJ (Tijuca)", "Rua A, 1"),
                 loja("Macaé &#8211; RJ", "Em breve!"),
                 loja("Niterói &#8211; RJ", "Rua C, 3"), loja("Niterói &#8211; RJ", "Rua B, 2")]
        html = "<p>RJ 4 unidades</p>" + "".join(lojas)
        lidas = expansao.ler_unidades_formula_animal(html.encode(), "RJ")
        self.assertEqual([(u.cidade, u.situacao) for u in lidas],
                         [("Macaé", "anunciada"), ("Niterói", "aberta"), ("Niterói", "aberta"),
                          ("Rio de Janeiro", "aberta")])
        self.assertEqual(len({u.chave for u in lidas}), 4)
        embaralhada = "<p>RJ 4 unidades</p>" + "".join(reversed(lojas))
        self.assertEqual(expansao.ler_unidades_formula_animal(embaralhada.encode(), "RJ"), lidas)

        with self.assertRaises(ErroColeta):
            expansao.ler_unidades_formula_animal(html.encode(), "SP")

        vazio = "<p>Não encontramos cidades para a sua busca.</p>".encode()
        self.assertEqual(expansao.ler_unidades_formula_animal(vazio, "AM"), [])
        with self.assertRaises(ErroColeta):
            expansao.ler_unidades_formula_animal(b"<p>RJ 4 unidades</p><div>novo</div>", "RJ")

    def test_unidades_drogavet(self):
        html = """<div id="unidades-list"><ul>
          <li data-telefone="(62) 3000-0000">GOIÂNIA</li>
          <li data-telefone="">LAVRAS (EM BREVE)</li>
          <li data-telefone="">ASSUNÇÃO/ PARAGUAI (EM BREVE)</li></ul></div>""".encode()
        goiania, lavras, exterior = expansao.ler_unidades_drogavet(html)
        self.assertEqual((goiania.ufs, goiania.situacao), (["GO"], "aberta"))
        self.assertEqual((lavras.cidade, lavras.situacao), ("LAVRAS", "anunciada"))
        self.assertEqual((exterior.nome, exterior.cidade), ("Assunção (Paraguai)", ""))
        self.assertEqual(expansao.ler_unidades_drogavet(b"<p>mudou</p>"), [])

    def test_unidades_vet_formula_e_up_vet(self):
        html = """<ul class="pg-lojas"><li><h2>Campinas</h2>
          <p>Av. X, 1 – SP - CEP 13000-000</p></li></ul>""".encode()
        self.assertEqual(expansao.ler_unidades_vet_formula(html)[0].ufs, ["SP"])
        opcoes = "<option value=''>Escolha</option><option value='7'>&nbsp;Lavras</option>"
        self.assertEqual(expansao.ler_cidades_up_vet(opcoes.encode()), [("7", "Lavras")])

        def caixa(numero, nome, endereco):
            return (f"<div class='boxUnidade'><h3 data-idunidade='{numero}'>{nome}</h3>"
                    f"<p>Endereço: {endereco}</p></div>")

        html = (caixa(1, "UPVET TOLEDO", "Rua A") + caixa(2, "UPVET STORE", "Em breve")
                + caixa(3, "UPVET CENTRO DE ANÁLISES", "Rua B"))
        lidas = expansao.ler_unidades_up_vet(html.encode(), "Toledo", "PR")
        self.assertEqual([(u.chave, u.situacao) for u in lidas], [("1", "aberta"), ("2", "anunciada")])
        self.assertEqual(expansao.ler_unidades_up_vet(b"", "Lavras", "MG"), [])

    def test_perfil_de_franquia(self):
        html = """<p>VALOR DE INVESTIMENTO a partir de R$ 300.000</p><p>NÚMERO DE UNIDADES
          <span>1.104</span></p>Fundação: 2001 Início da franquia REDE X: 2005
          Dados atualizados pela franquia em 12/08/2026""".encode()
        self.assertEqual(
            expansao.ler_perfil(html),
            {"unidades": 1104, "investimento": 300000, "data": date(2026, 8, 12), "fundada": 2001,
             "franquia": 2005, "abf": None},
        )
        with self.assertRaises(ErroColeta):
            expansao.ler_perfil(b"<p>outra coisa</p>")

    def test_ibge_diferencia_zero_de_nao_divulgado(self):
        series = [{"localidade": {"id": str(i)}, "serie": {"2024": v}}
                  for i, v in enumerate(("12", "-", "...", "X"))]
        dados = json.dumps([{"resultados": [{"series": series}]}]).encode()
        valores = [s["2024"] for s in expansao.ler_serie(dados).values()]
        self.assertEqual(valores, [12, 0, None, None])
        with self.assertRaises(ErroColeta):
            expansao.ler_serie(b"[]")

    def test_cidade_homonima_nao_e_adivinhada(self):
        localizador = Localizador([
            (1, "Bonito", "MS", 24_000), (2, "Bonito", "PE", 37_000),
            (3, "Belém", "PA", 1_300_000), (4, "Belém", "PB", 17_000),
        ])
        self.assertIsNone(localizador.codigo("Bonito", []))
        self.assertEqual(localizador.codigo("BONITO", ["MS"]), 1)
        self.assertEqual(localizador.codigo("Belém do Pará", []), 3)
        self.assertIsNone(localizador.codigo("Belém", ["SP"]))

    def test_patentes_de_uso_animal(self):
        def despacho(codigo, classe, titulo):
            return f"""<despacho><codigo>{codigo}</codigo><titulo>Concessão</titulo>
              <processo-patente><numero inid="21">BR {titulo[:3]}</numero>
              <classificacao-internacional>{classe}</classificacao-internacional>
              <titulo inid="54">{titulo}</titulo><titular><nome-completo>ACME</nome-completo>
              </titular></processo-patente></despacho>"""

        xml = "<revista>" + "".join([
            despacho("16.1", "A61K 9/06", "GEL PARA CÃES"),
            despacho("16.1", "A61K 9/06", "Comprimido para adultos"),
            despacho("8.6", "A61K 9/06", "Pasta para gatos"),
            despacho("16.1", "B60R 1/00", "Assento para cães"),
        ]) + "</revista>"
        arquivo = io.BytesIO()
        with zipfile.ZipFile(arquivo, "w") as pacote:
            pacote.writestr("Patente_1.xml", xml)
        itens = coletores.ler_patentes(arquivo.getvalue(), "https://i.test/P1.zip", date(2026, 12, 22))
        self.assertEqual([i.titulo for i in itens], ["Patente BR GEL: Gel para cães"])
        with self.assertRaises(ErroColeta):
            coletores.ler_patentes(b"truncado", "u", date(2026, 12, 22))

    def test_pubmed(self):
        xml = """<PubmedArticleSet><PubmedArticle><MedlineCitation><PMID>7</PMID><Article>
          <Journal><Title>Vet J</Title></Journal><ArticleTitle>Gel <i>novo</i></ArticleTitle>
          <Abstract><AbstractText>Parte 1.</AbstractText><AbstractText>Parte 2.</AbstractText>
          </Abstract></Article></MedlineCitation><PubmedData><History>
          <PubMedPubDate PubStatus="pubmed"><Year>2026</Year><Month>8</Month><Day>22</Day>
          </PubMedPubDate></History></PubmedData></PubmedArticle></PubmedArticleSet>""".encode()
        [item] = coletores.ler_pubmed(xml)
        self.assertEqual((item.titulo, item.url), ("Gel novo", "https://pubmed.ncbi.nlm.nih.gov/7/"))
        self.assertIn("Parte 1. Parte 2.", item.conteudo)
        self.assertEqual(item.publicado_em, datetime(2026, 8, 22, tzinfo=UTC))

    def test_sitemap_e_pagina(self):
        hoje = date.today()
        urls = "".join(
            f"<url><loc>https://s.test/{p}/</loc><lastmod>{d}</lastmod></url>"
            for p, d in (("nova-formula-em-pasta", hoje), ("raca-e-formula", hoje),
                         ("bulldog-ingles", hoje), ("formula-antiga", hoje - timedelta(days=99)))
        )
        xml = f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>'
        fonte = {"url": "https://s.test/post-sitemap.xml", "palavras_chave": ["formula"],
                 "palavras_excluidas": ["raca"]}
        itens = coletores.ler_sitemap(xml.encode(), fonte, hoje - timedelta(days=30))
        self.assertEqual([i.titulo for i in itens], ["Nova formula em pasta"])

        coletores.aplicar_pagina(itens[0], """<html><head>
          <meta property="article:published_time" content="2026-12-01T10:00:00Z"></head>
          <body><nav>Menu</nav><h1>Nova fórmula</h1><p>Texto.</p><script>x()</script>
          <footer>Rodapé</footer></body></html>""".encode())
        self.assertEqual((itens[0].titulo, itens[0].conteudo), ("Nova fórmula", "Nova fórmula Texto."))
        self.assertEqual(itens[0].publicado_em, datetime(2026, 12, 1, tzinfo=UTC))


class CasoExpansao(unittest.TestCase):
    def setUp(self):
        self.conexao = psycopg.connect(row_factory=dict_row, autocommit=True)
        self.addCleanup(self.conexao.close)
        self.conexao.execute(
            "TRUNCATE insights, briefings, eventos, execucoes, unidades, redes, municipios,"
            " indicadores, concorrentes, historico CASCADE"
        )
        self.conexao.execute(
            "INSERT INTO concorrentes (nome, tipo) VALUES ('Rede A', 'franquia'),"
            " ('Rede B', 'franquia')"
        )
        self.conexao.execute("INSERT INTO minha_empresa (empresa) VALUES ('Rede A')")
        self.conexao.execute(
            "INSERT INTO fontes (nome, url, formato, categoria)"
            " VALUES ('Antiga', 'https://antiga.test', 'rss', 'mercado') ON CONFLICT DO NOTHING"
        )
        with self.conexao.cursor() as cursor:
            cursor.executemany(
                """
                INSERT INTO municipios (codigo, nome, uf, regiao_imediata, populacao, pib_mil_reais,
                                        clinicas, clinicas_antes, ano_clinicas, ano_antes)
                VALUES (%s, %s, 'SP', %s, 100000, 4000000, %s, %s, 2024, 2022)
                """,
                [(1, "Sede", "Centro", 100, 80), (2, "Grande", "Norte", 400, 300),
                 (3, "Média", "Sul", 120, 100), (4, "Pequena", "Sul", 12, 5),
                 (5, "Sem Dado", "Sul", None, None)],
            )

    def gravar(self, fonte, *unidades):
        with psycopg.connect(autocommit=True) as conexao:
            return expansao.gravar_unidades(conexao, fonte, list(unidades))


class TestExpansao(CasoExpansao):
    def test_ranking_respeita_porte_presenca_e_concorrencia(self):
        self.gravar(FONTE_PROPRIA, Unidade("sede", "Sede", "Sede", ["SP"]))
        quadro = territorio.carregar(self.conexao)
        self.assertEqual(quadro.minimo, 100)
        cidades = quadro.novas
        # Fora: a cidade com unidade, a pequena demais e a que não tem dado.
        self.assertEqual([c["nome"] for c in cidades], ["Grande", "Média"])
        self.assertTrue(all(0 <= c["indice"] <= 100 for c in cidades))

        antes = cidades[0]["indice"]
        self.gravar(FONTE_RIVAL, Unidade("grande", "Grande", "Grande", ["SP"], "anunciada"))
        quadro = territorio.carregar(self.conexao)
        grande = next(c for c in quadro.novas if c["nome"] == "Grande")
        self.assertLess(grande["indice"], antes)
        self.assertEqual(grande["redes_rivais"], "Rede B (em breve)")
        self.assertEqual(quadro.adensar[0]["clinicas_por_unidade"], 100)

    def test_cidade_com_unidade_propria_em_breve_sai_do_ranking(self):
        self.gravar(FONTE_PROPRIA, Unidade("sede", "Sede", "Sede", ["SP"]),
                    Unidade("grande", "Grande", "Grande", ["SP"], "anunciada"))
        self.gravar(FONTE_RIVAL, Unidade("grande", "Grande", "Grande", ["SP"]))
        self.assertEqual([c["nome"] for c in territorio.carregar(self.conexao).novas], ["Média"])
        rival = expansao.comparar_redes(self.conexao)[1]
        self.assertEqual((rival["cidades_em_comum"], rival["so_ela"]), (0, []))

    def test_mudancas_viram_eventos_so_depois_da_primeira_leitura(self):
        sede = Unidade("sede", "Sede", "Sede", ["SP"])
        media = Unidade("media", "Média", "Média", ["SP"], "anunciada")
        self.assertEqual(self.gravar(FONTE_RIVAL, sede, media), [])
        self.assertEqual(self.gravar(FONTE_RIVAL, sede, media), [])
        media.situacao = "aberta"
        titulos = [i.titulo for i in self.gravar(FONTE_RIVAL, sede, media)]
        self.assertEqual(len(titulos), 1)
        self.assertIn("Rede B abriu unidade: Média (SP)", titulos[0])
        # A loja que estava "em breve" conta como nova, e o histórico diz o que ela era.
        [rival] = expansao.comparar_redes(self.conexao)
        self.assertEqual(rival["novas"], 0)  # Mesmo dia da primeira leitura.
        self.conexao.execute("UPDATE redes SET mapeada_desde = mapeada_desde - 7")
        self.conexao.execute("UPDATE unidades SET aberta_desde = aberta_desde - 7"
                             " WHERE chave = 'sede'")
        self.assertEqual(expansao.comparar_redes(self.conexao)[0]["novas"], 1)
        [mudanca] = consultas.listar_historico(self.conexao, "unidades", 10)
        self.assertEqual(
            (mudanca["item"], mudanca["valor_anterior"], mudanca["valor_novo"]),
            ("Rede B: Média", "anunciada", "aberta"),
        )

        outra = Unidade("grande", "Grande", "Grande", ["SP"])
        self.gravar(FONTE_RIVAL, sede, media, outra)
        [saida] = self.gravar(FONTE_RIVAL, sede, media)
        self.assertIn("retirou do site", saida.titulo)

    def test_duas_aberturas_na_mesma_cidade_sao_dois_eventos(self):
        sede = Unidade("sede", "Sede", "Sede", ["SP"])
        self.gravar(FONTE_RIVAL, sede)
        mudancas = self.gravar(FONTE_RIVAL, sede, Unidade("grande 1", "Grande", "Grande", ["SP"]),
                               Unidade("grande 2", "Grande", "Grande", ["SP"]))
        self.assertEqual(len({item.hash_dedup for item in mudancas}), 2)

    def test_perfil_indisponivel_nao_passa_como_sucesso(self):
        def baixar(url, _):
            if "rede-b" in url:
                raise ErroColeta("A fonte respondeu HTTP 503.")
            return "<p>NÚMERO DE UNIDADES: 12</p>".encode()

        fonte = {"url": "https://p.test", "redes": {"Rede A": "rede-a", "Rede B": "rede-b"},
                 "avisos": []}
        with patch.object(expansao, "baixar_inicio", baixar), self.assertLogs("uvicorn.error"):
            with psycopg.connect(autocommit=True) as conexao:
                self.assertEqual(expansao.coletar_perfis(conexao, fonte), (1, []))
        self.assertEqual(len(fonte["avisos"]), 1)
        self.assertIn("Rede B", fonte["avisos"][0])

    def test_mudanca_de_unidade_e_ligada_a_cidade(self):
        self.gravar(FONTE_RIVAL, Unidade("sede", "Sede", "Sede", ["SP"]))
        itens = self.gravar(FONTE_RIVAL, Unidade("sede", "Sede", "Sede", ["SP"]),
                            Unidade("grande", "Grande", "Grande", ["SP"]))
        with psycopg.connect(autocommit=True) as conexao:
            fonte = conexao.execute("SELECT id FROM fontes").fetchone()[0]
            for item in itens:
                coleta.gravar_evento(conexao, item, {"categoria": "concorrencia"}, fonte, None,
                                     {"idade_maxima_dias": 365}, [])
        [evento] = consultas.listar_eventos(
            self.conexao, None, None, None, None, None, 10, 0)["itens"]
        self.assertEqual(evento["cidades"], "Grande (SP)")

    def test_valor_declarado_anterior_fica_no_historico(self):
        fonte = {"url": "https://p.test", "redes": {"Rede B": "b"}, "avisos": []}
        with psycopg.connect(autocommit=True) as conexao:
            for unidades in (12, 12, 15):
                pagina = f"<p>NÚMERO DE UNIDADES: {unidades}</p>".encode()
                with patch.object(expansao, "baixar_inicio", return_value=pagina):
                    expansao.coletar_perfis(conexao, fonte)
        [mudanca] = consultas.listar_historico(self.conexao, "redes", 10)
        self.assertEqual((mudanca["item"], mudanca["campo"], mudanca["valor_anterior"],
                          mudanca["valor_novo"]), ("Rede B", "unidades_declaradas", "12", "15"))

    def test_panorama_de_outro_dia_e_preservado(self):
        fontes = [{"nome": "Antiga", "coletor": "municipios", "url": "https://antiga.test"}]
        self.gravar(FONTE_PROPRIA, Unidade("sede", "Sede", "Sede", ["SP"]))
        expansao.registrar_panoramas(self.conexao, fontes)
        self.conexao.execute("UPDATE eventos SET publicado_em = publicado_em - interval '7 days'")
        self.gravar(FONTE_RIVAL, Unidade("grande", "Grande", "Grande", ["SP"]))
        self.assertEqual(expansao.registrar_panoramas(self.conexao, fontes), 1)
        # Panoramas não entram na contagem de acontecimentos, e só o último vai ao lote.
        self.assertEqual(consultas.resumo(self.conexao)["eventos"], 0)
        with psycopg.connect() as conexao:
            self.assertEqual(len(analise.selecionar_eventos(conexao)), 1)

    def test_lista_incompleta_nao_apaga_unidades(self):
        self.gravar(FONTE_RIVAL, *(Unidade(str(n), str(n), "", []) for n in range(10)))
        with self.assertRaises(ErroColeta):
            self.gravar(FONTE_RIVAL, Unidade("0", "0", "", []))
        self.assertEqual(expansao.comparar_redes(self.conexao)[0]["abertas"], 10)

    def test_comparativo(self):
        self.gravar(FONTE_PROPRIA, Unidade("sede", "Sede", "Sede", ["SP"]))
        self.gravar(FONTE_RIVAL, Unidade("sede", "Sede", "Sede", ["SP"]),
                    Unidade("grande", "Grande", "Grande", ["SP"]),
                    Unidade("fora", "Assunção", "", [], "anunciada"))
        propria, rival = expansao.comparar_redes(self.conexao)
        self.assertTrue(propria["propria"])
        self.assertEqual((rival["abertas"], rival["anunciadas"], rival["cidades_em_comum"]), (2, 1, 1))
        self.assertEqual((rival["so_ela"], rival["cidades_anunciadas"]), (["Grande (SP)"], ["Assunção"]))

    def test_dolar_e_radar(self):
        cotacoes = [{"data": "22/12/2026", "valor": "5.5"}, {"data": "20/11/2026", "valor": "5.0"}]
        with patch.object(expansao, "baixar", return_value=json.dumps(cotacoes).encode()):
            lidas = expansao.coletar_dolar(self.conexao, {"nome": "Antiga", "url": "https://bc.test"})
        self.assertEqual(lidas, (2, []))
        radar = consultas.radar(self.conexao)
        self.assertEqual(radar["dolar"]["variacao"], {"30": 10.0})
        self.assertEqual((radar["redes"], radar["exterior"]), ([], []))


class TestMigracao(unittest.TestCase):
    """Leva um banco da versão 1, com dados, à versão atual."""

    BANCO = "farejo_teste_migracao"

    def test_banco_antigo_e_migrado_sem_perdas(self):
        with psycopg.connect(autocommit=True) as conexao:
            conexao.execute(f"DROP DATABASE IF EXISTS {self.BANCO} WITH (FORCE)")
            conexao.execute(f"CREATE DATABASE {self.BANCO}")
        self.addCleanup(self.apagar)
        with patch.dict(os.environ, {"PGDATABASE": self.BANCO}):
            with psycopg.connect(autocommit=True) as conexao:
                conexao.execute(ESQUEMA.read_text(encoding="utf-8"))
                conexao.execute(
                    (coleta.PASTA_MIGRACOES / "001_expansao.sql").read_text(encoding="utf-8")
                )
                conexao.execute("""
                    INSERT INTO concorrentes (nome, tipo) VALUES ('Rede B', 'franquia');
                    INSERT INTO fontes (nome, url, formato, categoria, concorrente_id)
                        VALUES ('Blog B', 'https://b.test', 'rss', 'concorrencia', 1),
                               ('Jornal', 'https://j.test', 'rss', 'mercado', NULL);
                    INSERT INTO eventos (fonte_id, concorrente_id, titulo, url, categoria,
                                         hash_dedup)
                        VALUES (1, 1, 'Do blog', 'https://b.test/1', 'mercado', repeat('a', 64)),
                               (2, 1, 'Citada', 'https://j.test/1', 'mercado', repeat('b', 64)),
                               (2, NULL, 'Panorama do setor', 'https://j.test/2', 'mercado',
                                repeat('c', 64));
                    INSERT INTO redes (nome, propria) VALUES ('Rede A', TRUE), ('Rede B', FALSE);
                    INSERT INTO unidades (rede, chave, nome, situacao, primeira_vista)
                        VALUES ('Rede B', 'x', 'X', 'aberta', '2026-12-01'),
                               ('Rede B', 'y', 'Y', 'anunciada', '2026-12-01');
                """)
                # Estado do banco logo antes da migração 003.
                with patch.object(coleta, "PASTA_MIGRACOES", self.so_ate("002")):
                    coleta.evoluir_banco()
                conexao.execute("""
                    INSERT INTO indicadores VALUES ('dolar', '2026-12-22', 5.66);
                    INSERT INTO fontes (nome, url, formato, categoria, metodo) VALUES
                        ('Marcas', 'https://i.test', 'xml', 'propriedade_intelectual', 'inpi'),
                        ('Patentes', 'https://p.test', 'xml', 'desenvolvimento', 'patentes');
                    INSERT INTO eventos (fonte_id, titulo, conteudo, url, categoria, hash_dedup)
                    VALUES (3, 'Marca Bicho (processo 9): Deferimento', 'Titular: A. B. LTDA. '
                               'Despacho: Deferimento. Classe Nice: 35, 44. Especificação: Lojas.',
                            'https://i.test/9', 'propriedade_intelectual', repeat('d', 64)),
                           (4, 'Patente BR 1: Uso em cães', 'Situação: Concessão. Titular: X, INC.. '
                               'Classificação: A61K 9/00.',
                            'https://p.test/1', 'desenvolvimento', repeat('e', 64));
                """)
            coleta.evoluir_banco()
            coleta.evoluir_banco()
            with psycopg.connect() as conexao:
                def ler(consulta):
                    return conexao.execute(consulta).fetchall()

                self.assertEqual(ler("SELECT * FROM evento_empresas ORDER BY 1"),
                                 [(1, 1, "fonte"), (2, 1, "citacao")])
                self.assertEqual(ler("SELECT nome, tipo FROM concorrentes ORDER BY id"),
                                 [("Rede B", "franquia"), ("Rede A", "franquia")])
                # Quem já usava o sistema continua com a mesma visão.
                self.assertEqual(ler("SELECT empresa FROM minha_empresa"), [("Rede A",)])
                self.assertEqual(ler("SELECT nome FROM redes WHERE minha(nome)"), [("Rede A",)])
                self.assertEqual(ler("SELECT situacao, aberta_desde FROM unidades ORDER BY id"),
                                 [("aberta", date(2026, 12, 1)), ("anunciada", None)])
                # Notícia cujo título começa com "Panorama" continua sendo notícia.
                self.assertEqual(ler("SELECT DISTINCT tipo FROM eventos"), [("acontecimento",)])
                self.assertEqual(ler("SELECT count(*) FROM migracoes"),
                                 [(len(list(coleta.PASTA_MIGRACOES.glob("*.sql"))),)])
                # A migração preserva a cotação e aproveita o texto das publicações do INPI.
                self.assertEqual(ler("SELECT nome, valor FROM indicadores JOIN series USING (nome)"),
                                 [("dolar", Decimal("5.66"))])
                self.assertEqual(
                    ler("SELECT tipo, numero, nome, titulares, classes, situacao"
                        " FROM processos_inpi ORDER BY tipo"),
                    [("marca", "9", "Bicho", "A. B. LTDA", ["35", "44"], "Deferimento"),
                     ("patente", "BR 1", "Uso em cães", "X, INC.", ["A61K 9/00"], "Concessão")])

    def so_ate(self, numero):
        pasta = MagicMock()
        pasta.glob.return_value = [
            a for a in coleta.PASTA_MIGRACOES.glob("*.sql") if a.name[:3] <= numero
        ]
        return pasta

    def apagar(self):
        with psycopg.connect(autocommit=True) as conexao:
            conexao.execute(f"DROP DATABASE IF EXISTS {self.BANCO} WITH (FORCE)")

    def test_catalogo_exige_rede_cadastrada_como_empresa(self):
        catalogo = {
            "concorrentes": [{"nome": "Rede A", "tipo": "franquia", "termos": []}],
            "fontes": [{"nome": "L", "coletor": "unidades", "rede": "Rede C"}],
        }
        arquivo = MagicMock()
        # Rede desconhecida; tipo antigo, de quando a empresa de quem usa era fixa no catálogo.
        for rede, tipo in (("Rede C", "franquia"), ("Rede A", "propria")):
            catalogo["fontes"][0]["rede"] = rede
            catalogo["concorrentes"][0]["tipo"] = tipo
            arquivo.read_text.return_value = json.dumps(catalogo)
            with self.assertRaises(ValueError):
                coleta.carregar_catalogo(arquivo)


class TestLoteEstrategico(CasoExpansao):
    def test_panorama_exportado_nao_e_alterado(self):
        fontes = [{"nome": "Antiga", "coletor": "municipios", "url": "https://antiga.test"}]
        # Sem lojas próprias conhecidas, o panorama sai mesmo assim, com o aviso do que falta.
        self.assertEqual(expansao.registrar_panoramas(self.conexao, fontes), 1)
        neutro = self.conexao.execute("DELETE FROM eventos RETURNING conteudo").fetchone()["conteudo"]
        self.assertIn("Ranking incompleto: o Farejo não conhece as lojas da Rede A", neutro)
        self.gravar(FONTE_PROPRIA, Unidade("sede", "Sede", "Sede", ["SP"]))
        self.assertEqual(expansao.registrar_panoramas(self.conexao, fontes), 1)
        self.assertEqual(expansao.registrar_panoramas(self.conexao, fontes), 0)

        self.conexao.execute("UPDATE eventos SET exportado_em = now()")
        original = self.conexao.execute("SELECT conteudo FROM eventos").fetchone()["conteudo"]
        self.gravar(FONTE_RIVAL, Unidade("grande", "Grande", "Grande", ["SP"]))
        self.assertEqual(expansao.registrar_panoramas(self.conexao, fontes), 1)
        linhas = self.conexao.execute("SELECT conteudo FROM eventos ORDER BY id").fetchall()
        self.assertEqual(linhas[0]["conteudo"], original)
        self.assertIn("Rede B", linhas[1]["conteudo"])

    def test_lote_automatico_respostas_e_memoria(self):
        with psycopg.connect(autocommit=True) as conexao:
            for n, titulo in enumerate(("Panorama de teste", "Nova regra de manipulação",
                                        "Receita de bolo")):
                conexao.execute(
                    "INSERT INTO eventos (fonte_id, tipo, titulo, conteudo, url, categoria,"
                    " hash_dedup) SELECT id, %s, %s, 'x', %s, 'mercado', %s FROM fontes LIMIT 1",
                    ("acontecimento" if n else "panorama", titulo, f"https://e.test/{n}",
                     str(n) * 64),
                )
            conexao.execute("UPDATE eventos SET relevancia = CASE WHEN titulo LIKE 'Receita%'"
                            " THEN 1 ELSE 4 END WHERE tipo = 'acontecimento'")
            ids = analise.selecionar_eventos(conexao)
            self.assertEqual(len(ids), 2)
            markdown, _ = analise.exportar_lote(conexao, ids)
            self.assertIn("Perguntas estratégicas", markdown)
            self.assertNotIn("Briefing anterior, para", markdown)

            resultado = {
                "titulo": "T", "periodo_inicio": "2026-12-01", "periodo_fim": "2026-12-22",
                "briefing_md": "Texto {com chaves}",
                "respostas": [{"pergunta": "expansao", "resposta": "Abrir em Grande.",
                               "eventos": [ids[0]]}],
                "insights": [{"evento_id": ids[1], "o_que_mudou": "Mudou.", "por_que_importa": "P.",
                              "o_que_aconteceu": "Fato.", "envolvidos": ["MAPA"], "hipotese": None,
                              "oportunidade": "Ganhar.", "ameaca": None,
                              "area_dona": "pd", "acao_recomendada": "Agir.", "prioridade": "alta",
                              "confianca": "indicio"}],
            }
            repetida = {**resultado, "respostas": resultado["respostas"] * 2}
            with self.assertRaises(analise.ErroAnalise):
                analise.importar_resultado(conexao, json.dumps(repetida), True)
            analise.importar_resultado(conexao, json.dumps(resultado), True)
            novo, _ = analise.exportar_lote(conexao, ids)
        self.assertIn("> Texto {com chaves}", novo)
        self.assertIn("Ação sugerida: Agir.", novo)
        [briefing] = [consultas.obter_briefing(self.conexao, b["id"])
                      for b in consultas.listar_briefings(self.conexao)]
        self.assertEqual(briefing["respostas"][0]["evidencias"][0]["url"], "https://e.test/0")
        self.assertEqual(briefing["insights"][0]["confianca"], "indicio")

    def test_espaco_do_lote_e_repartido(self):
        self.assertEqual(analise.repartir_espaco([10, 100, 100], 110), 50)
        self.assertEqual(analise.repartir_espaco([10, 20], 100), 20)

    def test_pagina_sem_data_confirmada_e_descartada(self):
        antigo = datetime.now(UTC) - timedelta(days=900)
        for data in (None, antigo):
            def completar(item, data=data):
                item.publicado_em = data

            item = Item("Página", "https://s.test/p", completar=completar, exige_data=True)
            with psycopg.connect(autocommit=True) as conexao:
                fonte = conexao.execute("SELECT id FROM fontes").fetchone()[0]
                gravou = coleta.gravar_evento(
                    conexao, item, {"categoria": "mercado"}, fonte, None,
                    {"idade_maxima_dias": 365, "concorrentes": []}, [],
                )
            self.assertEqual(gravou, coleta.FORA_DA_REGRA)


if __name__ == "__main__":
    unittest.main()
