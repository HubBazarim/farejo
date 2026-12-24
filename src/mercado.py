"""As seis perguntas da tela inicial: o que está acontecendo no mercado, de relance.

Cada resposta traz o número, uma conclusão, a comparação com o período anterior, a fonte, a data e
o que o número não diz. Tudo é calculado do banco, por regras. Sem dado suficiente, a resposta diz
o que falta, em vez de mostrar um número que enganaria. 'conexao' usa sempre dict_row.
"""

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import psycopg

from src import inteligencia, minha_empresa
from src.nomes import numero, plural

FUSO = ZoneInfo("America/Sao_Paulo")
# Período de comparação das lojas. Antes disso, vale o começo do acompanhamento.
DIAS_DE_LOJAS = 90
# Parte das farmácias do ramo com CNPJ consultado, para a contagem de aberturas valer.
MINIMO_CONSULTADO = 0.95
ANOS_NO_GRAFICO = 6
# Destas fontes, cada acontecimento já é uma mudança percebida entre duas leituras.
FONTES_DE_MUDANCA = ["unidades", "catalogo", "registros_mapa", "paginas"]
MAXIMO_DE_MUDANCAS = 4


def respostas(conexao: psycopg.Connection) -> list[dict]:
    """Na ordem em que a tela mostra."""
    hoje = datetime.now(FUSO).date()
    lidas = leituras(conexao)
    lojas = _lojas(conexao, hoje)
    itens = [
        _mercado(conexao), _demanda(conexao), _lideranca(lojas, minha_empresa.nome(conexao)),
        _aberturas_futuras(lojas), _entradas(conexao, hoje), _mudancas(conexao),
    ]
    for item, metodos in zip(itens, (
        ["sindan"], ["municipios"], ["unidades"], ["unidades"], ["registros_mapa", "cnpj"],
        [*FONTES_DE_MUDANCA, "perfis"],
    ), strict=True):
        item["lido_em"], item["aviso"] = estado_da_leitura(lidas, metodos)
    return itens


def estado_da_leitura(leituras_: list[dict], metodos: list[str]) -> tuple[datetime | None, str | None]:
    """Quando estas fontes foram lidas e, se alguma falhou, o aviso."""
    lidas = [leitura for leitura in leituras_ if leitura["metodo"] in metodos]
    com_problema = [x["nome"] for x in lidas if x["status"] in ("falha", "parcial")]
    # O número antigo continua valendo, mas quem lê precisa saber que é antigo.
    return max((x["lido_em"] for x in lidas if x["lido_em"]), default=None), (
        f"Sem leitura completa na última coleta: {', '.join(com_problema)}. "
        "O número pode estar desatualizado." if com_problema else None
    )


def _resposta(chave: str, pergunta: str, tom: str, fonte: str, **campos: object) -> dict:
    return {
        "chave": chave, "pergunta": pergunta, "tom": tom, "fonte": fonte, "valor": None,
        "unidade": None, "conclusao": None, "comparacao": None, "referencia": None, "limite": None,
        "falta": None, "serie": [], **campos,
    }


def leituras(conexao: psycopg.Connection) -> list[dict]:
    return conexao.execute(
        """
        SELECT f.nome, f.metodo, u.status,
               (SELECT max(x.finalizada_em) FROM execucoes x WHERE x.fonte_id = f.id
                  AND x.tipo = 'coleta' AND x.status IN ('sucesso', 'parcial')) AS lido_em
        FROM fontes f LEFT JOIN LATERAL (
            SELECT status FROM execucoes x WHERE x.fonte_id = f.id AND x.tipo = 'coleta'
              AND x.status <> 'em_andamento' ORDER BY x.id DESC LIMIT 1) u ON TRUE
        WHERE f.ativa ORDER BY f.nome
        """
    ).fetchall()


def _porcento(valor: float, casas: int = 1) -> str:
    """7,9%, e 45% em vez de 45,0%."""
    valor = round(valor, casas)
    return f"{numero(valor, 0 if valor == int(valor) else casas)}%"


def _variacao(agora: float, antes: float) -> float:
    return round((agora / antes - 1) * 100, 1)


