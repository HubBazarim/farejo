// Minha empresa: a escolha da primeira abertura e a troca em Configurações.

import { TIPOS, avisar, el } from "../base.js";
import { titulo } from "../componentes.js";
import { escolherEmpresa, minha } from "../empresa.js";

const LEITURAS = [["tem_lojas", "Lojas"], ["tem_formas", "Formas farmacêuticas"], ["tem_noticias", "Publicações"]];
const SETOR = "";

/** Lista de empresas com o que é lido de cada uma. 'aoTrocar' roda depois de gravar. */
export function escolhaEmpresa({ botao, aoTrocar }) {
  const atual = minha.definida ? minha.nome ?? SETOR : null;
  const gravar = el("button", { type: "submit", class: "botao", disabled: true }, botao);
  const linha = (valor, nome, nota, leituras) => el("label", { class: "opcao" },
    el("input", { type: "radio", name: "empresa", value: valor, checked: valor === atual }),
    el("span", { class: "opcao-nome" }, el("strong", {}, nome), el("span", { class: "nota" }, nota)),
    leituras);
  const formulario = el("form", { class: "opcoes" },
    el("p", { class: "nota" }, "As colunas mostram o que o Farejo consegue buscar no site de cada empresa. “Sem dados” quer dizer que ele não consegue, e não que a empresa não tenha."),
    el("div", { class: "opcoes-topo", "aria-hidden": "true" }, el("span", {}, "Empresa"), LEITURAS.map(([, nome]) => el("span", {}, nome))),
    minha.opcoes.map((o) => linha(o.nome, o.nome, TIPOS[o.tipo],
      LEITURAS.map(([chave, nome]) => el("span", { class: `leitura${o[chave] ? " lida" : ""}`, "data-nome": nome, "aria-label": `${nome}: ${o[chave] ? "disponível" : "sem dados"}` }, o[chave] ? "Disponível" : "Sem dados")))),
    linha(SETOR, "Nenhuma, quero ver o setor inteiro", "O ranking de cidades não desconta lojas próprias", null),
    el("p", { class: "nota" }, "Sem a lista de lojas, o ranking de cidades fica incompleto. Sem as formas, não há comparação de portfólio."),
    el("details", {}, el("summary", {}, "Minha empresa não está na lista"),
      el("div", { class: "prosa" },
        el("p", {}, "Uma empresa nova entra pelo arquivo config/catalogo.json, com o blog ou o mapa do site dela."),
        el("p", {}, "A lista de lojas e as formas farmacêuticas pedem mais: alguém precisa programar um leitor para aquele site. Enquanto isso, escolha ver o setor inteiro."))),
    el("div", { class: "acoes" }, gravar));
  formulario.addEventListener("change", () => { gravar.disabled = new FormData(formulario).get("empresa") === atual; });
  formulario.addEventListener("submit", async (evento) => {
    evento.preventDefault();
    const escolhida = new FormData(formulario).get("empresa");
    gravar.disabled = true;
    gravar.textContent = "Refazendo as notas…";
    try {
      await escolherEmpresa(escolhida === SETOR ? null : escolhida);
      avisar(minha.nome ? `Agora o Farejo mostra o mercado do ponto de vista da ${minha.nome}.` : "Agora o Farejo mostra o setor inteiro.");
      aoTrocar();
    } catch (erro) {
      avisar(erro.message, true);
      gravar.disabled = false;
      gravar.textContent = botao;
    }
  });
  return formulario;
}

/** Primeira abertura: nada mais aparece até a pessoa dizer de que lado olha. */
export function telaPrimeiraVez(aoTrocar) {
  return [el("div", { class: "primeira-vez" },
    titulo("Qual é a sua empresa?", "O Farejo mostra o mercado do ponto de vista dela: as outras viram concorrentes, e o ranking de cidades desconta onde ela já está. Você pode trocar depois, em Configurações."),
    escolhaEmpresa({ botao: "Começar", aoTrocar }))];
}
