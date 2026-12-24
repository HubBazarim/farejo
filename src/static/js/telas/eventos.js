// Eventos: lista única com filtros, central de alertas e ficha do acontecimento.

import { botaoArquivo } from "../arquivos.js";
import {
  AREAS, CATEGORIAS, CONFIANCA, EVIDENCIAS, NATUREZAS, PAISES, PRIORIDADES, SITUACOES, UFS, VALIDACOES,
  api, avisar, data, dataHora, el, guardar, linkExterno, nomeCidade, plural, preferencias, recarregar,
} from "../base.js";
import { atualizarBarra, selecionados } from "../lote.js";
import { quandoMudou, trocas } from "../paginas.js";
import {
  ALERTA_VISTO, abaValida, abas, avisoLeitura, etiqueta, etiquetaCategoria, grade, linhaAlerta, painel, relevancia,
  resumoClassificacao, tabela, titulo, vazio,
} from "../componentes.js";

const ABAS = [["lista", "Acontecimentos"], ["alertas", "Alertas"]];
const POR_PAGINA = 40;
const PRINCIPAIS = ["busca", "dias", "categoria", "relevancia", "concorrente"];

export async function telaEventos(parametros) {
  const aba = abaValida(parametros, ABAS);
  return [titulo("Notícias e alertas", "Tudo o que as fontes publicaram e passou pelos filtros, em um lugar só.",
    aba === "lista" && botaoArquivo("Baixar planilha com estes filtros", () => `planilhas/eventos.xlsx${location.hash.match(/\?.*/)?.[0] ?? ""}`)),
    abas("eventos", aba, ABAS), ...await (aba === "alertas" ? telaAlertas() : lista(parametros))];
}

// --- Lista ---------------------------------------------------------------------------

