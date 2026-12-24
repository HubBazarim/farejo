"""Índice territorial: onde investigar novas unidades e onde a rede cobre pouco.

O banco entrega os números de cada cidade; as notas são calculadas aqui, uma a uma, para que
a composição possa ser mostrada e conferida. A regra está em docs/metodologia.md.
"""

import math
from bisect import bisect_left
from statistics import median

import psycopg

from src import minha_empresa

# Pesos do índice, que somam 100. São uma hipótese: a ordem segue o quanto cada critério
# diferencia as cidades onde as redes já abriram lojas, e não vendas ou lucro.
PESOS = {
    "clinicas": 40, "renda": 20, "concorrencia": 15, "crescimento": 10, "distancia": 10,
    "densidade": 5,
}
CRITERIOS = {
    "clinicas": "Clínicas veterinárias",
    "renda": "Renda por pessoa",
    "concorrencia": "Espaço entre concorrentes",
    "crescimento": "Crescimento das clínicas",
    "distancia": "Distância da unidade própria mais próxima",
    "densidade": "Clínicas por 10 mil habitantes",
}
# Uma farmácia humana que também pode atender animais disputa só parte do mercado.
PESO_MISTA = 0.25
# Metade das cidades com unidade própria tem outra a menos de 44 km: daí em diante, não há
# sinal de que uma loja atrapalhe a outra.
DISTANCIA_PLENA_KM = 50
# Clínicas por unidade própria, em relação à mediana da rede.
COBERTURA_BAIXA = 1.5
INVESTIGAR = 10

_CIDADES = """
    WITH presenca AS (
        SELECT u.municipio,
               count(*) FILTER (WHERE minha(r.nome) AND u.situacao = 'aberta') AS proprias,
               count(*) FILTER (WHERE minha(r.nome) AND u.situacao = 'anunciada') AS proprias_em_breve,
               count(*) FILTER (WHERE NOT minha(r.nome) AND u.situacao = 'aberta') AS rivais,
               count(*) FILTER (WHERE NOT minha(r.nome) AND u.situacao = 'anunciada') AS anunciadas,
               count(*) FILTER (WHERE u.situacao = 'aberta') AS lojas_mapeadas,
               string_agg(DISTINCT u.rede || CASE WHEN u.situacao = 'anunciada'
                                                  THEN ' (em breve)' ELSE '' END, ', ')
                   FILTER (WHERE NOT minha(r.nome)) AS redes_rivais
        FROM unidades u JOIN redes r ON r.nome = u.rede
        WHERE u.situacao <> 'removida' AND u.municipio IS NOT NULL
        GROUP BY u.municipio
    ), registros AS (
        SELECT e.municipio,
               count(*) FILTER (WHERE e.tipo = 'rede' AND r.mapeada_desde IS NOT NULL)
                   AS com_marca_mapeada,
               count(*) FILTER (WHERE e.tipo = 'rede' AND r.mapeada_desde IS NULL
                                  AND NOT minha(c.nome)) AS outras_redes,
               -- Da empresa escolhida, quando ela não publica a lista de lojas.
               count(*) FILTER (WHERE r.mapeada_desde IS NULL AND minha(c.nome))
                   AS registros_proprios,
               string_agg(DISTINCT c.nome, ', ')
                   FILTER (WHERE e.tipo = 'rede' AND r.mapeada_desde IS NULL
                             AND NOT minha(c.nome)) AS nomes_outras,
               count(*) FILTER (WHERE e.tipo = 'veterinaria') AS veterinarias,
               count(*) FILTER (WHERE e.tipo = 'mista') AS mistas
        FROM estabelecimentos e
        LEFT JOIN concorrentes c ON c.id = e.empresa_id
        LEFT JOIN redes r ON r.nome = c.nome
        -- CNPJ baixado, inapto ou suspenso não concorre, mesmo com registro ativo no MAPA.
        WHERE e.situacao = 'ativo' AND e.municipio IS NOT NULL
          AND coalesce(e.situacao_cadastral, 'ativa') = 'ativa'
        GROUP BY e.municipio
    )
    SELECT m.codigo, m.nome, m.uf, m.regiao_imediata, m.populacao, m.clinicas, m.clinicas_antes,
           m.renda_por_pessoa, m.crescimento_populacao::float AS crescimento_populacao,
           m.latitude::float AS latitude, m.longitude::float AS longitude,
           round(m.pib_mil_reais * 1000.0 / nullif(m.populacao, 0))::int AS pib_por_pessoa,
           coalesce(p.proprias, 0) AS proprias,
           coalesce(p.proprias_em_breve, 0) AS proprias_em_breve,
           coalesce(p.rivais, 0) AS rivais, coalesce(p.anunciadas, 0) AS anunciadas,
           nullif(concat_ws(', ', p.redes_rivais, g.nomes_outras), '') AS redes_rivais,
           coalesce(g.outras_redes, 0) AS outras_redes,
           coalesce(g.registros_proprios, 0) AS registros_proprios,
           -- Loja de rede sem registro com o nome da marca costuma estar registrada com outro
           -- nome, e apareceria aqui como independente. Por isso é descontada.
           greatest(coalesce(g.veterinarias, 0) - greatest(coalesce(p.lojas_mapeadas, 0)
               - coalesce(g.com_marca_mapeada, 0), 0), 0) AS independentes,
           coalesce(g.mistas, 0) AS mistas
    FROM municipios m
    LEFT JOIN presenca p ON p.municipio = m.codigo
    LEFT JOIN registros g ON g.municipio = m.codigo
    ORDER BY m.codigo
"""


