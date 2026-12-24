"""Ficha da empresa: posicionamento, condições de franquia e preços, com prova. Não acessa a internet.

    docker compose run --rm testes python -m unittest tests.test_perfil

Empresas, valores e textos são inventados.
"""

import unittest
from io import BytesIO

from openpyxl import load_workbook

from src import perfil
from tests.apoio import ComDados, apagar_banco, criar_banco, pedir

BANCO = "farejo_teste_perfil"
FRANQUIA = [
    "Seja um franqueado", "COMPACTO", "Até 60m²", "A partir de 90 mil habitantes",
    "A partir de 200 mil investimento inicial", "PADRÃO", "Mais de 300 mil habitantes",
    "A partir de 350 mil investimento inicial", "24 meses", "Retorno do investimento",
    "R$ 80 mil", "faturamento médio mensal", "15-20%", "lucratividade estimada",
    "R$ 60 bi", "Faturamento do setor pet no Brasil por ano", "+30", "unidades no Brasil",
    "✅Exclusividade territorial garantida em contrato",
    "Escolhi a rede pela minha formação acadêmica e pelo meu amor aos animais.",
]
APRESENTACAO = [
    "Quem somos", "Somos a maior rede de testes do Brasil. Atendemos todos os dias.",
    "Ser a maior rede de testes do mundo em dez anos.", "Pioneira",
]


def setUpModule():
    setUpModule.ambiente = criar_banco(BANCO)


def tearDownModule():
    apagar_banco(BANCO, setUpModule.ambiente)


def achar(chave, linhas):
    return perfil.achar(linhas, next(c for c in perfil.CONDICOES if c.chave == chave))


class TestLeitura(unittest.TestCase):
    def textos(self, chave, linhas=FRANQUIA):
        return [(a["perto"], a["texto"]) for a in achar(chave, linhas)]

    def test_numero_vem_com_o_modelo_da_loja(self):
        self.assertEqual(self.textos("investimento"), [
            ("COMPACTO", "A partir de 200 mil investimento inicial"),
            ("PADRÃO", "A partir de 350 mil investimento inicial")])
        self.assertEqual(self.textos("modelo"), [
            ("COMPACTO", "Até 60m²"), ("COMPACTO", "A partir de 90 mil habitantes"),
            ("PADRÃO", "Mais de 300 mil habitantes")])

    def test_destaque_e_lido_com_o_rotulo_de_baixo(self):
        self.assertEqual(self.textos("retorno"), [(None, "24 meses Retorno do investimento")])
        self.assertEqual(self.textos("margem"), [(None, "15-20% lucratividade estimada")])
        self.assertEqual(self.textos("unidades"), [(None, "+30 unidades no Brasil")])

    def test_numero_do_setor_nao_vira_numero_da_empresa(self):
        self.assertEqual(self.textos("faturamento"), [(None, "R$ 80 mil faturamento médio mensal")])

    def test_depoimento_nao_vira_condicao(self):
        self.assertEqual(self.textos("perfil"), [])
        self.assertEqual(self.textos("perfil", ["Formação superior em farmácia"]),
                         [(None, "Formação superior em farmácia")])

    def test_marca_de_lista_sai_e_o_texto_fica(self):
        self.assertEqual(self.textos("territorio"),
                         [(None, "Exclusividade territorial garantida em contrato")])

    def test_custo_de_conversao_nao_e_investimento_inicial(self):
        frase = ["A transição de marca tem investimento de R$ 30.000,00. Fale conosco."]
        self.assertEqual(self.textos("investimento", frase), [])
        self.assertEqual(self.textos("conversao", frase),
                         [(None, "A transição de marca tem investimento de R$ 30.000,00.")])

    def test_assunto_sem_valor_nao_e_prova(self):
        self.assertEqual(self.textos("investimento", ["O investimento varia conforme a cidade."]), [])
        self.assertEqual(self.textos("retorno", ["Retorno garantido"]), [])

    def test_posicionamento_e_a_frase_e_nao_a_visao_de_futuro(self):
        self.assertEqual([p["texto"] for p in perfil.posicionamento(APRESENTACAO)],
                         ["Somos a maior rede de testes do Brasil."])

    def test_texto_longo_e_cortado_em_uma_palavra(self):
        [trecho] = achar("taxas", ["Royalties " + "palavra " * 60])
        self.assertLessEqual(len(trecho["texto"]), perfil.TEXTO_MAXIMO + 1)
        self.assertTrue(trecho["texto"].endswith("palavra…"))


