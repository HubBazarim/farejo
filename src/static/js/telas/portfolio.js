// Portfólio e Inovação: formas farmacêuticas, pesquisa, marcas e patentes, exterior.

import { botaoArquivo } from "../arquivos.js";
import { EVIDENCIAS, PAISES, api, data, el, linkExterno, mesAno, num, plural } from "../base.js";
import { barras, legenda, matriz } from "../graficos.js";
import { abaValida, abas, grade, linkEvento, listaEventos, painel, relevancia, tabela, titulo, vazio } from "../componentes.js";
import { linkEscolher, minha } from "../empresa.js";

const ABAS = [["formas", "Formas farmacêuticas"], ["pesquisa", "Pesquisa e temas"], ["inpi", "Marcas e patentes"], ["exterior", "Exterior"]];
const CLINICO = "Estudos não autorizam uso clínico. O Farejo não recomenda tratamentos.";

export async function telaPortfolio(parametros) {
  const aba = abaValida(parametros, ABAS);
  return [titulo("Portfólio e inovação", "O que as redes oferecem, o que a pesquisa estuda e o que já existe lá fora.",
    botaoArquivo("Baixar planilha", "planilhas/tendencias.xlsx")),
    abas("portfolio", aba, ABAS), ...await { formas, pesquisa, inpi, exterior }[aba]()];
}

async function formas() {
  const f = await api("formas");
  const lidas = f.formas.filter((x) => Object.keys(x.empresas).length).sort((a, b) => Object.keys(b.empresas).length - Object.keys(a.empresas).length || a.forma.localeCompare(b.forma));
  const nomes = (lista) => lista.map((x) => ({ nome: x.forma, nota: x.rivais.join(", "), valor: x.rivais.length, dica: { titulo: x.forma, linhas: [["Redes concorrentes", num(x.rivais.length)], ["Produtos na referência dos EUA", num(x.produtos_exterior)]] } }));
  const temMinha = f.empresas.some((e) => e.propria);
  return [grade(
    painel({
      nome: "Quem anuncia cada forma", sobre: "Os nomes foram padronizados: cada rede chama a mesma forma de um jeito.", largura: 7, tom: "inovacao",
      corpo: [temMinha && legenda([{ nome: `Anunciada pela ${minha.nome}`, cor: "expansao" }, { nome: "Anunciada pela concorrente", cor: "concorrencia" }]),
        matriz({
          linhas: lidas.map((x) => ({ ...x, nome: x.forma })), colunas: f.empresas, nomeLinha: "Forma", tomDe: (_, e) => (e.propria ? "expansao" : "concorrencia"),
          ler: (x, e) => ({ valor: x.empresas[e.nome] ? 1 : 0, texto: x.empresas[e.nome] ? "✓" : "", dica: { titulo: `${e.nome}: ${x.forma}`, nota: `No site: ${(x.empresas[e.nome] ?? []).join(", ")}` } }),
        })],
      fonte: "sites das empresas", periodo: "última coleta", falta: f.limites,
    }),
    el("div", { class: "l5 pilha" },
      !temMinha && painel({ nome: "O que falta para comparar", largura: 12, tom: "inovacao",
        corpo: minha.nome ? vazio(`O Farejo não lê as formas no site da ${minha.nome}. Sem elas, não dá para dizer o que só os concorrentes anunciam.`)
          : vazio("Escolha a sua empresa para ver o que só os concorrentes anunciam e o que só ela anuncia.", linkEscolher()) }),
      temMinha && painel({
        nome: "Só concorrentes anunciam", sobre: `Primeiro passo: conferir se a ${minha.nome} já faz e não divulga.`, largura: 12, tom: "inovacao",
        corpo: f.so_concorrentes.length ? barras(nomes(f.so_concorrentes), { tom: "concorrencia", maximo: f.empresas.filter((e) => !e.propria).length }) : el("p", { class: "nota" }, "Nenhuma."),
        unidade: "redes concorrentes que anunciam", fonte: "sites das empresas",
      }),
      temMinha && painel({
        nome: `Só a ${minha.nome} anuncia`, largura: 12, tom: "expansao",
        corpo: el("p", {}, f.so_propria.length ? f.so_propria.map((x) => x.forma).join(", ") : "Nenhuma: todas as formas do site dela aparecem em pelo menos um concorrente."), fonte: "sites das empresas",
      }),
      f.nao_classificadas.length > 0 && painel({
        nome: "Itens fora da comparação", largura: 12, tom: "geral",
        corpo: el("p", { class: "nota" }, f.nao_classificadas.map((x) => `${x.nome} (${x.empresa})`).join(", ")), fonte: "sites das empresas",
      })))];
}

