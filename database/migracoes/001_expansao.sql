-- Evolução do esquema: expansão, comparativo de redes e indicadores.
--
-- Também roda sem efeito em bancos que receberam estas tabelas antes de existir o
-- controle de migrações. Nenhum dado existente é apagado.

-- Dados do IBGE por município. NULL significa "não divulgado", nunca zero.
CREATE TABLE IF NOT EXISTS municipios (
    codigo          INTEGER PRIMARY KEY,
    nome            TEXT NOT NULL,
    uf              TEXT NOT NULL CHECK (uf ~ '^[A-Z]{2}$'),
    regiao_imediata TEXT NOT NULL,
    populacao       INTEGER CHECK (populacao >= 0),
    pib_mil_reais   BIGINT,
    clinicas        INTEGER CHECK (clinicas >= 0),
    clinicas_antes  INTEGER CHECK (clinicas_antes >= 0),
    ano_clinicas    INTEGER,
    ano_antes       INTEGER,
    atualizado_em   TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Redes comparadas, inclusive a própria.
CREATE TABLE IF NOT EXISTS redes (
    nome                TEXT PRIMARY KEY,
    propria             BOOLEAN NOT NULL DEFAULT FALSE,
    -- Primeira leitura da lista de unidades: antes dela não há como saber o que é novo.
    mapeada_desde       DATE,
    url_unidades        TEXT,
    -- Números informados pela própria rede ao Portal do Franchising.
    unidades_declaradas INTEGER,
    investimento_minimo INTEGER,
    declarado_em        DATE,
    url_perfil          TEXT
);

CREATE TABLE IF NOT EXISTS unidades (
    id             BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    rede           TEXT NOT NULL REFERENCES redes (nome) ON DELETE CASCADE,
    chave          TEXT NOT NULL,
    nome           TEXT NOT NULL,
    -- NULL: exterior ou cidade que não pôde ser identificada com segurança.
    municipio      INTEGER REFERENCES municipios (codigo),
    -- 'removida' = deixou de aparecer no site; não prova que a loja fechou.
    situacao       TEXT NOT NULL CHECK (situacao IN ('aberta', 'anunciada', 'removida')),
    primeira_vista DATE NOT NULL DEFAULT CURRENT_DATE,
    ultima_vista   DATE NOT NULL DEFAULT CURRENT_DATE,
    UNIQUE (rede, chave)
);
CREATE INDEX IF NOT EXISTS idx_unidades_municipio ON unidades (municipio);

CREATE TABLE IF NOT EXISTS indicadores (
    nome  TEXT NOT NULL,
    data  DATE NOT NULL,
    valor NUMERIC NOT NULL,
    PRIMARY KEY (nome, data)
);

-- Novo tema: fórmulas em desenvolvimento (pesquisas e patentes).
ALTER TABLE fontes DROP CONSTRAINT IF EXISTS fontes_categoria_check;
ALTER TABLE fontes ADD CONSTRAINT fontes_categoria_check
    CHECK (categoria IN ('concorrencia', 'regulatorio', 'propriedade_intelectual',
                         'suprimentos', 'mercado', 'desenvolvimento'));
ALTER TABLE eventos DROP CONSTRAINT IF EXISTS eventos_categoria_check;
ALTER TABLE eventos ADD CONSTRAINT eventos_categoria_check
    CHECK (categoria IN ('concorrencia', 'regulatorio', 'propriedade_intelectual',
                         'suprimentos', 'mercado', 'desenvolvimento'));

-- Grau de certeza de cada conclusão. NULL em análises anteriores a esta versão.
ALTER TABLE insights ADD COLUMN IF NOT EXISTS confianca TEXT
    CHECK (confianca IN ('fato', 'indicio', 'hipotese'));
