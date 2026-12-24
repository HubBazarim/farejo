"""Guias e propostas da FDA, lidos do Federal Register. Não acessa a internet.

    docker compose run --rm testes python -m unittest tests.test_fda

Os documentos são inventados, no formato que a API devolve.
"""

import json
import unittest
from datetime import date, timedelta
from unittest.mock import patch

import psycopg

from src import classificacao, coleta, coletores
from tests.apoio import HOJE, ComDados, apagar_banco, criar_banco

BANCO = "farejo_teste_fda"
MINUTA = "Compounding Animal Drugs From Bulk Drug Substances; Draft Guidance for Industry"


def setUpModule():
    setUpModule.ambiente = criar_banco(BANCO)


def tearDownModule():
    apagar_banco(BANCO, setUpModule.ambiente)


def dia(dias: int) -> str:
    """Data a tantos dias de hoje, no formato da API."""
    return (HOJE + timedelta(days=dias)).isoformat()


def registro(numero, titulo, publicado, prazo=None, tipo="Notice", acao="Notice of availability.",
             processo="FDA-2018-D-0001", **campos):
    return {"document_number": numero, "title": titulo, "type": tipo, "action": acao,
            "comments_close_on": prazo, "publication_date": publicado, "effective_on": None,
            "dates": None, "abstract": "Resumo.", "html_url": f"https://fr.test/{numero}",
            "docket_ids": [f"Docket No. {processo}"], **campos}


def ler(*registros):
    dados = json.dumps({"count": len(registros), "results": registros}).encode()
    return {i.documento["numero"]: i for i in coletores.ler_federal_register(dados)}


ORIGINAL = registro("1", f"{MINUTA}; Availability; Agency Information Collection Activities",
                    dia(-100), dia(-9))
PRORROGACAO = registro("2", f"{MINUTA}; Extension of Comment Period", dia(-20), dia(60),
                       acao="Notice of availability; extension of comment period.")


class TestLeitura(unittest.TestCase):
    def ficha(self, *args, **campos):
        return ler(registro("1", *args, **campos))["1"].documento

    def test_minuta_e_sempre_proposta(self):
        item = ler(ORIGINAL)["1"]
        self.assertEqual(item.documento["natureza"], "proposta")
        self.assertEqual(item.titulo, "FDA, minuta de guia: Compounding Animal Drugs From Bulk Drug Substances")
        self.assertIn("não obriga ninguém", item.conteudo)
        self.assertIn("e não para o Brasil", item.conteudo)

    def test_cada_tipo_de_documento(self):
        casos = [
            ("Drug X; Guidance for Industry", {}, "orientacao_tecnica"),
            ("List of Drugs", {"tipo": "Proposed Rule", "acao": "Proposed rule."}, "proposta"),
            ("List of Drugs", {"tipo": "Rule", "acao": "Final rule."}, "norma"),
            ("List of Drugs", {"prazo": dia(5), "acao": "Notice."}, "consulta_publica"),
            ("List of Drugs", {"acao": "Notice."}, "comunicado"),
            ("Drug X; Draft Guidance for Industry; Withdrawal", {}, "comunicado"),
            ("Firm Y", {"tipo": "Proposed Rule", "acao": "Notification of petition."}, "comunicado"),
            ("Drug X; Guidance for Industry", {"acao": None}, "orientacao_tecnica"),
        ]
        for titulo, campos, natureza in casos:
            with self.subTest(titulo=titulo, **campos):
                self.assertEqual(self.ficha(titulo, dia(-1), **campos)["natureza"], natureza)

    def test_prorrogacao_muda_o_prazo_da_minuta(self):
        itens = ler(PRORROGACAO, ORIGINAL)
        self.assertEqual(itens["1"].documento["prazo_em"], HOJE + timedelta(days=60))
        self.assertEqual(itens["1"].documento["situacao"], "em_consulta")
        # O texto registra o prazo de cada publicação; quem avisa a mudança não é outra proposta.
        self.assertIn(f"{HOJE - timedelta(days=9):%d/%m/%Y}", itens["1"].conteudo)
        self.assertEqual(itens["2"].documento["natureza"], "comunicado")

    def test_prorrogacao_sem_a_minuta_continua_sendo_proposta(self):
        ficha = ler(PRORROGACAO)["2"].documento
        self.assertEqual((ficha["natureza"], ficha["situacao"]), ("proposta", "em_consulta"))

    def test_prorrogacao_nao_alcanca_outro_processo_nem_guia_final(self):
        outro = {**ORIGINAL, "docket_ids": ["Docket No. FDA-2020-D-0002"]}
        self.assertEqual(ler(PRORROGACAO, outro)["1"].documento["situacao"], "consulta_encerrada")
        final = {**ORIGINAL, "title": "Drug X; Guidance for Industry", "comments_close_on": None}
        self.assertIsNone(ler(PRORROGACAO, final)["1"].documento["prazo_em"])

    def test_prazo_anterior_a_publicacao_vem_do_texto(self):
        campos = {"acao": "Notice; extension of comment period.",
                  "dates": "FDA is extending the notice of May 1, 2026. Comments must be submitted by July 30, 2026."}
        self.assertEqual(self.ficha("List", "2026-06-26", "2026-05-01", **campos)["prazo_em"],
                         date(2026, 7, 30))
        campos["dates"] = "See the notice."
        self.assertIsNone(self.ficha("List", "2026-06-26", "2026-05-01", **campos)["prazo_em"])

    def test_formulario_fica_de_fora_mas_a_minuta_que_o_cita_nao(self):
        formulario = registro("3", "Agency Information Collection Activities; Extralabel Drug Use", dia(-1))
        self.assertEqual(set(ler(formulario, ORIGINAL)), {"1"})

    def test_resposta_incompleta_ou_estranha_e_falha(self):
        for dados in (b"<html>", b"{}", b'{"count": 0}', b'{"count": 2, "results": []}',
                      b'{"count": 1, "results": [{"title": "x"}]}'):
            with self.subTest(dados), self.assertRaises(coletores.ErroColeta):
                coletores.ler_federal_register(dados)

    def test_filtro_do_catalogo(self):
        fonte = next(f for f in coleta.carregar_catalogo()["fontes"]
                     if f["coletor"] == "federal_register")
        casos = {
            MINUTA: True, "Extralabel Use in Dogs; Guidance for Industry": True,
            "Tobacco Products; Guidance for Industry": False,
            "Animal Drug User Fee Rates": False,
            "New Animal Drugs; Approval of New Animal Drug Applications": False,
        }
        for titulo, entra in casos.items():
            with self.subTest(titulo):
                item = ler(registro("1", titulo, dia(-1)))["1"]
                # O resumo fala de medicamento animal em quase tudo: só o título decide.
                item.conteudo += " animal drugs"
                self.assertIs(coletores.item_relevante(item, fonte, 365), entra)

    def test_pede_um_ano_de_documentos(self):
        with patch.object(coletores, "baixar", return_value=b'{"count": 0, "results": []}') as baixar:
            self.assertEqual(coletores.coletar_federal_register({"url": "https://a.test/?x=1"}, HOJE), [])
        self.assertIn(f"gte%5D={dia(-365)}", baixar.call_args[0][0])


