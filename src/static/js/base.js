// Utilitários, nomes e formatos usados por todas as telas.
// Todo dado vindo da API entra na página como texto, nunca como HTML.

// --- Nomes -------------------------------------------------------------------

// A cor de cada assunto é a mesma em gráficos, listas e filtros (ver estilo.css).
export const CATEGORIAS = {
  concorrencia: { nome: "Concorrência", cor: "concorrencia" },
  regulatorio: { nome: "Regulatório", cor: "regulatorio" },
  mercado: { nome: "Mercado", cor: "geral" },
  desenvolvimento: { nome: "Fórmulas e pesquisa", cor: "inovacao" },
  propriedade_intelectual: { nome: "Marcas", cor: "inovacao" },
  suprimentos: { nome: "Suprimentos", cor: "financeiro" },
};
// Nos gráficos, fórmulas, pesquisa e marcas formam um grupo só: são a mesma cor.
export const GRUPOS = [
  { nome: "Concorrência", cor: "concorrencia", categorias: ["concorrencia"] },
  { nome: "Regulatório", cor: "regulatorio", categorias: ["regulatorio"] },
  { nome: "Mercado", cor: "geral", categorias: ["mercado"] },
  { nome: "Inovação", cor: "inovacao", categorias: ["desenvolvimento", "propriedade_intelectual"] },
  { nome: "Suprimentos", cor: "financeiro", categorias: ["suprimentos"] },
];
export const AREAS = {
  expansao: "Expansão", comercial: "Comercial", pd: "P&D", suprimentos: "Suprimentos",
  marketing: "Marketing", regulatorio: "Regulatório", estrategia: "Estratégia",
};
export const PRIORIDADES = { alta: "Prioridade alta", media: "Prioridade média", baixa: "Prioridade baixa" };
export const TIPOS = {
  franquia: "Rede de franquias", farmacia_local: "Farmácia local",
  referencia_global: "Referência internacional", outro: "Farmácia de manipulação",
};
export const PERGUNTAS = {
  expansao: "Onde expandir",
  concorrentes_brasil: "Concorrentes no Brasil",
  concorrentes_exterior: "Concorrentes no exterior",
  formulas: "Novas fórmulas",
  regulacao_suprimentos: "Regras e custos",
};
export const NATUREZAS = {
  proposta: "Proposta de norma", consulta_publica: "Consulta pública",
  norma: "Comunicado de norma publicada", recall: "Recall", comunicado: "Comunicado",
  orientacao_tecnica: "Orientação técnica", nao_identificada: "Natureza não identificada",
};
export const SITUACOES = {
  em_consulta: "Aberta a contribuições", consulta_encerrada: "Prazo de contribuição encerrado",
  publicada: "Publicada, vigência não confirmada", vigente: "Vigente", revogada: "Sem efeito",
  nao_se_aplica: "Não se aplica", nao_identificada: "Situação não identificada",
};
export const EVIDENCIAS = {
  preliminar: "Pesquisa preliminar", experimental: "Estudo experimental", clinico: "Estudo clínico",
  revisao: "Revisão científica", consolidada: "Evidência consolidada",
  nao_identificada: "Tipo não identificado",
};
export const SINAIS = {
  novo: "Sinais novos", recorrente: "Sinais recorrentes", acelerando: "Acelerando",
  perdendo_forca: "Perdendo força", acompanhar: "Para acompanhar",
};
export const CONFIANCA = { fato: "Fato, segundo a fonte", indicio: "Indício", hipotese: "Hipótese a confirmar" };
export const VALIDACOES = {
  nao_verificado: "Não verificado", confirmado: "Confirmado", divergente: "Fontes divergem",
  descartado: "Descartado",
};
// Quanto da matéria a análise pôde ler.
export const LEITURAS = { texto: "Texto completo", trecho: "Só um trecho", titulo: "Só o título", ficha: "Só a ficha ou o resumo do estudo" };
// Campos do histórico cujo nome no banco não serve para leitura.
const CAMPOS = { validacao: "verificação", validacao_nota: "observação da verificação", empresa: "escolhida" };