async function pesquisa() {
  const [i, t, fontes] = await Promise.all([api("inovacao"), api("tendencias?dias=90"), api("fontes")]);
  const agora = new Date();
  const meses = Array.from({ length: 12 }, (_, k) => new Date(agora.getFullYear(), agora.getMonth() - 11 + k, 1).toLocaleDateString("sv-SE").slice(0, 7));
  const areaDe = Object.fromEntries(t.temas.map((x) => [x.tema, x.area]));
  const temas = {};
  for (const x of i.temas) {
    const linha = (temas[x.tema] ??= { nome: x.tema, total: 0, brasil: 0, fora: 0, meses: {}, href: `#eventos?tema=${encodeURIComponent(x.tema)}` });
    linha.total += x.eventos;
    linha[x.pais === "BR" ? "brasil" : "fora"] += x.eventos;
    linha.meses[x.mes] = (linha.meses[x.mes] ?? 0) + x.eventos;
  }
  const lista = Object.values(temas).sort((a, b) => b.total - a.total);
  const terapeuticas = lista.filter((x) => areaDe[x.nome] === "pd");
  const comEspecie = i.especies.filter((e) => e.especie);
  const semEspecie = i.especies.find((e) => !e.especie)?.estudos ?? 0;
  const sentidos = { alta: "Em alta", queda: "Em queda", estavel: "Estável" };
  const comparaveis = t.temas.filter((x) => sentidos[x.brasil.sentido] || sentidos[x.exterior.sentido]);
  const entraram = fontes.filter((f) => f.cobertura_desde?.slice(0, 7) > meses[0]).length;
  const doAno = `${mesAno(meses[0])} a ${mesAno(meses.at(-1))}`;
  return [grade(
    painel({
      nome: "Temas ao longo do ano", sobre: "Quanto mais cheia a célula, mais publicações. Clique no tema para ler.", largura: 12, tom: "inovacao",
      corpo: matriz({ linhas: lista, colunas: meses.map((m) => ({ nome: mesAno(m), chave: m })), nomeLinha: "Tema", tomDe: () => "inovacao",
        ler: (l, c) => ({ valor: l.meses[c.chave] ?? 0, dica: { titulo: `${l.nome}, ${c.nome}`, linhas: [["Publicações", num(l.meses[c.chave] ?? 0)]] } }) }),
      unidade: "publicações", periodo: doAno, fonte: "todas as fontes de publicações",
      falta: entraram ? `${plural(entraram, "fonte começou", "fontes começaram")} a ser lida${entraram > 1 ? "s" : ""} ao longo do ano: os meses recentes parecem mais cheios por isso.` : null,
    }),
    painel({
      nome: "Áreas terapêuticas e formas", largura: 4, tom: "inovacao",
      corpo: terapeuticas.length ? barras(terapeuticas.map((x) => ({ nome: x.nome, valor: x.total, href: x.href })), { tom: "inovacao" }) : el("p", { class: "nota" }, "Nenhum tema de pesquisa no período."),
      unidade: "publicações", periodo: doAno, fonte: "temas do Farejo",
    }),
    painel({
      nome: "Brasil e exterior", sobre: "De onde vem cada tema.", largura: 4, tom: "inovacao",
      corpo: [legenda([{ nome: "Brasil", cor: "geral" }, { nome: "Exterior", cor: "inovacao" }]),
        barras(lista.slice(0, 10).map((x) => ({ nome: x.nome, valor: x.total, href: x.href, texto: `${x.brasil} e ${x.fora}`, partes: [{ nome: "Brasil", valor: x.brasil, cor: "geral" }, { nome: "Exterior", valor: x.fora, cor: "inovacao" }] })))],
      unidade: "publicações", periodo: doAno, fonte: "todas as fontes de publicações",
    }),
    painel({
      nome: "Espécies estudadas", largura: 4, tom: "inovacao",
      corpo: comEspecie.length ? barras(comEspecie.map((e) => ({ nome: e.especie, valor: e.estudos })), { tom: "inovacao" }) : el("p", { class: "nota" }, "Nenhuma espécie identificada."),
      unidade: "estudos", fonte: "PubMed", falta: `${semEspecie ? `${plural(semEspecie, "estudo não informa", "estudos não informam")} a espécie. ` : ""}São só ${plural(i.estudos.length, "estudo", "estudos")}: serve para ler, não para concluir.`,
    }),
    painel({
      nome: "Temas que ganham ou perdem espaço", sobre: "Compara os últimos 90 dias com os 90 anteriores.", largura: 8, tom: "inovacao",
      corpo: comparaveis.length ? tabela({ colunas: ["Tema", "Brasil", "Exterior"], linhas: comparaveis.map((x) => [x.tema, ...["brasil", "exterior"].map((o) => (sentidos[x[o].sentido] ? `${sentidos[x[o].sentido]}: ${x[o].anterior} para ${x[o].atual}` : "Poucos dados"))]) })
        : el("p", {}, "Ainda não há publicações suficientes nas mesmas fontes para apontar alta ou queda em nenhum tema."),
      fonte: "fontes lidas nos dois períodos", falta: t.limites,
    }),
    painel({ nome: "Tipo de estudo", largura: 4, tom: "inovacao", corpo: barras(i.evidencias.map((e) => ({ nome: EVIDENCIAS[e.nome], valor: e.total })), { tom: "inovacao" }), unidade: "estudos", fonte: "classificação do PubMed e resumo" }),
    painel({
      nome: "Estudos", largura: 12, tom: "inovacao", fonte: "PubMed", falta: CLINICO,
      corpo: tabela({ colunas: ["Estudo", "Publicado em", "Tipo", "Espécie", "Relevância"], linhas: i.estudos.map((e) => [[linkEvento(e), el("span", { class: "nota" }, e.revista)], e.publicado_em ? data(e.publicado_em) : "Sem data", EVIDENCIAS[e.evidencia], e.especies.join(", ") || "Não informada", relevancia(e.relevancia)]), vazia: "Nenhum estudo encontrado." }),
    }))];
}