def _mais_ou_menos(variacao: float) -> str:
    if not variacao:
        return "igual"
    return f"{_porcento(abs(variacao))} a {'mais' if variacao > 0 else 'menos'}"


# --- O mercado cresce? ----------------------------------------------------------------

def _mercado(conexao: psycopg.Connection) -> dict:
    base = ("mercado", "O mercado cresce?", "financeiro", "Sindan, estimativa da indústria")
    anos = _anual(conexao, "sindan_faturamento")
    if len(anos) < 2 or max(anos) - 1 not in anos:
        return _resposta(*base, falta="Precisa do faturamento de dois anos seguidos, publicado pelo "
                                      "Sindan. Ele entra na próxima coleta.")
    ano = max(anos)
    variacao = _variacao(anos[ano], anos[ano - 1])
    verbo = "Cresceu" if variacao > 0 else "Caiu" if variacao < 0 else "Ficou igual"
    conclusao = f"{verbo} {_porcento(abs(variacao))} em {ano}" if variacao else f"{verbo} em {ano}"
    inflacao = conexao.execute(
        "SELECT valor FROM indicadores WHERE nome = 'ipca_12_meses' AND data = %s",
        (date(ano, 12, 1),),
    ).fetchone()
    if inflacao and variacao > 0:
        lado = "acima" if variacao > inflacao["valor"] else "abaixo"
        conclusao += f", {lado} da inflação de {_porcento(float(inflacao['valor']))}"
    conclusao += "."
    # Sem isto, "o mercado cresce" valeria também para cães e gatos, que são uma parte pequena.
    parte = _anual(conexao, "sindan_caes_gatos")
    limite = "Inclui animais de produção. Não conta farmácias de manipulação."
    if ano in parte and ano - 1 in parte:
        agora, antes = parte[ano], parte[ano - 1]
        if agora == antes:
            conclusao += f" Cães e gatos seguem com {_porcento(agora)} do total."
        else:
            conclusao += (f" {'Mas' if (agora < antes) == (variacao > 0) else 'E'} a parte de cães e "
                          f"gatos foi de {_porcento(antes)} para {_porcento(agora)}.")
    comparacao = f"Em {ano - 1}, foram R$ {numero(anos[ano - 1], 1)} bilhões"
    if ano - 2 in anos:
        comparacao += f", {_mais_ou_menos(_variacao(anos[ano - 1], anos[ano - 2]))} que em {ano - 2}"
    return _resposta(
        *base, valor=f"R$ {numero(anos[ano], 1)} bi", unidade="em saúde animal",
        conclusao=conclusao, comparacao=f"{comparacao}.", referencia=str(ano), limite=limite,
        serie=[{"nome": str(a), "valor": anos[a]} for a in sorted(anos)[-ANOS_NO_GRAFICO:]],
    )


def _anual(conexao: psycopg.Connection, serie: str) -> dict[int, float]:
    return {
        linha["data"].year: float(linha["valor"]) for linha in conexao.execute(
            "SELECT data, valor FROM indicadores WHERE nome = %s", (serie,))
    }


# --- A demanda cresce? ------------------------------------------------------------------

