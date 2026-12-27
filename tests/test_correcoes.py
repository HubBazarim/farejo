"""Testa contagem de publicações, filtros, ranking e segurança.

Os dados de pessoas são inventados.
"""

import json
import os
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import psycopg
from fastapi import FastAPI
from psycopg.rows import dict_row

from src import analise, coleta, coletores, main, painel, preparar, robustez, territorio
from src.coletores import ErroColeta, Item
from tests import apoio
from tests.apoio import HOJE

BANCO_TESTE = "farejo_teste_correcoes"
CATALOGO = {
    "idade_maxima_dias": 365,
    "concorrentes": [
        {"nome": "Rede Blog", "tipo": "franquia", "site": "https://b.test", "termos": ["rede blog"]},
        {"nome": "Rede Muda", "tipo": "franquia", "site": "https://m.test", "termos": ["rede muda"]},
    ],
    "temas": [],
    "fontes": [
        {"nome": "Blog", "coletor": "feed", "url": "https://b.test/feed", "formato": "rss",
         "categoria": "concorrencia", "concorrente": "Rede Blog", "so_titulo": True,
         "palavras_chave": ["franquia"]},
    ],
}
FONTE = CATALOGO["fontes"][0]


def setUpModule():
    global ambiente
    ambiente = apoio.criar_banco(BANCO_TESTE)


def tearDownModule():
    apoio.apagar_banco(BANCO_TESTE, ambiente)


def ha(dias: int) -> datetime:
    return datetime.combine(HOJE - timedelta(days=dias), datetime.min.time(), UTC)


def feed(*itens: tuple[str, int]) -> bytes:
    """Um feed com (título, idade em dias). O endereço sai do título."""
    corpo = "".join(
        f"<item><title>{titulo}</title><link>https://b.test/{titulo.replace(' ', '-')}</link>"
        f"<description>Texto sobre franquia</description>"
        f"<pubDate>{ha(dias):%a, %d %b %Y %H:%M:%S} +0000</pubDate></item>"
        for titulo, dias in itens
    )
    return f'<?xml version="1.0"?><rss version="2.0"><channel>{corpo}</channel></rss>'.encode()


def coletar(paginas: dict[str, bytes], fonte: dict = FONTE) -> int | None:
    def baixar(url, *_, **__):
        if url not in paginas:
            raise ErroColeta("404")
        return paginas[url]

    with (patch.object(coletores, "baixar", side_effect=baixar), patch("time.sleep"),
          psycopg.connect(autocommit=True) as conexao):
        coleta.sincronizar_catalogo(conexao, CATALOGO)
        return coleta.coletar_fonte(conexao, fonte, CATALOGO)


