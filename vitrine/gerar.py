"""Monta a vitrine: uma cópia das telas com um retrato fixo dos dados, sem banco e sem servidor.

Com o Farejo no ar, na pasta do projeto:

    python vitrine/gerar.py ../farejo-vitrine

Com --telas no fim, refaz só as telas e mantém os dados da última montagem.

1. Copia o banco para outro, temporário, e trabalha só nele (vitrine/dados.py).
2. Tira textos de terceiros, nomes de pessoas e o que foi registrado por quem usa.
3. Copia as telas e troca o que depende do servidor.

Nada é publicado aqui. Se uma tela mudar e uma troca deixar de encaixar, a montagem para.
"""

import base64
import json
import re
import shutil
import subprocess
import sys
from datetime import date, datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
COMPOSE = ["docker", "compose", "-f", str(RAIZ / "docker-compose.yml")]
CODIGO = "https://github.com/HubBazarim/farejo"
NOME = "Farejo Vet"
ENDERECO = "https://farejo-vet.vercel.app"
# Endereços anteriores, que levam ao novo.
ENDERECOS_ANTIGOS = ["farejo-vitrine.vercel.app"]
TITULO = f"{NOME}: mercado de farmácias de manipulação veterinária"
DESCRICAO = ("Dados públicos sobre farmácias de manipulação veterinária no Brasil: redes e franquias, lojas por cidade,"
             " cidades para expandir, regras do MAPA e tendências.")

APAGAR = 'psql -q -U "$POSTGRES_USER" -d postgres -c "DROP DATABASE IF EXISTS farejo_vitrine WITH (FORCE)"'
COPIAR = (f'{APAGAR} && createdb -U "$POSTGRES_USER" farejo_vitrine && pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB"'
          ' | psql -q -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d farejo_vitrine > /dev/null')

