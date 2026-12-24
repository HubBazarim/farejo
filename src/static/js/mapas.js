// Mapa do Brasil: desenho, aproximação por estado e as três leituras usadas nas telas.

import { ESTADOS, cor, el, nomeCidade, num, plural, sv } from "./base.js";
import { barras, comDica, legenda } from "./graficos.js";
import { minha } from "./empresa.js";

const abrirCidade = (codigo) => { location.hash = `cidade?codigo=${codigo}`; };
const semMovimento = matchMedia("(prefers-reduced-motion: reduce)");

// --- Desenho --------------------------------------------------------------------------------

let contorno;
const lerContorno = () => (contorno ??= fetch("dados/brasil.json").then((r) => {
  if (!r.ok) throw new Error("O desenho do mapa não foi encontrado.");
  return r.json();
}));

// Goiás envolve o Distrito Federal: sem afastar os dois nomes, um cobre o outro.
const AFASTAR = { GO: [-16, 14], DF: [16, -4] };
// Estados estreitos do litoral: o nome fica no mar, ao lado da costa.
const NO_MAR = { RN: [628, 160], PB: [634, 183], PE: [634, 204], AL: [622, 226], SE: [609, 246], ES: [553, 404], RJ: [524, 454] };
const MARGEM = 16;
const MAR = 50;
// Do mais largo ao mais fino: as linhas de água das cartas antigas, no contorno do país.
const AGUA = [[26, 0.05], [17, 0.08], [9, 0.14], [4, 0.3]];

