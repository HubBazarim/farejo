# Metodologia dos cálculos

Como o Farejo chega a cada número, o que ele prova e o que não prova. Nenhum cálculo deste
documento usa IA: são regras escritas, refeitas a cada coleta sobre os dados gravados.

Três regras valem para tudo:

- **Dado ausente não vira zero.** Aparece como "sem dado" ou "não identificado".
- **Métodos diferentes não se somam.** Loja aberta, loja anunciada, número declarado pela rede e
  registro no MAPA ficam em colunas separadas.
- **Todo resultado guarda o motivo**, para que outra pessoa possa conferir ou discordar.

**Unidade própria**, neste documento, é a loja da empresa escolhida em *Configurações*. Concorrente é qualquer outra
rede. Os números de exemplo são de 24/12/2026, com o setor inteiro.

## 1. Índice territorial

Código: `src/territorio.py`. Tela: *Expansão*. Endereço: `/api/expansao`.

### Quem entra no ranking

Cidades sem unidade própria, aberta ou anunciada, e com um número mínimo de clínicas. O mínimo é o
porte que três em cada quatro cidades com unidade própria aberta alcançam. Ele é recalculado com
os dados.

### Sem as lojas próprias

O porte mínimo e a distância só existem quando as lojas da empresa são conhecidas. Sem elas, o ranking é neutro:

- entram todas as cidades em que o IBGE divulga clínicas;
- os cinco critérios que sobram crescem na mesma proporção, para o índice continuar de 0 a 100 (40 vira 44,4);
- os sinais "sem unidade própria" e "baixa cobertura" não aparecem.

| Caso | O que a tela avisa |
|---|---|
| Nenhuma empresa escolhida | O ranking é do setor, inclusive de cidades onde já há redes |
| Empresa sem lista de lojas lida | O ranking está incompleto e pode indicar uma cidade em que ela já está |

No segundo caso, as cidades em que o MAPA tem registro com o nome da marca ficam de fora. É só uma parte: muitas
franquias são registradas com outro nome.

O ranking neutro e o completo não são comparáveis: a mesma cidade tem notas diferentes em cada um.

### Critérios e pesos

| Critério | Peso | Cálculo |
|---|---|---|
| Clínicas veterinárias | 40 | Posição entre a menor e a maior candidata, em escala logarítmica |
| Renda por pessoa | 20 | Fração das outras candidatas com valor menor |
| Espaço entre concorrentes | 15 | 1 ÷ (1 + concorrentes diretos + 0,25 × farmácias mistas) |
| Crescimento das clínicas | 10 | Fração das outras candidatas com valor menor |
| Distância da unidade própria mais próxima | 10 | Quilômetros ÷ 50, até o máximo de 1 |
| Clínicas por 10 mil habitantes | 5 | Fração das outras candidatas com valor menor |

Cada critério vale de 0 a 1 e é multiplicado pelo peso. A soma, arredondada, é o índice. Sem dado,
o critério vale 0,5: a cidade não ganha nem perde. O empate é decidido pelo número de clínicas.

- **Escala logarítmica:** passar de 50 para 100 clínicas vale o mesmo que passar de 100 para 200.
- **Concorrentes diretos:** lojas abertas e anunciadas das redes com lista pública, registros no
  MAPA de outras redes acompanhadas e farmácias veterinárias independentes.
- **Farmácia mista:** farmácia de manipulação humana que também pode atender animais. Pesa um
  quarto, porque disputa só parte do mercado. Esse valor é uma escolha, não uma medição.
- **Independentes:** registros de tipo "veterinária", menos as lojas de rede da cidade que não têm
  registro com o nome da marca. Muitas franquias são registradas com outro nome e, sem o desconto,
  seriam contadas duas vezes. O número é uma estimativa por baixo.
- **CNPJ baixado, inapto ou suspenso** não conta como concorrente.
- **Crescimento:** variação entre 2022 e 2024, só para cidades com 5 clínicas ou mais em 2022.
- **Distância:** linha reta entre os centros dos municípios no mapa do IBGE.

### Exemplo: Porto Alegre (RS), em 24/12/2026

