// Moldura do Farejo: menu, cabeçalho, coleta e troca de telas.

import { api, avisar, dataHora, el, guardar, plural, preferencias, sv } from "./js/base.js";
import { esconderDica } from "./js/graficos.js";
import { atualizarBarra } from "./js/lote.js";
import { ALERTA_VISTO, titulo, vazio } from "./js/componentes.js";
import { gruposBusca, telaBusca } from "./js/telas/busca.js";
import { telaVisao } from "./js/telas/visao.js";
import { telaOportunidades } from "./js/telas/oportunidades.js";
import { telaConcorrencia, telaEmpresa } from "./js/telas/concorrencia.js";
import { telaCidade, telaExpansao } from "./js/telas/expansao.js";
import { telaRegulatorio } from "./js/telas/regulatorio.js";
import { telaPortfolio } from "./js/telas/portfolio.js";
import { telaMarketing } from "./js/telas/marketing.js";
import { telaEvento, telaEventos } from "./js/telas/eventos.js";
import { telaAnalises } from "./js/telas/analises.js";
import { telaRelatorios } from "./js/telas/relatorios.js";
import { telaConfiguracoes, telaFontes } from "./js/telas/operacao.js";
import { telaPrimeiraVez } from "./js/telas/empresa.js";
import { carregarEmpresa, minha, visaoDe } from "./js/empresa.js";
import { MENU, PERGUNTAS_FREQUENTES, telasPara } from "./js/destinos.js";

const porId = (id) => document.getElementById(id);
const conteudo = porId("conteudo");
const botaoColetar = porId("coletar");
let navegacaoAtual = 0;

// --- Áreas ------------------------------------------------------------------------

const AREAS_MENU = MENU.flatMap(([, areas]) => areas);
// Tela, área do menu a que pertence.
const TELAS = {
  visao: [telaVisao, "visao"],
  oportunidades: [telaOportunidades, "oportunidades"],
  concorrencia: [telaConcorrencia, "concorrencia"],
  empresa: [telaEmpresa, "concorrencia"],
  expansao: [telaExpansao, "expansao"],
  cidade: [telaCidade, "expansao"],
  regulatorio: [telaRegulatorio, "regulatorio"],
  portfolio: [telaPortfolio, "portfolio"],
  marketing: [telaMarketing, "marketing"],
  eventos: [telaEventos, "eventos"],
  evento: [telaEvento, "eventos"],
  analises: [telaAnalises, "analises"],
  relatorios: [telaRelatorios, "relatorios"],
  fontes: [telaFontes, "fontes"],
  configuracoes: [telaConfiguracoes, "configuracoes"],
  busca: [telaBusca, null],
};
// Endereços da versão anterior continuam abrindo.
const ANTIGAS = { painel: "visao", concorrentes: "concorrencia", analise: "analises" };

const icone = (d) => sv("svg", { viewBox: "0 0 24 24", "aria-hidden": "true" }, sv("path", { d }));

function montarMenu() {
  porId("menu").append(...MENU.flatMap(([grupo, areas]) => [grupo && el("h2", {}, grupo), ...areas.map(([chave, nome, , d]) =>
    el("a", { href: `#${chave}`, "data-area": chave, title: nome }, icone(d), el("span", {}, nome)))]).filter(Boolean));
  const recolher = porId("recolher");
  const aplicar = (curto) => {
    document.body.classList.toggle("menu-curto", curto);
    const nome = curto ? "Abrir o menu" : "Recolher o menu";
    recolher.title = nome;
    recolher.setAttribute("aria-label", nome);
  };
  recolher.append(icone("M14 6l-6 6 6 6M20 4v16"), el("span", {}, "Recolher"));
  recolher.addEventListener("click", () => {
    const curto = !document.body.classList.contains("menu-curto");
    guardar({ menu_curto: curto });
    aplicar(curto);
  });
  aplicar(Boolean(preferencias().menu_curto));
}

