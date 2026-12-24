# Fontes

De onde vem cada dado, como mudar as fontes e o que elas não mostram.

## O que cada fonte traz

| Fonte | O que traz |
|---|---|
| IBGE | Estabelecimentos veterinários, população, PIB e renda por município (renovado a cada 30 dias) |
| MAPA, registros | Quem pode manipular produtos veterinários no Brasil, com cidade e situação |
| Minha Receita | Atividade econômica, abertura e porte de cada CNPJ registrado no MAPA |
| Catálogos | Formas farmacêuticas de quatro redes, produtos com preço da Up + Vet e da loja da Vet Fórmula, e substâncias da Wedgewood |
| Listas de unidades | Fórmula Animal, DrogaVET, Up + Vet e Vet Fórmula |
| Portal do Franchising | Unidades e investimento declarados por cinco redes, e notícias do setor pet |
| Banco Central | Dólar oficial dos últimos 400 dias, inflação e juros |
| Comex Stat | Importação mensal de cápsulas vazias, vitaminas, hormônios, antibióticos e vacinas veterinárias |
| Sindan e ABF | Faturamento da saúde animal e das franquias, estimado pelas entidades |
| Páginas de franquia e apresentação | O trecho de antes e o de depois, quando a empresa muda o texto. São 13 páginas de 8 empresas |
| Sites de concorrentes | Páginas novas de DrogaVET e Mixlab; aviso de recall da Wedgewood |
| PubMed | Estudos sobre fórmulas manipuladas e transdérmicas para animais |
| INPI, patentes | Medicamentos de uso animal, sem as de ração, nas últimas oito edições da revista |
| Imprensa dos EUA | dvm360 e Today's Veterinary Business, filtrados por palavra-chave |
| MAPA, normas | Ofícios e memorandos com o texto do PDF, consultas públicas com prazo e propostas de norma |
| FDA | Alertas e recalls que citam animais, manipulação ou os concorrentes dos EUA |
| Federal Register | Guias, propostas e consultas da FDA sobre medicamento animal, insumos e uso fora da bula, com prazo |
| openFDA | Recalls da Wedgewood e da Mixlab; medicamentos em falta nos EUA |
| INPI, marcas | Marcas de concorrentes ou de manipulação veterinária na revista semanal |
| Blogs | Fórmula Animal, Tudodvet, Vet Fórmula e Farmafórmula |
| Portais | Panorama PetVet e Cães e Gatos, filtrados por palavra-chave; no segundo, também a busca pelo nome das empresas |

Para mudar fontes, concorrentes ou palavras-chave, edite `config/catalogo.json`. A mudança
vale na próxima coleta, sem reconstruir nada. Itens removidos são desativados, e os eventos
já coletados permanecem. Cada fonte aceita:

| Campo | Uso |
|---|---|
| `coletor` | `feed`, `busca`, `sitemap`, `pagina`, `mapa`, `openfda`, `inpi`, `patentes`, `pubmed`, `municipios`, `unidades`, `perfis`, `dolar`, `registros_mapa`, `cnpj`, `catalogo`, `consultas`, `atos`, `bcb`, `importacoes`, `sindan`, `abf` ou `escassez` |
| `palavras_chave` | Mantém só itens com ao menos uma das palavras (sem acentos ou caixa) |
| `palavras_excluidas` | Descarta itens com alguma dessas palavras no título |
| `so_titulo` | Procura as palavras só no título. Útil em blog de farmácia, em que todo texto fala em manipulação |
| `paginas` | Quantas páginas do feed ler (sites WordPress). Depois de um atraso, a coleta lê mais, até 12 |
| `buscas` | No coletor `busca`, os nomes a procurar no site |
| `partes` | No coletor `sitemap`, trecho do endereço dos mapas a ler, quando o site divide o mapa em vários |
| `concorrente` | Atribui todos os itens a uma empresa do catálogo |
| `origem` | `oficial`, `empresa`, `cientifica`, `imprensa` ou `setor` |
| `orgao` | Órgão responsável; abre uma ficha de documento para cada item |
| `pais` | `BR` (padrão), `US` ou `INT` |

`idade_maxima_dias` descarta itens antigos em todas as fontes. `temas` define os assuntos que
classificam os eventos e pesam na relevância: `nome`, `area`, `peso` (0 a 2), `termos` e, se
houver, `consequencia`. Mudar um tema vale também para os eventos já coletados.

## Farmácias registradas no MAPA

Cada registro recebe um tipo, o método usado e um grau de confiança:

| Tipo | Como é identificado | Confiança |
|---|---|---|
| Rede | O nome cita a marca | Alta se a rede lista loja na cidade; média nos outros casos |
| Veterinária | CNPJ de medicamento veterinário, ou nome ligado a animais | Alta pelo CNPJ; média pelo nome |
| Mista | CNPJ de farmácia de manipulação, ou nome de farmácia sem citar animais | Alta pelo CNPJ; baixa pelo nome |
| Indústria | CNPJ ou nome de indústria | Alta pelo CNPJ; média pelo nome |
| Não identificado | Nem o nome nem o CNPJ esclarecem | Baixa |

