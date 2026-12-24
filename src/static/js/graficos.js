// Gráficos em SVG e HTML, sem biblioteca externa. Nenhum deles inventa ou completa valores.

import { cor, el, enxuto, num, sv } from "./base.js";

// --- Dica ao passar o mouse ou focar ---------------------------------------------

const caixaDica = el("div", { class: "dica", role: "status", hidden: true });
document.body.append(caixaDica);

function mostrarDica({ titulo, linhas = [], nota }, x, y) {
  caixaDica.replaceChildren(
    titulo ? el("strong", {}, titulo) : "",
    ...linhas.map(([nome, valor, tom]) => el("p", {},
      tom ? el("i", { class: "marca", estilo: { background: cor(tom) } }) : "",
      el("span", {}, nome), el("b", {}, valor))),
    nota ? el("small", {}, nota) : "");
  caixaDica.hidden = false;
  const { width, height } = caixaDica.getBoundingClientRect();
  const esquerda = x + 16 + width > innerWidth ? x - width - 14 : x + 16;
  const topo = y + 16 + height > innerHeight ? y - height - 12 : y + 16;
  caixaDica.style.transform = `translate(${Math.max(4, esquerda)}px, ${Math.max(4, topo)}px)`;
}

export function esconderDica() { caixaDica.hidden = true; }

export function comDica(no, conteudo) {
  const ler = typeof conteudo === "function" ? conteudo : () => conteudo;
  no.addEventListener("pointermove", (e) => mostrarDica(ler(e), e.clientX, e.clientY));
  no.addEventListener("pointerleave", esconderDica);
  no.addEventListener("focus", (e) => {
    if (!no.matches(":focus-visible")) return;
    const r = no.getBoundingClientRect();
    mostrarDica(ler(e), r.left + r.width / 2, r.bottom - 8);
  });
  no.addEventListener("blur", esconderDica);
  return no;
}

// --- Apoio --------------------------------------------------------------------------

/** Redesenha quando a largura muda, para o texto ter sempre o mesmo tamanho. */
function responsivo(altura, descricao, desenhar) {
  const caixa = el("div", { class: "grafico", role: "img", "aria-label": descricao, estilo: { height: `${altura}px` } });
  let largura = 0;
  new ResizeObserver(([medida]) => {
    const nova = Math.floor(medida.contentRect.width);
    if (!nova || nova === largura) return;
    largura = nova;
    caixa.replaceChildren(desenhar(nova));
  }).observe(caixa);
  return caixa;
}

function escala(maximo, inteiro, partes = 4) {
  if (maximo <= 0) return { topo: 1, marcas: [0, 1] };
  const bruto = maximo / partes;
  const ordem = 10 ** Math.floor(Math.log10(bruto));
  let passo = [1, 2, 2.5, 5, 10].map((m) => m * ordem).find((p) => p >= bruto);
  if (inteiro) passo = Math.max(1, Math.ceil(passo));
  const topo = Math.ceil(maximo / passo - 1e-9) * passo;
  const marcas = [];
  for (let v = 0; v <= topo + passo / 1e6; v += passo) marcas.push(v);
  return { topo, marcas };
}

export function legenda(itens) {
  return el("ul", { class: "legenda" }, itens.map((i) => el("li", {},
    el("i", { class: `marca ${i.forma ?? ""}`, estilo: { background: i.vazado ? "transparent" : cor(i.cor), "border-color": cor(i.borda ?? i.cor) } }),
    i.nome, i.valor !== undefined && el("b", {}, i.valor))));
}

// --- Barras horizontais: rankings e comparações ----------------------------------------

