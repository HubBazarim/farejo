"""Tira da cópia temporária do banco só o que a vitrine pode mostrar.

Quem chama é o vitrine/gerar.py, que cria a cópia antes e a apaga depois. Roda no contêiner
'testes' e devolve um JSON pela saída padrão. Nunca abre o banco de verdade para gravar.
"""

import base64
import hashlib
import json
import os
import re
import sys
from concurrent.futures import ProcessPoolExecutor
from functools import cache
from urllib.parse import quote

import psycopg

BASE = "farejo_vitrine"
# Vazio é o setor inteiro. As outras são as redes com lista de lojas, sem a qual não há ranking.
VISOES = (None, "Fórmula Animal", "DrogaVET", "Up + Vet", "Vet Fórmula")

# Titular de marca ou patente só aparece quando é empresa.
EMPRESA = r"\m(LTDA|S\.?\s?A\.?|INC|A/S|EIRELI|LLC|GMBH|CORP|UNIVERSIDADE|FUNDA[ÇC][ÃA]O)(\M|\.|$)"
LIMPEZA = (
    # Textos de terceiros. Os panoramas ficam: são contas do próprio Farejo.
    "UPDATE eventos SET conteudo = NULL WHERE tipo <> 'panorama'",
    # Título que cita uma pessoa.
    "DELETE FROM eventos WHERE titulo LIKE 'Na ABF Expo, Pet de TODOS apresenta%'",
    "UPDATE estudos SET autores = '{}', instituicao = NULL, objetivo = NULL, metodologia = NULL,"
    " resultados = NULL, conclusao = NULL, limitacoes = NULL",
    f"UPDATE processos_inpi SET titulares = NULL WHERE titulares !~* '{EMPRESA}'",
    # Os panoramas antigos foram escritos para a empresa escolhida na época.
    "DELETE FROM eventos WHERE tipo = 'panorama' AND id NOT IN"
    " (SELECT max(id) FROM eventos WHERE tipo = 'panorama' GROUP BY titulo)",
    # O que a pessoa fez no Farejo dela.
    "UPDATE eventos SET validacao = 'nao_verificado', validacao_nota = NULL, validacao_em = NULL,"
    " exportado_em = NULL",
    "TRUNCATE briefings, insights, resumos, lotes, lote_eventos, oportunidades, vagas CASCADE",
    "DELETE FROM historico WHERE tabela NOT IN ('unidades', 'produtos', 'redes', 'documentos',"
    " 'normas', 'estabelecimentos', 'municipios', 'indicadores', 'escassez')",
    "DELETE FROM rodadas WHERE tipo <> 'coleta'",
)

SIMPLES = (
    "resumo", "mercado", "painel", "oportunidades", "alertas", "mapa", "inovacao",
    "comunicacao", "qualidade", "catalogo", "filtros", "briefings", "concorrentes", "fontes",
    "expansao", "expansao/firmeza", "comparativo", "formas", "regulatorio", "internacional",
    "evolucao", "redes", "paginas", "indicadores", "minha-empresa", "historico?limite=200",
    "portfolio?grupo=produto&limite=2000",
    *(f"{rota}?dias={dias}" for rota, lista in (("painel", (7, 30, 90)), ("tendencias", (30, 60, 90)))
      for dias in lista),
)
# Campos que nunca podem sair preenchidos, em nenhuma resposta.
VAZIOS = {"autores", "instituicao", "trecho", "resumo_materia", "validacao_nota", "validacao_em",
          "nota", "decidida_em", "exportado_em", "cnpj", "razao_social"}
PADROES = {
    "e-mail": r"[\w.+-]+@[\w-]+\.\w{2,}",
    "CPF": r"\b\d{3}\.\d{3}\.\d{3}-\d{2}\b",
    "telefone": r"\(\d{2}\)\s?9?\d{4}-\d{4}",
    "caminho do computador": r"[A-Za-z]:\\\\?Users",
}


def problemas(chave: str, valor, campo: str = "") -> list[str]:
    """Segunda barreira: confere cada resposta depois da limpeza do banco."""
    if isinstance(valor, dict):
        if valor.get("registro") and valor.get("nome") and not valor.get("empresa"):
            return [f"{chave}: nome de farmácia fora das redes"]
        # Fora da API de eventos, 'nota' é texto fixo do Farejo; nas oportunidades, é de quem usa.
        achados = [f"{chave}: campo {k} preenchido" for k, v in valor.items()
                   if k in VAZIOS and v and (k != "nota" or chave.startswith("oportunidades"))]
        return achados + [p for k, v in valor.items() for p in problemas(chave, v, k)]
    if isinstance(valor, list):
        return [p for v in valor for p in problemas(chave, v, campo)]
    if isinstance(valor, str) and not valor.startswith("http"):
        return [f"{chave}: {nome} em {campo}" for nome, p in PADROES.items() if re.search(p, valor)]
    return []