async function lista(parametros) {
  const [opcoes, catalogo] = await Promise.all([api("filtros"), api("catalogo")]);
  const caixa = el("div", { class: "eventos" });
  const contagem = el("p", { "aria-live": "polite" });
  const todos = el("input", { type: "checkbox" });
  const mais = el("button", { class: "botao botao-secundario mais", type: "button" }, "Mostrar mais");
  let visiveis = [];
  let pedido = 0;

  const campo = (rotulo, nome, itens) => el("label", { class: "campo" }, rotulo, el("select", { name: nome },
    itens.map(([valor, texto]) => el("option", { value: valor, selected: String(valor) === (parametros.get(nome) ?? "") }, texto))));
  const extras = [
    campo("Fonte", "fonte", [["", "Todas"], ...opcoes.fontes.map((f) => [f.id, `${f.nome} (${f.eventos})`])]),
    campo("País da fonte", "pais", [["", "Todos"], ...opcoes.paises.map((p) => [p, PAISES[p] ?? p])]),
    campo("Estado citado", "uf", [["", "Todos"], ...UFS.map((u) => [u, u])]),
    campo("Cidade citada", "cidade", [["", "Todas"], ...opcoes.cidades.map((c) => [c.codigo, `${nomeCidade(c)} (${c.eventos})`])]),
    campo("Área de negócio", "area", [["", "Todas"], ...Object.entries(AREAS)]),
    campo("Tema", "tema", [["", "Todos"], ...catalogo.temas.map((t) => [t.nome, t.nome]).sort()]),
    campo("Enviado para análise", "situacao", [["", "Todos"], ["novos", "Ainda não"], ["exportados", "Já enviado"]]),
    campo("Verificação", "validacao", [["", "Todos, menos descartados"], ...Object.entries(VALIDACOES)]),
    campo("Tipo", "tipo", [["", "Acontecimentos"], ["panorama", "Panoramas calculados"]]),
  ];
  const usaExtras = [...parametros.keys()].some((k) => !PRINCIPAIS.includes(k) && k !== "ordem");
  const formulario = el("form", { role: "search" },
    el("div", { class: "filtros" },
      el("label", { class: "campo duplo" }, "Buscar", el("input", { type: "search", name: "busca", maxlength: 100, value: parametros.get("busca") ?? "", placeholder: "Ex.: controle especial" })),
      campo("Período", "dias", [["", "Todo o histórico"], ["7", "Últimos 7 dias"], ["30", "Últimos 30 dias"], ["90", "Últimos 90 dias"]]),
      campo("Categoria", "categoria", [["", "Todas"], ...Object.entries(CATEGORIAS).map(([k, c]) => [k, c.nome])]),
      campo("Relevância", "relevancia", [["", "Todas"], ["4", "4 e 5"], ["3", "3 ou mais"], ["2", "2 ou mais"]]),
      campo("Concorrente", "concorrente", [["", "Todos"], ...opcoes.concorrentes.map((c) => [c.id, c.nome])])),
    el("details", { open: usaExtras, class: "mais-filtros" }, el("summary", {}, "Mais filtros"), el("div", { class: "filtros" }, extras)));
  const ordem = el("select", { "aria-label": "Ordem" }, [["", "Mais recentes primeiro"], ["relevantes", "Mais relevantes primeiro"]].map(([v, t]) =>
    el("option", { value: v, selected: v === (parametros.get("ordem") ?? "") }, t)));
  const limpar = el("button", { type: "button", class: "ligacao", onclick: () => {
    if (location.hash === "#eventos") recarregar(); else location.hash = "eventos";
  } }, "Limpar filtros");

  function atualizarTodos() {
    const marcados = visiveis.filter((id) => selecionados.has(id)).length;
    todos.checked = marcados > 0 && marcados === visiveis.length;
    todos.indeterminate = marcados > 0 && marcados < visiveis.length;
  }

  async function carregar(doZero) {
    const meu = ++pedido;
    const filtros = new URLSearchParams([...new FormData(formulario), ["ordem", ordem.value]].filter(([, v]) => v.trim()));
    if (doZero) history.replaceState(null, "", `#eventos${filtros.size ? `?${filtros}` : ""}`);
    limpar.hidden = !filtros.size;
    filtros.set("limite", POR_PAGINA);
    filtros.set("pular", doZero ? 0 : visiveis.length);
    let dados;
    try {
      dados = await api(`eventos?${filtros}`);
    } catch (erro) {
      avisar(erro.message, true);
      return;
    }
    if (meu !== pedido) return; // Outro filtro foi aplicado enquanto este carregava.
    if (doZero) {
      visiveis = [];
      caixa.replaceChildren();
    }
    visiveis.push(...dados.itens.map((e) => e.id));
    caixa.append(...dados.itens.map((e) => linhaEvento(e, atualizarTodos)));
    if (!dados.total) caixa.append(vazio("Nenhum evento com esses filtros. Retire um deles ou aumente o período."));
    contagem.textContent = plural(dados.total, "evento encontrado", "eventos encontrados");
    mais.hidden = visiveis.length >= dados.total;
    atualizarTodos();
  }

  let espera;
  formulario.addEventListener("submit", (e) => e.preventDefault());
  formulario.addEventListener("input", () => { clearTimeout(espera); espera = setTimeout(() => carregar(true), 250); });
  ordem.addEventListener("change", () => carregar(true));
  mais.addEventListener("click", () => carregar(false));
  todos.addEventListener("change", () => {
    for (const id of visiveis) todos.checked ? selecionados.add(id) : selecionados.delete(id);
    for (const marca of caixa.querySelectorAll("input")) marca.checked = todos.checked;
    atualizarBarra();
  });
  await carregar(true);
  return [formulario,
    el("div", { class: "contagem" }, contagem, limpar, el("label", {}, todos, "Selecionar os exibidos"), el("label", { class: "campo" }, ordem)),
    caixa, mais];
}

function linhaEvento(e, aoMudar) {
  const caixa = el("input", { type: "checkbox", "aria-label": `Selecionar: ${e.titulo}` });
  caixa.checked = selecionados.has(e.id);
  caixa.addEventListener("change", () => {
    caixa.checked ? selecionados.add(e.id) : selecionados.delete(e.id);
    aoMudar();
    atualizarBarra();
  });
  return el("article", { class: "evento" }, caixa,
    e.publicado_em ? el("time", { datetime: e.publicado_em }, data(e.publicado_em)) : el("span", { class: "sem-data", title: "A fonte não informa a data de publicação" }, "Sem data"),
    el("div", {}, el("h2", {}, el("a", { href: `#evento?id=${e.id}` }, e.titulo)),
      (e.resumo || e.trecho) && el("p", { class: e.resumo ? "trecho inteiro" : "trecho" }, e.resumo ?? e.trecho), el("p", { class: "nota" }, resumoClassificacao(e))),
    el("div", { class: "evento-lado" }, etiquetaCategoria(e.categoria), relevancia(e.relevancia, e.relevancia_motivos),
      e.validacao !== "nao_verificado" && el("span", { title: e.validacao_nota }, etiqueta(VALIDACOES[e.validacao], TONS_VERIFICACAO[e.validacao])),
      e.concorrente && el("strong", {}, e.concorrente), e.cidades && el("span", {}, e.cidades),
      el("span", {}, linkExterno(e.url, e.fonte)), e.analisado && el("span", {}, "Já analisado"),
      e.exportado_em && el("span", {}, `Enviado em ${dataHora(e.exportado_em)}`)));
}

