// Vitrine: responde às telas com um retrato fixo, em arquivos, no lugar da API. Nada é gravado.

import { guardar, preferencias } from "./base.js";

const FORA = "Isso não faz parte da demonstração. No Farejo instalado, funciona por completo.";

const lidos = new Map();
const simples = (texto) => (texto ?? "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();

function falha(texto) {
  const erro = new Error(texto);
  erro.problemas = [texto];
  return erro;
}

function buscar(nome) {
  if (!lidos.has(nome)) {
    const pedido = fetch(`retrato/${nome}.json`).then((r) => {
      if (!r.ok) throw falha("Não foi possível carregar os dados. Recarregue a página.");
      return r.json();
    }, () => { throw falha("Sem conexão com a internet. Tente de novo."); });
    // Uma falha passageira não pode ficar guardada.
    pedido.catch(() => lidos.delete(nome));
    lidos.set(nome, pedido);
  }
  return lidos.get(nome);
}

async function visaoAtual() {
  const { visoes } = await buscar("indice");
  return visoes.find((v) => v.nome === (preferencias().visao ?? null)) ?? visoes[0];
}

async function ler(chave) {
  const nome = (await visaoAtual()).respostas[chave];
  if (!nome) throw falha(FORA);
  return buscar(nome);
}

// --- Consultas com filtro, que no Farejo instalado são feitas pelo banco -------------------

async function eventos(parametros) {
  const { ordens, filtros, itens } = await ler("eventos");
  const pedido = Object.fromEntries(parametros);
  let ids = ordens[pedido.ordem ?? "recentes"][pedido.tipo ?? "acontecimento"];
  for (const [nome, valores] of Object.entries(filtros)) {
    if (!pedido[nome]) continue;
    const aceitos = new Set(valores[pedido[nome]] ?? []);
    ids = ids.filter((id) => aceitos.has(id));
  }
  // No retrato, ninguém verificou nem enviou nada.
  if ((pedido.validacao ?? "nao_verificado") !== "nao_verificado" || pedido.situacao === "exportados") ids = [];
  if (pedido.busca) {
    const termo = simples(pedido.busca);
    ids = ids.filter((id) => {
      const e = itens[id];
      return simples([e.titulo, e.fonte, e.concorrente, ...(e.temas ?? [])].join(" ")).includes(termo);
    });
  }
  const pular = Number(pedido.pular ?? 0);
  return { total: ids.length, itens: ids.slice(pular, pular + Number(pedido.limite ?? 40)).map((id) => itens[id]) };
}

async function busca(termo) {
  const grupos = Object.entries(await ler("busca")).map(([grupo, lista]) => {
    const achados = lista.filter((i) => simples(i.nome).includes(simples(termo)));
    return { grupo, total: achados.length, itens: achados.slice(0, 6) };
  }).filter((g) => g.total);
  return { termo, total: grupos.reduce((soma, g) => soma + g.total, 0), grupos };
}

const naoAchou = (item) => {
  if (!item) throw falha("Este item não está na demonstração.");
  return item;
};

/** Mesmo contrato de api(), em base.js. */
export async function responder(caminho, corpo) {
  const [rota, consulta] = caminho.split("?");
  if (corpo !== undefined) {
    if (rota !== "minha-empresa") throw falha(FORA);
    guardar({ visao: corpo.empresa ?? null });
    return ler("minha-empresa");
  }
  const parametros = new URLSearchParams(consulta);
  const [, tipo, codigo] = rota.match(/^(eventos|cidades)\/(\d+)$/) ?? [];
  if (tipo === "eventos") return naoAchou((await ler("eventos-fichas"))[codigo]);
  if (tipo === "cidades") return naoAchou((await ler(`cidades-${codigo.slice(0, 2)}`))[codigo]);
  if (rota === "eventos") return eventos(parametros);
  if (rota === "busca") return busca(parametros.get("termo") ?? "");
  if (rota === "historico") {
    const tabela = parametros.get("tabela");
    return (await ler("historico?limite=200")).filter((h) => !tabela || h.tabela === tabela);
  }
  return ler(caminho);
}
