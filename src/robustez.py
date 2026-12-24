"""Quanto o ranking de cidades depende dos pesos escolhidos.

Os pesos do índice são uma hipótese. Aqui eles são sorteados milhares de vezes, cada um entre
metade e uma vez e meia do valor original, e o ranking é refeito a cada sorteio. Uma cidade que
continua no topo não está lá só por causa dos pesos. Isso não mede vendas nem prevê resultado.

O sorteio usa sempre a mesma semente: com os mesmos dados, o resultado é idêntico.

    docker compose exec app python -m src.robustez

Só lê o banco.
"""

import random
import sys
from collections import Counter
from functools import lru_cache
from operator import mul

import psycopg
from psycopg.rows import dict_row

from src import territorio

SORTEIOS = 10_000
VARIACAO = 0.5
SEMENTE = 2027
# O ranking do setor inteiro tem centenas de cidades: menos sorteios, para a tela não esperar.
LISTA_GRANDE = 100
SORTEIOS_LISTA_GRANDE = 2_000
# A faixa mostrada deixa de fora os 5% de sorteios de cada ponta.
SOBRA = 0.05


def ordenar(quadro: territorio.Territorio, pesos: dict[str, float]) -> list[int]:
    """Códigos das cidades, da maior para a menor nota com estes pesos."""
    pontos = {
        codigo: sum(pesos[criterio] * nota for criterio, nota in notas.items())
        for codigo, notas in quadro.notas.items()
    }
    return sorted(
        pontos, key=lambda codigo: (-pontos[codigo], -quadro.cidades[codigo]["clinicas"], codigo)
    )


@lru_cache(maxsize=4)
def _sortear(
    notas: tuple[tuple[float, ...], ...], pesos: tuple[float, ...], sorteios: int, semente: int
) -> tuple[Counter, ...]:
    """Quantas vezes cada cidade caiu em cada posição.

    As cidades chegam na ordem de desempate, que a ordenação preserva. O resultado fica na memória:
    só é refeito quando uma nota ou um peso muda.
    """
    sorte = random.Random(semente)
    vezes = tuple(Counter() for _ in notas)
    for _ in range(sorteios):
        sorteados = [peso * sorte.uniform(1 - VARIACAO, 1 + VARIACAO) for peso in pesos]
        pontos = [sum(map(mul, sorteados, linha)) for linha in notas]
        ordem = sorted(range(len(notas)), key=pontos.__getitem__, reverse=True)
        for posicao, cidade in enumerate(ordem, 1):
            vezes[cidade][posicao] += 1
    return vezes


def _posicao_ate(vezes: Counter, parte: float) -> int:
    """A melhor posição que cobre esta parte dos sorteios, contando a partir do topo."""
    falta = parte * vezes.total()
    for posicao in sorted(vezes):
        falta -= vezes[posicao]
        if falta <= 0:
            return posicao
    return max(vezes)


def _leitura(de: int, ate: int, total: int) -> str | None:
    """Firme é a faixa inteira entre as 10 primeiras. Com 10 cidades ou menos, isso não diz nada."""
    if total <= territorio.INVESTIGAR:
        return None
    if ate <= territorio.INVESTIGAR:
        return "firme"
    return "depende" if de <= territorio.INVESTIGAR else "fora"


def simular(
    quadro: territorio.Territorio, sorteios: int | None = None, semente: int = SEMENTE
) -> list[dict]:
    """A faixa de posições de cada cidade e em que parte dos sorteios (%) ela fica no topo."""
    codigos = sorted(quadro.notas, key=lambda codigo: (-quadro.cidades[codigo]["clinicas"], codigo))
    sorteios = sorteios or quantos_sorteios(len(codigos))
    vezes = dict(zip(codigos, _sortear(
        tuple(tuple(quadro.notas[codigo][c] for c in quadro.pesos) for codigo in codigos),
        tuple(quadro.pesos.values()), sorteios, semente), strict=True))

    def descrever(cidade: dict) -> dict:
        dela = vezes[cidade["codigo"]]

        def entre(ultima: int) -> float:
            return round(100 * sum(dela[p] for p in range(1, ultima + 1)) / sorteios, 1)

        de, ate = _posicao_ate(dela, SOBRA), _posicao_ate(dela, 1 - SOBRA)
        return {
            **{campo: cidade[campo] for campo in ("codigo", "nome", "uf", "posicao", "indice")},
            "de": de, "ate": ate, "leitura": _leitura(de, ate, len(codigos)),
            "primeiro": entre(1), "entre_5": entre(5), "entre_10": entre(territorio.INVESTIGAR),
        }

    return [descrever(cidade) for cidade in quadro.novas]


