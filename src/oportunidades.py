"""Oportunidades: sinais dos dados que pedem uma decisão, encontrados por regras.

Cada item traz o sinal, a prova, uma ação sugerida e a situação. A ação é sempre conferir, comparar
ou estudar: nenhuma regra sabe se vale a pena abrir uma loja ou lançar um produto. O cálculo é feito
na hora; no banco fica só o que a pessoa decidiu. 'conexao' usa sempre dict_row.
"""

from datetime import date, datetime, timedelta

import psycopg
from psycopg.types.json import Jsonb

from src import consultas, indicadores, inteligencia, mercado, minha_empresa, painel, territorio
from src.coletores import ocultar_cpf
from src.nomes import cidade, numero, plural
from src.paginas import TIPOS as PAGINAS

SITUACOES = {"avaliar": "Avaliar", "testar": "Testar", "feito": "Feito", "descartado": "Descartado"}
LIMITE_NOTA = 300
# Uma lista longa não é lida. As regras que alcançam muitas cidades mostram só as primeiras.
MAXIMO_DE_REFORCOS = 5
REDES_PARA_FORMA = 2
DIAS_DE_PAGINA = 90
DIAS_DE_FALTA = 365

# Na ordem da tela: primeiro o que tem data para acabar. 'metodos' diz de que leituras a regra depende.
REGRAS = {
    "prazo": {
        "nome": "Consultas com prazo aberto", "area": "regulatorio", "tom": "regulatorio",
        "como": "Consulta ou proposta de órgão regulador que ainda recebe contribuições.",
        "limite": "Proposta não é obrigação. As dos EUA não valem no Brasil.",
        "fonte": "MAPA e FDA", "metodos": ["mapa", "consultas", "federal_register"],
    },
    "pagina": {
        "nome": "Concorrente mudou valor ou condição", "area": "comercial", "tom": "concorrencia",
        "como": f"Número ou valor trocado em página vigiada nos últimos {DIAS_DE_PAGINA} dias.",
        "limite": "Um texto novo no site não prova que a prática mudou.",
        "fonte": "sites das empresas", "metodos": ["paginas"],
    },
    "loja": {
        "nome": "Concorrente a caminho de onde você já está", "area": "comercial",
        "tom": "concorrencia",
        "como": "Loja anunciada por outra rede em cidade com loja própria aberta.",
        "limite": "O anúncio não garante a abertura, e o site não informa a data.",
        "fonte": "sites das redes", "metodos": ["unidades"],
    },
    "cidade": {
        "nome": "Cidades para investigar", "area": "expansao", "tom": "expansao",
        "como": f"As {territorio.INVESTIGAR} primeiras cidades do índice de expansão.",
        "limite": "Os pesos do índice são hipóteses. Não encontrar concorrente não prova que não há.",
        "fonte": "IBGE, MAPA e sites das redes", "metodos": ["municipios", "registros_mapa", "unidades"],
    },
    "reforco": {
        "nome": "Cidades com pouca cobertura", "area": "expansao", "tom": "expansao",
        "como": f"As {MAXIMO_DE_REFORCOS} cidades com mais clínicas por loja própria, a partir de "
                f"{numero(territorio.COBERTURA_BAIXA, 1)} vez a mediana da rede.",
        "limite": "Não considera entrega, representantes nem o território de cada contrato.",
        "fonte": "IBGE e site da empresa", "metodos": ["municipios", "unidades"],
    },
    "forma": {
        "nome": "Formas que só concorrentes anunciam", "area": "pd", "tom": "inovacao",
        "como": f"Forma farmacêutica anunciada por {REDES_PARA_FORMA} ou mais redes e ausente do site "
                "da sua empresa.",
        "limite": "A forma pode já ser feita e não divulgada.",
        "fonte": "sites das redes", "metodos": ["catalogo"],
    },
    "falta": {
        "nome": "Faltas recentes nos EUA", "area": "suprimentos", "tom": "financeiro",
        "como": "Medicamento que entrou em falta nos EUA nos últimos 12 meses, com substância do "
                "catálogo veterinário da Wedgewood.",
        "limite": "Não prova falta no Brasil e não indica uso em animais.",
        "fonte": "FDA e Wedgewood", "metodos": ["escassez"],
    },
    "tema": {
        "nome": "Temas em alta", "area": "marketing", "tom": "geral",
        "como": "Tema com mais publicações nos últimos 30 dias do que nos 30 anteriores, acima da "
                "oscilação comum.",
        "limite": "Conta publicações, não a importância do tema.",
        "fonte": "fontes lidas sem lacunas nos dois períodos", "metodos": ["feed", "sitemap", "busca"],
    },
}


