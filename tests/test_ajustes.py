"""Patentes sem ração, avisos do MAPA sem presumir rede, notícia repetida e novidades do exterior.

    docker compose run --rm testes python -m unittest tests.test_ajustes

Não acessa a internet. Empresas, farmácias e notícias são inventadas.
"""

import io
import unittest
import zipfile
from datetime import UTC, date, datetime, timedelta

import psycopg

from src import coleta, coletores, estabelecimentos, ligacoes
from src.coletores import ErroColeta, Item
from tests.apoio import ComDados, apagar_banco, criar_banco
from tests.test_fontes import arquivo_mapa, registro

BANCO = "farejo_teste_ajustes"
CATALOGO = {"idade_maxima_dias": 365, "concorrentes": [
    {"nome": "Rede A", "termos": ["rede a"]}, {"nome": "Rede B", "termos": ["rede b"]}]}
FONTE_MAPA = {"nome": "MAPA", "url": "https://mapa.test", "avisos": [], "empresas": CATALOGO["concorrentes"]}
RACAO = "Descartada pelo Farejo: patente de ração ou de alimento, e não de medicamento."
PATENTES = [  # (título, classes, é ração?)
    ("Uso de triglicerídeos e composição oral para um animal", ["A23K 20/158", "A61P 3/04"], True),
    ("Composição, métodos para alimentar felinos", ["A61K 36/258", "A23K 50/40"], True),
    ("Enzima, aditivo de ração animal e uso para suínos", ["A61K 38/47", "C12N 9/24"], True),
    ("Medicamento veterinário misturado à ração", ["A61K 9/00", "A23K 20/10"], False),
    ("Composição ectoparasiticida para animais", ["A23K 20/10", "A61P 33/14"], False),
    ("Composição mastigável para cães", ["A61K 9/68", "A23K 40/00"], False),
    ("Spray para saúde oral dos cães", ["A61K 8/92"], False),
]


def setUpModule():
    setUpModule.ambiente = criar_banco(BANCO)


def tearDownModule():
    apagar_banco(BANCO, setUpModule.ambiente)


class TestPatentes(ComDados):
    def test_racao_sai_e_medicamento_fica(self):
        for titulo, classes, esperado in PATENTES:
            with self.subTest(titulo):
                self.assertIs(coletores.e_de_racao(titulo, classes), esperado)

    def test_as_ja_guardadas_sao_descartadas_pela_mesma_regra_sem_apagar(self):
        for titulo, classes, _ in PATENTES:
            evento = self.evento(titulo)
            self.conexao.execute("INSERT INTO processos_inpi (evento_id, tipo, numero, nome, classes)"
                                 " VALUES (%s, 'patente', 'BR 1', %s, %s)", (evento, titulo, classes))
        conferida = self.evento("Ração conferida por alguém", validacao="confirmado")
        self.conexao.execute("INSERT INTO processos_inpi (evento_id, tipo, numero, nome, classes) VALUES"
                             " (%s, 'patente', 'BR 2', 'Ração para cães', '{A23K 1/00}')", (conferida,))
        self.conexao.execute(
            (coleta.PASTA_MIGRACOES / "014_patentes_de_racao.sql").read_text(encoding="utf-8"))
        guardadas = {e["titulo"]: (e["validacao"], e["validacao_nota"]) for e in self.conexao.execute(
            "SELECT titulo, validacao, validacao_nota FROM eventos").fetchall()}
        self.assertEqual(guardadas.pop("Ração conferida por alguém"), ("confirmado", None))
        self.assertEqual(guardadas, {titulo: ("descartado", RACAO) if racao else ("nao_verificado", None)
                                     for titulo, _, racao in PATENTES})


class TestXmlMalicioso(unittest.TestCase):
    """A leitura usa a biblioteca padrão do Python; estes são os dois ataques conhecidos contra ela."""

    def test_arquivo_que_se_multiplica_ou_pede_outro_arquivo_e_recusado(self):
        entidades = "".join(f'<!ENTITY a{n} "{f"&a{n - 1};" * 10}">' for n in range(1, 12))
        for nome, xml in {
            "se multiplica": f'<!DOCTYPE r [<!ENTITY a0 "ha">{entidades}]><revista>&a11;</revista>',
            "pede arquivo": '<!DOCTYPE r [<!ENTITY x SYSTEM "file:///etc/passwd">]><revista>&x;</revista>',
        }.items():
            pacote = io.BytesIO()
            with zipfile.ZipFile(pacote, "w") as arquivo:
                arquivo.writestr("revista.xml", xml)
            for ler in (lambda dados: coletores.ler_patentes(dados, "https://i.test", date.today()),
                        lambda dados: coletores.ler_marcas(dados, "https://i.test", [])):
                with self.subTest(nome), self.assertRaises(ErroColeta):
                    ler(pacote.getvalue())