# Arquivo da tela: trechos trocados. Cada um precisa aparecer exatamente uma vez.
SO_INSTALADO = "Essa leitura vem da análise no Claude, que fica só no Farejo instalado."
TROCAS = {
    "index.html": [
        ("<title>Farejo</title>", f'<title>{TITULO}</title>\n  <meta name="description" content="{DESCRICAO}">\n'
         f'  <link rel="canonical" href="{ENDERECO}/">\n  <meta property="og:type" content="website">\n'
         f'  <meta property="og:locale" content="pt_BR">\n  <meta property="og:url" content="{ENDERECO}/">\n'
         f'  <meta property="og:title" content="{TITULO}">\n  <meta property="og:description" content="{DESCRICAO}">'),
        ("<span>Farejo</span>", f"<span>{NOME}</span>"),
        ('<link rel="stylesheet" href="estilo.css">', '<link rel="stylesheet" href="estilo.css">\n'
         '  <link rel="stylesheet" href="vitrine.css">'),
        ('      <header class="cabecalho">', '      <p class="demonstracao"><strong>Demonstração.</strong> Dados públicos coletados em'
         ' {coleta}; prazos contados em {geracao}. Nada aqui se atualiza nem é gravado.</p>\n      <header class="cabecalho">'),
        ('id="exportar-semana" type="button"', 'id="exportar-semana" type="button" hidden'),
        ('<button class="botao" id="coletar" type="button">Coletar agora</button>',
         f'<button id="coletar" type="button" hidden></button>\n        <a class="botao instalar" href="{CODIGO}" target="_blank"'
         ' rel="noopener noreferrer">Instalar o Farejo</a>'),
    ],
    "app.js": [
        ('"Verifique o Docker"', '"Recarregue a página"'),
        ("Recarregue a página. Se o problema continuar, veja se o Docker está em execução.", "Recarregue a página."),
    ],
    "js/base.js": [
        ("// Utilitários, nomes e formatos usados por todas as telas.",
         'import { responder } from "./vitrine.js";\n\n// Utilitários, nomes e formatos usados por todas as telas.'),
    ],
    "js/arquivos.js": [
        ("export function botaoArquivo(texto, caminho, principal = false) {",
         "export function botaoArquivo() { return null; }\n\nfunction desligado(texto, caminho, principal = false) {"),
    ],
    "js/destinos.js": [
        ('  ["Onde baixo as planilhas?", "Todas, prontas para o Google Planilhas", "#relatorios?aba=planilhas"],\n', ""),
        ('  ["Vagas", "Concorrentes", "#concorrencia?aba=vagas", "emprego contratacao"],\n', ""),
        ('["Análise no Claude Pro", "Análises",', '["Análise no Claude", "Análises",'),
        ('  ["Briefings", "Relatórios", "#relatorios", "reuniao resumo"],\n', ""),
        ('  ["Comparar briefings", "Relatórios", "#relatorios?aba=comparar", "antes depois"],\n', ""),
        ('["Planilhas", "Relatórios",', '["Planilha de exemplo", "Relatórios",'),
        ('  ["Lotes exportados", "Relatórios", "#relatorios?aba=lotes", "arquivos enviados"],\n', ""),
        ('"empresa preferencias backup"', '"empresa preferencias"'),
    ],
    "js/telas/visao.js": [
        ('import { botaoArquivo } from "../arquivos.js";', 'import { botaoArquivo } from "../arquivos.js";\nimport { boasVindas } from "../vitrine-telas.js";'),
        ('    titulo("O mercado hoje",', '    boasVindas(),\n    titulo("O mercado hoje",'),
        ("vazio(`Essa leitura vem da análise no Claude Pro, e nenhuma foi importada ${briefings.length ? \"para esta visão\""
         " : \"ainda\"}. Exporte o lote da semana, analise e traga a resposta.`,", f'vazio("{SO_INSTALADO}",'),
        ('href: "#analises" }, "Abrir as análises")', 'href: "#analises" }, "Ver como funciona")'),
    ],
    "js/telas/oportunidades.js": [
        ("O Farejo mostra a prova e sugere o próximo passo; quem decide é você.",
         "O Farejo mostra a prova e sugere o próximo passo. No Farejo instalado, você registra a decisão."),
        ('    abas("oportunidades", aba, itens),\n', ""),
        ("Decidido em ${dataHora(item.decidida_em)}`)),\n    decisao(item));",
         "Decidido em ${dataHora(item.decidida_em)}`)));"),
    ],
    "js/telas/concorrencia.js": [
        (', ["vagas", "Vagas"]];', "];"),
        ("Pontos fortes e como responder aparecem quando uma análise importada tratar desta empresa.", SO_INSTALADO),
        ('href: "#analises" }, "Abrir as análises")', 'href: "#analises" }, "Ver como funciona")'),
    ],
    "js/telas/marketing.js": [
        ("Entender mensagem e posicionamento exige leitura. Essa parte aparece quando uma análise do Claude Pro tratar de um concorrente.",
         SO_INSTALADO),
        ('href: "#analises" }, "Abrir as análises")', 'href: "#analises" }, "Ver como funciona")'),
    ],
    "js/telas/expansao.js": [
        ("linhas: f.registros.map((x) => [[x.nome,", 'linhas: f.registros.map((x) => [[x.nome ?? "Nome não mostrado aqui",'),
    ],
    "js/telas/portfolio.js": [
        ('p.titulares ?? "Não informado"', 'p.titulares ?? "Não mostrado aqui"'),
    ],
    "js/telas/eventos.js": [
        ('el("article", { class: "evento" }, caixa,', 'el("article", { class: "evento" },'),
        (', el("label", {}, todos, "Selecionar os exibidos")', ""),
        ('    campo("Enviado para análise", "situacao", [["", "Todos"], ["novos", "Ainda não"], ["exportados", "Já enviado"]]),\n', ""),
        ('    campo("Verificação", "validacao", [["", "Todos, menos descartados"], ...Object.entries(VALIDACOES)]),\n', ""),
        ('"A fonte só traz o título."', '"A demonstração não reproduz o texto. Use “Abrir na fonte” para ler no site original."'),
        ('dado("Limitações do estudo", s.limitacoes ?? "O resumo não informa. Veja o texto completo antes de usar o resultado."),', ""),
        ('        e.tipo === "acontecimento" && verificacao(e),\n', ""),
        ('dado("Atualizado em", e.atualizado_em && dataHora(e.atualizado_em)),\n            dado("Enviado para análise",'
         ' e.exportado_em ? dataHora(e.exportado_em) : "Ainda não")),', 'dado("Atualizado em", e.atualizado_em && dataHora(e.atualizado_em))),'),
        ("Nenhuma análise importada trata deste acontecimento.", SO_INSTALADO),
    ],
    "js/telas/analises.js": [
        ('import { minha } from "../empresa.js";', 'import { minha } from "../empresa.js";\nimport { comoAnalisar } from "../vitrine-telas.js";'),
        ('["claude", "Análise no Claude Pro"]', '["claude", "Análise no Claude"]'),
        ("{ claude, tendencias, economia }[aba]", "{ claude: comoAnalisar, tendencias, economia }[aba]"),
    ],
    "js/telas/relatorios.js": [
        ('import { visaoDe } from "../empresa.js";', 'import { visaoDe } from "../empresa.js";\nimport { planilhaDeExemplo } from "../vitrine-telas.js";'),
        ('[["briefings", "Briefings"], ["comparar", "Comparar briefings"], ["planilhas", "Planilhas"], ["lotes", "Lotes exportados"],',
         '[["planilhas", "Planilha de exemplo"],'),
        ("{ briefings, comparar, planilhas, lotes, historico }[aba]", "{ planilhas: planilhaDeExemplo, historico }[aba]"),
        ("Leituras prontas para reunião, arquivos já enviados e tudo o que mudou.", "Uma planilha para baixar e o que mudou desde o início do acompanhamento."),
        (" As verificações feitas por você e a troca de empresa também aparecem aqui.", ""),
    ],
    "js/telas/empresa.js": [
        ("Uma empresa nova entra pelo arquivo config/catalogo.json, com o blog ou o mapa do site dela.",
         "A demonstração traz só as redes com lista pública de lojas. No Farejo instalado há outras, e uma nova entra pelo arquivo config/catalogo.json."),
        ("A lista de lojas e as formas farmacêuticas pedem mais: alguém precisa programar um leitor para aquele site. Enquanto isso, escolha ver o setor inteiro.",
         "A lista de lojas e as formas farmacêuticas pedem mais: alguém precisa programar um leitor para aquele site."),
        ('"Refazendo as notas…"', '"Trocando…"'),
    ],
    "js/telas/operacao.js": [
        ("De onde vêm os dados, como foi a última leitura, o que entrou e o que ainda não é confiável.",
         "De onde vêm os dados, como foi a leitura do dia da coleta e o que ainda não é confiável."),
        ("A sua empresa, as preferências deste navegador e o que está definido para as coletas.",
         "O ponto de vista, as preferências deste navegador e o que o Farejo procura."),
        ("Trocar não apaga nada: as análises antigas continuam com a empresa da época.", "A escolha vale só neste navegador."),
        ('const [c, op, fontes, banco] = await Promise.all([api("catalogo"), api("operacao"), api("fontes"),\n    fetch("/health/db")'
         '.then((r) => r.json()).catch(() => ({ status: "erro", mensagem: "Sem resposta." }))]);', 'const c = await api("catalogo");'),
        ("Para mudar empresas, fontes ou temas, edite esse arquivo e faça uma nova coleta.", "No Farejo instalado, esse arquivo pode ser editado."),
    ],
}
# Trechos longos: do começo ao fim (sem incluir o fim).
CORTES = {
    "js/base.js": ("  const opcoes = corpo === undefined ? {} : {", "}\n\nexport function avisar(", "  return responder(caminho, corpo);\n"),
    "js/telas/operacao.js": ('      painel({\n        nome: "Estado do sistema"', '      painel({\n        nome: "Empresas acompanhadas"', ""),
}