class DecisaoInvalida(ValueError):
    """A mensagem é mostrada a quem usa o Farejo."""


def _item(regra: str, chave: object, sinal: str, prova: list[tuple[str, str | None]], acao: str,
          destino: str, prazo_em: date | None = None) -> dict:
    return {
        "chave": f"{regra}:{chave}", "regra": regra, "sinal": sinal,
        "prova": [[rotulo, valor] for rotulo, valor in prova if valor], "acao": acao,
        "destino": destino, "prazo_em": prazo_em,
    }


# --- Regras ----------------------------------------------------------------------------
# Cada uma devolve os itens e, quando não pôde ser aplicada, o que falta.

def _prazos(conexao: psycopg.Connection) -> list[dict]:
    abertos = [a for a in painel.alertas(conexao)["itens"] if a["tipo"] == "prazo"]
    return [
        _item("prazo", a["evento_id"], a["titulo"], [
            ("Prazo", f"{a['prazo_em']:%d/%m/%Y}, "
                      + (f"em {plural(a['dias_restantes'], 'dia', 'dias')}" if a["dias_restantes"]
                         else "termina hoje")),
            ("Fonte", a["fonte"]),
            ("Mesmo prazo", "; ".join(r["titulo"] for r in a["relacionados"])),
        ], f"Ler o documento e decidir, até {a['prazo_em']:%d/%m/%Y}, se vale enviar contribuição.",
            f"#evento?id={a['evento_id']}", a["prazo_em"])
        for a in sorted(abertos, key=lambda a: (a["prazo_em"], a["evento_id"]))
    ]


def _paginas(conexao: psycopg.Connection, empresa: str | None) -> list[dict]:
    mudancas = conexao.execute(
        """
        SELECT m.id, c.nome AS empresa, p.tipo, m.percebida_em, m.trechos -> 0 AS trecho,
               e.id AS evento_id
        FROM mudancas_pagina m JOIN paginas p ON p.id = m.pagina_id
        JOIN concorrentes c ON c.id = p.empresa_id JOIN eventos e USING (hash_dedup)
        WHERE m.valores AND NOT minha(c.nome) AND e.validacao <> 'descartado'
          AND m.percebida_em >= now() - make_interval(days => %s)
        ORDER BY m.percebida_em DESC, m.id DESC
        """,
        (DIAS_DE_PAGINA,),
    ).fetchall()
    return [
        _item("pagina", m["id"], f"{m['empresa']} mudou um valor na página de {PAGINAS[m['tipo']]}", [
            ("Antes", m["trecho"]["antes"] or "Não estava na página"),
            ("Depois", m["trecho"]["depois"] or "Saiu da página"),
            ("Percebida em", f"{m['percebida_em'].astimezone(mercado.FUSO):%d/%m/%Y}"),
        ], f"Comparar com as condições da {empresa} e decidir se pede resposta." if empresa
            else "Comparar com o que as outras redes informam.", f"#evento?id={m['evento_id']}")
        for m in mudancas
    ]


def _lojas(conexao: psycopg.Connection, quadro: territorio.Territorio) -> list[dict]:
    lojas = conexao.execute(
        """
        SELECT u.id, u.rede, u.nome, u.municipio, u.primeira_vista,
               coalesce(u.primeira_vista > r.mapeada_desde, FALSE) AS vista_surgir
        FROM unidades u JOIN redes r ON r.nome = u.rede
        WHERE u.situacao = 'anunciada' AND NOT minha(u.rede) AND u.municipio IS NOT NULL
        ORDER BY u.id
        """
    ).fetchall()
    aqui = [(loja, quadro.cidades[loja["municipio"]]) for loja in lojas]
    aqui = sorted(((x, c) for x, c in aqui if c["proprias"]), key=lambda p: -(p[1]["clinicas"] or 0))
    return [
        _item("loja", x["id"], f"{x['rede']} anunciou loja em {cidade(c)}", [
            ("Suas lojas na cidade", plural(c["proprias"], "aberta", "abertas")),
            ("Clínicas", c["clinicas"] and numero(c["clinicas"])),
            ("No site desde", f"{x['primeira_vista']:%d/%m/%Y}" + ("" if x["vista_surgir"] else " ou antes")),
        ], "Combinar com a unidade local o contato com as clínicas antes da abertura.",
            f"#cidade?codigo={c['codigo']}")
        for x, c in aqui
    ]