class TestAvisosDoMapa(ComDados):
    """A Rede B tem loja em São José (SC), e não em Sede (SP)."""

    def avisos(self, *linhas):
        with psycopg.connect(autocommit=True) as conexao:
            conexao.execute("TRUNCATE estabelecimentos")
            estabelecimentos.gravar_registros(conexao, FONTE_MAPA, estabelecimentos.ler_registros(
                arquivo_mapa(registro("SP0", "Vida Farmácia Ltda", cidade="Sede"))))
            itens = estabelecimentos.gravar_registros(conexao, FONTE_MAPA, estabelecimentos.ler_registros(
                arquivo_mapa(registro("SP0", "Vida Farmácia Ltda", cidade="Sede"), *linhas)))
            for item in itens:
                self.evento(item.titulo, conteudo=item.conteudo)
            ligacoes.atualizar(conexao, CATALOGO)
        ligadas = self.conexao.execute(
            "SELECT DISTINCT c.nome FROM evento_empresas l JOIN concorrentes c ON c.id = l.empresa_id").fetchall()
        return itens, [x["nome"] for x in ligadas]

    def test_nome_parecido_em_outra_cidade_nao_vira_loja_da_rede(self):
        [aviso], ligadas = self.avisos(registro("SP1", "Rede B Farmácia Ltda", cidade="Sede"))
        self.assertIn("não prova que a farmácia é dela", aviso.conteudo)
        self.assertEqual(ligadas, [])

    def test_com_loja_da_rede_na_cidade_o_aviso_e_ligado_a_ela(self):
        [aviso], ligadas = self.avisos(registro("SC1", "Rede B Farmácia Ltda", cidade="São José", uf="SC"))
        self.assertIn("ela lista loja nesta cidade", aviso.conteudo)
        self.assertEqual(ligadas, ["Rede B"])

    def test_farmacia_sem_nome_de_rede_nao_fala_de_rede(self):
        [aviso], ligadas = self.avisos(registro("SP2", "Bem Farmácia Ltda", cidade="Sede"))
        self.assertNotIn("rede", aviso.conteudo.lower())
        self.assertEqual(ligadas, [])

    def test_aviso_com_muitos_registros_nao_e_ligado_a_ninguem(self):
        [aviso], ligadas = self.avisos(*(
            registro(f"SP{n}", "Rede B Farmácia Ltda", cidade="Sede") for n in range(1, 20)))
        self.assertIn("19 registros", aviso.titulo)
        self.assertEqual(ligadas, [])


class TestNoticiaRepetida(ComDados):
    def gravar(self, titulo, url, dias=1, texto="texto", **campos):
        quando = datetime.now(UTC) - timedelta(days=dias)
        with psycopg.connect(autocommit=True) as conexao:
            return coleta.gravar_evento(conexao, Item(titulo, url, texto, quando, **campos),
                                        {"categoria": "mercado"}, 2, None, CATALOGO, [])

    def test_mesmo_site_mesmo_titulo_aparece_uma_vez(self):
        self.assertEqual(self.gravar("Varejo pet cresce", "https://n.test/varejo"), coleta.NOVO)
        for url, titulo in (("https://n.test/varejo-2", "Varejo pet cresce"),
                            ("https://www.n.test/outra", "VAREJO PET CRESCE!")):
            with self.subTest(url):
                self.assertEqual(self.gravar(titulo, url, 2, "texto revisto"), coleta.REPETIDO)

    def test_o_que_so_se_parece_continua_entrando(self):
        self.gravar("Varejo pet cresce", "https://n.test/varejo")
        for nome, dados in {
            "outro site": ("Varejo pet cresce", "https://outro.test/varejo"),
            "outro título": ("Varejo pet cresce de novo", "https://n.test/varejo-3"),
            "meses depois": ("Varejo pet cresce", "https://n.test/varejo-4", 90),
        }.items():
            with self.subTest(nome):
                self.assertEqual(self.gravar(*dados), coleta.NOVO)
        self.assertEqual(self.gravar("Varejo pet cresce", "https://n.test/x", chave="outra mudança"),
                         coleta.NOVO)


class TestNovidadesDoExterior(ComDados):
    def test_mostra_o_que_entrou_e_saiu_depois_da_primeira_leitura(self):
        self.conexao.execute("""
            INSERT INTO concorrentes (nome, tipo) VALUES ('Fora Inc', 'referencia_global');
            INSERT INTO produtos (empresa_id, grupo, chave, nome, url, situacao, primeira_vista, ultima_vista)
            VALUES (3, 'substancia', 'a', 'Antiga', 'https://f.test/a', 'no_site', CURRENT_DATE - 9, CURRENT_DATE),
                   (3, 'substancia', 'n', 'Nova', 'https://f.test/n', 'no_site', CURRENT_DATE, CURRENT_DATE),
                   (3, 'substancia', 's', 'Saiu', 'https://f.test/s', 'removido', CURRENT_DATE - 9,
                    CURRENT_DATE - 2),
                   (2, 'produto', 'b', 'Do Brasil', 'https://b.test/b', 'no_site', CURRENT_DATE, CURRENT_DATE);
        """)
        [novidades] = self.obter("/api/internacional")["novidades"]
        self.assertEqual((novidades["empresa"], novidades["itens"]), ("Fora Inc", 2))
        self.assertEqual([i["nome"] for i in novidades["entraram"]], ["Nova"])
        self.assertEqual([i["nome"] for i in novidades["sairam"]], ["Saiu"])


if __name__ == "__main__":
    unittest.main()
