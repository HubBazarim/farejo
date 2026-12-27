"""Prepara o banco antes de a aplicação subir: estrutura, usuários e permissões.

É o único programa que usa a senha de administrador. Roda sozinho no contêiner 'preparar':

    docker compose run --rm preparar

Pode ser repetido à vontade: só faz o que falta e refaz as permissões.
"""

import logging
import os
import sys

import psycopg
from psycopg import sql

from src.coleta import evoluir_banco

logger = logging.getLogger("uvicorn.error")

USUARIO_DA_APLICACAO = "farejo_app"
# Só lê. É com ele que o Claude consulta os dados, por src/claude.py.
USUARIO_DO_CLAUDE = "farejo_claude"
SENHA_MINIMA = 16
# Ligações recalculadas a cada coleta. São as únicas tabelas em que a aplicação apaga linhas.
RECALCULADAS = ("documento_normas", "evento_cidades", "evento_empresas", "evento_temas")
# O histórico só cresce, e as migrações são assunto do administrador.
SO_ACRESCENTA = ("historico",)
SO_LEITURA = ("migracoes",)


def _existe(conexao: psycopg.Connection, usuario: str) -> bool:
    return conexao.execute(
        "SELECT 1 FROM pg_roles WHERE rolname = %s", (usuario,)).fetchone() is not None


def criar_usuario(conexao: psycopg.Connection, senha: str, usuario: str = USUARIO_DA_APLICACAO,
                  variavel: str = "APP_DB_PASSWORD") -> None:
    """Cria o usuário, ou atualiza a senha. Ele não cria bancos, tabelas nem usuários."""
    if len(senha) < SENHA_MINIMA:
        raise ValueError(f"{variavel} precisa ter pelo menos {SENHA_MINIMA} caracteres.")
    nome = sql.Identifier(usuario)
    if not _existe(conexao, usuario):
        conexao.execute(sql.SQL("CREATE ROLE {}").format(nome))
    # A senha segue cifrada: em texto puro, poderia aparecer no registro do banco.
    cifrada = conexao.pgconn.encrypt_password(
        senha.encode(), usuario.encode(), b"scram-sha-256"
    ).decode()
    conexao.execute(
        sql.SQL("ALTER ROLE {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION"
                " NOBYPASSRLS PASSWORD {}").format(nome, sql.Literal(cifrada))
    )


def conceder(conexao: psycopg.Connection) -> None:
    """Dá só o que a aplicação usa. Refeito sempre, para alcançar as tabelas novas."""
    nome = sql.Identifier(USUARIO_DA_APLICACAO)

    def tabelas(lista: tuple[str, ...]) -> sql.Composed:
        return sql.SQL(", ").join(sql.Identifier("public", tabela) for tabela in lista)

    for comando in (
        sql.SQL("REVOKE CREATE ON SCHEMA public FROM PUBLIC"),
        sql.SQL("REVOKE ALL ON ALL TABLES IN SCHEMA public FROM {}").format(nome),
        sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(nome),
        sql.SQL("GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA public TO {}").format(nome),
        sql.SQL("GRANT DELETE ON {} TO {}").format(tabelas(RECALCULADAS), nome),
        sql.SQL("REVOKE UPDATE ON {} FROM {}").format(tabelas(SO_ACRESCENTA), nome),
        sql.SQL("REVOKE INSERT, UPDATE ON {} FROM {}").format(tabelas(SO_LEITURA), nome),
        # Uma consulta presa não pode ocupar o banco para sempre. Nenhuma do Farejo chega perto disso.
        sql.SQL("ALTER ROLE {} SET statement_timeout = '120s'").format(nome),
    ):
        conexao.execute(comando)


def preparar_claude(conexao: psycopg.Connection, senha: str) -> bool:
    """Cria o usuário que só lê. Sem senha no .env, a ligação com o Claude fica desligada."""
    nome = sql.Identifier(USUARIO_DO_CLAUDE)
    if not senha:
        if _existe(conexao, USUARIO_DO_CLAUDE):
            conexao.execute(sql.SQL("ALTER ROLE {} NOLOGIN").format(nome))
        return False
    criar_usuario(conexao, senha, USUARIO_DO_CLAUDE, "CLAUDE_DB_PASSWORD")
    banco = sql.Identifier(conexao.info.dbname)
    for comando in (
        # O que segura a gravação é a falta de permissão. Os limites abaixo são uma segunda barreira.
        sql.SQL("ALTER ROLE {} CONNECTION LIMIT 10").format(nome),
        sql.SQL("ALTER ROLE {} SET default_transaction_read_only = on").format(nome),
        sql.SQL("ALTER ROLE {} SET statement_timeout = '20s'").format(nome),
        # Por padrão, o PostgreSQL deixa qualquer usuário criar tabelas temporárias.
        sql.SQL("REVOKE TEMPORARY ON DATABASE {} FROM PUBLIC").format(banco),
        sql.SQL("REVOKE ALL ON ALL TABLES IN SCHEMA public FROM {}").format(nome),
        sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(nome),
        sql.SQL("GRANT SELECT ON ALL TABLES IN SCHEMA public TO {}").format(nome),
    ):
        conexao.execute(comando)
    return True


def principal() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    try:
        evoluir_banco()
        with psycopg.connect() as conexao:
            criar_usuario(conexao, os.environ.get("APP_DB_PASSWORD", ""))
            conceder(conexao)
            preparar_claude(conexao, os.environ.get("CLAUDE_DB_PASSWORD", ""))
    except ValueError as erro:
        logger.error("%s", erro)
        return 1
    except psycopg.Error:
        logger.exception("O banco não pôde ser preparado")
        return 1
    logger.info("Banco pronto")
    return 0


if __name__ == "__main__":
    sys.exit(principal())
