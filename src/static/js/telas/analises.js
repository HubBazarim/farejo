// Análises: ciclo com o Claude Pro, tendências e economia.

import { botaoArquivo } from "../arquivos.js";
import { AREAS, api, avisar, data, dataHora, el, enxuto, mesAno, num, periodo, plural, porcento } from "../base.js";
import { colunas, legenda, linhas } from "../graficos.js";
import { baixar, baixarAnterior, copiar, exportar, lote } from "../lote.js";
import { minha } from "../empresa.js";
import { abaValida, abas, etiqueta, grade, painel, tabela, titulo, vazio } from "../componentes.js";

const ABAS = [["claude", "Análise no Claude Pro"], ["tendencias", "Tendências"], ["economia", "Economia e setor"]];

export async function telaAnalises(parametros) {
  const aba = abaValida(parametros, ABAS);
  return [titulo("Análises", "Do dado à leitura: o que muda, o que pesa no custo e o que recomendar.",
    botaoArquivo("Baixar planilha", "planilhas/tendencias.xlsx")),
    abas("analises", aba, ABAS), ...await { claude, tendencias, economia }[aba]()];
}

// --- Claude Pro -------------------------------------------------------------------

function etapas(resumo) {
  const coletou = resumo.eventos > 0;
  // O ciclo recomeça a cada importação: um lote antigo não conta como enviado.
  const exportou = Boolean(resumo.ultima_exportacao) && (!resumo.ultima_importacao || resumo.ultima_exportacao > resumo.ultima_importacao);
  const passos = [
    { nome: "Coletar", feita: coletou, texto: coletou ? `${plural(resumo.eventos, "evento", "eventos")} de fontes públicas no banco.` : "Busque as novidades nas fontes públicas com o botão “Coletar agora”." },
    { nome: "Exportar o lote", feita: exportou, texto: `O Farejo separa as novidades mais relevantes e os panoramas, com perguntas feitas ${minha.nome ? `para a ${minha.nome}` : "para o setor"}. Se preferir, escolha você mesmo.`,
      acoes: [el("button", { class: "botao", type: "button", onclick: (e) => exportar(e, true) }, "Exportar lote da semana"), el("a", { class: "botao botao-secundario", href: "#eventos?situacao=novos" }, "Escolher eventos")] },
    { nome: "Analisar no Claude Pro", feita: false, texto: "Anexe o arquivo a uma conversa. As instruções já estão dentro dele." },
    { nome: "Importar o resultado", feita: false, texto: "Cole a resposta ao lado e confira antes de gravar." },
  ];
  const atual = passos.findIndex((p) => !p.feita);
  return el("ol", { class: "etapas" }, passos.map((p, i) => el("li", { class: p.feita ? "feita" : i === atual ? "atual" : null },
    el("strong", {}, p.nome), el("p", {}, p.texto), i === atual && p.acoes && el("div", { class: "acoes" }, p.acoes))));
}

