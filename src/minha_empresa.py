"""De que empresa é a visão do mercado: a escolhida por quem usa, ou nenhuma (o setor inteiro).

A escolha fica no banco. Nas consultas, a função SQL 'minha(nome)' diz se uma empresa é ela.
Trocar de empresa também refaz notas e panoramas: ver 'coleta.trocar_empresa'.
"""

import psycopg
from psycopg.rows import tuple_row

# Farmácias dos EUA servem de referência: não há lojas nem ranking no Brasil para elas.
SO_REFERENCIA = "referencia_global"


class EscolhaInvalida(ValueError):
    """A mensagem é mostrada a quem usa o Farejo."""


def nome(conexao: psycopg.Connection) -> str | None:
    linha = conexao.cursor(row_factory=tuple_row).execute(
        "SELECT empresa FROM minha_empresa"
    ).fetchone()
    return linha[0] if linha else None


def opcoes(catalogo: dict) -> list[dict]:
    """Empresas que podem ser escolhidas e o que o Farejo consegue ler de cada uma."""
    fontes = catalogo["fontes"]
    com_lista = {f["rede"] for f in fontes if f["coletor"] == "unidades"}
    com_formas = {f["concorrente"] for f in fontes
                  if f["coletor"] == "catalogo" and f["grupo"] == "forma_farmaceutica"}
    com_canal = {f.get("concorrente") for f in fontes if f["coletor"] in ("feed", "sitemap", "pagina")}
    return [
        {"nome": c["nome"], "tipo": c["tipo"], "tem_lojas": c["nome"] in com_lista,
         "tem_formas": c["nome"] in com_formas, "tem_noticias": c["nome"] in com_canal}
        for c in sorted(catalogo["concorrentes"], key=lambda c: c["nome"].casefold())
        if c["tipo"] != SO_REFERENCIA
    ]


def situacao(conexao: psycopg.Connection, catalogo: dict) -> dict:
    """'definida' é falso só até a primeira escolha, mesmo que ela seja ver o setor inteiro."""
    linha = conexao.cursor(row_factory=tuple_row).execute(
        """
        SELECT m.empresa, c.id, m.escolhida_em
        FROM minha_empresa m LEFT JOIN concorrentes c ON c.nome = m.empresa
        """
    ).fetchone()
    empresa, empresa_id, quando = linha or (None, None, None)
    return {
        "definida": linha is not None, "nome": empresa, "id": empresa_id, "escolhida_em": quando,
        "opcoes": opcoes(catalogo),
    }


def gravar(conexao: psycopg.Connection, catalogo: dict, empresa: str | None) -> None:
    """A empresa precisa estar no catálogo e já ter sido copiada dele para o banco."""
    if empresa is not None and empresa not in {o["nome"] for o in opcoes(catalogo)}:
        raise EscolhaInvalida("Escolha uma das empresas da lista.")
    conexao.execute(
        """
        INSERT INTO minha_empresa (empresa) VALUES (%s)
        ON CONFLICT (id) DO UPDATE SET empresa = EXCLUDED.empresa, escolhida_em = now()
        """,
        (empresa,),
    )