def guardar_primeira(funcao):
    """Repete a primeira resposta, sem olhar os argumentos."""
    feitas = []

    def repetir(*argumentos, **nomeados):
        if not feitas:
            feitas.append(funcao(*argumentos, **nomeados))
        return feitas[0]
    return repetir


def gerar(posicao: int) -> dict:
    visao, banco = VISOES[posicao], f"{BASE}_{posicao}"
    os.environ["PGDATABASE"] = banco
    from src import main
    from src.coleta import trocar_empresa
    from tests.apoio import pedir

    # A troca refaz as notas a partir dos textos; por isso a limpeza vem depois.
    trocar_empresa(visao)
    with psycopg.connect() as conexao:
        for comando in LIMPEZA:
            conexao.execute(comando)
        cidades = {c for c, in conexao.execute("SELECT codigo FROM municipios WHERE clinicas IS NOT NULL")}
        ids = [i for i, in conexao.execute("SELECT id FROM eventos ORDER BY id")]
        rotulos = dict(conexao.execute(
            "SELECT e.id, CASE WHEN d.evento_id IS NOT NULL THEN 'documentos'"
            " WHEN s.evento_id IS NOT NULL THEN 'estudos' ELSE 'noticias' END FROM eventos e"
            " LEFT JOIN documentos d ON d.evento_id = e.id LEFT JOIN estudos s ON s.evento_id = e.id"))

    def ler(caminho: str):
        situacao, _, corpo = pedir(f"/api/{caminho}")
        if situacao != 200:
            raise RuntimeError(f"{caminho} respondeu {situacao}")
        return json.loads(corpo)

    saida = {caminho: ler(caminho) for caminho in SIMPLES}

    # Só as redes com retrato pronto podem ser escolhidas.
    escolha = saida["minha-empresa"]
    escolha["definida"] = True
    escolha["escolhida_em"] = None
    escolha["opcoes"] = [o for o in escolha["opcoes"] if o["nome"] in VISOES]

    empresas = {e["id"]: e for e in saida["concorrentes"] + saida["comparativo"]["empresas"]}
    for numero in empresas:
        saida[f"empresas/{numero}"] = ler(f"empresas/{numero}")
        saida[f"portfolio?empresa={numero}&limite=2000"] = ler(f"portfolio?empresa={numero}&limite=2000")
        saida[f"paginas?empresa={numero}"] = ler(f"paginas?empresa={numero}")

    # Lista de eventos: os itens, as duas ordens e quem passa em cada filtro, como a API responde.
    itens: dict[int, dict] = {}

    def listar(filtro: str) -> list[int]:
        achados: list[int] = []
        while True:
            pagina = ler(f"eventos?limite=100&pular={len(achados)}&{filtro}")
            itens.update((e["id"], e | {"trecho": None}) for e in pagina["itens"])
            achados += [e["id"] for e in pagina["itens"]]
            if len(achados) >= pagina["total"] or not pagina["itens"]:
                return achados

    opcoes = saida["filtros"]
    # A API só devolve panoramas quando pedidos: cada filtro é lido nos dois tipos.
    dois = lambda filtro: listar(filtro) + listar(f"{filtro}&tipo=panorama")  # noqa: E731
    valores = {
        "categoria": main.Categoria.__args__, "area": main.Area.__args__,
        "relevancia": (2, 3, 4), "dias": (7, 30, 90),
        "concorrente": [c["id"] for c in opcoes["concorrentes"]],
        "fonte": [f["id"] for f in opcoes["fontes"]], "pais": opcoes["paises"],
        "cidade": [c["codigo"] for c in opcoes["cidades"]],
        "uf": sorted({c["uf"] for c in opcoes["cidades"]}),
        "tema": [t["nome"] for t in saida["catalogo"]["temas"]],
    }
    eventos = {
        "ordens": {o: {t: listar(f"ordem={o}&tipo={t}") for t in ("acontecimento", "panorama")}
                   for o in ("recentes", "relevantes")},
        "filtros": {nome: {str(v): dois(f"{nome}={quote(str(v))}") for v in lista}
                    for nome, lista in valores.items()},
        "itens": itens,
    }
    saida["eventos"] = eventos
    saida["eventos-fichas"] = {i: ler(f"eventos/{i}") for i in ids}

    # Fichas das cidades que alguma tela cita, juntas por estado (os dois primeiros números do código).
    citadas = re.findall(r'"codigo":\s*(\d{7})\b', json.dumps(saida))
    cidades |= {int(c) for c in citadas}
    # Cada ficha refaria o mapa do Brasil inteiro. A cópia não muda daqui em diante: basta uma vez.
    amostra = sorted(cidades)[::97]
    antes = {codigo: ler(f"cidades/{codigo}") for codigo in amostra}
    main.territorio.carregar = guardar_primeira(main.territorio.carregar)
    main.robustez.firmeza = guardar_primeira(main.robustez.firmeza)
    main.inteligencia.padronizar_forma = cache(main.inteligencia.padronizar_forma)
    por_estado: dict[str, dict] = {}
    busca_cidades = []
    for codigo in sorted(cidades):
        ficha = ler(f"cidades/{codigo}")
        por_estado.setdefault(str(codigo)[:2], {})[codigo] = ficha
        c = ficha["cidade"]
        busca_cidades.append({"id": codigo, "nome": f"{c['nome']} ({c['uf']})",
                              "populacao": c["populacao"], "detalhe": c["regiao_imediata"]})
    if any(por_estado[str(c)[:2]][c] != ficha for c, ficha in antes.items()):
        raise RuntimeError("o atalho mudou o resultado de uma ficha")
    # Farmácia fora das redes pode levar o nome do dono: ficam o registro, o tipo e a situação.
    for registro in (r for fichas in por_estado.values() for f in fichas.values() for r in f["registros"]):
        if not registro["empresa"]:
            registro["nome"] = None
    saida |= {f"cidades-{uf}": fichas for uf, fichas in por_estado.items()}

    saida["busca"] = {
        "empresas": [{"id": e["id"], "nome": e["nome"], "detalhe": e["tipo"],
                      "propria": e["nome"] == visao} for e in empresas.values()],
        "cidades": sorted(busca_cidades, key=lambda c: -(c["populacao"] or 0)),
        **{grupo: [{"id": i, "nome": e["titulo"], "detalhe": e["fonte"], "data": e["publicado_em"]}
                   for i in eventos["ordens"]["recentes"]["acontecimento"]
                   if rotulos[i] == grupo and (e := itens[i])]
           for grupo in ("noticias", "documentos", "estudos")},
        "fontes": [{"id": f["id"], "nome": f["nome"], "detalhe": "Fonte de dados"} for f in saida["fontes"]],
    }

    achados = [p for chave, valor in saida.items() for p in problemas(chave, valor)]
    planilha = None
    if visao is None:
        # A lista de farmácias do MAPA pode trazer nome de pessoa: fica de fora.
        main.planilhas.aba_farmacias = lambda *_: None
        situacao, _, corpo = pedir("/api/planilhas/expansao.xlsx")
        if situacao != 200:
            raise RuntimeError("a planilha de exemplo não foi gerada")
        planilha = base64.b64encode(corpo).decode()
    return {"nome": visao, "respostas": saida, "problemas": achados, "planilha": planilha}


