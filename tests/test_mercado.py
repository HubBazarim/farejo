"""As seis respostas da tela inicial. Roda dentro do Docker, em um banco descartável.

    docker compose run --rm testes python -m unittest tests.test_mercado

As empresas, cidades e números são inventados.
"""

import unittest
from datetime import UTC, datetime, timedelta
from io import BytesIO

from openpyxl import load_workbook

from src import mercado
from tests.apoio import HOJE, ComDados, apagar_banco, criar_banco, pedir

BANCO = "farejo_teste_mercado"
CHAVES = ["mercado", "demanda", "lideranca", "anunciadas", "entradas", "mudancas"]
ANO = HOJE.year - 1


def setUpModule():
    setUpModule.ambiente = criar_banco(BANCO)


def tearDownModule():
    apagar_banco(BANCO, setUpModule.ambiente)


class TestMercado(ComDados):
    def setUp(self):
        super().setUp()
        self.conexao.execute("TRUNCATE rodadas RESTART IDENTITY")
        self.conexao.execute("""
            INSERT INTO series (nome, titulo, grupo, unidade, periodicidade, natureza, metodologia)
            SELECT nome, nome, 'saude_animal', 'u', 'anual', 'estimativa', 'm'
            FROM unnest(ARRAY['sindan_faturamento', 'sindan_caes_gatos', 'ipca_12_meses']) AS nome
        """)

    def respostas(self):
        return {r["chave"]: r for r in self.obter("/api/mercado")}

    def valores(self, serie, **anos):
        for ano, valor in anos.items():
            self.conexao.execute("INSERT INTO indicadores VALUES (%s, %s, %s)",
                                 (serie, f"{ano[1:]}-01-01", valor))

    def farmacia(self, numero, ano=None, tipo="veterinaria", situacao="ativa", consultado=True):
        self.conexao.execute(
            "INSERT INTO estabelecimentos (registro, cnpj, nome, cidade, uf, municipio, situacao,"
            " tipo, confianca, metodo, empresa_aberta_em, situacao_cadastral, cnpj_consultado_em)"
            " VALUES (%s, '00000000000000', 'Farmácia', 'Sede', 'SP', 1, 'ativo', %s, 'alta', 'm',"
            " %s, %s, CASE WHEN %s THEN now() END)",
            (f"SP {numero}", tipo, ano and f"{ano}-05-10", situacao, consultado))

    def rodada(self, dias, status="sucesso"):
        """Uma coleta de dez minutos, terminada há tantos dias."""
        fim = datetime.now(UTC) - timedelta(days=dias)
        self.conexao.execute(
            "INSERT INTO rodadas (tipo, status, iniciada_em, finalizada_em) VALUES ('coleta', %s, %s, %s)",
            (status, fim - timedelta(minutes=10), fim))
        return fim - timedelta(minutes=5)

    # --- Todas ---

    def test_traz_as_seis_na_ordem_da_tela(self):
        respostas = self.obter("/api/mercado")
        self.assertEqual([r["chave"] for r in respostas], CHAVES)

    def test_cada_numero_traz_conclusao_comparacao_fonte_e_limite(self):
        self.valores("sindan_faturamento", a2024=10, a2025=11)
        self.farmacia(1, ANO)
        for dias in (7, 0):
            self.rodada(dias)
        for resposta in self.respostas().values():
            with self.subTest(resposta["chave"]):
                self.assertIsNone(resposta["falta"])
                for campo in ("valor", "unidade", "conclusao", "comparacao", "fonte", "limite"):
                    self.assertTrue(resposta[campo], campo)

    def test_banco_vazio_diz_o_que_falta_em_vez_de_zero(self):
        self.conexao.execute("TRUNCATE municipios, redes, unidades CASCADE")
        for resposta in self.respostas().values():
            with self.subTest(resposta["chave"]):
                self.assertTrue(resposta["falta"])
                self.assertIsNone(resposta["valor"])
                self.assertEqual(resposta["serie"], [])

    def test_fonte_que_falhou_aparece_na_resposta(self):
        self.conexao.execute("UPDATE fontes SET metodo = 'municipios' WHERE id = 1")
        self.leitura(1, "sucesso")
        self.assertIsNone(self.respostas()["demanda"]["aviso"])
        self.leitura(1, "falha")
        demanda = self.respostas()["demanda"]
        self.assertIn("MAPA", demanda["aviso"])
        self.assertIsNotNone(demanda["lido_em"], "a data é a da última leitura que deu certo")

    # --- Mercado e demanda ---

    def test_mercado_compara_com_o_ano_anterior_e_com_a_inflacao(self):
        self.valores("sindan_faturamento", a2023=10, a2024=10, a2025=11)
        self.valores("sindan_caes_gatos", a2024=27, a2025=25)
        self.conexao.execute("INSERT INTO indicadores VALUES ('ipca_12_meses', '2025-12-01', 4.26)")
        r = self.respostas()["mercado"]
        self.assertEqual((r["valor"], r["referencia"]), ("R$ 11,0 bi", "2025"))
        self.assertIn("Cresceu 10% em 2025, acima da inflação de 4,3%.", r["conclusao"])
        self.assertIn("Mas a parte de cães e gatos foi de 27% para 25%.", r["conclusao"])
        self.assertIn("Em 2024, foram R$ 10,0 bilhões, igual", r["comparacao"])
        self.assertIn("animais de produção", r["limite"])

    def test_mercado_em_queda_nao_e_chamado_de_crescimento(self):
        self.valores("sindan_faturamento", a2024=10, a2025=9)
        self.assertEqual(self.respostas()["mercado"]["conclusao"], "Caiu 10% em 2025.")

    def test_mercado_sem_dois_anos_seguidos_nao_compara(self):
        self.valores("sindan_faturamento", a2023=10, a2025=11)
        self.assertIsNone(self.respostas()["mercado"]["valor"])

    def test_demanda_so_soma_cidades_com_dado_nos_dois_anos(self):
        self.conexao.execute("UPDATE municipios SET clinicas = 900 WHERE codigo = 3")
        r = self.respostas()["demanda"]
        self.assertEqual(r["valor"], "130")
        self.assertIn("30% a mais", r["conclusao"])
        self.assertIn("Eram 100 em 2022, nos mesmos 2 municípios.", r["comparacao"])

    # --- Lojas ---

    def test_lojas_abertas_e_anunciadas_nunca_se_somam(self):
        respostas = self.respostas()
        abertas = {s["nome"]: s["valor"] for s in respostas["lideranca"]["serie"]}
        self.assertEqual(abertas, {"Rede A": 1, "Rede B": 1})
        self.assertEqual([(s["nome"], s["valor"]) for s in respostas["anunciadas"]["serie"]],
                         [("Rede B", 1)])

    def test_lideranca_diz_a_posicao_da_empresa_escolhida(self):
        self.assertIn("empatam", self.respostas()["lideranca"]["conclusao"])
        self.conexao.execute("INSERT INTO unidades (rede, chave, nome, municipio, situacao)"
                             " VALUES ('Rede B', 'd', 'Nova', 2, 'aberta')")
        r = self.respostas()["lideranca"]
        self.assertEqual(r["conclusao"], "Rede B, com 1 loja a mais que Rede A. Rede A está em 2º, com 1.")
        self.conexao.execute("UPDATE minha_empresa SET empresa = NULL")
        r = self.respostas()["lideranca"]
        self.assertEqual(r["conclusao"], "Rede B, com 1 loja a mais que Rede A.")
        self.assertFalse(any(s["propria"] for s in r["serie"]))

    def test_no_primeiro_dia_nao_ha_comparacao_de_lojas(self):
        self.assertIn("começou hoje", self.respostas()["lideranca"]["comparacao"])

    def test_comparacao_de_lojas_e_refeita_pelo_historico(self):
        self.conexao.execute("""
            UPDATE redes SET mapeada_desde = CURRENT_DATE - 30;
            UPDATE unidades SET primeira_vista = CURRENT_DATE - 30;
        """)
        self.assertIn("Nenhuma mudança", self.respostas()["lideranca"]["comparacao"])
        # Uma loja anunciada abre, uma nova aparece, e uma some do site.
        self.conexao.execute("""
            UPDATE unidades SET situacao = 'aberta' WHERE chave = 'b';
            INSERT INTO unidades (rede, chave, nome, municipio, situacao)
                VALUES ('Rede B', 'n', 'Nova', 2, 'aberta');
            UPDATE unidades SET situacao = 'removida' WHERE chave = 's';
        """)
        respostas = self.respostas()
        self.assertIn(": Rede B +2, Rede A -1.", respostas["lideranca"]["comparacao"])
        self.assertIn(": Rede B -1.", respostas["anunciadas"]["comparacao"])

    def test_sem_loja_anunciada_o_zero_e_uma_resposta(self):
        self.conexao.execute("UPDATE unidades SET situacao = 'aberta' WHERE situacao = 'anunciada'")
        r = self.respostas()["anunciadas"]
        self.assertEqual((r["valor"], r["falta"]), ("0", None))

    # --- Farmácias novas ---

    def test_entradas_compara_os_dois_ultimos_anos_completos(self):
        for numero in range(12):
            self.farmacia(numero, ANO if numero < 7 else ANO - 1)
        self.farmacia(20, HOJE.year)
        self.farmacia(21, ANO, tipo="mista")
        self.farmacia(22, ANO, situacao="baixada")
        r = self.respostas()["entradas"]
        self.assertEqual((r["valor"], r["referencia"]), ("7", str(ANO)))
        self.assertIn(f"Foram 5 em {ANO - 1}. Em {HOJE.year}, 1 até agora", r["comparacao"])
        self.assertEqual(r["serie"][-1], {"nome": str(ANO), "valor": 7})

    def test_entradas_incompletas_nao_viram_numero(self):
        self.farmacia(1, ANO)
        self.farmacia(2, consultado=False, situacao=None)
        r = self.respostas()["entradas"]
        self.assertIsNone(r["valor"])
        self.assertIn("1 de 2 farmácias", r["falta"])

    def test_entradas_avisa_quando_faltam_cnpjs_de_outros_tipos(self):
        self.farmacia(1, ANO)
        self.farmacia(2, tipo="mista", consultado=False, situacao=None)
        r = self.respostas()["entradas"]
        self.assertEqual(r["valor"], "1")
        self.assertIn("Faltam consultar 1 CNPJ", r["limite"])

    # --- Mudanças ---

    def mudar(self, titulo, quando, metodo="unidades"):
        self.conexao.execute("UPDATE fontes SET metodo = %s WHERE id = 2", (metodo,))
        evento = self.evento(titulo, fonte=2)
        self.conexao.execute("UPDATE eventos SET coletado_em = %s WHERE id = %s", (quando, evento))
        return evento

    def test_mudancas_exigem_duas_coletas(self):
        self.assertIn("duas coletas", self.respostas()["mudancas"]["falta"])
        self.rodada(1)
        self.rodada(0, status="falha")
        self.assertIn("duas coletas", self.respostas()["mudancas"]["falta"])
        self.rodada(0)
        self.assertEqual(self.respostas()["mudancas"]["valor"], "0")

    def test_mudancas_contam_so_a_ultima_coleta(self):
        antes, agora = self.rodada(7), self.rodada(0)
        self.mudar("Rede B abriu unidade: Antiga", antes)
        evento = self.mudar("Rede B abriu unidade: São José (SC)", agora)
        r = self.respostas()["mudancas"]
        self.assertEqual(r["valor"], "1")
        self.assertEqual(r["serie"][0]["evento_id"], evento)

    def test_mudancas_usam_o_historico_sem_a_troca_de_empresa(self):
        self.rodada(7)
        agora = self.rodada(0)
        self.conexao.execute("""
            UPDATE redes SET unidades_declaradas = 90 WHERE nome = 'Rede B';
            UPDATE redes SET unidades_declaradas = 100 WHERE nome = 'Rede B';
            UPDATE minha_empresa SET empresa = 'Rede B';
        """)
        self.conexao.execute("UPDATE historico SET alterado_em = %s", (agora,))
        r = self.respostas()["mudancas"]
        self.assertEqual([m["nome"] for m in r["serie"]],
                         ["Rede B: unidades declaradas, de 90 para 100"])

    def test_noticia_nova_nao_e_contada_como_mudanca(self):
        self.rodada(7)
        evento = self.mudar("Notícia do setor", self.rodada(0), metodo="feed")
        self.conexao.execute("UPDATE eventos SET relevancia = 5 WHERE id = %s", (evento,))
        r = self.respostas()["mudancas"]
        self.assertEqual(r["valor"], "0")
        self.assertIn("1 publicação nova, e ela é relevante.", r["conclusao"])

    # --- Planilha ---

    def test_planilha_completa_repete_as_respostas_da_tela(self):
        status, _, corpo = pedir("/api/planilhas/completa.xlsx?dias=30")
        self.assertEqual(status, 200)
        aba = load_workbook(BytesIO(corpo))["Leitura do mercado"]
        textos = {str(c.value) for linha in aba.iter_rows() for c in linha if c.value is not None}
        for resposta in self.respostas().values():
            self.assertIn(resposta["pergunta"], textos)
            self.assertIn(resposta["conclusao"] or resposta["falta"], textos)


class TestVariacao(unittest.TestCase):
    def test_porcentagem_sem_casa_inutil(self):
        self.assertEqual(mercado._porcento(45.0), "45%")
        self.assertEqual(mercado._porcento(7.9), "7,9%")
        self.assertEqual(mercado._mais_ou_menos(-3.2), "3,2% a menos")


if __name__ == "__main__":
    unittest.main()
