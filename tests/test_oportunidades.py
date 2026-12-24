"""Oportunidades: regras, prova, decisão e o que fica guardado. Não acessa a internet.

    docker compose run --rm testes python -m unittest tests.test_oportunidades

Empresas, lojas e valores são inventados.
"""

import json
import unittest
from datetime import timedelta
from io import BytesIO
from unittest.mock import patch

from openpyxl import load_workbook

from src import inteligencia, oportunidades
from tests.apoio import HOJE, ComDados, apagar_banco, criar_banco, pedir

BANCO = "farejo_teste_oportunidades"


def setUpModule():
    setUpModule.ambiente = criar_banco(BANCO)


def tearDownModule():
    apagar_banco(BANCO, setUpModule.ambiente)


class TestOportunidades(ComDados):
    def itens(self, regra=None):
        return [i for i in self.obter("/api/oportunidades")["itens"] if regra in (None, i["regra"])]

    def regra(self, chave):
        return next(r for r in self.obter("/api/oportunidades")["regras"] if r["chave"] == chave)

    def decidir(self, chave, situacao, nota=""):
        status, _, corpo = pedir("/api/oportunidades", {"chave": chave, "situacao": situacao, "nota": nota})
        return status, json.loads(corpo)

    def formas(self, *linhas):
        for empresa, nome in linhas:
            self.conexao.execute(
                "INSERT INTO produtos (empresa_id, grupo, chave, nome, url, situacao)"
                " VALUES (%s, 'forma_farmaceutica', lower(%s), %s, 'https://p.test', 'no_site')", (empresa, nome, nome))

    # --- Regras ---

    def test_todo_item_tem_sinal_prova_acao_situacao_e_destino(self):
        self.documento(self.evento("Consulta sobre rótulos", nota=4), "em_consulta", 10)
        itens = self.itens()
        self.assertEqual({i["regra"] for i in itens}, {"prazo", "cidade"})
        for item in itens:
            with self.subTest(item["chave"]):
                self.assertTrue(item["sinal"] and item["prova"] and item["acao"])
                self.assertEqual((item["situacao"], item["ativo"]), ("avaliar", True))
                self.assertRegex(item["destino"], r"^#(evento\?id|cidade\?codigo)=\d+$")

    def test_cidade_sem_loja_diz_o_que_foi_encontrado(self):
        item, = self.itens("cidade")
        self.assertEqual(item["sinal"], "São José (SC) tem 80 clínicas e nenhuma loja da Rede A")
        prova = dict(item["prova"])
        self.assertEqual(prova["Concorrentes encontrados"], "2, inclusive Rede B, Rede B (em breve)")
        self.assertEqual(prova["Loja própria mais próxima"], "Sede (SP), a 33 km em linha reta")
        self.conexao.execute("DELETE FROM unidades WHERE rede = 'Rede B'")
        # Não encontrar não é o mesmo que não existir.
        self.assertEqual(dict(self.itens("cidade")[0]["prova"])["Concorrentes encontrados"],
                         "nenhum nas fontes lidas")
        self.assertIn("não prova", self.regra("cidade")["limite"])

    def test_loja_anunciada_so_conta_onde_ja_ha_loja_propria_aberta(self):
        self.assertEqual(self.itens("loja"), [])
        self.conexao.execute(
            "INSERT INTO unidades (rede, chave, nome, municipio, situacao, primeira_vista) VALUES"
            " ('Rede B', 'd', 'Nova', 1, 'anunciada', CURRENT_DATE),"
            " ('Rede B', 'e', 'Outra', 1, 'aberta', CURRENT_DATE),"
            " ('Rede A', 'f', 'Minha', 1, 'anunciada', CURRENT_DATE)")
        item, = self.itens("loja")
        self.assertEqual(item["sinal"], "Rede B anunciou loja em Sede (SP)")
        self.assertIn("ou antes", dict(item["prova"])["No site desde"])
        self.conexao.execute("UPDATE redes SET mapeada_desde = CURRENT_DATE - 9")
        self.assertEqual(dict(self.itens("loja")[0]["prova"])["No site desde"], f"{HOJE:%d/%m/%Y}")

    def test_forma_pede_duas_redes_e_some_se_a_empresa_anuncia(self):
        self.conexao.execute("INSERT INTO concorrentes (nome, tipo) VALUES ('Rede C', 'franquia')")
        self.formas((1, "Cápsula"), (2, "Spray"), (3, "Spray"), (2, "Xarope"))
        item, = self.itens("forma")
        self.assertEqual(item["sinal"], "Spray: 2 redes anunciam, e a Rede A não")
        self.assertIn("Confirmar com a equipe técnica", item["acao"])
        self.formas((1, "Spray"))
        self.assertEqual(self.itens("forma"), [])

    def test_cidade_com_pouca_cobertura(self):
        self.conexao.execute("""
            INSERT INTO municipios (codigo, nome, uf, regiao_imediata, populacao, clinicas,
                                    clinicas_antes, latitude, longitude, ano_clinicas, ano_antes)
                VALUES (4, 'Grande', 'SP', 'R', 900000, 500, 400, 2, 2, 2024, 2022),
                       (5, 'Média', 'SP', 'R', 100000, 60, 50, 3, 3, 2024, 2022);
            INSERT INTO unidades (rede, chave, nome, municipio, situacao) VALUES
                ('Rede A', 'g', 'Grande', 4, 'aberta'), ('Rede A', 'm', 'Média', 5, 'aberta');
        """)
        item, = self.itens("reforco")
        self.assertEqual(item["sinal"], "Grande (SP) tem 500 clínicas para 1 loja da Rede A")
        self.assertEqual(dict(item["prova"])["Mediana da rede"], "60")

    def test_falta_so_entra_se_comecou_no_ultimo_ano(self):
        self.conexao.execute("INSERT INTO concorrentes (nome, tipo) VALUES ('Fora', 'referencia_global')")
        for nome, dias, situacao in (("Alfazol", 30, "em_falta"), ("Betazol", 900, "em_falta"),
                                     ("Gamazol", 30, "encerrada")):
            self.conexao.execute(
                "INSERT INTO produtos (empresa_id, grupo, chave, nome, url, situacao)"
                " VALUES (3, 'substancia', lower(%s), %s, 'https://p.test', 'no_site')", (nome, nome))
            self.conexao.execute(
                "INSERT INTO escassez (chave, produto, situacao, apresentacoes, desde)"
                " VALUES (lower(%s), %s, %s, 1, %s)", (nome, nome, situacao, HOJE - timedelta(days=dias)))
        self.assertEqual([i["sinal"] for i in self.itens("falta")], ["Alfazol está em falta nos EUA"])
        self.assertIn("não indica uso em animais", self.regra("falta")["limite"])

    def test_pagina_so_conta_mudanca_de_valor_recente_de_outra_empresa(self):
        def mudar(empresa, valores, dias):
            evento = self.evento(f"Mudança {empresa} {valores} {dias}")
            pagina = self.conexao.execute(
                "INSERT INTO paginas (empresa_id, tipo, url, linhas) VALUES (%s, 'franquia', %s, '{x}')"
                " RETURNING id", (empresa, f"https://p.test/{evento}")).fetchone()["id"]
            self.conexao.execute(
                "INSERT INTO mudancas_pagina (pagina_id, percebida_em, comparada_com, trechos, valores,"
                " hash_dedup) SELECT %s, now() - make_interval(days => %s), now(), %s::jsonb, %s, hash_dedup"
                " FROM eventos WHERE id = %s",
                (pagina, dias, '[{"antes": "R$ 10 mil", "depois": "R$ 12 mil", "perto": null}]', valores, evento))
            return evento
        certo = mudar(2, True, 1)
        mudar(2, False, 1), mudar(2, True, 200), mudar(1, True, 1)
        item, = self.itens("pagina")
        self.assertEqual((item["sinal"], item["destino"]),
                         ("Rede B mudou um valor na página de franquia", f"#evento?id={certo}"))
        self.assertEqual(item["prova"][:2], [["Antes", "R$ 10 mil"], ["Depois", "R$ 12 mil"]])
        self.conexao.execute("UPDATE eventos SET validacao = 'descartado' WHERE id = %s", (certo,))
        self.assertEqual(self.itens("pagina"), [])

    def test_tema_em_alta(self):
        parado = {"atual": 4, "anterior": 4, "sentido": "estavel"}
        with patch.object(inteligencia, "tendencias", return_value={"temas": [
                {"tema": "Rótulos", "brasil": {"atual": 12, "anterior": 2, "sentido": "alta"}, "exterior": parado}]}):
            item, = self.itens("tema")
        self.assertEqual(item["sinal"], "Rótulos está em alta no Brasil")
        self.assertRegex(item["chave"], r"^tema:Rótulos:brasil:\d{4}-\d{2}$")

    def test_setor_inteiro_diz_o_que_falta_em_vez_de_inventar(self):
        self.conexao.execute("UPDATE minha_empresa SET empresa = NULL")
        self.assertEqual({i["regra"] for i in self.itens()}, {"cidade"})
        for item in self.itens("cidade"):
            self.assertNotIn("nenhuma loja", item["sinal"])
        for chave in ("loja", "reforco", "forma"):
            self.assertIn("empresa escolhida", self.regra(chave)["falta"])

    def test_empresa_sem_lista_de_lojas(self):
        self.conexao.execute("DELETE FROM unidades WHERE rede = 'Rede A'")
        self.assertIn("não conhece as lojas da Rede A", self.regra("loja")["falta"])
        self.assertNotIn("nenhuma loja", " ".join(i["sinal"] for i in self.itens("cidade")))

    def test_fonte_com_falha_aparece_na_regra(self):
        fonte = self.conexao.execute(
            "INSERT INTO fontes (nome, url, formato, categoria, origem, metodo, pais) VALUES"
            " ('Lojas B', 'https://l.test', 'html', 'concorrencia', 'empresa', 'unidades', 'BR')"
            " RETURNING id").fetchone()["id"]
        self.leitura(fonte, "falha")
        self.assertIn("Lojas B", self.regra("loja")["aviso"])

    # --- Decisão ---

    def test_decisao_fica_guardada_com_historico(self):
        chave = self.itens("cidade")[0]["chave"]
        self.assertEqual(self.decidir(chave, "testar", "  Visitar   em maio "), (200, {"situacao": "testar"}))
        self.assertEqual(self.decidir(chave, "feito")[0], 200)
        item, = self.itens("cidade")
        self.assertEqual((item["situacao"], item["nota"]), ("feito", None))
        self.assertEqual(self.obter("/api/oportunidades")["totais"],
                         {"avaliar": 0, "testar": 0, "feito": 1, "descartado": 0})
        mudancas = {(h["campo"], h["valor_anterior"], h["valor_novo"])
                    for h in self.obter("/api/historico?tabela=oportunidades")}
        self.assertEqual(mudancas, {("situacao", "testar", "feito"), ("nota", "Visitar em maio", None)})
        # Decisão de pessoa não é mudança do mercado.
        self.assertEqual(self.obter("/api/historico?so_coletas=true"), [])

    def test_descartar_exige_motivo_e_cpf_nao_e_guardado(self):
        chave = self.itens("cidade")[0]["chave"]
        status, corpo = self.decidir(chave, "descartado", "   ")
        self.assertEqual(status, 422)
        self.assertIn("por que", json.dumps(corpo, ensure_ascii=False))
        self.assertEqual(self.decidir(chave, "descartado", "Sem ponto, falar com 529.982.247-25")[0], 200)
        self.assertNotIn("529", self.itens("cidade")[0]["nota"])

    def test_pedido_invalido_ou_inexistente_nao_grava(self):
        chave = self.itens("cidade")[0]["chave"]
        for pedido, esperado in (((chave, "abrir"), 422), ((chave, "feito", "x" * 301), 422),
                                 (("cidade:999", "feito"), 404), (("x\ny", "feito"), 422)):
            with self.subTest(pedido):
                self.assertEqual(self.decidir(*pedido)[0], esperado)
        self.assertEqual(self.conexao.execute("SELECT count(*) AS n FROM oportunidades").fetchone()["n"], 0)

    def test_sinal_que_muda_ou_some_continua_explicado(self):
        chave = self.itens("cidade")[0]["chave"]
        self.decidir(chave, "testar", "Visitar")
        self.conexao.execute("UPDATE municipios SET clinicas = 90 WHERE codigo = 2")
        item, = self.itens("cidade")
        self.assertIn("90 clínicas", item["sinal"])
        self.assertIn("80 clínicas", item["sinal_na_decisao"])
        self.conexao.execute("UPDATE municipios SET clinicas = 1 WHERE codigo = 2")
        item, = self.itens("cidade")
        self.assertFalse(item["ativo"])
        self.assertIn("80 clínicas", item["sinal"])
        # Mesmo sem o sinal, a decisão pode ser concluída.
        self.assertEqual(self.decidir(chave, "feito")[0], 200)
        # Devolvida para avaliar, sem sinal e sem observação, não há mais o que mostrar.
        self.decidir(chave, "avaliar")
        self.assertEqual(self.itens("cidade"), [])

    def test_cada_empresa_tem_as_suas_decisoes(self):
        self.documento(self.evento("Consulta", nota=4), "em_consulta", 10)
        chave = self.itens("prazo")[0]["chave"]
        self.decidir(chave, "feito")
        for empresa in ("Rede B", None):
            self.conexao.execute("UPDATE minha_empresa SET empresa = %s", (empresa,))
            self.assertEqual(self.itens("prazo")[0]["situacao"], "avaliar")
            self.assertEqual(self.decidir(chave, "testar")[0], 200)
            self.assertEqual(self.decidir(chave, "testar", "de novo")[0], 200)
        self.assertEqual(self.conexao.execute("SELECT count(*) AS n FROM oportunidades").fetchone()["n"], 3)

    def test_prazo_vencido_sai_da_lista(self):
        evento = self.evento("Consulta", nota=4)
        self.documento(evento, "em_consulta", 1)
        self.assertIn("em 1 dia", dict(self.itens("prazo")[0]["prova"])["Prazo"])
        self.conexao.execute("UPDATE documentos SET prazo_em = CURRENT_DATE")
        self.assertIn("termina hoje", dict(self.itens("prazo")[0]["prova"])["Prazo"])
        self.conexao.execute("UPDATE documentos SET situacao = 'consulta_encerrada'")
        self.assertEqual(self.itens("prazo"), [])

    def test_planilhas(self):
        chave = self.itens("cidade")[0]["chave"]
        self.decidir(chave, "descartado", "=1+1")
        for assunto in ("oportunidades", "completa"):
            status, _, corpo = pedir(f"/api/planilhas/{assunto}.xlsx")
            self.assertEqual(status, 200)
            aba = load_workbook(BytesIO(corpo))["Oportunidades"]
            celulas = [c for linha in aba.iter_rows() for c in linha]
            self.assertIn("Descartado", [c.value for c in celulas])
            self.assertFalse([c for c in celulas if c.data_type == "f"])

    def test_toda_regra_tem_area_conhecida_e_limite(self):
        from src.nomes import AREAS
        for chave, regra in oportunidades.REGRAS.items():
            with self.subTest(chave):
                self.assertIn(regra["area"], AREAS)
                self.assertTrue(regra["limite"] and regra["como"] and regra["metodos"])


if __name__ == "__main__":
    unittest.main()
