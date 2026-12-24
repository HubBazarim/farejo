// Visão Geral: seis perguntas sobre o mercado e, abaixo, o que pede leitura e o que espera decisão.

import { botaoArquivo } from "../arquivos.js";
import {
  PRIORIDADES, SINAIS, api, data, diaMes, el, enxuto, num, periodo, plural, porcento, preferencias, reais, resumir,
} from "../base.js";
import { barras, colunas, linhas } from "../graficos.js";
import { mapaPresenca } from "../mapas.js";
import { minha } from "../empresa.js";
import { quadroOportunidades } from "./oportunidades.js";
import { ALERTA_VISTO, grade, linhaAlerta, painel, titulo, vazio } from "../componentes.js";

export async function telaVisao() {
  const [respostas, p, mapa, briefings, series, oportunidades] = await Promise.all([
    api("mercado"), api("painel"), api("mapa"), api("briefings"), api("indicadores"), api("oportunidades")]);
  // Uma análise feita para outra empresa enganaria aqui. Ela continua em Relatórios.
  const ultimo = briefings.find((b) => b.da_escolha);
  const briefing = ultimo && await api(`briefings/${ultimo.id}`);
  const temMinha = mapa.redes.some((r) => r.propria);

  return [
    titulo("O mercado hoje", "Seis perguntas sobre a manipulação veterinária, cada uma com a conclusão e a fonte.",
      botaoArquivo("Baixar planilha completa", `planilhas/completa.xlsx?dias=${preferencias().dias ?? 30}`)),
    el("ol", { class: "respostas" }, respostas.map(resposta)),
    briefing && quadroBriefing(briefing),
    grade(
      quadroAlertas(p.alertas, p.indicadores.alertas),
      painel({
        nome: temMinha ? `Onde está a ${minha.nome} e onde estão as redes` : "Onde estão as redes", sobre: "Clique em uma cidade para abrir a ficha.", largura: 5, tom: "expansao",
        corpo: await mapaPresenca(mapa), unidade: "cidades com loja", periodo: "última coleta", fonte: "listas de lojas dos sites das redes",
        falta: "Só aparecem redes com lista pública de lojas.",
      }),
      quadroOportunidades(oportunidades),
      quadroDolar(series.find((s) => s.nome === "dolar")),
      !briefing && painel({
        nome: "Ameaças e recomendações", largura: 12, tom: "geral",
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
  return el("li", { class: "resposta", "data-tom": r.tom },
    el("h2", {}, r.pergunta),
    r.falta ? el("p", { class: "resposta-falta" }, r.falta) : [
      el("p", { class: "resposta-numero" }, el("b", {}, r.valor), el("span", {}, r.unidade)),
      el("p", { class: "resposta-conclusao" }, r.conclusao),
      el("p", { class: "resposta-comparacao" }, r.comparacao),
      el("div", { class: "resposta-prova" }, prova(r))],
    el("footer", {},
      r.aviso && el("p", { class: "falta" }, r.aviso),
      el("p", {}, `${r.fonte}. ${r.referencia ? `Dado: ${r.referencia}, ${lida}` : lida[0].toUpperCase() + lida.slice(1)}.`),
      r.limite && el("p", {}, r.limite),
      el("a", { class: "ligacao", href: endereco }, destino)));
}

function prova({ chave, serie, tom, unidade }) {
  if (!serie.length) return null;
  if (chave === "mudancas") {
    return el("ul", { class: "linhas" }, serie.map((m) => el("li", {},
      m.evento_id ? el("a", { href: `#evento?id=${m.evento_id}` }, resumir(m.nome, 90)) : resumir(m.nome, 90))));
  }
  if (chave === "lideranca" || chave === "anunciadas") {
    return barras(serie.map((s) => ({ nome: s.nome, valor: s.valor, destaque: s.propria,
      partes: [{ nome: "Lojas", valor: s.valor, cor: s.propria ? "expansao" : tom, vazado: chave === "anunciadas" }] })));
  }
  if (chave === "demanda") return barras(serie, { tom });
  const casas = chave === "mercado" ? 1 : 0;
  return colunas({
    rotulos: serie.map((s) => s.nome), series: [{ nome: chave === "mercado" ? "R$ bilhões" : "Farmácias", cor: tom, valores: serie.map((s) => s.valor) }],
    altura: 118, formato: (v) => num(v, Number.isInteger(v) ? 0 : casas), descricao: `${unidade}, de ${serie[0].nome} a ${serie.at(-1).nome}`,
  });
}

// --- Abaixo das respostas -------------------------------------------------------------------------

function quadroAlertas(alertas, indicadorAlertas) {
  const vistos = preferencias()[ALERTA_VISTO] ?? [];
  return painel({
    nome: "O que pede leitura", largura: 7, tom: "alerta",
    corpo: alertas.length ? el("ul", {}, alertas.map((a) => linhaAlerta(a, { visto: vistos.includes(a.chave) })))
      : el("p", { class: "nota" }, "Nenhum acontecimento de nota alta, prazo aberto ou fonte com problema."),
    periodo: indicadorAlertas.periodo, fonte: "regra de alertas do Farejo",
    acao: el("a", { class: "ligacao", href: "#eventos?aba=alertas" }, "Ver todos"),
  });
}

function quadroDolar(serie) {
  if (!serie) return null;
  const pontos = serie.pontos.map(([dia, valor]) => [dia, Number(valor)]);
  return painel({
    nome: "Dólar", sobre: "Pesa no custo de insumos importados.", largura: 4, tom: "financeiro",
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
