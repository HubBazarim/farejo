// Marketing: o que as empresas comunicam nos canais que o Farejo lê.

import { api, data, el, linkExterno, num, plural, reais } from "../base.js";
import { barras } from "../graficos.js";
import { faixa, grade, indicador, listaEventos, painel, tabela, titulo, vazio } from "../componentes.js";

export async function telaMarketing() {
  const [c, eventos, portfolio, concorrentes] = await Promise.all([
    api("comunicacao"), api("eventos?area=marketing&limite=8"), api("portfolio?grupo=produto&limite=2000"), api("concorrentes")]);
  const rivais = c.empresas.filter((e) => !e.propria);
  const comCanal = rivais.filter((e) => e.canais.length);
  const publicaram = rivais.filter((e) => e.publicacoes_em_um_ano);
  const analisadas = concorrentes.filter((x) => x.battlecard);
  const precos = portfolio.itens.filter((p) => p.preco !== null).sort((a, b) => a.preco - b.preco);
  const ficha = (definicao, periodo = "última coleta") => ({ definicao, origem: "Sites e blogs das empresas", periodo });
  return [
    titulo("Marketing", "O que as empresas comunicam nos próprios sites e blogs. Redes sociais não são lidas."),
    faixa(
      indicador({ nome: "Empresas com canal lido", tom: "concorrencia", valor: `${comCanal.length} de ${rivais.length}`, contexto: "Site, blog ou lista de produtos", ficha: ficha("Concorrentes com pelo menos uma página própria lida pelo Farejo.") }),
      indicador({ nome: "Publicaram em um ano", tom: "concorrencia", valor: num(publicaram.length), contexto: publicaram.map((e) => e.nome).join(", ") || "Nenhuma nos canais contados", ficha: ficha("Concorrentes que publicaram nos canais em que é possível contar. Inclui o que o filtro não guardou.", "últimos 12 meses") }),
      indicador({ nome: "Produtos com preço", tom: "financeiro", valor: num(precos.length), contexto: precos.length ? `De ${reais(precos[0].preco, 2)} a ${reais(precos.at(-1).preco, 2)}` : "Nenhum preço publicado", ficha: ficha("Itens de linha própria com preço no site.") }),
      indicador({ nome: "Assuntos de marketing", tom: "geral", valor: num(eventos.total), href: "#eventos?area=marketing", contexto: "Notícias que tocam a área", ficha: { definicao: "Acontecimentos em que a regra do Farejo aponta a área de marketing.", origem: "Todas as fontes de publicações", periodo: "tudo o que está guardado" } })),
    grade(
      painel({
        nome: "Frequência de comunicação", largura: 5, tom: "concorrencia",
        corpo: barras(comCanal.map((e) => ({ nome: e.nome, valor: e.publicacoes_em_um_ano ?? 0, texto: e.publicacoes_em_um_ano === null ? "Não contado" : num(e.publicacoes_em_um_ano), href: `#empresa?id=${e.id}`, nota: e.publicacoes_em_um_ano === null ? "sem lista com datas" : [`última em ${data(e.ultima_publicacao)}`, e.publicacoes_desde && `contadas desde ${data(e.publicacoes_desde)}`].filter(Boolean).join("; "),
          dica: { titulo: e.nome, linhas: [["Publicações", e.publicacoes_em_um_ano === null ? "Não contado" : num(e.publicacoes_em_um_ano), "concorrencia"]] } })), { tom: "concorrencia" }),
        unidade: "publicações", periodo: "últimos 12 meses", fonte: "sites e blogs das empresas", falta: c.limites,
      }),
      painel({ nome: "O que publicaram", largura: 7, tom: "concorrencia", corpo: listaEventos(c.publicacoes.slice(0, 8).map((p) => ({ ...p, fonte: `${p.empresa}, em ${p.fonte}` })), "Nenhuma publicação própria encontrada."), fonte: "sites e blogs das empresas" }),
      painel({ nome: "Notícias que tocam o marketing", largura: 5, tom: "geral", corpo: listaEventos(eventos.itens), fonte: "imprensa do setor",
        acao: el("a", { class: "ligacao", href: "#eventos?area=marketing" }, "Ver todas") }),
      painel({
        nome: "Canais e o que falta", largura: 7, tom: "geral",
        corpo: tabela({ colunas: ["Canal", "Situação", "Motivo"], linhas: [
          ["Sites e blogs das empresas", "Lidos", `${plural(comCanal.reduce((s, e) => s + e.canais.length, 0), "página acompanhada", "páginas acompanhadas")}, respeitando as regras de cada site.`],
          ["YouTube", "Não lido", "Precisa de uma chave de acesso, que não foi configurada."],
          [linkExterno("https://www.facebook.com/ads/library/?country=BR", "Biblioteca de Anúncios da Meta"), "Consulta manual", "A página pode ser consultada por qualquer pessoa. O Farejo não faz leitura automática dela."],
          ["Instagram", "Não lido", "A leitura automática sem autorização foi descartada neste projeto."],
          ["Google Maps", "Não lido", "A leitura automática sem autorização foi descartada neste projeto."],
        ] }),
      }),
      precos.length > 0 && painel({
        nome: "Preços publicados", largura: analisadas.length ? 12 : 5, tom: "financeiro",
        sobre: precos.length > 10 ? `Os 10 mais caros de ${precos.length}.` : null,
        corpo: barras([...precos].reverse().slice(0, 10).map((p) => ({ nome: p.nome, nota: p.empresa, valor: Number(p.preco), texto: reais(p.preco, 2) })), { tom: "financeiro" }),
        tabela: { colunas: ["Produto", "Empresa", { nome: "Preço", numero: true }], linhas: precos.map((p) => [p.nome, p.empresa, reais(p.preco, 2)]) },
        unidade: "reais", periodo: "última coleta", fonte: "sites das empresas", falta: "Vale para linha própria. Fórmulas sob medida não têm preço público.",
      }),
      painel({
        nome: "Posicionamento e mensagens", largura: analisadas.length ? 12 : 7, tom: "concorrencia",
        corpo: analisadas.length ? tabela({ colunas: ["Empresa", "Movimento recente", "Pontos fortes"], linhas: analisadas.map((x) => [el("a", { href: `#empresa?id=${x.id}` }, x.nome), x.battlecard.cartao.movimento_recente, x.battlecard.cartao.pontos_fortes.join("; ")]) })
          : vazio("Entender mensagem e posicionamento exige leitura. Essa parte aparece quando uma análise do Claude Pro tratar de um concorrente.", el("a", { class: "botao botao-secundario", href: "#analises" }, "Abrir as análises")),
      })),
  ];
}