def _cidades(quadro: territorio.Territorio, ano: int | None) -> list[dict]:
    itens = []
    for c in quadro.novas[:territorio.INVESTIGAR]:
        clinicas = plural(c["clinicas"], "clínica", "clínicas")
        itens.append(_item(
            "cidade", c["codigo"],
            f"{cidade(c)} tem {clinicas}" + ("" if quadro.neutro else f" e nenhuma loja da {quadro.empresa}"),
            [("Índice", f"{c['indice']} de 100, {c['posicao']}ª posição"),
             ("Concorrentes encontrados",
              (numero(c["concorrentes"]) + (f", inclusive {c['redes_rivais']}" if c["redes_rivais"] else ""))
              if c["concorrentes"] else "nenhum nas fontes lidas"),
             ("Loja própria mais próxima", None if c["distancia_km"] is None
              else f"{c['mais_proxima']}, a {numero(c['distancia_km'])} km em linha reta"),
             ("Clínicas contadas em", str(ano) if ano else None)],
            "Conferir no local as clínicas e os concorrentes antes de discutir uma loja.",
            f"#cidade?codigo={c['codigo']}"))
    return itens


def _reforcos(quadro: territorio.Territorio) -> list[dict]:
    poucas = [c for c in quadro.adensar if "baixa_cobertura" in quadro.sinais(c)]
    return [
        _item("reforco", c["codigo"],
              f"{cidade(c)} tem {plural(c['clinicas'], 'clínica', 'clínicas')} para "
              f"{plural(c['proprias'], 'loja', 'lojas')} da {quadro.empresa}", [
                  ("Clínicas por loja", numero(c["clinicas_por_unidade"])),
                  ("Mediana da rede", numero(quadro.clinicas_por_unidade_tipica)),
                  ("Lojas próprias em breve", c["proprias_em_breve"] and numero(c["proprias_em_breve"])),
                  ("Concorrentes encontrados", numero(c["concorrentes"])),
              ], "Ver com a unidade que parte da cidade ela atende e o que ficou sem visita.",
              f"#cidade?codigo={c['codigo']}")
        for c in poucas[:MAXIMO_DE_REFORCOS]
    ]


def _formas(formas: dict, empresa: str | None) -> list[dict]:
    return [
        _item("forma", f["forma"], f"{f['forma']}: {len(f['rivais'])} redes anunciam, e a {empresa} não", [
            ("Quem anuncia", ", ".join(f["rivais"])),
            ("Na referência dos EUA", f["produtos_exterior"]
             and plural(f["produtos_exterior"], "produto", "produtos")),
        ], "Confirmar com a equipe técnica se já é feita. Se for, divulgar; se não, estudar demanda e regras.",
            "#portfolio?aba=formas")
        for f in formas["so_concorrentes"] if len(f["rivais"]) >= REDES_PARA_FORMA
    ]


def _faltas(conexao: psycopg.Connection, hoje: date) -> list[dict]:
    recentes = [
        e for e in indicadores.listar_escassez(conexao)
        if e["situacao"] == "em_falta" and e["desde"] and e["desde"] >= hoje - timedelta(DIAS_DE_FALTA)
    ]
    return [
        _item("falta", e["chave"], f"{e['produto']} está em falta nos EUA", [
            ("Desde", f"{e['desde']:%d/%m/%Y}"), ("Substância", e["substancias"]),
            ("Revisado em", e["revisado_em"] and f"{e['revisado_em']:%d/%m/%Y}"),
        ], "Perguntar aos fornecedores sobre estoque e prazo da substância no Brasil.",
            "#portfolio?aba=exterior")
        for e in sorted(recentes, key=lambda e: (e["desde"], e["chave"]), reverse=True)
    ]


def _temas(conexao: psycopg.Connection, temas: list[dict], hoje: date) -> list[dict]:
    itens = []
    for t in inteligencia.tendencias(conexao, temas)["temas"]:
        for onde, nome in (("brasil", "no Brasil"), ("exterior", "no exterior")):
            if t[onde]["sentido"] == "alta":
                itens.append(_item(
                    # Com o mês, uma nova alta do mesmo tema volta a pedir decisão.
                    "tema", f"{t['tema']}:{onde}:{hoje:%Y-%m}", f"{t['tema']} está em alta {nome}",
                    [("Últimos 30 dias", plural(t[onde]["atual"], "publicação", "publicações")),
                     ("30 dias antes", plural(t[onde]["anterior"], "publicação", "publicações"))],
                    "Ler as publicações e decidir se o tema merece conteúdo próprio.",
                    "#analises?aba=tendencias"))
    return itens


