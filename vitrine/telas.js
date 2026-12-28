// Vitrine: as telas que só existem na demonstração.

import { el, guardar, preferencias } from "./base.js";
import { grade, painel } from "./componentes.js";

const CODIGO = "https://github.com/HubBazarim/farejo";

const instalar = (texto = "Instalar o Farejo", classe = "botao") =>
  el("a", { class: classe, href: CODIGO, target: "_blank", rel: "noopener noreferrer" }, texto);

/** Aparece no topo da tela inicial até a pessoa fechar. A escolha fica só no navegador dela. */
export function boasVindas() {
  if (preferencias().boasVindas) return null;
  const aviso = el("section", { class: "boas-vindas", "aria-labelledby": "boas-vindas-titulo" },
    el("div", {},
      el("h2", { id: "boas-vindas-titulo" }, "Farejo Vet: o mercado de farmácias de manipulação veterinária"),
      el("p", {}, "Esta é uma demonstração, com dados públicos reais coletados em {coleta}, que não se atualizam aqui. O Farejo é um projeto pessoal, gratuito e de código aberto. Instalado no seu computador, ele busca dados novos quando você pedir ou uma vez por semana.")),
    el("div", { class: "boas-vindas-acoes" }, instalar(),
      el("button", { class: "botao botao-secundario", type: "button", onclick: () => {
        guardar({ boasVindas: "vista" });
        aviso.remove();
        document.querySelector("main").focus({ preventScroll: true });
      } }, "Explorar a demonstração")));
  return aviso;
}

export async function comoAnalisar() {
  const passos = [
    ["Coletar", "O Farejo lê as fontes públicas e guarda o que é novo."],
    ["Exportar o lote", "Ele separa as novidades mais relevantes em um arquivo, já com as perguntas."],
    ["Analisar no Claude", "Você anexa o arquivo a uma conversa, na sua conta."],
    ["Importar o resultado", "O Farejo confere se cada fonte citada existe e monta o relatório."],
  ];
  const volta = [
    "Um resumo de cada matéria e por que ela importa.",
    "Oportunidades, ameaças e recomendações, cada uma com a fonte.",
    "Pontos fortes, pontos fracos e como responder a cada concorrente.",
    "O que é novo, o que se repete e o que perde força desde a análise anterior.",
  ];
  return [grade(
    painel({ nome: "Como a análise funciona", sobre: "Esta parte fica só no Farejo instalado.", largura: 7, tom: "geral",
      corpo: [el("ol", { class: "etapas" }, passos.map(([nome, texto]) => el("li", {}, el("strong", {}, nome), el("p", {}, texto)))),
        el("div", { class: "acoes" }, instalar())] }),
    painel({ nome: "O que você recebe", largura: 5, tom: "geral", corpo: el("ul", { class: "linhas" }, volta.map((t) => el("li", {}, t))),
      falta: "O Claude pode errar ao interpretar. O Farejo confere as fontes, mas não a conclusão." }))];
}

export async function planilhaDeExemplo() {
  return [grade(painel({
    nome: "Planilha de exemplo", largura: 12, tom: "geral",
    sobre: "Cidades para investigar, estados e lojas das redes, na visão do setor inteiro. No Farejo instalado há oito planilhas, sempre com os dados da última coleta.",
    corpo: el("div", { class: "acoes" }, el("a", { class: "botao", href: "retrato/farejo-expansao.xlsx", download: "farejo-expansao.xlsx" }, "Baixar planilha"),
      instalar("Ver o projeto completo", "botao botao-secundario")),
  }))];
}