async function claude() {
  const [resumo, lotes] = await Promise.all([api("resumo"), api("exportacoes")]);
  const area = el("textarea", { id: "resposta", spellcheck: "false", "aria-label": "Resposta do Claude", placeholder: "Cole aqui a resposta completa do Claude" });
  const arquivo = el("input", { type: "file", accept: ".json,.md,.txt" });
  const retorno = el("div", { "aria-live": "polite" });
  const conferir = el("button", { class: "botao", type: "button", onclick: () => enviar(false) }, "Conferir resultado");
  arquivo.addEventListener("change", async () => {
    if (!arquivo.files[0]) return;
    area.value = await arquivo.files[0].text();
    retorno.replaceChildren();
  });
  area.addEventListener("input", () => retorno.replaceChildren());

  async function enviar(confirmar) {
    if (!area.value.trim()) return mostrarErros(["Cole a resposta do Claude ou escolha um arquivo."]);
    conferir.disabled = true;
    try {
      const dados = await api("importacoes", { conteudo: area.value, confirmar });
      if (confirmar) {
        avisar("Resultado importado.");
        location.hash = `relatorios?briefing=${dados.briefing_id}`;
        return;
      }
      const importar = el("button", { class: "botao", type: "button", onclick: () => { importar.disabled = true; enviar(true); } }, "Importar resultado");
      retorno.replaceChildren(el("div", { class: "resultado" }, el("h3", {}, dados.titulo),
        el("p", {}, `Análise feita ${dados.empresa ? `para a ${dados.empresa}` : "para o setor, sem empresa escolhida"}.`),
        el("p", {}, `Período de ${periodo(dados.periodo_inicio, dados.periodo_fim)}: ${plural(dados.sinais, "sinal comparado", "sinais comparados")}, ${plural(dados.resumos, "matéria resumida", "matérias resumidas")}, ${plural(dados.respostas, "resposta", "respostas")}, ${plural(dados.insights, "insight", "insights")}, `
          + `${plural(dados.battlecards, "battlecard", "battlecards")} e ${plural(dados.eventos_citados, "evento citado", "eventos citados")}. Todas as citações existem nos lotes exportados.`),
        dados.sem_resumo.length > 0 && el("details", {}, el("summary", {}, `${plural(dados.sem_resumo.length, "matéria do lote ficou", "matérias do lote ficaram")} sem resumo`),
          el("ul", {}, dados.sem_resumo.map((t) => el("li", {}, t))), el("p", {}, "Você pode importar assim mesmo ou pedir ao Claude os resumos que faltam, no mesmo JSON.")),
        el("div", { class: "acoes" }, importar)));
    } catch (erro) {
      mostrarErros(erro.problemas ?? [erro.message]);
    } finally {
      conferir.disabled = false;
    }
  }
  function mostrarErros(problemas) {
    retorno.replaceChildren(el("div", { class: "resultado resultado-erro" }, el("h3", {}, "O resultado não pode ser importado"),
      el("ul", {}, problemas.map((p) => el("li", {}, p))), problemas.length > 1 && el("p", {}, "Mostre esta lista ao Claude e peça o JSON corrigido.")));
  }

  return [grade(
    painel({
      nome: "Ciclo da semana", largura: 5, tom: "geral",
      corpo: [etapas(resumo),
        lote.ultimo && el("div", { class: "resultado" }, el("h3", {}, `Lote pronto: ${plural(lote.ultimo.total, "evento", "eventos")}`), el("p", {}, `O arquivo ${lote.ultimo.nome} está na sua pasta de downloads.`),
          el("div", { class: "acoes" }, el("button", { class: "botao botao-secundario", type: "button", onclick: baixar }, "Baixar de novo"), el("button", { class: "botao botao-secundario", type: "button", onclick: copiar }, "Copiar texto"))),
        lotes.length > 0 && el("p", {}, el("button", { type: "button", class: "ligacao", onclick: () => baixarAnterior(lotes[0]) }, "Baixar o último lote"), el("span", { class: "nota" }, ` de ${dataHora(lotes[0].criado_em)}`))],
    }),
    painel({ nome: "Resposta do Claude", sobre: "Nada é gravado antes de você conferir.", largura: 7, tom: "geral",
      corpo: [area, el("label", { class: "campo" }, "Ou escolha um arquivo", arquivo), el("div", { class: "acoes" }, conferir), retorno] }))];
}

// --- Tendências ----------------------------------------------------------------------

const SENTIDOS = { alta: ["Em alta", "financeiro"], queda: ["Em queda", "concorrencia"], estavel: ["Estável"], poucos_dados: ["Poucos dados"], sem_base: ["Sem período anterior"] };

