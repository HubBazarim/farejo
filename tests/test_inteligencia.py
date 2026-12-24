"""Testa índice territorial, temas, normas, evidências, relevância e battlecards, sem internet.

Os valores esperados do índice foram calculados à mão, a partir de docs/metodologia.md.
"""

import json
import os
import unittest
from datetime import UTC, date, datetime, timedelta
from unittest.mock import patch

import psycopg
from psycopg.rows import dict_row

from src import (
    analise,
    battlecard,
    classificacao,
    coleta,
    coletores,
    consultas,
    expansao,
    inteligencia,
    ligacoes,
    portfolio,
    territorio,
)
from src.coletores import ErroColeta
from tests.test_ciclo import ESQUEMA

BANCO_TESTE = "farejo_teste_inteligencia"
HOJE = date.today()
CATALOGO = {
    "idade_maxima_dias": 365,
    "concorrentes": [
        {"nome": "Rede A", "tipo": "franquia", "termos": ["rede a"]},
        {"nome": "Rede B", "tipo": "franquia", "termos": ["rede b"]},
    ],
    "temas": [
        {"nome": "Manipulação", "area": "estrategia", "peso": 2, "termos": ["manipulação"]},
        {"nome": "Dermatologia", "area": "pd", "peso": 1, "termos": ["dermatite"]},
        {"nome": "Custos", "area": "suprimentos", "peso": 1, "termos": ["dólar"],
         "consequencia": "mexe em custo ou abastecimento"},
        {"nome": "Mercado", "area": "estrategia", "peso": 0, "termos": ["faturamento"]},
    ],
}


def setUpModule():
    global ambiente
    with psycopg.connect(autocommit=True) as conexao:
        conexao.execute(f"DROP DATABASE IF EXISTS {BANCO_TESTE} WITH (FORCE)")
        conexao.execute(f"CREATE DATABASE {BANCO_TESTE}")
    ambiente = patch.dict(os.environ, {"PGDATABASE": BANCO_TESTE})
    ambiente.start()
    with psycopg.connect(autocommit=True) as conexao:
        conexao.execute(ESQUEMA.read_text(encoding="utf-8"))
    coleta.evoluir_banco()


def tearDownModule():
    ambiente.stop()
    with psycopg.connect(autocommit=True) as conexao:
        conexao.execute(f"DROP DATABASE IF EXISTS {BANCO_TESTE} WITH (FORCE)")


def cidade(codigo, clinicas, **campos):
    return {
        "codigo": codigo, "nome": f"C{codigo}", "uf": "SP", "clinicas": clinicas,
        "clinicas_antes": None, "populacao": None, "renda_por_pessoa": None, "latitude": 0.0,
        "longitude": 0.0, "proprias": 0, "proprias_em_breve": 0, "rivais": 0, "anunciadas": 0,
        "outras_redes": 0, "registros_proprios": 0, "independentes": 0, "mistas": 0, **campos,
    }


