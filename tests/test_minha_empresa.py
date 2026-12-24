"""A mesma base de dados vista por empresas diferentes, e por nenhuma.

Usa o catálogo de verdade, com lojas e cidades inventadas.
"""

import io
import json

import psycopg
from openpyxl import load_workbook

from src import analise, coleta, consultas, main, minha_empresa, planilhas, territorio
from tests.apoio import ComDados, apagar_banco, criar_banco, pedir

BANCO_TESTE = "farejo_teste_minha_empresa"
ALFA, BETA = "Fórmula Animal", "DrogaVET"
CATALOGO = coleta.carregar_catalogo()
OPCOES = {o["nome"]: o for o in minha_empresa.opcoes(CATALOGO)}


def setUpModule():
    global ambiente
    ambiente = criar_banco(BANCO_TESTE)


def tearDownModule():
    apagar_banco(BANCO_TESTE, ambiente)


class CasoEmpresa(ComDados):
    """Cidades 1 (só Alfa), 2 (só Beta), 3 (ninguém) e 4 (as duas)."""

    def setUp(self):
        super().setUp()
        self.conexao.execute("TRUNCATE concorrentes, redes, unidades, municipios, minha_empresa,"
                             " estabelecimentos, lotes, briefings RESTART IDENTITY CASCADE")
        with psycopg.connect() as conexao:
            coleta.sincronizar_catalogo(conexao, CATALOGO)
        with self.conexao.cursor() as cursor:
            cursor.executemany(
                "INSERT INTO municipios (codigo, nome, uf, regiao_imediata, populacao, clinicas,"
                " clinicas_antes, renda_por_pessoa, latitude, longitude, ano_clinicas, ano_antes)"
                " VALUES (%s, %s, 'SP', 'R', 100000, %s, 40, 2000, 0, %s, 2024, 2022)",
                [(1, "Um", 50, 0), (2, "Dois", 90, 0.3), (3, "Três", 70, 0.6), (4, "Quatro", 60, 0.9)])
            cursor.executemany("INSERT INTO redes (nome, mapeada_desde) VALUES (%s, CURRENT_DATE)",
                               [(ALFA,), (BETA,)])
            cursor.executemany(
                "INSERT INTO unidades (rede, chave, nome, municipio, situacao)"
                " VALUES (%s, %s, 'Loja', %s, 'aberta')",
                [(ALFA, "1", 1), (ALFA, "4", 4), (BETA, "2", 2), (BETA, "4", 4)])

    def escolher(self, empresa):
        status, _, corpo = pedir("/api/minha-empresa", {"empresa": empresa})
        self.assertEqual(status, 200, corpo[:300])
        return json.loads(corpo)

    def ranking(self):
        return self.obter("/api/expansao")


