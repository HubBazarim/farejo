"""Operação: registra cada coleta e backup e avisa quando algum deles atrasa.

O Farejo roda em um container e não enxerga o Agendador do Windows. Por isso ele não diz se a
tarefa existe, só o que de fato aconteceu: quando foi a última execução e como terminou.
O agendamento e os backups ficam em 'scripts/farejo.ps1'.
"""

from datetime import datetime

import psycopg

# A coleta é semanal; um dia a mais evita aviso à toa quando o computador liga mais tarde.
PRAZO_EM_DIAS = 8
MAXIMO_DE_RODADAS = 12

# Trava do banco que a coleta segura do início ao fim, venha do botão ou do Agendador.
TRAVA_COLETA = 7_301_001
# Se ninguém segura a trava, uma leitura "em andamento" é resto de uma coleta que morreu.
SQL_COLETANDO = f"""EXISTS (
    SELECT 1 FROM pg_locks WHERE locktype = 'advisory' AND granted AND classid = 0
       AND objid = {TRAVA_COLETA}
       AND database = (SELECT oid FROM pg_database WHERE datname = current_database()))"""


def iniciar(conexao: psycopg.Connection, tipo: str, origem: str) -> int:
    """Abre o registro. Uma rodada ainda aberta só pode ser resto de uma interrupção."""
    conexao.execute(
        "UPDATE rodadas SET status = 'falha', finalizada_em = now(),"
        " detalhe = 'Interrompida antes de terminar.'"
        " WHERE tipo = %s AND status = 'em_andamento'", (tipo,)
    )
    return conexao.execute(
        "INSERT INTO rodadas (tipo, origem) VALUES (%s, %s) RETURNING id", (tipo, origem)
    ).fetchone()[0]


def terminar_coleta(
    conexao: psycopg.Connection, rodada: int, totais: dict[str, int], erro: str | None = None
) -> None:
    if erro or totais["falhas"] == totais["fontes"]:
        status = "falha"
    else:
        status = "parcial" if totais["falhas"] else "sucesso"
    conexao.execute(
        "UPDATE rodadas SET status = %s, finalizada_em = now(), fontes = %s, falhas = %s,"
        " novos = %s, detalhe = %s,"
        # Só há uma coleta por vez: o que foi lido depois do início é desta rodada.
        " repetidos = (SELECT sum(x.itens_repetidos) FROM execucoes x"
        " WHERE x.tipo = 'coleta' AND x.iniciada_em >= rodadas.iniciada_em)"
        " WHERE id = %s",
        (status, totais["fontes"], totais["falhas"], totais["novos"], erro, rodada),
    )


def coletando(conexao: psycopg.Connection) -> bool:
    return conexao.execute(f"SELECT {SQL_COLETANDO} AS agora").fetchone()["agora"]


def interrompida(conexao: psycopg.Connection) -> dict | None:
    """A última coleta, se ela parou antes de terminar."""
    return conexao.execute(
        f"""
        SELECT id, iniciada_em FROM (
            SELECT * FROM rodadas WHERE tipo = 'coleta' ORDER BY id DESC LIMIT 1
        ) AS r
        WHERE (status = 'falha' AND detalhe IS NOT NULL)
           OR (status = 'em_andamento' AND NOT {SQL_COLETANDO})
        """
    ).fetchone()


def situacao(conexao: psycopg.Connection) -> dict:
    """O que aconteceu por último. Usa conexão que devolve dicionários."""
    ultimas = conexao.execute(
        """
        SELECT
            -- Vem das leituras por fonte: vale também para coletas anteriores a este registro.
            (SELECT max(finalizada_em) FROM execucoes
              WHERE tipo = 'coleta' AND status = 'sucesso') AS coleta,
            (SELECT max(finalizada_em) FROM rodadas WHERE tipo = 'coleta' AND origem = 'agendada'
                AND status IN ('sucesso', 'parcial')) AS coleta_agendada,
            (SELECT max(finalizada_em) FROM rodadas
              WHERE tipo = 'backup' AND status = 'sucesso') AS backup
        """
    ).fetchone()
    return {
        **ultimas,
        "prazo_em_dias": PRAZO_EM_DIAS,
        "avisos": avisos(conexao),
        "rodadas": conexao.execute(
            f"""
            SELECT id, tipo, origem, iniciada_em, finalizada_em, fontes, falhas, novos,
                   repetidos,
                   CASE WHEN abandonada THEN 'falha' ELSE status END AS status,
                   CASE WHEN abandonada THEN 'Interrompida antes de terminar.' ELSE detalhe END
                       AS detalhe,
                   extract(epoch FROM finalizada_em - iniciada_em)::int AS segundos
            FROM (SELECT *, tipo = 'coleta' AND status = 'em_andamento'
                            AND NOT {SQL_COLETANDO} AS abandonada
                    FROM rodadas) AS r
            ORDER BY id DESC LIMIT %s
            """,
            (MAXIMO_DE_RODADAS,),
        ).fetchall(),
    }


def avisos(conexao: psycopg.Connection) -> list[dict]:
    """Coleta que parou no meio e coleta ou backup parado há mais que o prazo.

    Sem nenhum registro anterior, não há o que cobrar.
    """
    linhas = conexao.execute(
        """
        SELECT tipo, ultima, CURRENT_DATE - ultima::date AS dias FROM (
            SELECT 'coleta' AS tipo, max(finalizada_em) AS ultima FROM execucoes
            WHERE tipo = 'coleta' AND status = 'sucesso'
            UNION ALL
            SELECT 'backup', max(finalizada_em) FROM rodadas
            WHERE tipo = 'backup' AND status = 'sucesso'
        ) AS u
        WHERE ultima::date < CURRENT_DATE - %s ORDER BY tipo DESC
        """,
        (PRAZO_EM_DIAS,),
    ).fetchall()
    itens = [_descrever(linha["tipo"], linha["ultima"], linha["dias"]) for linha in linhas]
    if parada := interrompida(conexao):
        itens.insert(0, {
            "tipo": "interrompida", "chave": f"interrompida:{parada['id']}",
            "titulo": "A última coleta parou antes de terminar",
            "motivo": "Os dados anteriores foram mantidos. Use “Coletar agora” para ler o que faltou",
            "ultima": parada["iniciada_em"],
        })
    return itens


def _descrever(tipo: str, ultima: datetime, dias: int) -> dict:
    if tipo == "coleta":
        titulo = f"Coleta atrasada: a última foi há {dias} dias"
        motivo = "Use “Coletar agora” e confira o agendamento com o comando .\\farejo estado"
    else:
        titulo = f"Backup atrasado: o último foi há {dias} dias"
        motivo = "Rode o comando .\\farejo backup na pasta do projeto"
    # A data na chave faz o aviso voltar como não lido se atrasar de novo depois de resolvido.
    return {"tipo": tipo, "chave": f"{tipo}:{ultima:%Y-%m-%d}", "titulo": titulo,
            "motivo": motivo, "ultima": ultima}
