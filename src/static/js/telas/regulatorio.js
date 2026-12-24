// Regulatório: volume, natureza, situação, prazos e normas citadas.

import { botaoArquivo } from "../arquivos.js";
import { AREAS, NATUREZAS, SITUACOES, api, data, el, mesAno, num, plural } from "../base.js";
import { barras, colunas } from "../graficos.js";
import { etiqueta, faixa, grade, indicador, linkEvento, painel, relevancia, tabela, titulo, vazio } from "../componentes.js";

export async function telaRegulatorio() {
  const [r, alertas] = await Promise.all([api("regulatorio"), api("alertas")]);
  const topo = titulo("Regulatório", "O que MAPA e FDA publicaram, em que situação está e que áreas pode afetar.",
    el("a", { class: "botao botao-secundario", href: "#eventos?categoria=regulatorio" }, "Ver todos os documentos"),
    botaoArquivo("Baixar planilha", "planilhas/regulatorio.xlsx"));
  if (!r.total) return [topo, vazio("Os documentos aparecem após a primeira coleta. Use “Coletar agora”.")];
  const doTema = alertas.itens.filter((a) => a.categoria === "regulatorio" && a.tipo !== "fonte");
  const ficha = (definicao, periodo = "tudo o que está guardado") => ({ definicao, origem: "MAPA e FDA", periodo });
  const contar = (lista, nome) => lista.find((x) => x.nome === nome)?.total ?? 0;
  const doAno = r.por_mes.reduce((s, m) => s + m.total, 0);
  const fda = contar(r.por_orgao, "FDA");
  const situacoes = r.por_situacao.filter((s) => s.nome !== "nao_se_aplica");
  const semSituacao = contar(r.por_situacao, "nao_se_aplica");
  const itens = (lista, nomes) => lista.map((x) => ({ nome: nomes[x.nome] ?? x.nome, valor: x.total }));
  const documento = (d) => [
    [linkEvento(d, 130), el("span", { class: "nota" }, NATUREZAS[d.natureza], d.pais !== "BR" && `, ${d.orgao}: vale nos EUA, não no Brasil`)], d.publicado_em ? data(d.publicado_em) : "Sem data",
    [SITUACOES[d.situacao], d.prazo_em && el("span", { class: "nota" }, `${d.dias_restantes >= 0 ? `faltam ${plural(d.dias_restantes, "dia", "dias")}` : "terminou"}, ${data(d.prazo_em)}`)],
    relevancia(d.relevancia, d.relevancia_motivos)];
  const cabeca = ["Documento", "Publicado em", "Situação", "Relevância"];

  return [topo,
    faixa(
      indicador({ nome: "Documentos guardados", tom: "regulatorio", valor: num(r.total), contexto: `${num(doAno)} nos últimos 12 meses`, ficha: ficha("Ofícios, propostas, consultas, recalls e avisos lidos.") }),
      indicador({ nome: "Prazos abertos", tom: "alerta", valor: num(r.prazos_abertos.length), contexto: r.prazos_abertos.length ? "Aceitam contribuições agora" : "Nenhuma consulta aberta encontrada", ficha: ficha("Consultas e propostas que ainda aceitam contribuição.", "hoje") }),
      indicador({ nome: "Alertas", tom: "alerta", valor: num(doTema.length), href: "#eventos?aba=alertas", contexto: "Nota alta ou prazo aberto", ficha: ficha(alertas.regra, "últimos 90 dias") }),
      indicador({ nome: "Propostas e consultas", tom: "regulatorio", valor: num(r.propostas.length), contexto: "Ainda não são obrigação", ficha: ficha("Textos em discussão. Só passam a valer se uma norma for publicada.") }),
      indicador({ nome: "Sem efeito", tom: "regulatorio", valor: num(r.sem_efeito.length), contexto: "Cancelados por outro documento", ficha: ficha("Documentos que outro documento lido declara sem efeito.") })),
    grade(
      painel({
        nome: "Prazos para contribuir", largura: 12, tom: "alerta",
        corpo: r.prazos_abertos.length ? tabela({ colunas: cabeca, linhas: r.prazos_abertos.map(documento) })
          : el("p", {}, "Nenhuma consulta aberta foi encontrada nas páginas lidas. Outros órgãos podem ter consultas em andamento."),
        fonte: "MAPA e FDA", periodo: "última coleta",
      }),
      painel({
        nome: "Publicações por mês", largura: 8, tom: "regulatorio",
        corpo: colunas({ rotulos: r.por_mes.map((m) => mesAno(m.mes)), series: [{ nome: "Documentos", cor: "regulatorio", valores: r.por_mes.map((m) => m.total) }], descricao: "Documentos regulatórios por mês" }),
        unidade: "documentos", periodo: `${mesAno(r.por_mes[0].mes)} a ${mesAno(r.por_mes.at(-1).mes)}`, fonte: "MAPA e FDA",
        falta: "As páginas de propostas do MAPA e de avisos da FDA só mostram itens recentes: meses antigos podem estar incompletos.",
        tabela: { colunas: ["Mês", { nome: "Documentos", numero: true }], linhas: r.por_mes.map((m) => [mesAno(m.mes), m.total]) },
      }),
      painel({
        nome: "Por órgão", largura: 4, tom: "regulatorio",
        corpo: [barras(itens(r.por_orgao, {}), { tom: "regulatorio" }),
          el("p", { class: "nota" }, fda ? "Da FDA entram recalls, alertas, guias e propostas ligados ao negócio. A maior parte do que ela publica fica fora do filtro."
            : "A consulta à FDA não trouxe resultados que passem pelos filtros. Isso não quer dizer que não existam recalls.")],
        unidade: "documentos", fonte: "MAPA e FDA",
      }),
      painel({ nome: "Tipo de documento", largura: 4, tom: "regulatorio", corpo: barras(itens(r.por_natureza, NATUREZAS), { tom: "regulatorio" }), unidade: "documentos", fonte: "título e texto de cada documento" }),
      painel({
        nome: "Situação", largura: 4, tom: "regulatorio", corpo: barras(itens(situacoes, SITUACOES), { tom: "regulatorio" }), unidade: "documentos", fonte: "texto dos documentos",
        falta: `${semSituacao ? `${plural(semSituacao, "comunicado não tem", "comunicados não têm")} situação. ` : ""}“Publicada” não confirma que a norma vale hoje.`,
      }),
      painel({ nome: "Áreas que podem ser afetadas", largura: 4, tom: "regulatorio", corpo: barras(itens(r.por_area, AREAS), { tom: "regulatorio" }), unidade: "documentos", fonte: "temas citados", falta: "Um documento pode afetar mais de uma área." }),
      painel({ nome: "Mais relevantes", largura: 12, tom: "regulatorio", corpo: tabela({ colunas: cabeca, linhas: r.destaques.map(documento) }), fonte: "MAPA e FDA" }),
      painel({
        nome: "Propostas e consultas no Brasil", sobre: "Textos em discussão, sem força de norma.", largura: 12, tom: "regulatorio",
        corpo: tabela({ colunas: cabeca, linhas: r.propostas.filter((d) => d.pais === "BR").map(documento), vazia: "Nenhuma proposta encontrada." }), fonte: "MAPA",
      }),
      painel({
        nome: "Guias e propostas da FDA", sobre: "O que os EUA discutem sobre medicamento animal manipulado, insumos e uso fora da bula. Serve de sinal, e não de regra.", largura: 12, tom: "regulatorio",
        corpo: tabela({ colunas: cabeca, linhas: r.de_fora.map(documento), vazia: "Nenhum guia ou proposta passou pelo filtro nos últimos 12 meses." }),
        fonte: "Federal Register, o diário oficial dos EUA", falta: "Títulos em inglês, como publicados. Ficam de fora taxas, formulários, aprovações de rotina e aditivos de ração.",
      }),
      r.sem_efeito.length > 0 && painel({
        nome: "Documentos sem efeito", largura: 12, tom: "regulatorio", fonte: "MAPA",
        corpo: tabela({ colunas: ["Documento", "Publicado em", "Cancelado por"], linhas: r.sem_efeito.map((d) => [linkEvento(d, 130), data(d.publicado_em), d.revogado_por ? el("a", { href: `#evento?id=${d.revogado_por}` }, "Ver o documento que cancela") : "Não identificado"]) }),
      }),
      painel({
        nome: "Normas citadas nos documentos", sobre: "Ordenadas pelo número de documentos que as citam.", largura: 12, tom: "regulatorio",
        corpo: tabela({ colunas: ["Norma", { nome: "Documentos", numero: true }, "Última citação", "Situação", "O que o texto diz"],
          linhas: r.normas.map((n) => [n.norma, n.documentos, n.ultima_citacao ? data(n.ultima_citacao) : "Sem data",
            n.situacao === "nao_identificada" ? el("span", { class: "nota" }, "Não identificada") : etiqueta(SITUACOES[n.situacao], "regulatorio"),
            n.evidencia ? [n.evidencia, n.evidencia_evento && [" ", el("a", { class: "ligacao", href: `#evento?id=${n.evidencia_evento}` }, "Ver documento")]] : ""]) }),
        fonte: "MAPA", falta: r.limites,
      })),
  ];
}
