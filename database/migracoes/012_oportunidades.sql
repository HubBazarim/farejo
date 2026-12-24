-- O que a pessoa decidiu sobre cada oportunidade.
--
-- Aplicada uma única vez, em uma só transação: se algo falhar, nada muda.
-- As oportunidades são calculadas na hora, por regras. Aqui fica só o que alguém decidiu, com uma
-- cópia do sinal e da prova daquele dia: o sinal pode sumir depois, e a decisão continua explicada.

CREATE TABLE oportunidades (
    id          BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    -- De quem é a visão. NULL: setor inteiro, sem empresa escolhida.
    empresa     TEXT REFERENCES concorrentes (nome) ON UPDATE CASCADE,
    chave       TEXT NOT NULL CHECK (length(chave) BETWEEN 3 AND 200),
    regra       TEXT NOT NULL,
    situacao    TEXT NOT NULL CHECK (situacao IN ('avaliar', 'testar', 'feito', 'descartado')),
    nota        TEXT CHECK (length(nota) BETWEEN 1 AND 300),
    sinal       TEXT NOT NULL CHECK (btrim(sinal) <> ''),
    -- Lista de [rótulo, valor].
    prova       JSONB NOT NULL CHECK (jsonb_typeof(prova) = 'array'),
    acao        TEXT NOT NULL,
    destino     TEXT NOT NULL CHECK (destino LIKE '#%'),
    decidida_em TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE NULLS NOT DISTINCT (empresa, chave),
    CONSTRAINT descarte_tem_motivo CHECK (situacao <> 'descartado' OR nota IS NOT NULL)
);
CREATE TRIGGER historico_oportunidades AFTER UPDATE ON oportunidades FOR EACH ROW
    EXECUTE FUNCTION registrar_historico('id', 'situacao', 'nota');
