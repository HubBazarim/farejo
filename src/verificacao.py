"""Verificação de um acontecimento, feita por uma pessoa.

O Farejo não sabe se uma notícia é verdadeira. Quem conferiu em outra fonte registra aqui o que
concluiu. O que é descartado continua guardado, mas sai dos números, dos alertas e da análise.
"""

import psycopg

from src.coletores import ocultar_cpf

LIMITE_NOTA = 300
# Sem o motivo, ninguém consegue rever a decisão depois.
EXIGEM_NOTA = {
    "divergente": "Diga qual fonte diverge e o que ela informa.",
    "descartado": "Diga por que o acontecimento foi descartado.",
}


class VerificacaoInvalida(ValueError):
    """A mensagem é mostrada a quem usa o Farejo."""


def registrar(conexao: psycopg.Connection, evento_id: int, situacao: str, nota: str) -> bool:
    """Grava a conclusão. Devolve False quando o evento não existe."""
    nota = ocultar_cpf(" ".join(nota.split()))
    if not nota and situacao in EXIGEM_NOTA:
        raise VerificacaoInvalida(EXIGEM_NOTA[situacao])
    evento = conexao.execute(
        "SELECT tipo FROM eventos WHERE id = %s FOR UPDATE", (evento_id,)
    ).fetchone()
    if evento is None:
        return False
    if evento[0] != "acontecimento":
        raise VerificacaoInvalida("Um panorama é calculado pelo Farejo e não passa por verificação.")
    verificado = situacao != "nao_verificado"
    conexao.execute(
        """
        UPDATE eventos SET validacao = %s, validacao_nota = %s,
               validacao_em = CASE WHEN %s THEN now() END
        WHERE id = %s
        """,
        (situacao, nota if verificado and nota else None, verificado, evento_id),
    )
    return True
