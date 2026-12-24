"""Confere o Farejo em funcionamento, com os dados reais. Só lê: não grava nem coleta.

Os testes automatizados usam dados de exemplo; esta conferência olha o que está no banco agora:

    docker compose exec app python -m tests.conferencia

Termina com código 1 se algum item falhar. Aprovar tudo não prova que as fontes estejam corretas
nem que continuem no ar.
"""

import io
import json
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from urllib.parse import quote, urlencode

import psycopg
from openpyxl import load_workbook
from psycopg.rows import dict_row

from src import claude, preparar, robustez, territorio

BASE = "http://127.0.0.1:8000"
DEMORA_ACEITAVEL = 3.0  # Segundos por resposta.
PLANILHAS = ("completa", "oportunidades", "concorrentes", "expansao", "regulatorio", "tendencias",
             "briefings", "eventos")
itens: list[tuple[str, Callable[[], str]]] = []


def item(nome: str):
    """Registra uma verificação. Ela devolve um resumo ou falha com AssertionError."""
    def registrar(funcao: Callable[[], str]):
        itens.append((nome, funcao))
        return funcao
    return registrar


def baixar(caminho: str) -> bytes:
    with urllib.request.urlopen(BASE + caminho, timeout=60) as resposta:
        return resposta.read()


def api(caminho: str, **filtros):
    consulta = f"?{urlencode(filtros)}" if filtros else ""
    return json.loads(baixar(f"/api/{caminho}{consulta}"))


def sql(texto: str, *valores) -> list[tuple]:
    with psycopg.connect() as conexao:
        conexao.read_only = True
        return conexao.execute(texto, valores or None).fetchall()


def contar(texto: str, *valores) -> int:
    return sql(texto, *valores)[0][0]


def nenhum(texto: str, problema: str) -> None:
    """A consulta procura defeitos: qualquer linha encontrada é uma falha."""
    achados = sql(texto)
    assert not achados, f"{problema}: {len(achados)}, por exemplo {achados[0]}"


@item("Todas as consultas da aplicação respondem")
def rotas() -> str:
    """Percorre a lista de rotas da própria aplicação, para nenhuma nova ficar de fora."""
    exemplos = {
        "evento_id": "SELECT max(id) FROM eventos",
        "codigo": "SELECT municipio FROM unidades WHERE municipio IS NOT NULL LIMIT 1",
        "empresa_id": "SELECT min(id) FROM concorrentes",
        "lote_id": "SELECT max(id) FROM lotes",
        "briefing_id": "SELECT max(id) FROM briefings",
    }
    obrigatorios = {"/api/busca": "?termo=manipula", "/api/briefings/{briefing_id}/comparacao": None}
    lidas, sem_dado, mais_lenta = 0, [], (0.0, "")
    for rota, metodos in json.loads(baixar("/openapi.json"))["paths"].items():
        if "get" not in metodos or ".xlsx" in rota or ".{formato}" in rota:
            continue  # Os arquivos têm uma verificação própria.
        caminho = rota
        for nome, consulta in exemplos.items():
            if f"{{{nome}}}" in caminho:
                valor = contar(consulta)
                caminho = caminho.replace(f"{{{nome}}}", str(valor)) if valor else None
                break
        if caminho is None or obrigatorios.get(rota, "") is None:
            sem_dado.append(rota)
            continue
        inicio = time.monotonic()
        json.loads(baixar(caminho + obrigatorios.get(rota, "")))
        demora = time.monotonic() - inicio
        assert demora < DEMORA_ACEITAVEL, f"{caminho} levou {demora:.1f} s"
        mais_lenta = max(mais_lenta, (demora, caminho))
        lidas += 1
    resumo = f"{lidas} rotas; a mais lenta, {mais_lenta[1]}, levou {mais_lenta[0]:.2f} s"
    return resumo + (f"; sem dado para testar: {', '.join(sem_dado)}" if sem_dado else "")


