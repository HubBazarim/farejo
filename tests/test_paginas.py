"""Vigilância das páginas de franquia e apresentação. Não acessa a internet.

    docker compose run --rm testes python -m unittest tests.test_paginas

Empresas, pessoas e valores são inventados.
"""

import unittest
from decimal import Decimal
from io import BytesIO
from unittest.mock import patch

import psycopg
from openpyxl import load_workbook

from src import classificacao, coleta, coletores, ligacoes, paginas, portfolio
from tests.apoio import ComDados, apagar_banco, criar_banco, pedir

BANCO = "farejo_teste_paginas"
FRANQUIA, SOBRE = "https://b.test/franquia", "https://b.test/sobre"
ENCHE = "".join(f"<p>Parágrafo número {n} com texto suficiente para a página parecer completa.</p>"
                for n in ("um", "dois", "três", "quatro", "cinco", "seis"))


def setUpModule():
    setUpModule.ambiente = criar_banco(BANCO)


def tearDownModule():
    apagar_banco(BANCO, setUpModule.ambiente)


def pagina(*partes: str) -> bytes:
    return f"<html><body><h1>Seja um franqueado</h1>{ENCHE}{''.join(partes)}</body></html>".encode()


def numero(valor: str) -> str:
    return f"<div><h3>{valor}</h3><p>investimento inicial</p></div>"


class TestLeitor(unittest.TestCase):
    def ler(self, html: str) -> list[str]:
        return paginas.ler_linhas(html.encode())

    def test_menu_rodape_avisos_e_botoes_ficam_de_fora(self):
        self.assertEqual(self.ler("""
            <head><title>Site</title></head><nav>Início</nav><header>Telefone</header>
            <header><h1>Franquia</h1></header>
            <div class="cookie-notice">Usamos cookies</div><p>Este site usa cookies para tudo.</p>
            <select><option>Escolha a cidade</option></select>
            <a href="/x">Quero ser um franqueado agora mesmo</a><button>Enviar</button>
            <p>Leia <a href="/coF">a circular de oferta</a> antes de assinar o contrato.</p>
            <div class="blog-post"><h2>Dicas de verão para o seu pet</h2></div>
            <p>6 cadastros</p><script>var a = 1</script><footer>Rua A</footer>"""),
            ["Franquia", "Leia a circular de oferta antes de assinar o contrato."])

    def test_nao_guarda_contato_nem_nome_de_quem_da_depoimento(self):
        self.assertEqual(self.ler("""
            <p>Adoro trabalhar com esta rede.</p><p>Fulana de Tal</p><p>Franqueada · Cidade, SP</p>
            <p>Ligue (11) 99999-0000</p><p>contato@b.test</p><p>CPF 529.982.247-25 do sócio</p>"""),
            ["Adoro trabalhar com esta rede.", "CPF [CPF oculto] do sócio"])

    def test_texto_repetido_para_celular_conta_uma_vez(self):
        self.assertEqual(self.ler("<p>Taxa de R$ 10 mil</p><p>TAXA DE R$ 10 MIL!</p>"), ["Taxa de R$ 10 mil"])


class TestComparacao(unittest.TestCase):
    def test_o_que_nao_e_mudanca(self):
        antes = ["Atualizado em 01/02/2026", "Rede sólida e segura", "Saiba mais", "Retorno em 24 meses"]
        depois = ["Retorno em 24 meses!", "REDE SÓLIDA E SEGURA", "Confira", "Atualizado em 03/04/2026"]
        self.assertEqual(paginas.comparar(antes, depois), [])

    def test_valor_vem_primeiro_com_o_vizinho_que_o_explica(self):
        antes = ["Somos uma rede de farmácias para animais", "Investimento inicial", "R$ 300-500k", "Fim"]
        depois = ["Somos a maior rede de farmácias para animais", "Investimento inicial", "R$ 350-600k", "Fim"]
        valor, texto = paginas.comparar(antes, depois)
        self.assertEqual(valor, {"antes": "R$ 300-500k", "depois": "R$ 350-600k",
                                 "perto": "Investimento inicial / Fim"})
        self.assertTrue(paginas.mudou_valor(valor))
        self.assertIsNone(texto["perto"])
        self.assertFalse(paginas.mudou_valor(texto))

    def test_trecho_que_entra_e_trecho_que_sai(self):
        trechos = paginas.comparar(["Treinamento de duas semanas na matriz"], ["Sem taxa de propaganda nacional"])
        self.assertEqual([(t["antes"], t["depois"]) for t in trechos], [
            ("Treinamento de duas semanas na matriz", None), (None, "Sem taxa de propaganda nacional")])

    def test_o_que_conta_como_valor(self):
        casos = {("+170", "+180"): True, ("+12%", "+15%"): True, ("Retorno em 24 meses", "Retorno em 18 meses"): True,
                 ("Taxa de R$ 10 mil", "Taxa única de R$ 10 mil"): False, ("Desde 2010", "Desde 2011"): False,
                 (None, "Compra da Farmácia X em 2026"): False, (None, "Royalties de 5%"): True}
        for (antes, depois), esperado in casos.items():
            with self.subTest(antes=antes, depois=depois):
                self.assertIs(paginas.mudou_valor({"antes": antes, "depois": depois}), esperado)