Com o setor inteiro, sem empresa escolhida. São 656 cidades, e os cinco critérios dividem os 100 pontos.

| Critério | Conta | Pontos |
|---|---|---|
| Clínicas: 846. Menor candidata, 1; maior, 4.775 | 44,4 × (ln 846 − ln 1) ÷ (ln 4.775 − ln 1) | 35,4 |
| Renda: R$ 3.203, maior que a de 646 das outras 655 | 22,2 × 646 ÷ 655 | 21,9 |
| 5 concorrentes diretos e 11 mistas | 16,7 ÷ (1 + 5 + 0,25 × 11) | 1,9 |
| Crescimento: +47%, maior que o de 317 das 477 com dado | 11,1 × 317 ÷ 477 | 7,4 |
| Densidade: 6,09, maior que a de 654 das outras 655 | 5,6 × 654 ÷ 655 | 5,5 |
| **Índice** | | **72** |

### De onde vieram os pesos

São uma **hipótese**. Para não escolhê-los só por opinião, foi medido o quanto cada critério separa
as cidades onde as redes já abriram lojas das demais, entre 238 cidades com 20 clínicas ou mais. A
medida vai de 0,50 (não separa) a 1,00 (separa sempre).

| Critério | Medida | Decisão |
|---|---|---|
| Número de clínicas | 0,84 | Maior peso |
| Renda por pessoa | 0,72 | Segundo maior peso |
| PIB por pessoa | 0,63 | Saiu: uma grande indústria infla o número |
| Crescimento das clínicas | 0,58 | Peso baixo |
| Clínicas por habitante | 0,58 | Peso baixo |
| Crescimento da população | 0,50 | Não entra; aparece só como informação |

Só com clínicas, renda, crescimento e densidade, o índice separa as cidades com loja das redes com medida
de 0,67 a 0,68. A versão anterior ficava entre 0,62 e 0,66: o ganho é pequeno. A referência de 50 km vem de
uma das redes: metade das cidades com unidade dela tem outra a até 44 km. Os pesos são os mesmos para qualquer empresa escolhida.

**Limite principal:** a medida mostra onde as redes abriram lojas, e não onde elas vendem bem. Só o
faturamento por unidade, que é dado interno, permitiria calibrar os pesos.

### Firmeza do ranking

Código: `src/robustez.py`. Tela: *Expansão > Firmeza do ranking*. Endereço: `/api/expansao/firmeza`.

Como os pesos são hipóteses, a conta é refeita com outros. A cada sorteio, cada peso recebe um valor entre metade e
uma vez e meia do original, e as cidades são ordenadas de novo. São 10.000 sorteios, ou 2.000 quando a lista passa de
100 cidades. O sorteio usa sempre a mesma semente: com os mesmos dados, o resultado é idêntico.

- **Faixa:** as posições em que a cidade ficou, sem os 5% de sorteios de cada ponta. Cobre 90% dos sorteios.

| Leitura | Regra |
|---|---|
| Firme no topo | A faixa inteira fica entre as 10 primeiras |
| Depende dos pesos | Parte da faixa fica entre as 10 primeiras, e parte fora |
| Fora do topo | A faixa inteira fica abaixo da 10ª posição |

Com 10 cidades ou menos no ranking, não há leitura: todas ficam sempre entre as 10.

**Se um critério for ignorado:** a posição de cada cidade com o peso daquele critério em zero. É um teste mais duro. Em
24/12/2026, com o setor inteiro, São Paulo ficava em 1º em 90% dos sorteios, mas caía para 147º sem o número de clínicas.

**O que o teste não cobre:** erros e atrasos nos dados, critérios que o índice não tem e vendas. Também não testa o
porte mínimo, a referência de 50 km nem o valor de um quarto das farmácias mistas. "Firme" quer dizer que a posição
não vem de um detalhe dos pesos, e não que a cidade seja boa para abrir loja.

### Sinais

| Sinal | Regra |
|---|---|
| Sem unidade própria | A cidade está no ranking |
| Potencial para investigação comercial | Está entre as 10 primeiras |
| Baixa cobertura relativa | Clínicas por unidade própria em 1,5 vez a mediana da rede, ou mais |
| Presença competitiva elevada | 2 ou mais concorrentes diretos, e ao menos o dobro das unidades próprias |

