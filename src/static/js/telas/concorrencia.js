// Inteligência Competitiva: panorama, comparação escolhida, perfis e vagas.

import { botaoArquivo } from "../arquivos.js";
import {
  REGIOES, TIPOS, api, avisar, data, el, linkExterno, num, plural, reais, recarregar,
} from "../base.js";
import { barras, colunas, legenda, linhas, matriz, rosca } from "../graficos.js";
import {
  abaValida, abas, evidencias, faixa, grade, indicador, listaEventos, painel, tabela, titulo, vazio,
} from "../componentes.js";
import { minha } from "../empresa.js";
import { TIPOS_DE_PAGINA, listaMudancas } from "../paginas.js";

const ABAS = [["panorama", "Panorama"], ["comparar", "Comparar empresas"], ["paginas", "Mudanças nas páginas"], ["empresas", "Empresas"], ["vagas", "Vagas"]];
const tomDe = (rede) => (rede.propria ? "expansao" : "concorrencia");
const tipoDe = (empresa) => (empresa.propria ? "Minha empresa" : TIPOS[empresa.tipo]);

export async function telaConcorrencia(parametros) {
  const aba = abaValida(parametros, ABAS);
  const corpo = { panorama, comparar, paginas, empresas, vagas }[aba];
  return [
    titulo("Inteligência competitiva", "Tamanho, território, portfólio e movimentos das redes, a partir do que elas mesmas publicam.",
      botaoArquivo("Baixar planilha", "planilhas/concorrentes.xlsx")),
    abas("concorrencia", aba, ABAS), ...await corpo(parametros)];
}

// --- Panorama -----------------------------------------------------------------------

async function panorama() {
  const [redes, mapa, comparativo] = await Promise.all([api("redes"), api("mapa"), api("comparativo")]);
  const lidas = redes.filter((r) => r.mapeada_desde);
  if (!lidas.length) return [vazio("O panorama aparece após a primeira coleta. Use “Coletar agora”.")];
  const rivais = lidas.filter((r) => !r.propria);
  const semLista = redes.filter((r) => !r.mapeada_desde).map((r) => r.nome);
  const total = lidas.reduce((s, r) => s + r.abertas, 0);
  const desde = `última coleta; acompanhamento desde ${data(lidas[0].mapeada_desde)}`;
  const falta = semLista.length ? `Sem lista pública de lojas: ${semLista.join(", ")}.` : null;
  const fonte = "sites das redes";
  const temMinha = lidas.some((r) => r.propria);
  const cores = coresDasRedes(temMinha);
  const emComum = temMinha && rivais.some((r) => r.cidades_em_comum !== null);

  return [
    grade(
      painel({
        nome: "Lojas abertas e em breve", sobre: "As duas contagens ficam separadas: “em breve” ainda não atende.", largura: 7, tom: "concorrencia",
        corpo: [
          legenda([{ nome: "Aberta", cor: "concorrencia" }, { nome: "Em breve", cor: "concorrencia", vazado: true }, ...(temMinha ? [{ nome: minha.nome, cor: "expansao" }] : [])]),
          barras(lidas.map((r) => ({
            nome: r.nome, destaque: r.propria, nota: `${plural(r.cidades, "cidade", "cidades")} em ${plural(r.estados, "estado", "estados")}`,
            valor: r.abertas + r.anunciadas, texto: `${r.abertas} + ${r.anunciadas}`,
            partes: [{ nome: "Abertas", valor: r.abertas, cor: tomDe(r) }, { nome: "Em breve", valor: r.anunciadas, cor: tomDe(r), vazado: true }],
          })))],
        unidade: "lojas", periodo: desde, fonte, falta,
        tabela: { colunas: ["Rede", { nome: "Abertas", numero: true }, { nome: "Em breve", numero: true }, { nome: "Cidades", numero: true }, { nome: "Estados", numero: true }],
          linhas: lidas.map((r) => [r.nome, r.abertas, r.anunciadas, r.cidades, r.estados]) },
      }),
      painel({
        nome: "Participação entre as redes lidas", sobre: "Não é participação de mercado: farmácias independentes ficam de fora.", largura: 5, tom: "concorrencia",
        corpo: rosca(lidas.map((r, i) => ({ nome: r.nome, valor: r.abertas, cor: cores[Math.min(i, 3)] })),
          { centro: "lojas abertas", unidade: "Lojas abertas", descricao: `Divisão das ${total} lojas abertas entre ${lidas.length} redes` }),
        unidade: "lojas abertas", periodo: "última coleta", fonte, falta,
      })),
    grade(
      distribuicao(mapa),
      crescimento(comparativo.empresas, lidas, cores, emComum ? 6 : 12),
      emComum && sobreposicao(rivais),
      anuncios(lidas)),
    grade(declarados(redes)),
  ];
}

