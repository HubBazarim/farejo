"""Vagas de concorrentes, registradas à mão a partir do anúncio público.

Os portais de emprego proíbem robôs ou não trazem as vagas das redes. Quem usa o Farejo abre
a busca, lê o anúncio e registra os dados. Uma vaga é um sinal, nunca a prova de uma loja nova.
"""

from datetime import date

import psycopg

from src.coletores import normalizar_texto, ocultar_cpf

# Endereços fixos de busca, abertos no navegador de quem usa o Farejo.
BUSCAS = [
    {"nome": "InfoJobs", "url": "https://www.infojobs.com.br/empregos.aspx?palabra="
                                "farmacia+de+manipulacao+veterinaria"},
    {"nome": "Gupy", "url": "https://portal.gupy.io/job-search/term=manipulacao%20veterinaria"},
    {"nome": "Catho", "url": "https://www.catho.com.br/vagas/manipulacao-veterinaria/"},
]


class VagaInvalida(Exception):
    """Dado que a pessoa pode corrigir no formulário."""


def registrar(conexao: psycopg.Connection, vaga: dict) -> dict:
    """Grava a vaga. Registrar de novo o mesmo endereço corrige o registro anterior."""
    if vaga["publicada_em"] > date.today():
        raise VagaInvalida("A data da vaga está no futuro.")
    municipio = next(
        (codigo for codigo, nome in conexao.execute(
            "SELECT codigo, nome FROM municipios WHERE uf = %s", (vaga["uf"],))
         if normalizar_texto(nome) == normalizar_texto(vaga["cidade"])),
        None,
    )
    if municipio is None:
        raise VagaInvalida("Cidade não encontrada nesse estado. Confira a grafia.")
    if vaga["empresa_id"] and not conexao.execute(
        "SELECT 1 FROM concorrentes WHERE id = %s", (vaga["empresa_id"],)
    ).fetchone():
        raise VagaInvalida("Empresa não encontrada.")
    codigo, nova = conexao.execute(
        """
        INSERT INTO vagas (empresa_id, cargo, municipio, publicada_em, url)
        VALUES (%(empresa_id)s, %(cargo)s, %(municipio)s, %(publicada_em)s, %(url)s)
        ON CONFLICT (url) DO UPDATE SET
            empresa_id = EXCLUDED.empresa_id, cargo = EXCLUDED.cargo,
            municipio = EXCLUDED.municipio, publicada_em = EXCLUDED.publicada_em
        RETURNING id, xmax = 0
        """,
        {**vaga, "cargo": ocultar_cpf(" ".join(vaga["cargo"].split())), "municipio": municipio},
    ).fetchone()
    return {"id": codigo, "nova": nova}


def listar(conexao: psycopg.Connection) -> list[dict]:
    """'temos' e 'ela_tem' ajudam a ler o sinal: vaga em cidade sem loja da rede pesa mais."""
    return conexao.execute(
        """
        SELECT v.id, v.cargo, v.publicada_em, v.url, c.nome AS empresa, m.nome AS cidade, m.uf,
               EXISTS (SELECT 1 FROM unidades u JOIN redes r ON r.nome = u.rede
                       WHERE u.municipio = v.municipio AND minha(r.nome)
                         AND u.situacao = 'aberta') AS temos,
               CASE WHEN r.mapeada_desde IS NOT NULL THEN EXISTS (
                   SELECT 1 FROM unidades u WHERE u.municipio = v.municipio AND u.rede = r.nome
                     AND u.situacao = 'aberta') END AS ela_tem
        FROM vagas v JOIN municipios m ON m.codigo = v.municipio
        LEFT JOIN concorrentes c ON c.id = v.empresa_id LEFT JOIN redes r ON r.nome = c.nome
        ORDER BY v.publicada_em DESC, v.id DESC LIMIT 200
        """
    ).fetchall()
