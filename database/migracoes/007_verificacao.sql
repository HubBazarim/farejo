-- Verificação feita por pessoas, itens repetidos por coleta e limitações dos estudos.
--
-- Aplicada uma única vez, em uma só transação: se algo falhar, nada muda.
-- Nenhum dado existente é alterado. Nas coletas anteriores, a contagem de repetidos fica vazia.

ALTER TABLE eventos
    ADD COLUMN validacao_nota TEXT CHECK (length(validacao_nota) BETWEEN 1 AND 300),
    ADD COLUMN validacao_em   TIMESTAMPTZ,
    ADD CONSTRAINT eventos_verificacao_coerente
        CHECK (validacao <> 'nao_verificado' OR (validacao_nota IS NULL AND validacao_em IS NULL));

-- A observação também entra no histórico.
DROP TRIGGER historico_eventos ON eventos;
CREATE TRIGGER historico_eventos AFTER UPDATE ON eventos FOR EACH ROW
    WHEN (OLD.tipo = 'acontecimento')
    EXECUTE FUNCTION registrar_historico('id', 'titulo', 'conteudo', 'publicado_em',
                                         'validacao', 'validacao_nota');

-- NULL: a coleta é anterior a esta contagem, ou a fonte traz tabelas, e não publicações.
ALTER TABLE execucoes
    ADD COLUMN itens_repetidos INTEGER CHECK (itens_repetidos >= 0),
    ADD CONSTRAINT execucoes_repetidos_coerentes
        CHECK (itens_novos + itens_repetidos <= itens_encontrados);
ALTER TABLE rodadas ADD COLUMN repetidos INTEGER CHECK (repetidos >= 0);

-- NULL: o resumo publicado não informa.
ALTER TABLE estudos ADD COLUMN limitacoes TEXT;
