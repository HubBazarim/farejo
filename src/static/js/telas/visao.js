// Visão Geral: seis perguntas sobre o mercado e, abaixo, o que pede leitura e o que espera decisão.

import { botaoArquivo } from "../arquivos.js";
import {
  PRIORIDADES, SINAIS, api, data, diaMes, el, enxuto, num, periodo, plural, porcento, preferencias, reais, resumir,
} from "../base.js";
import { linhas, mini } from "../graficos.js";
import { mapaPresenca, palco } from "../mapas.js";
import { quadroOportunidades } from "./oportunidades.js";
import { ALERTA_VISTO, grade, linhaAlerta, painel, titulo, vazio } from "../componentes.js";

export async function telaVisao() {
  const [respostas, p, mapa, briefings, series, oportunidades] = await Promise.all([
    api("mercado"), api("painel"), api("mapa"), api("briefings"), api("indicadores"), api("oportunidades")]);
  // Uma análise feita para outra empresa enganaria aqui. Ela continua em Relatórios.
  const ultimo = briefings.find((b) => b.da_escolha);
  const briefing = ultimo && await api(`briefings/${ultimo.id}`);

  return [
    titulo("O mercado hoje", "Quem está em cada cidade e seis respostas sobre a manipulação veterinária.",
      botaoArquivo("Baixar planilha completa", `planilhas/completa.xlsx?dias=${preferencias().dias ?? 30}`)),
    el("div", { class: "abertura" },
      palco({
        nome: "Quem está em cada cidade",
        sobre: "Clique em um estado para aproximar.",
        corpo: await mapaPresenca(mapa), fonte: "listas de lojas dos sites das redes", falta: "Só aparecem redes com lista pública de lojas.",
      }),
      el("ol", { class: "respostas" }, respostas.map(resposta))),
    briefing && quadroBriefing(briefing),
    grade(
      quadroAlertas(p.alertas, p.indicadores.alertas),
      quadroOportunidades(oportunidades),
      quadroDolar(series.find((s) => s.nome === "dolar")),
      !briefing && painel({
        nome: "Ameaças e recomendações", largura: 7, tom: "geral",
        corpo: vazio(`Essa leitura vem da análise no Claude Pro, e nenhuma foi importada ${briefings.length ? "para esta visão" : "ainda"}. Exporte o lote da semana, analise e traga a resposta.`,
          el("a", { class: "botao botao-secundario", href: "#analises" }, "Abrir as análises")),
      })),
  ];
}

// --- As seis respostas ------------------------------------------------------------------------

const ONDE_VER = {
  mercado: ["#analises?aba=economia", "Economia e setor"], demanda: ["#expansao?aba=mercado", "Clínicas por estado"],
  lideranca: ["#concorrencia", "Comparar as redes"], anunciadas: ["#concorrencia", "Lojas em breve"],
  entradas: ["#analises?aba=economia", "Aberturas por ano"], mudancas: ["#relatorios?aba=historico", "Histórico"],
};

/** Ordem de leitura: pergunta, número, conclusão. O resto é prova, em letra menor. */
function resposta(r) {
  const [endereco, destino] = ONDE_VER[r.chave];
  const lida = r.lido_em ? `lido em ${data(r.lido_em)}` : "ainda não lido";
  const origem = `${r.fonte}. ${r.referencia ? `Dado: ${r.referencia}, ${lida}` : lida[0].toUpperCase() + lida.slice(1)}.`;
  return el("li", { class: "resposta", "data-tom": r.tom },
    el("h2", {}, r.pergunta),
    r.falta ? el("p", { class: "resposta-falta" }, r.falta) : [
      el("div", { class: "resposta-topo" },
        el("p", { class: "resposta-numero" }, el("b", {}, r.valor), el("span", {}, r.unidade)), miniatura(r)),
      el("p", { class: "resposta-conclusao" }, r.conclusao),
      el("p", { class: "resposta-comparacao" }, r.comparacao),
      r.chave === "mudancas" && r.serie.length > 0 && el("ul", { class: "linhas" }, r.serie.slice(0, 3).map((m) => el("li", {},
        m.evento_id ? el("a", { href: `#evento?id=${m.evento_id}` }, resumir(m.nome, 90)) : resumir(m.nome, 90))))],
    el("footer", {},
      r.aviso && el("p", { class: "falta" }, r.aviso),
      el("p", {}, origem),
      el("div", {}, r.limite ? el("details", {}, el("summary", {}, "Limites"), r.limite) : el("span"),
        el("a", { class: "ligacao", href: endereco }, destino))));
}