function montarTema() {
  const botao = porId("tema");
  const aplicar = (escuro) => {
    if (escuro) document.documentElement.dataset.tema = "escuro";
    else delete document.documentElement.dataset.tema;
    const nome = escuro ? "Tema claro" : "Tema escuro";
    botao.title = nome;
    botao.replaceChildren(icone(escuro ? "M12 7.500a4.500 4.500 0 1 0 0 9 4.500 4.500 0 0 0 0-9zM12 2.500v2M12 19.500v2M2.500 12h2M19.500 12h2M5.300 5.300l1.400 1.400M17.300 17.300l1.400 1.400M5.300 18.700l1.400-1.400M17.300 6.700l1.400-1.400"
      : "M20 14.500A8.500 8.500 0 0 1 9.500 4a8.500 8.500 0 1 0 10.500 10.500z"), el("span", {}, nome));
  };
  botao.addEventListener("click", () => {
    const escuro = document.documentElement.dataset.tema !== "escuro";
    guardar({ tema: escuro ? "escuro" : "claro" });
    aplicar(escuro);
  });
  aplicar(preferencias().tema === "escuro");
}

// No celular, o menu é uma gaveta que abre por cima da tela.
function montarGaveta() {
  const botao = porId("abrir-menu");
  const mudar = (aberto) => {
    document.body.classList.toggle("menu-aberto", aberto);
    botao.setAttribute("aria-expanded", String(aberto));
    document.querySelector(".coluna").inert = aberto;
  };
  const fechar = () => {
    if (!document.body.classList.contains("menu-aberto")) return;
    mudar(false);
    botao.focus({ preventScroll: true });
  };
  botao.addEventListener("click", () => { mudar(true); porId("lateral").querySelector("a").focus(); });
  porId("veu").addEventListener("click", fechar);
  porId("lateral").addEventListener("click", (e) => { if (e.target.closest("a")) mudar(false); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") fechar(); });
  window.addEventListener("hashchange", () => mudar(false));
  matchMedia("(min-width: 901px)").addEventListener("change", () => mudar(false));
}

// --- Cabeçalho -----------------------------------------------------------------------

async function atualizarCabecalho() {
  const caixa = porId("situacao");
  try {
    const [resumo, fontes, alertas] = await Promise.all([api("resumo"), api("fontes"), api("alertas")]);
    const falhas = fontes.filter((f) => ["falha", "parcial"].includes(f.status)).length;
    const [classe, frase] = resumo.coletando ? ["lendo", "Coletando"]
      : !resumo.ultima_coleta ? ["", "Sem coleta"]
      : alertas.itens.some((a) => a.chave.startsWith("interrompida:")) ? ["ruim", "Coleta interrompida"]
      : alertas.itens.some((a) => a.chave.startsWith("coleta:")) ? ["ruim", "Coleta atrasada"]
      : falhas ? ["ruim", `${plural(falhas, "fonte", "fontes")} com problema`]
      : ["bom", `${fontes.length} fontes funcionando`];
    caixa.className = `situacao ${classe}`;
    caixa.replaceChildren(el("b", {}, frase),
      el("span", {}, resumo.ultima_coleta ? `Atualizado em ${dataHora(resumo.ultima_coleta)}` : "Use “Coletar agora”"));
    const vistos = preferencias()[ALERTA_VISTO] ?? [];
    const novos = alertas.itens.filter((a) => !vistos.includes(a.chave)).length;
    porId("sino-total").hidden = novos === 0;
    porId("sino-total").textContent = novos;
    porId("sino").setAttribute("aria-label", plural(novos, "alerta não lido", "alertas não lidos"));
    porId("sino").title = plural(novos, "alerta não lido", "alertas não lidos");
    return resumo;
  } catch (erro) {
    caixa.className = "situacao ruim";
    caixa.replaceChildren(el("b", {}, "Sem conexão"), el("span", {}, "Verifique o Docker"));
    return null;
  }
}
window.addEventListener("alertas-lidos", atualizarCabecalho);

function montarBusca() {
  const formulario = porId("busca");
  const campo = porId("busca-termo");
  const lista = porId("busca-painel");
  let espera;
  let pedido = 0;
  const fechar = () => { lista.hidden = true; };
  const atalhos = () => {
    lista.replaceChildren(el("h3", {}, "O que você quer saber?"),
      el("div", { class: "perguntas" }, PERGUNTAS_FREQUENTES.map(([pergunta, onde, href]) =>
        el("a", { href }, el("strong", {}, pergunta), el("small", { class: "nota" }, onde)))));
    lista.hidden = false;
  };
  const telas = (termo) => {
    const achadas = telasPara(termo);
    return achadas.length ? [el("h3", {}, "Telas"), ...achadas.map((t) => el("a", { href: t.href }, t.nome, el("small", { class: "nota quebra" }, t.lugar)))] : [];
  };
  const procurar = async () => {
    const termo = campo.value.trim();
    const meu = ++pedido;
    if (!termo) return atalhos();
    if (termo.length < 2) return fechar();
    try {
      const resultado = await api(`busca?termo=${encodeURIComponent(termo)}`);
      if (meu !== pedido) return;
      const locais = telas(termo);
      lista.replaceChildren(...locais, ...(resultado.total ? gruposBusca(resultado, 3) : locais.length ? []
        : [el("p", { class: "nota" }, "Nada encontrado nos dados coletados.")]),
      resultado.total > 0 ? el("a", { href: `#busca?termo=${encodeURIComponent(termo)}` }, "Ver todos os resultados") : "");
      lista.hidden = false;
    } catch (erro) {
      avisar(erro.message, true);
    }
  };
  campo.addEventListener("input", () => { clearTimeout(espera); espera = setTimeout(procurar, 220); });
  campo.addEventListener("focus", () => { procurar(); });
  formulario.addEventListener("submit", (e) => {
    e.preventDefault();
    const termo = campo.value.trim();
    if (termo.length < 2) return;
    clearTimeout(espera);
    pedido += 1;
    location.hash = `busca?termo=${encodeURIComponent(termo)}`;
    fechar();
  });
  formulario.addEventListener("keydown", (e) => {
    if (e.key === "Escape") { fechar(); campo.blur(); }
    if (!["ArrowDown", "ArrowUp"].includes(e.key) || lista.hidden) return;
    e.preventDefault();
    const paradas = [campo, ...lista.querySelectorAll("a")];
    const passo = e.key === "ArrowDown" ? 1 : -1;
    paradas[(paradas.indexOf(document.activeElement) + passo + paradas.length) % paradas.length].focus();
  });
  document.addEventListener("keydown", (e) => {
    const digitando = e.target.closest?.("input, textarea, select");
    if (((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") || (e.key === "/" && !digitando)) {
      e.preventDefault();
      campo.focus();
      campo.select();
    }
  });
  formulario.addEventListener("focusout", (e) => { if (!formulario.contains(e.relatedTarget)) fechar(); });
  // Sem isto, o campo perderia o foco e a lista fecharia antes do clique.
  lista.addEventListener("pointerdown", (e) => e.preventDefault());
  lista.addEventListener("click", (e) => { if (e.target.closest("a")) { pedido += 1; fechar(); } });
}

// --- Coleta ------------------------------------------------------------------------------

function estadoColeta(ativa) {
  botaoColetar.disabled = ativa;
  botaoColetar.textContent = ativa ? "Coletando…" : "Coletar agora";
}

async function acompanharColeta(antes) {
  estadoColeta(true);
  atualizarCabecalho();
  for (;;) {
    await new Promise((resolver) => setTimeout(resolver, 2500));
    let resumo;
    try {
      resumo = await api("resumo");
    } catch {
      continue; // A aplicação pode estar reiniciando; tenta de novo.
    }
    if (resumo.coletando) continue;
    estadoColeta(false);
    atualizarCabecalho();
    if (resumo.coleta_interrompida) {
      avisar(resumo.coleta_interrompida, true);
      return;
    }
    const falhas = (await api("fontes")).filter((f) => ["falha", "parcial"].includes(f.status)).length;
    avisar(`Coleta concluída: ${plural(resumo.eventos - antes, "evento novo", "eventos novos")}.`
      + (falhas ? ` ${plural(falhas, "fonte teve problema", "fontes tiveram problemas")}; veja a página Fontes.` : ""),
    falhas > 0);
    // Não recarrega a página Análises, para não apagar um texto já colado.
    if (!location.hash.startsWith("#analise")) navegar();
    return;
  }
}

botaoColetar.addEventListener("click", async () => {
  try {
    const { eventos } = await api("resumo");
    await api("coletas", {});
    avisar("Coleta iniciada. Leva cerca de um minuto.");
    await acompanharColeta(eventos);
  } catch (erro) {
    estadoColeta(false);
    avisar(erro.message, true);
  }
});

// --- Navegação -------------------------------------------------------------------------------

function mostrarEmpresa() {
  document.body.classList.toggle("sem-escolha", !minha.definida);
  porId("visao-de").replaceChildren(el("div", {}, el("span", {}, minha.nome ? "Mercado visto por" : "Você está vendo o"), el("b", {}, visaoDe())), icone("M8 9l4-4 4 4M8 15l4 4 4-4"));
}
window.addEventListener("empresa-trocada", () => { mostrarEmpresa(); atualizarCabecalho(); });

async function navegar() {
  const esta = ++navegacaoAtual;
  const [pedida, consulta] = location.hash.slice(1).split("?");
  if (pedida === "conteudo") return; // Link "Ir para o conteúdo".
  const nome = ANTIGAS[pedida] ?? pedida;
  const [tela, area] = TELAS[nome] ?? TELAS.visao;
  for (const link of document.querySelectorAll("#menu a")) {
    if (link.dataset.area === area) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  atualizarBarra();
  esconderDica();
  let nos;
  try {
    nos = minha.definida ? await tela(new URLSearchParams(consulta))
      : telaPrimeiraVez(() => { mostrarEmpresa(); navegar(); });
  } catch (erro) {
    // Falha de código aparece no console do navegador; quem usa vê uma frase simples.
    if (!erro.problemas) console.error(erro);
    nos = [titulo("Não foi possível abrir esta tela"), vazio(erro.problemas ? erro.message
      : "Recarregue a página. Se o problema continuar, veja se o Docker está em execução.")];
  }
  if (esta !== navegacaoAtual) return;
  conteudo.dataset.tom = AREAS_MENU.find(([chave]) => chave === area)?.[2] ?? "geral";
  conteudo.replaceChildren(...nos.flat().filter(Boolean));
  // Em tela estreita as abas rolam de lado: a atual precisa aparecer.
  const aba = conteudo.querySelector(".abas [aria-current]");
  if (aba) aba.parentElement.scrollLeft = aba.offsetLeft - (aba.parentElement.clientWidth - aba.offsetWidth) / 2;
}

const ondeEsta = () => {
  const [tela, consulta] = location.hash.split("?");
  // Fichas mudam de assunto a cada endereço; nas outras telas, só a aba muda o conteúdo.
  return ["#evento", "#cidade", "#empresa"].includes(tela) ? location.hash
    : `${tela}?${new URLSearchParams(consulta).get("aba") ?? ""}`;
};
let ultimaTela = ondeEsta();
window.addEventListener("hashchange", async () => {
  const tela = ondeEsta();
  await navegar();
  // Trocar um filtro na mesma tela não devolve a pessoa ao topo.
  if (tela !== ultimaTela) window.scrollTo(0, 0);
  ultimaTela = tela;
});

montarTema();
montarMenu();
montarGaveta();
montarBusca();
try {
  await carregarEmpresa();
  mostrarEmpresa();
} catch {
  // Sem resposta do servidor, a tela pedida explica o que houve.
  minha.definida = true;
}
navegar();
atualizarCabecalho().then((r) => { if (r?.coletando) acompanharColeta(r.eventos); });
