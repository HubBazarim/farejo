-- Quantas publicações foram lidas, e não só as guardadas.
--
-- Aplicada uma única vez, em uma só transação: se algo falhar, nada muda.
-- Nenhum dado existente é alterado.

-- NULL: a leitura é anterior a esta contagem, ou a fonte não entrega uma lista completa.
ALTER TABLE execucoes
    ADD COLUMN itens_lidos INTEGER,
    ADD CONSTRAINT execucoes_lidos_coerentes CHECK (itens_lidos >= itens_encontrados);

-- Cada publicação vista no canal de uma empresa, mesmo a que o filtro não guarda.
-- Só a data e um resumo do endereço: basta para contar a frequência, sem copiar o texto.
CREATE TABLE publicacoes (
    fonte_id     BIGINT NOT NULL REFERENCES fontes (id) ON DELETE CASCADE,
    endereco     TEXT NOT NULL CHECK (endereco ~ '^[0-9a-f]{64}$'),
    publicado_em DATE NOT NULL,
    PRIMARY KEY (fonte_id, endereco)
);