async function inpi() {
  const { inpi: processos } = await api("inovacao");
  const lista = (tipo) => processos.filter((p) => p.tipo === tipo).map((p) => [
    el("a", { href: `#evento?id=${p.id}` }, p.nome ?? p.numero), p.titulares ?? "Não informado", p.situacao ?? "Não informada", p.classes.join(", "), p.publicado_em ? data(p.publicado_em) : "Sem data"]);
  const colunas = ["Nome", "Titular", "Situação", "Classes", "Publicado em"];
  return [grade(
    painel({ nome: "Patentes de medicamentos para animais", largura: 12, tom: "inovacao", corpo: tabela({ colunas, linhas: lista("patente"), vazia: "Nenhuma patente encontrada nas revistas lidas." }),
      fonte: "INPI, Revista da Propriedade Industrial", falta: "A publicação de um pedido não garante patente nem lançamento." }),
    painel({ nome: "Marcas", largura: 12, tom: "inovacao", corpo: tabela({ colunas, linhas: lista("marca"), vazia: "Nenhuma marca encontrada nas revistas lidas." }),
      fonte: "INPI, Revista da Propriedade Industrial", falta: "O arquivo da revista serve para triagem. Confirme no processo oficial antes de decidir." }))];
}

async function exterior() {
  const i = await api("internacional");
  const temMinha = i.formas.some((f) => f.propria);
  return [grade(
    i.novidades.map(novidades),
    painel({
      nome: "Formas mais oferecidas nos EUA", sobre: `Entre ${num(i.referencia.produtos)} produtos da ${i.referencia.empresas.join(", ")}.`, largura: 6, tom: "inovacao",
      corpo: [temMinha && legenda([{ nome: `Também no site da ${minha.nome}`, cor: "expansao" }, { nome: "Fora do site dela", cor: "inovacao" }]),
        barras(i.formas.map((f) => ({ nome: f.forma, valor: f.produtos_exterior, cor: f.propria ? "expansao" : "inovacao", dica: { titulo: f.forma, linhas: [["Produtos nos EUA", num(f.produtos_exterior)], ["Redes no Brasil", num(f.redes_no_brasil.length)]], nota: f.redes_no_brasil.join(", ") || "Nenhuma rede lida anuncia no Brasil." } })))],
      unidade: "produtos", periodo: "última coleta", fonte: "catálogo da empresa", falta: "É o catálogo de uma única empresa, e não do mercado.",
    }),
    painel({
      nome: "Temas nas fontes de fora", largura: 6, tom: "inovacao",
      corpo: barras(i.temas.map((t) => ({ nome: t.tema, valor: t.eventos, nota: t.ultimo ? `última em ${data(t.ultimo)}` : null, href: `#eventos?tema=${encodeURIComponent(t.tema)}` })), { tom: "inovacao" }),
      unidade: "publicações", fonte: "FDA, PubMed e imprensa do setor", falta: "Poucas publicações por tema: leia caso a caso.",
    }),
    painel({ nome: "Acontecimentos do exterior", largura: 6, tom: "inovacao", corpo: listaEventos(i.eventos.slice(0, 10).map((e) => ({ ...e, fonte: `${e.fonte} (${PAISES[e.pais] ?? e.pais})` }))), fonte: "fontes dos EUA e internacionais", falta: CLINICO }),
    painel({
      nome: "Medicamentos em falta nos EUA", sobre: "Só os que têm substância também manipulada para animais.", largura: 6, tom: "financeiro",
      corpo: i.faltas.length ? tabela({ colunas: ["Medicamento", "Em falta desde", "Revisado em"], linhas: i.faltas.map((f) => [[f.produto, f.motivo && el("span", { class: "nota" }, f.motivo)], f.desde ? data(f.desde) : "Não informado", f.revisado_em ? data(f.revisado_em) : "Não informado"]) })
        : el("p", {}, "A consulta à FDA não trouxe faltas que passem pelos filtros."),
      fonte: "openFDA", falta: "Vale para os EUA. Pode antecipar pressão de preço, sem garantia.",
      acao: linkExterno("https://www.accessdata.fda.gov/scripts/drugshortages/", "Ver na FDA"),
    }))];
}