ESTILO = """/* Só da vitrine. */
.demonstracao { padding: 9px 28px; background: var(--mata); color: var(--mata-texto); font-size: .88rem; }
.demonstracao strong { font-weight: 600; }
.boas-vindas { display: flex; align-items: center; justify-content: space-between; gap: 20px 40px; margin-bottom: 26px; padding: 20px 24px; border-radius: var(--raio); background: var(--osso); color: var(--mata); }
.boas-vindas h2 { font-size: 1.3rem; }
.boas-vindas p { max-width: 78ch; margin-top: 6px; }
.boas-vindas-acoes { display: flex; flex: none; gap: 10px; }
.boas-vindas .botao { background: var(--mata); color: var(--mata-texto); }
.boas-vindas .botao:hover { background: var(--mata-clara); }
.boas-vindas .botao-secundario { border-color: var(--mata); background: transparent; color: var(--mata); }
.boas-vindas .botao-secundario:hover { background: #dfd3ba; }
.boas-vindas :focus-visible { outline-color: var(--mata); }
@media (max-width: 1320px) { .boas-vindas-acoes { flex-direction: column; align-items: stretch; } .boas-vindas-acoes .botao { justify-content: center; } }
@media print { .boas-vindas { display: none; } }
@media screen and (min-width: 901px) { .evento { grid-template-columns: 92px minmax(0, 1fr) 210px; } }
@media screen and (min-width: 1181px) { .oportunidade { grid-template-columns: minmax(0, 1fr) minmax(0, 360px); } }
.menu-curto .demonstracao { padding-inline: 28px; }
@media screen and (max-width: 900px) {
  .demonstracao, .menu-curto .demonstracao { padding: 8px 12px; font-size: .8rem; }
  .cabecalho .instalar { display: none; }
  .boas-vindas { flex-direction: column; align-items: stretch; gap: 14px; margin-bottom: 18px; padding: 16px; }
}
@media print { .demonstracao { padding: 0 0 6px; background: none; color: inherit; } }
"""