/** itens: { nome, valor, partes?: [{ valor, cor, nome }], texto?, nota?, href?, dica?, destaque? } */
export function barras(itens, { tom = "geral", maximo, formato = num } = {}) {
  const teto = maximo ?? Math.max(...itens.map((i) => i.valor), 1);
  return el("ul", { class: "barras" }, itens.map((i) => {
    const partes = i.partes ?? [{ valor: i.valor, cor: i.cor ?? tom }];
    const linha = el(i.href ? "a" : "div", { class: `barra${i.destaque ? " destaque" : ""}`, href: i.href, tabindex: i.href ? null : 0 },
      el("span", { class: "barra-nome" }, i.nome, i.nota && el("small", {}, i.nota)),
      el("span", { class: "trilho" }, partes.filter((p) => p.valor > 0).map((p) =>
        el("i", { class: p.vazado ? "vazado" : null, estilo: { width: `${(p.valor / teto) * 100}%`, "--tom": cor(p.cor) } }))),
      el("b", {}, i.texto ?? formato(i.valor)));
    return el("li", {}, comDica(linha, i.dica ?? { titulo: i.nome, linhas: partes.map((p) => [p.nome ?? "Valor", formato(p.valor), p.cor]) }));
  }));
}

// --- Faixas: entre que posições cada item varia ------------------------------------------------

/** itens: { nome, de, ate, atual, cor, texto, href, dica }; corte: última posição do grupo de cima. */
export function faixas(itens, { corte } = {}) {
  const fim = Math.max(...itens.map((i) => Math.max(i.ate, i.atual)), 1);
  const lugar = (posicao) => `${((posicao - 1) / fim) * 100}%`;
  return el("ul", { class: "barras de-faixas" }, itens.map((i) => el("li", {}, comDica(
    el("a", { class: "barra", href: i.href },
      el("span", { class: "barra-nome" }, i.nome),
      el("span", { class: "faixa-posicoes" },
        corte && corte < fim && el("i", { class: "faixa-corte", estilo: { left: lugar(corte + 1) } }),
        el("i", { class: "faixa-barra", estilo: { left: lugar(i.de), width: `${((i.ate - i.de + 1) / fim) * 100}%`, "--tom": cor(i.cor) } }),
        el("i", { class: "faixa-atual", estilo: { left: `${((i.atual - 0.5) / fim) * 100}%` } })),
      el("b", {}, i.texto)), i.dica))));
}

// --- Colunas: quantidades por período -----------------------------------------------------

/** series: [{ nome, cor, valores }]; base: linha de números sob o eixo, como { nome, valores }. */
export function colunas({ rotulos, titulos = rotulos, series, altura = 236, formato = num, base, descricao, notas }) {
  const totais = rotulos.map((_, i) => series.reduce((s, x) => s + x.valores[i], 0));
  const { topo, marcas } = escala(Math.max(...totais), true);
  return responsivo(altura, descricao, (largura) => {
    const m = { e: 34, d: 6, t: 10, b: base ? 46 : 26 };
    const util = altura - m.t - m.b;
    const passo = (largura - m.e - m.d) / rotulos.length;
    const l = Math.min(34, passo * 0.62);
    const y = (v) => m.t + util - (v / topo) * util;
    const pular = Math.ceil(44 / passo);
    const svg = sv("svg", { width: largura, height: altura, viewBox: `0 0 ${largura} ${altura}` });
    for (const v of marcas) {
      svg.append(sv("line", { class: v ? "linha-grade" : "eixo", x1: m.e, x2: largura - m.d, y1: y(v), y2: y(v) }),
        sv("text", { class: "marca-eixo", x: m.e - 8, y: y(v) + 4, "text-anchor": "end" }, formato(v)));
    }
    rotulos.forEach((rotulo, i) => {
      const centro = m.e + passo * (i + 0.5);
      let acumulado = 0;
      const visiveis = series.filter((s) => s.valores[i] > 0);
      visiveis.forEach((s, k) => {
        const baixo = y(acumulado);
        acumulado += s.valores[i];
        const alto = y(acumulado);
        // Dois pixels de fundo separam as partes empilhadas.
        const h = Math.max(1.5, baixo - alto - (k < visiveis.length - 1 ? 2 : 0));
        const r = k === visiveis.length - 1 ? Math.min(4, h) : 0;
        const x0 = centro - l / 2;
        svg.append(sv("path", {
          estilo: { fill: cor(s.cor) },
          d: `M${x0} ${baixo}V${baixo - h + r}q0 ${-r} ${r} ${-r}H${x0 + l - r}q${r} 0 ${r} ${r}V${baixo}Z`,
        }));
      });
      if (i % pular === (rotulos.length - 1) % pular) {
        svg.append(sv("text", { class: "marca-eixo", x: centro, y: m.t + util + 17, "text-anchor": "middle" }, rotulo));
      }
      if (base) svg.append(sv("text", { class: "marca-base", x: centro, y: altura - 6, "text-anchor": "middle" }, base.valores[i]));
      svg.append(comDica(sv("rect", { class: "alvo", x: m.e + passo * i, y: m.t, width: passo, height: util }), {
        titulo: titulos[i],
        linhas: visiveis.length ? [...visiveis].reverse().map((s) => [s.nome, formato(s.valores[i]), s.cor]) : [["Nenhum registro", ""]],
        nota: notas?.[i] ?? (base ? `${base.nome}: ${base.valores[i]}` : undefined),
      }));
    });
    return svg;
  });
}

