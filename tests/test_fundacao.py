"""Testes da base: banco, API e proteções. Executar com o Farejo no ar:

docker compose run --rm testes

Todo dado inserido é descartado por rollback.
"""

import json
import unittest
import urllib.request
from unittest.mock import patch

import psycopg
from fastapi import FastAPI
from psycopg import errors

from src import main

URL_BASE = "http://127.0.0.1:8000"


class TestApi(unittest.TestCase):
    def obter(self, caminho, origem=None):
        cabecalhos = {"Origin": origem} if origem else {}
        requisicao = urllib.request.Request(URL_BASE + caminho, headers=cabecalhos)
        with urllib.request.urlopen(requisicao, timeout=5) as resposta:
            return resposta.status, json.load(resposta), resposta.headers

    def test_aplicacao_responde(self):
        status, corpo, _ = self.obter("/health")
        self.assertEqual((status, corpo), (200, {"status": "ok"}))

    def test_banco_responde_com_todas_as_tabelas(self):
        status, corpo, _ = self.obter("/health/db")
        self.assertEqual(status, 200)
        self.assertEqual(corpo["tabelas"], sorted(main.TABELAS_ESPERADAS))

    def test_cors_nao_libera_outros_sites_nem_outros_programas_do_computador(self):
        for origem in ("https://malicioso.example", "http://localhost:3000", "http://127.0.0.1:5500"):
            _, _, cabecalhos = self.obter("/health", origem=origem)
            self.assertIsNone(cabecalhos.get("Access-Control-Allow-Origin"), origem)

    def test_erro_do_banco_nao_vaza_detalhes(self):
        falha = psycopg.OperationalError("detalhe-interno")
        with patch.object(main, "listar_tabelas", side_effect=falha):
            with self.assertLogs("uvicorn.error", level="ERROR"):
                resposta = main.saude_banco()
        self.assertEqual(resposta.status_code, 503)
        self.assertNotIn(b"detalhe-interno", resposta.body)

    def test_tabela_ausente_gera_503(self):
        with patch.object(main, "listar_tabelas", return_value={"fontes"}):
            with self.assertLogs("uvicorn.error", level="ERROR"):
                resposta = main.saude_banco()
        self.assertEqual(resposta.status_code, 503)

    def test_ambiente_invalido_e_recusado(self):
        with self.assertRaises(ValueError):
            main.configurar_cors(FastAPI(), "qualquer", "")


class TestBanco(unittest.TestCase):
    def setUp(self):
        self.conexao = psycopg.connect()
        self.addCleanup(self.conexao.close)
        self.addCleanup(self.conexao.rollback)

    def inserir(self, tabela, **valores):
        colunas = ", ".join(valores)
        marcadores = ", ".join(["%s"] * len(valores))
        return self.conexao.execute(
            f"INSERT INTO {tabela} ({colunas}) VALUES ({marcadores}) RETURNING id",
            list(valores.values()),
        ).fetchone()[0]

    def recusar(self, erro, tabela, **valores):
        with self.assertRaises(erro), self.conexao.transaction():
            self.inserir(tabela, **valores)

    def criar_fonte(self):
        return self.inserir(
            "fontes",
            nome="Fonte de teste automatizado",
            url="https://teste.invalid/feed",
            formato="rss",
            categoria="mercado",
        )

    def dados_evento(self, fonte_id):
        return {
            "fonte_id": fonte_id,
            "titulo": "Evento de teste",
            "url": "https://teste.invalid/1",
            "categoria": "mercado",
            "hash_dedup": "a" * 64,
        }

    def criar_briefing(self):
        return self.inserir(
            "briefings",
            titulo="Briefing de teste",
            periodo_inicio="2026-01-01",
            periodo_fim="2026-01-07",
            conteudo_md="# Teste",
            json_original="{}",
            hash_importacao="b" * 64,
        )

    def dados_insight(self, briefing_id, evento_id):
        return {
            "briefing_id": briefing_id,
            "evento_id": evento_id,
            "o_que_mudou": "x",
            "por_que_importa": "x",
            "area_dona": "pd",
            "acao_recomendada": "x",
            "referencias": '["https://teste.invalid/1"]',
        }

    def test_somente_as_tabelas_previstas_e_sem_pgvector(self):
        self.assertEqual(main.listar_tabelas(), set(main.TABELAS_ESPERADAS))
        extensoes = self.conexao.execute("SELECT extname FROM pg_extension").fetchall()
        self.assertNotIn(("vector",), extensoes)

    def test_evento_duplicado_e_recusado(self):
        dados = self.dados_evento(self.criar_fonte())
        self.inserir("eventos", **dados)
        self.recusar(errors.UniqueViolation, "eventos", **dados)

    def test_evento_exige_fonte_existente_e_url(self):
        dados = self.dados_evento(self.criar_fonte())
        self.recusar(errors.ForeignKeyViolation, "eventos", **{**dados, "fonte_id": -1})
        self.recusar(errors.NotNullViolation, "eventos", **{**dados, "url": None})
        self.recusar(errors.CheckViolation, "eventos", **{**dados, "url": "javascript:x"})

    def test_insight_exige_evento_e_referencias(self):
        evento_id = self.inserir("eventos", **self.dados_evento(self.criar_fonte()))
        dados = self.dados_insight(self.criar_briefing(), evento_id)
        self.recusar(errors.NotNullViolation, "insights", **{**dados, "evento_id": None})
        self.recusar(errors.CheckViolation, "insights", **{**dados, "referencias": "[]"})
        self.recusar(errors.CheckViolation, "insights", **{**dados, "referencias": "{}"})
        self.inserir("insights", **dados)

    def test_evento_citado_nao_pode_ser_apagado(self):
        evento_id = self.inserir("eventos", **self.dados_evento(self.criar_fonte()))
        self.inserir("insights", **self.dados_insight(self.criar_briefing(), evento_id))
        with self.assertRaises(errors.IntegrityError), self.conexao.transaction():
            self.conexao.execute("DELETE FROM eventos WHERE id = %s", (evento_id,))

    def test_execucao_exige_status_coerente(self):
        self.recusar(errors.CheckViolation, "execucoes", tipo="coleta", status="sucesso")
        self.inserir("execucoes", tipo="coleta")


if __name__ == "__main__":
    unittest.main()