class TestPublicacoes(unittest.TestCase):
    def setUp(self):
        with psycopg.connect(autocommit=True) as conexao:
            conexao.execute("TRUNCATE fontes, concorrentes RESTART IDENTITY CASCADE")

    def ler(self, consulta):
        with psycopg.connect(row_factory=dict_row) as conexao:
            return conexao.execute(consulta).fetchall()

    def test_conta_tudo_o_que_a_empresa_publicou_e_nao_so_o_guardado(self):
        """O erro original: a empresa publicava, e a tela mostrava zero."""
        paginas = {FONTE["url"]: feed(("Nova franquia", 3), ("Dicas de banho", 10),
                                      ("Receita de bolo", 40), ("Franquia antiga", 500))}
        self.assertEqual(coletar(paginas), 1)
        coletar(paginas)  # Ler de novo não pode contar em dobro.
        with psycopg.connect(row_factory=dict_row) as conexao:
            empresas = {e["nome"]: e for e in painel.comunicacao(conexao)["empresas"]}
        self.assertEqual(empresas["Rede Blog"]["publicacoes_em_um_ano"], 3)
        self.assertIsNone(empresas["Rede Blog"]["publicacoes_desde"])
        # Sem canal com datas, não é zero: não dá para contar.
        self.assertIsNone(empresas["Rede Muda"]["publicacoes_em_um_ano"])

    def test_avisa_quando_o_site_nao_mostra_o_ano_inteiro(self):
        coletar({FONTE["url"]: feed(("Nova franquia", 3), ("Dicas", 30))})
        with psycopg.connect(row_factory=dict_row) as conexao:
            [blog] = [e for e in painel.comunicacao(conexao)["empresas"] if e["nome"] == "Rede Blog"]
        self.assertEqual(blog["publicacoes_desde"], HOJE - timedelta(days=30))

    def test_separa_lidos_novos_guardados_e_descartados(self):
        primeira = {FONTE["url"]: feed(("Nova franquia", 3), ("Dicas de banho", 10))}
        coletar(primeira)
        coletar({FONTE["url"]: feed(("Outra franquia", 1), ("Nova franquia", 3), ("Dicas", 4),
                                    ("Dicas de banho", 10))})
        with psycopg.connect(row_factory=dict_row) as conexao:
            [fonte] = main.consultas.listar_fontes(conexao)
        campos = ("itens_lidos", "itens_novos", "itens_repetidos", "itens_descartados")
        self.assertEqual([fonte[c] for c in campos], [4, 1, 1, 2])

    def test_nao_guarda_o_texto_do_que_foi_descartado(self):
        coletar({FONTE["url"]: feed(("Dicas de banho", 10))})
        self.assertEqual(self.ler("SELECT count(*) AS n FROM eventos")[0]["n"], 0)
        [linha] = self.ler("SELECT * FROM publicacoes")
        self.assertEqual(set(linha), {"fonte_id", "endereco", "publicado_em"})
        self.assertRegex(linha["endereco"], "^[0-9a-f]{64}$")

    def test_depois_de_uma_falha_le_mais_paginas_e_avisa_o_que_nao_alcancou(self):
        url = FONTE["url"]
        coletar({url: feed(("Franquia zero", 20))})
        with psycopg.connect(autocommit=True) as conexao:
            conexao.execute("UPDATE execucoes SET iniciada_em = now() - interval '20 days'")
        paginas = {url: feed(("Franquia um", 1)), f"{url}?paged=2": feed(("Franquia dois", 9)),
                   f"{url}?paged=3": feed(("Franquia tres", 15))}
        self.assertEqual(coletar(paginas), 3)  # A fonte só pede uma página, mas havia atraso.
        [ultima] = self.ler("SELECT status, mensagem_erro FROM execucoes ORDER BY id DESC LIMIT 1")
        self.assertEqual(ultima["status"], "sucesso")
        self.assertIn("Pode faltar algo publicado entre", ultima["mensagem_erro"])

    def test_feed_que_ignora_a_paginacao_nao_e_lido_sem_fim(self):
        pagina = feed(("Franquia um", 1))
        with patch.object(coletores, "baixar", return_value=pagina) as baixar:
            itens = coletores.coletar_feed(FONTE, HOJE - timedelta(days=90))
        self.assertEqual((len(itens), baixar.call_count), (1, 2))


