// Fontes e Configurações: de onde vêm os dados, se estão bons e como mudar.

import {
  AREAS, CATEGORIAS, GRUPOS, PAISES, TIPOS, api, avisar, data, dataHora, diaMes, el, guardar, linkExterno, num, periodo, plural,
  preferencias, recarregar,
} from "../base.js";
import { barras, colunas, legenda } from "../graficos.js";
import { etiquetaCategoria, faixa, grade, indicador, painel, seletor, tabela, titulo, vazio } from "../componentes.js";
import { escolhaEmpresa } from "./empresa.js";

const contado = (n) => (n === null ? "" : num(n));
const ESTADOS = { sucesso: "Funcionando", falha: "Não respondeu", em_andamento: "Coletando", parcial: "Leitura incompleta" };

const SENTIDOS = {
  alta: "em alta", queda: "em queda", estavel: "estável", poucos_dados: "Poucos dados para comparar",
  sem_base: "Sem período anterior para comparar",
};

/** Mede o que o Farejo guardou, e não o mercado: por isso fica aqui, e não na tela inicial. */
function publicacoes(p, dias) {
  const i = p.indicadores;
  const { comparacao } = i.novos;
  return [
    el("div", { class: "secao-topo" }, el("h2", {}, "O que foi publicado e guardado"),
      seletor("Período", [[7, "Últimos 7 dias"], [30, "Últimos 30 dias"], [90, "Últimos 90 dias"]], dias, (valor) => {
        guardar({ dias: Number(valor) });
        location.hash = `fontes?dias=${valor}`;
      })),
    faixa(
      indicador({ nome: "Novos acontecimentos", valor: num(i.novos.valor), href: `#eventos?dias=${dias}`, tom: "geral", ficha: i.novos,
        contexto: ["alta", "queda", "estavel"].includes(comparacao.sentido)
          ? `Nas fontes comparáveis, ${SENTIDOS[comparacao.sentido]}: ${comparacao.atual}, antes ${comparacao.anterior}` : SENTIDOS[comparacao.sentido] }),
      indicador({ nome: "Relevantes", valor: num(i.relevantes.valor), href: `#eventos?dias=${dias}&relevancia=4`, tom: "geral", ficha: i.relevantes, contexto: "Nota 4 ou 5 no período" }),
      indicador({ nome: "Regulatórias", valor: num(i.regulatorio.valor), href: "#regulatorio", tom: "regulatorio", ficha: i.regulatorio, contexto: "Documentos e avisos no período" }),
      indicador({ nome: "Estudos", valor: num(i.estudos.valor), href: "#portfolio?aba=pesquisa", tom: "inovacao", ficha: i.estudos, contexto: `No período. ${i.estudos.em_um_ano} guardados` }),
      indicador({ nome: "Do exterior", valor: num(i.exterior.valor), href: "#portfolio?aba=exterior", tom: "inovacao", ficha: i.exterior, contexto: "De fontes de fora do Brasil" }),
      indicador({ nome: "Total guardado", valor: num(i.eventos.valor), href: "#eventos", tom: "geral", ficha: i.eventos, contexto: `Acontecimentos ${i.eventos.periodo}` })),
  ];
}

function quadroSemanas(semanas, hoje) {
  const series = GRUPOS.map((g) => ({
    nome: g.nome, cor: g.cor,
    valores: semanas.map((s) => g.categorias.reduce((soma, c) => soma + (s.categorias[c] ?? 0), 0)),
  })).filter((s) => s.valores.some(Boolean));
  const total = semanas.at(-1).fontes;
  return painel({
    nome: "Publicações por semana", sobre: "Conte as fontes lidas antes de comparar semanas: mais fontes trazem mais publicações.", largura: 7, tom: "geral",
    corpo: series.length ? [
      legenda(series),
      colunas({
        rotulos: semanas.map((s) => diaMes(s.semana)), titulos: semanas.map((s) => `Semana de ${periodo(s.semana, s.fim)}`), series,
        base: { nome: `Fontes lidas, de ${total}`, valores: semanas.map((s) => s.fontes_lidas) },
        descricao: `Publicações por semana e assunto, nas últimas ${semanas.length} semanas`,
      }),
      el("p", { class: "nota" }, `A linha de baixo mostra quantas das ${total} fontes de publicações já eram lidas em cada semana.`),
    ] : vazio("Ainda não há publicações com data nas últimas semanas."),
    unidade: "publicações", periodo: periodo(semanas[0].semana, hoje), fonte: "todas as fontes de publicações",
    falta: "A semana atual ainda não terminou.",
    tabela: { colunas: ["Semana", ...series.map((s) => ({ nome: s.nome, numero: true })), { nome: "Fontes lidas", numero: true }],
      linhas: semanas.map((s, k) => [periodo(s.semana, s.fim), ...series.map((x) => x.valores[k]), s.fontes_lidas]) },
  });
}

