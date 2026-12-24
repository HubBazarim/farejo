"""Banco descartável, dados de exemplo e pedidos à aplicação, usados por mais de um teste."""

import asyncio
import json
import os
import unittest
from datetime import UTC, date, datetime, timedelta
from unittest.mock import patch
from urllib.parse import urlsplit

import psycopg
from psycopg.rows import dict_row

from src import coleta, main
from tests.test_ciclo import ESQUEMA

HOJE = date.today()


def criar_banco(nome: str):
    """Cria o banco, aponta o ambiente para ele e devolve o que precisa ser desfeito."""
    with psycopg.connect(autocommit=True) as conexao:
        conexao.execute(f"DROP DATABASE IF EXISTS {nome} WITH (FORCE)")
        conexao.execute(f"CREATE DATABASE {nome}")
    ambiente = patch.dict(os.environ, {"PGDATABASE": nome})
    ambiente.start()
    with psycopg.connect(autocommit=True) as conexao:
        conexao.execute(ESQUEMA.read_text(encoding="utf-8"))
    coleta.evoluir_banco()
    return ambiente


def apagar_banco(nome: str, ambiente) -> None:
    ambiente.stop()
    with psycopg.connect(autocommit=True) as conexao:
        conexao.execute(f"DROP DATABASE IF EXISTS {nome} WITH (FORCE)")


def pedir(caminho: str, enviado: dict | None = None) -> tuple[int, dict[str, str], bytes]:
    """Pede direto à aplicação (POST quando há o que enviar): situação, cabeçalhos e corpo."""
    corpo_do_pedido = b"" if enviado is None else json.dumps(enviado).encode()
    partes = urlsplit(caminho)
    recebido: list[dict] = []
    pedidos = iter([True])

    async def receber() -> dict:
        if not next(pedidos, False):
            await asyncio.Event().wait()  # O navegador segue conectado, sem mandar mais nada.
        return {"type": "http.request", "body": corpo_do_pedido, "more_body": False}

    async def enviar(mensagem: dict) -> None:
        recebido.append(mensagem)

    asyncio.run(main.app(
        {
            "type": "http", "asgi": {"version": "3.0", "spec_version": "2.4"},
            "http_version": "1.1", "method": "GET" if enviado is None else "POST", "scheme": "http", "path": partes.path, "raw_path": partes.path.encode(),
            "root_path": "", "query_string": partes.query.encode(),
            "headers": [(b"host", b"localhost"), (b"content-type", b"application/json")], "client": ("127.0.0.1", 1),
            "server": ("localhost", 8000),
        },
        receber, enviar,
    ))
    inicio = next(m for m in recebido if m["type"] == "http.response.start")
    corpo = b"".join(m.get("body", b"") for m in recebido if m["type"] == "http.response.body")
    return inicio["status"], {k.decode(): v.decode() for k, v in inicio["headers"]}, corpo


class ComDados(unittest.TestCase):
    def setUp(self):
        self.conexao = psycopg.connect(row_factory=dict_row, autocommit=True)
        self.addCleanup(self.conexao.close)
        self.conexao.execute(
            "TRUNCATE eventos, execucoes, fontes, concorrentes, redes, unidades, municipios, normas,"
            " indicadores, series, escassez, historico, briefings RESTART IDENTITY CASCADE"
        )
        self.conexao.execute("""
            INSERT INTO concorrentes (nome, tipo) VALUES ('Rede A', 'franquia'), ('Rede B', 'franquia');
            INSERT INTO minha_empresa (empresa) VALUES ('Rede A');
            INSERT INTO municipios (codigo, nome, uf, regiao_imediata, populacao, clinicas,
                                    clinicas_antes, renda_por_pessoa, latitude, longitude,
                                    ano_clinicas, ano_antes)
                VALUES (1, 'Sede', 'SP', 'R', 100000, 50, 40, 2000, 0, 0, 2024, 2022),
                       (2, 'São José', 'SC', 'R', 100000, 80, 60, 2500, 0, 0.3, 2024, 2022),
                       (3, 'Sem Dado', 'AC', 'R', 9000, NULL, NULL, NULL, 1, 1, 2024, 2022);
            INSERT INTO redes (nome, mapeada_desde)
                VALUES ('Rede A', CURRENT_DATE), ('Rede B', CURRENT_DATE);
            INSERT INTO unidades (rede, chave, nome, municipio, situacao) VALUES
                ('Rede A', 's', 'Sede', 1, 'aberta'), ('Rede B', 'a', 'Centro', 2, 'aberta'),
                ('Rede B', 'b', 'Praia', 2, 'anunciada'), ('Rede B', 'c', 'Antiga', 2, 'removida');
            INSERT INTO fontes (nome, url, formato, categoria, orgao, origem, metodo,
                                cobertura_desde, pais) VALUES
                ('MAPA', 'https://m.test', 'html', 'regulatorio', 'MAPA', 'oficial', 'mapa',
                 CURRENT_DATE - 365, 'BR'),
                ('Journal', 'https://j.test', 'rss', 'mercado', NULL, 'imprensa', 'feed',
                 CURRENT_DATE - 10, 'US');
        """)

    def evento(self, titulo, fonte=1, dias=1, nota=None, conteudo="texto", validacao="nao_verificado",
               url="https://e.test"):
        quando = None if dias is None else datetime.combine(
            HOJE - timedelta(days=dias), datetime.min.time(), UTC)
        return self.conexao.execute(
            "INSERT INTO eventos (fonte_id, titulo, conteudo, url, categoria, hash_dedup,"
            " publicado_em, relevancia, validacao) VALUES (%s, %s, %s, %s, %s,"
            " md5(%s) || md5(%s), %s, %s, %s) RETURNING id",
            (fonte, titulo, conteudo, url, "regulatorio" if fonte == 1 else "mercado",
             titulo, url, quando, nota, validacao),
        ).fetchone()["id"]

    def documento(self, evento, situacao, prazo=None):
        self.conexao.execute(
            "INSERT INTO documentos (evento_id, orgao, natureza, situacao, prazo_em)"
            " VALUES (%s, 'MAPA', 'consulta_publica', %s, %s)",
            (evento, situacao, prazo and HOJE + timedelta(days=prazo)))

    def leitura(self, fonte, status):
        self.conexao.execute(
            "INSERT INTO execucoes (fonte_id, tipo, status, finalizada_em)"
            " VALUES (%s, 'coleta', %s, now())", (fonte, status))

    def obter(self, caminho):
        status, _, corpo = pedir(caminho)
        self.assertEqual(status, 200, corpo[:300])
        return json.loads(corpo)