/** Quadro que contém o estado, com folga e na mesma proporção do país. */
function quadroDe(d, inteiro) {
  const n = d.match(/-?\d+(?:\.\d+)?/g).map(Number);
  const xs = n.filter((_, i) => i % 2 === 0);
  const ys = n.filter((_, i) => i % 2 === 1);
  const [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
  const largura = Math.max((x1 - x0) * 1.3, (y1 - y0) * 1.3 * (inteiro[2] / inteiro[3]), 62);
  const altura = largura * (inteiro[3] / inteiro[2]);
  return [(x0 + x1 - largura) / 2, (y0 + y1 - altura) / 2, largura, altura];
}

/**
 * estados: (uf) => { tom?, forca?, dica?, texto? }
 * pontos: [{ codigo, latitude, longitude, raio, cor, borda?, oco?, tipo?, rotulo?, dica, aoAbrir, nome }]
 * aoFocar: chamada com a sigla do estado escolhido, ou null na volta ao país.
 */
async function desenhar({ estados = () => ({}), pontos = [], uf = null, aoFocar, descricao, nomes = 6 }) {
  const malha = await lerContorno();
  const inteiro = [-MARGEM, -MARGEM, malha.largura + 2 * MARGEM + MAR, malha.altura + 2 * MARGEM];
  let foco = null;
  let quadro = inteiro;
  let animacao = 0;
  let largo = 640;
  const svg = sv("svg", { class: "mapa", role: "group", "aria-label": descricao });
  const voltar = el("button", { type: "button", class: "mapa-voltar", hidden: true, onclick: () => focar(null) }, "Ver o Brasil todo");

  // Mar, linha do Equador e Trópico de Capricórnio: dão o norte sem competir com os dados.
  const costa = Object.values(malha.estados).map((e) => e.d).join("");
  svg.append(sv("g", { class: "mapa-agua", "aria-hidden": "true" }, AGUA.map(([largura, forca]) =>
    sv("path", { d: costa, "stroke-width": largura, "stroke-opacity": forca }))));
  for (const [nome, latitude] of [["Equador", 0], ["Trópico de Capricórnio", -23.44]]) {
    const y = (malha.norte - latitude) * malha.escala;
    svg.append(sv("line", { class: "mapa-paralelo", x1: -200, x2: malha.largura + 200, y1: y, y2: y }),
      sv("text", { class: "paralelo-nome", x: malha.largura + MARGEM + MAR - 8, y: y + (latitude ? 15 : -6), "text-anchor": "end" }, nome));
  }

  const tropico = (malha.norte + 23.44) * malha.escala;

  const formas = {};
  const siglas = sv("g", { class: "mapa-siglas", "aria-hidden": "true" });
  for (const [sigla, { d, c }] of Object.entries(malha.estados)) {
    const e = estados(sigla);
    const forma = sv("path", {
      d, class: "estado-uf clicavel", tabindex: 0, role: "button", "aria-label": `Aproximar ${ESTADOS[sigla]}`, "aria-pressed": "false",
      estilo: e.tom ? { "--tom": cor(e.tom), "--forca": `${e.forca}%` } : {},
      onclick: () => focar(foco === sigla ? null : sigla),
      onkeydown: (t) => { if (t.key === "Enter" || t.key === " ") { t.preventDefault(); focar(foco === sigla ? null : sigla); } },
    });
    formas[sigla] = forma;
    svg.append(e.dica ? comDica(forma, e.dica) : forma);
    const [dx, dy] = AFASTAR[sigla] ?? [0, 0];
    if (NO_MAR[sigla]) {
      const [x, y] = NO_MAR[sigla];
      siglas.append(sv("text", { class: "no-mar", x, y: y + 4 }, sigla, e.texto && sv("tspan", { class: "valor", dx: ".35em" }, e.texto)));
      continue;
    }
    siglas.append(sv("text", { x: c[0] + dx, y: c[1] + 4 + dy, "text-anchor": "middle" }, sigla,
      e.texto && sv("tspan", { class: "valor", x: c[0] + dx, dy: "1.05em" }, e.texto)));
  }
  svg.append(siglas);

  // Os maiores primeiro, para os pequenos ficarem por cima e poderem ser clicados. Os destaques vêm depois de todos.
  const marcas = [...pontos].sort((a, b) => (a.frente ?? 0) - (b.frente ?? 0) || b.raio - a.raio).map((p) => {
    const x = (p.longitude - malha.oeste) * malha.escala;
    const y = (malha.norte - p.latitude) * malha.escala;
    const no = sv("g", {
      class: `ponto${p.oco ? " oco" : ""}`, tabindex: 0, role: "button", "aria-label": p.nome, "data-codigo": p.codigo,
      estilo: { "--r": p.raio, "--cor": p.oco ? cor("painel") : cor(p.cor), ...((p.borda || p.oco) && { "--borda": cor(p.borda ?? p.cor) }) },
      onclick: p.aoAbrir, onkeydown: (t) => { if (t.key === "Enter") p.aoAbrir(); },
    }, sv("circle", { class: "halo", cx: x, cy: y }), sv("circle", { class: "nucleo", cx: x, cy: y }),
    (p.borda || p.oco) && sv("circle", { class: "anel", cx: x, cy: y }));
    svg.append(comDica(no, p.dica));
    return { ...p, x, y, no };
  });
  const rotulos = sv("g", { class: "mapa-nomes", "aria-hidden": "true" });
  svg.append(rotulos);

  /** Nome das maiores cidades visíveis, sem deixar um cair sobre o outro. */
  function nomear() {
    const [x0, y0, largura, altura] = quadro;
    const z = largura / largo;
    // O nome do trópico também ocupa lugar.
    const ocupadas = foco ? [] : [{ x: malha.largura + MAR - 150 * z, l: 160 * z, y: tropico + 11 }];
    const novos = [];
    const visiveis = marcas.filter((m) => m.rotulo && !m.no.hasAttribute("hidden") && (!foco || m.uf === foco))
      .sort((a, b) => (b.peso ?? b.raio) - (a.peso ?? a.raio));
    for (const m of visiveis) {
      if (novos.length >= (foco ? 14 : nomes)) break;
      const comprido = m.rotulo.length * 6.7 * z;
      const alto = 15 * z;
      const folga = m.raio * ponto() + 5 * z;
      const lugar = [[m.x + folga, "start"], [m.x - folga - comprido, "end"]].find(([esquerda]) =>
        esquerda > x0 && esquerda + comprido < x0 + largura && m.y > y0 + alto && m.y < y0 + altura - alto
        && !ocupadas.some((o) => esquerda < o.x + o.l + 6 * z && esquerda + comprido + 6 * z > o.x && Math.abs(m.y - o.y) < alto));
      if (!lugar) continue;
      ocupadas.push({ x: lugar[0], l: comprido, y: m.y });
      novos.push(sv("text", { x: lugar[1] === "start" ? lugar[0] : m.x - folga, y: m.y + 4.3 * z, "text-anchor": lugar[1] }, m.rotulo));
    }
    rotulos.replaceChildren(...novos);
  }

  /** Tamanho de uma unidade do ponto. De perto, os pontos ficam um pouco maiores na tela. */
  const ponto = () => (quadro[2] / largo) * Math.min(1.15, Math.max(0.72, largo / 640)) * (inteiro[2] / quadro[2]) ** 0.2;

  function enquadrar(q) {
    quadro = q;
    svg.setAttribute("viewBox", q.map((v) => v.toFixed(2)).join(" "));
    // Letras do mesmo tamanho em qualquer largura e aproximação.
    svg.style.setProperty("--z", (q[2] / largo).toFixed(4));
    svg.style.setProperty("--zp", ponto().toFixed(4));
  }

  function focar(sigla, direto = false) {
    foco = sigla;
    svg.classList.toggle("perto", Boolean(sigla));
    voltar.hidden = !sigla;
    for (const [nome, forma] of Object.entries(formas)) {
      forma.classList.toggle("marcado", nome === sigla);
      forma.setAttribute("aria-pressed", String(nome === sigla));
    }
    cancelAnimationFrame(animacao);
    const de = quadro;
    const ate = sigla ? quadroDe(malha.estados[sigla].d, inteiro) : inteiro;
    if (direto || semMovimento.matches || document.hidden) {
      enquadrar(ate);
      nomear();
    } else {
      rotulos.replaceChildren();
      const inicio = performance.now();
      const passo = (agora) => {
        const t = Math.min(1, Math.max(0, agora - inicio) / 420);
        const suave = 1 - (1 - t) ** 3;
        enquadrar(de.map((v, i) => v + (ate[i] - v) * suave));
        if (t < 1) animacao = requestAnimationFrame(passo);
        else nomear();
      };
      animacao = requestAnimationFrame(passo);
    }
    if (!direto) aoFocar?.(sigla);
  }
  svg.addEventListener("keydown", (e) => { if (e.key === "Escape" && foco) focar(null); });

  enquadrar(inteiro);
  focar(formas[uf] ? uf : null, true);
  new ResizeObserver(([medida]) => {
    // O desenho cabe inteiro na caixa: vale a medida mais apertada.
    const nova = Math.min(medida.contentRect.width, medida.contentRect.height * (inteiro[2] / inteiro[3]));
    if (nova < 1 || Math.abs(nova - largo) < 1) return;
    largo = nova;
    enquadrar(quadro);
    nomear();
  }).observe(svg);
  return {
    no: el("div", { class: "mapa-area" }, voltar, svg),
    acender: (codigo, aceso) => marcas.find((m) => m.codigo === codigo)?.no.classList.toggle("aceso", aceso),
    mostrar: (tipo, visivel) => {
      for (const m of marcas) if (m.tipo === tipo) m.no.toggleAttribute("hidden", !visivel);
      nomear();
    },
  };
}

// --- Peças ao redor do mapa ------------------------------------------------------------------------

/** Moldura escura do mapa. O corpo traz o desenho, a legenda e a leitura do que está à vista. */
export function palco({ nome, sobre, corpo, topo, classe = "", fonte, falta }) {
  return el("section", { class: `palco ${classe}` },
    el("header", { class: "palco-topo" }, el("div", {}, el("h2", {}, nome), sobre && el("p", {}, sobre)), topo),
    corpo,
    el("footer", { class: "painel-pe" }, el("div", {}, el("p", {}, `Fonte: ${fonte}. Período: última coleta.`), falta && el("p", { class: "falta" }, falta))));
}

/** Legenda que também filtra: cada botão mostra ou esconde um tipo de ponto. */
function filtroLegenda(itens, mapa) {
  return el("div", { class: "mapa-legenda", role: "group", "aria-label": "Mostrar no mapa" }, itens.filter((i) => i.valor).map((i) => {
    const botao = el("button", { type: "button", "data-tipo": i.tipo, "aria-pressed": "true", title: "Mostrar ou esconder no mapa", onclick: () => {
      const visivel = botao.getAttribute("aria-pressed") !== "true";
      botao.setAttribute("aria-pressed", String(visivel));
      mapa.mostrar(i.tipo, visivel);
    } }, el("i", { class: "marca redonda", estilo: { background: i.oco ? "transparent" : cor(i.cor), "border-color": cor(i.borda ?? i.cor) } }), i.nome, el("b", {}, num(i.valor)));
    return botao;
  }));
}

const lista = (cidades, mapa, neutra = false) => el("ol", { class: `cidades-mapa${neutra ? " neutra" : ""}` }, cidades.map(({ codigo, lugar, nome, sobre, valor }) => el("li", {},
  el("a", { href: `#cidade?codigo=${codigo}`, onpointerenter: () => mapa.acender(codigo, true), onpointerleave: () => mapa.acender(codigo, false) },
    el("span", { class: "lugar" }, lugar), el("span", {}, el("strong", {}, nome), el("small", {}, sobre)), el("span", { class: "nota-indice" }, valor)))));

// --- Quem está onde ----------------------------------------------------------------------------------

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

export async function mapaPresenca(mapa, { largo = false, uf, aoFocar } = {}) {
  const grupos = presenca(mapa);
  const proprias = new Set(mapa.redes.filter((r) => r.propria).map((r) => r.nome));
  const tomDe = (rede) => (proprias.has(rede) ? "expansao" : "concorrencia");
  const estilo = {
    ambas: { cor: "expansao", borda: "concorrencia" }, minha: { cor: "expansao" },
    rival: { cor: "concorrencia" }, breve: { cor: "neutro", oco: true },
  };
  const abertas = (c) => c.proprias + c.rivais;
  const pontos = Object.entries(grupos).flatMap(([tipo, cidades]) => cidades.map((c) => ({
    ...estilo[tipo], tipo, codigo: c.codigo, uf: c.uf, latitude: c.latitude, longitude: c.longitude, nome: nomeCidade(c), rotulo: c.nome,
    raio: tipo === "breve" ? 3.2 : 2.4 + 1.9 * Math.sqrt(abertas(c)), peso: abertas(c),
    dica: {
      titulo: nomeCidade(c),
      linhas: Object.entries(c.redes).map(([rede, [n, anunciadas]]) => [rede,
        [n && plural(n, "aberta", "abertas"), anunciadas && `${anunciadas} em breve`].filter(Boolean).join(", "), tomDe(rede)]),
      nota: c.clinicas ? `${num(c.clinicas)} clínicas veterinárias. Clique para abrir a cidade.` : "Clique para abrir a cidade.",
    },
    aoAbrir: () => abrirCidade(c.codigo),
  })));

  const semCidade = mapa.redes.filter((r) => r.sem_cidade);
  const leitura = el("div", { class: "leitura-mapa", "aria-live": "polite" });
  // A legenda conta o que está à vista: o país ou o estado aproximado.
  const contar = (sigla) => {
    for (const botao of filtros.children) {
      botao.lastChild.textContent = num(grupos[botao.dataset.tipo].filter((c) => !sigla || c.uf === sigla).length);
    }
  };
  const ler = (sigla) => {
    const cidades = mapa.cidades.filter((c) => (!sigla || c.uf === sigla) && Object.keys(c.redes).length);
    const redes = mapa.redes.map((r) => {
      const soma = (i) => cidades.reduce((s, c) => s + (c.redes[r.nome]?.[i] ?? 0), 0);
      return { nome: r.nome, tom: tomDe(r.nome), abertas: soma(0), breve: soma(1) };
    });
    const comLoja = cidades.filter(abertas).length;
    const maiores = [...cidades].filter(abertas).sort((a, b) => abertas(b) - abertas(a)).slice(0, 7);
    leitura.replaceChildren(
      el("header", {}, el("h3", {}, sigla ? ESTADOS[sigla] : "Brasil"),
        el("span", { class: "nota" }, comLoja ? plural(comLoja, "cidade com loja", "cidades com loja") : "Nenhuma loja destas redes encontrada")),
      barras(redes.map((r) => ({
        nome: r.nome, valor: r.abertas, cor: r.tom, texto: r.breve ? [num(r.abertas), el("small", {}, ` +${r.breve}`)] : num(r.abertas),
        dica: { titulo: `${r.nome}, ${sigla ? ESTADOS[sigla] : "Brasil"}`, linhas: [["Lojas abertas", num(r.abertas), r.tom], ["Em breve", num(r.breve)]], nota: "“Em breve” ainda não atende." },
      })), { maximo: Math.max(...redes.map((r) => r.abertas), 1) }),
      largo && maiores.length ? el("h4", {}, sigla ? "Cidades com mais lojas no estado" : "Cidades com mais lojas") : "",
      largo && maiores.length ? lista(maiores.map((c, i) => ({ codigo: c.codigo, lugar: i + 1, nome: nomeCidade(c), valor: num(abertas(c)),
        sobre: Object.entries(c.redes).filter(([, [n]]) => n).map(([rede, [n]]) => `${rede} ${n}`).join(", ") })), desenho, true) : "",
      !sigla && semCidade.length ? el("p", { class: "nota" }, `Fora do mapa, sem cidade identificada: ${semCidade.map((r) => `${plural(r.sem_cidade, "loja", "lojas")} da ${r.nome}`).join(", ")}.`) : "");
  };
  const desenho = await desenhar({
    pontos, uf, nomes: largo ? 9 : 5, aoFocar: (sigla) => { ler(sigla); contar(sigla); aoFocar?.(sigla); },
    descricao: proprias.size ? `Mapa das cidades com loja da ${minha.nome} e de redes concorrentes` : "Mapa das cidades com loja de rede",
  });
  ler(uf ?? null);
  const filtros = filtroLegenda([
    ...(proprias.size ? [
      { tipo: "minha", nome: `Só ${minha.nome}`, cor: "expansao", valor: grupos.minha.length },
      { tipo: "rival", nome: "Só concorrentes", cor: "concorrencia", valor: grupos.rival.length },
      { tipo: "ambas", nome: "As duas", cor: "expansao", borda: "concorrencia", valor: grupos.ambas.length },
    ] : [{ tipo: "rival", nome: "Com loja aberta", cor: "concorrencia", valor: grupos.rival.length }]),
    { tipo: "breve", nome: "Só em breve", cor: "neutro", oco: true, valor: grupos.breve.length },
  ], desenho);
  contar(uf ?? null);
  return el("div", { class: `palco-corpo${largo ? " lado" : ""}` }, el("div", { class: "palco-corpo" }, desenho.no, filtros), leitura);
}

// --- Cidades para investigar ----------------------------------------------------------------------------

/** O ponto é maior onde o índice é maior. */
export async function mapaRanking(mapa, novas, uf, aoFocar) {
  const cidades = mapa.cidades.filter((c) => c.posicao);
  const leitura = el("div", { class: "leitura-mapa", "aria-live": "polite" });
  const ler = (sigla) => {
    const vistas = novas.filter((c) => !sigla || c.uf === sigla);
    leitura.replaceChildren(
      el("header", {}, el("h3", {}, sigla ? ESTADOS[sigla] : "As mais bem colocadas"), el("span", { class: "nota" }, plural(vistas.length, "cidade no ranking", "cidades no ranking"))),
      vistas.length ? lista(vistas.slice(0, 8).map((c) => ({ codigo: c.codigo, lugar: `${c.posicao}ª`, nome: nomeCidade(c), valor: c.indice,
        sobre: `${num(c.clinicas)} clínicas; ${c.redes_rivais ?? "nenhuma rede encontrada"}` })), desenho)
        : el("p", { class: "nota" }, "Nenhuma cidade deste estado entrou no ranking. A tabela abaixo explica por quê."),
      vistas.length > 8 ? el("p", { class: "nota" }, "As demais estão na tabela abaixo.") : "");
  };
  const desenho = await desenhar({
    descricao: "Mapa das cidades que entraram no ranking", uf, nomes: 10, aoFocar: (sigla) => { ler(sigla); aoFocar(sigla); },
    pontos: cidades.map((c) => ({
      codigo: c.codigo, uf: c.uf, latitude: c.latitude, longitude: c.longitude, nome: nomeCidade(c), rotulo: `${c.posicao}. ${c.nome}`, peso: -c.posicao,
      cor: c.posicao <= 10 ? "expansao" : "neutro", frente: c.posicao <= 10 ? 1 : 0,
      // Com centenas de cidades, as demais encolhem para não virar uma mancha.
      raio: (2.6 + (c.indice / 100) * 8) * (c.posicao > 10 && cidades.length > 150 ? 0.45 : 1),
      dica: {
        titulo: `${c.posicao}. ${nomeCidade(c)}`,
        linhas: [["Índice", `${c.indice} de 100`], ["Clínicas", num(c.clinicas)], ["Concorrentes diretos", num(c.concorrentes)]],
        nota: "Clique para abrir a cidade.",
      },
      aoAbrir: () => abrirCidade(c.codigo),
    })),
  });
  ler(uf);
  return el("div", { class: "palco-corpo lado" },
    el("div", { class: "palco-corpo" }, desenho.no, el("div", { class: "mapa-legenda" }, legenda([
      { nome: "Dez primeiras do índice", cor: "expansao", forma: "redonda" },
      { nome: "Demais cidades do ranking", cor: "neutro", forma: "redonda" }]),
    el("p", {}, "Ponto maior, índice maior. Clique em um estado para aproximar."))), leitura);
}

// --- Clínicas para cada unidade ---------------------------------------------------------------------------

export async function mapaCobertura(estados, uf, aoFocar) {
  const razao = (e) => (e.proprias ? e.clinicas / e.proprias : null);
  const maximo = Math.max(...estados.map(razao).filter(Boolean));
  const minimo = Math.min(...estados.map(razao).filter(Boolean));
  const porUf = Object.fromEntries(estados.map((e) => [e.uf, e]));
  const ordem = estados.filter(razao).sort((a, b) => razao(b) - razao(a));
  const linhas = (e) => [["Clínicas por unidade", razao(e) === null ? "Sem unidade" : num(razao(e))], ["Clínicas", num(e.clinicas)],
    [`Unidades da ${minha.nome}`, `${e.proprias}${e.proprias_em_breve ? ` e ${e.proprias_em_breve} em breve` : ""}`],
    ["Lojas de redes concorrentes", num(e.rivais)]];
  const leitura = el("div", { class: "leitura-mapa", "aria-live": "polite" });
  const ler = (sigla) => {
    const e = porUf[sigla];
    const semUnidade = estados.filter((x) => !x.proprias).map((x) => x.uf);
    leitura.replaceChildren(
      el("header", {}, el("h3", {}, sigla ? ESTADOS[sigla] : "Onde a cobertura é menor"), el("span", { class: "nota" }, "clínicas para cada unidade aberta")),
      sigla ? (e ? el("dl", { class: "ficha" }, linhas(e).map(([nome, valor]) => el("div", {}, el("dt", {}, nome), el("dd", { class: "numero-grande" }, valor)))) : el("p", { class: "nota" }, "O IBGE não divulga clínicas para este estado."))
        : barras(ordem.slice(0, 14).map((x) => ({ nome: ESTADOS[x.uf], valor: razao(x), dica: { titulo: ESTADOS[x.uf], linhas: linhas(x) } })), { tom: "expansao" }),
      !sigla && semUnidade.length ? el("p", { class: "nota" }, `Sem unidade aberta: ${semUnidade.join(", ")}.`) : "");
  };
  const desenho = await desenhar({
    descricao: `Mapa de clínicas veterinárias por unidade da ${minha.nome} em cada estado`, uf, aoFocar: (sigla) => { ler(sigla); aoFocar(sigla); },
    estados: (sigla) => {
      const e = porUf[sigla];
      if (!e) return {};
      const valor = razao(e);
      return { tom: "expansao", forca: valor === null ? 0 : Math.round(16 + 64 * (valor / maximo)), texto: valor === null ? "–" : num(valor), dica: { titulo: ESTADOS[sigla], linhas: linhas(e) } };
    },
  });
  ler(uf);
  return el("div", { class: "palco-corpo lado" },
    el("div", { class: "palco-corpo" }, desenho.no, el("div", { class: "mapa-legenda" },
      el("div", { class: "escala-cor" }, num(minimo), el("i"), `${num(maximo)} clínicas por unidade`),
      el("p", {}, "Quanto mais viva a cor, menor a cobertura. Traço: estado sem unidade aberta."))), leitura);
}
