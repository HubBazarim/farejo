-- Operação: cada coleta e cada backup, com o resultado e se foi agendado ou manual.
--
-- Aplicada uma única vez, em uma só transação: se algo falhar, nada muda.
-- O registro começa agora. As coletas anteriores seguem em 'execucoes', uma linha por fonte.

CREATE TABLE rodadas (
    id            BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tipo          TEXT NOT NULL CHECK (tipo IN ('coleta', 'backup')),
    origem        TEXT NOT NULL DEFAULT 'manual' CHECK (origem IN ('manual', 'agendada')),
    status        TEXT NOT NULL DEFAULT 'em_andamento'
                  CHECK (status IN ('em_andamento', 'sucesso', 'parcial', 'falha')),
    iniciada_em   TIMESTAMPTZ NOT NULL DEFAULT now(),
    finalizada_em TIMESTAMPTZ,
    fontes        INTEGER CHECK (fontes >= 0),
    falhas        INTEGER CHECK (falhas BETWEEN 0 AND fontes),
    novos         INTEGER CHECK (novos >= 0),
    -- Nome do arquivo de backup ou motivo da falha.
    detalhe       TEXT,
    CONSTRAINT rodadas_status_coerente CHECK ((status = 'em_andamento') = (finalizada_em IS NULL))
);
CREATE INDEX idx_rodadas_tipo ON rodadas (tipo, id DESC);