function distribuicao(mapa) {
  const somas = {};
  for (const c of mapa.cidades) {
    for (const [rede, [abertas]] of Object.entries(c.redes)) {
      somas[rede] ??= {};
      somas[rede][c.uf] = (somas[rede][c.uf] ?? 0) + abertas;
    }
  }
  const ufs = Object.entries(REGIOES).flatMap(([regiao, lista]) => lista.map((uf) => ({ nome: uf, regiao })));
  const ordem = ufs.filter(({ nome }) => mapa.redes.some((r) => somas[r.nome]?.[nome]));
  const vazias = ufs.filter((u) => !ordem.includes(u)).map((u) => u.nome);
  return painel({
    nome: "Onde cada rede está", sobre: "Lojas abertas por estado, do Norte ao Sul.", largura: 12, tom: "concorrencia",
    corpo: matriz({ linhas: mapa.redes, colunas: ordem, estreita: true, nomeLinha: "Rede", tomDe,
      ler: (rede, uf) => ({ valor: somas[rede.nome]?.[uf.nome] ?? 0, dica: { titulo: `${rede.nome} em ${uf.nome}`, linhas: [["Lojas abertas", num(somas[rede.nome]?.[uf.nome] ?? 0), tomDe(rede)]], nota: `Região ${uf.regiao}` } }) }),
    unidade: "lojas abertas", periodo: "última coleta", fonte: "sites das redes",
    falta: [vazias.length && `Nenhuma loja destas redes em ${vazias.join(", ")}`,
      mapa.redes.some((r) => r.sem_cidade) && "Há lojas sem cidade identificada, fora desta conta"].filter(Boolean).join(". ").concat(vazias.length ? "." : ""),
  });
}

// Cada rede mantém a mesma cor em todos os gráficos da tela, na ordem do número de lojas.
// O verde fica para a minha empresa: sem ela, nenhuma rede o recebe.
const coresDasRedes = (temMinha) => (temMinha ? ["expansao", "concorrencia", "concorrencia-escura", "neutro"]
  : ["concorrencia", "neutro", "concorrencia-escura", "geral"]);

function crescimento(empresas, redes, cores, largura) {
  const ultimo = new Date().getFullYear() - 1;
  const anos = Array.from({ length: 12 }, (_, i) => ultimo - 11 + i);
  const escolhidas = redes.slice(0, 4).map((r) => empresas.find((e) => e.nome === r.nome)).filter((e) => e && Object.keys(e.aberturas).length);
  const series = escolhidas.map((e, i) => {
    let soma = Object.entries(e.aberturas).filter(([ano]) => Number(ano) < anos[0]).reduce((s, [, n]) => s + n, 0);
    return { nome: e.nome, cor: cores[i], pontos: anos.map((ano) => [ano, (soma += e.aberturas[ano] ?? 0)]) };
  });
  return painel({
    nome: "Crescimento das redes", sobre: "Farmácias registradas hoje, somadas pelo ano em que o CNPJ foi aberto.", largura, tom: "concorrencia",
    corpo: series.length ? linhas({ series, nomes: true, formato: num, descricao: "Registros ativos acumulados por ano de abertura do CNPJ" }) : vazio("Sem registros do MAPA para comparar."),
    unidade: "registros ativos acumulados", periodo: `${anos[0]} a ${ultimo}`, fonte: "MAPA e cadastro do CNPJ",
    falta: "É um mínimo: quem fechou e quem registrou outro nome não aparece.",
    tabela: { colunas: ["Ano", ...series.map((s) => ({ nome: s.nome, numero: true }))], linhas: anos.map((ano, i) => [ano, ...series.map((s) => s.pontos[i][1])]) },
  });
}