def _demanda(conexao: psycopg.Connection) -> dict:
    base = ("demanda", "A demanda cresce?", "expansao", "IBGE, Cadastro Central de Empresas")
    # Só cidades com dado nos dois anos: a lista do IBGE muda, e isso não é crescimento.
    c = conexao.execute(
        """
        SELECT sum(clinicas_antes)::int AS antes, sum(clinicas)::int AS agora,
               count(*) AS municipios, max(ano_antes) AS ano_antes, max(ano_clinicas) AS ano
        FROM municipios WHERE clinicas IS NOT NULL AND clinicas_antes IS NOT NULL
        """
    ).fetchone()
    if not c["antes"]:
        return _resposta(*base, falta="Precisa do número de clínicas do IBGE em dois anos. Ele entra "
                                      "na próxima coleta.")
    variacao = _variacao(c["agora"], c["antes"])
    diferenca = c["agora"] - c["antes"]
    if diferenca:
        conclusao = (f"Há {_mais_ou_menos(variacao)} clínicas veterinárias que em {c['ano_antes']}. "
                     "São elas que prescrevem.")
    else:
        conclusao = f"O número de clínicas é o mesmo de {c['ano_antes']}."
    return _resposta(
        *base, valor=numero(c["agora"]), unidade="clínicas veterinárias", conclusao=conclusao,
        comparacao=f"Eram {numero(c['antes'])} em {c['ano_antes']}, nos mesmos "
                   f"{plural(c['municipios'], 'município', 'municípios')}.",
        referencia=str(c["ano"]),
        limite="Conta também outras atividades veterinárias, e só onde o IBGE divulga. Parte da alta "
               "pode ser mudança de registro.",
        serie=[{"nome": str(c["ano_antes"]), "valor": c["antes"]},
               {"nome": str(c["ano"]), "valor": c["agora"]}],
    )


# --- Quem lidera e quem vai abrir mais ------------------------------------------------------

def _lojas(conexao: psycopg.Connection, hoje: date) -> dict:
    """Lojas de cada rede hoje e no início da comparação, refeito pelo histórico."""
    redes = conexao.execute(
        """
        WITH inicio AS (
            SELECT nome, greatest(mapeada_desde, %(limite)s::date) AS dia FROM redes
            WHERE mapeada_desde IS NOT NULL
        ), lojas AS (
            SELECT u.rede, u.situacao, i.dia,
                   CASE WHEN u.primeira_vista <= i.dia THEN coalesce(
                       -- A primeira troca depois daquele dia guarda como a loja estava nele.
                       (SELECT h.valor_anterior FROM historico h
                        WHERE h.tabela = 'unidades' AND h.chave = u.id::text AND h.campo = 'situacao'
                          AND (h.alterado_em AT TIME ZONE 'America/Sao_Paulo')::date > i.dia
                        ORDER BY h.id LIMIT 1), u.situacao) END AS antes
            FROM unidades u JOIN inicio i ON i.nome = u.rede
        )
        SELECT i.nome, minha(i.nome) AS propria, i.dia,
               count(*) FILTER (WHERE l.situacao = 'aberta') AS abertas,
               count(*) FILTER (WHERE l.situacao = 'anunciada') AS anunciadas,
               count(*) FILTER (WHERE l.antes = 'aberta') AS abertas_antes,
               count(*) FILTER (WHERE l.antes = 'anunciada') AS anunciadas_antes
        FROM inicio i LEFT JOIN lojas l ON l.rede = i.nome GROUP BY i.nome, i.dia ORDER BY i.nome
        """,
        {"limite": hoje - timedelta(days=DIAS_DE_LOJAS)},
    ).fetchall()
    sem_lista = [linha["nome"] for linha in conexao.execute(
        "SELECT r.nome FROM redes r JOIN concorrentes c ON c.nome = r.nome"
        " WHERE r.mapeada_desde IS NULL AND c.ativo ORDER BY r.nome")]
    limite = "Só redes com lista de lojas no site."
    if sem_lista:
        limite += f" Sem lista: {', '.join(sem_lista)}."
    return {"redes": redes, "hoje": hoje, "limite": limite}


def _comparar_lojas(lojas: dict, campo: str) -> str:
    """O que mudou na contagem, rede por rede."""
    # Com uma leitura só, o "antes" seria o próprio dia de hoje.
    redes = [r for r in lojas["redes"] if r["dia"] < lojas["hoje"]]
    if not redes:
        return "O acompanhamento começou hoje. A comparação aparece a partir de amanhã, a cada coleta."
    dia = max(r["dia"] for r in redes)
    mudaram = [(r["nome"], r[campo] - r[f"{campo}_antes"]) for r in redes
               if r[campo] != r[f"{campo}_antes"]]
    if not mudaram:
        return f"Nenhuma mudança desde {dia:%d/%m/%Y}."
    mudaram.sort(key=lambda m: (-abs(m[1]), m[0]))
    return f"Desde {dia:%d/%m/%Y}: " + ", ".join(f"{nome} {n:+d}" for nome, n in mudaram) + "."


