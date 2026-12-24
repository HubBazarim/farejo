-- Integridade dos dados: cadastro único de empresas, ligações, histórico e fichas.
--
-- Aplicada uma única vez, em uma só transação: se algo falhar, nada muda.

-- 1. Cadastro único de empresas ---------------------------------------------
-- 'concorrentes' passa a reunir todas as empresas acompanhadas, inclusive a própria.
-- 'redes' guarda só o que é específico de quem tem lojas.

ALTER TABLE concorrentes DROP CONSTRAINT concorrentes_tipo_check;
ALTER TABLE concorrentes ADD CONSTRAINT concorrentes_tipo_check
    CHECK (tipo IN ('propria', 'franquia', 'farmacia_local', 'referencia_global', 'outro'));

INSERT INTO concorrentes (nome, tipo)
SELECT nome, CASE WHEN propria THEN 'propria' ELSE 'outro' END FROM redes
ON CONFLICT (nome) DO NOTHING;

ALTER TABLE redes ADD CONSTRAINT redes_empresa_fkey
    FOREIGN KEY (nome) REFERENCES concorrentes (nome) ON UPDATE CASCADE;
-- Apagar uma rede não pode mais apagar as lojas dela.
ALTER TABLE unidades DROP CONSTRAINT unidades_rede_fkey;
ALTER TABLE unidades ADD CONSTRAINT unidades_rede_fkey
    FOREIGN KEY (rede) REFERENCES redes (nome) ON UPDATE CASCADE;

-- Dia em que a loja apareceu aberta. Difere de 'primeira_vista' se antes era "em breve".
ALTER TABLE unidades ADD COLUMN aberta_desde DATE;
UPDATE unidades SET aberta_desde = primeira_vista WHERE situacao = 'aberta';

-- 2. Procedência -------------------------------------------------------------

ALTER TABLE fontes
    ADD COLUMN metodo TEXT,
    ADD COLUMN origem TEXT
        CHECK (origem IN ('oficial', 'empresa', 'cientifica', 'imprensa', 'setor')),
    -- Órgão responsável, quando a fonte publica documentos oficiais.
    ADD COLUMN orgao TEXT,
    -- 'INT' = sem um país só.
    ADD COLUMN pais TEXT NOT NULL DEFAULT 'BR' CHECK (pais ~ '^[A-Z]{2,3}$');

ALTER TABLE eventos
    -- 'panorama' é um quadro calculado pelo sistema: pode ser citado, mas não é notícia.
    ADD COLUMN tipo TEXT NOT NULL DEFAULT 'acontecimento'
        CHECK (tipo IN ('acontecimento', 'panorama')),
    ADD COLUMN validacao TEXT NOT NULL DEFAULT 'nao_verificado'
        CHECK (validacao IN ('nao_verificado', 'confirmado', 'divergente', 'descartado')),
    -- NULL enquanto o texto nunca tiver mudado depois da coleta.
    ADD COLUMN atualizado_em TIMESTAMPTZ;

UPDATE eventos SET tipo = 'panorama'
WHERE titulo IN ('Panorama de expansão: onde há clínicas e falta unidade',
                 'Panorama das redes: presença, sobreposição e cidades anunciadas',
                 'Panorama do câmbio: dólar oficial');

-- 3. Ligações entre eventos, empresas e cidades -------------------------------

CREATE TABLE evento_empresas (
    evento_id  BIGINT NOT NULL REFERENCES eventos (id) ON DELETE CASCADE,
    empresa_id BIGINT NOT NULL REFERENCES concorrentes (id),
    -- 'fonte': publicado pela própria empresa. 'citacao': o texto cita o nome dela.
    motivo     TEXT NOT NULL CHECK (motivo IN ('fonte', 'citacao')),
    PRIMARY KEY (evento_id, empresa_id)
);
CREATE INDEX idx_evento_empresas_empresa ON evento_empresas (empresa_id);

CREATE TABLE evento_cidades (
    evento_id BIGINT NOT NULL REFERENCES eventos (id) ON DELETE CASCADE,
    municipio INTEGER NOT NULL REFERENCES municipios (codigo),
    -- 'unidade': mudança em uma loja da cidade. 'citacao': o texto cita cidade e estado.
    motivo    TEXT NOT NULL CHECK (motivo IN ('unidade', 'citacao')),
    PRIMARY KEY (evento_id, municipio)
);
CREATE INDEX idx_evento_cidades_municipio ON evento_cidades (municipio);

INSERT INTO evento_empresas (evento_id, empresa_id, motivo)
SELECT e.id, e.concorrente_id,
       CASE WHEN f.concorrente_id = e.concorrente_id THEN 'fonte' ELSE 'citacao' END
FROM eventos e JOIN fontes f ON f.id = e.fonte_id
WHERE e.concorrente_id IS NOT NULL;

-- A coluna antiga só sai depois de conferida a cópia de todos os valores.
DO $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM eventos e WHERE e.concorrente_id IS NOT NULL AND NOT EXISTS (
            SELECT 1 FROM evento_empresas l
            WHERE l.evento_id = e.id AND l.empresa_id = e.concorrente_id)
    ) THEN
        RAISE EXCEPTION 'A ligação entre eventos e empresas não foi copiada por completo.';
    END IF;