// --- Linhas: evolução ---------------------------------------------------------------------------

/** series: [{ nome, cor, pontos: [[x, y]] }], com x crescente e igual em todas. */
export function linhas({ series, altura = 236, formato = enxuto, formatoX = String, doZero = true, descricao, nomes = series.length > 1, area = doZero && series.length === 1, simples = false }) {
  const xs = series[0].pontos.map((p) => p[0]);
  const todos = series.flatMap((s) => s.pontos.map((p) => p[1]));
  const minimo = doZero ? 0 : Math.min(...todos);
  const faixa = Math.max(...todos) - minimo || 1;
  const folga = doZero ? 0 : faixa * 0.12;
  const { topo, marcas } = doZero ? escala(Math.max(...todos), todos.every(Number.isInteger))
    : { topo: minimo + faixa + folga, marcas: [0, 1, 2, 3].map((i) => minimo + (faixa * i) / 3) };
  const piso = minimo - folga;
  return responsivo(altura, descricao, (largura) => {
    const m = simples ? { e: 4, d: 8, t: 8, b: 4 }
      : { e: Math.max(...marcas.map((v) => formato(v).length)) * 7 + 12, d: nomes ? 104 : 14, t: 12, b: 26 };
    const x = (i) => m.e + (xs.length > 1 ? i / (xs.length - 1) : 0.5) * (largura - m.e - m.d);
    const y = (v) => m.t + (1 - (v - piso) / (topo - piso)) * (altura - m.t - m.b);
    const svg = sv("svg", { width: largura, height: altura, viewBox: `0 0 ${largura} ${altura}` });
    if (!simples) {
      for (const v of marcas) {
        svg.append(sv("line", { class: "linha-grade", x1: m.e, x2: largura - m.d, y1: y(v), y2: y(v) }),
          sv("text", { class: "marca-eixo", x: m.e - 8, y: y(v) + 4, "text-anchor": "end" }, formato(v)));
      }
      const cabem = Math.max(2, Math.floor((largura - m.e - m.d) / 78));
      const pular = Math.max(1, Math.ceil((xs.length - 1) / (cabem - 1)));
      for (let i = xs.length - 1; i >= 0; i -= pular) {
        svg.append(sv("text", { class: "marca-eixo", x: x(i), y: altura - 7, "text-anchor": i === xs.length - 1 && !nomes ? "end" : i === 0 ? "start" : "middle" }, formatoX(xs[i])));
      }
    }
    const pontas = [];
    for (const s of series) {
      const d = s.pontos.map((p, i) => `${i ? "L" : "M"}${x(i).toFixed(1)} ${y(p[1]).toFixed(1)}`).join("");
      if (area) svg.append(sv("path", { class: "area", estilo: { fill: cor(s.cor) }, d: `${d}L${x(xs.length - 1)} ${altura - m.b}L${x(0)} ${altura - m.b}Z` }));
      svg.append(sv("path", { class: "linha", estilo: { stroke: cor(s.cor) }, d }));
      const fim = y(s.pontos.at(-1)[1]);
      svg.append(sv("circle", { class: "ponta", cx: x(xs.length - 1), cy: fim, r: 4, estilo: { fill: cor(s.cor) } }));
      if (nomes) pontas.push({ nome: s.nome, y: fim });
    }
    // Afasta os nomes que cairiam um sobre o outro.
    pontas.sort((a, b) => a.y - b.y).forEach((p, i) => {
      if (i) p.y = Math.max(p.y, pontas[i - 1].y + 15);
      svg.append(sv("text", { class: "nome-serie", x: largura - m.d + 12, y: p.y + 4 }, p.nome));
    });
    const guia = sv("line", { class: "guia", y1: m.t, y2: altura - m.b, x1: 0, x2: 0, visibility: "hidden" });
    const alvo = sv("rect", { class: "alvo", x: 0, y: 0, width: largura, height: altura });
    comDica(alvo, (e) => {
      const px = e.clientX - svg.getBoundingClientRect().left;
      const i = Math.max(0, Math.min(xs.length - 1, Math.round(((px - m.e) / (largura - m.e - m.d)) * (xs.length - 1))));
      guia.setAttribute("x1", x(i));
      guia.setAttribute("x2", x(i));
      guia.setAttribute("visibility", "visible");
      return { titulo: formatoX(xs[i], true), linhas: series.map((s) => [s.nome, formato(s.pontos[i][1]), s.cor]) };
    });
    alvo.addEventListener("pointerleave", () => guia.setAttribute("visibility", "hidden"));
    svg.append(guia, alvo);
    return svg;
  });
}

