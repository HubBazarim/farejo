// Relatórios: briefings importados, lotes exportados e histórico de mudanças.

import { botaoArquivo } from "../arquivos.js";
import {
  AREAS, CONFIANCA, PERGUNTAS, PRIORIDADES, SINAIS, api, data, dataHora, diaMes, el, lerMudanca, linkExterno, markdown, num, periodo, plural, resumir,
} from "../base.js";
import { baixarAnterior } from "../lote.js";
import { abaValida, abas, avisoLeitura, etiquetaCategoria, evidencias, faixa, faixaAviso, grade, indicador, painel, relevancia, quando, seletor, tabela, titulo, vazio } from "../componentes.js";
import { visaoDe } from "../empresa.js";

const ABAS = [["briefings", "Briefings"], ["comparar", "Comparar briefings"], ["planilhas", "Planilhas"], ["lotes", "Lotes exportados"], ["historico", "Histórico de mudanças"]];
const PLANILHAS = [
  ["Completa", "Tudo o que o Farejo guarda, com resumo executivo, fontes e metodologia.", "completa"],
  ["Concorrentes", "Redes lado a lado, lojas, formas farmacêuticas, preços e vagas.", "concorrentes"],
  ["Expansão", "Cidades para investigar, onde reforçar, estados e farmácias no MAPA.", "expansao"],
  ["Oportunidades", "Cada sinal com prova, ação sugerida, situação e observação.", "oportunidades"],
  ["Regulatório", "Documentos do MAPA e da FDA, situação, prazos e normas citadas.", "regulatorio"],
  ["Tendências e estudos", "Temas, pesquisas, marcas, patentes, faltas nos EUA e economia.", "tendencias"],
  ["Briefings e recomendações", "Análises do Claude, com a fonte de cada recomendação.", "briefings"],
];
const TABELAS = {
  unidades: "Lojas das redes", produtos: "Produtos e preços", redes: "Números declarados", eventos: "Acontecimentos", documentos: "Documentos regulatórios", normas: "Normas",
  estabelecimentos: "Registros no MAPA", municipios: "Cidades", indicadores: "Indicadores", escassez: "Faltas nos EUA", vagas: "Vagas", minha_empresa: "Minha empresa", oportunidades: "Oportunidades",
};
const paraQuem = (x) => x.empresa ?? "Setor inteiro";

export async function telaRelatorios(parametros) {
  const aba = abaValida(parametros, ABAS);
  return [titulo("Relatórios", "Leituras prontas para reunião, arquivos já enviados e tudo o que mudou."),
    abas("relatorios", aba, ABAS), ...await { briefings, comparar, planilhas, lotes, historico }[aba](parametros)];
}