END $$;
ALTER TABLE eventos DROP COLUMN concorrente_id;

-- 4. Histórico ----------------------------------------------------------------
-- O próprio banco anota o valor anterior, qualquer que seja o caminho da alteração.

CREATE TABLE historico (
    id             BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tabela         TEXT NOT NULL,
    chave          TEXT NOT NULL,
    campo          TEXT NOT NULL,
    valor_anterior TEXT,
    valor_novo     TEXT,
    alterado_em    TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (valor_anterior IS DISTINCT FROM valor_novo)
);
CREATE INDEX idx_historico_item ON historico (tabela, chave, alterado_em DESC);

-- Argumentos do gatilho: a coluna que identifica a linha e as colunas acompanhadas.
CREATE FUNCTION registrar_historico() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    antes  JSONB := to_jsonb(OLD);
    depois JSONB := to_jsonb(NEW);
BEGIN
    INSERT INTO historico (tabela, chave, campo, valor_anterior, valor_novo)
    SELECT TG_TABLE_NAME, antes ->> TG_ARGV[0], a.campo, antes ->> a.campo, depois ->> a.campo
    FROM unnest(TG_ARGV) WITH ORDINALITY AS a (campo, ordem)
    WHERE a.ordem > 1 AND antes ->> a.campo IS DISTINCT FROM depois ->> a.campo;
    RETURN NULL;
END $$;

CREATE TRIGGER historico_unidades AFTER UPDATE ON unidades FOR EACH ROW
    EXECUTE FUNCTION registrar_historico('id', 'situacao', 'nome', 'municipio');
CREATE TRIGGER historico_redes AFTER UPDATE ON redes FOR EACH ROW
    EXECUTE FUNCTION registrar_historico('nome', 'unidades_declaradas', 'investimento_minimo',
                                         'declarado_em');
CREATE TRIGGER historico_municipios AFTER UPDATE ON municipios FOR EACH ROW
    EXECUTE FUNCTION registrar_historico('codigo', 'populacao', 'pib_mil_reais', 'clinicas',
                                         'clinicas_antes', 'ano_clinicas', 'ano_antes');
CREATE TRIGGER historico_eventos AFTER UPDATE ON eventos FOR EACH ROW
    WHEN (OLD.tipo = 'acontecimento')
    EXECUTE FUNCTION registrar_historico('id', 'titulo', 'conteudo', 'publicado_em',
                                         'validacao');

-- 5. Fichas -------------------------------------------------------------------
-- NULL e 'nao_identificada' significam "a fonte não informa", nunca um valor presumido.

CREATE TABLE documentos (
    evento_id     BIGINT PRIMARY KEY REFERENCES eventos (id) ON DELETE CASCADE,
    orgao         TEXT NOT NULL,
    numero        TEXT,
    vigencia_em   DATE,
    natureza      TEXT NOT NULL DEFAULT 'nao_identificada'
                  CHECK (natureza IN ('proposta', 'consulta_publica', 'norma', 'recall',
                                      'comunicado', 'orientacao_tecnica', 'nao_identificada')),
    situacao      TEXT NOT NULL DEFAULT 'nao_identificada'
                  CHECK (situacao IN ('em_consulta', 'consulta_encerrada', 'publicada', 'vigente',
                                      'revogada', 'nao_se_aplica', 'nao_identificada')),
    atualizado_em TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TRIGGER historico_documentos AFTER UPDATE ON documentos FOR EACH ROW
    EXECUTE FUNCTION registrar_historico('evento_id', 'numero', 'vigencia_em', 'natureza',
                                         'situacao');

CREATE TABLE estudos (
    evento_id     BIGINT PRIMARY KEY REFERENCES eventos (id) ON DELETE CASCADE,
    pmid          TEXT NOT NULL UNIQUE,
    doi           TEXT,
    revista       TEXT,
    autores       TEXT[] NOT NULL DEFAULT '{}',
    instituicao   TEXT,
    -- Classificações do próprio PubMed, base para espécie e tipo de evidência.
    tipos         TEXT[] NOT NULL DEFAULT '{}',
    descritores   TEXT[] NOT NULL DEFAULT '{}',
    -- Só preenchidos quando o resumo do estudo vem dividido em seções.
    objetivo      TEXT,
    metodologia   TEXT,
    resultados    TEXT,
    conclusao     TEXT,
    atualizado_em TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- 6. Lotes enviados à análise --------------------------------------------------

CREATE TABLE lotes (
    id          BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    execucao_id BIGINT REFERENCES execucoes (id) ON DELETE SET NULL,
    markdown    TEXT NOT NULL,
    criado_em   TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE lote_eventos (
    lote_id   BIGINT NOT NULL REFERENCES lotes (id) ON DELETE CASCADE,
    evento_id BIGINT NOT NULL REFERENCES eventos (id),
    PRIMARY KEY (lote_id, evento_id)
);
CREATE INDEX idx_lote_eventos_evento ON lote_eventos (evento_id);
