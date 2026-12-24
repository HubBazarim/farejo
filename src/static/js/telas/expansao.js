// Expansão: mapa, ranking de cidades, reforço de cobertura e ficha da cidade.

import { botaoArquivo } from "../arquivos.js";
import {
  REGIOES, api, data, dataHora, el, linkExterno, nomeCidade, num, plural, porcento, reais,
} from "../base.js";
import { barras, comDica, faixas, legenda, matriz } from "../graficos.js";
import { mapaCobertura, mapaPresenca, mapaRanking, palco } from "../mapas.js";
import { linkEscolher, minha } from "../empresa.js";
import {
  abaValida, abas, etiqueta, faixa, faixaAviso, grade, indicador, listaEventos, painel, tabela, titulo, vazio,
} from "../componentes.js";

const ABAS = [["ranking", "Mapa e ranking"], ["firmeza", "Firmeza do ranking"], ["cobertura", "Onde reforçar"], ["mercado", "Estados e mercado"], ["metodo", "Como é calculado"]];
const MOSTRAR = 20;
const SO_PESOS = "Testa só os pesos. Não mede erro nos dados, vendas nem lucro.";
const EXPLORATORIO = "Índice exploratório: os pesos são hipóteses e não medem vendas nem lucro.";

export async function telaExpansao(parametros) {
  const aba = abaValida(parametros, ABAS);
  const [dados, mapa] = await Promise.all([api("expansao"), api("mapa")]);
  const topo = [titulo("Expansão", "Onde há clínicas veterinárias, que são quem prescreve, e quem já atende cada cidade.",
    botaoArquivo("Baixar planilha", "planilhas/expansao.xlsx")), abas("expansao", aba, ABAS)];
  if (!dados.novas.length) return [...topo, vazio("O ranking de cidades aparece após a primeira coleta. Use “Coletar agora”.")];
  if (dados.aviso) topo.push(faixaAviso(dados.aviso, linkEscolher(minha.nome ? "Trocar a empresa" : undefined)));
  return [...topo, ...await { ranking, firmeza, cobertura, mercado, metodo }[aba](dados, mapa, parametros)];
}

// --- Mapa e ranking ----------------------------------------------------------------------

