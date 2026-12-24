-- Anos que cada rede declara ao Portal do Franchising, para a ficha da empresa.
--
-- Aplicada uma única vez, em uma só transação: se algo falhar, nada muda.

ALTER TABLE redes
    ADD COLUMN fundada_em     SMALLINT CHECK (fundada_em BETWEEN 1800 AND 2100),
    ADD COLUMN franquia_desde SMALLINT CHECK (franquia_desde BETWEEN 1900 AND 2100),
    ADD COLUMN abf_desde      SMALLINT CHECK (abf_desde BETWEEN 1900 AND 2100);