class TestFontesNovas(unittest.TestCase):
    def test_busca_so_fica_com_o_que_cita_uma_empresa(self):
        fonte = {"url": "https://j.test/", "buscas": ["rede blog", "rede muda"],
                 "termos_concorrentes": ["rede blog", "rede muda"]}
        respostas = [feed(("Rede Blog abre loja", 2), ("Gato perdido", 2)), feed()]
        with patch.object(coletores, "baixar", side_effect=respostas) as baixar, patch("time.sleep"):
            itens = coletores.coletar_busca(fonte, None)
        self.assertEqual([i.titulo for i in itens], ["Rede Blog abre loja"])
        self.assertEqual(baixar.call_args_list[0].args, ("https://j.test/?s=rede+blog&feed=rss2",))
        with self.assertRaises(ErroColeta):
            coletores.ler_busca(b"<html>manutencao</html>")

    def test_mapa_dividido_le_so_as_partes_alteradas_do_proprio_site(self):
        def indice(*partes):
            return ("<sitemapindex>" + "".join(
                f"<sitemap><loc>{u}</loc><lastmod>{d}</lastmod></sitemap>" for u, d in partes)
                + "</sitemapindex>").encode()
        fonte = {"url": "https://p.test/indice.xml", "partes": "/noticias-sitemap"}
        inicio = HOJE - timedelta(days=30)
        dados = indice(("https://p.test/noticias-sitemap1.xml", "2020-01-01"),
                       ("https://p.test/noticias-sitemap2.xml", HOJE.isoformat()),
                       ("https://p.test/video-sitemap.xml", HOJE.isoformat()),
                       ("http://10.0.0.1/noticias-sitemap3.xml", HOJE.isoformat()))
        self.assertEqual(coletores.ler_indice(dados, fonte, inicio),
                         ["https://p.test/noticias-sitemap2.xml"])
        with self.assertRaises(ErroColeta):
            coletores.ler_indice(indice(), fonte, inicio)

    def test_data_escrita_na_pagina(self):
        def data(campo):
            item = Item("T", "https://p.test/1")
            coletores.aplicar_pagina(item, f"<h1>T</h1>{campo}<p>Texto</p>".encode())
            return item.publicado_em
        self.assertEqual(data('<p class="date"> 27/01/2026 </p>'), datetime(2026, 1, 27, tzinfo=UTC))
        self.assertIsNone(data('<p class="date">Evento de 24/06/2026 a 27/06/2026</p>'))
        self.assertIsNone(data('<p class="date">31/02/2026</p>'))

    def test_noticias_reais_que_o_filtro_perdia(self):
        fontes = {f["nome"]: f for f in coleta.carregar_catalogo()["fontes"]}
        casos = [
            ("Tudodvet: novas", "Tudodvet aposta em inovação e projeta expansão nacional em 2026", True),
            ("Tudodvet: novas", "Você sabe qual pet sente mais frio? Será que é o seu?", False),
            ("Exterior: dvm360", "FDA ends approval of first drug for chemotherapy-induced diarrhea", True),
            ("Exterior: dvm360", "Mail-order pet medications from Canada face new customs rules", True),
            ("Exterior: dvm360", "12 holiday gift ideas for cats and dogs", False),
            ("Exterior: Today", "Nanos Raises $8.6M to Expand Dissolvable Pet Meds Platform", True),
            ("Panorama PetVet", "+Pet chega a Belém e amplia rede de hospitais veterinários", True),
            ("Panorama PetVet", "Ana torna-se gerente de marketing", False),
        ]
        for inicio, titulo, esperado in casos:
            [fonte] = [f for nome, f in fontes.items() if nome.startswith(inicio)]
            item = Item(titulo, "https://x.test/1", "", ha(1))
            self.assertEqual(coletores.item_relevante(item, fonte, 365), esperado, titulo)

    def test_blog_de_farmacia_e_filtrado_so_pelo_titulo(self):
        item = Item("Dicas de banho", "https://b.test/1", "Fale com a franquia", ha(1))
        self.assertFalse(coletores.item_relevante(item, FONTE, 365))
        self.assertTrue(coletores.item_relevante(item, {**FONTE, "so_titulo": False}, 365))


class QuadroFalso:
    """O que src/robustez.py usa de um Territorio, com três cidades inventadas."""
    def __init__(self):
        notas = {1: 0.9, 2: 0.6, 3: 0.1}
        self.notas = {c: dict.fromkeys(territorio.PESOS, n) for c, n in notas.items()}
        self.pesos = territorio.PESOS
        self.cidades = {c: {"codigo": c, "nome": f"Cidade {c}", "uf": "SP", "clinicas": 50}
                        for c in notas}
        self.novas = [{**cidade, "posicao": c, "indice": round(100 * notas[c])}
                      for c, cidade in self.cidades.items()]