O CNPJ é consultado aos poucos, 240 por coleta, e vale por 180 dias. Farmácias do ramo vêm primeiro. Nomes que podem ser de
pessoas não são gravados, nem os sócios. A lista está em
<http://127.0.0.1:8010/api/estabelecimentos>, com filtros `uf`, `municipio` e `tipo`.

Se o site do MAPA sair do ar, baixe o arquivo em *dados.agricultura.gov.br* (conjunto SIPEAGRO,
estabelecimentos) e importe:

```powershell
docker compose cp arquivo.csv app:/tmp/mapa.csv
```

```powershell
docker compose exec app python -m src.estabelecimentos /tmp/mapa.csv
```

## Limites conhecidos

- **Verificação dos acontecimentos:** o Farejo não confere se a notícia é verdadeira nem compara versões de
  fontes diferentes. Tudo entra como “Não verificado”. Quem conferir registra a conclusão na ficha do
  acontecimento, no quadro *Verificação*.
- **Nomes de pessoas:** autores de estudos e donos de marcas e patentes aparecem como estão no PubMed e no INPI. São
  públicos, mas são dados pessoais: ao repassar uma planilha, a responsabilidade é de quem repassa. Nos registros de
  farmácias, nomes que podem ser de pessoas não são gravados.
- **Limitações dos estudos** só aparecem quando o resumo do PubMed as traz, o que é raro.
- **YouTube** exige uma chave do Google, que não foi configurada.
- **Tarifas de importação** não são acompanhadas.
- **Google Notícias ficou de fora.** Os termos do feed só permitem uso pessoal e não comercial.
- **DrogaVET** proíbe a leitura do feed no `robots.txt`; é usado o mapa do site, que é
  permitido. Quase todo o blog é sobre raças, por isso só entram páginas com termos de
  negócio ou de fórmula.
- **Wedgewood:** o aviso de recall não informa a data, e o catálogo não mostra preços.
- **Redes sociais** não são coletadas. Lançamentos divulgados só no Instagram não aparecem.
- **Estudos e patentes** são sinais iniciais, não indicação de uso clínico.
- **openFDA** publica recalls com atraso, depois da classificação pela FDA.
- **Federal Register:** os títulos e resumos vêm em inglês. O filtro olha só o título, e um documento
  com título genérico pode ficar de fora.
- **INPI:** o link do evento baixa a revista completa em ZIP; o número do processo está no
  título e pode ser consultado no site do INPI.
- **CNPJ:** o arquivo completo da Receita Federal não é usado, porque o `robots.txt` do servidor
  recusa robôs. A consulta é feita por registro do MAPA, na API aberta Minha Receita. Clínicas e
  farmácias sem registro no MAPA não aparecem.
- **Google Alerts** exige uma conta Google, e o `robots.txt` do Google recusa robôs. Por isso não
  vem ativado. Se decidir usar, crie o alerta com entrega por feed RSS e cadastre o endereço no
  catálogo com o coletor `feed`.
- **Preço de insumos:** não há fonte pública gratuita por fármaco. Dólar e importações são só
  indicadores, e as importações não separam uso humano de veterinário.
- **Preços de concorrentes:** só a linha própria da Up + Vet e a loja da Vet Fórmula mostram preço. Nenhum site informa se o
  produto está disponível. A página da Up + Vet sorteia os itens; por isso um produto só é dado
  como retirado depois de 14 dias sem aparecer.
- **Condições de franquia:** são o que cada rede diz de si, e cada uma calcula do seu jeito. Animal Farma, Animalia
  Farma, Roval Pet e Vet Fórmula não têm página de franquia lida; das três primeiras, há os números do Portal do
  Franchising, alguns de 2024.
- **Páginas vigiadas:** a página de franquia da Vet Fórmula não é lida, porque o `robots.txt` dela proíbe. A
  Animalia Farma também fica de fora: o site usa verificação contra robôs. Dela, da Animal Farma e da Roval
  Pet entram só os números do Portal do Franchising.
- **Medicamentos em falta** são os avisos dos EUA. Não provam falta no Brasil.
- **Diário Oficial e SISLEGIS** não são coletados: a busca do primeiro leva a uma página
  institucional, e o segundo pede login.
- **Mercado mundial de manipulação veterinária:** não há número público, gratuito e com método.
- **Fonte parada:** se um feed passa 180 dias sem publicar, a página *Fontes* avisa. É o caso do
  blog da Vet Fórmula, parado desde 29/09/2023.
- Se um site mudar de estrutura, a página *Fontes* mostra a falha, e as demais continuam. Quando
  só uma parte fica de fora, a fonte aparece com problema e o motivo, e a parte que faltou é
  tentada de novo na coleta seguinte.
