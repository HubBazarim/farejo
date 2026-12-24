"""Nomes mostrados nas planilhas e no PDF. São os mesmos do dashboard (src/static/js/base.js)."""

CATEGORIAS = {
    "concorrencia": "Concorrência", "regulatorio": "Regulatório", "mercado": "Mercado",
    "desenvolvimento": "Fórmulas e pesquisa", "propriedade_intelectual": "Marcas",
    "suprimentos": "Suprimentos",
}
AREAS = {
    "expansao": "Expansão", "comercial": "Comercial", "pd": "P&D", "suprimentos": "Suprimentos",
    "marketing": "Marketing", "regulatorio": "Regulatório", "estrategia": "Estratégia",
}
PRIORIDADES = {
    "alta": "Prioridade alta", "media": "Prioridade média", "baixa": "Prioridade baixa",
}
TIPOS = {
    "franquia": "Rede de franquias", "farmacia_local": "Farmácia local",
    "referencia_global": "Referência internacional", "outro": "Farmácia de manipulação",
}
PERGUNTAS = {
    "expansao": "Onde expandir",
    "concorrentes_brasil": "Concorrentes no Brasil",
    "concorrentes_exterior": "Concorrentes no exterior",
    "formulas": "Novas fórmulas",
    "regulacao_suprimentos": "Regras e custos",
}
NATUREZAS = {
    "proposta": "Proposta de norma", "consulta_publica": "Consulta pública",
    "norma": "Comunicado de norma publicada", "recall": "Recall", "comunicado": "Comunicado",
    "orientacao_tecnica": "Orientação técnica", "nao_identificada": "Natureza não identificada",
}
SITUACOES = {
    "em_consulta": "Aberta a contribuições", "consulta_encerrada": "Prazo de contribuição encerrado",
    "publicada": "Publicada, vigência não confirmada", "vigente": "Vigente",
    "revogada": "Sem efeito", "nao_se_aplica": "Não se aplica",
    "nao_identificada": "Situação não identificada",
}
EVIDENCIAS = {
    "preliminar": "Pesquisa preliminar", "experimental": "Estudo experimental",
    "clinico": "Estudo clínico", "revisao": "Revisão científica",
    "consolidada": "Evidência consolidada", "nao_identificada": "Tipo não identificado",
}
SINAIS = {
    "novo": "Sinal novo", "recorrente": "Recorrente", "acelerando": "Acelerando",
    "perdendo_forca": "Perdendo força", "acompanhar": "Acompanhar",
}
CONFIANCA = {
    "fato": "Fato, segundo a fonte", "indicio": "Indício", "hipotese": "Hipótese a confirmar",
}
VALIDACOES = {
    "nao_verificado": "Não verificado", "confirmado": "Confirmado",
    "divergente": "Fontes divergem", "descartado": "Descartado",
}
# Quanto da matéria a análise pôde ler.
LEITURAS = {
    "texto": "Texto completo", "trecho": "Só um trecho", "titulo": "Só o título",
    "ficha": "Só a ficha ou o resumo do estudo",
}
# Campos do histórico cujo nome no banco não serve para leitura.
CAMPOS = {"validacao": "verificação", "validacao_nota": "observação da verificação"}
PAISES = {"BR": "Brasil", "US": "Estados Unidos", "INT": "Internacional"}

LOJAS = {"aberta": "Aberta", "anunciada": "Em breve", "removida": "Saiu do site"}
REGISTROS = {
    "rede": "Rede", "veterinaria": "Só veterinária", "mista": "Humana e veterinária",
    "industria": "Indústria", "nao_identificado": "Não identificado",
}
GRAUS = {"alta": "Alta", "media": "Média", "baixa": "Baixa"}
SENTIDOS = {
    "alta": "Em alta", "queda": "Em queda", "estavel": "Estável", "poucos_dados": "Poucos dados",
    "sem_base": "Sem período anterior",
}
GRUPOS = {
    "forma_farmaceutica": "Forma farmacêutica", "produto": "Produto", "substancia": "Substância",
}
TABELAS = {
    "minha_empresa": "Minha empresa", "unidades": "Lojas das redes", "produtos": "Produtos e preços", "redes": "Números declarados",
    "eventos": "Acontecimentos", "documentos": "Documentos regulatórios", "normas": "Normas",
    "estabelecimentos": "Registros no MAPA", "municipios": "Cidades",
    "indicadores": "Indicadores", "escassez": "Faltas nos EUA", "vagas": "Vagas",
    "oportunidades": "Oportunidades",
}
EXECUCOES = {
    "sucesso": "Funcionando", "parcial": "Leitura incompleta", "falha": "Não respondeu",
    "em_andamento": "Lendo agora",
}


def cidade(c: dict) -> str:
    return f"{c['nome']} ({c['uf']})"


def numero(valor: float, casas: int = 0) -> str:
    """Número no formato brasileiro: 1.234,5."""
    return f"{valor:,.{casas}f}".translate(str.maketrans(",.", ".,"))


def plural(total: int, um: str, varios: str) -> str:
    return f"{numero(total)} {um if total == 1 else varios}"