def quantos_sorteios(cidades: int) -> int:
    return SORTEIOS if cidades <= LISTA_GRANDE else SORTEIOS_LISTA_GRANDE


def sem_criterio(quadro: territorio.Territorio) -> dict[str, dict[int, int]]:
    """A posição de cada cidade quando um dos critérios é ignorado."""
    return {
        criterio: {codigo: posicao for posicao, codigo in
                   enumerate(ordenar(quadro, {**quadro.pesos, criterio: 0}), 1)}
        for criterio in quadro.pesos
    }


def firmeza(quadro: territorio.Territorio) -> dict:
    """O que a tela mostra: cada cidade com a sua faixa e a posição sem cada critério."""
    ignorando = sem_criterio(quadro)
    return {
        "sorteios": quantos_sorteios(len(quadro.novas)),
        "variacao": round(100 * VARIACAO),
        "cobertura": round(100 * (1 - 2 * SOBRA)),
        "topo": territorio.INVESTIGAR,
        "criterios": {c: territorio.CRITERIOS[c] for c in quadro.pesos},
        "cidades": [
            {**cidade, "sem": {c: posicoes[cidade["codigo"]] for c, posicoes in ignorando.items()}}
            for cidade in simular(quadro)
        ],
    }


def da_cidade(quadro: territorio.Territorio, codigo: int) -> dict | None:
    """A faixa de uma cidade, ou None quando ela não está no ranking."""
    if codigo not in quadro.notas:
        return None
    return next(cidade for cidade in simular(quadro) if cidade["codigo"] == codigo)


def em_frase(cidade: dict) -> str:
    faixa = (f"costuma ficar em {cidade['de']}º" if cidade["de"] == cidade["ate"]
             else f"costuma ficar entre {cidade['de']}º e {cidade['ate']}º")
    return f"Se os pesos mudarem, {faixa} lugar."


def principal() -> int:
    with psycopg.connect(row_factory=dict_row) as conexao:
        conexao.read_only = True
        quadro = territorio.carregar(conexao)
    if not quadro.novas:
        print("Ainda não há cidades no ranking. Faça uma coleta primeiro.")
        return 1
    print(f"{quantos_sorteios(len(quadro.novas))} sorteios de pesos, de {1 - VARIACAO:.0%} a {1 + VARIACAO:.0%} do original\n")
    print(f"{'Cidade':32}{'Posição':>8}{'Índice':>8}{'Faixa':>10}{'Em 1º':>9}{'Entre 5':>9}{'Entre 10':>10}")
    for c in simular(quadro):
        if c["entre_10"]:
            print(f"{c['nome'] + ' (' + c['uf'] + ')':32}{c['posicao']:>8}{c['indice']:>8}"
                  f"{str(c['de']) + ' a ' + str(c['ate']):>10}"
                  f"{c['primeiro']:>8}%{c['entre_5']:>8}%{c['entre_10']:>9}%")
    print("\nAs cinco primeiras sem um dos critérios:")
    for criterio, posicoes in sem_criterio(quadro).items():
        nomes = [quadro.cidades[codigo]["nome"] for codigo in list(posicoes)[:5]]
        print(f"  {territorio.CRITERIOS[criterio]}: {', '.join(nomes)}")
    print("\nOs pesos são hipóteses. Estar no topo indica onde investigar, não onde abrir.")
    return 0


if __name__ == "__main__":
    sys.exit(principal())