def _calcular(conexao: psycopg.Connection, temas: list[dict]) -> tuple[list[dict], dict[str, str]]:
    """Os itens de agora e, para as regras que não puderam ser aplicadas, o motivo."""
    hoje = datetime.now(mercado.FUSO).date()
    empresa = minha_empresa.nome(conexao)
    quadro = territorio.carregar(conexao)
    formas = inteligencia.formas(conexao)
    itens = [
        *_prazos(conexao), *_paginas(conexao, empresa), *_lojas(conexao, quadro),
        *_cidades(quadro, consultas.anos_ibge(conexao)["ano"]), *_reforcos(quadro),
        *_formas(formas, empresa), *_faltas(conexao, hoje), *_temas(conexao, temas, hoje),
    ]
    faltas = {}
    if empresa is None:
        faltas = dict.fromkeys(("loja", "reforco", "forma"), "Precisa da sua empresa escolhida.")
    else:
        if quadro.neutro:
            faltas = dict.fromkeys(("loja", "reforco"), f"O Farejo não conhece as lojas da {empresa}.")
        if not any(e["propria"] for e in formas["empresas"]):
            faltas["forma"] = f"O Farejo não lê as formas no site da {empresa}."
    if quadro.neutro and quadro.novas:
        faltas["cidade"] = quadro.aviso
    return itens, faltas


# --- Leitura e decisão ---------------------------------------------------------------------

def _decisoes(conexao: psycopg.Connection) -> dict[str, dict]:
    linhas = conexao.execute(
        """
        SELECT chave, regra, situacao, nota, sinal, prova, acao, destino, decidida_em
        FROM oportunidades WHERE empresa IS NOT DISTINCT FROM (SELECT empresa FROM minha_empresa)
        ORDER BY decidida_em DESC, id DESC
        """
    ).fetchall()
    return {linha["chave"]: linha for linha in linhas if linha["regra"] in REGRAS}


def listar(conexao: psycopg.Connection, temas: list[dict]) -> dict:
    """Os sinais de agora, com a decisão de cada um, e as decisões cujo sinal já sumiu."""
    itens, faltas = _calcular(conexao, temas)
    decisoes = _decisoes(conexao)
    for item in itens:
        decisao = decisoes.pop(item["chave"], None) or {}
        item |= {
            "situacao": decisao.get("situacao", "avaliar"), "nota": decisao.get("nota"),
            "decidida_em": decisao.get("decidida_em"), "ativo": True,
            # O número pode ter mudado desde a decisão.
            "sinal_na_decisao": decisao["sinal"]
            if decisao and decisao["sinal"] != item["sinal"] else None,
        }
    itens += [
        {**d, "prazo_em": None, "ativo": False, "sinal_na_decisao": None}
        for d in decisoes.values() if d["situacao"] != "avaliar" or d["nota"]
    ]
    leituras = mercado.leituras(conexao)
    regras = []
    for chave, regra in REGRAS.items():
        lido_em, aviso = mercado.estado_da_leitura(leituras, regra["metodos"])
        regras.append({
            "chave": chave, **{k: v for k, v in regra.items() if k != "metodos"},
            "falta": faltas.get(chave), "lido_em": lido_em, "aviso": aviso,
        })
    return {
        "empresa": minha_empresa.nome(conexao), "regras": regras, "itens": itens,
        "totais": {s: sum(i["situacao"] == s for i in itens) for s in SITUACOES},
    }


def decidir(conexao: psycopg.Connection, temas: list[dict], chave: str, situacao: str,
            nota: str) -> bool:
    """Grava a situação. Devolve False quando a oportunidade não existe."""
    nota = ocultar_cpf(" ".join(nota.split()))
    if situacao == "descartado" and not nota:
        raise DecisaoInvalida("Diga por que a oportunidade foi descartada.")
    # O sinal e a prova vêm sempre do cálculo, nunca de quem fez o pedido.
    item = next((i for i in listar(conexao, temas)["itens"] if i["chave"] == chave), None)
    if item is None:
        return False
    conexao.execute(
        """
        INSERT INTO oportunidades (empresa, chave, regra, situacao, nota, sinal, prova, acao, destino)
        VALUES ((SELECT empresa FROM minha_empresa), %s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (empresa, chave) DO UPDATE
        SET situacao = EXCLUDED.situacao, nota = EXCLUDED.nota, sinal = EXCLUDED.sinal,
            prova = EXCLUDED.prova, acao = EXCLUDED.acao, destino = EXCLUDED.destino,
            decidida_em = now()
        """,
        (chave, item["regra"], situacao, nota or None, item["sinal"], Jsonb(item["prova"]),
         item["acao"], item["destino"]),
    )
    return True