async function briefings(parametros) {
  const lista = await api("briefings");
  if (!lista.length) {
    return [vazio("Nenhum briefing importado. Exporte o lote da semana, analise no Claude Pro e traga a resposta: ela vira um relatório para ler e imprimir aqui.",
      el("a", { class: "botao", href: "#analises" }, "Começar uma análise"))];
  }
  const alvo = lista.find((b) => String(b.id) === parametros.get("briefing")) ?? lista.find((x) => x.da_escolha) ?? lista[0];
  const b = await api(`briefings/${alvo.id}`);
  const altas = b.insights.filter((i) => i.prioridade === "alta").length;
  const ficha = (definicao) => ({ definicao, origem: "Análise do Claude, importada", periodo: periodo(b.periodo_inicio, b.periodo_fim) });
  const cartoes = el("div", { class: "insights" });
  const areas = [null, ...Object.keys(AREAS).filter((a) => b.insights.some((i) => i.area_dona === a))];
  const botoes = areas.map((a) => el("button", { type: "button", class: "escolha", onclick: () => mostrar(a) }, `${a ? AREAS[a] : "Todas"} (${a ? b.insights.filter((i) => i.area_dona === a).length : b.insights.length})`));
  function mostrar(area) {
    botoes.forEach((x, i) => x.setAttribute("aria-pressed", String(areas[i] === area)));
    cartoes.replaceChildren(...b.insights.filter((i) => !area || i.area_dona === area).map(cartaoInsight));
  }
  mostrar(null);
  const parciais = b.resumos.filter((r) => ["trecho", "titulo"].includes(r.leitura)).length;
  const anterior = lista.slice(lista.indexOf(alvo) + 1).find((x) => x.empresa === alvo.empresa);
  return [
    !alvo.da_escolha && faixaAviso(`Esta análise foi feita com outra visão: ${paraQuem(alvo)}. A visão de agora é ${visaoDe()}.`),
    el("div", { class: "contagem nao-imprimir" },
      seletor("Briefing", lista.map((x) => [x.id, `${data(x.periodo_fim)}, ${paraQuem(x)}: ${resumir(x.titulo, 60)}`]), b.id, (id) => { location.hash = `relatorios?briefing=${id}`; }),
      anterior && el("a", { class: "botao botao-secundario", href: `#relatorios?aba=comparar&atual=${b.id}&anterior=${anterior.id}` }, "Comparar com o anterior"),
      el("button", { type: "button", class: "botao botao-secundario", onclick: () => window.print() }, "Imprimir")),
    faixa(
      indicador({ nome: "Recomendações", valor: num(b.insights.length), contexto: "Cada uma com fonte", tom: "geral", ficha: ficha("Insights gravados neste briefing.") }),
      indicador({ nome: "Pedem ação primeiro", valor: num(altas), contexto: "Prioridade alta", tom: "alerta", ficha: ficha("Insights de prioridade alta.") }),
      b.resumos.length > 0 && indicador({ nome: "Matérias resumidas", valor: num(b.resumos.length), contexto: "Para não precisar ler todas", tom: "geral", ficha: ficha("Resumos gravados neste briefing.") }),
      indicador({ nome: "Feita para", valor: paraQuem(alvo), contexto: "Empresa escolhida quando o lote saiu", tom: "geral", ficha: ficha("De quem é o ponto de vista desta análise.") }),
      indicador({ nome: "Período analisado", valor: `${data(b.periodo_fim)}`, contexto: `Desde ${data(b.periodo_inicio)}. Importado em ${dataHora(b.importado_em)}`, tom: "geral", ficha: ficha("Intervalo dos eventos do lote.") })),
    grade(
      painel({ nome: b.titulo, largura: b.respostas.length ? 7 : 12, tom: "geral", corpo: markdown(b.conteudo_md) }),
      b.respostas.length > 0 && painel({ nome: "Respostas da análise", largura: 5, tom: "geral",
        corpo: el("dl", { class: "respostas-briefing" }, b.respostas.map((r) => el("div", {}, el("dt", {}, PERGUNTAS[r.pergunta]), el("dd", {}, el("p", {}, r.resposta), el("p", { class: "nota" }, "Fontes: ", evidencias(r.evidencias ?? [])))))) })),
    b.comparacao.length > 0 && grade(quadroSinais(b.comparacao)),
    el("h2", { class: "divisor" }, "O que fazer agora"), el("div", { class: "escolhas recuo" }, botoes), cartoes,
    b.resumos.length > 0 && [el("h2", { class: "divisor", id: "materias" }, "Matéria por matéria"),
      el("p", { class: "nota recuo" }, `${plural(b.resumos.length, "matéria resumida", "matérias resumidas")}, da mais relevante para a menos relevante.`,
        parciais > 0 && ` Em ${num(parciais)}, a fonte não entregou o texto completo, e o resumo avisa.`),
      el("div", { class: "materias" }, b.resumos.map(cartaoMateria))],
    b.lotes.length > 0 && el("p", { class: "nota recuo" }, "Análise feita com: ", b.lotes.map((l, i) => [i ? "; " : "",
      el("button", { type: "button", class: "ligacao", onclick: () => baixarAnterior(l) }, `lote de ${dataHora(l.criado_em)}`), ` (${plural(l.citados, "evento citado", "eventos citados")} de ${num(l.total)})`]), "."),
  ];
}

function cartaoMateria(r) {
  const aviso = avisoLeitura(r.leitura);
  return el("article", { class: "materia" },
    el("p", { class: "insight-topo" }, etiquetaCategoria(r.categoria), relevancia(r.relevancia, r.relevancia_motivos)),
    el("h3", {}, el("a", { href: `#evento?id=${r.evento_id}` }, resumir(r.titulo, 160))),
    el("p", {}, r.resumo),
    el("p", { class: "materia-motivo" }, el("strong", {}, "Por que importa: "), r.por_que_importa),
    aviso && el("p", { class: r.leitura === "ficha" ? "nota" : "materia-aviso" }, aviso),
    el("p", { class: "nota" }, quando(r), ", ", linkExterno(r.url, r.fonte)));
}