async function ranking(dados, mapa, parametros) {
  const camadas = [["ranking", "Cidades para investigar"], ["lojas", "Lojas das redes"], ...(dados.neutro ? [] : [["cobertura", "Clínicas por unidade"]])];
  let camada = "ranking";
  let uf = parametros.get("uf");
  if (!dados.estados.some((e) => e.uf === uf)) uf = null;
  let limite = MOSTRAR;
  // Sem a firmeza, o ranking continua útil: a coluna só perde a faixa.
  const firmes = new Map((await api("expansao/firmeza").catch(() => ({ cidades: [] }))).cidades.map((c) => [c.codigo, c]));
  const area = el("div");
  const corpo = el("tbody");
  const nome = el("p", { class: "nota", "aria-live": "polite" });
  const mais = el("button", { class: "botao botao-secundario mais", type: "button", onclick: () => { limite += MOSTRAR; listar(); } }, "Mostrar mais");
  const limpar = el("button", { class: "ligacao", type: "button", onclick: () => { filtrar(null); desenhar(); } }, "Ver o Brasil todo");
  const botoes = camadas.map(([chave, texto]) => el("button", { type: "button", class: "escolha", "data-tom": "expansao", onclick: () => { camada = chave; desenhar(); } }, texto));

  async function desenhar() {
    botoes.forEach((b, i) => b.setAttribute("aria-pressed", String(camadas[i][0] === camada)));
    try {
      area.replaceChildren(await (camada === "lojas" ? mapaPresenca(mapa, { largo: true, uf, aoFocar: filtrar })
        : camada === "cobertura" ? mapaCobertura(dados.estados, uf, filtrar) : mapaRanking(mapa, dados.novas, uf, filtrar)));
    } catch (erro) {
      area.replaceChildren(vazio(erro.message));
    }
  }
  function listar() {
    const cidades = dados.novas.filter((c) => !uf || c.uf === uf);
    nome.textContent = uf ? `${plural(cidades.length, "cidade", "cidades")} em ${uf}` : `${cidades.length} cidades no país`;
    corpo.replaceChildren(...cidades.slice(0, limite).map((c) => linhaCidade(c, firmes.get(c.codigo))));
    if (!cidades.length) corpo.append(el("tr", {}, el("td", { colspan: 5 }, dados.neutro ? "Neste estado, nenhuma cidade entrou no ranking." : `Neste estado, nenhuma cidade sem unidade chega a ${dados.minimo_clinicas} clínicas, segundo o IBGE.`)));
    mais.hidden = cidades.length <= limite;
    limpar.hidden = !uf;
  }
  /** O mapa já mudou de lugar quando chama; a tabela acompanha. */
  function filtrar(escolhido) {
    uf = escolhido;
    limite = MOSTRAR;
    history.replaceState(null, "", `#expansao${uf ? `?uf=${uf}` : ""}`);
    listar();
  }
  await desenhar();
  listar();
  const elevada = [...dados.novas, ...dados.adensar].filter((c) => c.sinais.includes("concorrencia_elevada")).length;
  const baixa = dados.adensar.filter((c) => c.sinais.includes("baixa_cobertura")).length;
  const ficha = (definicao, origem = "IBGE e sites das redes") => ({ definicao, origem, periodo: "última coleta" });

  const comRede = mapa.cidades.filter((c) => c.rivais).length;

  return [
    dados.neutro ? faixa(
      indicador({ nome: "Cidades no ranking", valor: num(dados.novas.length), tom: "expansao", contexto: "Com clínicas contadas pelo IBGE", ficha: ficha("Cidades em que o IBGE divulga pelo menos uma clínica veterinária.") }),
      indicador({ nome: "Cidades com loja de rede", valor: num(comRede), tom: "concorrencia", contexto: "Só redes com lista pública", ficha: ficha("Cidades com pelo menos uma loja aberta nas listas dos sites das redes.", "Sites das redes") }),
      indicador({ nome: "Concorrência elevada", valor: num(elevada), tom: "concorrencia", contexto: "Cidades com duas ou mais farmácias do ramo", ficha: ficha("Duas ou mais lojas de redes ou farmácias só veterinárias encontradas.", "Sites das redes e MAPA") }))
    : faixa(
      indicador({ nome: "Sem unidade própria", valor: num(dados.novas.length), tom: "expansao", contexto: `Cidades com ${dados.minimo_clinicas} clínicas ou mais`, ficha: ficha(`Cidades sem unidade própria, aberta ou em breve, com ${dados.minimo_clinicas} clínicas ou mais.`) }),
      indicador({ nome: "Cobertura baixa", valor: num(baixa), tom: "expansao", href: "#expansao?aba=cobertura", contexto: "Cidades com loja e muitas clínicas para cada uma", ficha: ficha("Cidades com unidade própria e pelo menos 1,5 vez a mediana de clínicas por unidade da rede.") }),
      indicador({ nome: "Concorrência elevada", valor: num(elevada), tom: "concorrencia", contexto: "Entre as cidades do ranking e as que já têm loja", ficha: ficha(`Dois ou mais concorrentes diretos, e pelo menos o dobro das unidades da ${minha.nome}.`, "Sites das redes e MAPA") }),
      indicador({ nome: "Clínicas por unidade", valor: num(dados.clinicas_por_unidade_tipica), tom: "expansao", contexto: "Mediana das cidades com unidade própria", ficha: { definicao: "Metade das cidades com unidade própria tem mais clínicas por unidade que isto.", origem: `IBGE e site da ${minha.nome}`, periodo: String(dados.ano) } })),
    palco({ nome: "O mapa do mercado", sobre: "Escolha o que ver. Clique em um estado para aproximar.", topo: el("div", { class: "escolhas" }, botoes), corpo: area, classe: "espaco",
      fonte: "IBGE, MAPA e sites das redes", falta: mapa.limites }),
    grade(
      painel({
        nome: dados.neutro ? "Cidades pelo índice" : `Cidades sem unidade da ${minha.nome}`, sobre: "Clique na cidade para ver a composição do índice. A faixa mostra a posição com outros pesos.", largura: 12, tom: "expansao", acao: limpar,
        corpo: [nome, el("div", { class: "rolagem" }, el("table", { class: "tabela-cidades" },
          el("thead", {}, el("tr", {}, el("th", {}, "Cidade"), el("th", {}, "Índice e faixa"), el("th", { class: "numero" }, "Clínicas"), el("th", { class: "numero" }, "Renda por pessoa"), el("th", {}, minha.nome ? "Concorrentes encontrados" : "Quem já está lá"))), corpo)), mais],
        fonte: `IBGE (clínicas de ${dados.ano}), MAPA e sites das redes`, unidade: "índice de 0 a 100", falta: EXPLORATORIO,
      })),
  ];
}

