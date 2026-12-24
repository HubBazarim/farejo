// Seleção de eventos e exportação do lote Markdown para o Claude Pro.

import { MAXIMO_LOTE, api, avisar, el, plural, recarregar } from "./base.js";

export const selecionados = new Set();
export const lote = { ultimo: null };

const barra = document.getElementById("barra-lote");
const texto = document.getElementById("barra-lote-texto");
const botao = document.getElementById("exportar");

export function atualizarBarra() {
  const total = selecionados.size;
  barra.hidden = total === 0 || !location.hash.startsWith("#eventos");
  texto.textContent = total > MAXIMO_LOTE
    ? `${total} selecionados. O limite por lote é ${MAXIMO_LOTE}.`
    : plural(total, "evento selecionado", "eventos selecionados");
  botao.disabled = total > MAXIMO_LOTE;
}

export async function exportar(evento, automatico = false) {
  const origem = evento.currentTarget;
  origem.disabled = true;
  try {
    const dados = await api("exportacoes", automatico ? { automatico } : { eventos: [...selecionados] });
    lote.ultimo = { ...dados, nome: `lote-${new Date().toLocaleDateString("sv-SE")}.md` };
    selecionados.clear();
    baixar();
    avisar(`Lote com ${plural(dados.total, "evento", "eventos")} baixado.`);
    if (location.hash === "#analises") recarregar();
    else location.hash = "analises";
  } catch (erro) {
    avisar(erro.message, true);
  } finally {
    origem.disabled = false;
    atualizarBarra();
  }
}

export function baixar() {
  const url = URL.createObjectURL(new Blob([lote.ultimo.markdown], { type: "text/markdown" }));
  el("a", { href: url, download: lote.ultimo.nome }).click();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}

export async function baixarAnterior({ id, criado_em: criado }) {
  try {
    lote.ultimo = {
      ...await api(`exportacoes/${id}`),
      nome: `lote-${new Date(criado).toLocaleDateString("sv-SE")}-${id}.md`,
    };
    baixar();
  } catch (erro) {
    avisar(erro.message, true);
  }
}

export async function copiar() {
  try {
    await navigator.clipboard.writeText(lote.ultimo.markdown);
    avisar("Texto copiado.");
  } catch {
    avisar("O navegador bloqueou a cópia. Use o arquivo baixado.", true);
  }
}

botao.addEventListener("click", exportar);
document.getElementById("exportar-semana").addEventListener("click", (e) => exportar(e, true));
document.getElementById("limpar-selecao").addEventListener("click", () => {
  selecionados.clear();
  recarregar();
});