@item("Cada acontecimento tem fonte, endereço e data de coleta")
def rastreabilidade() -> str:
    nenhum("SELECT id, url FROM eventos WHERE url !~ '^https?://' OR btrim(titulo) = ''"
           " OR coletado_em > now()", "Eventos sem endereço, sem título ou com coleta no futuro")
    nenhum("SELECT id, nome FROM fontes WHERE url !~ '^https?://' OR (ativa AND metodo IS NULL)",
           "Fontes sem endereço ou sem método")
    nenhum("SELECT id, nome FROM produtos WHERE url !~ '^https?://'", "Produtos sem endereço")
    nenhum("SELECT s.nome, s.titulo FROM series s LEFT JOIN fontes f ON f.id = s.fonte_id"
           " WHERE f.id IS NULL OR btrim(s.metodologia) = ''", "Séries sem fonte ou método")
    return f"{contar('SELECT count(*) FROM eventos')} eventos e {contar('SELECT count(*) FROM series')} séries"


@item("Não há acontecimentos repetidos")
def repetidos() -> str:
    nenhum("SELECT fonte_id, url, titulo, count(*) FROM eventos WHERE tipo = 'acontecimento'"
           " GROUP BY 1, 2, 3 HAVING count(*) > 1", "Mesma fonte, endereço e título")
    nenhum("SELECT lower(nome), count(*) FROM concorrentes GROUP BY 1 HAVING count(*) > 1",
           "Empresas repetidas")
    parecidos = api("qualidade")["repetidos"]
    return f"nenhum idêntico; {parecidos} texto publicado pelo site em dois endereços"


@item("Documentos oficiais têm natureza, situação e órgão")
def documentos() -> str:
    nenhum("SELECT e.id, e.titulo FROM documentos d JOIN eventos e ON e.id = d.evento_id"
           " WHERE d.situacao IS NULL OR d.natureza IS NULL OR d.orgao IS NULL OR d.regra IS NULL",
           "Documentos sem classificação")
    nenhum("SELECT evento_id, prazo_em FROM documentos WHERE situacao = 'vigente'"
           " AND natureza IN ('consulta_publica', 'proposta')", "Propostas tratadas como vigentes")
    return ", ".join(f"{total} {nome}" for nome, total in
                     sql("SELECT situacao, count(*) FROM documentos GROUP BY 1 ORDER BY 2 DESC"))


@item("Estudos têm referência verificável")
def estudos() -> str:
    nenhum("SELECT evento_id, pmid FROM estudos WHERE coalesce(pmid, doi) IS NULL"
           " OR (pmid IS NOT NULL AND pmid !~ '^[0-9]+$') OR (doi IS NOT NULL AND doi !~ '^10\\.')"
           " OR evidencia IS NULL", "Estudos sem PMID, DOI ou tipo de evidência")
    return f"{contar('SELECT count(*) FROM estudos')} estudos"


@item("Os números da tela conferem com o banco")
def numeros() -> str:
    eventos = contar("SELECT count(*) FROM eventos WHERE tipo = 'acontecimento'"
                     " AND validacao <> 'descartado'")
    assert api("eventos", limite=1)["total"] == eventos, "Total de eventos diferente"
    registros = contar("SELECT count(*) FROM estabelecimentos WHERE situacao = 'ativo'")
    assert api("estabelecimentos", limite=1)["total"] == registros, "Total do MAPA diferente"
    mapa = api("mapa")
    for campo, propria, situacao in (("proprias", True, "aberta"), ("rivais", False, "aberta"),
                                     ("anunciadas", False, "anunciada")):
        no_banco = contar(
            "SELECT count(*) FROM unidades u JOIN redes r ON r.nome = u.rede"
            " WHERE minha(r.nome) = %s AND u.situacao = %s AND u.municipio IS NOT NULL",
            propria, situacao)
        no_mapa = sum(cidade[campo] for cidade in mapa["cidades"])
        assert no_mapa == no_banco, f"{campo}: mapa mostra {no_mapa}, banco tem {no_banco}"
    for rede in api("redes"):
        abertas = contar("SELECT count(*) FROM unidades WHERE rede = %s AND situacao = 'aberta'",
                         rede["nome"])
        assert (rede["abertas"] or 0) == abertas, f"{rede['nome']}: {rede['abertas']} e {abertas}"
    return f"{eventos} eventos, {registros} registros do MAPA e as lojas do mapa e de cada rede"