Os sinais dizem onde olhar, não o
que decidir. **Não encontrar um concorrente não prova que ele não exista.**

## 2. Temas

Código: `src/classificacao.py`. Lista: `temas`, em `config/catalogo.json`.

São 22 temas, cada um com termos, uma área e um peso: 2 (central para o negócio), 1 (relacionado)
ou 0 (só organiza). A comparação ignora acentos e maiúsculas e só aceita palavras inteiras.

- **No título:** um termo basta.
- **No texto:** um termo, se o texto tem até 600 caracteres; dois, se é maior. Só os primeiros
  6.000 caracteres são lidos, porque anexos longos falam de tudo.

## 3. Relevância de 1 a 5

Código: `dar_nota`, em `src/classificacao.py`. Tela: *Notícias e alertas*.

A nota é **1 + ligação com o negócio (0 a 2) + 1 ponto por agravante**, até o máximo de 5.

| Ligação com o negócio | Pontos |
|---|---|
| Mudança percebida nos dados de uma empresa acompanhada | 2 |
| Empresa acompanhada citada no título | 2 |
| Publicado por empresa acompanhada, ou citação só no texto | 1 |
| Tema de peso 2 no título | 2 |
| Tema de peso 1 no título, ou de peso 2 no texto | 1 |

Empresa e tema se somam, até 2. Entre vários temas, vale o mais forte.

| Agravante | Quando conta |
|---|---|
| Fonte primária | Fonte oficial ou científica, ou mudança nos dados da empresa |
| Consequência direta | Mudança de loja ou produto; proposta, consulta ou norma; recall; custo ou abastecimento |
| Prazo aberto | Consulta ou proposta que ainda recebe contribuições |
| Cidade com unidade própria | O evento cita uma delas |

Dois limites evitam nota alta indevida:

- Sem ligação com o negócio, a nota não passa de 2, mesmo que a fonte seja oficial.
- Proposta, consulta, guia ou norma de outro país não passa de 4: não cria obrigação no Brasil. Recall não tem esse limite.
- Documento já sem efeito não passa de 2.
- Página de empresa que mudou só o texto, sem número nem valor, vale 3.

A data não entra na nota: a mesma notícia mantém o valor, e a ordem por data resolve a novidade. A
exceção é o prazo de contribuição, que ao vencer retira um ponto.

### Áreas

Vêm dos temas encontrados, da categoria da fonte (regulatório, P&D ou suprimentos) e do tipo de
mudança (expansão ou comercial). Um evento pode ter várias. Sem nenhuma, fica em Estratégia.

## 4. Documentos oficiais

Código: `classificar_documento`, em `src/classificacao.py`. Endereço: `/api/regulatorio`.

A natureza informada pelo órgão tem preferência. Quando ele não a informa, vale a primeira regra
que servir ao título:

| Natureza | Regra |
|---|---|
| Recall | O título traz "recall" |
| Comunicado | O assunto começa com "reunião" ou "encontro" |
| Proposta de norma | Traz "proposta de portaria" (ou instrução, decreto, roteiro) ou "minuta" |
| Orientação técnica | Traz orientação, esclarecimento, procedimento ou termo parecido |
| Comunicado de norma publicada | Fala na publicação de portaria, instrução, decreto ou lei |
| Comunicado | Nenhuma das anteriores |

| Situação | Regra |
|---|---|
| Aberta a contribuições, ou prazo encerrado | Proposta ou consulta com prazo encontrado, comparado com a data de hoje |
| Sem efeito | Outro documento coletado o declara sem efeito |
| Vigente | O próprio texto diz que vale desde a publicação |
| Publicada, vigência não confirmada | Orientação ou norma sem nenhuma das anteriores |
| Não se aplica | Recall e comunicado: informam um fato e não criam regra |
| Não identificada | Proposta sem prazo encontrado |

**Uma proposta nunca aparece como obrigação vigente.** Uma minuta sem prazo recebe o do ofício do
mesmo órgão que a divulga, se o assunto coincide e as datas distam até 60 dias.