function linhaCidade(c, firme) {
  return el("tr", {},
    el("td", {}, el("a", { href: `#cidade?codigo=${c.codigo}` }, el("strong", {}, `${c.posicao}. ${nomeCidade(c)}`)),
      c.mais_proxima && el("span", { class: "nota" }, `A ${num(c.distancia_km)} km da unidade de ${c.mais_proxima}`)),
    el("td", { class: "indice" }, el("div", { class: "indice-valor" }, el("b", {}, c.indice),
      el("span", { class: "trilho" }, el("i", { "data-tom": "expansao", estilo: { width: `${c.indice}%` } }))),
      firme && el("span", { class: "nota" }, faixaDe(firme))),
    el("td", { class: "numero" }, num(c.clinicas), el("span", { class: "nota" }, c.crescimento === null ? "sem base" : `${porcento(c.crescimento)} em 2 anos`)),
    el("td", { class: "numero" }, c.renda_por_pessoa === null ? "Sem dado" : reais(c.renda_por_pessoa)),
    el("td", {}, c.redes_rivais ?? "Nenhuma rede encontrada", outros(c)));
}

function outros(c) {
  const partes = [
    c.independentes > 0 && plural(c.independentes, "veterinária independente", "veterinárias independentes"),
    c.mistas > 0 && plural(c.mistas, "farmácia humana autorizada", "farmácias humanas autorizadas"),
  ].filter(Boolean);
  return partes.length > 0 && el("span", { class: "nota" }, partes.join(" e "));
}

// --- Firmeza do ranking ---------------------------------------------------------------------------

const LEITURAS = { firme: ["Firme no topo", "expansao"], depende: ["Depende dos pesos", "geral"], fora: ["Fora do topo", "neutro"] };
const CURTOS = { clinicas: "Clínicas", renda: "Renda", concorrencia: "Espaço", crescimento: "Cresci\u00admento", distancia: "Distância", densidade: "Por habi\u00adtante" };
const faixaDe = (c) => (c.de === c.ate ? `${c.de}ª` : `${c.de}ª a ${c.ate}ª`);

/** Arredondar não pode transformar "quase sempre" em "sempre", nem "quase nunca" em "nunca". */
function parte(valor) {
  if (valor > 99 && valor < 100) return "mais de 99%";
  if (valor > 0 && valor < 1) return "menos de 1%";
  return `${num(valor)}%`;
}

