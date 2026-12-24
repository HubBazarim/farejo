-- Farejo: esquema inicial (6 tabelas).
--
-- O PostgreSQL executa este arquivo SOMENTE quando o volume está vazio.
-- Alterá-lo depois não modifica um banco já criado.

BEGIN;

-- 1. Concorrentes monitorados.
CREATE TABLE concorrentes (
    id          BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    nome        TEXT NOT NULL UNIQUE CHECK (btrim(nome) <> ''),
    tipo        TEXT NOT NULL
                CHECK (tipo IN ('franquia', 'farmacia_local', 'referencia_global', 'outro')),
    site        TEXT CHECK (site ~* '^https?://'),
    observacoes TEXT,
    ativo       BOOLEAN NOT NULL DEFAULT TRUE,
    criado_em   TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- 2. Fontes públicas de informação.
-- concorrente_id é preenchido quando a fonte pertence a um concorrente.
CREATE TABLE fontes (
    id             BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    concorrente_id BIGINT REFERENCES concorrentes (id) ON DELETE SET NULL,
    nome           TEXT NOT NULL UNIQUE CHECK (btrim(nome) <> ''),
    url            TEXT NOT NULL UNIQUE CHECK (url ~* '^https?://'),
    formato        TEXT NOT NULL
                   CHECK (formato IN ('rss', 'html', 'xml', 'pdf', 'csv', 'json')),
    categoria      TEXT NOT NULL
                   CHECK (categoria IN ('concorrencia', 'regulatorio', 'propriedade_intelectual',
                                        'suprimentos', 'mercado')),
    ativa          BOOLEAN NOT NULL DEFAULT TRUE,
    criado_em      TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- 3. Histórico de coletas, exportações e importações.
CREATE TABLE execucoes (
    id                BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    fonte_id          BIGINT REFERENCES fontes (id) ON DELETE SET NULL,
    tipo              TEXT NOT NULL CHECK (tipo IN ('coleta', 'exportacao', 'importacao')),
    status            TEXT NOT NULL DEFAULT 'em_andamento'
                      CHECK (status IN ('em_andamento', 'sucesso', 'parcial', 'falha')),
    iniciada_em       TIMESTAMPTZ NOT NULL DEFAULT now(),
    finalizada_em     TIMESTAMPTZ,
    itens_encontrados INTEGER NOT NULL DEFAULT 0 CHECK (itens_encontrados >= 0),
    itens_novos       INTEGER NOT NULL DEFAULT 0 CHECK (itens_novos >= 0),
    mensagem_erro     TEXT,
    CONSTRAINT execucoes_itens_coerentes CHECK (itens_novos <= itens_encontrados),
    CONSTRAINT execucoes_periodo_valido CHECK (finalizada_em >= iniciada_em),
    CONSTRAINT execucoes_status_coerente
        CHECK ((status = 'em_andamento') = (finalizada_em IS NULL))
);

-- 4. Acontecimentos coletados. Fonte e URL são obrigatórias (rastreabilidade).
CREATE TABLE eventos (
    id             BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    fonte_id       BIGINT NOT NULL REFERENCES fontes (id) ON DELETE RESTRICT,
    concorrente_id BIGINT REFERENCES concorrentes (id) ON DELETE SET NULL,
    execucao_id    BIGINT REFERENCES execucoes (id) ON DELETE SET NULL,
    titulo         TEXT NOT NULL CHECK (btrim(titulo) <> ''),
    conteudo       TEXT,
    url            TEXT NOT NULL CHECK (url ~* '^https?://'),
    categoria      TEXT NOT NULL
                   CHECK (categoria IN ('concorrencia', 'regulatorio', 'propriedade_intelectual',
                                        'suprimentos', 'mercado')),
    -- SHA-256 em hexadecimal minúsculo do item normalizado; impede duplicatas.
    hash_dedup     TEXT NOT NULL UNIQUE CHECK (hash_dedup ~ '^[0-9a-f]{64}$'),
    -- NULL quando a fonte não informa a data; nunca deve ser estimada.
    publicado_em   TIMESTAMPTZ,
    coletado_em    TIMESTAMPTZ NOT NULL DEFAULT now(),
    -- NULL enquanto o evento não tiver entrado em um lote Markdown.
    exportado_em   TIMESTAMPTZ
);

-- 5. Briefings devolvidos pelo Claude Pro e importados pelo usuário.
CREATE TABLE briefings (
    id              BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    execucao_id     BIGINT REFERENCES execucoes (id) ON DELETE SET NULL,
    titulo          TEXT NOT NULL CHECK (btrim(titulo) <> ''),
    periodo_inicio  DATE NOT NULL,
    periodo_fim     DATE NOT NULL,
    conteudo_md     TEXT NOT NULL CHECK (btrim(conteudo_md) <> ''),
    -- JSON recebido, com todos os campos, para auditoria.
    json_original   JSONB NOT NULL CHECK (jsonb_typeof(json_original) = 'object'),
    -- SHA-256 do arquivo importado; impede importar o mesmo resultado duas vezes.
    hash_importacao TEXT NOT NULL UNIQUE CHECK (hash_importacao ~ '^[0-9a-f]{64}$'),
    importado_em    TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT briefings_periodo_valido CHECK (periodo_fim >= periodo_inicio)
);

-- 6. Análises de um briefing:
-- o que mudou -> por que importa -> área dona -> ação.
CREATE TABLE insights (
    id               BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    briefing_id      BIGINT NOT NULL REFERENCES briefings (id) ON DELETE CASCADE,
    -- Evidência principal: não existe insight sem evento registrado.
    evento_id        BIGINT NOT NULL REFERENCES eventos (id) ON DELETE RESTRICT,
    o_que_mudou      TEXT NOT NULL CHECK (btrim(o_que_mudou) <> ''),
    por_que_importa  TEXT NOT NULL CHECK (btrim(por_que_importa) <> ''),
    area_dona        TEXT NOT NULL
                     CHECK (area_dona IN ('expansao', 'comercial', 'pd', 'suprimentos', 'marketing')),
    acao_recomendada TEXT NOT NULL CHECK (btrim(acao_recomendada) <> ''),
    prioridade       TEXT NOT NULL DEFAULT 'media'
                     CHECK (prioridade IN ('alta', 'media', 'baixa')),
    -- Lista não vazia com as URLs de todas as fontes citadas na análise.
    referencias      JSONB NOT NULL
                     CHECK (CASE WHEN jsonb_typeof(referencias) = 'array'
                                 THEN jsonb_array_length(referencias) > 0
                                 ELSE FALSE END),
    criado_em        TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Índices. Chaves primárias e colunas UNIQUE já são indexadas.
CREATE INDEX idx_fontes_concorrente     ON fontes (concorrente_id);
CREATE INDEX idx_execucoes_fonte        ON execucoes (fonte_id);
CREATE INDEX idx_execucoes_iniciada     ON execucoes (iniciada_em DESC);
CREATE INDEX idx_eventos_fonte          ON eventos (fonte_id);
CREATE INDEX idx_eventos_concorrente    ON eventos (concorrente_id);
CREATE INDEX idx_eventos_execucao       ON eventos (execucao_id);
CREATE INDEX idx_eventos_publicado      ON eventos (publicado_em DESC);
CREATE INDEX idx_eventos_nao_exportados ON eventos (coletado_em) WHERE exportado_em IS NULL;
CREATE INDEX idx_briefings_execucao     ON briefings (execucao_id);
CREATE INDEX idx_briefings_periodo      ON briefings (periodo_fim DESC);
CREATE INDEX idx_insights_briefing      ON insights (briefing_id);
CREATE INDEX idx_insights_evento        ON insights (evento_id);

COMMIT;