function sobreposicao(rivais) {
  return painel({
    nome: "Disputa pelas mesmas cidades", sobre: `Cidades em que a rede divide o espaço com a ${minha.nome}.`, largura: 6, tom: "concorrencia",
    corpo: [
      legenda([{ nome: "Cidades em comum", cor: "concorrencia" }, { nome: "Só a concorrente", cor: "neutro" }]),
      barras(rivais.map((r) => ({
        nome: r.nome, valor: r.cidades, texto: `${r.cidades_em_comum} de ${r.cidades}`,
        partes: [{ nome: "Em comum", valor: r.cidades_em_comum, cor: "concorrencia" }, { nome: "Só ela", valor: r.cidades - r.cidades_em_comum, cor: "neutro" }],
      }))),
      rivais.filter((r) => r.so_ela.length).map((r) => el("details", {},
        el("summary", {}, `${r.nome}: ${plural(r.so_ela.length, "cidade", "cidades")} sem unidade da ${minha.nome}, aberta ou anunciada`), el("p", {}, r.so_ela.join(", "))))],
    unidade: "cidades com loja aberta", periodo: "última coleta", fonte: "sites das redes",
  });
}

function anuncios(redes) {
  const com = redes.filter((r) => r.cidades_anunciadas.length);
  return painel({
    nome: "Aberturas anunciadas", sobre: "Cidades marcadas como “em breve” nos sites. Nenhuma rede informa a data.", largura: 12, tom: "concorrencia",
    corpo: com.length ? tabela({
      colunas: ["Rede", { nome: "Lojas", numero: true }, "Cidades"],
      linhas: com.map((r) => ({ classe: r.propria ? "minha" : null, celulas: [el("strong", {}, r.nome), r.anunciadas, r.cidades_anunciadas.join(", ")] })),
    }) : el("p", { class: "nota" }, "Nenhuma loja anunciada nas listas lidas."),
    periodo: "última coleta", fonte: "sites das redes",
  });
}

function declarados(redes) {
  const falta = (texto) => el("span", { class: "nota" }, texto);
  return painel({
    nome: "O que as redes declaram", sobre: "Números informados pela própria rede. O método é outro, por isso não entram nos gráficos acima.", largura: 12, tom: "concorrencia",
    corpo: tabela({
      colunas: ["Rede", { nome: "Contadas no site", numero: true }, { nome: "Declaradas", numero: true }, { nome: "Investimento mínimo", numero: true }, "Declaração", "Mudanças desde o início"],
      linhas: redes.map((r) => ({ classe: r.propria ? "minha" : null, celulas: [
        el("strong", {}, r.nome), r.mapeada_desde ? num(r.abertas) : falta("Sem lista pública"),
        r.unidades_declaradas === null ? falta("Não consta") : num(r.unidades_declaradas),
        r.investimento_minimo === null ? falta("Não consta") : `R$ ${num(r.investimento_minimo / 1000)} mil`,
        r.url_perfil ? linkExterno(r.url_perfil, r.declarado_em ? `Portal do Franchising, ${data(r.declarado_em)}` : "Portal do Franchising") : falta("Não consta"),
        r.mapeada_desde ? (r.novas ? plural(r.novas, "loja nova", "lojas novas") : `Nenhuma desde ${data(r.mapeada_desde)}`) : "",
      ] })),
    }),
    fonte: "Portal do Franchising e sites das redes",
  });
}

// --- Comparação ------------------------------------------------------------------------