@item("As respostas da tela inicial batem com o banco")
def mercado() -> str:
    """Refaz as contas por outro caminho e confere que nenhum número aparece sem apoio."""
    respostas = {r["chave"]: r for r in api("mercado")}
    assert len(respostas) == 6, f"São {len(respostas)} respostas, e não seis"
    for r in respostas.values():
        if r["falta"]:
            assert r["valor"] is None, f"{r['pergunta']} mostra número sem ter dado"
        else:
            vazios = [c for c in ("conclusao", "comparacao", "fonte", "limite", "lido_em") if not r[c]]
            assert not vazios, f"{r['pergunta']} sem {', '.join(vazios)}"
    for chave, situacao in (("lideranca", "aberta"), ("anunciadas", "anunciada")):
        esperado = dict(sql("SELECT rede, count(*) FROM unidades WHERE situacao = %s GROUP BY 1", situacao))
        assert {s["nome"]: s["valor"] for s in respostas[chave]["serie"]} == esperado, chave
    clinicas = sql("SELECT sum(clinicas_antes), sum(clinicas) FROM municipios"
                   " WHERE clinicas_antes IS NOT NULL AND clinicas IS NOT NULL")[0]
    assert [s["valor"] for s in respostas["demanda"]["serie"]] in ([], [*clinicas]), "clínicas"
    if serie := respostas["entradas"]["serie"]:
        # A tela Análises conta as mesmas aberturas em outra função.
        anos = {str(a["ano"]): a["redes"] + a["veterinarias"] for a in api("evolucao")["aberturas"]}
        assert all(anos[s["nome"]] == s["valor"] for s in serie), "aberturas por ano"
    sem = [r["pergunta"] for r in respostas.values() if r["falta"]]
    return f"{6 - len(sem)} de 6 com dado" + (f"; sem dado: {', '.join(sem)}" if sem else "")


@item("As publicações das empresas batem com o que foi lido")
def publicacoes() -> str:
    """Pega o erro em que uma empresa publicava e a tela mostrava zero."""
    resumo = []
    for empresa in api("comunicacao")["empresas"]:
        lidas = contar("SELECT count(DISTINCT p.endereco) FROM publicacoes p JOIN fontes f"
                       " ON f.id = p.fonte_id WHERE f.concorrente_id = %s AND f.ativa"
                       " AND p.publicado_em >= CURRENT_DATE - 365", empresa["id"])
        guardadas = contar("SELECT count(DISTINCT e.url) FROM eventos e JOIN fontes f"
                           " ON f.id = e.fonte_id WHERE f.concorrente_id = %s AND f.ativa"
                           " AND f.metodo = 'feed' AND e.tipo = 'acontecimento'"
                           " AND e.publicado_em >= CURRENT_DATE - 364", empresa["id"])
        mostradas = empresa["publicacoes_em_um_ano"]
        assert (mostradas or 0) == lidas, f"{empresa['nome']}: tela {mostradas}, lidas {lidas}"
        assert lidas >= guardadas, f"{empresa['nome']}: {guardadas} guardadas e só {lidas} contadas"
        if mostradas is not None:
            resumo.append(f"{empresa['nome']} {mostradas}")
    return ", ".join(resumo) or "nenhuma empresa com canal que mostre datas"


@item("As páginas vigiadas têm texto, e cada mudança tem o seu acontecimento")
def paginas_vigiadas() -> str:
    nenhum("SELECT url FROM paginas WHERE array_length(regexp_split_to_array("
           "array_to_string(linhas, ' '), '\\s+'), 1) < 40", "páginas quase vazias")
    nenhum("SELECT m.id FROM mudancas_pagina m WHERE jsonb_array_length(m.trechos) = 0 OR NOT EXISTS"
           " (SELECT 1 FROM eventos e WHERE e.hash_dedup = m.hash_dedup)", "mudanças sem trecho ou acontecimento")
    dados = api("paginas")
    assert len(dados["paginas"]) == contar(
        "SELECT count(*) FROM paginas p JOIN concorrentes c ON c.id = p.empresa_id WHERE c.ativo")
    return f"{len(dados['paginas'])} páginas, {contar('SELECT count(*) FROM mudancas_pagina')} mudanças"