**Normas citadas:** só entram com número e ano. São dadas como revogadas quando um documento
coletado diz "ficam revogadas", e o trecho fica guardado. "Publicada" quer dizer que não foi
encontrada revogação aqui. A vigência deve ser confirmada no Diário Oficial.

### Guias e propostas da FDA

Código: `ler_federal_register`, em `src/coletores.py`. A fonte é a API do Federal Register, o diário oficial dos
EUA, sem chave. Cada coleta relê os últimos 365 dias, porque um documento pode mudar o prazo de outro.

| Documento | Vira |
|---|---|
| Minuta de guia ("draft guidance") ou "proposed rule" | Proposta de norma |
| Aviso com prazo de comentários | Consulta pública |
| Guia final | Orientação técnica: mostra o que a FDA pensa e não obriga |
| Regra final | Norma, válida nos EUA |
| Retirada, petição e prorrogação de prazo | Comunicado |

- **Prorrogação:** sai como outro documento. O prazo novo passa para a proposta do mesmo processo, e a mudança fica
  no histórico. Se a proposta não estiver entre os documentos lidos, a prorrogação aparece como proposta.
- **Prazo errado:** às vezes a API informa um prazo anterior à publicação. Nesse caso vale a data escrita no
  documento. Sem ela, o prazo fica vazio.
- **Fora do filtro:** taxas, formulários, aprovações de rotina, aditivos de ração, guias internacionais de registro
  e autorizações de emergência. As palavras estão em `config/catalogo.json`.
- **Limite:** a retirada de uma minuta aparece como aviso, mas não encerra o prazo da minuta retirada.

## 5. Tipo de evidência dos estudos

Código: `classificar_estudo`, em `src/classificacao.py`. Vale a primeira regra que servir:

| Tipo | Regra |
|---|---|
| Evidência consolidada | O PubMed classifica como revisão sistemática, metanálise ou diretriz |
| Pesquisa preliminar | Estudo piloto, preliminar, prova de conceito ou relato de caso |
| Revisão científica | O PubMed ou o título classifica como revisão |
| Estudo clínico | Ensaio clínico, estudo prospectivo com pacientes ou com animais de tutores |
| Estudo experimental | Farmacocinética, laboratório, animais saudáveis ou comparação controlada |
| Não identificado | Nenhuma das anteriores, ou estudo sem resumo |

As espécies vêm do título e dos descritores do PubMed, e não do resumo, que cita animais só para
comparar. A classificação descreve o tipo de estudo, **não a sua qualidade, e não recomenda
tratamento**.

**Limitações do estudo:** vêm da seção de limitações do resumo ou, sem ela, das frases em que os autores falam
das limitações do próprio trabalho. Frases sobre as limitações do assunto, como “as limitações da via oral”,
não contam. Sem nada disso, a tela diz que o resumo não informa. Código: `_ler_limitacoes`, em
`src/coletores.py`.

## 6. Tendências

Código: `tendencias`, em `src/inteligencia.py`. Endereço: `/api/tendencias?dias=30`.

Compara o número de publicações de cada tema em dois períodos seguidos do mesmo tamanho, com
Brasil e exterior separados.

- **Só entram fontes lidas sem lacunas nos dois períodos.** Muitos sites mostram apenas as últimas
  notícias; sem essa regra, todo tema pareceria estar em alta. O que vem das demais fontes aparece à
  parte, como "sem comparação".
- **Menos de 5 publicações** na soma dos períodos: "poucos dados".
- **Alta ou queda** só quando a diferença passa de 1,645 × √(soma dos dois períodos), o que uma
  oscilação ao acaso superaria em cerca de 1 a cada 10 comparações. Abaixo disso, "estável".
- **Nenhuma fonte comparável:** "sem base".

Exemplo: 8 contra 1 dá diferença 7; o limite é 1,645 × √9 = 4,9. É alta. Já 10 contra 6 dá diferença
4, com limite de 6,6: estável.

A contagem mede publicações coletadas, não a importância do tema no mercado. Com muitos temas
comparados ao mesmo tempo, uma alta isolada ainda pode ser acaso.

## 7. Comparativo de empresas

Código: `comparativo`, em `src/inteligencia.py`. Endereço: `/api/comparativo`.