async function comparar(parametros) {
  const [{ empresas: todas, metodos }, formas, comunicacao, concorrentes] = await Promise.all([
    api("comparativo"), api("formas"), api("comunicacao"), api("concorrentes")]);
  const pedidas = (parametros.get("ids") ?? "").split(",").map(Number);
  let ids = todas.filter((e) => pedidas.includes(e.id)).map((e) => e.id);
  if (ids.length < 2) ids = todas.filter((e) => e.abertas !== null).map((e) => e.id).slice(0, 4);
  const escolhidas = todas.filter((e) => ids.includes(e.id));
  const alternar = (id) => {
    const novas = ids.includes(id) ? ids.filter((i) => i !== id) : [...ids, id];
    if (novas.length < 2) return avisar("Mantenha pelo menos duas empresas na comparação.", true);
    if (novas.length > 5) return avisar("Compare até cinco empresas por vez.", true);
    location.hash = `concorrencia?aba=comparar&ids=${novas.join(",")}`;
  };
  const sem = (valor, texto = "Não informado") => (valor === null || valor === undefined ? el("span", { class: "nota" }, texto) : num(valor));
  const canais = Object.fromEntries(comunicacao.empresas.map((e) => [e.id, e]));
  const cartoes = Object.fromEntries(concorrentes.map((c) => [c.id, c.battlecard]));
  const linha = (nome, ler, metodo) => [el("div", {}, el("strong", {}, nome), metodo && el("span", { class: "nota" }, metodo)), ...escolhidas.map(ler)];
  const comForma = escolhidas.filter((e) => formas.empresas.some((f) => f.nome === e.nome));

  return [
    grade(painel({
      nome: "Escolha as empresas", sobre: "De duas a cinco.", largura: 12, tom: "concorrencia",
      corpo: el("div", { class: "escolhas" }, todas.map((e) => el("button", {
        type: "button", class: "escolha", "data-tom": tomDe(e), "aria-pressed": String(ids.includes(e.id)), onclick: () => alternar(e.id) }, e.nome))),
    })),
    grade(painel({
      nome: "Lado a lado", largura: 12, tom: "concorrencia", periodo: "última coleta", fonte: "sites das redes, MAPA e Portal do Franchising",
      falta: "“Não informado” quer dizer que o Farejo não achou o dado, e não que ele seja zero.",
      corpo: tabela({
        colunas: ["", ...escolhidas.map((e) => ({ nome: el("a", { href: `#empresa?id=${e.id}` }, e.nome), numero: true }))],
        linhas: [
          linha("Lojas abertas", (e) => sem(e.abertas, "Sem lista pública"), metodos.abertas),
          linha("Lojas em breve", (e) => sem(e.anunciadas, "Sem lista pública"), metodos.anunciadas),
          linha("Unidades declaradas", (e) => sem(e.unidades_declaradas), metodos.unidades_declaradas),
          linha("Registros no MAPA", (e) => num(e.registros_mapa), metodos.registros_mapa),
          linha("Cidades com loja", (e) => sem(e.cidades, "Sem lista pública")),
          linha("Estados com loja", (e) => sem(e.estados, "Sem lista pública")),
          minha.nome && linha(`Cidades em comum com a ${minha.nome}`, (e) => (e.propria ? "" : sem(e.cidades_em_comum, "Sem lista pública"))),
          linha("Investimento mínimo", (e) => (e.investimento_minimo === null ? sem(null) : reais(e.investimento_minimo)), "Declarado pela rede."),
          linha("Formas farmacêuticas", (e) => sem(e.formas, "Catálogo não lido"), metodos.formas),
          linha("Preços publicados", (e) => (e.precos ? `${reais(e.precos.menor, 2)} a ${reais(e.precos.maior, 2)}, ${e.precos.itens} itens` : sem(null, "Não publica")), "Linha própria, no site."),
          linha("Acontecimentos em 90 dias", (e) => num(e.eventos_90_dias), metodos.eventos_90_dias),
          linha("Publicações próprias em um ano", (e) => sem(canais[e.id]?.publicacoes_em_um_ano, "Não contado"), "Tudo o que saiu nos canais em que é possível contar."),
          linha("Vagas registradas em 90 dias", (e) => num(e.vagas_90_dias), "Registradas à mão na aba Vagas."),
          linha("Movimento recente", (e) => cartoes[e.id]?.cartao.movimento_recente ?? sem(null, "Depende de análise importada"), "Leitura do Claude."),
        ].filter(Boolean),
      }),
    })),
    comForma.length > 1 && grade(painel({
      nome: "Formas farmacêuticas anunciadas", sobre: "Célula cheia: o site anuncia. Célula vazia: não foi encontrada no site.", largura: 8, tom: "inovacao",
      corpo: matriz({
        nomeLinha: "Forma", colunas: comForma, tomDe: (_, e) => tomDe(e),
        linhas: formas.formas.filter((f) => comForma.some((e) => f.empresas[e.nome])).map((f) => ({ ...f, nome: f.forma })),
        ler: (f, e) => ({ valor: f.empresas[e.nome] ? 1 : 0, texto: f.empresas[e.nome] ? "✓" : "", dica: { titulo: `${e.nome}: ${f.forma}`, nota: `No site: ${(f.empresas[e.nome] ?? []).join(", ")}` } }),
      }),
      fonte: "sites das empresas", periodo: "última coleta", falta: formas.limites,
    })),
  ];
}

// --- Empresas ------------------------------------------------------------------------------