class TestFicha(ComDados):
    def setUp(self):
        super().setUp()
        self.conexao.execute(
            "INSERT INTO paginas (empresa_id, tipo, url, linhas) VALUES"
            " (2, 'franquia', 'https://b.test/franquia', %s), (2, 'apresentacao', 'https://b.test/quem', %s)",
            (FRANQUIA, APRESENTACAO))
        self.conexao.execute(
            "UPDATE redes SET unidades_declaradas = 28, investimento_minimo = 190000, fundada_em = 2001,"
            " franquia_desde = 2005, declarado_em = CURRENT_DATE - 400, url_perfil = 'https://p.test/b'"
            " WHERE nome = 'Rede B'")

    def condicoes(self, empresa=2, campo="perfil"):
        ficha = self.obter(f"/api/empresas/{empresa}")
        return {c["chave"]: c for c in (ficha[campo]["condicoes"] if campo == "perfil" else ficha[campo])}

    def test_toda_prova_tem_fonte_endereco_e_data(self):
        ficha = self.obter("/api/empresas/2")["perfil"]
        provas = ficha["posicionamento"] + [p for c in ficha["condicoes"] for p in c["provas"]]
        self.assertGreater(len(provas), 10)
        for p in provas:
            with self.subTest(p["texto"]):
                self.assertTrue(p["fonte"] and p["data"] and p["url"].startswith("https://"))

    def test_site_e_portal_ficam_separados_e_o_dado_velho_e_avisado(self):
        site, _, portal = self.condicoes()["investimento"]["provas"]
        self.assertEqual((site["fonte"], site["citacao"], site["antiga"]), ("Site da empresa", True, False))
        self.assertEqual((portal["texto"], portal["fonte"], portal["citacao"], portal["antiga"]),
                         ("A partir de R$ 190.000", "Portal do Franchising", False, True))
        self.assertEqual(self.condicoes()["historico"]["provas"][0]["texto"],
                         "Fundada em 2001, franquia desde 2005")

    def test_o_que_falta_diz_o_motivo(self):
        rival = self.condicoes()
        self.assertEqual((rival["taxas"]["provas"], rival["taxas"]["falta"]), ([], "Não informado"))
        self.assertIsNone(rival["retorno"]["falta"])
        self.assertNotIn("conversao", rival)
        minha = self.condicoes(campo="minhas_condicoes")
        self.assertEqual(minha["investimento"]["falta"], "Página de franquia não lida")

    def test_minha_empresa_nao_e_comparada_consigo(self):
        self.assertIsNone(self.obter("/api/empresas/1")["minhas_condicoes"])

    def test_sem_empresa_escolhida_a_ficha_funciona(self):
        self.conexao.execute("DELETE FROM minha_empresa")
        ficha = self.obter("/api/empresas/2")
        self.assertIsNone(ficha["minhas_condicoes"])
        self.assertTrue(ficha["perfil"]["condicoes"])

    def test_referencia_de_fora_nao_tem_condicao_de_franquia(self):
        self.conexao.execute("UPDATE concorrentes SET tipo = 'referencia_global' WHERE id = 2")
        ficha = self.obter("/api/empresas/2")["perfil"]
        self.assertEqual(ficha["condicoes"], [])
        self.assertTrue(ficha["posicionamento"])

    def test_precos_mostram_so_o_que_esta_no_site(self):
        self.conexao.execute("""
            INSERT INTO produtos (empresa_id, grupo, chave, nome, url, preco, moeda, situacao) VALUES
                (2, 'produto', 'a', 'A', 'https://b.test/a', 10.5, 'BRL', 'no_site'),
                (2, 'produto', 'b', 'B', 'https://b.test/b', 20, 'BRL', 'no_site'),
                (2, 'produto', 'c', 'C', 'https://b.test/c', 99, 'BRL', 'removido');
            UPDATE concorrentes SET site = 'https://b.test' WHERE id = 2;
        """)
        self.assertEqual(self.condicoes()["precos"]["provas"][0]["texto"],
                         "2 produtos, de R$ 10,50 a R$ 20,00")

    def test_planilha_traz_as_provas_e_o_que_falta(self):
        status, _, corpo = pedir("/api/planilhas/concorrentes.xlsx")
        self.assertEqual(status, 200)
        linhas = [[c.value for c in linha] for linha in load_workbook(BytesIO(corpo))["Condições das redes"]]
        textos = [str(v) for linha in linhas for v in linha]
        self.assertIn("COMPACTO: A partir de 200 mil investimento inicial", textos)
        self.assertIn("Somos a maior rede de testes do Brasil.", textos)
        self.assertIn("Página de franquia não lida", textos)


if __name__ == "__main__":
    unittest.main()
