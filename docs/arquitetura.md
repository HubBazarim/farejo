# Arquitetura

Como o Farejo é montado por dentro, para quem for manter ou mudar o projeto. O uso está em
[uso](uso.md); as contas, na [metodologia](metodologia.md).

## Visão geral

```text
 Windows                          Docker (projeto farejo)
+---------------------+          +-------------------------------------------+
| Agendador de Tarefas|--coleta->| app: Python 3.12 e FastAPI                |
| farejo.cmd          |--backup->|   coleta, cálculos, API, arquivos e telas |<--> sites e APIs
| Navegador           |<-8010--->|        |                                  |     públicas
+---------------------+          |        v                                  |
        ^    |                   | db: PostgreSQL 17, sem porta publicada    |
        |    v                   +-------------------------------------------+
   Claude Pro (manual: lote .md na ida, .json na volta)
   Claude, aba Code (.mcp.json) --entrada e saída padrão--> claude: só lê o db, sem internet e sem porta
```

São dois containers no ar, mais um por sessão do Claude que use a ligação. O `app` só responde em `127.0.0.1`; o `db`, só à rede interna do Docker. Antes do `app`,
um terceiro, o `preparar`, atualiza as tabelas e as permissões e termina. Os dados ficam em um volume
do Docker, e os backups, na pasta `backups`.

## O caminho de um dado

1. **Coletar.** `coleta.py` lê `config/catalogo.json` e chama, para cada fonte, a função certa de
   `coletores.py`, `expansao.py`, `estabelecimentos.py`, `portfolio.py`, `paginas.py` ou `indicadores.py`.
2. **Filtrar e guardar.** Palavras-chave, idade máxima e repetição são conferidas antes de gravar. A falha
   de uma fonte é registrada e não impede as outras.
3. **Ligar e classificar.** `ligacoes.py` associa o evento a empresas e cidades. `classificacao.py` dá temas,
   nota, áreas, situação da norma e tipo de estudo. As duas partes são refeitas a cada coleta.
4. **Calcular.** `mercado.py`, `territorio.py`, `inteligencia.py`, `battlecard.py` e `painel.py` calculam na hora do
   pedido, a partir do banco. Nenhum total fica guardado à parte, para não envelhecer.
5. **Mostrar.** `main.py` entrega os resultados em `/api`. As telas, as planilhas e o PDF usam as mesmas
   funções, por isso mostram os mesmos números.

## De quem é a visão

A tabela `minha_empresa` tem no máximo uma linha. A função SQL `minha(nome)` diz se uma empresa é a escolhida, e
todas as consultas passam por ela. Com a tabela vazia, a tela pede a escolha; com a empresa vazia, `minha` é falsa
para todas, e o que aparece é o setor.

Trocar de empresa (`coleta.trocar_empresa`) usa a mesma trava da coleta e refaz o que fica gravado e depende da
escolha: as notas de relevância e os panoramas. O resto é calculado na hora do pedido. Lotes e briefings guardam o
nome da empresa da época.

## O caminho de uma análise

1. `analise.py` escolhe os eventos, monta o Markdown com instruções e guarda o lote.
2. Uma pessoa envia o arquivo ao Claude Pro e cola a resposta na tela *Análises*.
3. A resposta passa por validação: formato, perguntas respondidas e eventos que tenham sido exportados.
4. O briefing, os insights, os resumos das matérias e os battlecards são gravados juntos, ou nada é gravado.

## O caminho de uma pergunta ao Claude

1. O aplicativo do Claude lê `.mcp.json` e inicia o contêiner `claude`, que conversa pela entrada e saída padrão.
2. O Claude escolhe uma das consultas de `claude.py`. Elas chamam as mesmas funções das telas.
3. A resposta sai com fonte, data da última coleta, cuidados e o aviso do que foi cortado. O material coletado vai
   entre `<dados_coletados>`, com o sinal `<` em código, para nenhum texto de fora conseguir fechar o bloco.
4. Ao encerrar a sessão, o contêiner termina e é removido.

## Partes