// Cada página lida guarda o texto; a coleta seguinte mostra o que ficou diferente.
async function paginas() {
  const { paginas: vigiadas, mudancas } = await api("paginas");
  if (!vigiadas.length) return [vazio("As páginas aparecem após a primeira coleta. Use “Coletar agora”.")];
  return [grade(
    painel({
      nome: "O que mudou", largura: 7, tom: "concorrencia", fonte: "sites das empresas", falta: "Um texto novo no site não prova que a prática mudou.",
      sobre: "Trechos das páginas de franquia e apresentação, antes e depois.",
      corpo: listaMudancas(mudancas, `Nenhuma mudança desde a primeira leitura, em ${data(vigiadas.map((p) => p.criada_em).sort()[0])}. Ela é a base de comparação.`),
    }),
    painel({
      nome: "Páginas vigiadas", largura: 5, tom: "geral", fonte: "sites das empresas", periodo: "última coleta",
      falta: "Só entram páginas que o site permite a robôs.",
      corpo: tabela({
        colunas: ["Empresa", "Página", "Lida em", { nome: "Mudanças", numero: true }],
        linhas: vigiadas.map((p) => ({ classe: p.propria ? "minha" : null, celulas: [el("a", { href: `#empresa?id=${p.empresa_id}` }, p.empresa), linkExterno(p.url, TIPOS_DE_PAGINA[p.tipo]), data(p.lida_em), p.mudancas] })),
      }),
    }))];
}

async function empresas() {
  const [concorrentes, { empresas: numeros }] = await Promise.all([api("concorrentes"), api("comparativo")]);
  const porId = Object.fromEntries(numeros.map((e) => [e.id, e]));
  const propria = numeros.find((e) => e.propria);
  const todas = [...(propria ? [{ ...propria, eventos: propria.eventos_90_dias }] : []), ...concorrentes];
  const ordem = (e) => (e.propria ? 1e6 : porId[e.id]?.abertas ?? porId[e.id]?.registros_mapa ?? 0);
  return [el("div", { class: "cartoes" }, todas.sort((a, b) => ordem(b) - ordem(a)).map((e) => {
    const n = porId[e.id];
    return el("a", { class: "cartao", href: `#empresa?id=${e.id}` },
      el("h3", {}, e.nome), el("p", { class: "nota" }, tipoDe(e)),
      n ? el("dl", {},
        el("div", {}, el("dt", {}, "Lojas abertas"), el("dd", {}, n.abertas ?? "–")),
        el("div", {}, el("dt", {}, "Em breve"), el("dd", {}, n.anunciadas ?? "–")),
        el("div", {}, el("dt", {}, "Registros MAPA"), el("dd", {}, n.registros_mapa)))
        : el("p", {}, plural(e.eventos, "acontecimento guardado", "acontecimentos guardados")),
      n && n.abertas === null && el("p", { class: "nota" }, "Traço: a rede não publica lista de lojas."));
  }))];
}