@item("Cada oportunidade tem prova, ação e um destino que abre")
def oportunidades() -> str:
    dados = api("oportunidades")
    regras = {r["chave"] for r in dados["regras"]}
    for i in dados["itens"]:
        assert i["regra"] in regras and i["sinal"] and i["prova"] and i["acao"], i["chave"]
        for tela, rota in (("#evento?id=", "eventos/"), ("#cidade?codigo=", "cidades/")):
            if i["destino"].startswith(tela):
                api(rota + i["destino"].removeprefix(tela))
    chaves = [i["chave"] for i in dados["itens"]]
    assert len(chaves) == len(set(chaves)), "oportunidade repetida"
    # Conferida por outro caminho: contagem direta no banco.
    lojas = contar("SELECT count(*) FROM unidades u WHERE u.situacao = 'anunciada' AND NOT minha(u.rede)"
                   " AND EXISTS (SELECT 1 FROM unidades p WHERE p.municipio = u.municipio"
                   " AND minha(p.rede) AND p.situacao = 'aberta')")
    assert lojas == sum(i["regra"] == "loja" and i["ativo"] for i in dados["itens"]), "lojas anunciadas"
    return f"{len(chaves)} oportunidades, {dados['totais']['avaliar']} para avaliar"


@item("As contas de cada leitura fecham")
def leituras() -> str:
    nenhum("SELECT id, fonte_id FROM execucoes WHERE itens_lidos IS NOT NULL"
           " AND itens_lidos < itens_novos + coalesce(itens_repetidos, 0)",
           "Mais itens guardados do que lidos")
    fontes = [f for f in api("fontes") if f["itens_lidos"] is not None]
    return ", ".join(f"{sum(f[campo] or 0 for f in fontes)} {nome}" for campo, nome in (
        ("itens_lidos", "lidos"), ("itens_novos", "novos"), ("itens_repetidos", "já guardados"),
        ("itens_descartados", "descartados")))


@item("A aplicação não entra no banco como administrador")
def usuario_comum() -> str:
    nome, poderes = sql("SELECT rolname, rolsuper OR rolcreatedb OR rolcreaterole FROM pg_roles"
                        " WHERE rolname = current_user")[0]
    assert not poderes, f"{nome} tem poderes de administrador"
    assert not contar("SELECT has_schema_privilege('public', 'CREATE')::int"), "Pode criar tabelas"
    return f"usuário {nome}"


@item("Nenhum CPF guardado")
def sem_cpf() -> str:
    """Olha todas as colunas de texto. Mostra só onde está, nunca o número."""
    colunas = sql("SELECT table_name, column_name FROM information_schema.columns"
                  " WHERE table_schema = 'public' AND data_type IN ('text', 'jsonb', 'ARRAY')")
    for tabela, coluna in colunas:
        achados = contar(f'SELECT count(*) FROM "{tabela}" WHERE "{coluna}"::text'
                         r" ~ '(^|[^0-9.])[0-9]{3}\.[0-9]{3}\.[0-9]{3}-[0-9]{2}($|[^0-9])'")
        assert not achados, f"{achados} em {tabela}.{coluna}"
    return f"{len(colunas)} colunas de texto conferidas"


@item("O índice de cidades é reproduzível")
def indice() -> str:
    primeira, segunda = api("expansao"), api("expansao")
    assert primeira == segunda, "Duas leituras seguidas deram resultados diferentes"
    cidades = primeira["novas"]
    assert cidades, "Nenhuma cidade no ranking"
    posicoes = [cidade["posicao"] for cidade in cidades]
    assert posicoes == sorted(posicoes), "Ranking fora de ordem"
    notas = [cidade["indice"] for cidade in cidades]
    assert notas == sorted(notas, reverse=True) and 0 <= min(notas) and max(notas) <= 100, notas
    with psycopg.connect(row_factory=dict_row) as conexao:
        quadro = territorio.carregar(conexao)
    assert robustez.ordenar(quadro, quadro.pesos) == [c["codigo"] for c in cidades], (
        "A ordem da tela difere da nota exata")
    return f"{len(cidades)} cidades no ranking e {len(primeira['adensar'])} para reforçar"


@item("A firmeza do ranking bate com o ranking")
def firmeza() -> str:
    ranking, f = api("expansao")["novas"], api("expansao/firmeza")
    cidades = f["cidades"]
    assert [c["codigo"] for c in cidades] == [c["codigo"] for c in ranking], "Listas diferentes"
    for chave, vagas in (("primeiro", 1), ("entre_5", 5), ("entre_10", f["topo"])):
        soma = sum(c[chave] for c in cidades)
        # Cada cidade é arredondada em uma casa: a folga é de 0,05 por cidade.
        assert abs(soma - 100 * min(vagas, len(cidades))) <= 0.05 * len(cidades) + 0.01, (chave, soma)
    fora = [c["nome"] for c in cidades if not 1 <= c["de"] <= c["ate"] <= len(cidades)]
    assert not fora, f"Faixa impossível: {fora}"
    for criterio in f["criterios"]:
        posicoes = sorted(c["sem"][criterio] for c in cidades)
        assert posicoes == list(range(1, len(cidades) + 1)), f"Posições repetidas sem {criterio}"
    firmes = sum(c["leitura"] == "firme" for c in cidades)
    return f"{f['sorteios']} sorteios, {firmes} cidades firmes no topo"