def principal() -> int:
    bancos = [f"{BASE}_{i}" for i in range(len(VISOES))]
    with psycopg.connect(dbname="postgres", autocommit=True) as conexao:
        for banco in bancos:
            conexao.execute(f"DROP DATABASE IF EXISTS {banco} WITH (FORCE)")
            conexao.execute(f"CREATE DATABASE {banco} TEMPLATE {BASE}")
    try:
        with ProcessPoolExecutor(len(VISOES)) as grupo:
            visoes = list(grupo.map(gerar, range(len(VISOES))))
    finally:
        with psycopg.connect(dbname="postgres", autocommit=True) as conexao:
            for banco in bancos:
                conexao.execute(f"DROP DATABASE IF EXISTS {banco} WITH (FORCE)")

    achados = sorted({p for v in visoes for p in v["problemas"]})
    if achados:
        print(f"{len(achados)} itens que não podem ser publicados:", *achados[:40], sep="\n- ", file=sys.stderr)
        return 1

    # Respostas iguais em visões diferentes viram um arquivo só. O nome é o resumo do conteúdo.
    arquivos: dict[str, str] = {}
    indice = []
    for visao in visoes:
        enderecos = {}
        for chave, valor in visao["respostas"].items():
            texto = json.dumps(valor, ensure_ascii=False, separators=(",", ":"))
            nome = hashlib.sha256(texto.encode()).hexdigest()[:16]
            arquivos[nome] = texto
            enderecos[chave] = nome
        indice.append({"nome": visao["nome"], "respostas": enderecos})
    json.dump({"visoes": indice, "arquivos": arquivos, "planilha": visoes[0]["planilha"],
               "coletado_em": visoes[0]["respostas"]["resumo"]["ultima_coleta"]}, sys.stdout)
    return 0


if __name__ == "__main__":
    sys.exit(principal())
