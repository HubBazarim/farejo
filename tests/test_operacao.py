"""Testa o registro das execuções e os avisos de atraso.

O agendamento e o backup em si são do Windows e não são testados aqui.
"""

import tempfile
from pathlib import Path
from unittest.mock import patch

import psycopg

from src import coleta, main, operacao, painel
from tests import apoio

BANCO_TESTE = "farejo_teste_operacao"
FONTE = {"nome": "Notícias", "url": "https://n.test", "formato": "rss", "categoria": "mercado",
         "coletor": "feed"}
CATALOGO = {"concorrentes": [], "temas": [], "idade_maxima_dias": 365,
            "fontes": [FONTE, {**FONTE, "nome": "Outra", "url": "https://o.test"}]}


def setUpModule():
    global ambiente
    ambiente = apoio.criar_banco(BANCO_TESTE)


def tearDownModule():
    apoio.apagar_banco(BANCO_TESTE, ambiente)


class TestOperacao(apoio.ComDados):
    def setUp(self):
        super().setUp()
        self.conexao.execute("TRUNCATE rodadas RESTART IDENTITY")

    def coletar(self, leituras, argumentos=()):
        """Roda a coleta com o resultado de cada fonte já definido: novos ou None (falha)."""
        with (
            patch.object(coleta, "carregar_catalogo", return_value=CATALOGO),
            patch.object(coleta, "coletar_fonte", side_effect=leituras),
            patch.object(coleta.expansao, "registrar_panoramas", return_value=1),
            patch("builtins.print"),
        ):
            return coleta.principal(list(argumentos))

    def rodadas(self):
        return self.obter("/api/operacao")["rodadas"]

    def test_coleta_registra_origem_e_resultado(self):
        self.assertEqual(self.coletar([3, 0], ["--agendada"]), 0)
        self.assertEqual(self.coletar([3, None]), 0)
        self.assertEqual(self.coletar([None, None]), coleta.SAIDA_SEM_FONTES)
        campos = ("origem", "status", "fontes", "falhas", "novos")
        self.assertEqual([tuple(r[c] for c in campos) for r in self.rodadas()], [
            ("manual", "falha", 2, 2, 1), ("manual", "parcial", 2, 1, 4),
            ("agendada", "sucesso", 2, 0, 4)])
        # Só a automática que leu alguma fonte conta como coleta automática.
        self.assertEqual(self.obter("/api/operacao")["coleta_agendada"],
                         self.rodadas()[2]["finalizada_em"])

    def test_coleta_soma_os_repetidos_das_fontes(self):
        def leitura(repetidos):
            def ler(*_):
                self.conexao.execute(
                    "INSERT INTO execucoes (tipo, status, finalizada_em, itens_encontrados,"
                    " itens_repetidos) VALUES ('coleta', 'sucesso', now(), 5, %s)", (repetidos,))
                return 0
            return ler

        def coletar(*repetidos):
            leituras = iter([leitura(r) for r in repetidos])
            with (
                patch.object(coleta, "carregar_catalogo", return_value=CATALOGO),
                patch.object(coleta, "coletar_fonte", side_effect=lambda *a: next(leituras)(*a)),
                patch.object(coleta.expansao, "registrar_panoramas", return_value=0),
                patch("builtins.print"),
            ):
                coleta.principal([])

        coletar(3, None)
        coletar(None, None)  # Fontes que só trazem tabelas não têm o que contar.
        coletar(2, 4)
        self.assertEqual([r["repetidos"] for r in self.rodadas()], [6, None, 3])

    def test_erro_no_meio_fica_registrado(self):
        with self.assertLogs("uvicorn.error"):
            self.assertEqual(self.coletar([3, RuntimeError("x")]), coleta.SAIDA_ERRO)
        [rodada] = self.rodadas()
        self.assertEqual(rodada["status"], "falha")
        self.assertIn("parou antes de terminar", rodada["detalhe"])
        self.assertIsNotNone(self.obter("/api/resumo")["coleta_interrompida"])

    def test_rodada_abandonada_e_fechada_pela_seguinte(self):
        self.conexao.execute("INSERT INTO rodadas (tipo) VALUES ('coleta'), ('backup')")
        self.coletar([1, 1])
        nova, copia, abandonada = self.rodadas()
        self.assertEqual((nova["status"], abandonada["status"]), ("sucesso", "falha"))
        self.assertEqual(copia["status"], "em_andamento")  # É de outro tipo.

    def test_segunda_coleta_ao_mesmo_tempo_nao_abre_rodada(self):
        with psycopg.connect(autocommit=True) as outra:
            outra.execute("SELECT pg_advisory_lock(%s)", (coleta.TRAVA_COLETA,))
            self.assertEqual(self.coletar([1, 1]), coleta.SAIDA_EM_ANDAMENTO)
        self.assertEqual(self.rodadas(), [])

    def test_coleta_que_morreu_no_meio_nao_fica_em_andamento(self):
        """Processo morto não grava nada: a tela precisa descobrir pela trava do banco."""
        self.leitura(1, "sucesso")
        self.conexao.execute("INSERT INTO rodadas (tipo) VALUES ('coleta')")
        self.conexao.execute(
            "INSERT INTO execucoes (tipo, fonte_id, status) VALUES ('coleta', 1, 'em_andamento')")
        situacao = lambda: next(f for f in self.obter("/api/fontes") if f["id"] == 1)["status"]  # noqa: E731
        with psycopg.connect(autocommit=True) as outra:  # Uma coleta de verdade, em outro processo.
            outra.execute("SELECT pg_advisory_lock(%s)", (coleta.TRAVA_COLETA,))
            resumo = self.obter("/api/resumo")
            self.assertEqual((resumo["coletando"], resumo["coleta_interrompida"]), (True, None))
            self.assertEqual((self.rodadas()[0]["status"], situacao()), ("em_andamento",) * 2)
            self.assertEqual(self.avisos(), {})
            with self.assertRaises(main.HTTPException) as recusa:
                main.iniciar_coleta(self.conexao)
            self.assertEqual(recusa.exception.status_code, 409)
        resumo = self.obter("/api/resumo")
        self.assertFalse(resumo["coletando"])
        self.assertIn("parou antes de terminar", resumo["coleta_interrompida"])
        self.assertEqual((self.rodadas()[0]["status"], situacao()), ("falha", "falha"))
        self.assertEqual(self.avisos(), {"interrompida": "critico"})
        self.coletar([1, 1])
        self.assertEqual(self.avisos(), {})

    def test_catalogo_com_erro_vira_frase_simples(self):
        with tempfile.TemporaryDirectory() as pasta:
            ruim = Path(pasta) / "catalogo.json"
            for texto in ('{"fontes": [', '{"fontes": []}', '{"concorrentes": [], "fontes": [{}]}'):
                ruim.write_text(texto, encoding="utf-8")
                with self.assertRaises(coleta.ErroCatalogo):
                    coleta.carregar_catalogo(ruim)
        with (patch.object(main, "carregar_catalogo", side_effect=coleta.ErroCatalogo("linha 1")),
              self.assertLogs("uvicorn.error", level="ERROR")):
            status, _, corpo = apoio.pedir("/api/tendencias")
        self.assertEqual(status, 500)
        self.assertIn("catalogo.json está com erro", corpo.decode())
        self.assertNotIn("linha 1", corpo.decode())

    def test_atualizacao_incompleta_do_banco_aparece_na_saude(self):
        self.assertEqual(apoio.pedir("/health/db")[0], 200)
        self.conexao.execute("DELETE FROM migracoes WHERE arquivo = '006_operacao.sql'")
        self.addCleanup(self.conexao.execute,
                        "INSERT INTO migracoes (arquivo) VALUES ('006_operacao.sql')")
        with self.assertLogs("uvicorn.error", level="ERROR"):
            self.assertEqual(apoio.pedir("/health/db")[0], 503)

    def lido_ha(self, dias):
        self.conexao.execute("TRUNCATE execucoes CASCADE")
        self.conexao.execute(
            "INSERT INTO execucoes (tipo, status, iniciada_em, finalizada_em) VALUES ('coleta',"
            " 'sucesso', now() - make_interval(days => %(d)s), now() - make_interval(days => %(d)s))",
            {"d": dias})

    def avisos(self):
        return {a["chave"].split(":")[0]: a["nivel"] for a in painel.alertas(self.conexao)["itens"]
                if a["tipo"] == "operacao"}

    def test_aviso_de_atraso_comeca_depois_do_prazo(self):
        self.assertEqual(self.avisos(), {})  # Instalação nova: nada a cobrar.
        self.lido_ha(operacao.PRAZO_EM_DIAS)
        self.assertEqual(self.avisos(), {})
        self.lido_ha(operacao.PRAZO_EM_DIAS + 1)
        self.assertEqual(self.avisos(), {"coleta": "critico"})
        [atraso] = self.obter("/api/operacao")["avisos"]
        self.assertIn("há 9 dias", atraso["titulo"])
        self.lido_ha(0)
        self.assertEqual(self.avisos(), {})

    def test_backup_atrasado_avisa_e_o_novo_resolve(self):
        def copiar(dias, status="sucesso"):
            self.conexao.execute(
                "INSERT INTO rodadas (tipo, status, iniciada_em, finalizada_em, detalhe) VALUES"
                " ('backup', %(s)s, now() - make_interval(days => %(d)s),"
                " now() - make_interval(days => %(d)s), 'a.dump')", {"d": dias, "s": status})
        copiar(30)
        copiar(0, "falha")  # Um backup que falhou não conta.
        self.assertEqual(self.avisos(), {"backup": "alto"})
        copiar(0)
        self.assertEqual(self.avisos(), {})
