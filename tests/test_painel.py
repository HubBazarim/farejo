"""Testa os dados do dashboard: indicadores, alertas, mapa, busca, filtros e entrega das telas.

As rotas são chamadas pela própria aplicação, sem servidor no ar e sem internet.
"""

import json
import re
import unittest
from datetime import timedelta
from pathlib import Path
from urllib.parse import quote

import psycopg

from src import classificacao, ligacoes, main, painel
from tests import apoio
from tests.apoio import HOJE, pedir
from tests.test_inteligencia import CATALOGO

BANCO_TESTE = "farejo_teste_painel"
ESTATICOS = Path(main.__file__).parent / "static"


def setUpModule():
    global ambiente
    ambiente = apoio.criar_banco(BANCO_TESTE)


def tearDownModule():
    apoio.apagar_banco(BANCO_TESTE, ambiente)


class TestPainel(apoio.ComDados):
    # --- Indicadores ---

    def test_indicadores_contam_so_o_periodo_e_o_que_vale(self):
        self.evento("Novo", nota=4)
        self.evento("Do exterior", fonte=2)
        self.evento("Antigo", dias=60, nota=5)
        self.evento("Descartado", nota=5, validacao="descartado")
        self.leitura(1, "sucesso")
        self.leitura(2, "falha")
        numeros = painel.painel(self.conexao, CATALOGO["temas"], 30)["indicadores"]
        valores = {nome: i["valor"] for nome, i in numeros.items()}
        self.assertEqual(
            {k: valores[k] for k in ("eventos", "novos", "relevantes", "exterior", "concorrentes",
                                     "unidades", "oportunidades", "fontes")},
            {"eventos": 3, "novos": 2, "relevantes": 1, "exterior": 1, "concorrentes": 1,
             "unidades": 1, "oportunidades": 1, "fontes": 1})
        # Abertas e anunciadas nunca se misturam, e a loja removida não conta.
        self.assertEqual(numeros["unidades"]["anunciadas"], 1)

    def test_todo_indicador_tem_definicao_origem_e_periodo(self):
        for nome, i in painel.painel(self.conexao, CATALOGO["temas"], 7)["indicadores"].items():
            with self.subTest(nome):
                self.assertTrue(i["definicao"] and i["origem"] and i["periodo"])

    def test_semanas_mostram_quantas_fontes_ja_eram_lidas(self):
        self.evento("Desta semana", dias=0)
        semanas = painel.semanas(self.conexao)
        self.assertEqual(len(semanas), painel.SEMANAS)
        self.assertEqual(semanas[-1]["categorias"], {"regulatorio": 1})
        self.assertEqual((semanas[0]["fontes_lidas"], semanas[0]["fontes"]), (1, 2))

    # --- Alertas ---

    def test_documentos_do_mesmo_prazo_viram_um_alerta(self):
        portaria = self.evento("Consulta sobre registro", nota=5)
        anexo = self.evento("Minuta da consulta", nota=4)
        self.documento(portaria, "em_consulta", 40)
        self.documento(anexo, "em_consulta", 40)
        itens = painel.alertas(self.conexao)["itens"]
        self.assertEqual([i["evento_id"] for i in itens], [portaria])
        self.assertEqual([r["id"] for r in itens[0]["relacionados"]], [anexo])

    def test_nivel_do_alerta(self):
        self.documento(self.evento("Prazo curto", dias=200, nota=2), "em_consulta", painel.PRAZO_CURTO)
        self.documento(self.evento("Prazo longo", dias=200, nota=2), "em_consulta",
                       painel.PRAZO_CURTO + 1)
        self.evento("Nota 5", fonte=2, nota=5)
        self.evento("Nota 4", fonte=2, nota=4)
        self.evento("Nota 3", fonte=2, nota=3)
        self.evento("Nota 5 antiga", fonte=2, nota=5, dias=painel.VALIDADE_DO_ALERTA + 1)
        self.documento(self.evento("Sem efeito", nota=5), "revogada")
        avisos = painel.alertas(self.conexao)
        self.assertEqual({i["titulo"]: i["nivel"] for i in avisos["itens"]}, {
            "Prazo curto": "critico", "Prazo longo": "alto", "Nota 5": "critico", "Nota 4": "alto"})
        self.assertEqual(avisos["criticos"], 2)

    def test_fonte_com_problema_gera_um_aviso_so_e_some_quando_volta(self):
        self.leitura(1, "falha")
        antes = painel.alertas(self.conexao)["itens"]
        self.leitura(1, "falha")
        depois = painel.alertas(self.conexao)["itens"]
        self.assertEqual([a["chave"] for a in antes], [d["chave"] for d in depois])
        self.assertEqual(depois[0]["nivel"], "critico")
        self.leitura(1, "sucesso")
        self.assertEqual(painel.alertas(self.conexao)["itens"], [])

    # --- Mapa ---

    def test_mapa_separa_abertas_de_anunciadas(self):
        cidades = {c["codigo"]: c for c in painel.mapa(self.conexao)["cidades"]}
        self.assertEqual(sorted(cidades), [1, 2])
        self.assertEqual(cidades[2]["redes"], {"Rede B": [1, 1]})
        self.assertEqual((cidades[1]["posicao"], cidades[2]["posicao"]), (None, 1))

    # --- Busca ---

    def test_busca_ignora_acento_e_nao_repete_registro(self):
        documento = self.evento("Manipulação em São José")
        self.documento(documento, "publicada")
        noticia = self.evento("Notícia sobre SAO JOSE", fonte=2)
        for termo in ("são josé", "SAO JOSE", " sao jose "):
            grupos = {g["grupo"]: [i["id"] for i in g["itens"]]
                      for g in painel.buscar(self.conexao, termo)["grupos"]}
            self.assertEqual(grupos, {"cidades": [2], "documentos": [documento], "noticias": [noticia]})

    def test_busca_trata_curingas_e_aspas_como_texto(self):
        self.evento("Alta de 10% no ano", fonte=2)
        self.assertEqual(painel.buscar(self.conexao, "10%")["total"], 1)
        for termo in ("%%", "__", "'; DROP TABLE eventos; --", "\\"):
            self.assertEqual(painel.buscar(self.conexao, termo)["total"], 0)

    # --- Filtros e ficha ---

    def test_filtros_da_lista(self):
        self.evento("Rede B abre em São José (SC)", fonte=2)
        self.evento("Portaria nova", nota=5)
        with psycopg.connect(autocommit=True) as conexao:
            ligacoes.atualizar(conexao, CATALOGO)
            classificacao.atualizar(conexao, CATALOGO)
        casos = {
            "fonte=2": 1, "fonte=1": 1, "pais=US": 1, "uf=SC": 1, "uf=SP": 0, "cidade=2": 1,
            "concorrente=2": 1, "validacao=nao_verificado": 2, "validacao=confirmado": 0,
            f"busca={quote('sao jose')}": 1, "categoria=regulatorio": 1, "pais=US&uf=SC&fonte=2": 1,
        }
        for filtro, total in casos.items():
            with self.subTest(filtro):
                self.assertEqual(self.obter(f"/api/eventos?{filtro}")["total"], total)
        opcoes = self.obter("/api/filtros")
        self.assertEqual([c["nome"] for c in opcoes["cidades"]], ["São José"])
        self.assertEqual([c["nome"] for c in opcoes["concorrentes"]], ["Rede B"])

    def verificar(self, evento, situacao, nota=""):
        status, _, corpo = pedir(f"/api/eventos/{evento}/verificacao",
                                 {"situacao": situacao, "nota": nota})
        return status, json.loads(corpo)

    def test_verificacao_e_gravada_com_observacao_e_historico(self):
        evento = self.evento("Rede B anuncia loja")
        self.assertEqual(self.verificar(evento, "divergente", "  O site   diz outra data. ")[0], 200)
        ficha = self.obter(f"/api/eventos/{evento}")
        self.assertEqual((ficha["validacao"], ficha["validacao_nota"]),
                         ("divergente", "O site diz outra data."))
        self.assertTrue(ficha["validacao_em"])
        # Conferir não muda o que a fonte publicou.
        self.assertIsNone(ficha["atualizado_em"])
        self.assertEqual(self.verificar(evento, "confirmado")[0], 200)
        self.assertEqual(self.verificar(evento, "nao_verificado", "sobra")[0], 200)
        ficha = self.obter(f"/api/eventos/{evento}")
        self.assertEqual([ficha[c] for c in ("validacao", "validacao_nota", "validacao_em")],
                         ["nao_verificado", None, None])
        self.assertEqual(
            [(h["valor_anterior"], h["valor_novo"]) for h in self.obter("/api/historico")
             if h["campo"] == "validacao"],
            [("confirmado", "nao_verificado"), ("divergente", "confirmado"),
             ("nao_verificado", "divergente")])
        # A Visão Geral mostra só o que mudou entre coletas.
        self.assertEqual(self.obter("/api/historico?so_coletas=true"), [])

    def test_verificacao_recusa_o_que_nao_faz_sentido(self):
        evento = self.evento("Notícia")
        panorama = self.evento("Panorama")
        self.conexao.execute("UPDATE eventos SET tipo = 'panorama' WHERE id = %s", (panorama,))
        for situacao in ("divergente", "descartado"):
            status, corpo = self.verificar(evento, situacao, "   ")
            self.assertEqual(status, 422)
            self.assertIn("Diga", corpo["erros"][0])
        self.assertEqual(self.verificar(panorama, "confirmado")[0], 422)
        self.assertEqual(self.verificar(evento, "talvez")[0], 422)
        self.assertEqual(self.verificar(evento, "confirmado", "a" * 301)[0], 422)
        self.assertEqual(self.verificar(evento, "confirmado", "a\x00b")[0], 422)
        self.assertEqual(self.verificar(999, "confirmado")[0], 404)
        self.assertEqual(self.verificar(0, "confirmado")[0], 404)
        self.assertEqual(self.obter(f"/api/eventos/{evento}")["validacao"], "nao_verificado")

    def test_descartado_sai_de_todas_as_contagens(self):
        portaria = self.evento("Portaria sobre São José (SC)", nota=5)
        self.documento(portaria, "publicada")
        noticia = self.evento("Rede B abre em São José (SC)", fonte=2, nota=4)
        with psycopg.connect(autocommit=True) as conexao:
            ligacoes.atualizar(conexao, CATALOGO)

        def contagens():
            [empresa] = [c for c in self.obter("/api/concorrentes") if c["nome"] == "Rede B"]
            return (
                self.obter("/api/resumo")["eventos"], self.obter("/api/eventos")["total"],
                self.obter("/api/regulatorio")["total"], empresa["eventos"],
                sum(f["eventos"] for f in self.obter("/api/fontes")),
                [c["eventos"] for c in self.obter("/api/filtros")["cidades"]],
                self.obter("/api/painel")["indicadores"]["eventos"]["valor"])

        self.assertEqual(contagens(), (2, 2, 1, 1, 2, [2], 2))
        self.verificar(portaria, "descartado", "Documento errado.")
        self.verificar(noticia, "descartado", "Boato.")
        self.assertEqual(contagens(), (0, 0, 0, 0, 0, [], 0))
        # Continua guardado e pode ser encontrado e recuperado.
        self.assertEqual(self.obter("/api/eventos?validacao=descartado")["total"], 2)
        self.assertEqual(self.obter("/api/qualidade")["descartados"], 2)
        self.verificar(noticia, "nao_verificado")
        self.assertEqual(self.obter("/api/eventos")["total"], 1)

    def test_ficha_do_evento_mostra_origem_e_documento(self):
        evento = self.evento("Consulta", nota=4)
        self.documento(evento, "em_consulta", 20)
        ficha = self.obter(f"/api/eventos/{evento}")
        self.assertEqual((ficha["fonte"], ficha["origem"], ficha["documento"]["situacao"]),
                         ("MAPA", "oficial", "em_consulta"))
        self.assertIsNone(ficha["estudo"])
        self.assertEqual(ficha["analises"], [])

    def test_qualidade_conta_repetidos_e_sem_data(self):
        self.evento("Mesma notícia", fonte=2, url="https://e.test/a")
        self.evento("Mesma notícia", fonte=2, url="https://e.test/b")
        self.evento("Outra", fonte=2, dias=None)
        numeros = painel.qualidade(self.conexao)
        self.assertEqual((numeros["eventos"], numeros["repetidos"], numeros["sem_data"]), (3, 1, 1))

    # --- Rotas ---

    def test_rotas_respondem_com_banco_vazio(self):
        self.conexao.execute("TRUNCATE eventos, execucoes, fontes, concorrentes, redes, unidades,"
                             " municipios, briefings RESTART IDENTITY CASCADE")
        for rota in ("painel", "alertas", "mapa", "filtros", "inovacao", "comunicacao", "qualidade",
                     "catalogo", "busca?termo=nada", "eventos", "expansao", "regulatorio", "evolucao",
                     "tendencias", "comparativo", "formas", "internacional", "redes", "briefings",
                     "exportacoes", "historico", "vagas", "resumo", "fontes"):
            with self.subTest(rota):
                self.obter(f"/api/{rota}")

    def test_pedidos_invalidos_sao_recusados_sem_detalhe_tecnico(self):
        casos = {
            "busca?termo=a": 422, "busca": 422, f"busca?termo={'a' * 81}": 422,
            "busca?termo=ab%00c": 422, "painel?dias=1": 422, "painel?dias=9999": 422,
            "eventos?uf=xx": 422, "eventos?pais=Brasil": 422, "eventos?validacao=talvez": 422,
            "eventos/0": 404, "eventos/99999": 404, "eventos/abc": 422,
        }
        for rota, esperado in casos.items():
            with self.subTest(rota):
                status, _, corpo = pedir(f"/api/{rota}")
                self.assertEqual(status, esperado)
                self.assertNotRegex(corpo.decode(), r"Traceback|psycopg|SELECT")