/** Nome do campo e valores de uma mudança do histórico, como devem ser lidos. */
export function lerMudanca(h) {
  const valor = (v) => (h.campo === "validacao" ? VALIDACOES[v] : v) ?? (h.tabela === "minha_empresa" ? "Setor inteiro" : "vazio");
  return [CAMPOS[h.campo] ?? h.campo.replaceAll("_", " "), valor(h.valor_anterior), valor(h.valor_novo)];
}
export const PAISES = { BR: "Brasil", US: "Estados Unidos", INT: "Internacional" };
export const REGIOES = {
  Norte: ["AC", "AM", "AP", "PA", "RO", "RR", "TO"],
  Nordeste: ["AL", "BA", "CE", "MA", "PB", "PE", "PI", "RN", "SE"],
  "Centro-Oeste": ["DF", "GO", "MS", "MT"],
  Sudeste: ["ES", "MG", "RJ", "SP"],
  Sul: ["PR", "RS", "SC"],
};
export const ESTADOS = {
  AC: "Acre", AL: "Alagoas", AM: "Amazonas", AP: "Amapá", BA: "Bahia", CE: "Ceará", DF: "Distrito Federal", ES: "Espírito Santo",
  GO: "Goiás", MA: "Maranhão", MG: "Minas Gerais", MS: "Mato Grosso do Sul", MT: "Mato Grosso", PA: "Pará", PB: "Paraíba",
  PE: "Pernambuco", PI: "Piauí", PR: "Paraná", RJ: "Rio de Janeiro", RN: "Rio Grande do Norte", RO: "Rondônia", RR: "Roraima",
  RS: "Rio Grande do Sul", SC: "Santa Catarina", SE: "Sergipe", SP: "São Paulo", TO: "Tocantins",
};
export const UFS = Object.values(REGIOES).flat().sort();
export const MAXIMO_LOTE = 80;

// --- Montagem da página --------------------------------------------------------

function montar(no, atributos, filhos) {
  for (const [nome, valor] of Object.entries(atributos)) {
    if (valor === null || valor === undefined || valor === false) continue;
    if (nome.startsWith("on")) no.addEventListener(nome.slice(2), valor);
    // A política de segurança barra o atributo style; as propriedades passam.
    else if (nome === "estilo") for (const [p, v] of Object.entries(valor)) no.style.setProperty(p, v);
    else no.setAttribute(nome, valor === true ? "" : valor);
  }
  no.append(...filhos.flat(Infinity).filter((f) => f !== null && f !== undefined && f !== false));
  return no;
}

export const el = (marca, atributos = {}, ...filhos) =>
  montar(document.createElement(marca), atributos, filhos);
export const sv = (marca, atributos = {}, ...filhos) =>
  montar(document.createElementNS("http://www.w3.org/2000/svg", marca), atributos, filhos);