class TestRobustez(unittest.TestCase):
    def test_simulacao_e_repetivel_e_soma_cem(self):
        quadro = QuadroFalso()
        primeira = robustez.simular(quadro, 200)
        self.assertEqual(primeira, robustez.simular(quadro, 200))
        self.assertEqual([c["primeiro"] for c in primeira], [100, 0, 0])
        self.assertEqual([c["entre_5"] for c in primeira], [100, 100, 100])

    def test_pesos_mudam_a_ordem_e_o_empate_vai_para_quem_tem_mais_clinicas(self):
        quadro = QuadroFalso()
        criterio = next(iter(territorio.PESOS))
        quadro.notas[3] = {**dict.fromkeys(territorio.PESOS, 0), criterio: 1}
        so_ele = {**dict.fromkeys(territorio.PESOS, 0), criterio: 10}
        self.assertEqual(robustez.ordenar(quadro, so_ele)[0], 3)
        self.assertNotEqual(robustez.ordenar(quadro, territorio.PESOS)[0], 3)
        quadro.cidades[2]["clinicas"] = 99
        self.assertEqual(robustez.ordenar(quadro, dict.fromkeys(territorio.PESOS, 0)), [2, 1, 3])


class TestCpf(unittest.TestCase):
    def test_oculta_cpf_e_preserva_outros_numeros(self):
        oculto = coletores.CPF_OCULTO
        # 111.444.777-35 é um número de exemplo, com dígitos válidos.
        for texto, esperado in (
            ("Titular 111.444.777-35.", f"Titular {oculto}."),
            ("MARIA EXEMPLO 11144477735", f"MARIA EXEMPLO {oculto}"),
            ("CPF 123.456.789-00", f"CPF {oculto}"),
        ):
            self.assertEqual(coletores.ocultar_cpf(texto), esperado)
        for texto in ("CNPJ 12.345.678/0001-95", "12345678000195", "Telefone 11987654321",
                      "Processo 21000.012345/2026-11", "https://x.test/11144477735", "11111111111",
                      "doi 10.1000/11144477735", "", None):
            self.assertEqual(coletores.ocultar_cpf(texto), texto)

    def test_nada_entra_no_banco_com_cpf(self):
        with psycopg.connect(autocommit=True) as conexao:
            conexao.execute("TRUNCATE fontes, concorrentes RESTART IDENTITY CASCADE")
        coletar({FONTE["url"]: feed(("Franquia de 111.444.777-35", 1))})
        with psycopg.connect() as conexao:
            [(titulo,)] = conexao.execute("SELECT titulo FROM eventos").fetchall()
        self.assertEqual(titulo, f"Franquia de {coletores.CPF_OCULTO}")

    def test_analise_importada_tambem_e_limpa(self):
        with patch.object(analise.Resultado, "model_validate", side_effect=lambda d: d):
            lido = analise.ler_resultado(json.dumps({"titulo": "Sobre 111.444.777-35"}))
        self.assertEqual(lido["titulo"], f"Sobre {coletores.CPF_OCULTO}")


class TestEnderecos(unittest.TestCase):
    def test_primeiro_endereco_tambem_e_conferido(self):
        for url in ("http://127.0.0.1/", "http://169.254.169.254/latest", "http://10.0.0.5/",
                    "file:///etc/passwd", "http://[::1]/"):
            with patch("requests.Session.request") as pedido, self.assertRaises(ErroColeta):
                coletores.baixar(url)
            pedido.assert_not_called()

    def test_catalogo_recusa_endereco_interno(self):
        original = json.loads(coleta.ARQUIVO_CATALOGO.read_text(encoding="utf-8"))
        with TemporaryDirectory() as pasta:
            arquivo = Path(pasta) / "catalogo.json"
            for url in ("http://localhost:5432/", "http://db/", "ftp://x.test/", "http://10.1.1.1/",
                        "https://usuario@x.test/", "http://servico.internal/", "", None):
                original["fontes"][0]["url"] = url
                arquivo.write_text(json.dumps(original), encoding="utf-8")
                with self.assertRaises(coleta.ErroCatalogo, msg=url):
                    coleta.carregar_catalogo(arquivo)


