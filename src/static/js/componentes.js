// Peças repetidas das telas: painel com fonte e período, indicador, tabela, abas e listas.

import {
  AREAS, CATEGORIAS, EVIDENCIAS, NATUREZAS, SITUACOES,
  cor, data, dataHora, el, linkExterno, plural, resumir,
} from "./base.js";
import { comDica } from "./graficos.js";

export function titulo(nome, texto, ...acoes) {
  return el("header", { class: "titulo-pagina" },
    el("div", {}, el("h1", {}, nome), texto && el("p", {}, texto)),
    acoes.length > 0 && el("div", { class: "titulo-acoes" }, acoes));
}

/**
 * Moldura de gráficos e listas. Fonte e período aparecem sempre no rodapé; o que falta nos
 * dados vai em "falta". Com "tabela", o gráfico pode ser lido como números.
 */
export function painel({ nome, sobre, corpo, largura = 6, fonte, periodo, unidade, falta, tabela, acao, tom, classe = "" }) {
  const area = el("div", { class: "painel-corpo" }, corpo);
  let botao;
  if (tabela) {
    const grade = el("div", { class: "rolagem", hidden: true }, tabelaSimples(tabela));
    area.append(grade);
    const desenho = [...area.children].filter((n) => n !== grade);
    botao = el("button", { type: "button", class: "ligacao", "aria-pressed": "false", onclick: () => {
      grade.hidden = !grade.hidden;
      desenho.forEach((n) => { n.hidden = !grade.hidden; });
      botao.textContent = grade.hidden ? "Ver números" : "Ver gráfico";
      botao.setAttribute("aria-pressed", String(!grade.hidden));
    } }, "Ver números");
  }
  const ficha = [unidade && `Unidade: ${unidade}`, periodo && `Período: ${periodo}`, fonte && `Fonte: ${fonte}`].filter(Boolean);
  return el("section", { class: `painel l${largura} ${classe}`, "data-tom": tom },
    nome && el("header", { class: "painel-topo" },
      el("div", {}, el("h2", {}, nome), sobre && el("p", {}, sobre)), acao),
    area,
    (ficha.length > 0 || falta || botao) && el("footer", { class: "painel-pe" },
      el("div", {}, ficha.length > 0 && el("p", {}, `${ficha.join(". ")}.`), falta && el("p", { class: "falta" }, falta)), botao));
}

/** Limite que muda a leitura da tela inteira. */
export const faixaAviso = (texto, acao) => el("div", { class: "faixa-aviso", role: "note" }, el("p", {}, texto), acao);

export const grade = (...itens) => el("div", { class: "grade" }, itens);

export function vazio(texto, ...acoes) {
  return el("div", { class: "vazio" }, el("p", {}, texto), acoes.length > 0 && el("div", { class: "acoes" }, acoes));
}

/** ficha: { definicao, origem, periodo }, vindos da API ou escritos na tela. */
export function indicador({ nome, valor, contexto, href, tom, ficha }) {
  const no = el(href ? "a" : "div", { class: "indicador", href, tabindex: href ? null : 0, "data-tom": tom },
    el("span", { class: "indicador-nome" }, nome),
    el("b", {}, valor),
    el("span", { class: "indicador-contexto" }, contexto));
  return comDica(no, {
    titulo: nome, linhas: [["Origem", ficha.origem], ["Período", ficha.periodo]], nota: ficha.definicao,
  });
}

export const faixa = (...itens) => el("div", { class: "faixa" }, itens);

/** colunas: textos, ou { nome, numero: true }. Células podem ser texto ou nós. */
export function tabelaSimples({ colunas, linhas, vazia = "Nada a mostrar." }) {
  const ehNumero = colunas.map((c) => Boolean(c.numero));
  return el("table", {},
    el("thead", {}, el("tr", {}, colunas.map((c) => el("th", { scope: "col", class: c.numero ? "numero" : null }, c.nome ?? c)))),
    el("tbody", {}, linhas.length
      ? linhas.map((l) => el("tr", { class: l.classe }, (l.celulas ?? l).map((c, i) => el("td", { class: ehNumero[i] ? "numero" : null }, c ?? ""))))
      : el("tr", {}, el("td", { colspan: colunas.length, class: "nota" }, vazia))));
}
export const tabela = (dados) => el("div", { class: "rolagem" }, tabelaSimples(dados));

/** Abas com endereço próprio: #pagina?aba=nome. */
export function abas(pagina, atual, itens) {
  return el("nav", { class: "abas", "aria-label": "Seções da página" }, itens.map(([chave, nome]) =>
    el("a", { href: `#${pagina}?aba=${chave}`, "aria-current": chave === atual ? "true" : null }, nome)));
}
export const abaValida = (parametros, itens) =>
  (itens.some(([chave]) => chave === parametros.get("aba")) ? parametros.get("aba") : itens[0][0]);

export function seletor(nome, opcoes, atual, aoMudar) {
  return el("label", { class: "campo" }, nome, el("select", { onchange: (e) => aoMudar(e.target.value) },
    opcoes.map(([valor, texto]) => el("option", { value: valor, selected: String(valor) === String(atual) }, texto))));
}