export async function telaEmpresa(parametros) {
  const id = Number(parametros.get("id"));
  const [ficha, produtos, redes, comunicacao, { paginas: vigiadas, mudancas }] = await Promise.all([
    api(`empresas/${id}`), api(`portfolio?empresa=${id}&limite=2000`), api("redes"), api("comunicacao"), api(`paginas?empresa=${id}`)]);
  const { empresa, numeros: n, lojas_por_estado: lojas } = ficha;
  const rede = redes.find((r) => r.nome === empresa.nome);
  const canais = comunicacao.empresas.find((e) => e.id === id)?.canais ?? [];
  const tom = tomDe(empresa);
  const deLinha = produtos.itens.filter((p) => p.grupo === "produto");
  const anos = Object.keys(n?.aberturas ?? {}).map(Number);
  const faixaAnos = anos.length ? Array.from({ length: Math.max(...anos) - Math.min(...anos) + 1 }, (_, i) => Math.min(...anos) + i) : [];
  const ausente = (texto) => ({ valor: "–", contexto: texto });
  const barrasUf = (itens) => barras(itens.map((l) => ({ nome: l.uf, valor: l.abertas + l.anunciadas, texto: l.anunciadas ? `${l.abertas} + ${l.anunciadas}` : num(l.abertas),
    partes: [{ nome: "Abertas", valor: l.abertas, cor: tom }, { nome: "Em breve", valor: l.anunciadas, cor: tom, vazado: true }] })), { maximo: lojas[0].abertas + lojas[0].anunciadas });
  const metodo = (chave, origem) => ({ definicao: ficha.metodos[chave], origem, periodo: "última coleta" });

  const temLado = rede?.cidades_anunciadas.length > 0 || faixaAnos.length > 2;

  return [
    el("a", { class: "voltar", href: "#concorrencia?aba=empresas" }, "Voltar às empresas"),
    titulo(empresa.nome, [tipoDe(empresa), empresa.site && [". ", linkExterno(empresa.site, "Site oficial")]].flat(),
      el("a", { class: "botao botao-secundario", href: `#eventos?concorrente=${id}` }, "Ver acontecimentos")),
    n && faixa(
      indicador({ nome: "Lojas abertas", tom, ficha: metodo("abertas", "Site da rede"), ...(n.abertas === null ? ausente("Sem lista pública") : { valor: num(n.abertas), contexto: `${plural(n.cidades, "cidade", "cidades")}, ${plural(n.estados, "estado", "estados")}` }) }),
      indicador({ nome: "Em breve", tom, ficha: metodo("anunciadas", "Site da rede"), ...(n.anunciadas === null ? ausente("Sem lista pública") : { valor: num(n.anunciadas), contexto: "Anunciadas, sem data" }) }),
      indicador({ nome: "Declaradas", tom, ficha: metodo("unidades_declaradas", "Portal do Franchising"), ...(n.unidades_declaradas === null ? ausente("Não consta") : { valor: num(n.unidades_declaradas), contexto: `Pela rede${n.declarado_em ? `, em ${data(n.declarado_em)}` : ""}` }) }),
      indicador({ nome: "Registros no MAPA", tom, ficha: metodo("registros_mapa", "MAPA e CNPJ"), valor: num(n.registros_mapa), contexto: "Com o nome da marca" }),
      indicador({ nome: "Formas anunciadas", tom: "inovacao", ficha: metodo("formas", "Site da empresa"), ...(n.formas === null ? ausente("Catálogo não lido") : { valor: num(n.formas), contexto: "Com nomes padronizados" }) }),
      minha.nome && !empresa.propria && indicador({ nome: "Cidades em comum", tom, ficha: { definicao: `Cidades em que a empresa e a ${minha.nome} têm loja aberta.`, origem: "Sites das redes", periodo: "última coleta" }, ...(n.cidades_em_comum === null ? ausente("Falta a lista de lojas de uma das duas") : { valor: num(n.cidades_em_comum), contexto: `Com a ${minha.nome}` }) })),
    grade(
      painel({
        nome: "Como se apresenta", largura: empresa.propria ? 12 : 5, tom, falta: ficha.perfil.posicionamento.length > 0 && "É o que a empresa diz de si. O Farejo não confere.",
        corpo: ficha.perfil.posicionamento.length ? provas(ficha.perfil.posicionamento) : el("p", { class: "nota" }, ficha.perfil.falta_posicionamento),
      }),
      !empresa.propria && painel({ nome: "Leitura estratégica", largura: 7, tom, corpo: battlecard(ficha.analise_ia) }),
      ficha.perfil.condicoes.length > 0 && condicoes(ficha, tom),
      lojas.length > 0 && painel({
        nome: "Lojas por estado", largura: temLado ? 5 : 12, tom, unidade: "lojas", periodo: "última coleta", fonte: "site da rede",
        corpo: [legenda([{ nome: "Aberta", cor: tom }, { nome: "Em breve", cor: tom, vazado: true }]),
          barrasUf(lojas.slice(0, 14)),
          lojas.length > 14 && el("details", {}, el("summary", {}, `Mais ${lojas.length - 14} estados`), barrasUf(lojas.slice(14)))],
      }),
      temLado && el("div", { class: `l${lojas.length ? 7 : 12} pilha` },
        rede?.cidades_anunciadas.length > 0 && painel({ nome: "Aberturas anunciadas", tom, largura: 12, corpo: el("p", {}, rede.cidades_anunciadas.join(", ")), fonte: "site da rede", periodo: "última coleta" }),
        faixaAnos.length > 2 && painel({
          nome: "Farmácias por ano de abertura", largura: 12, tom, unidade: "registros ativos hoje", periodo: `${faixaAnos[0]} a ${faixaAnos.at(-1)}`, fonte: "MAPA e cadastro do CNPJ", falta: "Quem fechou não aparece.",
          corpo: colunas({ rotulos: faixaAnos.map(String), series: [{ nome: "Aberturas", cor: tom, valores: faixaAnos.map((a) => n.aberturas[a] ?? 0) }], altura: 200, descricao: `Aberturas de ${empresa.nome} por ano` }),
        })),
      painel({
        nome: "Formas farmacêuticas", largura: 6, tom: "inovacao", fonte: "site da empresa", periodo: "última coleta",
        corpo: ficha.formas.length ? el("div", { class: "etiquetas" }, ficha.formas.map((f) => el("span", { class: "etiqueta" }, f))) : el("p", { class: "nota" }, "O Farejo não lê as formas farmacêuticas no site desta empresa."),
      }),
      painel({
        nome: "Linha de produtos e preços", largura: 6, tom: "inovacao", fonte: "site da empresa", periodo: "última coleta",
        corpo: deLinha.length ? tabela({ colunas: ["Produto", { nome: "Preço", numero: true }], linhas: deLinha.map((p) => [linkExterno(p.url, p.nome), p.preco === null ? "Sem preço" : reais(p.preco, 2)]) })
          : el("p", { class: "nota" }, "Nenhum produto com página própria encontrado."),
      }),
      vigiadas.length > 0 && painel({
        nome: "Mudanças nas páginas", largura: 12, tom, fonte: "site da empresa", falta: "Um texto novo no site não prova que a prática mudou.",
        sobre: ["Páginas vigiadas: ", vigiadas.map((p, i) => [i ? ", " : "", linkExterno(p.url, TIPOS_DE_PAGINA[p.tipo].toLowerCase())]), "."],
        corpo: listaMudancas(mudancas, `Nenhuma mudança desde a primeira leitura, em ${data(vigiadas[0].criada_em)}.`),
      }),
      painel({ nome: "Movimentações", largura: 6, tom: "geral", corpo: listaEventos(ficha.eventos, "Nenhum acontecimento ligado a esta empresa até agora."), fonte: "fontes de publicações" }),
      painel({
        nome: "Marcas e patentes", largura: 6, tom: "inovacao", fonte: "INPI", falta: "Um pedido no INPI não garante lançamento.",
        corpo: ficha.inpi.length ? tabela({ colunas: ["Processo", "Nome", "Situação"], linhas: ficha.inpi.map((p) => [p.numero, p.nome, p.situacao]) }) : el("p", { class: "nota" }, "Nenhum processo ligado a esta empresa nas revistas lidas."),
      }),
      painel({
        nome: "Canais acompanhados", largura: 12, tom: "geral",
        corpo: canais.length ? tabela({ colunas: ["Fonte", "Última publicação"], linhas: canais.map((c) => [linkExterno(c.url, c.nome), c.ultima_publicacao ? data(c.ultima_publicacao) : "Não se aplica"]) })
          : el("p", { class: "nota" }, "Esta empresa não tem canal próprio lido pelo Farejo. Os dados vêm do MAPA e do Portal do Franchising."),
      })),
  ];
}