class TestVisoes(CasoEmpresa):
    def test_primeira_abertura_mostra_o_setor_e_pede_a_escolha(self):
        situacao = self.obter("/api/minha-empresa")
        self.assertEqual((situacao["definida"], situacao["nome"]), (False, None))
        self.assertTrue(self.ranking()["neutro"])

    def test_cada_empresa_ve_a_outra_como_concorrente(self):
        for propria, rival, cidades in ((ALFA, BETA, {2, 3}), (BETA, ALFA, {1, 3})):
            with self.subTest(propria):
                self.assertEqual(self.escolher(propria)["nome"], propria)
                redes = {r["nome"]: r for r in self.obter("/api/redes")}
                self.assertTrue(redes[propria]["propria"])
                self.assertFalse(redes[rival]["propria"])
                self.assertEqual(redes[rival]["cidades_em_comum"], 1)
                self.assertEqual(len(redes[rival]["so_ela"]), 1)
                ranking = self.ranking()
                self.assertFalse(ranking["neutro"])
                self.assertIsNone(ranking["aviso"])
                self.assertEqual(ranking["pesos"], territorio.PESOS)
                self.assertLessEqual({c["codigo"] for c in ranking["novas"]}, cidades)
                concorrentes = {c["nome"] for c in self.obter("/api/concorrentes")}
                self.assertIn(rival, concorrentes)
                self.assertNotIn(propria, concorrentes)
                ficha = self.obter("/api/cidades/4")
                self.assertEqual(ficha["empresa"], propria)
                self.assertEqual([c["nome"] for c in ficha["concorrentes"]], [rival])

    def test_sem_empresa_o_ranking_e_do_setor_e_avisa(self):
        self.escolher(ALFA)
        situacao = self.escolher(None)
        self.assertEqual((situacao["definida"], situacao["nome"]), (True, None))
        ranking = self.ranking()
        self.assertEqual({c["codigo"] for c in ranking["novas"]}, {1, 2, 3, 4})
        self.assertNotIn("distancia", ranking["pesos"])
        self.assertAlmostEqual(sum(ranking["pesos"].values()), 100, delta=0.3)
        self.assertIn("Nenhuma empresa escolhida", ranking["aviso"])
        self.assertFalse(any("sem_presenca" in c["sinais"] for c in ranking["novas"]))
        redes = self.obter("/api/redes")
        self.assertFalse(any(r["propria"] for r in redes))
        self.assertTrue(all(r["cidades_em_comum"] is None and not r["so_ela"] for r in redes))
        self.assertLessEqual({ALFA, BETA}, {c["nome"] for c in self.obter("/api/concorrentes")})

    def test_empresa_sem_lista_de_lojas_recebe_o_aviso(self):
        empresa = next(o["nome"] for o in OPCOES.values() if not o["tem_lojas"])
        self.escolher(empresa)
        self.conexao.execute(
            "INSERT INTO estabelecimentos (registro, cnpj, nome, cidade, uf, municipio, situacao,"
            " empresa_id, tipo, confianca, metodo) SELECT 'SP 1', repeat('0', 14), nome, 'Três',"
            " 'SP', 3, 'ativo', id, 'rede', 'alta', 'nome' FROM concorrentes WHERE nome = %s",
            (empresa,))
        ranking = self.ranking()
        self.assertTrue(ranking["neutro"])
        self.assertIn("Ranking incompleto", ranking["aviso"])
        self.assertIn(empresa, ranking["aviso"])
        # A cidade com registro da marca no MAPA não é apresentada como oportunidade.
        self.assertEqual({c["codigo"] for c in ranking["novas"]}, {1, 2, 4})
        self.assertIn("registro com o nome da marca: 1", ranking["aviso"])

    def test_arquivos_dizem_de_quem_e_a_visao(self):
        for empresa in (ALFA, BETA, None):
            self.escolher(empresa)
            for caminho in ("/api/planilhas/completa.xlsx", "/api/planilhas/expansao.xlsx",
                            "/api/cidades/2/battlecard.pdf", "/api/cidades/2/battlecard.xlsx"):
                with self.subTest(empresa=empresa, caminho=caminho):
                    status, cabecalhos, corpo = pedir(caminho)
                    self.assertEqual(status, 200, corpo[:300])
                    self.assertIn("attachment", cabecalhos["content-disposition"])
                    if caminho.endswith(".xlsx"):
                        capa = load_workbook(io.BytesIO(corpo)).worksheets[0]
                        textos = {c.value for linha in capa.iter_rows() for c in linha}
                        self.assertIn(empresa or planilhas.SETOR, textos)