class TestGravacao(ComDados):
    def setUp(self):
        super().setUp()
        self.catalogo = coleta.carregar_catalogo()
        self.fonte = next(f for f in self.catalogo["fontes"] if f["coletor"] == "federal_register")
        self.conexao.execute(
            "INSERT INTO fontes (nome, url, formato, categoria, orgao, origem, metodo, pais) VALUES"
            " (%s, 'https://a.test', 'json', 'regulatorio', 'FDA', 'oficial', 'federal_register', 'US')",
            (self.fonte["nome"],))

    def coletar(self, *registros):
        with patch.object(coletores, "coletar_federal_register",
                          side_effect=lambda *_: list(ler(*registros).values())), \
                patch.dict(coletores.COLETORES,
                           {"federal_register": lambda f, d: coletores.coletar_federal_register(f, d)}), \
                psycopg.connect(autocommit=True) as conexao:
            novos = coleta.coletar_fonte(conexao, self.fonte, self.catalogo)
            classificacao.atualizar(conexao, self.catalogo)
        return novos

    def test_prorrogacao_reabre_o_que_ja_estava_guardado(self):
        self.assertEqual(self.coletar(ORIGINAL), 1)
        self.assertEqual(self.obter("/api/regulatorio")["prazos_abertos"], [])
        self.assertEqual(self.coletar(PRORROGACAO, ORIGINAL), 1)
        r = self.obter("/api/regulatorio")
        self.assertEqual([(d["numero"], d["prazo_em"], d["pais"]) for d in r["prazos_abertos"]],
                         [("1", dia(60), "US")])
        self.assertEqual([d["numero"] for d in r["de_fora"]], ["1"])
        # A mudança de prazo fica no histórico.
        self.assertIn("prazo_em", {h["campo"] for h in self.obter("/api/historico?tabela=documentos")})
        self.assertEqual(self.coletar(PRORROGACAO, ORIGINAL), 0)

    def test_um_alerta_so_com_o_prazo_e_o_limite_da_nota(self):
        self.coletar(PRORROGACAO, ORIGINAL)
        alertas = [a for a in self.obter("/api/alertas")["itens"] if a["evento_id"]]
        self.assertEqual(len(alertas), 1)
        alerta = alertas[0]
        self.assertEqual((alerta["tipo"], alerta["dias_restantes"], alerta["nivel"]), ("prazo", 60, "alto"))
        self.assertEqual(alerta["relevancia"], 4)
        self.assertIn("fora do Brasil", alerta["motivo"])
        self.assertIn("prazo prorrogado", alerta["relacionados"][0]["titulo"])

    def test_prazo_perto_do_fim_fica_critico(self):
        self.coletar(registro("1", MINUTA, dia(-30), dia(10)))
        self.assertEqual(self.obter("/api/alertas")["itens"][0]["nivel"], "critico")

    def test_guia_final_nao_aparece_como_vigente(self):
        self.coletar(registro("1", "Extralabel Use in Dogs; Guidance for Industry", dia(-3)))
        documento = self.obter("/api/regulatorio")["de_fora"][0]
        self.assertEqual((documento["natureza"], documento["situacao"]),
                         ("orientacao_tecnica", "publicada"))


class TestNota(unittest.TestCase):
    FATOS = {"movimento": False, "empresa": None, "origem": "oficial", "natureza": "proposta",
             "temas": [({"nome": "Manipulação", "peso": 2}, "titulo")], "prazo_aberto": True,
             "cidade_propria": False, "revogado": False}

    def test_a_mesma_proposta_vale_mais_no_brasil(self):
        self.assertEqual(classificacao.dar_nota(self.FATOS)[0], 5)
        self.assertEqual(classificacao.dar_nota({**self.FATOS, "de_fora": True})[0], 4)


if __name__ == "__main__":
    unittest.main()