// --- Alertas ------------------------------------------------------------------------------

async function telaAlertas() {
  const a = await api("alertas");
  let vistos = preferencias()[ALERTA_VISTO] ?? [];
  const caixa = el("ul");
  const contagem = el("p", { class: "nota", "aria-live": "polite" });
  // Só guarda o que ainda é alerta: a lista do navegador não cresce para sempre.
  const salvar = (novos) => {
    vistos = novos.filter((chave) => a.itens.some((i) => i.chave === chave));
    guardar({ [ALERTA_VISTO]: vistos });
    window.dispatchEvent(new Event("alertas-lidos"));
    desenhar();
  };
  const todos = el("button", { type: "button", class: "ligacao", onclick: () => salvar(a.itens.map((i) => i.chave)) }, "Marcar todos como lidos");
  function desenhar() {
    const lido = (i) => vistos.includes(i.chave);
    const novos = a.itens.filter((i) => !lido(i)).length;
    todos.hidden = novos === 0;
    contagem.textContent = `${plural(novos, "alerta não lido", "alertas não lidos")} de ${a.itens.length}.`;
    caixa.replaceChildren(...[...a.itens].sort((x, y) => lido(x) - lido(y)).map((i) => linhaAlerta(i, {
      visto: lido(i), aoVer: () => salvar(lido(i) ? vistos.filter((c) => c !== i.chave) : [...vistos, i.chave]) })));
  }
  desenhar();
  return [grade(painel({
    nome: "Alertas", sobre: "Cada assunto aparece uma vez, mesmo com vários documentos.", largura: 12, tom: "alerta", acao: todos,
    corpo: a.itens.length ? [contagem, caixa] : el("p", {}, "Nenhum alerta agora."),
    fonte: "regra do Farejo", falta: `${a.regra} A marcação de lido vale só neste navegador.`,
  }))];
}

/** Ofícios chegam a dezenas de páginas: o começo fica à vista e o resto abre a pedido. */
function textoDaFonte(conteudo) {
  const paragrafos = conteudo.split("\n").filter((l) => l.trim());
  let corte = 0;
  for (let soma = 0; corte < paragrafos.length && (corte === 0 || soma + paragrafos[corte].length <= 1800); corte++) soma += paragrafos[corte].length;
  const nos = (itens) => itens.map((l) => el("p", {}, l));
  const [primeiro] = paragrafos;
  if (primeiro.length > 2600) {
    const fim = primeiro.lastIndexOf(" ", 1800);
    return [el("p", {}, `${primeiro.slice(0, fim)}…`), el("details", {}, el("summary", {}, "Ler o texto completo"), nos(paragrafos))];
  }
  return [nos(paragrafos.slice(0, corte)), corte < paragrafos.length && el("details", {}, el("summary", {}, "Ler o restante"), nos(paragrafos.slice(corte)))];
}

// --- Ficha -----------------------------------------------------------------------------------

const TONS_VERIFICACAO = { confirmado: "financeiro", divergente: "geral", descartado: "alerta" };
const SENTIDOS = {
  nao_verificado: "Ninguém conferiu além da fonte original.",
  confirmado: "Outra fonte confiável diz a mesma coisa.",
  divergente: "Outra fonte diz algo diferente. Diga qual e o que ela informa.",
  descartado: "Não vale para o trabalho. Sai dos números, dos alertas e do lote automático, mas continua guardado. Diga o motivo.",
};

