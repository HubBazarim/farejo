// Botões que baixam planilhas e PDFs prontos do servidor.

import { avisar, el } from "./base.js";

/** 'caminho' é um texto ou uma função, para ler os filtros no momento do clique. */
export function botaoArquivo(texto, caminho, principal = false) {
  const botao = el("button", { type: "button", class: `botao${principal ? "" : " botao-secundario"}` }, texto);
  botao.addEventListener("click", async () => {
    botao.disabled = true;
    botao.textContent = "Preparando…";
    try {
      avisar(`${await baixarArquivo(typeof caminho === "function" ? caminho() : caminho)} baixado.`);
    } catch (erro) {
      avisar(erro.message, true);
    } finally {
      botao.disabled = false;
      botao.textContent = texto;
    }
  });
  return botao;
}

async function baixarArquivo(caminho) {
  let resposta;
  try {
    resposta = await fetch(`/api/${caminho}`);
  } catch {
    throw new Error("A aplicação não respondeu. Verifique se o Docker está em execução.");
  }
  if (!resposta.ok) {
    const dados = await resposta.json().catch(() => ({}));
    throw new Error(dados.erros?.join(" ") ?? "Não foi possível gerar o arquivo. Tente de novo.");
  }
  const nome = /filename="([\w.-]+)"/.exec(resposta.headers.get("Content-Disposition"))?.[1] ?? "arquivo";
  const url = URL.createObjectURL(await resposta.blob());
  el("a", { href: url, download: nome }).click();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
  return nome;
}