@item("Cada filtro devolve só o que promete")
def filtros() -> str:
    opcoes = api("filtros")
    todos = api("eventos", limite=1)["total"]
    provas = [({"categoria": c["categoria"]}, lambda e, v: e["categoria"] == v)
              for c in api("resumo")["categorias"]]
    provas += [({"pais": pais}, lambda e, v: e["pais"] == v) for pais in opcoes["paises"]]
    provas += [({"relevancia": n}, lambda e, v: (e["relevancia"] or 0) >= v) for n in range(1, 6)]
    provas += [({"area": a}, lambda e, v: v in e["areas"]) for a in ("regulatorio", "expansao")]
    provas += [({"validacao": v}, lambda e, v: e["validacao"] == v)
               for v in ("nao_verificado", "confirmado", "divergente", "descartado")]
    provas += [({"situacao": "novos"}, lambda e, _: not e["exportado_em"]),
               ({"situacao": "exportados"}, lambda e, _: bool(e["exportado_em"]))]
    provas += [({"tema": t}, lambda e, v: v in str(e["temas"]))
               for (t,) in sql("SELECT DISTINCT tema FROM evento_temas LIMIT 5")]
    for filtro, vale in provas:
        [valor] = filtro.values()
        resposta = api("eventos", limite=100, **filtro)
        errados = [e["id"] for e in resposta["itens"] if not vale(e, valor)]
        assert not errados, f"{filtro} trouxe o evento {errados[0]}"
        # Os descartados não entram no total da tela.
        assert resposta["total"] <= todos or valor == "descartado", filtro
    for fonte in opcoes["fontes"]:
        total = api("eventos", limite=1, fonte=fonte["id"])["total"]
        assert total == fonte["eventos"], f"Fonte {fonte['nome']}: {total} e {fonte['eventos']}"
    for cidade in opcoes["cidades"]:
        total = api("eventos", limite=1, cidade=cidade["codigo"])["total"]
        assert total == cidade["eventos"], f"Cidade {cidade['nome']}"
    for empresa in opcoes["concorrentes"]:
        no_banco = contar("SELECT count(*) FROM evento_empresas l JOIN eventos e ON e.id = l.evento_id"
                          " WHERE l.empresa_id = %s AND e.tipo = 'acontecimento'"
                          " AND e.validacao <> 'descartado'", empresa["id"])
        assert api("eventos", limite=1, concorrente=empresa["id"])["total"] == no_banco, empresa
    juntos = api("eventos", limite=100, categoria="regulatorio", relevancia=3, dias=365)
    assert all(e["categoria"] == "regulatorio" and e["relevancia"] >= 3 for e in juntos["itens"])
    paginas = [e["id"] for p in range(0, todos, 25) for e in
               api("eventos", limite=25, pular=p)["itens"]]
    assert len(paginas) == len(set(paginas)) == todos, "A paginação perde ou repete eventos"
    quantos = len(provas) + sum(len(opcoes[c]) for c in ("fontes", "cidades", "concorrentes"))
    return f"{quantos} filtros, um combinado e a paginação inteira"


@item("A busca encontra cada tipo de registro")
def busca() -> str:
    alvos = {
        "empresa": "SELECT nome FROM concorrentes WHERE ativo ORDER BY id DESC LIMIT 1",
        "cidade": "SELECT nome FROM municipios WHERE codigo = (SELECT min(municipio) FROM unidades)",
        "notícia": "SELECT titulo FROM eventos WHERE tipo = 'acontecimento' AND categoria = 'mercado'"
                   " ORDER BY id LIMIT 1",
        "documento": "SELECT e.titulo FROM documentos JOIN eventos e ON e.id = evento_id"
                     " ORDER BY e.id LIMIT 1",
        "estudo": "SELECT e.titulo FROM estudos JOIN eventos e ON e.id = evento_id ORDER BY e.id LIMIT 1",
        "fonte": "SELECT nome FROM fontes WHERE ativa ORDER BY id LIMIT 1",
        "briefing": "SELECT titulo FROM briefings ORDER BY id LIMIT 1",
    }
    achados, vazios = [], []
    for tipo, consulta in alvos.items():
        linha = sql(consulta)
        if not linha:
            vazios.append(tipo)
            continue
        termo = linha[0][0][:60].strip()
        for escrita in (termo, termo.upper()):
            resposta = api("busca", termo=escrita)
            assert resposta["total"], f"{tipo}: nada para “{escrita}”"
            assert termo.casefold() in json.dumps(resposta, ensure_ascii=False).casefold(), (
                f"{tipo}: “{termo}” não está entre os resultados")
        achados.append(tipo)
    assert api("busca", termo="São Paulo")["total"] == api("busca", termo="sao paulo")["total"], (
        "O acento mudou o resultado")
    assert api("busca", termo="zzqxw")["total"] == 0
    return ", ".join(achados) + (f"; sem registro para testar: {', '.join(vazios)}" if vazios else "")


