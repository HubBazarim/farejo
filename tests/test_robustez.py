"""Testa a firmeza do ranking: quanto a posição de cada cidade muda com os pesos."""

import unittest
from collections import Counter

from src import robustez, territorio

PRIMEIRO, *_, ULTIMO = territorio.PESOS


class QuadroInventado:
    """O que src/robustez.py usa de um Territorio. As cidades e as notas são inventadas."""

    def __init__(self, notas: dict[int, dict[str, float]]):
        self.notas, self.pesos = notas, territorio.PESOS
        self.cidades = {c: {"codigo": c, "nome": f"Cidade {c}", "uf": "SP", "clinicas": 50}
                        for c in notas}
        self.novas = [{**self.cidades[c], "posicao": p, "indice": 50}
                      for p, c in enumerate(robustez.ordenar(self, self.pesos), 1)]


def iguais(nota: float) -> dict[str, float]:
    return dict.fromkeys(territorio.PESOS, nota)


def doze_cidades() -> QuadroInventado:
    """Do 1º ao 9º, notas altas. A 10 e a 11 empatam, cada uma por causa de um só critério."""
    notas = {c: iguais(1 - c / 20) for c in range(1, 10)}
    notas[10] = {**iguais(0), PRIMEIRO: 0.1}
    notas[11] = {**iguais(0), ULTIMO: 0.1 * territorio.PESOS[PRIMEIRO] / territorio.PESOS[ULTIMO]}
    notas[12] = iguais(0)
    return QuadroInventado(notas)


class TestFirmeza(unittest.TestCase):
    def setUp(self):
        self.quadro = doze_cidades()
        self.cidades = {c["codigo"]: c for c in robustez.simular(self.quadro, 1000)}

    def test_cidade_que_ganha_em_tudo_nao_sai_do_lugar(self):
        primeira = self.cidades[1]
        self.assertEqual((primeira["de"], primeira["ate"]), (1, 1))
        self.assertEqual((primeira["primeiro"], primeira["leitura"]), (100, "firme"))

    def test_quem_depende_de_um_criterio_muda_de_posicao(self):
        for codigo in (10, 11):
            cidade = self.cidades[codigo]
            self.assertEqual((cidade["de"], cidade["ate"], cidade["leitura"]), (10, 11, "depende"))
        self.assertEqual(self.cidades[12]["leitura"], "fora")
        self.assertEqual(self.cidades[12]["entre_10"], 0)

    def test_partes_do_topo_somam_o_numero_de_vagas(self):
        for chave, vagas in (("primeiro", 1), ("entre_5", 5), ("entre_10", 10)):
            self.assertAlmostEqual(sum(c[chave] for c in self.cidades.values()), 100 * vagas, delta=1)

    def test_lista_curta_nao_ganha_leitura(self):
        quadro = QuadroInventado({c: iguais(c / 10) for c in range(1, 11)})
        self.assertEqual({c["leitura"] for c in robustez.simular(quadro, 50)}, {None})

    def test_mudar_uma_nota_refaz_o_sorteio(self):
        self.quadro.notas[12] = iguais(1)
        novas = {c["codigo"]: c for c in robustez.simular(self.quadro, 1000)}
        self.assertEqual((novas[12]["de"], novas[12]["ate"]), (1, 1))

    def test_faixa_deixa_as_pontas_de_fora(self):
        vezes = Counter({1: 4, 2: 90, 9: 6})
        self.assertEqual(robustez._posicao_ate(vezes, 0.05), 2)
        self.assertEqual(robustez._posicao_ate(vezes, 0.90), 2)
        self.assertEqual(robustez._posicao_ate(vezes, 0.95), 9)

    def test_sem_um_criterio_a_cidade_que_so_tem_ele_cai(self):
        sem = robustez.sem_criterio(self.quadro)[PRIMEIRO]
        self.assertEqual(sem[11], 10)
        self.assertGreater(sem[10], 10)
        self.assertEqual(sorted(sem.values()), list(range(1, 13)))

    def test_resumo_da_tela_e_da_cidade(self):
        f = robustez.firmeza(self.quadro)
        self.assertEqual((f["sorteios"], f["variacao"], f["cobertura"]), (10_000, 50, 90))
        self.assertEqual(set(f["cidades"][0]["sem"]), set(territorio.PESOS))
        self.assertEqual(robustez.da_cidade(self.quadro, 1)["posicao"], 1)
        self.assertIsNone(robustez.da_cidade(self.quadro, 999))

    def test_lista_grande_usa_menos_sorteios(self):
        self.assertEqual(robustez.quantos_sorteios(100), 10_000)
        self.assertEqual(robustez.quantos_sorteios(101), 2_000)

    def test_frase(self):
        self.assertIn("costuma ficar em 1º lugar", robustez.em_frase({"de": 1, "ate": 1}))
        self.assertIn("entre 2º e 4º lugar", robustez.em_frase({"de": 2, "ate": 4}))


if __name__ == "__main__":
    unittest.main()
