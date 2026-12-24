// Antes e depois das páginas que as empresas mudaram.

import { data, el, linkExterno, plural } from "./base.js";

export const TIPOS_DE_PAGINA = { franquia: "Franquia", apresentacao: "Apresentação" };
const TRECHOS_A_VISTA = 4;

// Destaca as palavras que o outro lado não tem. Sem par, o trecho inteiro é novidade.
function comDestaque(texto, outro) {
  if (!outro) return texto;
  const conhecidas = new Set(outro.split(" "));
  return texto.split(" ").map((palavra, i) => [i ? " " : "", conhecidas.has(palavra) ? palavra : el("mark", {}, palavra)]);
}

function trecho({ antes, depois, perto }) {
  const lado = (nome, texto, outro, ausente) => el("div", {},
    el("dt", {}, nome), el("dd", {}, texto ? comDestaque(texto, outro) : el("span", { class: "nota" }, ausente)));
  return el("div", { class: "troca" },
    el("dl", {}, lado("Antes", antes, depois, "Não estava na página"), lado("Depois", depois, antes, "Saiu da página")),
    perto && el("p", { class: "nota" }, `Ao lado, na página: ${perto}`));
}

export function trocas(mudanca) {
  const { trechos } = mudanca;
  return [
    ...trechos.slice(0, TRECHOS_A_VISTA).map(trecho),
    trechos.length > TRECHOS_A_VISTA && el("details", {},
      el("summary", {}, `Mais ${plural(trechos.length - TRECHOS_A_VISTA, "trecho", "trechos")}`), trechos.slice(TRECHOS_A_VISTA).map(trecho)),
  ];
}

export const quandoMudou = (m) => `Percebida em ${data(m.percebida_em)}, comparada com a leitura de ${data(m.comparada_com)}`;

export function listaMudancas(mudancas, vazia) {
  if (!mudancas.length) return el("p", { class: "nota" }, vazia);
  return mudancas.map((m) => el("article", { class: "bloco" },
    el("h3", {}, el("a", { href: `#evento?id=${m.evento_id}` }, `${m.empresa}: ${TIPOS_DE_PAGINA[m.tipo].toLowerCase()}`)),
    el("p", { class: "nota" }, quandoMudou(m), ". ", linkExterno(m.url, "Abrir a página")),
    trocas(m)));
}