CABECALHOS = {
    "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; object-src 'none'; base-uri 'none';"
                               " form-action 'self'; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    "Strict-Transport-Security": "max-age=63072000",
}


def no_banco(comando: str) -> None:
    subprocess.run([*COMPOSE, "exec", "-T", "db", "sh", "-c", comando], check=True, stdin=subprocess.DEVNULL)


def tirar_retrato() -> dict:
    no_banco(COPIAR)
    try:
        feito = subprocess.run([*COMPOSE, "run", "--rm", "--no-deps", "-T", "testes", "python", "-X", "utf8", "-"],
                               input=(RAIZ / "vitrine/dados.py").read_bytes(), stdout=subprocess.PIPE, check=False)
    finally:
        no_banco(APAGAR)
    if feito.returncode:
        raise SystemExit("O retrato não foi gerado. Veja a mensagem acima.")
    return json.loads(feito.stdout) | {"gerado_em": date.today().isoformat()}


def reler_retrato(destino: Path) -> dict:
    """O retrato da última montagem, para mudar só as telas."""
    pasta = destino / "public/retrato"
    return json.loads((pasta / "indice.json").read_text(encoding="utf-8")) | {
        "arquivos": {a.stem: a.read_text(encoding="utf-8") for a in pasta.glob("*.json") if a.stem != "indice"},
        "planilha": base64.b64encode((pasta / "farejo-expansao.xlsx").read_bytes()).decode()}


def trocar(nome: str, texto: str) -> str:
    texto = texto.replace("\r\n", "\n")
    for antes, depois in TROCAS.get(nome, []):
        if texto.count(antes) != 1:
            raise SystemExit(f"{nome}: o trecho aparece {texto.count(antes)} vezes, e não uma: {antes[:90]}")
        texto = texto.replace(antes, depois)
    if nome in CORTES:
        inicio, fim, novo = CORTES[nome]
        if texto.count(inicio) != 1 or texto.count(fim) != 1:
            raise SystemExit(f"{nome}: o corte não encaixa mais.")
        texto = texto[:texto.index(inicio)] + novo + texto[texto.index(fim):]
    return texto