/** O Farejo não confere notícias sozinha: aqui a pessoa registra o que concluiu. */
function verificacao(e) {
  const sentido = el("p", { class: "nota", "aria-live": "polite" });
  const nota = el("textarea", { name: "nota", maxlength: 300, rows: 3 }, e.validacao_nota ?? "");
  const campoNota = el("label", { class: "campo" }, "Observação", nota);
  const situacao = el("select", { name: "situacao" }, Object.entries(VALIDACOES).map(([v, t]) => el("option", { value: v, selected: v === e.validacao }, t)));
  const botao = el("button", { type: "submit", class: "botao botao-secundario" }, "Salvar verificação");
  const ajustar = () => {
    sentido.textContent = SENTIDOS[situacao.value];
    campoNota.hidden = situacao.value === "nao_verificado";
    nota.required = ["divergente", "descartado"].includes(situacao.value);
  };
  situacao.addEventListener("change", ajustar);
  ajustar();
  const formulario = el("form", { class: "verificar", autocomplete: "off" }, el("label", { class: "campo" }, "Situação", situacao), sentido, campoNota, botao);
  formulario.addEventListener("submit", async (evento) => {
    evento.preventDefault();
    botao.disabled = true;
    try {
      await api(`eventos/${e.id}/verificacao`, { situacao: situacao.value, nota: campoNota.hidden ? "" : nota.value.replace(/\s+/g, " ").trim() });
      avisar("Verificação salva.");
      recarregar();
    } catch (erro) {
      avisar(erro.message, true);
      botao.disabled = false;
    }
  });
  return painel({
    nome: "Verificação", largura: 12, tom: TONS_VERIFICACAO[e.validacao] ?? "geral", fonte: "registro manual",
    corpo: [e.validacao_em && el("p", {}, etiqueta(VALIDACOES[e.validacao], TONS_VERIFICACAO[e.validacao]), ` em ${dataHora(e.validacao_em)}`), formulario],
  });
}

const ORIGENS = { oficial: "Fonte oficial", empresa: "Site de empresa", cientifica: "Base científica", imprensa: "Imprensa do setor", setor: "Entidade do setor" };