/** Trechos juntos por fonte. O que é do site vai entre aspas; número de cadastro ou de contagem, não. */
function provas(itens) {
  const porFonte = Map.groupBy(itens, (p) => `${p.fonte} ${p.url} ${p.citacao}`);
  return el("div", { class: "provas" }, [...porFonte.values()].map((grupo) => {
    const [{ url, fonte, data: dia, antiga }] = grupo;
    return el("div", {},
      grupo.map((p) => el("p", {}, p.perto && el("strong", {}, `${p.perto}: `), p.citacao ? `“${p.texto}”` : p.texto)),
      el("p", { class: "nota" }, linkExterno(url, fonte), dia && `, ${fonte === "Portal do Franchising" ? "declarado" : "lido"} em ${data(dia)}`, antiga && ". Dado com mais de um ano"));
  }));
}

/** Só entram na tabela as condições com prova. O que falta vai em uma lista, com o motivo. */
function condicoes({ empresa, perfil, minhas_condicoes: minhas }, tom) {
  const achadas = perfil.condicoes.filter((c) => c.provas.length);
  const motivos = Map.groupBy(perfil.condicoes.filter((c) => !c.provas.length), (c) => c.falta);
  const daMinha = (chave) => minhas.find((c) => c.chave === chave);
  const celula = (c) => (c?.provas.length ? provas(c.provas) : el("span", { class: "nota" }, c?.falta ?? "Não informado"));
  return painel({
    nome: "Condições de franquia e preços", largura: 12, tom, fonte: "site da empresa e Portal do Franchising",
    falta: "Cada rede calcula do seu jeito: compare com cuidado. Promessa de retorno ou de faturamento não é garantia.",
    corpo: [
      achadas.length > 0 && tabela({
        colunas: ["", empresa.nome, minhas && minha.nome].filter((c) => c !== null && c !== undefined),
        linhas: achadas.map((c) => [el("strong", {}, c.nome), celula(c), minhas && celula(daMinha(c.chave))].filter(Boolean)) }),
      ...[...motivos].map(([motivo, itens]) => el("p", { class: "nota ausentes" }, el("strong", {}, `${motivo}: `), `${itens.map((c) => c.nome.toLowerCase()).join(", ")}.`))],
  });
}