async function tendencias() {
  const caixa = el("div");
  const botoes = [30, 60, 90].map((dias) => el("button", { type: "button", class: "escolha", onclick: () => carregar(dias) }, `${dias} dias`));
  async function carregar(dias) {
    botoes.forEach((b, i) => b.setAttribute("aria-pressed", String([30, 60, 90][i] === dias)));
    let t;
    try { t = await api(`tendencias?dias=${dias}`); } catch (erro) { avisar(erro.message, true); return; }
    const lado = (x) => [el("span", {}, `${x.anterior} para ${x.atual} `), ["alta", "queda"].includes(x.sentido) ? etiqueta(...SENTIDOS[x.sentido]) : el("span", { class: "nota" }, SENTIDOS[x.sentido][0]), x.sem_comparacao > 0 && el("span", { class: "nota" }, `mais ${x.sem_comparacao} em fontes novas`)];
    const temas = t.temas.filter((x) => ["brasil", "exterior"].some((o) => x[o].atual || x[o].anterior || x[o].sem_comparacao));
    const fora = t.fontes.filter((f) => !f.comparavel);
    caixa.replaceChildren(grade(
      painel({
        nome: "Temas em cada período", sobre: `De ${data(t.base)} a ${data(t.inicio)} e daí até ${data(t.fim)}.`, largura: 8, tom: "geral",
        corpo: tabela({ colunas: ["Tema", "Área", "Brasil", "Exterior"], linhas: [
          [el("strong", {}, "Todas as publicações"), "", lado(t.total.brasil), lado(t.total.exterior)],
          ...temas.map((x) => [el("a", { href: `#eventos?tema=${encodeURIComponent(x.tema)}` }, x.tema), AREAS[x.area], lado(x.brasil), lado(x.exterior)])] }),
        unidade: "publicações", fonte: "fontes lidas nos dois períodos", falta: t.limites,
      }),
      painel({
        nome: "Como ler", largura: 4, tom: "geral",
        corpo: el("div", { class: "prosa" }, el("p", {}, "Só chamamos de alta ou queda uma diferença maior que a oscilação comum em contagens pequenas."),
          el("p", {}, "Com menos de cinco publicações somando os dois períodos, o tema fica como “poucos dados”."),
          fora.length > 0 && el("p", {}, `${plural(fora.length, "fonte ainda não cobre", "fontes ainda não cobrem")} os dois períodos e fica${fora.length > 1 ? "m" : ""} fora da comparação: ${fora.map((f) => f.nome).join(", ")}.`)),
      })));
  }
  await carregar(30);
  return [el("div", { class: "escolhas recuo" }, botoes), caixa];
}

// --- Economia ----------------------------------------------------------------------------