function quadroSinais(sinais) {
  const grupos = Object.keys(SINAIS).map((s) => [s, sinais.filter((x) => x.situacao === s)]).filter(([, lista]) => lista.length);
  return painel({
    nome: "O que mudou desde o briefing anterior", largura: 12, tom: "geral", fonte: "análise do Claude, importada",
    corpo: el("div", { class: "sinais" }, grupos.map(([situacao, lista]) => el("section", { class: `sinal-${situacao}` }, el("h4", {}, SINAIS[situacao]),
      lista.map((x) => el("div", {}, el("strong", {}, x.sinal), el("p", {}, x.explicacao), el("p", { class: "nota" }, "Fontes: ", evidencias(x.evidencias ?? []))))))),
  });
}

function cartaoInsight(i) {
  const [, ...outras] = i.referencias;
  const bloco = (nome, texto, classe) => texto && el("div", { class: classe }, el("h4", {}, nome), el("p", {}, texto));
  // Análises antigas não separavam o fato da mudança: nelas, o fato está em 'o_que_mudou'.
  return el("article", { class: `insight insight-${i.prioridade}` },
    el("p", { class: "insight-topo" }, el("strong", {}, PRIORIDADES[i.prioridade]), el("span", {}, AREAS[i.area_dona])),
    el("section", {}, el("p", { class: "natureza" }, "Fatos"), el("h3", {}, i.o_que_aconteceu ?? i.o_que_mudou),
      i.o_que_aconteceu && bloco("O que mudou", i.o_que_mudou), bloco("Quem está envolvido", i.envolvidos.join(", "))),
    el("section", {}, el("p", { class: "natureza" }, "Interpretação"), bloco("Por que importa", i.por_que_importa),
      bloco("Oportunidade", i.oportunidade), bloco("Ameaça", i.ameaca)),
    bloco("Ação recomendada", i.acao_recomendada, "uso"),
    i.hipotese && el("section", {}, el("p", { class: "natureza" }, "Hipótese"), bloco("Falta confirmar", i.hipotese)),
    el("div", { class: "nota" }, i.confianca && el("p", {}, `Confiança: ${CONFIANCA[i.confianca].toLowerCase()}`),
      el("p", {}, "Relevância do acontecimento: ", relevancia(i.relevancia)),
      el("p", {}, "Fonte: ", el("a", { href: `#evento?id=${i.evento_id}` }, resumir(i.evento_titulo)), ` (${i.fonte})`),
      outras.length > 0 && el("p", {}, "Veja também: ", outras.map((r, k) => [k ? "; " : "", linkExterno(r.url, resumir(r.titulo))]))));
}

async function comparar(parametros) {
  const lista = await api("briefings");
  if (lista.length < 2) {
    return [vazio(lista.length ? "Só há um briefing importado. A comparação começa no segundo." : "A comparação precisa de dois briefings importados. Ainda não há nenhum.",
      el("a", { class: "botao", href: "#analises" }, "Começar uma análise"))];
  }
  const achar = (nome) => lista.find((b) => String(b.id) === parametros.get(nome));
  const atual = achar("atual") ?? lista[0];
  const escolhido = achar("anterior");
  const anterior = escolhido && escolhido !== atual ? escolhido : lista[lista.indexOf(atual) + 1] ?? lista.find((b) => b !== atual);
  const c = await api(`briefings/${atual.id}/comparacao?com=${anterior.id}`);
  const ir = (a, b) => { location.hash = `relatorios?aba=comparar&atual=${a}&anterior=${b}`; };
  const opcoes = (fora) => lista.filter((x) => x !== fora).map((x) => [x.id, `${data(x.periodo_fim)}, ${paraQuem(x)}: ${resumir(x.titulo, 55)}`]);
  const nomes = [{ nome: `Até ${diaMes(c.anterior.periodo_fim)}`, numero: true }, { nome: `Até ${diaMes(c.atual.periodo_fim)}`, numero: true }];
  const quadro = (nome, linhas, unidade, largura = 4, ler = (x) => x) => painel({
    nome, largura, tom: "geral", unidade, corpo: tabela({ colunas: ["", ...nomes], linhas: linhas.map((x) => [ler(x.nome), num(x.antes), num(x.agora)]), vazia: "Nada citado nos dois briefings." }),
  });
  const eventos = (nome, sobre, itens) => painel({
    nome: `${nome} (${itens.length})`, sobre, largura: 4, tom: "geral",
    corpo: itens.length ? el("ul", { class: "linhas" }, itens.map((e) => el("li", {}, el("a", { href: `#evento?id=${e.id}` }, resumir(e.titulo, 120))))) : el("p", { class: "nota" }, "Nenhum."),
  });
  return [
    el("div", { class: "contagem nao-imprimir" },
      seletor("Briefing", opcoes(anterior), atual.id, (id) => ir(id, anterior.id)),
      seletor("Comparar com", opcoes(atual), anterior.id, (id) => ir(atual.id, id)),
      el("button", { type: "button", class: "botao botao-secundario", onclick: () => ir(anterior.id, atual.id) }, "Inverter")),
    el("p", { class: "nota recuo" }, c.limites),
    grade(quadro("Recomendações por área", c.areas, "recomendações", 4, (a) => AREAS[a]), quadro("Temas", c.temas, "acontecimentos citados"), quadro("Empresas", c.empresas, "acontecimentos citados")),
    grade(eventos("Citados nos dois", "Assuntos que continuam.", c.nos_dois),
      eventos("Só no briefing escolhido", `Período até ${data(c.atual.periodo_fim)}.`, c.so_atual),
      eventos("Só no outro briefing", `Período até ${data(c.anterior.periodo_fim)}.`, c.so_anterior)),
  ];
}