function battlecard(analise) {
  if (!analise) return vazio("Pontos fortes e como responder aparecem quando uma análise importada tratar desta empresa.", el("a", { class: "botao botao-secundario", href: "#analises" }, "Abrir as análises"));
  const { cartao, evidencias: provas, periodo_fim: fim } = analise;
  const lista = (nome, itens) => itens.length > 0 && el("div", { class: "bloco" }, el("h3", {}, nome), el("ul", { class: "linhas" }, itens.map((i) => el("li", {}, i))));
  return [
    el("div", { class: "bloco" }, el("h3", {}, "Movimento recente"), el("p", {}, cartao.movimento_recente)),
    lista("Pontos fortes", cartao.pontos_fortes), lista("Pontos fracos", cartao.pontos_fracos),
    el("div", { class: "bloco uso" }, el("h3", {}, "Como responder"), el("p", {}, cartao.como_responder)),
    el("p", { class: "nota" }, `Análise de ${data(fim)}. Fontes: `, evidencias(provas ?? []))];
}

// --- Vagas ------------------------------------------------------------------------------------

// Os portais proíbem robôs: a busca abre no navegador, e a pessoa registra o que achar.
async function vagas() {
  const [{ vagas: lista, buscas }, concorrentes] = await Promise.all([api("vagas"), api("concorrentes")]);
  const campo = (rotulo, controle, classe = "") => el("label", { class: `campo ${classe}` }, rotulo, controle);
  const formulario = el("form", { class: "filtros", autocomplete: "off" },
    campo("Cargo", el("input", { name: "cargo", required: true, minlength: 3, maxlength: 120 }), "duplo"),
    campo("Empresa", el("select", { name: "empresa_id" }, el("option", { value: "" }, "Não informada"), concorrentes.map((c) => el("option", { value: c.id }, c.nome)))),
    campo("Cidade", el("input", { name: "cidade", required: true, minlength: 2, maxlength: 80 })),
    campo("Estado", el("input", { name: "uf", required: true, pattern: "[A-Za-z]{2}", maxlength: 2, placeholder: "SP", title: "Sigla do estado, com duas letras" })),
    campo("Publicada em", el("input", { name: "publicada_em", type: "date", required: true })),
    campo("Endereço do anúncio", el("input", { name: "url", type: "url", required: true, maxlength: 500, placeholder: "https://" }), "duplo"),
    el("button", { type: "submit", class: "botao" }, "Registrar vaga"));
  formulario.addEventListener("submit", async (evento) => {
    evento.preventDefault();
    const dados = Object.fromEntries(new FormData(formulario));
    try {
      const { nova } = await api("vagas", { ...dados, uf: dados.uf.toUpperCase(), empresa_id: Number(dados.empresa_id) || null });
      avisar(nova ? "Vaga registrada." : "Esse anúncio já existia e foi atualizado.");
      recarregar();
    } catch (erro) {
      avisar(erro.message, true);
    }
  });
  const leitura = (v) => (v.ela_tem === false ? "A rede ainda não tem loja na cidade"
    : v.ela_tem ? "A rede já tem loja na cidade" : "Rede sem lista de lojas para comparar");
  return [grade(
    painel({
      nome: "Vagas como sinal de expansão", largura: 12, tom: "concorrencia",
      sobre: "Uma vaga indica interesse em uma cidade, mas não confirma abertura de loja.",
      corpo: lista.length ? tabela({
        colunas: ["Vaga", "Empresa", "Cidade", "Publicada em", "Leitura"],
        linhas: lista.map((v) => [linkExterno(v.url, v.cargo), v.empresa ?? "Não informada", `${v.cidade} (${v.uf})`, data(v.publicada_em), leitura(v)]),
      }) : vazio("Nenhuma vaga registrada. Os portais não permitem leitura automática: procure nos links abaixo e registre o que encontrar."),
      fonte: "registro manual",
    }),
    painel({
      nome: "Registrar uma vaga", largura: 12, tom: "concorrencia",
      corpo: [el("p", {}, "Procure em ", buscas.map((b, i) => [i ? ", " : "", linkExterno(b.url, b.nome)]), "."), formulario],
    }))];
}
