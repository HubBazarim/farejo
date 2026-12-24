# Uso

O que cada tela responde e a rotina da semana. A instalação está no [README](../README.md).

## Que pergunta cada parte responde

| Pergunta | Onde ver | De onde vem |
|---|---|---|
| Onde abrir a próxima unidade? | *Expansão* | IBGE e listas de unidades das redes |
| Dá para confiar na ordem das cidades? | *Expansão > Firmeza do ranking* | Os mesmos dados, com outros pesos |
| Onde a minha empresa já está e cabe mais? | *Expansão > Onde reforçar* | Clínicas por unidade própria |
| O que está acontecendo no mercado? | *Visão geral* | Sindan, IBGE, sites das redes, MAPA e CNPJ |
| Quem está crescendo, e para onde? | *Concorrentes* | Sites das redes, Portal do Franchising e vagas |
| Como duas empresas se comparam? | *Concorrentes > Comparar empresas* | Os mesmos dados, de duas a cinco empresas |
| Quem mais manipula para animais? | Ficha da cidade | Registro do MAPA e CNPJ |
| O que cada rede pede de quem abre uma loja? | *Concorrentes > Empresas*, na ficha | Site da rede e Portal do Franchising |
| O que os concorrentes vendem, e a que preço? | *Produtos e pesquisa* e *Marketing* | Sites das redes e da Wedgewood |
| O que fazem lá fora? | *Produtos e pesquisa > Exterior* | Mixlab, Wedgewood, FDA e imprensa dos EUA |
| Que fórmulas estão surgindo? | *Produtos e pesquisa > Pesquisa e temas* | PubMed e patentes do INPI |
| Que regra muda? | *Regulatório* | MAPA e FDA |
| Que custo muda? | *Análises > Economia e setor* | Banco Central, IBGE e Comex Stat |
| Que decisão tomar agora? | *Oportunidades* | Oito regras sobre os dados coletados |
| Uma pergunta que não está nas telas | [Claude, com os dados do Farejo](#perguntar-ao-claude) | As mesmas contas das telas |
| O que merece atenção primeiro? | *Visão geral* e *Notícias e alertas > Alertas* | Nota de 1 a 5, com os motivos |

## As telas

O dashboard foi feito para computador, a partir de 1280 px de largura.

| Tela | O que tem |
|---|---|
| *Visão geral* | Seis perguntas sobre o mercado, com conclusão, comparação, fonte e limite. Ao lado, o mapa das redes. Abaixo, briefing, alertas, oportunidades e dólar |
| *Oportunidades* | Sinais encontrados por regras, cada um com prova, ação sugerida e situação: avaliar, testar, feito ou descartado |
| *Concorrentes* | Panorama das redes, comparação, fichas das empresas e vagas |
| *Expansão* | Mapa com três camadas (cidades para investigar, lojas das redes e clínicas por unidade), ranking, firmeza do ranking, onde reforçar, mercado por estado, método e ficha de cada cidade |
| *Regulatório* | Documentos por natureza e situação, prazos e normas citadas |
| *Produtos e pesquisa* | Formas farmacêuticas, estudos, marcas e patentes, exterior |
| *Marketing* | O que as redes publicam e o que não pode ser lido em cada fonte |
| *Notícias e alertas* | Lista com filtros, ficha de cada acontecimento e alertas |
| *Análises* | Ciclo com o Claude Pro, tendências, economia e setor |
| *Relatórios* | Briefings, comparação entre eles, planilhas, lotes exportados e histórico de mudanças |
| *Fontes* | Estado de cada fonte, o que foi publicado e guardado no período e qualidade dos dados |
| *Configurações* | Minha empresa, período padrão, alertas lidos, últimas coletas e backups e catálogo em uso |

Para achar algo rápido:

- **Busca**, no topo ou com `Ctrl K`. Vazia, ela mostra perguntas prontas, como "Onde abrir a próxima loja?". Com um
  termo, procura telas, cidades, empresas, notícias e fontes. As setas escolhem e o `Esc` fecha.
- **Mapa.** Clique em um estado para aproximar e em um ponto para abrir a cidade. A legenda liga e desliga cada grupo.
- **Menu.** *Recolher* deixa só os ícones, e *Tema escuro* troca as cores. As duas escolhas ficam neste navegador.

## Rotina semanal

1. **Coletar.** Acontece sozinho toda segunda às 8h, se estiver [agendado](operacao.md#coleta-automática). Para
   coletar na hora, clique em *Coletar agora*. Leva de um a três minutos.
2. **Exportar.** Clique em *Exportar lote*, no topo de qualquer tela. O sistema escolhe até 40
   eventos ainda não analisados e inclui os panoramas de expansão, redes e câmbio. Para escolher você mesmo,
   marque os itens em *Notícias e alertas* (até 80). O arquivo `.md` já traz as instruções, o formato da
   resposta, os temas em alta ou em queda e o briefing anterior, para comparação.
3. **Analisar.** Anexe o arquivo a uma conversa no Claude Pro e envie.
4. **Importar.** Em *Análises*, cole a resposta, clique em *Conferir resultado* e depois em
   *Importar resultado*. Se houver erro, a página diz o que corrigir. Se faltar o resumo de alguma
   matéria, ela diz qual.

Um lote que não voltou como análise não se perde: os eventos dele entram de novo no próximo.

Os lotes já exportados ficam guardados e podem ser baixados de novo em *Relatórios > Lotes exportados*.

O briefing aparece em *Relatórios*, com um resumo na *Visão geral*, e os battlecards, na ficha de
cada empresa. Para levar a uma reunião, use *Imprimir* no briefing, na ficha da empresa ou na da
cidade, ou baixe os arquivos descritos em [Planilhas e battlecard](#planilhas-e-battlecard).

### Perguntar ao Claude

O Claude consulta os dados do Farejo por uma ligação local, pelo protocolo MCP. Precisa do aplicativo do Claude
para computador, com um plano pago (Pro ou superior), e do Farejo no ar.

1. Confira se `CLAUDE_DB_PASSWORD` está preenchida no `.env`. Se acabou de preencher, rode
   `docker compose up -d --build --wait`.
2. No aplicativo do Claude, abra a aba *Code*, comece uma sessão local e escolha a pasta do Farejo.
3. Na primeira vez, o Claude pergunta se pode usar a ligação `farejo`, descrita em `.mcp.json`. Aprove.
4. Pergunte em português. Exemplos:
   - "Use o Farejo: quais cidades são firmes no topo do ranking, e por quê?"
   - "Use o Farejo: o que mudou nas redes concorrentes? Cite as fontes."
   - "Use o Farejo: há consulta pública com prazo aberto?"

| Cuidado | Como funciona |
|---|---|
| Só leitura | Um usuário próprio do banco, sem permissão para gravar em nenhuma tabela |
| Sem porta nem internet | O programa roda em um contêiner que só alcança o banco, e termina com a sessão |
| O que é enviado | Os trechos consultados vão para o Claude, como no lote exportado. As observações que você escreve em eventos e oportunidades não vão |
| Texto de sites | Vai marcado como material de terceiros, e não como instrução |
| Custo | Sem chave de API. As perguntas contam no limite de uso do seu plano |

O Claude ainda pode errar ao interpretar. Confira a fonte antes de decidir. Para desligar, deixe
`CLAUDE_DB_PASSWORD` vazia e rode `docker compose up -d --wait`.

### O que a análise responde

**Cada matéria do lote vem resumida**, em duas frases, com "por que importa" e o link. Os resumos ficam no
briefing, na lista de *Notícias e alertas*, na ficha do acontecimento e na planilha de briefings. Quando a fonte só
entrega um trecho ou o título, o sistema avisa ao lado do resumo.

Cada recomendação traz o que aconteceu, o que mudou, quem está envolvido, por que importa, a área, a
oportunidade ou a ameaça, a ação, a confiança e as fontes. Fatos, interpretação e hipótese aparecem
separados. As áreas são Expansão, Comercial, Marketing, P&D, Suprimentos, Regulatório e Estratégia.

A partir do segundo briefing, a análise também diz quais sinais são novos, recorrentes, estão
acelerando, perdendo força ou merecem acompanhamento. Em *Relatórios > Comparar briefings*, o sistema
põe dois briefings lado a lado, em uma conta própria, feita sem IA.

A coleta também roda pela linha de comando:

```powershell
docker compose exec app python -m src.coleta
```

## Como o índice de expansão funciona

O índice vai de 0 a 100 e soma: número de clínicas (40), renda por pessoa (20), espaço entre
concorrentes (15), crescimento das clínicas desde 2022 (10), distância da unidade própria mais
próxima (10) e clínicas por habitante (5). A tela mostra os pontos de cada critério. Só entram
cidades com o porte que três em cada quatro cidades da empresa escolhida alcançam; esse corte é recalculado
com os dados. Sem as lojas da empresa, o corte e a distância saem, e os outros pesos crescem na mesma proporção.

Os pesos são uma **hipótese**, definida em `PESOS`, no arquivo `src/territorio.py`. O índice
indica onde investigar primeiro, não onde assinar contrato. A aba *Firmeza do ranking* mostra quanto
a posição de cada cidade muda quando os pesos mudam. Ele não conhece aluguel, ponto,
contratos de território nem o faturamento das unidades. Outras limitações:

- O IBGE conta estabelecimentos de atividades veterinárias, não apenas clínicas, e só os
  divulga para cerca de 700 municípios. Os dados são de 2024.
- As listas de unidades são as que cada rede publica, e podem divergir do número que ela
  declara. "Em breve" é contado à parte e nunca como unidade aberta. A unidade da Fórmula
  Animal no Paraguai não aparece na busca por estado do site dela e fica fora da conta.
- Independentes e farmácias mistas vêm do registro do MAPA. Quem não tem registro não aparece:
  não encontrar um concorrente não prova que ele não exista.
- A distância é em linha reta entre os centros dos municípios.

## Relevância, temas e situação das normas

Cada evento recebe uma nota de 1 a 5, os motivos, as áreas interessadas e os temas. Documentos
oficiais ganham natureza e situação; uma proposta nunca aparece como obrigação vigente. Estudos
ganham tipo de evidência e espécie. O que as regras não conseguem definir fica como "não
identificado".

## Como as mudanças são percebidas

A primeira coleta registra a situação inicial. Da segunda em diante, unidade nova, anunciada
ou retirada do site vira evento. Sair do site não prova que a loja fechou. Se a lista vier
com menos de 60% das unidades anteriores, a coleta falha e nada é alterado.

A mudança e o evento são gravados juntos: se algo falhar no meio, a próxima coleta percebe a
mudança de novo. As datas seguem o horário de São Paulo.

## Planilhas e battlecard

Todas as planilhas estão em *Relatórios > Planilhas*, e cada tela tem o botão da sua. Elas são montadas
na hora, com os dados da última coleta. O dashboard continua sendo o lugar principal de leitura.

| Arquivo | O que traz |
|---|---|
| Completa | Resumo executivo, leitura do mercado, indicadores e todos os assuntos, fontes e metodologia. Assunto sem dados fica sem aba e é citado na capa |
| Eventos filtrados | Os acontecimentos com os filtros da tela *Notícias e alertas*, descritos na capa. Vai até 5.000 linhas e avisa se cortar |
| Oportunidades | Cada sinal, com prova, ação sugerida, situação e observação |
| Concorrentes | Redes lado a lado, condições de franquia, lojas, formas, preços e vagas |
| Expansão | Ranking com a faixa de posições, onde reforçar, estados, lojas e farmácias no MAPA |
| Regulatório | Documentos, situação, prazos e normas citadas |
| Tendências e estudos | Temas, estudos, INPI, faltas nos EUA e economia |
| Briefings e recomendações | Análises importadas, com a fonte de cada recomendação |
| Battlecard da cidade | A ficha em PDF ou planilha, pelos botões na página da cidade |

Cada aba informa período, fonte, data de exportação e o que o dado não prova. As abas largas foram
feitas para a tela: impressas em uma folha A4, as letras ficam pequenas. Baixar uma planilha não
marca os eventos como enviados para análise.

**Para abrir no Google Planilhas:** envie o arquivo `.xlsx` ao Google Drive, clique nele com o botão
direito e escolha *Abrir com > Planilhas Google*. Para virar um arquivo do Google, use *Arquivo >
Salvar como Planilhas Google*. O Farejo não acessa a sua conta do Google.

A busca do topo procura em empresas, cidades, notícias, documentos, estudos, briefings e fontes, com
ou sem acento. Os alertas lidos e o período padrão ficam guardados só neste navegador.

Os mesmos dados podem ser lidos em `/api`; a documentação interativa fica em
<http://127.0.0.1:8010/docs>.

## Vagas

Nenhum portal gratuito permite coletar vagas por robô. Em *Concorrentes > Vagas*, abra uma das
buscas, leia o anúncio e registre a vaga. Ela indica interesse em uma cidade e nunca é tratada
como loja confirmada.