export async function telaFontes(parametros) {
  const pedido = Number(parametros.get("dias") ?? preferencias().dias);
  const dias = [7, 30, 90].includes(pedido) ? pedido : 30;
  const [fontes, q, p] = await Promise.all([api("fontes"), api("qualidade"), api(`painel?dias=${dias}`)]);
  const topo = titulo("Fontes", "De onde vêm os dados, como foi a última leitura, o que entrou e o que ainda não é confiável.");
  if (!fontes.length) return [topo, vazio("As fontes aparecem após a primeira coleta. Use “Coletar agora”.")];
  const marcada = Number(parametros.get("fonte"));
  const falhas = fontes.filter((f) => ["falha", "parcial"].includes(f.status));
  const paradas = fontes.filter((f) => f.parada);
  const ficha = (definicao, periodo = "última coleta") => ({ definicao, origem: "Registro de execuções do Farejo", periodo });
  const porCategoria = Object.entries(CATEGORIAS).map(([k, c]) => ({ nome: c.nome, cor: c.cor, valor: fontes.filter((f) => f.categoria === k).length })).filter((x) => x.valor);
  const parte = (n, total) => `${num((n / Math.max(total, 1)) * 100)}% de ${num(total)}`;
  const verificados = (situacao, nome) => el("a", { href: `#eventos?validacao=${situacao}` }, nome);
  return [topo,
    faixa(
      indicador({ nome: "Funcionando", tom: "financeiro", valor: `${fontes.filter((f) => f.status === "sucesso").length} de ${fontes.length}`, contexto: "Responderam por completo", ficha: ficha("Fontes lidas sem erro na última coleta.") }),
      indicador({ nome: "Com problema", tom: "alerta", valor: num(falhas.length), contexto: falhas.map((f) => f.nome).join(", ") || "Nenhuma", ficha: ficha("Fontes que falharam ou foram lidas em parte.") }),
      indicador({ nome: "Sem publicar", tom: "geral", valor: num(paradas.length), contexto: paradas.map((f) => f.nome).join(", ") || "Nenhuma há mais de 180 dias", ficha: ficha("Blogs e notícias sem publicação nova há mais de 180 dias. A fonte responde, mas está parada.") }),
      indicador({ nome: "Leituras com sucesso", tom: "geral", valor: `${num((q.leituras_com_sucesso / Math.max(q.leituras, 1)) * 100, 1)}%`, contexto: `${num(q.leituras_com_sucesso)} de ${num(q.leituras)}`, ficha: ficha("Parte das leituras que terminou bem.", q.leituras_desde ? `desde ${dataHora(q.leituras_desde)}` : "sem coleta") })),
    publicacoes(p, dias),
    grade(
      quadroSemanas(p.semanas, p.fim),
      painel({ nome: "Fontes por assunto", largura: 5, tom: "geral", corpo: barras(porCategoria), unidade: "fontes ativas" }),
      painel({
        nome: "Qualidade do que está guardado", sobre: "O que ainda pede cuidado na hora de usar.", largura: 12, tom: "geral",
        corpo: tabela({ colunas: ["Situação", { nome: "Quantidade", numero: true }, { nome: "Parte", numero: true }, "O que quer dizer"], linhas: [
          [verificados("nao_verificado", "Acontecimentos não verificados"), num(q.nao_verificados), parte(q.nao_verificados, q.eventos), "Ninguém conferiu além da fonte original"],
          [verificados("confirmado", "Confirmados"), num(q.confirmados), parte(q.confirmados, q.eventos), "Alguém achou a mesma informação em outra fonte"],
          [verificados("divergente", "Fontes que divergem"), num(q.divergentes), parte(q.divergentes, q.eventos), "Alguém achou outra fonte dizendo algo diferente"],
          [verificados("descartado", "Descartados"), num(q.descartados), parte(q.descartados, q.eventos), "Guardados, mas fora dos números e alertas"],
          ["Acontecimentos repetidos", num(q.repetidos), parte(q.repetidos, q.eventos), "O site publicou o mesmo texto em dois endereços"],
          ["Sem data de publicação", num(q.sem_data), parte(q.sem_data, q.eventos), "A fonte não informa; vale a data da coleta"],
          ["Documentos sem situação", num(q.documentos_sem_situacao), "", "O texto não diz se vale"],
          ["Normas sem situação", num(q.normas_sem_situacao), "", "Citadas, mas sem prova de que valem"],
          ["Registros do MAPA cancelados", num(q.registros_cancelados), parte(q.registros_cancelados, q.registros_mapa), "Continuam guardados; as contas usam só os ativos"],
          ["Registros ativos com CNPJ irregular", num(q.registros_sem_cnpj_regular), parte(q.registros_sem_cnpj_regular, q.registros_mapa - q.registros_cancelados), "Valem no MAPA, mas o CNPJ está baixado, inapto ou suspenso; ficam fora do ranking"],
          ["Cidades sem número de clínicas", num(q.cidades_sem_clinicas), parte(q.cidades_sem_clinicas, q.cidades), "O IBGE não divulga; ficam fora do ranking"]] }),
        falta: q.repetidos ? "Cópias idênticas agora são recusadas na entrada. As que já estavam guardadas foram mantidas, para preservar o histórico." : "Cópias idênticas são recusadas na entrada.",
      }),
      painel({
        nome: "Todas as fontes", largura: 12, tom: "geral",
        corpo: tabela({
          colunas: ["Fonte", "Assunto", "Última leitura", { nome: "Com sucesso", numero: true }, { nome: "Lidos", numero: true }, { nome: "Novos", numero: true }, { nome: "Já guardados", numero: true }, { nome: "Descartados", numero: true }, { nome: "Total guardado", numero: true }],
          linhas: [...fontes].sort((a, b) => (b.id === marcada) - (a.id === marcada) || (a.status === "sucesso") - (b.status === "sucesso")).map((f) => ({ classe: f.id === marcada ? "marcada" : null, celulas: [
            [linkExterno(f.url, f.nome), f.parada && el("span", { class: "nota falta" }, `Sem publicar desde ${data(f.ultima_publicacao)}`)], [etiquetaCategoria(f.categoria), f.pais !== "BR" && el("span", { class: "nota" }, PAISES[f.pais] ?? f.pais)],
            [el("span", { class: `estado estado-${f.status}` }, ESTADOS[f.status] ?? "Ainda não lida"), el("span", { class: "nota" }, f.mensagem_erro ?? (f.iniciada_em ? dataHora(f.iniciada_em) : ""))],
            `${f.leituras_com_sucesso} de ${f.leituras}`, contado(f.itens_lidos), num(f.itens_novos ?? 0), contado(f.itens_repetidos), contado(f.itens_descartados), f.eventos ? el("a", { href: `#eventos?fonte=${f.id}` }, num(f.eventos)) : "0"] })),
        }),
        falta: "Lidos, novos, já guardados e descartados são da última leitura. Descartados são os que o filtro de assunto ou de data deixou de fora. Em branco: a fonte traz tabelas, só devolve resultados de busca ou ainda não foi lida com essa contagem. Zero novo não quer dizer que nada aconteceu: a fonte foi lida e não trouxe nada inédito sobre o setor.",
      })),
  ];
}