// --- Rosca: partes de um todo, com poucas categorias ------------------------------------------------

export function rosca(itens, { centro, unidade, descricao }) {
  const total = itens.reduce((s, i) => s + i.valor, 0);
  const raio = 62;
  const volta = 2 * Math.PI * raio;
  let inicio = 0;
  const svg = sv("svg", { viewBox: "0 0 168 168", class: "rosca", role: "img", "aria-label": descricao });
  for (const i of itens) {
    const parte = (i.valor / total) * volta;
    svg.append(comDica(sv("circle", {
      cx: 84, cy: 84, r: raio, class: "fatia", transform: "rotate(-90 84 84)", estilo: { stroke: cor(i.cor) },
      "stroke-dasharray": `${Math.max(1, parte - 2)} ${volta - Math.max(1, parte - 2)}`, "stroke-dashoffset": -inicio,
    }), { titulo: i.nome, linhas: [[unidade, num(i.valor), i.cor], ["Parte do total", `${num((i.valor / total) * 100)}%`]] }));
    inicio += parte;
  }
  svg.append(sv("text", { class: "rosca-total", x: 84, y: 86, "text-anchor": "middle" }, num(total)),
    sv("text", { class: "rosca-nome", x: 84, y: 104, "text-anchor": "middle" }, centro));
  return el("div", { class: "rosca-caixa" }, svg,
    el("ul", { class: "rosca-lista" }, itens.map((i) => el("li", {},
      el("i", { class: "marca", estilo: { background: cor(i.cor) } }), el("span", {}, i.nome),
      el("b", {}, num(i.valor)), el("small", {}, `${num((i.valor / total) * 100)}%`)))));
}

// --- Matriz: cruzamento de duas listas -----------------------------------------------------------------