def montar(destino: Path, retrato: dict) -> None:
    pasta = destino / "public"
    if pasta.exists():
        # Só apaga o que este programa montou antes.
        if not (pasta / "retrato/indice.json").exists():
            raise SystemExit(f"{pasta} já existe e não é uma vitrine. Escolha outra pasta.")
        shutil.rmtree(pasta)
    datas = {nome: datetime.fromisoformat(retrato[campo]).strftime("%d/%m/%Y")
             for nome, campo in (("coleta", "coletado_em"), ("geracao", "gerado_em"))}

    def datar(texto: str) -> str:
        return re.sub(r"\{(coleta|geracao)\}", lambda m: datas[m[1]], texto)

    origem = RAIZ / "src/static"
    for arquivo in (a for a in origem.rglob("*") if a.is_file()):
        nome = arquivo.relative_to(origem).as_posix()
        novo = pasta / nome
        novo.parent.mkdir(parents=True, exist_ok=True)
        if nome not in TROCAS:
            shutil.copyfile(arquivo, novo)
            continue
        texto = trocar(nome, arquivo.read_text(encoding="utf-8"))
        if nome == "index.html":
            texto = datar(texto)
        novo.write_text(texto, encoding="utf-8", newline="\n")
    shutil.copyfile(RAIZ / "vitrine/vitrine.js", pasta / "js/vitrine.js")
    (pasta / "js/vitrine-telas.js").write_text(
        datar((RAIZ / "vitrine/telas.js").read_text(encoding="utf-8")), encoding="utf-8", newline="\n")
    shutil.copyfile(RAIZ / "LICENSE", pasta / "LICENSE.txt")
    (pasta / "vitrine.css").write_text(ESTILO, encoding="utf-8", newline="\n")
    (pasta / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {ENDERECO}/sitemap.xml\n", encoding="utf-8",
                                      newline="\n")
    (pasta / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f"  <url><loc>{ENDERECO}/</loc><lastmod>{retrato['gerado_em']}</lastmod></url>\n</urlset>\n",
        encoding="utf-8", newline="\n")

    pasta_retrato = pasta / "retrato"
    pasta_retrato.mkdir()
    for nome, texto in retrato["arquivos"].items():
        (pasta_retrato / f"{nome}.json").write_text(texto, encoding="utf-8", newline="\n")
    (pasta_retrato / "indice.json").write_text(json.dumps(
        {campo: retrato[campo] for campo in ("coletado_em", "gerado_em", "visoes")}, ensure_ascii=False), encoding="utf-8")
    (pasta_retrato / "farejo-expansao.xlsx").write_bytes(base64.b64decode(retrato["planilha"]))

    def regra(caminho: str, valores: dict) -> dict:
        return {"source": caminho, "headers": [{"key": k, "value": v} for k, v in valores.items()]}

    (destino / "vercel.json").write_text(json.dumps({
        "$schema": "https://openapi.vercel.sh/vercel.json",
        "framework": None, "buildCommand": None, "installCommand": None, "outputDirectory": "public",
        "redirects": [{"source": "/:caminho*", "has": [{"type": "host", "value": antigo}],
                       "destination": f"{ENDERECO}/:caminho*", "permanent": True} for antigo in ENDERECOS_ANTIGOS],
        "headers": [regra("/(.*)", CABECALHOS),
                    # O nome do arquivo muda junto com o conteúdo.
                    regra("/retrato/([0-9a-f]{16}).json", {"Cache-Control": "public, max-age=31536000, immutable"})],
    }, indent=2), encoding="utf-8", newline="\n")
    print(f"Vitrine montada em {destino}, com {len(retrato['arquivos'])} arquivos de dados.")


if __name__ == "__main__":
    if len(sys.argv) not in (2, 3) or sys.argv[2:] not in ([], ["--telas"]):
        raise SystemExit("Uso: python vitrine/gerar.py <pasta de saída> [--telas]")
    saida = Path(sys.argv[1]).resolve()
    montar(saida, reler_retrato(saida) if sys.argv[2:] else tirar_retrato())