export async function telaEvento(parametros) {
  const e = await api(`eventos/${Number(parametros.get("id"))}`);
  const dado = (nome, valor) => valor && el("div", {}, el("dt", {}, nome), el("dd", {}, valor));
  const { documento: d, estudo: s, inpi: p } = e;
  const juntar = (itens) => itens.map((i, k) => [k ? ", " : "", i]);
  return [
    el("a", { class: "voltar", href: "#eventos" }, "Voltar aos eventos"),
    titulo(e.titulo, null, el("a", { class: "botao", href: /^https?:/i.test(e.url) ? e.url : null, target: "_blank", rel: "noopener noreferrer" }, "Abrir na fonte")),
    grade(
      el("div", { class: "l8 pilha" },
        e.resumo && painel({
          nome: "Resumo da matéria", largura: 12, tom: "geral", fonte: `análise do Claude, feita ${e.resumo.empresa ? `para a ${e.resumo.empresa}` : "para o setor"}`, falta: avisoLeitura(e.resumo.leitura),
          corpo: el("div", { class: "prosa" }, el("p", {}, e.resumo.resumo), el("p", {}, el("strong", {}, "Por que importa: "), e.resumo.por_que_importa),
            el("p", {}, el("a", { class: "ligacao", href: `#relatorios?briefing=${e.resumo.briefing_id}` }, `Ver o briefing de ${data(e.resumo.periodo_fim)}`))) }),
        // O texto guardado repete os trechos, por isso só um dos dois aparece.
        e.mudanca ? painel({
          nome: "O que mudou na página", largura: 12, tom: "concorrencia", fonte: e.fonte, sobre: `${quandoMudou(e.mudanca)}.`,
          falta: "Um texto novo no site não prova que a prática mudou.", corpo: trocas(e.mudanca),
        }) : painel({ nome: "O que a fonte diz", largura: 12, tom: CATEGORIAS[e.categoria].cor, fonte: e.fonte,
          corpo: el("div", { class: "prosa" }, e.conteudo?.trim() ? textoDaFonte(e.conteudo) : el("p", { class: "nota" }, "A fonte só traz o título.")) }),
        s && painel({
          nome: "Estudo científico", largura: 12, tom: "inovacao", fonte: "PubMed", falta: "Um estudo isolado não autoriza uso clínico.",
          corpo: el("dl", { class: "ficha uma" }, dado("Tipo de estudo", `${EVIDENCIAS[s.evidencia]}${s.evidencia_regra ? `: ${s.evidencia_regra}` : ""}`),
            dado("Espécies", s.especies.join(", ") || "Não informadas"), dado("Objetivo", s.objetivo), dado("Metodologia", s.metodologia), dado("Resultados", s.resultados), dado("Conclusão dos autores", s.conclusao),
            dado("Limitações do estudo", s.limitacoes ?? "O resumo não informa. Veja o texto completo antes de usar o resultado."),
            dado("Autores", s.autores.join(", ")), dado("Instituição", s.instituicao), dado("Revista", s.revista), dado("Identificação", `PMID ${s.pmid}${s.doi ? `, DOI ${s.doi}` : ""}`)),
        }),
        d && painel({
          nome: "Documento regulatório", largura: 12, tom: "regulatorio", fonte: d.orgao,
          falta: [["proposta", "consulta_publica"].includes(d.natureza) && "Texto em discussão: ainda não é obrigação.",
            d.orgao === "FDA" && "Documento dos EUA: não cria obrigação no Brasil."].filter(Boolean).join(" ") || null,
          corpo: [el("dl", { class: "ficha" }, dado("Tipo", NATUREZAS[d.natureza]), dado("Situação", SITUACOES[d.situacao]), dado("Número", d.numero), dado("Prazo", d.prazo_em && data(d.prazo_em)), dado("Vigência", d.vigencia_em && data(d.vigencia_em)), dado("Como foi classificado", d.regra)),
            d.revogado_por && el("p", {}, el("a", { href: `#evento?id=${d.revogado_por}` }, "Ver o documento que o torna sem efeito")),
            e.normas.length > 0 && tabela({ colunas: ["Norma citada", "Situação", "Trecho"], linhas: e.normas.map((n) => [n.norma, SITUACOES[n.situacao], n.evidencia ?? ""]) })],
        }),
        p && painel({ nome: p.tipo === "marca" ? "Marca no INPI" : "Patente no INPI", largura: 12, tom: "inovacao", fonte: "INPI, Revista da Propriedade Industrial", falta: "Um registro não garante lançamento.",
          corpo: el("dl", { class: "ficha" }, dado("Processo", p.numero), dado("Titular", p.titulares), dado("Situação", p.situacao), dado("Classes", p.classes.join(", "))) }),
        painel({
          nome: "Análise associada", largura: 12, tom: "geral",
          corpo: e.analises.length ? e.analises.map((a) => el("div", { class: "bloco uso" },
            el("p", { class: "nota" }, `${PRIORIDADES[a.prioridade]}, ${AREAS[a.area_dona]}${a.confianca ? `. ${CONFIANCA[a.confianca]}` : ""}`), el("strong", {}, a.o_que_aconteceu ?? a.o_que_mudou),
            el("p", {}, a.por_que_importa), a.oportunidade && el("p", {}, `Oportunidade: ${a.oportunidade}`), a.ameaca && el("p", {}, `Ameaça: ${a.ameaca}`),
            el("p", {}, `Ação recomendada: ${a.acao_recomendada}`), a.hipotese && el("p", { class: "nota" }, `Falta confirmar: ${a.hipotese}`),
            el("a", { class: "ligacao", href: `#relatorios?briefing=${a.briefing_id}` }, a.briefing)))
            : el("p", { class: "nota" }, "Nenhuma análise importada trata deste acontecimento."),
        })),
      el("div", { class: "l4 pilha" },
        painel({
          nome: "Classificação", largura: 12, tom: CATEGORIAS[e.categoria].cor, fonte: "regras do Farejo",
          corpo: [el("p", {}, etiquetaCategoria(e.categoria)), relevancia(e.relevancia, e.relevancia_motivos),
            e.relevancia_motivos.length > 0 && el("ul", { class: "linhas" }, e.relevancia_motivos.map((m) => el("li", { class: "nota" }, m))),
            el("div", { class: "etiquetas" }, e.areas.map((a) => etiqueta(AREAS[a]))),
            e.temas.length > 0 && el("p", {}, "Temas: ", juntar(e.temas.map((t) => el("a", { href: `#eventos?tema=${encodeURIComponent(t.tema)}` }, t.tema))))],
        }),
        e.tipo === "acontecimento" && verificacao(e),
        (e.empresas.length > 0 || e.cidades.length > 0) && painel({
          nome: "Ligações", largura: 12, tom: "concorrencia",
          corpo: [e.empresas.length > 0 && el("p", {}, "Empresas: ", juntar(e.empresas.map((x) => el("a", { href: `#empresa?id=${x.id}` }, x.nome)))),
            e.cidades.length > 0 && el("p", {}, "Cidades: ", juntar(e.cidades.map((x) => el("a", { href: `#cidade?codigo=${x.codigo}` }, nomeCidade(x)))))],
        }),
        painel({
          nome: "Origem", largura: 12, tom: "geral",
          corpo: el("dl", { class: "ficha uma" }, dado("Fonte", linkExterno(e.fonte_url, e.fonte)), dado("Tipo de fonte", ORIGENS[e.origem]), dado("País", PAISES[e.pais] ?? e.pais),
            dado("Publicado em", e.publicado_em ? data(e.publicado_em) : "A fonte não informa"), dado("Coletado em", dataHora(e.coletado_em)), dado("Atualizado em", e.atualizado_em && dataHora(e.atualizado_em)),
            dado("Enviado para análise", e.exportado_em ? dataHora(e.exportado_em) : "Ainda não")),
        }))),
  ];
}