/** ler(linha, coluna) devolve { valor, texto?, dica? } ou null. Quanto maior, mais cheia a cor. */
export function matriz({ linhas: ls, colunas: cs, ler, tomDe, nomeLinha = "", estreita = false }) {
  const celulas = ls.map((l) => cs.map((c) => ler(l, c)));
  const maximo = Math.max(...celulas.flat().map((c) => c?.valor ?? 0), 1);
  return el("div", { class: "rolagem" }, el("table", { class: `matriz${estreita ? " estreita" : ""}` },
    el("thead", {}, el("tr", {}, el("th", {}, nomeLinha), cs.map((c) => el("th", { scope: "col" }, c.nome ?? c)))),
    el("tbody", {}, ls.map((l, i) => el("tr", {},
      el("th", { scope: "row" }, l.href ? el("a", { href: l.href }, l.nome) : l.nome ?? l),
      cs.map((c, j) => {
        const dado = celulas[i][j];
        if (!dado?.valor) return el("td", {}, el("span", { class: "celula vazia" }, dado?.texto ?? ""));
        const celula = el("span", { class: "celula", tabindex: 0, estilo: {
          "--tom": cor(tomDe(l, c)), "--forca": `${Math.round(22 + 42 * Math.sqrt(dado.valor / maximo))}%` } },
        dado.texto ?? num(dado.valor));
        return el("td", {}, comDica(celula, dado.dica ?? { titulo: `${l.nome ?? l}, ${c.nome ?? c}`, linhas: [["Valor", num(dado.valor)]] }));
      }))))));
}

// --- Mapa do Brasil ------------------------------------------------------------------------------------------

let contorno;
const lerContorno = () => (contorno ??= fetch("dados/brasil.json").then((r) => {
  if (!r.ok) throw new Error("O desenho do mapa não foi encontrado.");
  return r.json();
}));

/**
 * estados: (uf) => { tom?, forca?, dica?, marcado? }
 * pontos: [{ latitude, longitude, raio, cor, borda?, dica, aoAbrir, nome }]
 */
// Goiás envolve o Distrito Federal: sem afastar os dois nomes, um cobre o outro.
const AFASTAR = { GO: [-16, 14], DF: [16, -4] };

export async function mapaBrasil({ estados = () => ({}), pontos = [], aoEstado, descricao, siglas = false }) {
  const malha = await lerContorno();
  const svg = sv("svg", { class: "mapa", viewBox: `0 0 ${malha.largura} ${malha.altura}`, role: "group", "aria-label": descricao });
  const nomes = sv("g", { class: "mapa-siglas" });
  for (const [uf, { d, c }] of Object.entries(malha.estados)) {
    const e = estados(uf);
    const forma = sv("path", {
      d, class: `estado-uf${e.marcado ? " marcado" : ""}${aoEstado ? " clicavel" : ""}`,
      estilo: e.tom ? { "--tom": cor(e.tom), "--forca": `${e.forca}%` } : { "--forca": "0%" },
      ...(aoEstado && { tabindex: 0, role: "button", "aria-label": e.nome ?? uf, "aria-pressed": String(Boolean(e.marcado)), onclick: () => aoEstado(uf),
        onkeydown: (t) => { if (t.key === "Enter" || t.key === " ") { t.preventDefault(); aoEstado(uf); } } }),
    });
    svg.append(e.dica ? comDica(forma, e.dica) : forma);
    const [dx, dy] = AFASTAR[uf] ?? [0, 0];
    if (siglas) nomes.append(sv("text", { x: c[0] + dx, y: c[1] + 4 + dy, "text-anchor": "middle" }, e.texto ?? uf));
  }
  svg.append(nomes);
  // Os maiores primeiro, para os pequenos ficarem por cima e poderem ser clicados.
  for (const p of [...pontos].sort((a, b) => b.raio - a.raio)) {
    const ponto = sv("circle", {
      class: `ponto${p.borda ? " dupla" : ""}`, r: p.raio, tabindex: p.aoAbrir ? 0 : null, role: p.aoAbrir ? "button" : null, "aria-label": p.nome,
      cx: (p.longitude - malha.oeste) * malha.escala, cy: (malha.norte - p.latitude) * malha.escala,
      estilo: { fill: cor(p.cor), ...(p.borda && { stroke: cor(p.borda) }) },
      onclick: p.aoAbrir, onkeydown: p.aoAbrir && ((t) => { if (t.key === "Enter") p.aoAbrir(); }),
    });
    svg.append(comDica(ponto, p.dica));
  }
  return svg;
}
