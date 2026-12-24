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

const porId = (id) => document.getElementById(id);
const conteudo = porId("conteudo");
const botaoColetar = porId("coletar");
let navegacaoAtual = 0;

// --- Áreas ------------------------------------------------------------------------

const AREAS_MENU = [
  ["visao", "Visão Geral", "geral", "M3 3h7v8H3zM14 3h7v5h-7zM14 12h7v9h-7zM3 15h7v6H3z"],
  ["oportunidades", "Oportunidades", "geral", "M6 21V4M6 4h12l-3 4 3 4H6"],
  ["concorrencia", "Inteligência Competitiva", "concorrencia", "M4 21V9l5-4 5 4v12M14 21V12h6v9M2 21h20M8 12h2M8 16h2"],
  ["expansao", "Expansão", "expansao", "M12 21s7-6.2 7-11.500A7 7 0 0 0 5 9.500C5 14.8 12 21 12 21zM12 12a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5z"],
  ["regulatorio", "Regulatório", "regulatorio", "M12 3v18M7 21h10M5 7h14M5 7l-3 7h6zM19 7l-3 7h6z"],
  ["portfolio", "Portfólio e Inovação", "inovacao", "M9 3h6M10 3v6l-6 10a1.5 1.5 0 0 0 1.3 2h13.400a1.5 1.5 0 0 0 1.3-2L14 9V3M7 15h10"],
  ["marketing", "Marketing", "concorrencia", "M4 10v4h3l9 5V5l-9 5zM19 9a4 4 0 0 1 0 6M8 14l1.5 6"],
  ["eventos", "Eventos", "geral", "M4 5h16v16H4zM4 10h16M8 3v4M16 3v4M8 14h3M8 17h6"],
  ["analises", "Análises", "geral", "M4 20V4M4 20h16M7 15l4-5 3 3 5-7"],
  ["relatorios", "Relatórios", "geral", "M6 3h9l4 4v14H6zM14 3v5h5M9 13h7M9 17h7"],
  ["fontes", "Fontes", "geral", "M4 6c0-1.7 3.6-3 8-3s8 1.3 8 3-3.6 3-8 3-8-1.3-8-3zM4 6v12c0 1.7 3.6 3 8 3s8-1.3 8-3V6M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3"],
  ["configuracoes", "Configurações", "geral", "M4 7h9M17 7h3M4 17h3M11 17h9M15 4.500v5M9 14.500v5"],
];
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
  porId("menu").append(...AREAS_MENU.map(([chave, nome, tom, d]) =>
    el("a", { href: `#${chave}`, "data-area": chave, "data-tom": tom, title: nome }, icone(d), el("span", {}, nome))));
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
  const procurar = async () => {
    const termo = campo.value.trim();
    const meu = ++pedido;
    if (termo.length < 2) return fechar();
    try {
      const resultado = await api(`busca?termo=${encodeURIComponent(termo)}`);
      if (meu !== pedido) return;
      lista.replaceChildren(...(resultado.total ? gruposBusca(resultado, 3)
        : [el("p", { class: "nota" }, "Nada encontrado nos dados coletados.")]),
      resultado.total > 0 ? el("a", { href: `#busca?termo=${encodeURIComponent(termo)}` }, "Ver todos os resultados") : "");
      lista.hidden = false;
    } catch (erro) {
      avisar(erro.message, true);
    }
  };
  campo.addEventListener("input", () => { clearTimeout(espera); espera = setTimeout(procurar, 220); });
  campo.addEventListener("focus", () => { if (campo.value.trim().length > 1) procurar(); });
  formulario.addEventListener("submit", (e) => {
    e.preventDefault();
    const termo = campo.value.trim();
    if (termo.length < 2) return;
    clearTimeout(espera);
    pedido += 1;
    location.hash = `busca?termo=${encodeURIComponent(termo)}`;
    fechar();
  });
  formulario.addEventListener("keydown", (e) => { if (e.key === "Escape") fechar(); });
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
  porId("visao-de").replaceChildren(el("span", {}, minha.nome ? "Visão da empresa" : "Visão"), el("b", {}, visaoDe()));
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

montarMenu();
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