class TestTroca(CasoEmpresa):
    def test_escolha_invalida_e_recusada(self):
        exterior = next(c["nome"] for c in CATALOGO["concorrentes"]
                        if c["tipo"] == "referencia_global")
        for enviado in ("Empresa que não existe", exterior, "", "x" * 121, 7):
            with self.subTest(enviado):
                self.assertEqual(pedir("/api/minha-empresa", {"empresa": enviado})[0], 422)
        self.assertEqual(pedir("/api/minha-empresa", {})[0], 422)
        self.assertFalse(self.obter("/api/minha-empresa")["definida"])

    def test_nao_troca_no_meio_de_uma_coleta(self):
        with psycopg.connect() as coletando:
            coletando.execute("SELECT pg_advisory_xact_lock(%s)", (coleta.TRAVA_COLETA,))
            self.assertEqual(pedir("/api/minha-empresa", {"empresa": ALFA})[0], 409)
        self.assertFalse(self.obter("/api/minha-empresa")["definida"])

    def test_troca_fica_no_historico_e_nao_conta_como_mudanca_do_mercado(self):
        self.escolher(ALFA)
        self.escolher(BETA)
        [troca] = self.obter("/api/historico?tabela=minha_empresa")
        self.assertEqual((troca["item"], troca["valor_anterior"], troca["valor_novo"]),
                         ("Minha empresa", ALFA, BETA))
        self.assertEqual(consultas.listar_historico(self.conexao, None, 20, so_coletas=True), [])

    def test_catalogo_nao_diz_quem_usa_o_sistema(self):
        for item in CATALOGO["concorrentes"] + CATALOGO["fontes"]:
            self.assertFalse({"propria", "rede_propria"} & item.keys(), item["nome"])
            self.assertNotEqual(item.get("tipo"), "propria")
        self.assertIn("minha_empresa", main.TABELAS_ESPERADAS)
        self.assertLessEqual({ALFA, BETA}, set(OPCOES))


class TestAnalisePorEmpresa(CasoEmpresa):
    def exportar(self, *eventos):
        status, _, corpo = pedir("/api/exportacoes", {"eventos": list(eventos)})
        self.assertEqual(status, 200, corpo[:300])
        return json.loads(corpo)["markdown"]

    def importar(self, evento):
        return pedir("/api/importacoes", {"confirmar": True, "conteudo": json.dumps({
            "titulo": "Semana", "periodo_inicio": "2026-12-01", "periodo_fim": "2026-12-22",
            "briefing_md": "Texto.",
            "insights": [{
                "evento_id": evento, "o_que_aconteceu": "a", "o_que_mudou": "b",
                "envolvidos": ["Setor"], "por_que_importa": "c", "area_dona": "expansao",
                "oportunidade": "d", "ameaca": None, "acao_recomendada": "e",
                "prioridade": "alta", "confianca": "fato", "hipotese": None}]})})

    def test_instrucoes_falam_da_empresa_escolhida(self):
        evento = self.evento("Notícia")
        for empresa, trecho in ((ALFA, f"para a {ALFA}"), (BETA, f"para a {BETA}"),
                                (None, "para o setor")):
            self.escolher(empresa)
            markdown = self.exportar(evento)
            instrucoes = markdown.split("Notícia")[0]
            self.assertIn(f"Por que isso importa {trecho}?", instrucoes)
            for outra in {ALFA, BETA} - {empresa}:
                self.assertNotIn(f"para a {outra}", instrucoes)
            self.assertNotIn("{", instrucoes.split("```json")[0].replace("{}", ""))

    def test_lote_e_briefing_guardam_a_empresa_da_epoca(self):
        evento = self.evento("Notícia", nota=4)
        self.escolher(ALFA)
        self.exportar(evento)
        # A escolha muda enquanto a análise é feita: vale a do lote.
        self.escolher(BETA)
        status, _, corpo = self.importar(evento)
        self.assertEqual(status, 200, corpo[:600])
        [briefing] = self.obter("/api/briefings")
        self.assertEqual((briefing["empresa"], briefing["da_escolha"]), (ALFA, False))
        self.assertEqual([lote["empresa"] for lote in self.obter("/api/exportacoes")], [ALFA])
        # Para a outra empresa, o acontecimento ainda não foi analisado.
        with psycopg.connect() as conexao:
            self.assertIn(evento, analise.selecionar_eventos(conexao))
        self.escolher(ALFA)
        self.assertTrue(self.obter("/api/briefings")[0]["da_escolha"])
        with psycopg.connect() as conexao, self.assertRaises(analise.ErroAnalise):
            conexao.execute("DELETE FROM eventos WHERE tipo = 'panorama'")
            analise.selecionar_eventos(conexao)