| Número | Como é obtido |
|---|---|
| Lojas abertas | Contadas na lista de unidades do site da rede |
| Lojas anunciadas | Marcadas como "em breve" no site; nunca somadas às abertas |
| Unidades declaradas | Informadas pela rede ao Portal do Franchising; podem incluir contratos |
| Registros no MAPA | Ativos, com CNPJ regular e com o nome da marca; é um mínimo |
| Aberturas por ano | Data de abertura do CNPJ dos registros ativos hoje |
| Formas farmacêuticas | Anunciadas no site, com nomes padronizados |
| Eventos em 90 dias | Publicados pela empresa ou que a citam |

Campo vazio quer dizer "nunca lido", e zero quer dizer "lido, sem nenhum".

**Formas farmacêuticas:** cada site usa os próprios nomes. Vinte e oito regras, aplicadas em ordem,
levam "Géis transdérmicos" e "transdermal gel" ao mesmo nome. A via vem antes da apresentação: uma
suspensão nasal conta como nasal. O que não se encaixa é listado à parte. Forma ausente do site pode
ser feita e não divulgada.

### Páginas vigiadas

Código: `src/paginas.py`. Endereço: `/api/paginas`. Telas: *Inteligência competitiva*, aba *Mudanças nas páginas*, e a
ficha de cada empresa.

- **Primeira leitura:** é só a base de comparação e não gera aviso.
- **O que não conta:** menu, rodapé, botões, formulários, avisos de cookies, chamadas do blog, contatos, contadores,
  datas, troca de lugar, maiúsculas e pontuação. Trechos com menos de 3 palavras só contam se tiverem número.
- **Confirmação:** ao notar diferença, o Farejo lê a página de novo. Só vale o que mudou nas duas leituras; o resto é
  conteúdo sorteado a cada visita.
- **Antes e depois:** dois trechos formam par quando são parecidos em pelo menos metade das palavras. Sem par, o trecho
  entrou ou saiu.
- **Falha não é mudança:** se a página não abrir, vier com menos de 40 palavras ou com menos de um quarto do texto
  anterior, a falha fica registrada e a base continua a mesma.
- **Pessoas:** o nome de quem assina um depoimento de franqueado não é guardado. Nomes citados no texto da própria
  empresa, como os dos fundadores, permanecem.
- **Limite:** um texto novo no site não prova que a prática mudou. Imagens e vídeos não são lidos.

O `trafilatura` 2.4.0 foi testado em 24/12/2026 com páginas reais e não foi adotado. Ele descartou frases de destaque e
valores, como 2 dos 3 trechos em reais da página de franquia da Tudodvet.

### Posicionamento, condições de franquia e preços

Código: `src/perfil.py`. Aparece na ficha de cada empresa, na planilha de concorrentes e nas perguntas ao Claude.

O Farejo procura no texto já guardado das páginas vigiadas, com regras fixas e sem IA. Cada item mostra **o trecho como
está no site**, o endereço e a data da leitura.

| Item | O que precisa haver no trecho |
|---|---|
| Como se apresenta | A empresa dizendo que lugar ocupa: pioneira, líder, maior rede, 100% veterinária. Só na página de apresentação |
| Investimento inicial e faturamento por loja | O assunto e um valor em dinheiro |
| Prazo de retorno | O assunto e um número de meses ou anos |
| Lucro e margem | O assunto e uma porcentagem |
| Tamanho da loja e da cidade | Um número com m² ou habitantes |
| Royalties, taxas, exclusividade de território e quem pode ser franqueado | O assunto |
| Conversão de uma farmácia pronta | Troca de marca com valor. Só aparece quando existe e não entra no investimento inicial |
| Unidades que diz ter | Número de lojas, unidades, franquias ou franqueados. Não é a contagem de lojas |
| Tempo de rede | Anos declarados ao Portal do Franchising |
| Preços da linha própria | Menor e maior preço em reais dos produtos que estão no site |

- **Número em destaque**, como "36 meses", é lido junto com o rótulo da linha de baixo. Em uma lista de números, o
  título de cima diz de que modelo de loja se trata.