def _serie_de_lojas(redes: list[dict], campo: str) -> list[dict]:
    return [{"nome": r["nome"], "valor": r[campo], "propria": r["propria"]} for r in redes]


def _lideranca(lojas: dict, empresa: str | None) -> dict:
    base = ("lideranca", "Quem lidera em lojas?", "concorrencia", "Sites das redes")
    redes = sorted((r for r in lojas["redes"] if r["abertas"]),
                   key=lambda r: (-r["abertas"], r["nome"]))
    if not redes:
        return _resposta(*base, falta="Precisa da lista de lojas das redes. Ela entra na próxima "
                                      "coleta.")
    primeira = redes[0]
    empatadas = [r["nome"] for r in redes if r["abertas"] == primeira["abertas"]]
    if len(empatadas) > 1:
        conclusao = f"{' e '.join(empatadas)} empatam na frente."
    elif len(redes) > 1:
        a_mais = plural(primeira["abertas"] - redes[1]["abertas"], "loja", "lojas")
        conclusao = f"{primeira['nome']}, com {a_mais} a mais que {redes[1]['nome']}."
    else:
        conclusao = f"{primeira['nome']} é a única rede com lista lida."
    minha = next((r for r in redes if r["propria"]), None)
    if minha and minha["nome"] not in empatadas:
        lugar = 1 + sum(r["abertas"] > minha["abertas"] for r in redes)
        conclusao += f" {minha['nome']} está em {lugar}º, com {minha['abertas']}."
    elif empresa and not minha:
        conclusao += f" As lojas da {empresa} não são lidas."
    return _resposta(
        *base, valor=numero(primeira["abertas"]), unidade="lojas abertas, a maior rede",
        conclusao=conclusao, comparacao=_comparar_lojas(lojas, "abertas"),
        limite=f"{lojas['limite']} Não é participação de mercado.",
        serie=_serie_de_lojas(redes, "abertas"),
    )


def _aberturas_futuras(lojas: dict) -> dict:
    base = ("anunciadas", "Quem vai abrir mais?", "concorrencia", "Sites das redes")
    if not any(r["abertas"] or r["anunciadas"] for r in lojas["redes"]):
        return _resposta(*base, falta="Precisa da lista de lojas das redes. Ela entra na próxima "
                                      "coleta.")
    redes = sorted((r for r in lojas["redes"] if r["anunciadas"]),
                   key=lambda r: (-r["anunciadas"], r["nome"]))
    total = sum(r["anunciadas"] for r in redes)
    if not redes:
        conclusao = "Nenhuma rede anuncia loja nova no site."
    else:
        frente = [r["nome"] for r in redes if r["anunciadas"] == redes[0]["anunciadas"]]
        if len(frente) > 1:
            conclusao = f"{' e '.join(frente)} empatam, com {redes[0]['anunciadas']} cada."
        else:
            conclusao = f"{frente[0]} anuncia {redes[0]['anunciadas']} das {total}."
            if redes[0]["abertas"]:
                parte = redes[0]["anunciadas"] / redes[0]["abertas"] * 100
                conclusao += f" Se abrir todas, cresce {_porcento(parte, 0)}."
    return _resposta(
        *base, valor=numero(total),
        unidade="loja marcada “em breve”" if total == 1 else "lojas marcadas “em breve”",
        conclusao=conclusao, comparacao=_comparar_lojas(lojas, "anunciadas"),
        limite=f"Anúncio não garante abertura. {lojas['limite']}",
        serie=_serie_de_lojas(redes, "anunciadas"),
    )


# --- Entram concorrentes? --------------------------------------------------------------------

