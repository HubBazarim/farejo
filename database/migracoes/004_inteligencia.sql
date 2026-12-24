-- Inteligência analítica: localização, temas, relevância, normas e tipo de evidência.
--
-- Aplicada uma única vez, em uma só transação: se algo falhar, nada muda.
-- Tudo aqui é calculado por regra escrita (docs/metodologia.md) e refeito a cada coleta.

-- 1. Municípios ---------------------------------------------------------------
-- Centro do território no mapa do IBGE, e não a sede: basta para distâncias em linha reta.
ALTER TABLE municipios
    ADD COLUMN latitude              NUMERIC(8, 5),
    ADD COLUMN longitude             NUMERIC(8, 5),
    -- Censo: variação média por ano entre 2010 e 2022, em %.
    ADD COLUMN crescimento_populacao NUMERIC(5, 2);

-- 2. Temas e relevância dos eventos -------------------------------------------
ALTER TABLE eventos
    ADD COLUMN relevancia         SMALLINT CHECK (relevancia BETWEEN 1 AND 5),
    -- Os critérios que formaram a nota, em texto.
    ADD COLUMN relevancia_motivos TEXT[] NOT NULL DEFAULT '{}',
    ADD COLUMN areas              TEXT[] NOT NULL DEFAULT '{}'
        CHECK (areas <@ ARRAY['expansao', 'comercial', 'marketing', 'pd', 'suprimentos',
                              'regulatorio', 'estrategia']);
CREATE INDEX idx_eventos_relevancia ON eventos (relevancia DESC);

CREATE TABLE evento_temas (
    evento_id BIGINT NOT NULL REFERENCES eventos (id) ON DELETE CASCADE,
    tema      TEXT NOT NULL,
    onde      TEXT NOT NULL CHECK (onde IN ('titulo', 'texto')),
    PRIMARY KEY (evento_id, tema)
);
CREATE INDEX idx_evento_temas_tema ON evento_temas (tema);

-- Desde quando a fonte foi lida sem lacunas. Sem isso, um tema pareceria "novo" só porque
-- o site não mostra as notícias mais antigas.
ALTER TABLE fontes ADD COLUMN cobertura_desde DATE;
UPDATE fontes f SET cobertura_desde = (
    SELECT min(publicado_em AT TIME ZONE 'UTC')::date FROM eventos e
    WHERE e.fonte_id = f.id AND e.tipo = 'acontecimento');

-- 3. Ligação de marcas e patentes ---------------------------------------------
-- 'titular': o dono do processo tem o mesmo nome de um registro do MAPA.
ALTER TABLE evento_empresas DROP CONSTRAINT evento_empresas_motivo_check;
ALTER TABLE evento_empresas ADD CONSTRAINT evento_empresas_motivo_check
    CHECK (motivo IN ('fonte', 'citacao', 'titular'));
ALTER TABLE evento_cidades DROP CONSTRAINT evento_cidades_motivo_check;
ALTER TABLE evento_cidades ADD CONSTRAINT evento_cidades_motivo_check
    CHECK (motivo IN ('unidade', 'citacao', 'titular'));

-- 4. Situação normativa ---------------------------------------------------------
ALTER TABLE documentos
    -- Por que a natureza e a situação foram definidas assim.
    ADD COLUMN regra          TEXT,
    -- O que a própria fonte informa. Separado do que é deduzido, para refazer a dedução.
    ADD COLUMN natureza_fonte TEXT,
    ADD COLUMN prazo_fonte    DATE,
    ADD COLUMN revogado_por   BIGINT REFERENCES eventos (id) ON DELETE SET NULL,
    -- Outros documentos que este declara sem efeito, estejam ou não na base.
    ADD COLUMN revoga         TEXT[] NOT NULL DEFAULT '{}';
UPDATE documentos SET natureza_fonte = nullif(natureza, 'nao_identificada'),
                      prazo_fonte = prazo_em;
-- A primeira classificação preenche o que faltava; não é uma mudança.
DROP TRIGGER historico_documentos ON documentos;
CREATE TRIGGER historico_documentos AFTER UPDATE ON documentos FOR EACH ROW
    WHEN (OLD.regra IS NOT NULL)
    EXECUTE FUNCTION registrar_historico('evento_id', 'numero', 'vigencia_em', 'natureza',
                                         'situacao', 'prazo_em');

-- Portarias, instruções normativas, leis e decretos citados nos documentos oficiais.
CREATE TABLE normas (
    id        BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tipo      TEXT NOT NULL,
    numero    INTEGER NOT NULL,
    ano       SMALLINT NOT NULL,
    situacao  TEXT NOT NULL DEFAULT 'nao_identificada'
              CHECK (situacao IN ('publicada', 'revogada', 'nao_identificada')),
    -- Trecho e documento que sustentam a situação.
    evidencia TEXT,
    evidencia_evento BIGINT REFERENCES eventos (id) ON DELETE SET NULL,
    UNIQUE (tipo, numero, ano)
);
CREATE TRIGGER historico_normas AFTER UPDATE ON normas FOR EACH ROW
    EXECUTE FUNCTION registrar_historico('id', 'situacao');

CREATE TABLE documento_normas (
    evento_id BIGINT NOT NULL REFERENCES documentos (evento_id) ON DELETE CASCADE,
    norma_id  BIGINT NOT NULL REFERENCES normas (id),
    PRIMARY KEY (evento_id, norma_id)
);

-- 5. Tipo de evidência dos estudos ----------------------------------------------
ALTER TABLE estudos
    ADD COLUMN evidencia TEXT NOT NULL DEFAULT 'nao_identificada'
        CHECK (evidencia IN ('preliminar', 'experimental', 'clinico', 'revisao', 'consolidada',
                             'nao_identificada')),
    ADD COLUMN evidencia_regra TEXT,
    ADD COLUMN especies TEXT[] NOT NULL DEFAULT '{}';

-- 6. Correção: nomes gravados com códigos de endereço -----------------------------
-- "Acepromazine%20maleate" e "Amikacin%7cketoconazole" passam a "Acepromazine maleate" e
-- "Amikacin + ketoconazole". O erro era da leitura, não da empresa: por isso não vira histórico.
ALTER TABLE produtos DISABLE TRIGGER historico_produtos;
UPDATE produtos p SET
    nome = n.nome, chave = btrim(regexp_replace(lower(n.nome), '[^a-z0-9+]+', ' ', 'g'))
FROM (
    SELECT id, replace(regexp_replace(replace(nome, '%7c', ' + '), '%2c(%20)?', ', ', 'g'),
                       '%20', ' ') AS nome
    FROM produtos WHERE grupo = 'substancia' AND nome LIKE '%\%%'
) n
WHERE n.id = p.id;
ALTER TABLE produtos ENABLE TRIGGER historico_produtos;
