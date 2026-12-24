-- Resumo de cada matéria, feito na análise manual do Claude Pro.
--
-- Aplicada uma única vez, em uma só transação: se algo falhar, nada muda.
-- Nenhum dado existente é alterado.

-- Quanto do acontecimento foi no lote. Vem do sistema, e não da análise:
--   texto   a matéria ou o documento inteiro
--   trecho  só o começo, porque a fonte entrega um trecho ou o texto passou do limite
--   titulo  só o título
--   ficha   dados de um registro ou o resumo de um estudo, e não o documento
-- NULL: o lote é anterior a esta anotação.
ALTER TABLE lote_eventos
    ADD COLUMN leitura TEXT CHECK (leitura IN ('texto', 'trecho', 'titulo', 'ficha'));

CREATE TABLE resumos (
    briefing_id     BIGINT NOT NULL REFERENCES briefings (id) ON DELETE CASCADE,
    evento_id       BIGINT NOT NULL REFERENCES eventos (id) ON DELETE RESTRICT,
    resumo          TEXT NOT NULL CHECK (btrim(resumo) <> ''),
    por_que_importa TEXT NOT NULL CHECK (btrim(por_que_importa) <> ''),
    leitura         TEXT CHECK (leitura IN ('texto', 'trecho', 'titulo', 'ficha')),
    PRIMARY KEY (briefing_id, evento_id)
);
CREATE INDEX idx_resumos_evento ON resumos (evento_id);