| Parte | Arquivos |
|---|---|
| API e segurança | `main.py`, `preparar.py` |
| Empresa escolhida | `minha_empresa.py`, `static/js/empresa.js` |
| Coleta | `coleta.py`, `coletores.py`, `expansao.py`, `estabelecimentos.py`, `portfolio.py`, `paginas.py`, `indicadores.py`, `vagas.py` |
| Ligação e classificação | `ligacoes.py`, `classificacao.py` |
| Cálculos | `mercado.py`, `territorio.py`, `robustez.py`, `inteligencia.py`, `battlecard.py`, `painel.py`, `oportunidades.py`, `consultas.py` |
| Análise com o Claude Pro | `analise.py` |
| Perguntas do Claude | `claude.py`, `.mcp.json` |
| Arquivos | `planilhas.py` e `fichas.py` (conteúdo), `excel.py` e `folha.py` (formato), `nomes.py` |
| Operação | `operacao.py`, `farejo.cmd`, `scripts/farejo.ps1` |
| Telas | `static/app.js` (menu e cabeçalho), `static/js/` (gráficos, mapas, peças), `static/js/telas/` (uma por área) |

As tabelas e suas relações estão em [Banco de dados](#banco-de-dados).

## Decisões

| Decisão | Motivo |
|---|---|
| PostgreSQL e um só serviço de aplicação | Todas as áreas usam a mesma base; não há sistemas separados |
| SQL direto, sem ORM | As contas ficam visíveis e podem ser refeitas fora do sistema |
| Telas sem framework nem biblioteca de gráficos | Nada é baixado da internet ao abrir, e não há etapa de montagem |
| Repetição barrada por hash | Atende ao pedido sem embeddings nem serviço pago |
| Regras em vez de IA na classificação | O resultado é reproduzível e o motivo aparece na tela |
| Claude Pro manual | Custo zero, sem automatizar login nem interface |
| Consultas prontas para o Claude, sem SQL livre | Os números são os das telas, sempre com fonte e limites |
| Histórico anotado pelo próprio banco | Nenhuma parte do código pode esquecer de registrar |
| Empresa escolhida no banco | Entra no backup, fica fora do Git e a pasta `config` é só leitura para a aplicação |
| Migrações numeradas | Um backup antigo pode ser restaurado e atualizado |

## Proteções

- Só uma coleta por vez, por uma trava do banco que some se a aplicação cair.
- Texto de fora nunca é interpretado como HTML na tela nem como fórmula na planilha.
- A aplicação usa um usuário comum do banco. Só `preparar`, `testes`, o backup e a restauração usam o administrador.
- O usuário do Claude, `farejo_claude`, só tem permissão de leitura. O contêiner dele fica em uma rede que só tem o
  banco, não grava em disco e só recebe a própria senha.
- A coleta só acessa endereços públicos `http` e `https`, conferidos a cada pedido, e respeita o `robots.txt`. A exceção é o PubMed, lido
  pela API oficial.
- Pedidos de gravação vindos de outro site são recusados, e a leitura também não é liberada a eles. Erros técnicos vão para o log.
- Arquivos XML que se multiplicam ou pedem outro arquivo são recusados.
- Senhas ficam só no `.env`. Nomes que possam ser de pessoas não são gravados, e números de CPF são ocultados.
- **Não há login.** O sistema foi feito para um computador; em rede, precisa de autenticação e HTTPS.

## Como mudar

| Para | Faça |
|---|---|
| Incluir fonte, empresa, tema ou palavra-chave | Edite `config/catalogo.json`; vale na próxima coleta |
| Ler as lojas ou as formas de outra rede | Crie o leitor em `expansao.py` ou `portfolio.py`, com amostra em `tests/` |
| Vigiar outra página | Confira o `robots.txt` do mesmo endereço e acrescente-a em `paginas`, no `config/catalogo.json` |
| Ler um tipo novo de site | Crie a função em `coletores.py`, com amostra em `tests/` |
| Mudar os pesos do índice | `PESOS`, em `src/territorio.py` |
| Mudar as regras de alerta | Início de `src/painel.py` |
| Mudar o teste de firmeza do ranking | `VARIACAO`, `SOBRA` e `SORTEIOS`, em `src/robustez.py` |
| Mudar ou incluir uma regra de oportunidade | `REGRAS` e a função dela, em `src/oportunidades.py` |
| Incluir uma condição de franquia na ficha | Um item em `CONDICOES`, em `src/perfil.py`, com o assunto e o tipo de valor |
| Incluir uma consulta para o Claude | Uma função com `@consulta`, em `src/claude.py`, que devolva `responder(...)` |
| Mudar uma resposta da tela inicial | A função dela em `src/mercado.py` |
| Mudar uma tabela | Crie a próxima migração em `database/migracoes`; não edite as antigas |
| Mudar uma tela | O arquivo da área em `src/static/js/telas` |

Depois de mudar o código, faça um backup, rode `docker compose up -d --build --wait` e os testes.

## Estrutura

```text
.
├── config/catalogo.json    # Fontes, concorrentes, temas e palavras-chave
├── database/init.sql       # Tabelas originais, restrições e índices
├── database/migracoes/     # Mudanças do banco, em ordem, aplicadas antes de iniciar
├── farejo.cmd              # Atalho para backup, restauração, coleta e agendamento
├── scripts/farejo.ps1      # O que cada comando do atalho faz
├── src/
│   ├── minha_empresa.py    # De que empresa é a visão do mercado
│   ├── preparar.py         # Estrutura do banco, usuários e permissões
│   ├── claude.py           # Consultas que o Claude pode fazer, só de leitura
│   ├── main.py             # API, segurança e entrega do dashboard
│   ├── coletores.py        # Leitura de cada tipo de fonte
│   ├── expansao.py         # Coleta de cidades, unidades das redes e dólar
│   ├── territorio.py       # Índice de expansão e sinais de cada cidade
│   ├── robustez.py         # Firmeza do ranking: refaz a conta com outros pesos
│   ├── classificacao.py    # Temas, relevância, normas e tipo de evidência
│   ├── inteligencia.py     # Comparativo, tendências, regulatório, exterior e evolução
│   ├── battlecard.py       # Fichas por cidade e por empresa
│   ├── estabelecimentos.py # Registros do MAPA, CNPJ e classificação
│   ├── paginas.py          # Páginas vigiadas: antes e depois
│   ├── perfil.py           # Posicionamento, condições de franquia e preços, com prova
│   ├── portfolio.py        # Catálogos e preços dos concorrentes
│   ├── indicadores.py      # Economia, importações, mercado e medicamentos em falta
│   ├── vagas.py            # Registro manual de vagas
│   ├── verificacao.py      # Conclusão de quem conferiu um acontecimento
│   ├── coleta.py           # Execução da coleta, gravação e migrações
│   ├── operacao.py         # Registro de coletas e backups e aviso de atraso
│   ├── ligacoes.py         # Liga eventos a empresas e cidades
│   ├── analise.py          # Exportação do lote e importação do JSON
│   ├── consultas.py        # Listas de eventos, fontes e concorrentes
│   ├── mercado.py          # As seis perguntas da tela inicial
│   ├── oportunidades.py    # Regras das oportunidades e decisões
│   ├── painel.py           # Indicadores, alertas, mapa, busca e ficha do evento
│   ├── planilhas.py        # Conteúdo das sete planilhas
│   ├── fichas.py           # Battlecard da cidade em PDF e planilha
│   ├── excel.py            # Formato das planilhas e proteção contra fórmulas
│   ├── folha.py            # Desenho das páginas em PDF
│   ├── nomes.py            # Nomes em português usados nos arquivos
│   └── static/             # Dashboard: HTML, CSS e JavaScript, sem bibliotecas
│       ├── js/             # Base, gráficos, mapas e componentes
│       ├── js/telas/       # Um arquivo por área do menu
│       └── dados/          # Contorno dos estados (IBGE)
├── tests/                  # Fundação, coletores, fontes, minha empresa, expansão, inteligência, dashboard, arquivos, operação e ciclo completo
├── docs/                   # Uso, fontes, operação, arquitetura, metodologia e imagens
├── docker-compose.yml      # PostgreSQL, preparação do banco, aplicação, ligação com o Claude e testes
├── .mcp.json               # Diz ao aplicativo do Claude como iniciar a ligação
├── Dockerfile              # Imagem Python 3.12
├── requirements.txt
├── .env.example            # Modelo de configuração
├── SECURITY.md             # Como avisar sobre uma falha
└── LICENSE                 # AGPL-3.0
```

## Banco de dados

| Tabela | Conteúdo | Relacionamentos |
|---|---|---|
| `concorrentes` | Cadastro único de empresas | |
| `minha_empresa` | De que empresa é a visão do mercado; vazio quer dizer o setor inteiro | empresa opcional |
| `redes` | O que é específico de quem tem lojas; números declarados | exige empresa |
| `unidades` | Lojas de cada rede, situação e dia em que abriram | exige rede; município opcional |
| `municipios` | Dados do IBGE por cidade, com a localização | |
| `fontes` | Origens públicas, com método, tipo de origem, órgão e país | pode pertencer a uma empresa |
| `eventos` | Acontecimentos coletados, com relevância e áreas, e panoramas calculados | exige fonte |
| `evento_temas` | Temas de cada evento, e se estão no título ou no texto | evento |
| `evento_empresas` | Empresas ligadas a cada evento | evento e empresa |
| `evento_cidades` | Cidades ligadas a cada evento | evento e município |
| `documentos` | Ficha de documento oficial: órgão, número, vigência, natureza, situação e a regra usada | um evento |
| `normas`, `documento_normas` | Portarias, instruções e leis citadas, com o trecho que prova a situação | documentos |
| `estudos` | Ficha de estudo: autores, DOI, PMID, resumo, limitações, tipo de evidência e espécies | um evento |
| `historico` | Valor anterior e novo de cada mudança | |
| `lotes`, `lote_eventos` | Arquivos enviados à análise, os eventos de cada um e a empresa da época | eventos |
| `briefings` | Resultados importados, com o JSON completo e os battlecards | pode apontar para uma execução |
| `resumos` | Resumo de cada matéria, por que importa e quanto dela foi lido | exige briefing e evento |
| `insights` | Fato, mudança, envolvidos, importância, área, oportunidade, ameaça, ação, confiança e hipótese | exige briefing e evento |
| `execucoes` | Leitura de cada fonte, exportações e importações | pode apontar para uma fonte |
| `rodadas` | Cada coleta completa e cada backup, com origem manual ou automática e resultado | |
| `estabelecimentos` | Registros do MAPA, com tipo, método e confiança | empresa e município opcionais |
| `produtos` | Formas, substâncias e produtos de cada empresa, com preço quando há | exige empresa |
| `oportunidades` | O que foi decidido sobre cada oportunidade, com a prova do dia. As demais são calculadas na hora | empresa opcional |
| `vagas` | Anúncios registrados à mão | município; empresa opcional |
| `processos_inpi` | Ficha de marca ou patente: número, titular, classes e situação | um evento |
| `escassez` | Medicamentos em falta nos EUA | |
| `series` | O que cada indicador mede: unidade, método, periodicidade, oficial ou estimativa | |
| `indicadores` | Valores de cada série, por data | exige série |
| `paginas` | Texto da última leitura de cada página vigiada, base da próxima comparação | exige empresa |
| `mudancas_pagina` | Trecho de antes e de depois de cada mudança | exige página |
| `publicacoes` | Data de cada publicação vista no canal de uma empresa, guardada ou não | exige fonte |
| `migracoes` | Atualizações do banco já aplicadas | |

### Como os dados se ligam

- **Empresas:** um evento é ligado a quem o publicou e a toda empresa citada no texto.
- **Cidades:** só quando o texto traz cidade e estado, como "Natal (RN)", ou quando o evento é
  uma mudança em loja. Nomes sozinhos são ambíguos.
- As ligações são refeitas a cada coleta. Uma empresa nova no catálogo aparece também nos
  eventos antigos.
- **Marcas e patentes:** quando o titular tem o mesmo nome de um registro do MAPA. É uma relação
  potencial, a confirmar.
- Poucas notícias citam um concorrente pelo nome. Ausência de ligação não prova que ele esteja
  parado.

### O que fica no histórico

O próprio banco anota o valor anterior quando muda a situação de uma loja, um número declarado,
um dado do IBGE, o texto de um evento, a situação de um documento ou de uma norma, um preço, um
registro do MAPA, um indicador revisado, a verificação de um acontecimento, a decisão sobre uma oportunidade ou a empresa escolhida. Os panoramas ficam guardados um por dia. A lista está em
*Relatórios > Histórico de mudanças*.

### Como as evidências são preservadas

- Todo evento tem fonte e URL. Sem data informada pela fonte, aparece "Sem data".
- Eventos repetidos são barrados por um hash da URL e do título normalizados. *Fontes* separa,
  na última leitura, os lidos, os novos, os já guardados e os descartados pelo filtro.
- A mesma notícia no mesmo site entra uma vez: título igual, com até três dias de diferença.
- Um insight só é aceito se citar eventos que foram exportados para análise.
- Um sinal só é aceito como comparação se já houver um briefing anterior.
- Cada briefing mostra de que lotes exportados ele saiu.
- As URLs das referências vêm do banco, nunca do texto escrito pela IA.
- Uma fonte com eventos, ou um evento citado em insight, não pode ser apagado.

O sistema confere se a citação existe, não se a interpretação está correta. Leia a fonte
antes de decidir.