def _entradas(conexao: psycopg.Connection, hoje: date) -> dict:
    base = ("entradas", "Entram farmácias novas?", "concorrencia", "MAPA e cadastro do CNPJ")
    c = conexao.execute(
        """
        SELECT count(*) AS registros, count(cnpj_consultado_em) AS consultados,
               count(*) FILTER (WHERE tipo IN ('rede', 'veterinaria')) AS do_ramo,
               count(cnpj_consultado_em) FILTER (WHERE tipo IN ('rede', 'veterinaria'))
                   AS do_ramo_consultados
        FROM estabelecimentos WHERE situacao = 'ativo'
        """
    ).fetchone()
    if not c["do_ramo"]:
        return _resposta(*base, falta="Precisa dos registros do MAPA. Eles entram na próxima coleta.")
    if c["do_ramo_consultados"] < c["do_ramo"] * MINIMO_CONSULTADO:
        return _resposta(*base, falta=(
            "Ainda não dá para dizer. A data de abertura vem do CNPJ, consultado aos poucos: "
            f"{numero(c['do_ramo_consultados'])} de {plural(c['do_ramo'], 'farmácia', 'farmácias')} "
            "até agora. Cada coleta completa mais uma parte."))
    por_ano = {linha["ano"]: linha["total"] for linha in conexao.execute(
        """
        SELECT extract(year FROM empresa_aberta_em)::int AS ano, count(*) AS total
        FROM estabelecimentos WHERE situacao = 'ativo' AND tipo IN ('rede', 'veterinaria')
          AND coalesce(situacao_cadastral, 'ativa') = 'ativa' AND empresa_aberta_em IS NOT NULL
        GROUP BY 1
        """)}
    # O ano atual não terminou, e registros novos demoram a aparecer: compara os dois últimos cheios.
    ano = hoje.year - 1
    agora, antes = por_ano.get(ano, 0), por_ano.get(ano - 1, 0)
    ritmo = {
        "alta": "em ritmo maior que no ano anterior", "queda": "em ritmo menor que no ano anterior",
        "estavel": "no mesmo ritmo do ano anterior", "poucos_dados": "mas são poucas para comparar",
    }[inteligencia.sentido(agora, antes)]
    limite = "Só conta quem segue ativo e tem registro no MAPA. Farmácias humanas ficam de fora."
    faltam = c["registros"] - c["consultados"]
    if faltam > c["registros"] * (1 - MINIMO_CONSULTADO):
        limite += (f" Faltam consultar {plural(faltam, 'CNPJ', 'CNPJs')}, a maior parte de farmácia "
                   "humana: o número ainda pode subir.")
    return _resposta(
        *base, valor=numero(agora), unidade=f"farmácias veterinárias abertas em {ano}",
        conclusao=f"Sim, {ritmo}." if agora else f"Nenhuma abertura encontrada em {ano}.",
        comparacao=f"Foram {antes} em {ano - 1}. Em {hoje.year}, {por_ano.get(hoje.year, 0)} até "
                   "agora, e registros novos demoram a aparecer.",
        referencia=str(ano), limite=limite,
        serie=[{"nome": str(a), "valor": por_ano.get(a, 0)}
               for a in range(ano - ANOS_NO_GRAFICO + 1, ano + 1)],
    )


# --- O que mudou? ------------------------------------------------------------------------------