function miniatura({ chave, serie, tom, unidade }) {
  if (chave === "mudancas" || serie.length < 2) return null;
  const redes = chave === "lideranca" || chave === "anunciadas";
  const casas = chave === "mercado" ? 1 : 0;
  return mini(serie.map((s) => ({ nome: s.nome, valor: s.valor, cor: redes ? (s.propria ? "expansao" : tom) : undefined })), {
    tom, deitada: redes, descricao: chave === "mercado" ? "R$ bilhões em saúde animal" : redes ? unidade : `${unidade.replace(/ em \d{4}$/, "")}, por ano`,
    formato: (v) => num(v, casas) });
}

// --- Abaixo das respostas -------------------------------------------------------------------------

function quadroAlertas(alertas, indicadorAlertas) {
  const vistos = preferencias()[ALERTA_VISTO] ?? [];
  return painel({
    nome: "O que pede leitura", largura: 6, tom: "alerta",
    corpo: alertas.length ? el("ul", {}, alertas.slice(0, 4).map((a) => linhaAlerta(a, { visto: vistos.includes(a.chave) })))
      : el("p", { class: "nota" }, "Nenhum acontecimento de nota alta, prazo aberto ou fonte com problema."),
    periodo: indicadorAlertas.periodo, fonte: "regra de alertas do Farejo",
    acao: el("a", { class: "ligacao", href: "#eventos?aba=alertas" }, `Ver todos (${alertas.length})`),
  });
}

function quadroDolar(serie) {
  if (!serie) return null;
  const pontos = serie.pontos.map(([dia, valor]) => [dia, Number(valor)]);
  return painel({
    nome: "Dólar", sobre: "Pesa no custo de insumos importados.", largura: 5, tom: "financeiro",
    corpo: [
      el("p", {}, el("b", { class: "numero-grande" }, reais(serie.valor, 2)), serie.variacao !== null && el("span", { class: "nota" }, ` ${porcento(serie.variacao)} em um ano`)),
      linhas({ series: [{ nome: serie.titulo, cor: "financeiro", pontos }], altura: 170, doZero: false, formato: (v) => enxuto(v), formatoX: (d, inteiro) => (inteiro ? data(d) : diaMes(d)), descricao: "Cotação do dólar nos últimos dias úteis" })],
    unidade: serie.unidade, periodo: periodo(pontos[0][0], pontos.at(-1)[0]), fonte: serie.fonte, falta: "O eixo não começa em zero.",
    tabela: { colunas: ["Dia", { nome: "Cotação", numero: true }], linhas: [...pontos].reverse().map(([d, v]) => [data(d), num(v, 4)]) },
  });
}

function quadroBriefing(briefing) {
  const altas = briefing.insights.slice(0, 3);
  const sinais = Object.keys(SINAIS).map((s) => [SINAIS[s].toLowerCase(), briefing.comparacao.filter((c) => c.situacao === s).length]).filter(([, total]) => total);
  return grade(painel({
    nome: briefing.titulo, sobre: `Briefing de ${periodo(briefing.periodo_inicio, briefing.periodo_fim)}, com ${plural(briefing.insights.length, "recomendação", "recomendações")}.${sinais.length ? ` Desde o anterior: ${sinais.map(([nome, total]) => `${nome} (${total})`).join(", ")}.` : ""}`, largura: 12, tom: "geral",
    corpo: el("ul", { class: "metodo-tres" }, altas.map((x) => el("li", { class: "bloco" },
      el("h4", {}, PRIORIDADES[x.prioridade]), el("strong", {}, x.o_que_aconteceu ?? x.o_que_mudou), el("p", {}, x.acao_recomendada)))),
    fonte: "análise do Claude, importada", periodo: periodo(briefing.periodo_inicio, briefing.periodo_fim),
    acao: el("a", { class: "ligacao", href: `#relatorios?briefing=${briefing.id}` }, "Ler o briefing"),
  }));
}