class TestVigilancia(ComDados):
    def setUp(self):
        super().setUp()
        self.fonte = {"nome": "Rede B: páginas", "coletor": "paginas", "url": FRANQUIA, "formato": "html",
                      "categoria": "concorrencia", "concorrente": "Rede B", "origem": "empresa",
                      "paginas": {"franquia": FRANQUIA}}
        self.catalogo = {"idade_maxima_dias": 365, "temas": [], "fontes": [self.fonte], "concorrentes": [
            {"nome": n, "tipo": "franquia", "site": "https://x.test", "termos": [n]} for n in ("Rede A", "Rede B")]}
        espera = patch.object(paginas, "ESPERA_DA_CONFERENCIA", 0)
        espera.start()
        self.addCleanup(espera.stop)

    def coletar(self, *leituras):
        """Cada leitura é o que o site devolve, na ordem dos pedidos."""
        with patch.object(paginas, "baixar", side_effect=leituras) as baixar, \
                psycopg.connect(autocommit=True) as conexao:
            coleta.sincronizar_catalogo(conexao, self.catalogo)
            novos = coleta.coletar_fonte(conexao, self.fonte, self.catalogo)
            ligacoes.atualizar(conexao, self.catalogo)
            classificacao.atualizar(conexao, self.catalogo)
        self.assertEqual(baixar.call_count, len(leituras))
        return novos

    def execucao(self):
        return self.conexao.execute(
            "SELECT status, mensagem_erro FROM execucoes ORDER BY id DESC LIMIT 1").fetchone()

    def test_primeira_leitura_e_so_a_base(self):
        self.assertEqual(self.coletar(pagina(numero("R$ 300 mil"))), 0)
        dados = self.obter("/api/paginas")
        self.assertEqual([(p["empresa"], p["tipo"], p["mudancas"]) for p in dados["paginas"]],
                         [("Rede B", "franquia", 0)])
        self.assertEqual(dados["mudancas"], [])
        self.assertEqual(self.coletar(pagina(numero("R$ 300 mil"))), 0)

    def test_mudanca_mostra_antes_depois_data_e_link(self):
        self.coletar(pagina(numero("R$ 300 mil")))
        nova = pagina(numero("R$ 350 mil"))
        self.assertEqual(self.coletar(nova, nova), 1)
        mudanca = self.obter("/api/paginas?empresa=2")["mudancas"][0]
        self.assertEqual((mudanca["trechos"][0]["antes"], mudanca["trechos"][0]["depois"], mudanca["url"]),
                         ("R$ 300 mil", "R$ 350 mil", FRANQUIA))
        evento = self.obter(f"/api/eventos/{mudanca['evento_id']}")
        self.assertIn("Rede B mudou a página de franquia: de “R$ 300 mil” para “R$ 350 mil”", evento["titulo"])
        self.assertIn("Antes: “R$ 300 mil”. Depois: “R$ 350 mil”", evento["conteudo"])
        self.assertEqual((evento["url"], evento["relevancia"], evento["empresas"][0]["nome"]), (FRANQUIA, 5, "Rede B"))
        self.assertEqual(evento["mudanca"]["trechos"], mudanca["trechos"])
        # A nova versão vira a base: a mesma mudança não é avisada de novo.
        self.assertEqual(self.coletar(nova), 0)
        self.assertEqual(self.obter("/api/paginas?empresa=1"), {"paginas": [], "mudancas": []})

    def test_mudar_so_o_texto_vale_menos(self):
        self.coletar(pagina("<p>Rede jovem e cheia de energia</p>"))
        nova = pagina("<p>Rede madura e cheia de energia</p>")
        self.coletar(nova, nova)
        evento = self.obter(f"/api/eventos/{self.obter('/api/paginas')['mudancas'][0]['evento_id']}")
        self.assertEqual(evento["relevancia"], 3)
        self.assertIn("só o texto", evento["relevancia_motivos"][-1])

    def test_conteudo_sorteado_nao_e_mudanca(self):
        dica = lambda x: pagina(f"<p>{x} em destaque nesta visita</p>")  # noqa: E731
        self.coletar(dica("Colírio"))
        self.assertEqual(self.coletar(dica("Pomada"), dica("Biscoito")), 1)  # Colírio saiu nas duas.
        trechos = self.obter("/api/paginas")["mudancas"][0]["trechos"]
        self.assertEqual([(t["antes"], t["depois"]) for t in trechos], [("Colírio em destaque nesta visita", None)])
        # Nem Pomada nem Biscoito ficaram na base: não há o que "sair" depois.
        self.assertEqual(self.coletar(pagina()), 0)

    def test_conteudo_que_volta_na_segunda_leitura_nao_saiu(self):
        self.coletar(pagina("<p>Selo de excelência da rede</p>"))
        self.assertEqual(self.coletar(pagina(), pagina("<p>Selo de excelência da rede</p>")), 0)

    def test_falha_ou_pagina_vazia_nao_e_mudanca(self):
        self.coletar(pagina(numero("R$ 300 mil")))
        for leitura in (b"<html><body><h1>Em manuten\xc3\xa7\xc3\xa3o</h1></body></html>",
                        coletores.ErroColeta("A fonte respondeu HTTP 404.")):
            with self.subTest(leitura):
                self.assertIsNone(self.coletar(leitura))
                self.assertEqual(self.execucao()["status"], "falha")
        self.assertEqual(self.obter("/api/paginas")["mudancas"], [])
        self.assertEqual(self.coletar(pagina(numero("R$ 300 mil"))), 0)

    def test_uma_pagina_fora_do_ar_nao_impede_a_outra(self):
        self.fonte["paginas"]["apresentacao"] = SOBRE
        self.assertEqual(self.coletar(coletores.ErroColeta("A fonte respondeu HTTP 500."), pagina()), 0)
        execucao = self.execucao()
        self.assertEqual(execucao["status"], "parcial")
        self.assertIn("Página de franquia não foi lida", execucao["mensagem_erro"])
        self.assertEqual([p["tipo"] for p in self.obter("/api/paginas")["paginas"]], ["apresentacao"])

    def test_planilha_traz_antes_e_depois(self):
        self.coletar(pagina(numero("R$ 300 mil")))
        nova = pagina(numero("R$ 350 mil"))
        self.coletar(nova, nova)
        status, _, corpo = pedir("/api/planilhas/concorrentes.xlsx")
        self.assertEqual(status, 200)
        aba = load_workbook(BytesIO(corpo))["Mudanças nas páginas"]
        valores = [c.value for linha in aba.iter_rows() for c in linha]
        self.assertIn("R$ 300 mil", valores)
        self.assertIn("R$ 350 mil", valores)