def _mudancas(conexao: psycopg.Connection) -> dict:
    base = ("mudancas", "O que mudou?", "geral", "Comparação entre as coletas do Farejo")
    rodadas = conexao.execute(
        "SELECT iniciada_em, finalizada_em, novos FROM rodadas WHERE tipo = 'coleta'"
        " AND status IN ('sucesso', 'parcial') ORDER BY id DESC LIMIT 3"
    ).fetchall()
    if len(rodadas) < 2:
        return _resposta(*base, falta=(
            "Precisa de duas coletas para comparar." + (
                f" A primeira foi em {_dia(rodadas[0]['iniciada_em'])}." if rodadas else "")))
    ultima, anterior = rodadas[:2]
    mudancas = _entre(conexao, ultima)
    total = len(mudancas)
    if total:
        conclusao = (f"{plural(total, 'mudança', 'mudanças')} em lojas, catálogos, páginas, "
                     "registros ou normas.")
    else:
        conclusao = "Lojas, catálogos, páginas, registros e normas seguem iguais."
    publicacoes = conexao.execute(
        """
        SELECT count(*) AS total, count(*) FILTER (WHERE e.relevancia >= 4) AS relevantes
        FROM eventos e JOIN fontes f ON f.id = e.fonte_id
        WHERE e.tipo = 'acontecimento' AND e.validacao <> 'descartado'
          AND f.metodo <> ALL(%s) AND e.coletado_em BETWEEN %s AND %s
        """,
        (FONTES_DE_MUDANCA, ultima["iniciada_em"], ultima["finalizada_em"]),
    ).fetchone()
    if publicacoes["total"]:
        conclusao += f" {plural(publicacoes['total'], 'publicação nova', 'publicações novas')}"
        if publicacoes["relevantes"] == publicacoes["total"] == 1:
            conclusao += ", e ela é relevante"
        elif publicacoes["relevantes"]:
            conclusao += f", {plural(publicacoes['relevantes'], 'relevante', 'relevantes')}"
        conclusao += "."
    else:
        conclusao += " Nenhuma publicação nova."
    comparacao = (f"Entre as coletas de {_momento(anterior['iniciada_em'])} e de "
                  f"{_momento(ultima['iniciada_em'])}.")
    if len(rodadas) == 3:
        antes = len(_entre(conexao, anterior))
        comparacao += f" Na anterior, {plural(antes, 'mudança', 'mudanças')}."
    return _resposta(
        *base, valor=numero(total),
        unidade="mudança desde a coleta anterior" if total == 1 else "mudanças desde a coleta anterior",
        conclusao=conclusao, comparacao=comparacao, referencia=_dia(ultima["iniciada_em"]),
        limite="Sair do site não prova que a loja fechou ou que o produto acabou.",
        serie=mudancas[:MAXIMO_DE_MUDANCAS],
    )


def _entre(conexao: psycopg.Connection, rodada: dict) -> list[dict]:
    """Mudanças percebidas em uma coleta. Texto de notícia refeito não é mudança do mercado."""
    return conexao.execute(
        """
        SELECT e.titulo AS nome, e.id AS evento_id, e.relevancia
        FROM eventos e JOIN fontes f ON f.id = e.fonte_id
        WHERE e.tipo = 'acontecimento' AND e.validacao <> 'descartado' AND f.metodo = ANY(%(fontes)s)
          AND e.coletado_em BETWEEN %(inicio)s AND %(fim)s
        UNION ALL
        -- Estas não viram acontecimento, e só aparecem no histórico. O primeiro valor lido de um
        -- campo vazio não é mudança.
        SELECT CASE h.tabela
                   WHEN 'redes' THEN h.chave || ': ' || CASE h.campo
                       WHEN 'unidades_declaradas' THEN 'unidades declaradas'
                       ELSE 'investimento mínimo declarado' END
                       || ', de ' || h.valor_anterior || ' para ' || h.valor_novo
                   WHEN 'normas' THEN n.tipo || ' ' || n.numero || '/' || n.ano || ' mudou de situação'
                   ELSE 'Mudou de situação: ' || d.titulo END,
               d.id, NULL::smallint
        FROM historico h
        LEFT JOIN normas n ON h.tabela = 'normas' AND n.id::text = h.chave
        LEFT JOIN eventos d ON h.tabela = 'documentos' AND d.id::text = h.chave
        WHERE h.alterado_em BETWEEN %(inicio)s AND %(fim)s
          AND h.valor_anterior IS NOT NULL AND h.valor_novo IS NOT NULL
          AND ((h.tabela = 'redes' AND h.campo IN ('unidades_declaradas', 'investimento_minimo'))
               OR (h.tabela IN ('normas', 'documentos') AND h.campo = 'situacao'))
        ORDER BY 3 DESC NULLS LAST, 1
        """,
        {"fontes": FONTES_DE_MUDANCA, "inicio": rodada["iniciada_em"], "fim": rodada["finalizada_em"]},
    ).fetchall()


def _dia(quando: datetime) -> str:
    return f"{quando.astimezone(FUSO):%d/%m/%Y}"


def _momento(quando: datetime) -> str:
    return f"{quando.astimezone(FUSO):%d/%m, %H:%M}"