def distancia_km(a: dict, b: dict) -> float | None:
    """Linha reta entre os centros dos dois municípios."""
    if None in (a["latitude"], a["longitude"], b["latitude"], b["longitude"]):
        return None
    lat_a, lon_a, lat_b, lon_b = map(
        math.radians, (a["latitude"], a["longitude"], b["latitude"], b["longitude"])
    )
    h = (math.sin((lat_b - lat_a) / 2) ** 2
         + math.cos(lat_a) * math.cos(lat_b) * math.sin((lon_b - lon_a) / 2) ** 2)
    return 12_742 * math.asin(math.sqrt(h))


def posicoes(valores: list[float | None]) -> list[float]:
    """Nota de 0 a 1: a fração das outras cidades que fica abaixo. Sem dado, 0,5."""
    ordenados = sorted(v for v in valores if v is not None)
    if len(ordenados) < 2:
        return [0.5] * len(valores)
    return [
        0.5 if v is None else bisect_left(ordenados, v) / (len(ordenados) - 1) for v in valores
    ]


class Territorio:
    """Retrato de todas as cidades, com o ranking das que não têm unidade própria.

    Sem lojas próprias conhecidas, o ranking é neutro: o porte mínimo e a distância saem da conta,
    porque os dois dependem delas, e 'aviso' diz isso a quem lê.
    """

    def __init__(self, cidades: list[dict], empresa: str | None = None):
        self.empresa = empresa
        self.cidades = {c["codigo"]: c for c in cidades}
        self.proprias = [c for c in cidades if c["proprias"] or c["proprias_em_breve"]]
        self.neutro = not self.proprias
        # Os outros pesos crescem na mesma proporção, para o índice continuar de 0 a 100.
        self.pesos = {
            criterio: peso * 100 / (100 - PESOS["distancia"])
            for criterio, peso in PESOS.items() if criterio != "distancia"
        } if self.neutro else dict(PESOS)
        for c in cidades:
            c["crescimento"] = (
                round((c["clinicas"] - c["clinicas_antes"]) * 100 / c["clinicas_antes"])
                if c["clinicas"] is not None and (c["clinicas_antes"] or 0) >= 5 else None
            )
            c["densidade"] = (
                round(c["clinicas"] * 10_000 / c["populacao"], 2)
                if c["clinicas"] is not None and c["populacao"] else None
            )
            c["concorrentes"] = (
                c["rivais"] + c["anunciadas"] + c["outras_redes"] + c["independentes"]
            )
        self.minimo = self._porte_minimo()
        self.notas: dict[int, dict[str, float]] = {}
        self.novas = self._ranquear()
        self.adensar = self._adensar()

    def _porte_minimo(self) -> int:
        """Três em cada quatro cidades com unidade própria aberta têm este porte ou mais."""
        portes = sorted(c["clinicas"] for c in self.proprias if c["proprias"] and c["clinicas"])
        return portes[math.ceil(len(portes) / 4) - 1] if portes else 1

    @property
    def aviso(self) -> str | None:
        """O que falta ao ranking neutro. Nada, quando as lojas próprias são conhecidas."""
        if not self.neutro:
            return None
        sem_criterios = ("Por isso, ele não usa o porte mínimo nem a distância da loja própria mais "
                         "próxima.")
        if self.empresa is None:
            return ("Nenhuma empresa escolhida: o ranking é do setor inteiro, inclusive de cidades "
                    f"onde já há redes. {sem_criterios}")
        texto = (f"Ranking incompleto: o Farejo não conhece as lojas da {self.empresa}, porque não "
                 f"há lista pública que ele consiga ler ou ela ainda não foi coletada. {sem_criterios} "
                 "Ele pode indicar uma cidade em que a empresa já está.")
        com_registro = sum(bool(c["registros_proprios"]) for c in self.cidades.values())
        if com_registro:
            texto += (" Ficaram de fora as cidades em que o MAPA tem registro com o nome da marca: "
                      f"{com_registro}.")
        return texto

    def pesos_mostrados(self) -> dict[str, float]:
        return {criterio: round(peso, 1) for criterio, peso in self.pesos.items()}

    def mais_proxima(self, cidade: dict) -> tuple[float | None, dict | None]:
        """Unidade própria mais próxima, aberta ou em breve, fora da própria cidade."""
        distancias = [
            (km, outra["codigo"]) for outra in self.proprias
            if outra is not cidade and (km := distancia_km(cidade, outra)) is not None
        ]
        if not distancias:
            return None, None
        km, codigo = min(distancias)
        return km, self.cidades[codigo]

    def _ranquear(self) -> list[dict]:
        candidatas = [
            c for c in self.cidades.values()
            if not c["proprias"] and not c["proprias_em_breve"] and not c["registros_proprios"]
            and (c["clinicas"] or 0) >= max(self.minimo, 1)
        ]
        if not candidatas:
            return []
        portes = [math.log(c["clinicas"]) for c in candidatas]
        menor, faixa = min(portes), max(portes) - min(portes)
        notas = {
            # Escala logarítmica: de 100 para 200 clínicas vale o mesmo que de 50 para 100.
            "clinicas": [(p - menor) / faixa if faixa else 1.0 for p in portes],
            "renda": posicoes([c["renda_por_pessoa"] for c in candidatas]),
            "crescimento": posicoes([c["crescimento"] for c in candidatas]),
            "densidade": posicoes([c["densidade"] for c in candidatas]),
            "concorrencia": [
                1 / (1 + c["concorrentes"] + PESO_MISTA * c["mistas"]) for c in candidatas
            ],
            "distancia": [],
        }
        for c in candidatas:
            km, vizinha = self.mais_proxima(c)
            c["distancia_km"] = None if km is None else round(km)
            c["mais_proxima"] = vizinha and f"{vizinha['nome']} ({vizinha['uf']})"
            notas["distancia"].append(0.5 if km is None else min(km / DISTANCIA_PLENA_KM, 1.0))
        # Sem peso e sem arredondar: é com elas que src/robustez.py testa outros pesos.
        self.notas = {
            c["codigo"]: {criterio: notas[criterio][posicao] for criterio in self.pesos}
            for posicao, c in enumerate(candidatas)
        }
        exatas = {}
        for posicao, c in enumerate(candidatas):
            c["composicao"] = {
                criterio: round(peso * notas[criterio][posicao], 1)
                for criterio, peso in self.pesos.items()
            }
            exatas[c["codigo"]] = sum(
                peso * notas[criterio][posicao] for criterio, peso in self.pesos.items()
            )
            c["indice"] = round(exatas[c["codigo"]])
        # A tela mostra a nota arredondada, mas a ordem segue a nota exata.
        candidatas.sort(key=lambda c: (-exatas[c["codigo"]], -c["clinicas"], c["codigo"]))
        for posicao, c in enumerate(candidatas, 1):
            c["posicao"] = posicao
        return candidatas

    def _adensar(self) -> list[dict]:
        abertas = [c for c in self.proprias if c["proprias"] and c["clinicas"]]
        for c in abertas:
            c["clinicas_por_unidade"] = c["clinicas"] // c["proprias"]
        tipica = median(c["clinicas"] / c["proprias"] for c in abertas) if abertas else None
        for c in abertas:
            c["cobertura_relativa"] = round(c["clinicas"] / c["proprias"] / tipica, 1)
        self.clinicas_por_unidade_tipica = tipica and round(tipica)
        return sorted(abertas, key=lambda c: (-c["clinicas_por_unidade"], c["codigo"]))

    def sinais(self, cidade: dict) -> list[str]:
        """Rótulos exploratórios. Indicam onde olhar, não o que decidir."""
        achados = []
        if cidade.get("posicao"):
            # No ranking neutro, não se sabe onde a empresa já está.
            if not self.neutro:
                achados.append("sem_presenca")
            if cidade["posicao"] <= INVESTIGAR:
                achados.append("investigar")
        if cidade.get("cobertura_relativa", 0) >= COBERTURA_BAIXA:
            achados.append("baixa_cobertura")
        proprias = cidade["proprias"] + cidade["proprias_em_breve"]
        if cidade["concorrentes"] >= max(2, 2 * proprias):
            achados.append("concorrencia_elevada")
        return achados

    def resumo(self, cidade: dict) -> dict:
        """O que as listas mostram, sem os dados de apoio."""
        fora = {"latitude", "longitude", "clinicas_antes"}
        return {k: v for k, v in cidade.items() if k not in fora} | {
            "sinais": self.sinais(cidade)}

    def estados(self) -> list[dict]:
        somas: dict[str, dict] = {}
        campos = ("clinicas", "proprias", "proprias_em_breve", "rivais", "anunciadas",
                  "outras_redes", "independentes", "mistas")
        for c in self.cidades.values():
            soma = somas.setdefault(c["uf"], {"uf": c["uf"], **dict.fromkeys(campos, 0)})
            for campo in campos:
                soma[campo] += c[campo] or 0
        return sorted(somas.values(), key=lambda e: e["uf"])


def carregar(conexao: psycopg.Connection) -> Territorio:
    """'conexao' usa dict_row."""
    return Territorio(conexao.execute(_CIDADES).fetchall(), minha_empresa.nome(conexao))