class TestIndice(unittest.TestCase):
    def test_composicao_bate_com_a_conta_feita_a_mao(self):
        quadro = territorio.Territorio([
            cidade(1, 100, proprias=1),
            # Maior porte, renda e crescimento; sem rivais; a 111 km (1 grau de longitude).
            cidade(2, 400, clinicas_antes=200, renda_por_pessoa=3000, populacao=1_000_000,
                   longitude=1.0),
            # 1 rival e 4 mistas: 15 / (1 + 1 + 4 x 0,25) = 5. A 25 km: metade dos 10 pontos.
            cidade(3, 100, clinicas_antes=100, renda_por_pessoa=1000, populacao=200_000,
                   latitude=0.22483, rivais=1, mistas=4),
            cidade(4, 99), cidade(5, None),
        ])
        self.assertEqual(quadro.minimo, 100)
        self.assertEqual([c["codigo"] for c in quadro.novas], [2, 3])
        melhor, pior = quadro.novas
        self.assertEqual(melhor["composicao"], {
            "clinicas": 40, "renda": 20, "concorrencia": 15, "crescimento": 10, "distancia": 10,
            "densidade": 0})
        self.assertEqual(pior["composicao"], {
            "clinicas": 0, "renda": 0, "concorrencia": 5, "crescimento": 0, "distancia": 5,
            "densidade": 5})
        self.assertEqual((melhor["indice"], pior["indice"]), (95, 15))
        self.assertEqual((melhor["distancia_km"], pior["distancia_km"]), (111, 25))
        self.assertEqual(sum(territorio.PESOS.values()), 100)

    def test_empate_na_nota_arredondada_segue_a_nota_exata(self):
        # A 12 km e a 13 km: 2,4 e 2,6 pontos de distância. Na tela, as duas têm o mesmo índice.
        quadro = territorio.Territorio([
            cidade(1, 100, proprias=1), cidade(2, 100, longitude=0.1079),
            cidade(3, 100, longitude=0.1169)])
        self.assertEqual(len({c["indice"] for c in quadro.novas}), 1)
        self.assertEqual([c["codigo"] for c in quadro.novas], [3, 2])
        self.assertEqual([c["posicao"] for c in quadro.novas], [1, 2])

    def test_dado_ausente_vale_meio_e_nao_zero(self):
        self.assertEqual(territorio.posicoes([10, None, 30, 20]), [0.0, 0.5, 1.0, 0.5])
        self.assertEqual(territorio.posicoes([7, 7, 9]), [0.0, 0.0, 1.0])
        self.assertEqual(territorio.posicoes([None, 5]), [0.5, 0.5])
        quadro = territorio.Territorio([cidade(1, 50, proprias=1), cidade(2, 60, latitude=None)])
        self.assertIsNone(quadro.novas[0]["distancia_km"])
        self.assertEqual(quadro.novas[0]["composicao"]["distancia"], 5)

    def test_sinais_de_cobertura_e_concorrencia(self):
        quadro = territorio.Territorio([
            cidade(1, 100, proprias=1), cidade(2, 100, proprias=1),
            cidade(3, 300, proprias=1, rivais=2), cidade(4, 200, independentes=1),
        ])
        self.assertEqual(quadro.clinicas_por_unidade_tipica, 100)
        self.assertEqual(quadro.sinais(quadro.cidades[3]),
                         ["baixa_cobertura", "concorrencia_elevada"])
        self.assertEqual(quadro.sinais(quadro.cidades[4]), ["sem_presenca", "investigar"])
        self.assertEqual(quadro.sinais(quadro.cidades[1]), [])

    def test_sem_nenhum_dado_nao_quebra(self):
        quadro = territorio.Territorio([])
        self.assertEqual((quadro.novas, quadro.adensar, quadro.estados()), ([], [], []))

    def test_leitura_do_mapa_do_ibge(self):
        quadrado = [[[-48, -22], [-46, -22], [-46, -20], [-48, -20], [-48, -22]]]
        ilha = [[[0, 0], [0.1, 0], [0.1, 0.1], [0, 0.1], [0, 0]]]
        mapa = {"features": [
            {"properties": {"codarea": "1"}, "geometry": {"type": "Polygon", "coordinates": quadrado}},
            # Município com ilhas: vale o trecho maior.
            {"properties": {"codarea": "2"},
             "geometry": {"type": "MultiPolygon", "coordinates": [ilha, quadrado]}},
        ]}
        self.assertEqual(expansao.ler_centros(json.dumps(mapa).encode()),
                         {1: (-21.0, -47.0), 2: (-21.0, -47.0)})
        with self.assertRaises(ErroColeta):
            expansao.ler_centros(b'{"erro": 1}')
        serie = [{"resultados": [{"series": [
            {"localidade": {"id": "1"}, "serie": {"2022": "-1.05"}},
            {"localidade": {"id": "2"}, "serie": {"2022": "..."}}]}]}]
        self.assertEqual(expansao.ler_serie(json.dumps(serie).encode(), expansao._decimal),
                         {1: {"2022": -1.05}, 2: {"2022": None}})