@item("As planilhas abrem, têm dados e nenhuma fórmula")
def planilhas() -> str:
    abas = linhas = links = 0
    for nome in PLANILHAS:
        livro = load_workbook(io.BytesIO(baixar(f"/api/planilhas/{nome}.xlsx")))
        for aba in livro:
            abas += 1
            linhas += aba.max_row
            assert aba.max_row > 1, f"{nome}/{aba.title} está vazia"
            for celula in (c for linha in aba.iter_rows() for c in linha):
                assert celula.data_type != "f", f"Fórmula em {nome}/{aba.title}!{celula.coordinate}"
                assert celula.data_type != "e", f"Erro em {nome}/{aba.title}!{celula.coordinate}"
                if celula.hyperlink and celula.hyperlink.target:
                    links += 1
                    assert celula.hyperlink.target.startswith(("http://", "https://")), celula
        if nome == "eventos":
            total = api("eventos", limite=1)["total"]
            maior = max(sum(t.ref.count(":") and _altura(t.ref) for t in aba.tables.values())
                        for aba in livro)
            assert maior == total, f"A planilha tem {maior} eventos e a tela, {total}"
    return f"{len(PLANILHAS)} arquivos, {abas} abas, {linhas} linhas e {links} links"


def _altura(intervalo: str) -> int:
    """Linhas de dados de uma tabela 'A5:K109', sem o cabeçalho."""
    primeira, ultima = ("".join(filter(str.isdigit, ponta)) for ponta in intervalo.split(":"))
    return int(ultima) - int(primeira)


@item("O battlecard da cidade sai em PDF e planilha")
def battlecard() -> str:
    codigo, cidade = sql("SELECT codigo, nome FROM municipios WHERE codigo = (SELECT municipio FROM"
                         " unidades WHERE municipio IS NOT NULL GROUP BY 1 ORDER BY count(*) DESC,"
                         " 1 LIMIT 1)")[0]
    assert baixar(f"/api/cidades/{codigo}/battlecard.pdf").startswith(b"%PDF-")
    load_workbook(io.BytesIO(baixar(f"/api/cidades/{codigo}/battlecard.xlsx")))
    return cidade


@item("Análises citam só eventos existentes e guardam o original")
def analises() -> str:
    nenhum("SELECT i.id, r FROM insights i, jsonb_array_elements(to_jsonb(i.referencias)) r"
           " WHERE r::text ~ '^[0-9]+$' AND NOT EXISTS"
           " (SELECT 1 FROM eventos e WHERE e.id = r::text::bigint)", "Citação inexistente")
    nenhum("SELECT id, titulo FROM briefings WHERE json_original IS NULL", "Briefing sem original")
    total = contar("SELECT count(*) FROM briefings")
    return f"{total} briefings" if total else "nenhum briefing importado ainda"


@item("Falhas de coleta ficam registradas")
def coletas() -> str:
    nenhum("SELECT id, fonte_id FROM execucoes WHERE status = 'falha'"
           " AND coalesce(btrim(mensagem_erro), '') = ''", "Falha sem motivo")
    nenhum("SELECT id, tipo FROM rodadas WHERE status = 'em_andamento'"
           " AND iniciada_em < now() - interval '1 hour'", "Coleta aberta há mais de uma hora")
    com_falha = [f["nome"] for f in api("fontes") if f["status"] != "sucesso"]
    ultima = api("operacao")["coleta"]
    return f"última em {(ultima or 'nunca')[:16]}; " + (
        f"com problema: {', '.join(com_falha)}" if com_falha else "todas as fontes responderam")