- **Não entram:** números do setor inteiro, depoimentos na primeira pessoa e a visão de futuro ("ser a maior rede").
- **Site e Portal do Franchising ficam separados**, cada um com a sua data. O que foi declarado há mais de um ano é
  avisado.
- **"Não informado"** quer dizer que a página foi lida e o dado não foi achado. **"Página de franquia não lida"** quer
  dizer que o Farejo não lê essa página. Nenhum dos dois prova que o dado não existe.
- **Limites:** é o que a empresa diz de si, sem conferência. Cada rede calcula do seu jeito, e promessa de retorno ou de
  faturamento não é garantia. Um texto fora do padrão pode escapar das regras.

## 8. Evolução do mercado

Código: `evolucao`, em `src/inteligencia.py`. Endereço: `/api/evolucao`.

- **Clínicas:** soma por estado, só com municípios que têm dado nos dois anos. A lista do IBGE muda, e
  isso não é crescimento. Os números são da série nova do Cadastro Central de Empresas, que começa em
  2022 e não é comparável com os anos anteriores.
- **Atenção ao ritmo:** as atividades veterinárias cresceram 43% no país entre 2022 e 2024, contra 12%
  do total de estabelecimentos. Parte pode vir de mudanças de registro, e não de clínicas novas. No
  índice, o efeito é menor, porque o crescimento só conta como posição entre as cidades.
- **Aberturas de farmácias:** ano de abertura do CNPJ de quem está ativo hoje. Quem fechou não
  aparece, e por isso anos antigos parecem menores do que foram.
- **Setor, economia e importações:** cada série informa unidade, método e se é dado oficial ou
  estimativa da entidade.

## 9. Exterior

Código: `internacional`, em `src/inteligencia.py`. Endereço: `/api/internacional`.

Mostra em quantos produtos da Wedgewood cada forma aparece e quem a anuncia no Brasil, as faltas de
medicamentos nos EUA, os temas e os tipos de estudo. A referência de formas é **uma única empresa**, e
um produto com três tipos de cápsula conta uma vez. As faltas valem para os EUA.

**Novidades do catálogo:** a primeira leitura da Wedgewood é a base. Depois dela, a tela mostra o que entrou e o que
saiu. Se nada mudou, ela diz isso. Sair do site não prova que a empresa parou de fazer.

## 10. Battlecard por cidade e por empresa

Código: `src/battlecard.py`. Endereços: `/api/cidades/{código do IBGE}` e `/api/empresas/{id}`.

Cada afirmação sobre a cidade traz a base que a sustenta e fica em um de três grupos:

- **Fatos:** o que as fontes informam.
- **Hipóteses:** leituras possíveis, como espaço para mais uma unidade.
- **A investigar:** o que falta confirmar, como o território contratado de uma unidade a menos de 50 km.

Na ficha da empresa, o posicionamento e as condições seguem a seção 7. Pontos fortes, pontos fracos e como responder só
aparecem depois de uma análise importada do Claude Pro. Nada supõe falha ou problema de um concorrente.

**Marcas e patentes:** um processo do INPI é ligado a uma empresa quando o titular tem o mesmo nome de
um registro do MAPA dela. É uma relação potencial: nomes iguais podem ser de empresas diferentes.

**Avisos de registro no MAPA:** um registro novo ou cancelado só é ligado a uma rede quando o nome cita a marca **e** a
rede lista loja na cidade. Sem isso, o aviso diz que o nome parecido não prova nada e não entra na ficha da rede. Muitos
registros de uma vez viram um aviso só, que não é ligado a ninguém.

**Patentes de ração:** ficam de fora quando a classe principal é de ração (A23K), quando o título fala em ração ou aditivo
zootécnico, ou quando há classe de ração e o título fala em alimento ou dieta. Se o título cita medicamento, vacina ou
parasita, a patente fica. Código: `e_de_racao`, em `src/coletores.py`.

## 11. Tela inicial, indicadores e alertas

### As seis perguntas

Código: `src/mercado.py`. Endereço: `/api/mercado`. As frases são montadas por regras, com números do banco.
Sem dado suficiente, a resposta diz o que falta e não mostra número. Se a fonte falhou na última coleta, há um aviso.