class TestRegras(unittest.TestCase):
    def fatos(self, **campos):
        return {"movimento": False, "empresa": None, "temas": [], "origem": "imprensa",
                "natureza": None, "prazo_aberto": False, "cidade_propria": False,
                "revogado": False, **campos}

    def test_temas_no_titulo_e_no_texto(self):
        temas = classificacao.preparar_temas(CATALOGO)
        achar = lambda titulo, texto="": classificacao.achar_temas(titulo, texto, temas)  # noqa: E731
        self.assertEqual(achar("Regras de MANIPULACAO"), {"Manipulação": "titulo"})
        self.assertEqual(achar("Notícia", "caso de dermatite"), {"Dermatologia": "texto"})
        # Em texto longo, uma menção solta não define o assunto.
        longo = "palavra " * 200
        self.assertEqual(achar("Notícia", longo + "dermatite"), {})
        self.assertEqual(achar("Notícia", longo + "dermatite e dermatite"),
                         {"Dermatologia": "texto"})

    def test_nota_de_relevancia(self):
        central, relacionado, custo, mercado = CATALOGO["temas"]
        nota = lambda **c: classificacao.dar_nota(self.fatos(**c))[0]  # noqa: E731
        self.assertEqual(nota(), 1)
        self.assertEqual(nota(temas=[(mercado, "titulo")]), 1)
        self.assertEqual(nota(temas=[(relacionado, "titulo")]), 2)
        self.assertEqual(nota(temas=[(relacionado, "texto")]), 1)
        self.assertEqual(nota(temas=[(custo, "titulo")]), 3)
        self.assertEqual(nota(temas=[(central, "titulo")]), 3)
        self.assertEqual(nota(temas=[(central, "titulo")], origem="oficial",
                              natureza="proposta", prazo_aberto=True), 5)
        # Orientação técnica explica regra existente e não soma ponto.
        self.assertEqual(nota(temas=[(relacionado, "titulo")], origem="oficial",
                              natureza="orientacao_tecnica"), 3)
        # Fonte oficial sem ligação com o negócio e documento sem efeito não passam de 2.
        self.assertEqual(nota(origem="oficial", natureza="norma"), 2)
        self.assertEqual(nota(temas=[(central, "titulo")], origem="oficial", natureza="norma",
                              revogado=True), 2)
        self.assertEqual(nota(movimento=True, empresa="titulo"), 5)
        _, motivos = classificacao.dar_nota(self.fatos(empresa="titulo"))
        self.assertEqual(motivos, ["empresa acompanhada no título"])

    def documento(self, titulo, texto="", natureza="nao_identificada", prazo=None):
        d = classificacao.classificar_documento(titulo, texto, natureza, prazo, date(2026, 12, 23))
        return d["natureza"], d["situacao"]

    def test_situacao_normativa(self):
        self.assertEqual(self.documento("Ofício 1/2026: Proposta de Portaria sobre X",
                                        "envio de contribuições até o dia 31 de dezembro de 2026."),
                         ("proposta", "em_consulta"))
        self.assertEqual(self.documento("Ofício 1/2026: Proposta de Portaria sobre X",
                                        "prazo até a data de 31/08/2025 para considerações"),
                         ("proposta", "consulta_encerrada"))
        self.assertEqual(self.documento("Minuta de Portaria sobre X"),
                         ("proposta", "nao_identificada"))
        self.assertEqual(self.documento("Ofício 2/2026: Reunião sobre proposta de Portaria"),
                         ("comunicado", "nao_se_aplica"))
        self.assertEqual(self.documento("Ofício 3/2026: Publicação da Portaria nº 9"),
                         ("norma", "publicada"))
        self.assertEqual(self.documento("Ofício 4/2026: Orientações para registro"),
                         ("orientacao_tecnica", "publicada"))
        self.assertEqual(
            self.documento("Ofício 4/2026: Orientações para registro",
                           "Este Ofício-Circular entra em vigor na data de sua publicação."),
            ("orientacao_tecnica", "vigente"))
        self.assertEqual(self.documento("Acme Recalls One Lot of X"), ("recall", "nao_se_aplica"))
        self.assertEqual(self.documento("Consulta", natureza="consulta_publica",
                                        prazo=date(2026, 12, 23)),
                         ("consulta_publica", "em_consulta"))

    def test_revogacao_e_numero_do_documento(self):
        d = classificacao.classificar_documento(
            "Ofício-Circular nº 80-2026-CGIPE: Orientações", "11. Torna-se sem efeito o "
            "Ofício-Circular nº 1/2025/CORPV/CGIPE. Atenciosamente", "nao_identificada", None, HOJE)
        self.assertEqual(d["revoga"], ["Ofício-Circular nº 1/2025/CORPV/CGIPE"])
        self.assertEqual(classificacao.chave_do_documento("Ofício-Circular nº 1/2025/CORPV/CGIPE"),
                         classificacao.chave_do_documento("Ofício Circular n° 1-2025-CORPV-CGIPE"))
        self.assertNotEqual(classificacao.chave_do_documento("Ofício nº 1/2025/CORPV"),
                            classificacao.chave_do_documento("Ofício nº 1/2025/CGIPE"))

    def test_normas_citadas(self):
        texto = ("Conforme a IN 35/2017, a Portaria SDA/MAPA nº 1.617, de 24 de abril de 2026 e a "
                 "Portaria 200, sem ano.")
        self.assertEqual(classificacao.ler_normas(texto),
                         {("Instrução Normativa", 35, 2017), ("Portaria", 1617, 2026)})
        achados = classificacao.situacoes_declaradas(
            "Foi publicada a Portaria MAPA nº 837/2025, que atualizou a IN 37/2017. "
            "Ficam revogadas: I - a IN 35/2017; e II - a IN 55/2018. Art. 9 Cite-se a IN 1/2001.")
        self.assertEqual([(s, n) for s, _, n in achados], [
            ("publicada", {("Portaria", 837, 2025)}),
            ("revogada", {("Instrução Normativa", 35, 2017), ("Instrução Normativa", 55, 2018)})])

    def test_tipo_de_evidencia_e_especies(self):
        def ler(titulo, tipos=("Journal Article",), descritores=(), resumo=""):
            evidencia, _, especies = classificacao.classificar_estudo(
                titulo, list(tipos), list(descritores), resumo)
            return evidencia, especies
        self.assertEqual(ler("Drug X", ["Review", "Journal Article"]), ("revisao", []))
        self.assertEqual(ler("Drug X in dogs", ["Meta-Analysis"]), ("consolidada", ["Cães"]))
        self.assertEqual(ler("Drug X in cats", ["Randomized Controlled Trial, Veterinary"]),
                         ("clinico", ["Gatos"]))
        self.assertEqual(ler("Pharmacokinetics in horses", resumo="Six dogs were a reference."),
                         ("experimental", ["Equinos"]))
        self.assertEqual(ler("A pilot study"), ("preliminar", []))
        self.assertEqual(ler("Compounding in veterinary medicine"), ("nao_identificada", []))

    def test_sentido_da_tendencia(self):
        for atual, anterior, esperado in ((2, 2, "poucos_dados"), (0, 5, "queda"), (4, 1, "estavel"),
                                          (12, 3, "alta"), (3, 12, "queda"), (20, 18, "estavel")):
            self.assertEqual(inteligencia.sentido(atual, anterior), esperado, (atual, anterior))

    def test_formas_com_nomes_diferentes_sao_a_mesma(self):
        for nome, esperado in (
            ("Géis transdérmicos", "Gel transdérmico"), ("transdermal gel", "Gel transdérmico"),
            ("Pomadas otológicas", "Otológico"), ("otic ointment", "Otológico"),
            ("Colírio", "Oftálmico"), ("chew treat", "Biscoito ou petisco"),
            ("Supositório", "Supositório ou enema"), ("Pó (versão uso tópico)", "Pó ou sachê"),
            ("anhydrous oral suspension", "Suspensão"), ("Gel (uso tópico)", "Gel"),
            ("Produtos para diagnóstico", None),
        ):
            self.assertEqual(inteligencia.padronizar_forma(nome), esperado, nome)

    def test_nomes_do_catalogo_sem_codigos_de_endereco(self):
        paginas = "".join(f"<loc>https://www.wedgewood.com/products/{p}/?form=capsule</loc>" for p in (
            "amikacin%7Cketoconazole%7Cpracasil%20plus", "s-adenosylmethionine%2C%20silybin"))
        self.assertEqual([p.nome for p in portfolio.ler_wedgewood(paginas.encode())],
                         ["Amikacin + ketoconazole + pracasil plus",
                          "S adenosylmethionine, silybin"])

    def test_tema_invalido_no_catalogo(self):
        ruim = {**CATALOGO, "fontes": [], "temas": [{**CATALOGO["temas"][0], "area": "vendas"}]}
        with patch.object(coleta.json, "loads", return_value=ruim), self.assertRaises(ValueError):
            coleta.carregar_catalogo()