async function economia() {
  const e = await api("evolucao");
  const series = Object.fromEntries(e.series.map((s) => [s.nome, s]));
  if (!e.series.length) return [vazio("Os indicadores aparecem após a primeira coleta.")];
  const pontos = (s) => s.pontos.map(([dia, valor]) => [dia, Number(valor)]);
  const eixo = (s) => (d, inteiro) => (s.periodicidade === "anual" ? d.slice(0, 4) : s.periodicidade === "diaria" && inteiro ? data(d) : mesAno(d.slice(0, 7)));
  const comUnidade = (v, unidade, casas) => (unidade.startsWith("R$") ? `R$ ${num(v, casas)}${unidade.includes("bilh") ? " bilhões" : ""}`
    : unidade.startsWith("%") ? `${num(v, casas)}%` : `${num(v, casas)} ${unidade}`);
  const quadro = (nome, { largura = 4, titulo: outro, sobre, divisor = 1, unidade, doZero = false, casas = 2 } = {}) => {
    const s = series[nome];
    if (!s || s.pontos.length < 3) return null;
    const lista = pontos(s).map(([d, v]) => [d, v / divisor]);
    const parada = lista.every(([, v]) => v === lista[0][1]);
    if (parada) {
      return painel({ nome: outro ?? s.titulo, largura, tom: "financeiro", fonte: s.fonte, unidade: s.unidade, periodo: `${eixo(s)(lista[0][0], true)} a ${eixo(s)(lista.at(-1)[0], true)}`,
        corpo: [el("p", {}, el("b", { class: "numero-grande" }, comUnidade(lista[0][1], s.unidade, casas))), el("p", { class: "nota" }, "Não mudou no período, por isso não há gráfico.")] });
    }
    return painel({
      nome: outro ?? s.titulo, largura, tom: "financeiro",
      sobre: sobre ?? `${comUnidade(lista.at(-1)[1], unidade ?? s.unidade, casas)} em ${eixo(s)(s.data, true)}${s.variacao !== null && !s.unidade.startsWith("%") ? `, ${porcento(s.variacao)} em um ano` : ""}`,
      corpo: linhas({ series: [{ nome: s.titulo, cor: "financeiro", pontos: lista }], altura: 190, doZero, formato: enxuto, formatoX: eixo(s), descricao: s.titulo }),
      unidade: unidade ?? s.unidade, periodo: `${eixo(s)(lista[0][0], true)} a ${eixo(s)(lista.at(-1)[0], true)}`, fonte: s.fonte, falta: doZero ? null : "O eixo não começa em zero.",
      tabela: { colunas: ["Data", { nome: unidade ?? s.unidade, numero: true }], linhas: [...lista].reverse().map(([d, v]) => [eixo(s)(d, true), num(v, casas)]) },
    });
  };
  const importacoes = e.series.filter((s) => s.nome.startsWith("importacao_") && s.nome.endsWith("_kg"));
  const abf = e.series.filter((s) => s.nome.startsWith("abf_"));
  const anos = e.aberturas.filter((a) => a.ano < new Date().getFullYear());
  const tipos = [["Redes", "concorrencia", "redes"], ["Só veterinárias", "geral", "veterinarias"], ["Humanas autorizadas", "neutro", "mistas"]].map(([nome, tom, chave]) => ({ nome, cor: tom, valores: anos.map((a) => a[chave]) }));
  return [
    grade(quadro("dolar"), quadro("ipca_12_meses"), quadro("selic_meta"),
      quadro("sindan_faturamento", { largura: 6, doZero: true }), quadro("sindan_caes_gatos", { largura: 6, doZero: true, casas: 0 }),
      painel({
        nome: "Farmácias de manipulação veterinária abertas por ano", largura: 8, tom: "concorrencia",
        corpo: [legenda(tipos), colunas({ rotulos: anos.map((a) => String(a.ano)), series: tipos, descricao: "Estabelecimentos registrados no MAPA por ano de abertura do CNPJ" })],
        unidade: "estabelecimentos ativos hoje", periodo: `${anos[0].ano} a ${anos.at(-1).ano}`, fonte: "MAPA e cadastro do CNPJ", falta: e.limites,
        tabela: { colunas: ["Ano", ...tipos.map((t) => ({ nome: t.nome, numero: true }))], linhas: anos.map((a, i) => [a.ano, ...tipos.map((t) => t.valores[i])]) },
      }),
      abf.length > 0 && painel({
        nome: "Franquias no Brasil", sobre: "Números do setor inteiro, não só pet.", largura: 4, tom: "financeiro",
        corpo: tabela({ colunas: ["Indicador", { nome: "Valor", numero: true }], linhas: abf.map((s) => [[s.titulo, el("span", { class: "nota" }, data(s.data))], s.unidade.startsWith("R$") ? `R$ ${enxuto(s.valor)} bilhões` : num(s.valor)]) }), fonte: abf[0].fonte, falta: "Só há um ponto de cada: ainda não dá para mostrar evolução.",
      })),
    el("h2", { class: "divisor" }, "Importação de insumos"),
    el("p", { class: "nota recuo" }, "Os volumes somam uso humano e veterinário, salvo quando o nome diz outra coisa. Um mês isolado oscila muito."),
    grade(importacoes.map((s) => quadro(s.nome, { divisor: 1000, unidade: "toneladas", doZero: true, casas: 1 }))),
  ];
}
