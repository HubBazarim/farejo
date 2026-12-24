// Mapas do Brasil usados em mais de uma tela.

import { el, nomeCidade, num, plural } from "./base.js";
import { legenda, mapaBrasil } from "./graficos.js";
import { minha } from "./empresa.js";

const abrirCidade = (codigo) => { location.hash = `cidade?codigo=${codigo}`; };

/** Separa as cidades por quem tem loja aberta nelas. */
export function presenca(mapa) {
  const grupos = { ambas: [], minha: [], rival: [], breve: [] };
  for (const c of mapa.cidades) {
    if (c.proprias && c.rivais) grupos.ambas.push(c);
    else if (c.proprias) grupos.minha.push(c);
    else if (c.rivais) grupos.rival.push(c);
    else if (c.proprias_em_breve || c.anunciadas) grupos.breve.push(c);
  }
  return grupos;
}

export async function mapaPresenca(mapa) {
  const grupos = presenca(mapa);
  const proprias = new Set(mapa.redes.filter((r) => r.propria).map((r) => r.nome));
  const estilo = {
    ambas: { cor: "expansao", borda: "concorrencia" }, minha: { cor: "expansao" },
    rival: { cor: "concorrencia" }, breve: { cor: "painel", borda: "neutro" },
  };
  const pontos = Object.entries(grupos).flatMap(([tipo, cidades]) => cidades.map((c) => ({
    ...estilo[tipo], latitude: c.latitude, longitude: c.longitude, nome: nomeCidade(c),
    raio: tipo === "breve" ? 3.4 : 3.2 + 1.5 * Math.sqrt(c.proprias + c.rivais),
    dica: {
      titulo: nomeCidade(c),
      linhas: Object.entries(c.redes).map(([rede, [abertas, anunciadas]]) => [rede,
        [abertas && plural(abertas, "aberta", "abertas"), anunciadas && `${anunciadas} em breve`].filter(Boolean).join(", "),
        proprias.has(rede) ? "expansao" : "concorrencia"]),
      nota: c.clinicas ? `${num(c.clinicas)} clínicas veterinárias. Clique para abrir a cidade.` : "Clique para abrir a cidade.",
    },
    aoAbrir: () => abrirCidade(c.codigo),
  })));
  return el("div", {},
    await mapaBrasil({ pontos, descricao: proprias.size ? `Mapa das cidades com loja da ${minha.nome} e de redes concorrentes` : "Mapa das cidades com loja de rede" }),
    legenda([
      ...(proprias.size ? [
        { nome: `Só ${minha.nome}`, cor: "expansao", forma: "redonda", valor: grupos.minha.length },
        { nome: "Só concorrentes", cor: "concorrencia", forma: "redonda", valor: grupos.rival.length },
        { nome: "As duas", cor: "expansao", borda: "concorrencia", forma: "redonda", valor: grupos.ambas.length },
      ] : [{ nome: "Com loja aberta", cor: "concorrencia", forma: "redonda", valor: grupos.rival.length }]),
      { nome: "Só em breve", cor: "painel", borda: "neutro", forma: "redonda", valor: grupos.breve.length },
    ]));
}

/** Cidades do ranking, com o ponto maior onde o índice é maior. */
export async function mapaRanking(mapa, uf, aoEstado) {
  const cidades = mapa.cidades.filter((c) => c.posicao);
  return el("div", {},
    await mapaBrasil({
      descricao: "Mapa das cidades que entraram no ranking",
      aoEstado, siglas: true,
      estados: (sigla) => ({ marcado: sigla === uf, nome: `Filtrar por ${sigla}` }),
      pontos: cidades.map((c) => ({
        latitude: c.latitude, longitude: c.longitude, nome: nomeCidade(c),
        cor: c.posicao <= 10 ? "expansao" : "neutro", raio: 3 + (c.indice / 100) * 9,
        dica: {
          titulo: `${c.posicao}. ${nomeCidade(c)}`,
          linhas: [["Índice", `${c.indice} de 100`], ["Clínicas", num(c.clinicas)], ["Concorrentes diretos", num(c.concorrentes)]],
          nota: "Clique para abrir a cidade.",
        },
        aoAbrir: () => abrirCidade(c.codigo),
      })),
    }),
    legenda([
      { nome: "Dez primeiras do índice", cor: "expansao", forma: "redonda" },
      { nome: "Demais cidades do ranking", cor: "neutro", forma: "redonda" },
    ]));
}

export async function mapaCobertura(estados, uf, aoEstado) {
  const razao = (e) => (e.proprias ? e.clinicas / e.proprias : null);
  const maximo = Math.max(...estados.map(razao).filter(Boolean));
  const porUf = Object.fromEntries(estados.map((e) => [e.uf, e]));
  return el("div", {},
    await mapaBrasil({
      descricao: `Mapa de clínicas veterinárias por unidade da ${minha.nome} em cada estado`,
      aoEstado, siglas: true,
      estados: (sigla) => {
        const e = porUf[sigla];
        if (!e) return {};
        const valor = razao(e);
        return {
          marcado: sigla === uf, nome: `Filtrar por ${sigla}`, tom: "expansao",
          forca: valor === null ? 0 : Math.round(16 + 64 * (valor / maximo)),
          texto: valor === null ? `${sigla} –` : `${sigla} ${num(valor)}`,
          dica: {
            titulo: sigla,
            linhas: [["Clínicas por unidade", valor === null ? "Sem unidade" : num(valor)], ["Clínicas", num(e.clinicas)],
              [`Unidades da ${minha.nome}`, `${e.proprias}${e.proprias_em_breve ? ` e ${e.proprias_em_breve} em breve` : ""}`],
              ["Lojas de redes concorrentes", num(e.rivais)]],
          },
        };
      },
    }),
    el("p", { class: "nota" }, "O número é a quantidade de clínicas para cada unidade aberta da empresa. Traço: estado sem unidade aberta. Quanto mais cheia a cor, menor a cobertura."));
}