async function firmeza(dados) {
  const f = await api("expansao/firmeza");
  const [primeira] = f.cidades;
  const topo = f.cidades.slice(0, f.topo);
  const firmes = topo.filter((c) => c.leitura === "firme").length;
  const curta = primeira.leitura === null;
  const disputam = f.cidades.filter((c) => c.leitura === "depende");
  const vistas = f.cidades.slice(0, Math.max(f.topo, ...f.cidades.filter((c) => c.leitura !== "fora").map((c) => c.posicao).filter((p) => p <= 25)));
  const metade = `${num(1 - f.variacao / 100, 1)} e ${num(1 + f.variacao / 100, 1)} vez o valor atual`;
  const ficha = (definicao) => ({ definicao, origem: "Cálculo do Farejo com dados do IBGE, do MAPA e dos sites das redes", periodo: "última coleta" });

  return [
    faixa(
      indicador({ nome: "Primeiro lugar", valor: nomeCidade(primeira), tom: "expansao", href: `#cidade?codigo=${primeira.codigo}`, contexto: `Em 1º lugar em ${parte(primeira.primeiro)} dos sorteios`, ficha: ficha("Em que parte dos sorteios de pesos a cidade continua em primeiro lugar.") }),
      !curta && indicador({ nome: "Firmes no topo", valor: `${firmes} de ${f.topo}`, tom: "expansao", contexto: `Continuam entre as ${f.topo} primeiras com outros pesos`, ficha: ficha(`Das ${f.topo} primeiras cidades, quantas têm a faixa inteira entre as ${f.topo} primeiras.`) }),
      !curta && indicador({ nome: "Disputam o topo", valor: num(disputam.length), tom: "geral", contexto: `Entram ou saem das ${f.topo} primeiras conforme os pesos`, ficha: ficha(`Cidades com parte da faixa dentro das ${f.topo} primeiras e parte fora.`) })),
    curta && faixaAviso(`O ranking tem ${plural(f.cidades.length, "cidade", "cidades")}. Com uma lista tão curta, todas ficam entre as ${f.topo} primeiras, e a firmeza não separa umas das outras.`),
    grade(
      painel({
        nome: "Quanto cada posição muda", largura: 6, tom: "expansao",
        sobre: `Os pesos foram sorteados ${num(f.sorteios)} vezes, cada um entre ${metade}. A faixa cobre ${f.cobertura}% dos sorteios.${curta ? "" : ` A linha tracejada marca o fim das ${f.topo} primeiras.`}`,
        corpo: [
          legenda([...(curta ? [] : Object.values(LEITURAS).map(([nome, cor]) => ({ nome, cor }))), { nome: "Posição atual", cor: "texto", forma: "redonda" }]),
          faixas(vistas.map((c) => ({
            nome: `${c.posicao}. ${nomeCidade(c)}`, de: c.de, ate: c.ate, atual: c.posicao, cor: LEITURAS[c.leitura]?.[1] ?? "expansao",
            texto: faixaDe(c), href: `#cidade?codigo=${c.codigo}`,
            dica: { titulo: nomeCidade(c), linhas: [["Posição atual", `${c.posicao}ª`], ["Com outros pesos", faixaDe(c)], ["Em 1º lugar", parte(c.primeiro)], ["Entre as 5 primeiras", parte(c.entre_5)], [`Entre as ${f.topo} primeiras`, parte(c.entre_10)]],
              nota: c.leitura ? LEITURAS[c.leitura][0] : undefined },
          })), { corte: curta ? null : f.topo })],
        tabela: { colunas: ["Cidade", "Atual", "De", "Até", "Em 1º", "Entre as 5", `Entre as ${f.topo}`], linhas: f.cidades.map((c) => [nomeCidade(c), c.posicao, c.de, c.ate, parte(c.primeiro), parte(c.entre_5), parte(c.entre_10)]) },
        unidade: "posição no ranking", periodo: "última coleta", fonte: "IBGE, MAPA e sites das redes", falta: `${vistas.length < f.cidades.length ? `Mostra ${vistas.length} de ${num(f.cidades.length)} cidades. ` : ""}${SO_PESOS}`,
      }),
      painel({
        nome: "Se um critério for ignorado", largura: 6, tom: "expansao",
        sobre: "A posição de cada cidade sem aquele critério. Quanto mais forte a cor, maior a queda.",
        corpo: matriz({
          linhas: vistas.map((c) => ({ ...c, href: `#cidade?codigo=${c.codigo}` })),
          colunas: Object.keys(f.criterios).map((chave) => ({ chave, nome: CURTOS[chave] })), nomeLinha: "Cidade", tomDe: () => "geral",
          ler: (c, { chave }) => ({ valor: Math.max(0, c.sem[chave] - c.posicao), texto: `${c.sem[chave]}ª`,
            dica: { titulo: nomeCidade(c), linhas: [["Critério ignorado", f.criterios[chave]], ["Posição atual", `${c.posicao}ª`], ["Sem o critério", `${c.sem[chave]}ª`]] } }),
        }),
        unidade: "posição no ranking", periodo: "última coleta", fonte: "IBGE, MAPA e sites das redes", falta: "Ignorar um critério é um teste mais duro que mudar o peso dele.",
      }),
      painel({
        nome: "Como usar", largura: 12, tom: "expansao",
        corpo: el("div", { class: "prosa" },
          el("p", {}, "Uma cidade firme continua no topo com quase qualquer combinação de pesos testada: a posição dela não vem de um detalhe da conta. Uma cidade que depende dos pesos pede uma conversa antes, sobre o que importa mais para a empresa."),
          el("p", {}, "Firme não quer dizer boa para abrir loja. O índice continua sendo um ponto de partida para investigar, com pesos que são hipóteses.")),
      })),
  ];
}

// --- Onde reforçar ----------------------------------------------------------------------------

function cobertura(dados) {
  if (!dados.adensar.length) {
    return [vazio(minha.nome ? `Esta aba compara as cidades em que a ${minha.nome} já tem loja, e o Farejo não conhece essas lojas.`
      : "Esta aba compara as cidades em que a sua empresa já tem loja. Escolha a empresa para ver onde reforçar.",
    linkEscolher(minha.nome ? "Trocar a empresa" : undefined))];
  }
  const tipica = dados.clinicas_por_unidade_tipica;
  const primeiras = dados.adensar.slice(0, 15);
  return [grade(
    painel({
      nome: "Clínicas para cada unidade própria", largura: 5, tom: "expansao", sobre: `A mediana da rede é ${tipica}.`,
      corpo: barras(primeiras.map((c) => ({ nome: nomeCidade(c), nota: plural(c.proprias, "unidade própria", "unidades próprias"), valor: c.clinicas_por_unidade, href: `#cidade?codigo=${c.codigo}`,
        dica: { titulo: nomeCidade(c), linhas: [["Clínicas por unidade", num(c.clinicas_por_unidade)], ["Em relação à mediana", `${num(c.cobertura_relativa, 1)} vezes`], ["Clínicas", num(c.clinicas)], ["Unidades próprias", num(c.proprias)]] } })), { tom: "expansao" }),
      unidade: "clínicas por unidade", periodo: String(dados.ano), fonte: `IBGE e site da ${minha.nome}`,
    }),
    painel({
      nome: `Onde a ${minha.nome} já está e pode caber mais`, sobre: "Muitas clínicas por unidade indicam espaço, não garantem demanda.", largura: 7, tom: "expansao",
      corpo: tabela({
        colunas: ["Cidade", { nome: "Clínicas por unidade", numero: true }, { nome: "Clínicas", numero: true }, { nome: "Unidades próprias", numero: true }, "Concorrentes"],
        linhas: primeiras.map((c) => [el("a", { href: `#cidade?codigo=${c.codigo}` }, el("strong", {}, nomeCidade(c))), num(c.clinicas_por_unidade), num(c.clinicas),
          [num(c.proprias), c.proprias_em_breve > 0 && el("span", { class: "nota" }, `mais ${c.proprias_em_breve} em breve`)],
          [c.redes_rivais ?? "Nenhuma rede encontrada", outros(c)]]),
      }),
      periodo: String(dados.ano), fonte: "IBGE, MAPA e sites das redes", falta: `Mostra 15 de ${dados.adensar.length} cidades com unidade própria e dado do IBGE.`,
    }))];
}