| Pergunta | Número | Compara com | Cuidado |
|---|---|---|---|
| O mercado cresce? | Faturamento da indústria (Sindan) | Ano anterior e inflação de dezembro | Inclui animais de produção |
| A demanda cresce? | Estabelecimentos veterinários (IBGE) | 2022, nos mesmos municípios | Mede quem prescreve, e não quantas receitas saem |
| Quem lidera em lojas? | Lojas abertas por rede | A contagem de até 90 dias atrás | Não é participação de mercado |
| Quem vai abrir mais? | Lojas "em breve" | A contagem de até 90 dias atrás | Nunca se soma às abertas |
| Entram farmácias novas? | Redes e veterinárias abertas no último ano completo | Ano anterior | Só quem segue ativo; anos antigos parecem menores |
| O que mudou? | Mudanças em lojas, catálogos, registros e normas | A coleta anterior | Notícia nova é citada à parte |

- **Lojas no passado:** a contagem antiga é refeita pelo histórico. Ela começa no dia da primeira leitura de cada rede.
- **Farmácias novas:** o número só aparece com 95% das farmácias do ramo consultadas no CNPJ. "Ritmo maior" ou
  "menor" só é dito quando a diferença passa da oscilação comum em contagens pequenas.
- **Mudanças:** exigem duas coletas. A troca de "Minha empresa" e a verificação de acontecimentos e as decisões sobre oportunidades não contam.

### Indicadores das publicações

Código: `src/painel.py`. Telas: *Fontes* e *Notícias e alertas > Alertas*. Medem o que o Farejo guardou, e não o mercado.

Cada indicador traz a definição, a origem e o período ao passar o mouse. A data de um acontecimento é
a da publicação; sem ela, vale a da coleta. Os panoramas calculados pelo Farejo não entram nas
contagens.

**Publicações por semana:** o gráfico mostra também quantas fontes já eram lidas em cada semana. Mais
fontes trazem mais publicações, e isso não é crescimento do mercado.

Viram alerta:

- acontecimentos com nota 4 ou 5 dos últimos 90 dias, salvo documentos sem efeito;
- consultas públicas abertas, com qualquer nota ou data;
- fontes que falharam ou vieram incompletas na última leitura;
- última coleta interrompida antes de terminar;
- coleta ou backup parado há mais de 8 dias. Sem nenhum registro anterior, não há aviso.

É **crítico** o que tem nota 5, prazo de até 15 dias, fonte sem resposta e coleta interrompida ou
atrasada.

Para não repetir avisos, documentos do mesmo órgão com o mesmo prazo viram um só, e uma fonte com o
mesmo problema gera um único aviso até voltar. Os limites são hipóteses, fixadas no início de
`src/painel.py`; o prazo de 8 dias fica em `src/operacao.py`.

### Verificação

O Farejo não sabe se uma notícia é verdadeira. Quem conferiu registra a conclusão na ficha do acontecimento:

| Situação | Quando usar | Efeito |
|---|---|---|
| Não verificado | Ninguém conferiu além da fonte original | Conta normalmente |
| Confirmado | Outra fonte confiável diz a mesma coisa | Conta normalmente |
| Fontes divergem | Outra fonte diz algo diferente. A observação é obrigatória | Conta normalmente, com a marca visível |
| Descartado | Não vale para o trabalho. A observação é obrigatória | Sai dos números, dos alertas, das tendências e do lote automático |

O descartado continua guardado e aparece no filtro *Verificação*. Cada mudança fica no histórico. A situação
e a observação também vão no lote enviado ao Claude. Código: `src/verificacao.py`.

### Oportunidades

Código: `src/oportunidades.py`. Endereço: `/api/oportunidades`. Telas: *Oportunidades* e *Visão geral*.

São sinais que pedem uma decisão. A ação sugerida é sempre conferir, comparar ou estudar: nenhuma regra mede
retorno, recomenda abrir loja ou indica tratamento. Não há nota nem ordem de importância entre os tipos; os que têm
prazo aparecem primeiro.

