// De que empresa é a visão do mercado. Lida antes da primeira tela e usada por todas.

import { api, el } from "./base.js";

export const minha = { definida: false, nome: null, id: null, opcoes: [] };

export async function carregarEmpresa() {
  Object.assign(minha, await api("minha-empresa"));
}

/** Nulo quer dizer ver o setor inteiro. */
export async function escolherEmpresa(empresa) {
  Object.assign(minha, await api("minha-empresa", { empresa }));
}

export const visaoDe = () => minha.nome ?? "Setor inteiro";
/** Falso também quando o site da empresa não tem um catálogo que o Farejo leia. */
export const leFormas = () => Boolean(minha.opcoes.find((o) => o.nome === minha.nome)?.tem_formas);
export const linkEscolher = (texto = "Escolher a minha empresa") =>
  el("a", { class: "ligacao", href: "#configuracoes" }, texto);
