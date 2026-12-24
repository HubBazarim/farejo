// Onde cada informação mora: o menu, as abas e os atalhos por pergunta saem daqui.

/** Grupos do menu: [nome do grupo, [chave, nome, assunto, desenho do ícone]]. */
export const MENU = [
  [null, [
    ["visao", "Visão geral", "geral", "M3 3h7v8H3zM14 3h7v5h-7zM14 12h7v9h-7zM3 15h7v6H3z"],
    ["oportunidades", "Oportunidades", "geral", "M6 21V4M6 4h12l-3 4 3 4H6"],
  ]],
  ["Mercado", [
    ["expansao", "Expansão", "expansao", "M12 21s7-6.2 7-11.500A7 7 0 0 0 5 9.500C5 14.8 12 21 12 21zM12 12a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5z"],
    ["concorrencia", "Concorrentes", "concorrencia", "M4 21V9l5-4 5 4v12M14 21V12h6v9M2 21h20M8 12h2M8 16h2"],
    ["portfolio", "Produtos e pesquisa", "inovacao", "M9 3h6M10 3v6l-6 10a1.5 1.5 0 0 0 1.3 2h13.400a1.5 1.5 0 0 0 1.3-2L14 9V3M7 15h10"],
    ["marketing", "Marketing", "concorrencia", "M4 10v4h3l9 5V5l-9 5zM19 9a4 4 0 0 1 0 6M8 14l1.5 6"],
    ["regulatorio", "Regulatório", "regulatorio", "M12 3v18M7 21h10M5 7h14M5 7l-3 7h6zM19 7l-3 7h6z"],
  ]],
  ["Acompanhar", [
    ["eventos", "Notícias e alertas", "geral", "M4 5h13v14H6a2 2 0 0 1-2-2zM17 9h3v8a2 2 0 0 1-2 2M7 9h7M7 12.500h7M7 16h4"],
    ["analises", "Análises", "geral", "M4 20V4M4 20h16M7 15l4-5 3 3 5-7"],
    ["relatorios", "Relatórios", "geral", "M6 3h9l4 4v14H6zM14 3v5h5M9 13h7M9 17h7"],
  ]],
  ["Sistema", [
    ["fontes", "Fontes", "geral", "M4 6c0-1.7 3.6-3 8-3s8 1.3 8 3-3.6 3-8 3-8-1.3-8-3zM4 6v12c0 1.7 3.6 3 8 3s8-1.3 8-3V6M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3"],
    ["configuracoes", "Configurações", "geral", "M4 7h9M17 7h3M4 17h3M11 17h9M15 4.500v5M9 14.500v5"],
  ]],
];

/** Aparecem ao clicar na busca, antes de digitar. */
export const PERGUNTAS_FREQUENTES = [
  ["Onde abrir a próxima loja?", "Mapa e ranking de cidades", "#expansao"],
  ["Onde a rede pode crescer mais?", "Clínicas para cada unidade", "#expansao?aba=cobertura"],
  ["Quem lidera em lojas?", "Panorama das redes", "#concorrencia"],
  ["Como duas redes se comparam?", "Comparação lado a lado", "#concorrencia?aba=comparar"],
  ["O que os concorrentes vendem?", "Formas farmacêuticas de cada rede", "#portfolio"],
  ["Quanto eles cobram?", "Preços publicados nos sites", "#marketing"],
  ["Que regra pode mudar?", "Consultas, propostas e prazos", "#regulatorio"],
  ["O que pede atenção agora?", "Alertas e prazos", "#eventos?aba=alertas"],
  ["O que mudou desde a última coleta?", "Histórico de mudanças", "#relatorios?aba=historico"],
  ["Onde baixo as planilhas?", "Todas, prontas para o Google Planilhas", "#relatorios?aba=planilhas"],
];