@item("Condições de cada rede têm trecho, fonte e data, e estão mesmo na página")
def condicoes() -> str:
    total = faltas = 0
    with psycopg.connect(row_factory=dict_row) as conexao:
        for empresa in conexao.execute("SELECT id, nome FROM concorrentes WHERE ativo").fetchall():
            ficha = api(f"empresas/{empresa['id']}")["perfil"]
            lidas = conexao.execute("SELECT url, linhas FROM paginas WHERE empresa_id = %s",
                                    (empresa["id"],)).fetchall()
            sem_espacos = {p["url"]: "".join("".join(p["linhas"]).split()) for p in lidas}
            for prova in [*ficha["posicionamento"], *(p for c in ficha["condicoes"] for p in c["provas"])]:
                total += 1
                assert prova["fonte"] and prova["url"] and prova["data"], f"{empresa['nome']}: {prova}"
                if prova["citacao"]:
                    trecho = "".join(prova["texto"].rstrip("…").split())
                    assert trecho in sem_espacos[prova["url"]], f"{empresa['nome']}: {prova['texto']}"
            for condicao in ficha["condicoes"]:
                assert bool(condicao["provas"]) != bool(condicao["falta"]), condicao
                faltas += not condicao["provas"]
    return f"{total} provas conferidas; {faltas} itens não informados"


@item("A ligação com o Claude só lê e mostra os mesmos números")
def ligacao() -> str:
    usuario = {"u": preparar.USUARIO_DO_CLAUDE}
    with psycopg.connect(row_factory=dict_row) as conexao:
        papel = conexao.execute("SELECT * FROM pg_roles WHERE rolname = %(u)s", usuario).fetchone()
        if papel is None or not papel["rolcanlogin"]:
            return "desligada, por falta de CLAUDE_DB_PASSWORD no .env"
        poderes = [p for p in ("rolsuper", "rolcreatedb", "rolcreaterole", "rolreplication",
                               "rolbypassrls") if papel[p]]
        assert not poderes, f"Poderes demais: {poderes}"
        gravaveis = conexao.execute(
            "SELECT relname FROM pg_class WHERE relnamespace = 'public'::regnamespace AND relkind = 'r'"
            " AND has_table_privilege(%(u)s, oid, 'INSERT, UPDATE, DELETE, TRUNCATE')", usuario
        ).fetchall()
        assert not gravaveis, f"Pode gravar em {gravaveis}"
    resposta = json.loads(claude.cidades(limite=5).split("<dados_coletados>\n")[1].rsplit("\n", 1)[0])
    tela = [(c["nome"], c["indice"]) for c in api("expansao")["novas"][:5]]
    assert [(c["nome"], c["indice"]) for c in resposta["para_investigar"]] == tela, "Números diferentes"
    return "usuário sem gravação e ranking igual ao da tela"


@item("Pedidos inválidos são recusados sem detalhe técnico")
def recusas() -> str:
    casos = {"/api/eventos?categoria=inventada": 422, "/api/eventos?limite=100000": 422,
             "/api/eventos/999999999": 404, "/api/cidades/0": 404, "/api/empresas/999999999": 404,
             f"/api/busca?termo={quote(' ')}": 422, "/api/planilhas/outra.xlsx": 422,
             "/api/briefings/999999999": 404, "/.env": 404, "/../.env": 404}
    for caminho, esperado in casos.items():
        try:
            baixar(caminho)
            codigo, corpo = 200, ""
        except urllib.error.HTTPError as erro:
            codigo, corpo = erro.code, erro.read().decode(errors="replace")
        assert codigo == esperado, f"{caminho} devolveu {codigo}, e não {esperado}"
        assert not any(p in corpo for p in ("Traceback", "psycopg", "SELECT ")), caminho
    return f"{len(casos)} casos"


def principal() -> int:
    falhas = 0
    for nome, funcao in itens:
        try:
            print(f"OK     {nome}: {funcao()}")
        except Exception as erro:  # Um item com problema não pode esconder os seguintes.
            falhas += 1
            print(f"FALHA  {nome}: {type(erro).__name__}: {erro}")
    print(f"\n{len(itens) - falhas} de {len(itens)} itens aprovados.")
    return 1 if falhas else 0


if __name__ == "__main__":
    sys.exit(principal())