async function planilhas() {
  return [grade(painel({
    nome: "Planilhas", sobre: "Cada arquivo é montado na hora, com os dados da última coleta. Para abrir no Google, envie o arquivo ao Drive e escolha Abrir com > Planilhas Google.", largura: 12, tom: "geral",
    corpo: tabela({ colunas: ["Planilha", "O que traz", ""], linhas: [
      ...PLANILHAS.map(([nome, texto, assunto]) => [nome, texto, botaoArquivo("Baixar", `planilhas/${assunto}.xlsx`)]),
      ["Eventos filtrados", "Os acontecimentos, com os filtros que você escolher na tela.", el("a", { class: "botao botao-secundario", href: "#eventos" }, "Escolher filtros")],
      ["Battlecard de uma cidade", "A ficha em PDF ou planilha. Os botões ficam na página da cidade.", el("a", { class: "botao botao-secundario", href: "#expansao" }, "Escolher cidade")],
    ] }),
  }))];
}

async function lotes() {
  const lista = await api("exportacoes");
  return [grade(painel({
    nome: "Lotes exportados", sobre: "Cada arquivo fica guardado como saiu.", largura: 12, tom: "geral",
    corpo: lista.length ? tabela({ colunas: ["Criado em", "Feito para", { nome: "Eventos", numero: true }, ""], linhas: lista.map((l) => [dataHora(l.criado_em), paraQuem(l), num(l.total), el("button", { type: "button", class: "ligacao", onclick: () => baixarAnterior(l) }, "Baixar arquivo")]) })
      : el("p", {}, "Nenhum lote exportado ainda. O botão “Exportar lote”, no topo, cria o primeiro."),
  }))];
}

async function historico(parametros) {
  const escolhida = TABELAS[parametros.get("tabela")] ? parametros.get("tabela") : "";
  const itens = await api(`historico?limite=200${escolhida ? `&tabela=${escolhida}` : ""}`);
  return [grade(painel({
    nome: "O que mudou", largura: 12, tom: "geral", sobre: itens.length ? `${plural(itens.length, "mudança", "mudanças")}, da mais recente para a mais antiga.` : null,
    acao: seletor("Mostrar", [["", "Tudo"], ...Object.entries(TABELAS)], escolhida, (t) => { location.hash = `relatorios?aba=historico${t ? `&tabela=${t}` : ""}`; }),
    corpo: itens.length ? tabela({ colunas: ["Quando", "O quê", "Item", "Campo", "Antes", "Depois"], linhas: itens.map((h) => [dataHora(h.alterado_em), TABELAS[h.tabela], h.item, ...lerMudanca(h).map((t) => resumir(t, 160))]) })
      : vazio(escolhida ? "Nenhuma mudança deste tipo até agora." : "Nada mudou desde que o acompanhamento começou. Cada coleta compara lojas, preços, normas e cidades com a anterior e registra aqui as diferenças. As verificações feitas por você e a troca de empresa também aparecem aqui."),
    fonte: "histórico do Farejo",
  }))];
}