class TestCatalogo(unittest.TestCase):
    def test_paginas_do_catalogo_sao_validas(self):
        fontes = [f for f in coleta.carregar_catalogo()["fontes"] if f["coletor"] == "paginas"]
        self.assertTrue(fontes)
        enderecos = [url for f in fontes for url in f["paginas"].values()]
        self.assertEqual(len(enderecos), len(set(enderecos)))
        # O robots.txt deste endereço proíbe a leitura da página de franquia.
        self.assertFalse([url for url in enderecos if "lp.vetformula" in url])

    def test_loja_com_mais_de_uma_pagina(self):
        def loja(*itens):
            return "".join(
                f'<div class="js-item-product"><a href="https://l.test/{i}"></a><div class="js-item-name">'
                f'Item {i}</div><span class="js-price-display">{preco}</span>'
                '<span class="js-compare-price-display">R$0,00</span></div>' for i, preco in itens).encode()
        fonte = {"leitor": "vet_formula_loja", "url": "https://l.test/", "url_seguinte": "https://l.test/{pagina}/"}
        with patch.object(portfolio, "baixar", side_effect=[
                loja((1, "R$135,00"), (2, "R$1.250,90")), loja((3, "Consulte")), b""]) as baixar, \
                patch.object(portfolio.time, "sleep"):
            lidos = portfolio.baixar_catalogo(fonte)
        self.assertEqual([p.preco for p in lidos], [Decimal("135.00"), Decimal("1250.90"), None])
        self.assertEqual(baixar.call_args[0][0], "https://l.test/3/")


if __name__ == "__main__":
    unittest.main()
