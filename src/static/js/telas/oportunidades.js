// Oportunidades: sinais encontrados por regras, com prova, ação sugerida e a decisão de quem usa.

import { botaoArquivo } from "../arquivos.js";
import { AREAS, api, avisar, data, dataHora, el, plural, recarregar, resumir } from "../base.js";
import { linkEscolher, minha } from "../empresa.js";
import { abaValida, abas, etiqueta, grade, lidaEm, painel, titulo, vazio } from "../componentes.js";

const SITUACOES = { avaliar: "Avaliar", testar: "Testar", feito: "Feito", descartado: "Descartado" };
const NADA = {
  avaliar: "Nenhum sinal espera decisão.",
  testar: "Nada em teste. Ao escolher “Testar” em um sinal, ele passa para cá.",
  feito: "Nada concluído ainda.",
  descartado: "Nada descartado. O motivo de cada descarte fica guardado aqui.",
};
// O bastante para ler de uma vez; o resto abre com um clique.
const A_VISTA = 3;

export async function telaOportunidades(parametros) {
  const d = await api("oportunidades");
  const itens = Object.entries(SITUACOES).map(([chave, nome]) => [chave, `${nome} (${d.totais[chave]})`]);
  const aba = abaValida(parametros, itens);
  const grupos = d.regras.map((r) => [r, d.itens.filter((i) => i.regra === r.chave && i.situacao === aba)]);
  const semSinal = d.regras.filter((r) => !d.itens.some((i) => i.regra === r.chave && i.ativo));
  return [
    titulo("Oportunidades", "Sinais que pedem uma decisão. O Farejo mostra a prova e sugere o próximo passo; quem decide é você.",
      botaoArquivo("Baixar planilha", "planilhas/oportunidades.xlsx")),
    abas("oportunidades", aba, itens),
    d.totais[aba] === 0 && vazio(NADA[aba]),
    grade(
      grupos.filter(([, lista]) => lista.length).map(([regra, lista]) => grupo(regra, lista)),
      aba === "avaliar" && semSinal.length > 0 && painel({
        nome: "Regras sem sinal agora", largura: 12, tom: "geral",
        corpo: el("ul", { class: "linhas" }, semSinal.map((r) => el("li", {}, el("strong", {}, r.nome),
          el("p", { class: "nota" }, r.falta ?? r.como, r.falta && !minha.nome && [" ", linkEscolher()])))),
      })),
  ];
}

function grupo(regra, lista) {
  const linhas = lista.map(linha);
  const resto = linhas.slice(A_VISTA);
  resto.forEach((l) => { l.hidden = true; });
  const mais = resto.length > 0 && el("button", { type: "button", class: "ligacao", "aria-expanded": "false", onclick: () => {
    const abrir = resto[0].hidden;
    resto.forEach((l) => { l.hidden = !abrir; });
    mais.textContent = abrir ? "Mostrar menos" : `Ver mais ${resto.length}`;
    mais.setAttribute("aria-expanded", String(abrir));
  } }, `Ver mais ${resto.length}`);
  return painel({
    nome: regra.nome, sobre: `${regra.como} Área: ${AREAS[regra.area]}.`, largura: 12, tom: regra.tom, classe: "oportunidades",
    acao: el("span", { class: "nota" }, plural(lista.length, "sinal", "sinais")),
    corpo: [regra.falta && el("p", { class: "falta" }, regra.falta), el("ul", {}, linhas), mais],
    fonte: `${regra.fonte}. ${lidaEm(regra.lido_em)}`, falta: [regra.limite, regra.aviso].filter(Boolean).join(" "),
  });
}

function linha(item) {
  return el("li", { class: "oportunidade" },
    el("div", {},
      el("h3", {}, el("a", { href: item.destino, title: item.sinal }, resumir(item.sinal, 150))),
      !item.ativo && el("p", { class: "falta" }, "O sinal não aparece mais. Abaixo, a prova do dia da decisão."),
      el("dl", {}, item.prova.map(([rotulo, valor]) => el("div", {}, el("dt", {}, rotulo), el("dd", {}, valor)))),
      item.sinal_na_decisao && el("p", { class: "nota" }, `No dia da decisão: ${item.sinal_na_decisao}.`)),
    el("div", { class: "oportunidade-acao" }, el("h4", {}, "Ação sugerida"), el("p", {}, item.acao),
      item.nota && el("p", { class: "oportunidade-nota" }, item.nota),
      item.decidida_em && el("p", { class: "nota" }, `Decidido em ${dataHora(item.decidida_em)}`)),
    decisao(item));
}

/** A observação só aparece depois da escolha, e só o descarte a exige. */
function decisao(item) {
  const nota = el("textarea", { name: "nota", maxlength: 300, rows: 2 }, item.nota ?? "");
  const rotulo = el("span", {});
  const botao = el("button", { type: "submit", class: "botao botao-secundario" }, "Salvar");
  const resto = el("div", { hidden: true }, el("label", { class: "campo" }, rotulo, nota), botao);
  const situacao = el("select", { name: "situacao", "aria-label": `Situação de: ${item.sinal}`, onchange: () => {
    resto.hidden = false;
    nota.required = situacao.value === "descartado";
    rotulo.textContent = nota.required ? "Por que descartar?" : "Observação (opcional)";
    nota.focus();
  } }, Object.entries(SITUACOES).map(([v, t]) => el("option", { value: v, selected: v === item.situacao }, t)));
  const formulario = el("form", { class: "decidir", autocomplete: "off" }, el("label", { class: "campo" }, "Situação", situacao), resto);
  formulario.addEventListener("submit", async (evento) => {
    evento.preventDefault();
    botao.disabled = true;
    try {
      await api("oportunidades", { chave: item.chave, situacao: situacao.value, nota: nota.value.replace(/\s+/g, " ").trim() });
      avisar(`Salvo em “${SITUACOES[situacao.value]}”.`);
      recarregar();
    } catch (erro) {
      avisar(erro.message, true);
      botao.disabled = false;
    }
  });
  return formulario;
}

/** Tela inicial: o primeiro sinal de cada regra que ainda espera decisão. */
export function quadroOportunidades(d) {
  const primeiros = d.regras.map((r) => [r, d.itens.find((i) => i.regra === r.chave && i.situacao === "avaliar")]).filter(([, i]) => i);
  const emTeste = d.totais.testar;
  return painel({
    nome: "Oportunidades para avaliar", largura: 8, tom: "geral",
    sobre: `O primeiro sinal de cada tipo.${emTeste ? ` ${plural(emTeste, "outro está", "outros estão")} em teste.` : ""}`,
    corpo: primeiros.length ? el("ul", { class: "linhas" }, primeiros.map(([r, i]) => el("li", { class: "linha-dupla" },
      el("div", {}, el("a", { href: i.destino, title: i.sinal }, resumir(i.sinal, 120)), el("p", { class: "nota" }, i.acao)),
      el("span", { "data-tom": r.tom }, etiqueta(i.prazo_em ? `Até ${data(i.prazo_em)}` : AREAS[r.area], r.tom)))))
      : vazio("Nenhum sinal espera decisão."),
    fonte: "regras do Farejo sobre os dados coletados", falta: "São sinais para conferir, não recomendação de abrir loja ou lançar produto.",
    acao: el("a", { class: "ligacao", href: "#oportunidades" }, `Ver todas (${d.totais.avaliar})`),
  });
}
