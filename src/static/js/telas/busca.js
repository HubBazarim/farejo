// Busca global: lista do cabeçalho e página de resultados.

import { TIPOS, api, data, el, num, plural } from "../base.js";
import { grade, painel, titulo, vazio } from "../componentes.js";

const GRUPOS = {
  empresas: ["Empresas", "concorrencia", (i) => `#empresa?id=${i.id}`],
  cidades: ["Cidades", "expansao", (i) => `#cidade?codigo=${i.id}`],
  noticias: ["Notícias e movimentos", "geral", (i) => `#evento?id=${i.id}`],
  documentos: ["Documentos regulatórios", "regulatorio", (i) => `#evento?id=${i.id}`],
  estudos: ["Estudos", "inovacao", (i) => `#evento?id=${i.id}`],
  briefings: ["Briefings", "geral", (i) => `#relatorios?briefing=${i.id}`],
  fontes: ["Fontes", "geral", (i) => `#fontes?fonte=${i.id}`],
};

function detalhe(grupo, i) {
  if (grupo === "empresas") return i.propria ? "Minha empresa" : TIPOS[i.detalhe];
  if (grupo === "cidades") return `${i.populacao ? `${num(i.populacao)} habitantes, ` : ""}região de ${i.detalhe}`;
  if (grupo === "briefings") return `Período até ${data(i.data)}`;
  if (grupo === "fontes") return i.detalhe;
  return `${i.data ? data(i.data) : "Sem data"}, ${i.detalhe}`;
}

const resultado = (grupo, i) => el("a", { href: GRUPOS[grupo][2](i) }, i.nome, el("small", { class: "nota quebra" }, detalhe(grupo, i)));

export const gruposBusca = ({ grupos }, maximo) => grupos.flatMap((g) => [
  el("h3", {}, GRUPOS[g.grupo][0], el("span", {}, num(g.total))), ...g.itens.slice(0, maximo).map((i) => resultado(g.grupo, i))]);

export async function telaBusca(parametros) {
  const termo = (parametros.get("termo") ?? "").trim();
  if (termo.length < 2) return [titulo("Busca", "Digite pelo menos duas letras no campo do topo.")];
  const r = await api(`busca?termo=${encodeURIComponent(termo)}`);
  return [
    titulo(`Resultados para “${termo}”`, r.total ? plural(r.total, "registro encontrado", "registros encontrados") : null),
    r.total ? grade(r.grupos.map((g) => painel({
      nome: GRUPOS[g.grupo][0], sobre: g.total > g.itens.length ? `Mostrando ${g.itens.length} de ${num(g.total)}.` : null, largura: 6, tom: GRUPOS[g.grupo][1],
      acao: ["noticias", "documentos", "estudos"].includes(g.grupo) && g.total > g.itens.length && el("a", { class: "ligacao", href: `#eventos?busca=${encodeURIComponent(termo)}` }, "Ver nos eventos"),
      corpo: el("ul", { class: "linhas" }, g.itens.map((i) => el("li", {}, resultado(g.grupo, i)))),
    }))) : vazio("Nada encontrado nos dados coletados. Isso não prova que o assunto não exista: tente outra grafia ou veja quais fontes são lidas.",
      el("a", { class: "botao botao-secundario", href: "#fontes" }, "Ver fontes")),
  ];
}