export const etiqueta = (texto, tom) => el("span", { class: "etiqueta", "data-tom": tom }, texto);
export const etiquetaCategoria = (chave) =>
  el("span", { class: "categoria" }, el("i", { class: "marca", estilo: { background: cor(CATEGORIAS[chave].cor) } }), CATEGORIAS[chave].nome);

/** Cinco traços, para comparar notas sem depender de cor. */
export function relevancia(nota, motivos = []) {
  if (!nota) return el("span", { class: "nota" }, "Sem nota");
  return comDica(el("span", { class: "relevancia", tabindex: 0, "aria-label": `Relevância ${nota} de 5` },
    [1, 2, 3, 4, 5].map((i) => el("i", { class: i <= nota ? "cheio" : null })), el("span", {}, `${nota} de 5`)),
  { titulo: `Relevância ${nota} de 5`, nota: motivos.join("; ") });
}

export const quando = (e) => (e.publicado_em
  ? el("time", { datetime: e.publicado_em }, data(e.publicado_em))
  : el("span", { title: "A fonte não informa a data de publicação" }, `Sem data, coletado em ${data(e.coletado_em)}`));

/** O resumo cobre só o que a fonte entregou; sem isto, ele pareceria completo. */
export const avisoLeitura = (leitura) => ({
  trecho: "A fonte só entregou um trecho. O resumo cobre só essa parte.",
  titulo: "A fonte só entregou o título. Abra a matéria para confirmar.",
  ficha: "Feito a partir da ficha do registro ou do resumo do estudo.",
})[leitura] ?? null;

export const linkEvento = (e, maximo = 140) => el("a", { href: `#evento?id=${e.id ?? e.evento_id}` }, resumir(e.titulo, maximo));

/** Lista curta de acontecimentos, com data e fonte. */
export function listaEventos(itens, nada = "Nenhum acontecimento encontrado.") {
  if (!itens.length) return el("p", { class: "nota" }, nada);
  return el("ul", { class: "linhas" }, itens.map((e) => el("li", {},
    linkEvento(e), el("p", { class: "nota" }, quando(e), e.fonte && `, ${e.fonte}`))));
}

/** Situação da norma, tipo de estudo e temas em uma frase. */
export function resumoClassificacao(e) {
  const partes = [];
  if (e.natureza) {
    const situacao = e.situacao_norma ?? e.situacao;
    partes.push([NATUREZAS[e.natureza], situacao !== "nao_se_aplica" && SITUACOES[situacao].toLowerCase(),
      e.prazo_em && `prazo ${data(e.prazo_em)}`].filter(Boolean).join(", "));
  }
  if (e.evidencia) partes.push([EVIDENCIAS[e.evidencia], ...(e.especies ?? [])].join(", "));
  if (e.temas?.length) partes.push(`Temas: ${e.temas.join(", ")}`);
  if (e.areas?.length) partes.push(`Áreas: ${e.areas.map((a) => AREAS[a]).join(", ")}`);
  return partes.length ? `${partes.join(". ")}.` : "";
}

export const ALERTA_VISTO = "alertas_vistos";

export function linhaAlerta(a, { visto, aoVer } = {}) {
  const prazo = a.prazo_em && (a.dias_restantes === 0 ? "Prazo termina hoje"
    : `Prazo em ${plural(a.dias_restantes, "dia", "dias")}, até ${data(a.prazo_em)}`);
  return el("li", { class: `alerta alerta-${a.nivel}${visto ? " visto" : ""}` },
    el("div", {},
      el("p", { class: "alerta-topo" },
        el("strong", {}, a.nivel === "critico" ? "Crítico" : "Atenção"),
        a.categoria ? etiquetaCategoria(a.categoria) : el("span", {}, "Operação"),
        el("span", { class: "nota" }, prazo ?? (a.tipo === "operacao" ? `Última em ${data(a.coletado_em)}` : a.publicado_em ? data(a.publicado_em) : `Sem data, coletado em ${data(a.coletado_em)}`))),
      a.evento_id ? linkEvento(a, 150) : el("a", { href: a.tipo === "operacao" ? "#configuracoes" : "#fontes" }, a.titulo),
      a.motivo && el("p", { class: "nota" }, resumir(a.motivo, 150)),
      a.relacionados.length > 0 && el("p", { class: "nota" }, "Mesmo assunto: ",
        a.relacionados.map((r, i) => [i ? "; " : "", linkEvento(r, 90)]))),
    aoVer && el("button", { type: "button", class: "ligacao", onclick: aoVer }, visto ? "Marcar como não lido" : "Marcar como lido"));
}

export const evidencias = (itens) => itens.map((e, i) =>
  [i ? "; " : "", e.id ? linkEvento(e, 90) : linkExterno(e.url, resumir(e.titulo, 90))]);

export const lidaEm = (iso) => (iso ? `Lida em ${dataHora(iso)}` : "Ainda não lida");