export function linkExterno(url, texto) {
  // Só http e https: impede que uma fonte injete endereços "javascript:".
  if (!/^https?:\/\//i.test(url ?? "")) return el("span", {}, texto);
  return el("a", { href: url, target: "_blank", rel: "noopener noreferrer", class: "externo" }, texto);
}

export const cor = (nome) => `var(--${nome})`;

// --- Formatos --------------------------------------------------------------------

export const num = (n, casas = 0) =>
  Number(n).toLocaleString("pt-BR", { minimumFractionDigits: casas, maximumFractionDigits: casas });
export const enxuto = (n) => Number(n).toLocaleString("pt-BR", { maximumFractionDigits: 2 });
export const reais = (n, casas = 0) => `R$ ${num(n, casas)}`;
export const porcento = (v) => `${v > 0 ? "+" : ""}${enxuto(v)}%`;
export const plural = (n, um, varios) => `${num(n)} ${n === 1 ? um : varios}`;
export const resumir = (texto, maximo = 110) =>
  (texto.length > maximo ? `${texto.slice(0, maximo - 2).trimEnd()}…` : texto);
export const encurtarLista = (itens, maximo) => (itens.length > maximo
  ? `${itens.slice(0, maximo).join(", ")} e mais ${itens.length - maximo}` : itens.join(", "));
export const nomeCidade = (c) => `${c.nome} (${c.uf})`;

// Datas de publicação são guardadas em UTC; convertê-las mudaria o dia.
export const data = (iso) => new Date(iso).toLocaleDateString("pt-BR", { timeZone: "UTC" });
export const diaMes = (iso) =>
  new Date(iso).toLocaleDateString("pt-BR", { timeZone: "UTC", day: "2-digit", month: "2-digit" });
export const mesAno = (anoMes) => {
  const [ano, mes] = anoMes.split("-");
  return `${["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"][mes - 1]}/${ano.slice(2)}`;
};
export const dataHora = (iso) =>
  new Date(iso).toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" });
export const periodo = (inicio, fim) =>
  (inicio === fim ? data(inicio) : `${data(inicio)} a ${data(fim)}`);

// --- API ----------------------------------------------------------------------------

export async function api(caminho, corpo) {
  const opcoes = corpo === undefined ? {} : {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(corpo),
  };
  let resposta;
  try {
    resposta = await fetch(`/api/${caminho}`, opcoes);
  } catch {
    throw new Error("A aplicação não respondeu. Verifique se o Docker está em execução.");
  }
  const dados = await resposta.json().catch(() => ({}));
  if (!resposta.ok) {
    const problemas = dados.erros ?? [
      typeof dados.detail === "string" ? dados.detail : "Não foi possível concluir o pedido.",
    ];
    const erro = new Error(problemas.join(" "));
    erro.problemas = problemas;
    throw erro;
  }
  return dados;
}

export function avisar(texto, erro = false) {
  const aviso = el("p", { class: `aviso${erro ? " aviso-erro" : ""}` }, texto);
  document.getElementById("avisos").append(aviso);
  setTimeout(() => aviso.remove(), erro ? 9000 : 5000);
}

// --- Preferências deste navegador ------------------------------------------------------

const CHAVE = "farejo";
export function preferencias() {
  try { return JSON.parse(localStorage.getItem(CHAVE)) ?? {}; } catch { return {}; }
}
export function guardar(mudancas) {
  try { localStorage.setItem(CHAVE, JSON.stringify({ ...preferencias(), ...mudancas })); } catch {
    avisar("O navegador não permitiu guardar a preferência.", true);
  }
}

export function recarregar() {
  window.dispatchEvent(new Event("hashchange"));
}

// --- Texto do Claude ------------------------------------------------------------------------

// Markdown básico (títulos, listas, negrito e itálico) montado com nós de texto.
export function markdown(texto) {
  const raiz = el("div", { class: "prosa" });
  let lista = null;
  let paragrafo = [];
  const fechar = () => {
    if (paragrafo.length) raiz.append(el("p", {}, realces(paragrafo.join(" "))));
    paragrafo = [];
  };
  for (const bruta of texto.split("\n")) {
    const linha = bruta.trim();
    const titulo = linha.match(/^(#{1,6})\s+(.+)/);
    const item = linha.match(/^(?:[-*]|(\d+)[.)])\s+(.+)/);
    if (item) {
      fechar();
      const marca = item[1] ? "OL" : "UL";
      if (lista?.tagName !== marca) {
        lista = el(marca);
        raiz.append(lista);
      }
      lista.append(el("li", {}, realces(item[2])));
      continue;
    }
    if (linha) lista = null;
    if (titulo) {
      fechar();
      raiz.append(el(titulo[1].length < 3 ? "h3" : "h4", {}, realces(titulo[2])));
    } else if (linha) {
      paragrafo.push(linha);
    } else {
      fechar();
    }
  }
  fechar();
  return raiz;
}

function realces(texto) {
  return texto.split(/(\*\*[^*]+\*\*|\*[^*\s][^*]*\*)/).map((parte) => {
    if (/^\*\*[^*]+\*\*$/.test(parte)) return el("strong", {}, parte.slice(2, -2));
    if (/^\*[^*]+\*$/.test(parte)) return el("em", {}, parte.slice(1, -1));
    return parte;
  });
}
