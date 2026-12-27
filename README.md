# Farejo

O Farejo acompanha o mercado brasileiro de **farmácias de manipulação veterinária** com dados públicos. Ele junta sites
das redes, órgãos oficiais e publicações científicas e responde, em português simples: onde expandir, o que os
concorrentes estão fazendo, que fórmulas surgem e que regras e custos mudam.

**[Veja a demonstração](https://farejo-vitrine.vercel.app)**, com dados de 24/12/2026. Ela só serve para consulta e não se atualiza sozinha. Use em
um computador.

![Tela inicial do Farejo, com a visão do setor inteiro](docs/imagens/visao-geral.jpg)

- **Você escolhe a sua empresa**, e as outras viram concorrentes. Também dá para ver o setor inteiro.
- **Cada número tem fonte, data e limite.** Se uma fonte falhar, a tela diz que falhou.
- **Os cálculos são regras escritas, sem IA.** A análise com o Claude é opcional.
- **Roda no seu computador**, sem API paga.

> **Só para uso local.** O Farejo não tem login: quem abre o endereço vê e altera tudo. Não o coloque na rede nem na
> internet. Veja [SECURITY.md](SECURITY.md).

O Farejo é um projeto independente. Não é produto de nenhuma das empresas que acompanha nem tem ligação com elas. As
marcas citadas pertencem aos seus donos.

## Instalação

Você precisa de:

- Windows 11 com WSL 2 e internet para a coleta;
- [Docker Desktop](https://www.docker.com/products/docker-desktop/) usando o WSL 2 (*Settings > General > Use the WSL 2 based engine*).

Python e PostgreSQL rodam dentro do Docker; não é preciso instalá-los.

1. Baixe o projeto (*Code > Download ZIP*, ou `git clone`). Abra o Docker Desktop e, no PowerShell, entre na pasta.

2. Crie o arquivo de configuração:

   ```powershell
   Copy-Item .env.example .env
   ```

3. Abra o `.env` e preencha `POSTGRES_PASSWORD` e `APP_DB_PASSWORD` com duas senhas longas e diferentes, só com letras e
   números. A primeira é do administrador do banco; a segunda, do usuário comum da aplicação.

4. Inicie. A primeira vez baixa o PostgreSQL e o Python e demora mais:

   ```powershell
   docker compose up -d --build --wait
   ```

5. Abra <http://127.0.0.1:8010>, escolha a sua empresa e clique em *Coletar agora*. A primeira coleta leva cerca de
   cinco minutos.

O repositório não traz dados. Uma instalação nova começa com o que as fontes ainda mostram, até um ano atrás, e o
histórico cresce a cada coleta. As comparações entre semanas só aparecem depois da segunda.

## Escolher a empresa

A escolha aparece na primeira abertura e pode ser trocada em *Configurações*. Ela fica no banco e não vai para o Git.
Trocar refaz as notas e os panoramas, mas não apaga nada.

O que o Farejo mostra depende do que ele consegue ler no site de cada empresa:

| Empresa | Lojas | Formas farmacêuticas | Publicações |
|---|---|---|---|
| Fórmula Animal, DrogaVET e Vet Fórmula | Sim | Sim | Sim |
| Up + Vet | Sim | Sim | Não |
| Tudodvet e Farmafórmula | Não | Não | Sim |
| Animal Farma, Animalia Farma e Roval Pet | Não | Não | Não |

- **Sem lista pública de lojas**, o ranking de cidades fica incompleto, e a tela avisa. Ele pode indicar uma cidade em
  que a empresa já está. O Farejo não inventa lojas.
- **Sem as formas**, não há como dizer o que só os concorrentes anunciam.
- **Sem escolher empresa**, o ranking é do setor inteiro, inclusive de cidades que já têm redes.
- **Wedgewood e Mixlab** são dos Estados Unidos. Servem de referência e não podem ser escolhidas.

### Incluir uma empresa que não está na lista

1. Acrescente a empresa em `concorrentes`, no arquivo `config/catalogo.json`, com nome, tipo, site e os termos que a
   identificam em uma notícia.
2. Se ela tiver blog ou mapa do site, acrescente a fonte em `fontes`, com o coletor `feed` ou `sitemap`. Antes, confira
   se o `robots.txt` e os termos do site permitem. Os campos estão em [Fontes](docs/fontes.md#o-que-cada-fonte-traz).
3. Escolha a empresa em *Configurações* e faça uma coleta.

**A lista de lojas e as formas farmacêuticas não entram pelo catálogo.** Cada site mostra isso de um jeito, e alguém
precisa programar um leitor para ele, em `src/expansao.py` ou `src/portfolio.py`.

## De onde vêm os dados

| Tipo | Fontes |
|---|---|
| Oficiais do Brasil | IBGE, MAPA, INPI, Banco Central e Comex Stat |
| Oficiais dos EUA | FDA, openFDA e Federal Register |
| Empresas | Sites das redes e, como referência, Wedgewood e Mixlab |
| Ciência | PubMed |
| Setor e imprensa | Sindan, ABF, Portal do Franchising e portais do ramo |

A coleta respeita o `robots.txt` de cada site. O uso dos dados segue os termos de cada fonte: confira-os antes de
republicar. A lista completa e o que cada fonte não mostra estão em [Fontes](docs/fontes.md).

Três cuidados ao ler os resultados:

- O índice de cidades é uma **hipótese**: indica onde investigar primeiro, e não onde abrir.
- Não encontrar um concorrente em uma cidade não prova que ele não esteja lá.
- Estudos e patentes não autorizam uso clínico. O Farejo não recomenda tratamentos.

## Backup

O banco fica dentro do Docker, e não na pasta do projeto. Para guardar uma cópia em `backups`:

```powershell
.\farejo backup
```

Para voltar a uma cópia, **substituindo todos os dados atuais**:

```powershell
.\farejo restaurar backups\nome-do-arquivo.dump
```

O comando pede confirmação e guarda antes os dados atuais. Coleta automática, outros comandos e problemas comuns estão
em [Operação](docs/operacao.md).

## Documentos

| Documento | Para quê |
|---|---|
| [Uso](docs/uso.md) | As telas, a rotina da semana, as planilhas e a ligação com o Claude |
| [Fontes](docs/fontes.md) | De onde vem cada dado, como mudar e os limites |
| [Operação](docs/operacao.md) | Comandos, coleta automática, backup, testes e problemas comuns |
| [Metodologia](docs/metodologia.md) | Como cada número é calculado e o que ele não prova |
| [Arquitetura](docs/arquitetura.md) | Como o sistema funciona por dentro |
| [Segurança](SECURITY.md) | Como avisar sobre uma falha e o que já protege |

Feito com Python, FastAPI e PostgreSQL. As telas usam JavaScript puro, sem bibliotecas, e foram feitas para computador,
a partir de 1280 px de largura.

## Licença

Copyright © 2026 HubBazarim. [GNU AGPL-3.0](LICENSE). Você pode usar, mudar e distribuir. Quem distribuir uma versão modificada, ou a oferecer pela
rede, precisa abrir o código dela sob a mesma licença. A escolha vem do PyMuPDF, a biblioteca que lê e monta os PDFs, que
usa a AGPL.

A licença vale para o código, e não para os dados coletados, que pertencem às fontes. O contorno dos estados é do IBGE.
