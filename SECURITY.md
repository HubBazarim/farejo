# Segurança

## Como avisar sobre uma falha

**Não abra uma issue pública.** Ela mostraria a falha a todos antes da correção.

1. No GitHub, abra a aba *Security* deste repositório e clique em *Report a vulnerability*. O aviso é particular.
2. Diga o que acontece, como repetir e que versão você usa (o código do commit).
3. Não envie senhas, o arquivo `.env`, backups nem dados de pessoas.

É um projeto pessoal, sem prazo garantido de resposta. Só a versão mais recente recebe correções.

## Para que uso o Farejo foi feito

**Para um computador, sem login.** Quem abre o endereço vê e altera tudo. Por isso:

- não publique a porta na rede nem na internet;
- não troque `127.0.0.1` por `0.0.0.0` no `docker-compose.yml`;
- antes de hospedar, acrescente login, permissões conferidas no servidor, limite de tentativas e HTTPS.

Outros programas e contêineres **deste computador** alcançam o endereço do Farejo. Outros aparelhos da rede, não.

## O que já protege

- A API aceita conexões só deste computador, e o PostgreSQL não tem porta publicada.
- Pedidos de gravação vindos de outros sites são recusados.
- Outros sites não leem os dados pelo navegador, a menos que estejam em `CORS_ORIGINS`.
- A aplicação entra no banco com um usuário comum: não cria nem apaga tabelas, não apaga eventos e não altera o
  histórico. O administrador só é usado para preparar o banco, testar, fazer backup e restaurar.
- Uma consulta da aplicação ao banco é interrompida depois de 2 minutos.
- O contêiner da aplicação não grava no próprio disco, só em uma pasta temporária, e não tem poderes especiais.
- A ligação com o Claude usa outro usuário, que só lê, em um contêiner sem internet e sem porta.
- A coleta só acessa `http` e `https` na internet, nunca a rede interna.
- Texto de sites nunca vira HTML na tela nem fórmula na planilha, e só endereços da web viram link.
- Números de CPF são ocultados antes de gravar. Nomes que podem ser de pessoas não são gravados nos registros de
  farmácias.
- Senhas ficam só no `.env`, que não é versionado.
- Erros técnicos vão para o log; a tela mostra só mensagens simples.
- A demonstração na internet é um conjunto de arquivos prontos: não tem banco, senha, cadastro nem ligação com este
  computador. O `vitrine/gerar.py` tira dela textos de matérias, nomes de pessoas e o que foi registrado por quem usa.

## Última conferência

Em 24/12/2026, o código passou por quatro ferramentas, dentro do Docker:

| Ferramenta | O que procura | Resultado |
|---|---|---|
| `gitleaks` | Senhas e chaves no código e no histórico do Git | Nada encontrado |
| `pip-audit` | Falhas conhecidas nas bibliotecas de `requirements.txt` | Nada encontrado |
| `bandit` | Trechos de risco no Python de `src` | 44 avisos: 37 de SQL, 6 de XML e 1 de sorteio |
| `semgrep` | Trechos de risco em todo o código, menos os testes | 1 aviso, o mesmo do XML |

Em 27/12/2026, a revisão foi do banco:

- O usuário da aplicação tentou criar, apagar e esvaziar tabelas, apagar eventos, mudar o histórico, ler senhas e
  arquivos do servidor e virar administrador. O banco negou tudo.
- 406 tentativas de injeção de SQL nas consultas da API não causaram erro interno, demora nem vazamento.
- O `pip-audit` foi repetido e não achou nada.
- Faltavam o limite de tempo das consultas e o isolamento do contêiner da aplicação. Os dois foram incluídos.

Os avisos das ferramentas foram conferidos e nenhum é uma falha:

- **SQL:** o texto montado é sempre fixo, escrito no código. O que a pessoa digita vai separado, como parâmetro.
- **XML:** os dois ataques conhecidos são recusados, e `tests/test_ajustes.py` prova isso.
- **Sorteio:** serve para testar a firmeza do ranking, e não para criar senhas.

Ferramentas automáticas não acham tudo. Falhas novas podem aparecer nas bibliotecas depois desta data.