// --- Estados e mercado ----------------------------------------------------------------------------

async function mercado(dados) {
  const evolucao = await api("evolucao");
  const { antes, agora } = evolucao.periodo_clinicas;
  const estados = evolucao.clinicas.filter((e) => e.uf !== "Brasil");
  const brasil = evolucao.clinicas.find((e) => e.uf === "Brasil");
  const regioes = Object.entries(REGIOES).map(([nome, ufs]) => {
    const soma = (campo) => dados.estados.filter((e) => ufs.includes(e.uf)).reduce((s, e) => s + e[campo], 0);
    return { nome, clinicas: soma("clinicas"), proprias: soma("proprias"), rivais: soma("rivais") };
  }).sort((a, b) => b.clinicas - a.clinicas);
  const crescendo = [...dados.novas, ...dados.adensar].filter((c) => c.crescimento_populacao !== null)
    .sort((a, b) => b.crescimento_populacao - a.crescimento_populacao).slice(0, 12);
  return [
    grade(
      painel({
        nome: "Clínicas veterinárias por região", largura: 6, tom: "expansao",
        corpo: barras(regioes.map((r) => ({ nome: r.nome, valor: r.clinicas, nota: dados.neutro ? plural(r.rivais, "loja de rede", "lojas de redes") : `${plural(r.proprias, "unidade", "unidades")} da ${minha.nome}, ${num(r.rivais)} de redes concorrentes` })), { tom: "expansao" }),
        unidade: "clínicas", periodo: String(dados.ano), fonte: "IBGE, Cadastro Central de Empresas", falta: `Soma dos ${num(dados.municipios_com_dado)} municípios em que o IBGE divulga o número.`,
      }),
      painel({
        nome: "Quem já está em cada região", largura: 6, tom: "concorrencia",
        corpo: dados.neutro ? barras(regioes.map((r) => ({ nome: r.nome, valor: r.rivais })), { tom: "concorrencia" })
          : [legenda([{ nome: minha.nome, cor: "expansao" }, { nome: "Redes concorrentes", cor: "concorrencia" }]),
            barras(regioes.map((r) => ({ nome: r.nome, valor: r.proprias + r.rivais, texto: `${r.proprias} e ${r.rivais}`, partes: [{ nome: minha.nome, valor: r.proprias, cor: "expansao" }, { nome: "Redes concorrentes", valor: r.rivais, cor: "concorrencia" }] })))],
        unidade: "lojas abertas", periodo: "última coleta", fonte: "sites das redes", falta: "Só redes com lista pública de lojas.",
      }),
      painel({
        nome: "Crescimento das clínicas por estado", largura: 6, tom: "expansao", sobre: brasil && `No país, de ${num(brasil.antes)} para ${num(brasil.agora)}: ${porcento(brasil.variacao)}.`,
        corpo: barras([...estados].sort((a, b) => b.variacao - a.variacao).map((e) => ({ nome: e.uf, nota: `${num(e.antes)} para ${num(e.agora)}`, valor: Number(e.variacao), texto: porcento(e.variacao),
          dica: { titulo: e.uf, linhas: [[String(antes), num(e.antes)], [String(agora), num(e.agora)], ["Variação", porcento(e.variacao)], ["Municípios comparados", num(e.municipios)]] } })), { tom: "expansao" }),
        unidade: "% de variação", periodo: `${antes} a ${agora}`, fonte: "IBGE, Cadastro Central de Empresas", falta: "Só municípios com dado nos dois anos. Estados pequenos oscilam mais.",
      }),
      painel({
        nome: "População que mais cresce", largura: 6, tom: "expansao", sobre: dados.neutro ? "Entre as cidades do ranking." : `Entre as cidades do ranking e as que já têm unidade da ${minha.nome}.`,
        corpo: [!dados.neutro && legenda([{ nome: `Com unidade da ${minha.nome}`, cor: "expansao" }, { nome: "Sem unidade", cor: "neutro" }]),
          barras(crescendo.map((c) => ({ nome: nomeCidade(c), nota: c.populacao ? `${num(c.populacao)} habitantes` : null, valor: Math.max(0, c.crescimento_populacao), cor: c.posicao && !dados.neutro ? "neutro" : "expansao", texto: `${num(c.crescimento_populacao, 2)}%`, href: `#cidade?codigo=${c.codigo}`,
            dica: { titulo: nomeCidade(c), linhas: [["Crescimento por ano", `${num(c.crescimento_populacao, 2)}%`], ["População", num(c.populacao)]] } })))],
        unidade: "% ao ano", periodo: "taxa média entre os Censos de 2010 e 2022", fonte: "IBGE",
      })),
  ];
}