class TestTelas(unittest.TestCase):
    def test_pagina_e_modulos_sao_entregues_e_conferidos_a_cada_visita(self):
        status, cabecalhos, corpo = pedir("/")
        self.assertEqual(status, 200)
        self.assertIn("default-src 'self'", cabecalhos["content-security-policy"])
        self.assertEqual(cabecalhos["cache-control"], "no-cache")
        # Nada pode vir de fora: a política de segurança bloquearia.
        self.assertNotRegex(corpo.decode(), r'(src|href)="https?://')
        self.assertEqual(pedir("/api/resumo")[1]["cache-control"], "no-store")

    def test_todo_modulo_importado_existe_e_exporta_o_nome(self):
        for arquivo in [ESTATICOS / "app.js", *sorted((ESTATICOS / "js").rglob("*.js"))]:
            texto = arquivo.read_text(encoding="utf-8")
            for nomes, origem in re.findall(r'import \{([^}]+)\} from "([^"]+)"', texto):
                alvo = (arquivo.parent / origem).resolve()
                with self.subTest(arquivo=arquivo.name, origem=origem):
                    self.assertTrue(alvo.is_file())
                    rota = alvo.relative_to(ESTATICOS).as_posix()
                    self.assertEqual(pedir(f"/{rota}")[0], 200)
                    exportados = alvo.read_text(encoding="utf-8")
                    for nome in filter(None, (n.strip() for n in nomes.split(","))):
                        self.assertRegex(
                            exportados,
                            rf"export (?:async )?(?:function|const|let) {re.escape(nome)}\b")
                        self.assertGreater(len(re.findall(rf"\b{re.escape(nome)}\b", texto)), 1,
                                           f"{nome} é importado e não usado")

    def test_telas_nao_montam_html_com_texto(self):
        for arquivo in [ESTATICOS / "app.js", *(ESTATICOS / "js").rglob("*.js")]:
            self.assertNotRegex(arquivo.read_text(encoding="utf-8"),
                                r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|\beval\(")

    def test_malha_do_mapa_tem_os_27_estados(self):
        malha = json.loads(pedir("/dados/brasil.json")[2])
        self.assertEqual(len(malha["estados"]), 27)
        self.assertIn("IBGE", malha["fonte"])


if __name__ == "__main__":
    unittest.main()
