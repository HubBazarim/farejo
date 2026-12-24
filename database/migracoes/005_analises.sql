-- Análises: fato, interpretação e hipótese em campos separados, e as sete áreas da empresa.
--
-- Aplicada uma única vez, em uma só transação: se algo falhar, nada muda.
-- As colunas aceitam vazio porque análises antigas não têm esses campos; a importação os exige.

ALTER TABLE insights
    -- Fato, segundo a fonte. 'o_que_mudou' passa a ser a diferença em relação a antes.
    ADD COLUMN o_que_aconteceu TEXT,
    ADD COLUMN envolvidos      TEXT[] NOT NULL DEFAULT '{}',
    ADD COLUMN oportunidade    TEXT,
    ADD COLUMN ameaca          TEXT,
    -- O que ainda precisa ser confirmado.
    ADD COLUMN hipotese        TEXT;

ALTER TABLE insights DROP CONSTRAINT insights_area_dona_check;
ALTER TABLE insights ADD CONSTRAINT insights_area_dona_check
    CHECK (area_dona IN ('expansao', 'comercial', 'marketing', 'pd', 'suprimentos',
                         'regulatorio', 'estrategia'));