// --- Método ----------------------------------------------------------------------------------------------

function metodo(dados) {
  return [grade(
    painel({
      nome: `${dados.neutro ? "Cinco" : "Seis"} critérios, 100 pontos`, largura: 6, tom: "expansao",
      corpo: barras(Object.entries(dados.pesos).map(([chave, peso]) => ({ nome: dados.criterios[chave], valor: peso, texto: num(peso, Number.isInteger(peso) ? 0 : 1) })), { tom: "expansao", maximo: Math.max(...Object.values(dados.pesos)) }),
      unidade: "pontos possíveis", fonte: "definição do Farejo", falta: EXPLORATORIO,
    }),
    painel({
      nome: "O que o índice não diz", largura: 6, tom: "expansao",
      corpo: el("div", { class: "prosa" },
        el("p", {}, dados.neutro ? "Entram todas as cidades em que o IBGE divulga clínicas. O porte mínimo e a distância dependem das lojas da empresa escolhida e ficaram de fora; os outros pesos cresceram na mesma proporção."
          : `Só entram cidades com ${dados.minimo_clinicas} clínicas ou mais: é o porte que três em cada quatro cidades da ${minha.nome} alcançam.`),
        el("p", {}, "Não encontrar concorrente não prova que ele não exista. O Farejo lê as redes que publicam lista de lojas e os estabelecimentos registrados no MAPA."),
        el("p", {}, `O índice não avalia ponto, aluguel nem contratos de território.${dados.neutro ? "" : " A distância é em linha reta."}`),
        el("p", {}, `As clínicas são os estabelecimentos de atividades veterinárias do IBGE em ${dados.ano}, divulgados para ${num(dados.municipios_com_dado)} municípios. Cidades fora dessa lista não aparecem.`),
        el("p", {}, linkExterno("https://sidra.ibge.gov.br/tabela/9510", "Ver a tabela 9510 do IBGE"))),
    }))];
}

const peso = (valor) => num(valor, Number.isInteger(valor) ? 0 : 1);

// --- Ficha da cidade ----------------------------------------------------------------------------------------