/** O que mudou no catálogo de uma empresa de fora. A primeira leitura é a base de comparação. */
function novidades({ empresa, desde, itens, entraram, sairam }) {
  const lista = (nome, mudaram, quando) => mudaram.length > 0 && el("div", { class: "bloco" }, el("h3", {}, `${nome} (${num(mudaram.length)})`),
    el("ul", { class: "linhas" }, mudaram.slice(0, 12).map((m) => el("li", { class: "linha-dupla" }, linkExterno(m.url, m.nome), el("span", { class: "nota" }, `${quando} ${data(m.quando)}`)))),
    mudaram.length > 12 && el("p", { class: "nota" }, `Mais ${num(mudaram.length - 12)} na planilha de concorrentes, em Produtos e preços.`));
  return painel({
    nome: `Novidades da ${empresa}`, sobre: "O que a referência dos EUA passou a oferecer ou deixou de mostrar.", largura: 12, tom: "inovacao", fonte: "catálogo público da empresa",
    corpo: entraram.length || sairam.length ? [lista("Entraram no catálogo", entraram, "visto em"), lista("Saíram do site", sairam, "visto até")]
      : el("p", {}, `Nenhuma mudança nos ${num(itens)} itens do catálogo desde a primeira leitura, em ${data(desde)}.`),
    falta: "Estar no catálogo dos EUA não autoriza o uso no Brasil. Sair do site não prova que a empresa parou de fazer.",
  });
}