class TestCors(unittest.TestCase):
    def liberadas(self, ambiente, origens):
        aplicacao = FastAPI()
        main.configurar_cors(aplicacao, ambiente, origens)
        return [m.kwargs["allow_origins"] for m in aplicacao.user_middleware]

    def test_nenhuma_origem_liberada_sem_pedir(self):
        self.assertEqual(self.liberadas("development", ""), [])
        self.assertEqual(self.liberadas("production", ""), [])
        self.assertEqual(self.liberadas("production", "https://a.test"), [["https://a.test"]])
        for ambiente, origens in (("production", "http://a.test"), ("development", "*")):
            with self.assertRaises(ValueError):
                self.liberadas(ambiente, origens)


class TestUsuarioComum(unittest.TestCase):
    """A aplicação inteira precisa funcionar com o usuário sem poderes de administrador."""

    @classmethod
    def setUpClass(cls):
        with psycopg.connect() as conexao:
            conexao.execute("TRUNCATE fontes, concorrentes RESTART IDENTITY CASCADE")
            preparar.criar_usuario(conexao, os.environ["APP_DB_PASSWORD"])
            preparar.conceder(conexao)
            preparar.conceder(conexao)  # Precisa poder ser repetido.

    def setUp(self):
        troca = patch.dict(os.environ, {
            "PGUSER": preparar.USUARIO_DA_APLICACAO, "PGPASSWORD": os.environ["APP_DB_PASSWORD"]})
        troca.start()
        self.addCleanup(troca.stop)

    def test_coleta_completa_e_consultas(self):
        with (patch.object(coleta, "carregar_catalogo", return_value=CATALOGO),
              patch.object(coletores, "baixar", return_value=feed(("Nova franquia", 3)))):
            self.assertEqual(coleta.executar_coleta(), {"fontes": 1, "falhas": 0, "novos": 1})
        for caminho in ("/health/db", "/api/fontes", "/api/comunicacao", "/api/qualidade",
                        "/api/operacao", "/api/eventos", "/api/planilhas/completa.xlsx"):
            self.assertEqual(apoio.pedir(caminho)[0], 200, caminho)

    def test_verificacao_e_lote(self):
        with psycopg.connect(autocommit=True) as conexao:
            conexao.execute("INSERT INTO fontes (nome, url, formato, categoria)"
                            " VALUES ('V', 'https://v.test', 'rss', 'mercado')")
            evento = conexao.execute(
                "INSERT INTO eventos (fonte_id, titulo, url, categoria, hash_dedup) VALUES"
                " ((SELECT id FROM fontes WHERE nome = 'V'), 'T', 'https://v.test/1', 'mercado',"
                " repeat('e', 64)) RETURNING id").fetchone()[0]
            self.assertTrue(main.verificacao.registrar(
                conexao, evento, "confirmado", "Visto por 111.444.777-35"))
            nota = conexao.execute(
                "SELECT validacao_nota FROM eventos WHERE id = %s", (evento,)).fetchone()[0]
            self.assertEqual(nota, f"Visto por {coletores.CPF_OCULTO}")
            self.assertEqual(analise.exportar_lote(conexao, [evento])[1], 1)

    def test_nao_pode_mudar_a_estrutura_nem_apagar_o_historico(self):
        for comando in ("CREATE TABLE x (a int)", "DROP TABLE eventos", "CREATE DATABASE x",
                        "DELETE FROM eventos", "TRUNCATE eventos", "DELETE FROM historico",
                        "UPDATE historico SET campo = 'x'", "DELETE FROM migracoes",
                        "CREATE ROLE x", "ALTER TABLE fontes ADD COLUMN x int",
                        "COPY fontes TO PROGRAM 'true'", "SELECT pg_read_file('/etc/passwd')"):
            with psycopg.connect(autocommit=True) as conexao, self.assertRaises(
                    (psycopg.errors.InsufficientPrivilege), msg=comando):
                conexao.execute(comando)

    def test_consulta_presa_tem_limite_de_tempo(self):
        with psycopg.connect() as conexao:
            self.assertEqual(conexao.execute("SHOW statement_timeout").fetchone()[0], "2min")

    def test_senha_curta_e_recusada(self):
        with psycopg.connect() as conexao, self.assertRaises(ValueError):
            preparar.criar_usuario(conexao, "curta")


if __name__ == "__main__":
    unittest.main()
