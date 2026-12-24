-- Páginas de franquia e de apresentação vigiadas, com o trecho de antes e o de depois.
--
-- Aplicada uma única vez, em uma só transação: se algo falhar, nada muda.

CREATE TABLE paginas (
    id         BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    empresa_id BIGINT NOT NULL REFERENCES concorrentes (id),
    tipo       TEXT NOT NULL CHECK (tipo IN ('franquia', 'apresentacao')),
    url        TEXT NOT NULL CHECK (url ~* '^https?://'),
    -- Texto da última leitura boa. É a base da próxima comparação.
    linhas     TEXT[] NOT NULL CHECK (cardinality(linhas) > 0),
    criada_em  TIMESTAMPTZ NOT NULL DEFAULT now(),
    lida_em    TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (empresa_id, tipo, url)
);

CREATE TABLE mudancas_pagina (
    id            BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    pagina_id     BIGINT NOT NULL REFERENCES paginas (id),
    percebida_em  TIMESTAMPTZ NOT NULL DEFAULT now(),
    -- Quando foi feita a leitura anterior: a mudança aconteceu entre as duas.
    comparada_com TIMESTAMPTZ NOT NULL,
    -- Lista de {antes, depois, perto}.
    trechos       JSONB NOT NULL CHECK (jsonb_typeof(trechos) = 'array'),
    -- Mudou preço, investimento, prazo ou outro número.
    valores       BOOLEAN NOT NULL,
    -- O mesmo do evento criado na coleta.
    hash_dedup    TEXT NOT NULL UNIQUE
);
CREATE INDEX idx_mudancas_pagina ON mudancas_pagina (pagina_id, percebida_em DESC);