export async function telaCidade(parametros) {
  const f = await api(`cidades/${Number(parametros.get("codigo"))}`);
  const { cidade: c, ranking: r, analise } = f;
  const ficha = (definicao, origem, periodo) => ({ definicao, origem, periodo });
  const lojas = (propria) => f.lojas.filter((l) => l.propria === propria && l.situacao !== "removida");
  const abertas = lojas(true).filter((l) => l.situacao === "aberta").length;
  const bloco = (nome, itens, tom) => el("div", {}, etiqueta(nome, tom),
    itens.length ? el("ul", {}, itens.map((i) => el("li", {}, i.texto, el("p", { class: "nota" }, `Base: ${i.base}`)))) : el("p", { class: "nota" }, "Nada a registrar."));
  const semLojas = r.neutro && f.empresa;
  return [
    el("a", { class: "voltar", href: "#expansao" }, "Voltar à expansão"),
    titulo(nomeCidade(c), `Região de ${c.regiao_imediata}.${c.mais_proxima ? ` Unidade da ${f.empresa} mais próxima${abertas ? ", fora da cidade" : ""}: ${c.mais_proxima}, a ${num(c.distancia_km)} km em linha reta.` : ""}`,
      el("button", { type: "button", class: "botao botao-secundario", onclick: () => window.print() }, "Imprimir"),
      botaoArquivo("Baixar planilha", `cidades/${c.codigo}/battlecard.xlsx`), botaoArquivo("Baixar PDF", `cidades/${c.codigo}/battlecard.pdf`, true)),
    semLojas && faixaAviso(r.aviso, linkEscolher("Trocar a empresa")),
    f.sinais.length > 0 && el("p", { class: "etiquetas recuo" }, f.sinais.map((s) => etiqueta(s, s.includes("competitiva") ? "concorrencia" : "expansao"))),
    faixa(
      indicador({ nome: "Clínicas veterinárias", tom: "expansao", valor: c.clinicas === null ? "–" : num(c.clinicas), contexto: c.clinicas === null ? "O IBGE não divulga" : c.crescimento === null ? "Sem base para comparar" : `${porcento(c.crescimento)} em dois anos`, ficha: ficha("Estabelecimentos de atividades veterinárias.", "IBGE, Cadastro Central de Empresas", "ano mais recente divulgado") }),
      indicador({ nome: "População", tom: "geral", valor: c.populacao === null ? "–" : num(c.populacao), contexto: c.crescimento_populacao === null ? "Sem taxa" : `${num(c.crescimento_populacao, 2)}% ao ano entre os Censos`, ficha: ficha("Habitantes no município.", "IBGE", "estimativa mais recente") }),
      indicador({ nome: "Renda por pessoa", tom: "financeiro", valor: c.renda_por_pessoa === null ? "–" : reais(c.renda_por_pessoa), contexto: "Por mês, na média das casas", ficha: ficha("Rendimento domiciliar por pessoa.", "IBGE, Censo", "Censo de 2022") }),
      indicador({ nome: "PIB por pessoa", tom: "financeiro", valor: c.pib_por_pessoa === null ? "–" : reais(c.pib_por_pessoa), contexto: "Por ano. Não entra no índice", ficha: ficha("PIB do município dividido pela população.", "IBGE", "ano mais recente divulgado") }),
      indicador({ nome: "Concorrentes diretos", tom: "concorrencia", valor: num(c.concorrentes), contexto: `Encontrados. Mais ${plural(c.mistas, "farmácia humana autorizada", "farmácias humanas autorizadas")}`, ficha: ficha("Lojas de redes, abertas ou em breve, e farmácias só veterinárias. Pode haver outras não encontradas.", "Sites das redes e MAPA", "última coleta") }),
      f.empresa && indicador({ nome: `Lojas da ${f.empresa}`, tom: "expansao", ...(r.neutro ? { valor: "–", contexto: "O Farejo não conhece as lojas" } : { valor: num(c.proprias), contexto: c.proprias_em_breve ? `Mais ${c.proprias_em_breve} em breve` : c.clinicas_por_unidade ? `${num(c.clinicas_por_unidade)} clínicas para cada` : "Nenhuma em breve" }), ficha: ficha("Lojas abertas na lista pública da empresa.", `Site da ${f.empresa}`, "última coleta") })),
    grade(
      c.composicao ? painel({
        nome: `Índice ${c.indice} de 100`, sobre: `${c.posicao}ª de ${num(r.total)} cidades${r.neutro ? "" : ` sem unidade da ${f.empresa}`}. Com outros pesos, ${r.firmeza.de === r.firmeza.ate ? `costuma ficar em ${r.firmeza.de}º` : `costuma ficar entre ${r.firmeza.de}º e ${r.firmeza.ate}º`} lugar.`, acao: el("a", { class: "ligacao", href: "#expansao?aba=firmeza" }, "Ver a firmeza"), largura: 6, tom: "expansao",
        corpo: el("ul", { class: "composicao" }, Object.entries(c.composicao).map(([chave, pontos]) => comDica(el("li", { tabindex: 0 },
          el("span", {}, r.criterios[chave]), el("span", { class: "trilho" }, el("i", { "data-tom": "expansao", estilo: { width: `${(pontos / r.pesos[chave]) * 100}%` } })), el("b", {}, `${num(pontos, 1)} de ${peso(r.pesos[chave])}`)),
        { titulo: r.criterios[chave], linhas: [["Pontos obtidos", num(pontos, 1)], ["Pontos possíveis", peso(r.pesos[chave])]] }))),
        unidade: "pontos", fonte: "IBGE, MAPA e sites das redes", falta: EXPLORATORIO,
      }) : painel({
        nome: "Fora do ranking", largura: 6, tom: "expansao",
        corpo: el("p", {}, c.registros_proprios ? `O MAPA já tem registro da ${f.empresa} nesta cidade.` : r.neutro ? "O IBGE não divulga clínicas veterinárias nesta cidade."
          : c.proprias || c.proprias_em_breve ? `O índice serve para cidades sem unidade da ${f.empresa}. ${c.cobertura_relativa ? `Aqui há ${num(c.clinicas_por_unidade)} clínicas por unidade, ${num(c.cobertura_relativa, 1)} vezes a mediana da rede.` : ""}`
          : `O ranking só inclui cidades com ${r.minimo_clinicas} clínicas ou mais, segundo o IBGE.`),
      }),
      painel({
        nome: "Quem está na cidade", largura: 6, tom: "concorrencia",
        corpo: [
          f.lojas.length > 0 && tabela({ colunas: ["Loja de rede", "Situação", "No site desde"], linhas: f.lojas.map((l) => ({ classe: l.propria ? "minha" : null, celulas: [`${l.rede}: ${l.nome}`, { aberta: "Aberta", anunciada: "Em breve", removida: "Saiu do site" }[l.situacao], `Vista em ${data(l.primeira_vista)}`] })) }),
          f.registros.length > 0 ? el("details", { open: f.registros.length <= 8 }, el("summary", {}, `${plural(f.registros.length, "registro", "registros")} de manipulador no MAPA`),
            tabela({ colunas: ["Estabelecimento", "Tipo", "Cadastro"], linhas: f.registros.map((x) => [[x.nome, el("span", { class: "nota" }, x.registro)], { rede: x.empresa ?? "Rede", veterinaria: "Só veterinária", mista: "Humana e veterinária", industria: "Indústria", nao_identificado: "Não identificado" }[x.tipo], [x.situacao_cadastral ? `CNPJ ${x.situacao_cadastral.replace(/a$/, "o")}` : "Não consultado", x.empresa_aberta_em && el("span", { class: "nota" }, `aberto em ${data(x.empresa_aberta_em)}`)]]) }))
            : el("p", { class: "nota" }, "Nenhum manipulador registrado no MAPA nesta cidade."),
          !f.lojas.length && el("p", { class: "nota" }, "Nenhuma loja das redes com lista pública.")],
        fonte: "sites das redes e MAPA", periodo: "última coleta", falta: "Não encontrar um concorrente não prova que ele não exista.",
      }),
      painel({
        nome: "Leitura da cidade", largura: 12, tom: "expansao", sobre: "Fatos têm fonte. Hipóteses precisam de confirmação.",
        corpo: el("div", { class: "metodo-tres" }, bloco("Fatos", analise.fatos, "financeiro"), bloco("Hipóteses", analise.hipoteses, "geral"), bloco("Para investigar", analise.investigar, "regulatorio")),
      }),
      f.concorrentes.length > 0 && painel({
        nome: f.empresa ? "Concorrentes presentes" : "Empresas presentes", largura: 12, tom: "concorrencia", fonte: "sites das empresas e MAPA",
        corpo: tabela({ colunas: ["Empresa", { nome: "Abertas", numero: true }, { nome: "Em breve", numero: true }, { nome: "Registros", numero: true }, "Formas anunciadas", "Movimentos"],
          linhas: f.concorrentes.map((x) => [el("a", { href: `#empresa?id=${x.id}` }, x.nome), x.abertas, x.anunciadas, x.registros, x.formas.length ? num(x.formas.length) : "Catálogo não lido",
            x.movimentos.length ? x.movimentos.map((m) => el("div", {}, linkExterno(m.url, m.titulo))) : "Nenhum recente"]) }),
      }),
      painel({ nome: "Acontecimentos e vagas", largura: 6, tom: "geral",
        corpo: [listaEventos(f.eventos, "Nenhum acontecimento cita esta cidade."),
          f.vagas.length > 0 && tabela({ colunas: ["Vaga", "Empresa", "Publicada em"], linhas: f.vagas.map((v) => [linkExterno(v.url, v.cargo), v.empresa ?? "Não informada", data(v.publicada_em)]) })] }),
      painel({ nome: "Histórico de alterações", largura: 6, tom: "geral",
        corpo: f.historico.length ? tabela({ colunas: ["Quando", "Item", "Antes", "Depois"], linhas: f.historico.map((h) => [dataHora(h.alterado_em), h.item, h.valor_anterior ?? "vazio", h.valor_novo ?? "vazio"]) })
          : el("p", { class: "nota" }, "Nada mudou desde o início do acompanhamento.") }),
      painel({ nome: "Fontes e limites", largura: 12, tom: "geral",
        corpo: [el("ul", { class: "linhas" }, f.limites.map((l) => el("li", {}, l))),
          el("details", {}, el("summary", {}, `${plural(f.fontes.length, "fonte usada", "fontes usadas")} nesta ficha`),
            el("ul", { class: "linhas" }, f.fontes.map((x) => el("li", { class: "linha-dupla" }, linkExterno(x.url, x.nome), el("span", { class: "nota" }, x.lida_em ? `Lida em ${dataHora(x.lida_em)}` : "Ainda não lida")))))] })),
  ];
}