| Regra | Quando entra |
|---|---|
| Consultas com prazo aberto | Consulta ou proposta que ainda recebe contribuições |
| Concorrente mudou valor ou condição | Número ou valor trocado em página vigiada, nos últimos 90 dias |
| Concorrente a caminho de onde você já está | Loja anunciada por outra rede em cidade com loja própria aberta |
| Cidades para investigar | As 10 primeiras do índice territorial |
| Cidades com pouca cobertura | As 5 com mais clínicas por loja própria, a partir de 1,5 vez a mediana da rede |
| Formas que só concorrentes anunciam | Anunciada por 2 ou mais redes e ausente do site da empresa |
| Faltas recentes nos EUA | Começou nos últimos 12 meses e tem substância do catálogo da Wedgewood |
| Temas em alta | Alta em 30 dias, pela regra da seção 6 |

- **Situação:** todo sinal começa em "avaliar". A pessoa pode passar para "testar", "feito" ou "descartado"; o
  descarte exige o motivo.
- **O que fica guardado:** só a decisão, com uma cópia do sinal e da prova do dia. Se o sinal mudar ou sumir, a tela
  avisa e mantém a prova antiga. As trocas de situação entram no histórico.
- **Por empresa:** as decisões valem para a empresa escolhida na hora. Ao trocar de empresa, as outras continuam
  guardadas.
- **Regra que não pôde ser aplicada**, por exemplo sem a lista de lojas da empresa, aparece com o motivo.

Os limites de dias e de quantidade são hipóteses de trabalho, fixadas no início do arquivo.

## 12. Análise no Claude Pro e comparação de briefings

As instruções vão dentro do lote exportado (`src/analise.py`). A importação recusa a análise que:

- cita um evento que nunca foi exportado;
- deixa de responder a alguma das perguntas, ou não aponta oportunidade nem ameaça;
- declara "hipótese" sem dizer o que falta confirmar;
- resume duas vezes o mesmo evento, ou um que nunca foi exportado;
- compara sem haver briefing anterior da mesma empresa, ou diz que algo está acelerando citando só um evento.

Essas regras conferem a forma e as citações. **Não conferem se a interpretação está certa.**

### Resumo de cada matéria

O Claude Pro resume todos os eventos do lote, menos os panoramas. Se faltar algum, a tela mostra quais antes
de importar, mas não impede.

**Quanto da matéria foi lido** é o sistema que diz, e não o Claude (`medir_leitura`):

| Aviso | Quando |
|---|---|
| Texto completo | A fonte entregou a matéria ou o documento |
| Só um trecho | Texto com menos de 600 letras, com reticências no fim ou cortado para caber no lote |
| Só o título | A fonte não entrega texto. É o caso da dvm360, cujos termos proíbem extrair as páginas |
| Só a ficha ou o resumo do estudo | PubMed, INPI e mudanças percebidas nos dados |

O feed do Cães e Gatos só traz um trecho. Como o site permite a leitura, o sistema abre a página de cada
matéria que passou pelo filtro e guarda o texto. Se a página falhar, o trecho fica e a coleta tenta de novo.

### Que eventos entram no lote

Entram até 40, dos mais relevantes, com nota 2 ou mais. Saem da fila só os enviados antes da última análise
importada para a mesma empresa: um lote que não voltou como análise entra de novo.

### Comparação

Há duas comparações diferentes:

| Onde | Quem faz | O que diz |
|---|---|---|
| Briefing, *O que mudou desde o briefing anterior* | Claude Pro | Interpretação: novo, recorrente, acelerando, perdendo força, acompanhar |
| *Relatórios > Comparar briefings* | O sistema, sem IA | Contagem do que cada briefing citou, por área, tema, empresa e acontecimento |

Um assunto citado menos vezes pode só ter ficado fora do lote. A contagem não prova que perdeu força.

Os temas em alta ou em queda que vão no lote seguem a seção 6 e só aparecem quando existem.

## 13. O que ainda falta para decidir

Nenhuma fonte pública informa:

- faturamento e margem reais por unidade: há só as médias que algumas redes anunciam, sem conferência;
- contratos de território e unidades em negociação;
- aluguel e ponto comercial;
- volume de receitas por clínica e onde elas são manipuladas hoje;
- vendas, prazos e satisfação de clientes dos concorrentes.