// Tela, onde fica, endereço e palavras que alguém digitaria para chegar nela.
const TELAS = [
  ["Visão geral", "Início", "#visao", "mercado hoje painel resumo"],
  ["Oportunidades", "Início", "#oportunidades", "decisao sinais acao testar descartar"],
  ["Mapa e ranking de cidades", "Expansão", "#expansao", "onde abrir loja cidade indice franquia"],
  ["Firmeza do ranking", "Expansão", "#expansao?aba=firmeza", "pesos sorteio sensibilidade"],
  ["Onde reforçar", "Expansão", "#expansao?aba=cobertura", "cobertura unidade clinicas adensar"],
  ["Estados e mercado", "Expansão", "#expansao?aba=mercado", "clinicas por estado regiao populacao crescimento"],
  ["Como o índice é calculado", "Expansão", "#expansao?aba=metodo", "metodo metodologia pesos criterios"],
  ["Panorama das redes", "Concorrentes", "#concorrencia", "lojas abertas em breve lideranca participacao inteligencia competitiva"],
  ["Comparar empresas", "Concorrentes", "#concorrencia?aba=comparar", "comparacao lado a lado"],
  ["Mudanças nas páginas", "Concorrentes", "#concorrencia?aba=paginas", "site antes depois"],
  ["Fichas das empresas", "Concorrentes", "#concorrencia?aba=empresas", "battlecard franquia taxa investimento"],
  ["Vagas", "Concorrentes", "#concorrencia?aba=vagas", "emprego contratacao"],
  ["Formas farmacêuticas", "Produtos e pesquisa", "#portfolio", "portfolio inovacao spray pasta capsula catalogo"],
  ["Pesquisa e temas", "Produtos e pesquisa", "#portfolio?aba=pesquisa", "estudos pubmed formulas"],
  ["Marcas e patentes", "Produtos e pesquisa", "#portfolio?aba=inpi", "inpi registro propriedade"],
  ["Exterior", "Produtos e pesquisa", "#portfolio?aba=exterior", "estados unidos wedgewood mixlab fda falta"],
  ["Marketing", "Mercado", "#marketing", "precos comunicacao blog publicacoes"],
  ["Regulatório", "Mercado", "#regulatorio", "mapa fda norma consulta publica prazo lei"],
  ["Notícias", "Notícias e alertas", "#eventos", "eventos acontecimentos imprensa"],
  ["Alertas", "Notícias e alertas", "#eventos?aba=alertas", "urgente critico prazo"],
  ["Análise no Claude Pro", "Análises", "#analises", "lote importar exportar ia"],
  ["Tendências", "Análises", "#analises?aba=tendencias", "temas em alta"],
  ["Economia e setor", "Análises", "#analises?aba=economia", "dolar juros inflacao sindan cambio"],
  ["Briefings", "Relatórios", "#relatorios", "reuniao resumo"],
  ["Comparar briefings", "Relatórios", "#relatorios?aba=comparar", "antes depois"],
  ["Planilhas", "Relatórios", "#relatorios?aba=planilhas", "excel baixar google"],
  ["Lotes exportados", "Relatórios", "#relatorios?aba=lotes", "arquivos enviados"],
  ["Histórico de mudanças", "Relatórios", "#relatorios?aba=historico", "o que mudou"],
  ["Fontes", "Sistema", "#fontes", "origem coleta leitura falha"],
  ["Configurações", "Sistema", "#configuracoes", "empresa preferencias backup"],
];

const simples = (texto) => texto.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();

/** Telas em que cada palavra digitada começa alguma palavra do nome, do lugar ou dos sinônimos. */
export function telasPara(termo, maximo = 4) {
  const pedacos = simples(termo).split(/\s+/).filter(Boolean);
  if (!pedacos.length) return [];
  const achadas = TELAS.map((t) => {
    const nome = simples(t[0]).split(/\s+/);
    const resto = simples(`${t[1]} ${t[3]}`).split(/\s+/);
    if (!pedacos.every((p) => [...nome, ...resto].some((palavra) => palavra.startsWith(p)))) return null;
    return [pedacos.filter((p) => nome.some((palavra) => palavra.startsWith(p))).length, t];
  }).filter(Boolean);
  return achadas.sort((a, b) => b[0] - a[0]).slice(0, maximo).map(([, [nome, lugar, href]]) => ({ nome, lugar, href }));
}