const RESULTADOS = { sucesso: "Concluída", parcial: "Com falhas em parte", falha: "Falhou", em_andamento: "Em andamento" };
const quando = (iso, vazio, atrasado) => (iso ? [dataHora(iso), atrasado && el("span", { class: "nota falta" }, "Atrasado")] : vazio);

export async function telaConfiguracoes() {
  const [c, op, fontes, banco] = await Promise.all([api("catalogo"), api("operacao"), api("fontes"),
    fetch("/health/db").then((r) => r.json()).catch(() => ({ status: "erro", mensagem: "Sem resposta." }))]);
  const p = preferencias();
  const pesos = { 2: "Central", 1: "Relacionado", 0: "Só informativo" };
  return [
    titulo("Configurações", "A sua empresa, as preferências deste navegador e o que está definido para as coletas."),
    grade(
      painel({
        nome: "Minha empresa", sobre: "De que lado o Farejo olha o mercado. Trocar não apaga nada: as análises antigas continuam com a empresa da época.", largura: 12, tom: "expansao",
        corpo: escolhaEmpresa({ botao: "Trocar a empresa", aoTrocar: () => { window.dispatchEvent(new Event("empresa-trocada")); recarregar(); } }),
      }),
      painel({
        nome: "Preferências", sobre: "Valem só neste navegador.", largura: 5, tom: "geral",
        corpo: [seletor("Período padrão das publicações", [[7, "Últimos 7 dias"], [30, "Últimos 30 dias"], [90, "Últimos 90 dias"]], p.dias ?? 30, (v) => { guardar({ dias: Number(v) }); avisar("Preferência guardada."); }),
          el("button", { type: "button", class: "botao botao-secundario", onclick: () => { guardar({ alertas_vistos: [] }); window.dispatchEvent(new Event("alertas-lidos")); avisar("Todos os alertas voltaram a aparecer como não lidos."); } }, "Marcar alertas como não lidos")],
      }),
      painel({
        nome: "Estado do sistema", largura: 7, tom: "geral",
        corpo: tabela({ colunas: ["Item", "Situação"], linhas: [
          ["Banco de dados", banco.status === "ok" ? `Funcionando, com ${banco.tabelas.length} tabelas` : banco.mensagem],
          ["Fontes ativas", num(fontes.length)], ["Última coleta", quando(op.coleta, "Nenhuma", op.avisos.some((a) => a.tipo === "coleta"))],
          ["Última coleta automática", quando(op.coleta_agendada, "Nenhuma até agora. Para agendar: .\\farejo agendar")],
          ["Último backup", quando(op.backup, "Nenhum registrado. Para fazer: .\\farejo backup", op.avisos.some((a) => a.tipo === "backup"))], ["Idade máxima das publicações guardadas", plural(c.idade_maxima_dias, "dia", "dias")],
          ["Análise por IA", "Manual, no Claude Pro. Nenhuma chave de acesso é usada"]] }),
        acao: el("button", { type: "button", class: "ligacao", onclick: recarregar }, "Atualizar"),
      }),
      painel({
        nome: "Últimas execuções", sobre: "Coletas e backups, do mais recente para o mais antigo.", largura: 12, tom: "geral",
        corpo: tabela({
          colunas: ["Quando", "O quê", "Como", "Resultado", { nome: "Fontes lidas", numero: true }, { nome: "Novos", numero: true }, { nome: "Repetidos", numero: true }, { nome: "Duração", numero: true }, "Detalhe"],
          linhas: op.rodadas.map((r) => [dataHora(r.iniciada_em), r.tipo === "coleta" ? "Coleta" : "Backup", r.origem === "agendada" ? "Automática" : "Manual",
            el("span", { class: `estado estado-${r.status}` }, RESULTADOS[r.status]), r.fontes === null ? "" : `${r.fontes - r.falhas} de ${r.fontes}`, r.novos === null ? "" : num(r.novos), r.repetidos === null ? "" : num(r.repetidos),
            r.segundos === null || r.tipo === "backup" ? "" : r.segundos < 60 ? `${r.segundos} s` : `${Math.floor(r.segundos / 60)} min ${r.segundos % 60} s`, r.detalhe ?? ""]),
          vazia: "O registro começa na próxima coleta ou backup.",
        }),
        falta: `O aviso de atraso aparece quando passam mais de ${op.prazo_em_dias} dias. O Farejo não enxerga o Agendador do Windows: só mostra o que já rodou.`,
      }),
      painel({
        nome: "Empresas acompanhadas", largura: 5, tom: "concorrencia", corpo: tabela({ colunas: ["Empresa", "Tipo", "Reconhecida por"], linhas: c.concorrentes.map((e) => [e.nome, TIPOS[e.tipo], e.termos.join(", ")]) }), fonte: "config/catalogo.json",
      }),
      painel({
        nome: "Temas e pesos", sobre: "Definem a nota de relevância e as áreas de cada acontecimento.", largura: 7, tom: "inovacao",
        corpo: tabela({ colunas: ["Tema", "Área", "Peso", "Palavras que o identificam"], linhas: c.temas.map((t) => [t.nome, AREAS[t.area], pesos[t.peso], el("span", { class: "nota" }, t.termos.slice(0, 8).join(", "), t.termos.length > 8 && ` e mais ${t.termos.length - 8}`)]) }),
        fonte: "config/catalogo.json", falta: "Para mudar empresas, fontes ou temas, edite esse arquivo e faça uma nova coleta.",
      })),
  ];
}