class TestComBanco(unittest.TestCase):
    def setUp(self):
        self.conexao = psycopg.connect(row_factory=dict_row, autocommit=True)
        self.addCleanup(self.conexao.close)
        self.conexao.execute(
            "TRUNCATE eventos, execucoes, fontes, concorrentes, redes, unidades, municipios, normas,"
            " indicadores, series, escassez, historico RESTART IDENTITY CASCADE"
        )
        self.conexao.execute("""
            INSERT INTO concorrentes (nome, tipo) VALUES ('Rede A', 'franquia'), ('Rede B', 'franquia');
            INSERT INTO minha_empresa (empresa) VALUES ('Rede A');
            INSERT INTO municipios (codigo, nome, uf, regiao_imediata, populacao, clinicas,
                                    clinicas_antes, renda_por_pessoa, latitude, longitude,
                                    ano_clinicas, ano_antes)
                VALUES (1, 'Sede', 'SP', 'R', 100000, 50, 40, 2000, 0, 0, 2024, 2022),
                       (2, 'Alvo', 'SP', 'R', 100000, 80, 60, 2500, 0, 0.3, 2024, 2022);
            INSERT INTO redes (nome, mapeada_desde)
                VALUES ('Rede A', CURRENT_DATE), ('Rede B', CURRENT_DATE);
            INSERT INTO unidades (rede, chave, nome, municipio, situacao)
                VALUES ('Rede A', 's', 'Sede', 1, 'aberta'), ('Rede B', 'a', 'Alvo', 2, 'aberta');
            INSERT INTO fontes (nome, url, formato, categoria, orgao, origem, metodo, cobertura_desde)
                VALUES ('MAPA', 'https://m.test', 'html', 'regulatorio', 'MAPA', 'oficial', 'mapa',
                        CURRENT_DATE - 365),
                       ('Jornal', 'https://j.test', 'rss', 'mercado', NULL, 'imprensa', 'feed',
                        CURRENT_DATE - 10);
        """)

    def evento(self, titulo, conteudo="", fonte=1, dias=1, categoria="regulatorio"):
        quando = datetime.combine(HOJE - timedelta(days=dias), datetime.min.time(), UTC)
        return self.conexao.execute(
            "INSERT INTO eventos (fonte_id, titulo, conteudo, url, categoria, hash_dedup,"
            " publicado_em) VALUES (%s, %s, %s, 'https://e.test', %s, md5(%s) || md5(%s), %s)"
            " RETURNING id", (fonte, titulo, conteudo, categoria, titulo, conteudo, quando),
        ).fetchone()["id"]

    def registro(self, nome, tipo, empresa=None, cnpj="ativa", razao=None):
        self.conexao.execute(
            "INSERT INTO estabelecimentos (registro, cnpj, nome, razao_social, cidade, uf, municipio,"
            " situacao, empresa_id, tipo, confianca, metodo, situacao_cadastral)"
            " VALUES (%s, '00000000000000', %s, %s, 'Alvo', 'SP', 2, 'ativo', %s, %s, 'media', 'm', %s)",
            (nome, nome, razao, empresa, tipo, cnpj))

    def classificar(self):
        with psycopg.connect(autocommit=True) as conexao:
            ligacoes.atualizar(conexao, CATALOGO)
            classificacao.atualizar(conexao, CATALOGO)

    def ler(self, consulta):
        return [tuple(linha.values()) for linha in self.conexao.execute(consulta).fetchall()]

    def test_loja_de_rede_nao_conta_duas_vezes(self):
        self.registro("Farmácia Um", "veterinaria")
        alvo = lambda: territorio.carregar(self.conexao).cidades[2]  # noqa: E731
        # Uma loja da Rede B e um registro sem a marca: podem ser a mesma farmácia.
        self.assertEqual((alvo()["independentes"], alvo()["concorrentes"]), (0, 1))
        self.registro("Farmácia Dois", "veterinaria")
        self.assertEqual((alvo()["independentes"], alvo()["concorrentes"]), (1, 2))
        # Com a marca no registro, a loja já está identificada e nada é descontado.
        self.registro("Rede B Alvo", "rede", empresa=2)
        self.assertEqual(alvo()["independentes"], 2)
        self.registro("Fechada", "veterinaria", cnpj="baixada")
        self.assertEqual(alvo()["independentes"], 2)

    def test_classificacao_repetida_nao_gera_historico(self):
        self.evento("Ofício-Circular nº 1/2026/CGIPE: Orientações de manipulação")
        self.evento("Ofício-Circular nº 2/2026/CGIPE: Orientações",
                    "Torna sem efeito o Ofício-Circular nº 1-2026-CGIPE.")
        self.classificar()
        retrato = ("SELECT natureza, situacao, regra, revogado_por, relevancia FROM documentos"
                   " JOIN eventos ON id = evento_id ORDER BY id")
        antes = self.ler(retrato)
        self.assertEqual([linha[1] for linha in antes], ["revogada", "publicada"])
        self.assertEqual((antes[0][3], antes[0][4]), (2, 2))
        self.classificar()
        self.assertEqual(self.ler(retrato), antes)
        self.assertEqual(self.ler("SELECT * FROM historico"), [])
        # Uma mudança de verdade fica no histórico.
        self.conexao.execute("DELETE FROM eventos WHERE id = 2")
        self.classificar()
        self.assertIn(("situacao", "revogada", "publicada"),
                      self.ler("SELECT campo, valor_anterior, valor_novo FROM historico"))

    def test_minuta_herda_o_prazo_do_oficio_que_a_divulga(self):
        minuta = self.evento("Minuta de Portaria sobre registro de produtos veterinários")
        self.evento("Ofício nº 9/2026/CGIPE: Proposta de Portaria que trata do registro de produtos"
                    " veterinários", f"Contribuições até {HOJE + timedelta(days=9):%d/%m/%Y}")
        self.classificar()
        self.assertEqual(
            self.ler(f"SELECT situacao, prazo_em FROM documentos WHERE evento_id = {minuta}"),
            [("em_consulta", HOJE + timedelta(days=9))])
        self.assertEqual(len(inteligencia.regulatorio(self.conexao)["prazos_abertos"]), 2)
        # A nova leitura da página, que não traz o prazo, não apaga o que foi deduzido.
        item = coletores.Item("Minuta", "https://e.test", documento={
            "natureza": "proposta", "situacao": "nao_identificada", "inicio_em": None,
            "prazo_em": None})
        with psycopg.connect(autocommit=True) as conexao:
            coleta._gravar_fichas(conexao, minuta, item, {"orgao": "MAPA"})
        self.classificar()
        self.assertEqual(self.ler("SELECT * FROM historico"), [])

    def test_filtros_e_lote_usam_a_relevancia(self):
        fraco = self.evento("Faturamento do setor", fonte=2, categoria="mercado", dias=1)
        forte = self.evento("Ofício nº 3/2026/CGIPE: Publicação de Portaria de manipulação", dias=5)
        self.classificar()
        def listar(**filtros):
            base = dict.fromkeys(("busca", "categoria", "concorrente_id", "situacao", "dias"))
            return [e["id"] for e in consultas.listar_eventos(
                self.conexao, **base, limite=10, pular=0, **filtros)["itens"]]
        self.assertEqual(listar(), [fraco, forte])
        self.assertEqual(listar(ordem="relevantes"), [forte, fraco])
        self.assertEqual(listar(relevancia=4), [forte])
        self.assertEqual(listar(area="regulatorio"), [forte])
        self.assertEqual(listar(tema="Mercado"), [fraco])
        with psycopg.connect(autocommit=True) as conexao:
            self.assertEqual(analise.selecionar_eventos(conexao), [forte])
            markdown, _ = analise.exportar_lote(conexao, [forte])
        self.assertIn("- Relevância calculada: 5 de 5 (tema central: Manipulação", markdown)
        self.assertIn("- Documento: comunicado de norma publicada; situação: publicado, vigência"
                      " não confirmada", markdown)

    def test_tendencia_so_compara_fonte_com_cobertura(self):
        for dia in range(1, 9):
            self.evento(f"Manipulação {dia}", dias=dia)
            self.evento(f"Manipulação no jornal {dia}", fonte=2, dias=dia)
        self.evento("Manipulação antiga", dias=45)
        self.classificar()
        quadro = inteligencia.tendencias(self.conexao, CATALOGO["temas"], 30)
        self.assertEqual(quadro["temas"][0]["tema"], "Manipulação")
        self.assertEqual(quadro["temas"][0]["brasil"],
                         {"atual": 8, "anterior": 1, "sem_comparacao": 8, "sentido": "alta"})
        self.assertEqual(quadro["temas"][0]["exterior"]["sentido"], "sem_base")

    def test_feed_com_lacuna_reinicia_a_cobertura(self):
        fonte = {"nome": "Jornal", "coletor": "feed", "url": "https://j.test", "categoria": "mercado"}
        def ler(*dias):
            itens = [coletores.Item(f"N{d}", f"https://j.test/{d}", "x", datetime.combine(
                HOJE - timedelta(days=d), datetime.min.time(), UTC)) for d in dias]
            with (patch.dict(coletores.COLETORES, {"feed": lambda *_: itens}),
                  psycopg.connect(autocommit=True) as conexao):
                coleta.coletar_fonte(conexao, fonte, CATALOGO)
            return self.ler("SELECT cobertura_desde FROM fontes WHERE nome = 'Jornal'")[0][0]
        self.assertEqual(ler(30, 20), HOJE - timedelta(days=30))
        self.assertEqual(ler(20, 12), HOJE - timedelta(days=30))
        self.assertEqual(ler(5, 2), HOJE - timedelta(days=5))  # Do dia 12 ao 5, nada garante.

    def test_titular_de_marca_liga_empresa_e_cidade(self):
        self.registro("Rede B Alvo", "rede", empresa=2, razao="Vida Animal Farmacia Ltda ME")
        evento = self.evento("Marca X (processo 1): Deferimento", categoria="propriedade_intelectual",
                             fonte=2)
        self.conexao.execute("INSERT INTO processos_inpi (evento_id, tipo, numero, titulares)"
                             " VALUES (%s, 'marca', '1', 'VIDA ANIMAL FARMÁCIA LTDA')", (evento,))
        self.classificar()
        self.assertEqual(self.ler("SELECT empresa_id, motivo FROM evento_empresas"), [(2, "titular")])
        self.assertEqual(self.ler("SELECT municipio, motivo FROM evento_cidades"), [(2, "titular")])
        self.assertEqual(battlecard.da_empresa(self.conexao, 2)["inpi"][0]["motivo"], "titular")

    def test_battlecard_separa_fato_hipotese_e_investigacao(self):
        self.registro("Farmácia Um", "veterinaria")
        self.registro("Farmácia Dois", "veterinaria")
        self.evento("Rede B cresce em Alvo (SP)", fonte=2, categoria="mercado")
        self.conexao.execute("""
            INSERT INTO produtos (empresa_id, grupo, chave, nome, url) VALUES
                (1, 'forma_farmaceutica', 'capsulas', 'Cápsulas', 'https://a.test'),
                (1, 'forma_farmaceutica', 'creme', 'Creme', 'https://a.test'),
                (2, 'forma_farmaceutica', 'capsula', 'Cápsula', 'https://b.test'),
                (2, 'forma_farmaceutica', 'xarope', 'Xarope', 'https://b.test')""")
        self.classificar()
        cartao = battlecard.da_cidade(self.conexao, 2)
        self.assertEqual([c["nome"] for c in cartao["concorrentes"]], ["Rede B"])
        self.assertEqual(cartao["portfolio"]["so_eles_anunciam"], ["Xarope"])
        self.assertEqual(cartao["portfolio"]["so_nos_anunciamos"], ["Creme"])
        self.assertEqual([e["titulo"] for e in cartao["eventos"]], ["Rede B cresce em Alvo (SP)"])
        self.assertEqual((cartao["ranking"]["posicao"], cartao["cidade"]["distancia_km"]), (1, 33))
        texto = {tipo: " ".join(i["texto"] for i in itens)
                 for tipo, itens in cartao["analise"].items()}
        self.assertIn("80 clínicas veterinárias em 2024, +33% desde 2022", texto["fatos"])
        self.assertIn("Possíveis diferenciais", texto["hipoteses"])
        self.assertIn("território contratado da unidade de Sede (SP)", texto["investigar"])
        self.assertTrue(all(i["base"] for itens in cartao["analise"].values() for i in itens))
        # Sem análise importada, o posicionamento fica vazio em vez de ser presumido.
        self.assertIsNone(cartao["concorrentes"][0]["analise_ia"])
        self.assertIsNone(battlecard.da_cidade(self.conexao, 999))
        self.assertIsNone(battlecard.da_empresa(self.conexao, 999))

    def test_comparativo_distingue_zero_de_nao_lido(self):
        self.conexao.execute("INSERT INTO concorrentes (nome, tipo) VALUES ('Rede C', 'franquia')")
        empresas = {e["nome"]: e for e in inteligencia.comparativo(self.conexao)["empresas"]}
        self.assertEqual((empresas["Rede B"]["abertas"], empresas["Rede B"]["anunciadas"]), (1, 0))
        self.assertIsNone(empresas["Rede C"]["abertas"])
        self.assertIsNone(empresas["Rede C"]["formas"])

    def test_evolucao_ignora_cidade_sem_dado_antigo(self):
        self.conexao.execute("INSERT INTO municipios (codigo, nome, uf, regiao_imediata, clinicas)"
                             " VALUES (3, 'Nova', 'SP', 'R', 500)")
        brasil = inteligencia.evolucao(self.conexao)["clinicas"][0]
        self.assertEqual((brasil["uf"], brasil["antes"], brasil["agora"], float(brasil["variacao"])),
                         ("Brasil", 100, 130, 30.0))


if __name__ == "__main__":
    unittest.main()
