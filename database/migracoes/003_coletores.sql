-- Novas fontes: manipuladores registrados, portfólio, indicadores, escassez, vagas e fichas.

-- 1. Fontes: percebe quando uma fonte continua no ar, mas parou de publicar -----
ALTER TABLE fontes ADD COLUMN ultima_publicacao DATE;

-- 2. Farmácias e outros estabelecimentos que manipulam para animais -------------
-- Só dados de empresa. Nome de sócio ou de empresário individual nunca é gravado.
CREATE TABLE estabelecimentos (
    id                 BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    -- Número do registro no MAPA.
    registro           TEXT NOT NULL UNIQUE,
    cnpj               TEXT NOT NULL CHECK (cnpj ~ '^\d{14}$'),
    nome               TEXT NOT NULL,
    razao_social       TEXT,
    cidade             TEXT NOT NULL,
    uf                 TEXT NOT NULL CHECK (uf ~ '^[A-Z]{2}$'),
    municipio          INTEGER REFERENCES municipios (codigo),
    -- 'fora_da_lista': deixou de aparecer no arquivo do MAPA, sem explicação oficial.
    situacao           TEXT NOT NULL CHECK (situacao IN ('ativo', 'cancelado', 'fora_da_lista')),
    -- Grupos de substâncias que o registro autoriza, como hormônios.
    autorizacoes       TEXT[] NOT NULL DEFAULT '{}',

    empresa_id         BIGINT REFERENCES concorrentes (id),
    tipo               TEXT NOT NULL
                       CHECK (tipo IN ('rede', 'veterinaria', 'mista', 'industria',
                                       'nao_identificado')),
    confianca          TEXT NOT NULL CHECK (confianca IN ('alta', 'media', 'baixa')),
    -- Em palavras, o que levou à classificação.
    metodo             TEXT NOT NULL,

    -- Cadastro do CNPJ, preenchido aos poucos. NULL enquanto não consultado.
    cnae_principal     TEXT,
    cnaes_secundarios  TEXT[] NOT NULL DEFAULT '{}',
    empresa_aberta_em  DATE,
    situacao_cadastral TEXT,
    porte              TEXT,
    cnpj_consultado_em TIMESTAMPTZ,

    primeira_vista     DATE NOT NULL DEFAULT CURRENT_DATE,
    ultima_vista       DATE NOT NULL DEFAULT CURRENT_DATE
);
CREATE INDEX idx_estabelecimentos_municipio ON estabelecimentos (municipio);
CREATE TRIGGER historico_estabelecimentos AFTER UPDATE ON estabelecimentos FOR EACH ROW
    -- A primeira consulta ao CNPJ preenche o que faltava; não é uma mudança.
    WHEN (OLD.cnpj_consultado_em IS NOT NULL OR NEW.cnpj_consultado_em IS NULL)
    EXECUTE FUNCTION registrar_historico('id', 'situacao', 'municipio', 'situacao_cadastral');

-- Renda domiciliar por pessoa, do Censo. Mede o consumidor melhor do que o PIB.
ALTER TABLE municipios
    ADD COLUMN renda_por_pessoa INTEGER CHECK (renda_por_pessoa >= 0),
    ADD COLUMN ano_renda INTEGER;

-- 3. Portfólio publicado pelas empresas ------------------------------------------
CREATE TABLE produtos (
    id             BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    empresa_id     BIGINT NOT NULL REFERENCES concorrentes (id),
    grupo          TEXT NOT NULL CHECK (grupo IN ('forma_farmaceutica', 'produto', 'substancia')),
    chave          TEXT NOT NULL,
    nome           TEXT NOT NULL,
    -- Apresentações, quando o site informa.
    detalhes       TEXT,
    -- Preço anunciado. NULL = o site não publica.
    preco          NUMERIC(12, 2) CHECK (preco > 0),
    moeda          TEXT,
    situacao       TEXT NOT NULL DEFAULT 'no_site' CHECK (situacao IN ('no_site', 'removido')),
    url            TEXT NOT NULL,
    primeira_vista DATE NOT NULL DEFAULT CURRENT_DATE,
    ultima_vista   DATE NOT NULL DEFAULT CURRENT_DATE,
    UNIQUE (empresa_id, grupo, chave),
    CHECK ((preco IS NULL) = (moeda IS NULL))
);
CREATE TRIGGER historico_produtos AFTER UPDATE ON produtos FOR EACH ROW
    EXECUTE FUNCTION registrar_historico('id', 'nome', 'detalhes', 'preco', 'situacao');

-- 4. Indicadores: o que é cada série e de onde ela vem ----------------------------
CREATE TABLE series (
    nome          TEXT PRIMARY KEY,
    titulo        TEXT NOT NULL,
    grupo         TEXT NOT NULL
                  CHECK (grupo IN ('economia', 'importacao', 'saude_animal', 'franquias')),
    unidade       TEXT NOT NULL,
    periodicidade TEXT NOT NULL
                  CHECK (periodicidade IN ('diaria', 'mensal', 'anual', 'nao_informada')),
    -- 'estimativa': levantamento de associação do setor, não estatística oficial.
    natureza      TEXT NOT NULL CHECK (natureza IN ('oficial', 'estimativa')),
    metodologia   TEXT NOT NULL,
    fonte_id      BIGINT REFERENCES fontes (id),
    atualizado_em TIMESTAMPTZ NOT NULL DEFAULT now()
);
INSERT INTO series (nome, titulo, grupo, unidade, periodicidade, natureza, metodologia, fonte_id)
SELECT 'dolar', 'Dólar comercial, venda', 'economia', 'R$ por US$', 'diaria', 'oficial',
       'Série 1 do Banco Central (SGS): cotação de fechamento dos dias úteis.',
       (SELECT min(id) FROM fontes WHERE metodo = 'dolar');
ALTER TABLE indicadores ADD CONSTRAINT indicadores_serie_fkey
    FOREIGN KEY (nome) REFERENCES series (nome) ON UPDATE CASCADE;
-- Órgãos revisam números já publicados; o valor anterior precisa ficar guardado.
CREATE FUNCTION registrar_revisao() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    INSERT INTO historico (tabela, chave, campo, valor_anterior, valor_novo)
    VALUES ('indicadores', OLD.nome || ' ' || OLD.data, 'valor', OLD.valor, NEW.valor);
    RETURN NULL;
END $$;
CREATE TRIGGER historico_indicadores AFTER UPDATE ON indicadores FOR EACH ROW
    WHEN (OLD.valor <> NEW.valor) EXECUTE FUNCTION registrar_revisao();

-- 5. Falta de medicamentos informada pela FDA --------------------------------------
CREATE TABLE escassez (
    chave          TEXT PRIMARY KEY,
    produto        TEXT NOT NULL,
    situacao       TEXT NOT NULL CHECK (situacao IN ('em_falta', 'encerrada')),
    motivo         TEXT,
    apresentacoes  INTEGER NOT NULL,
    desde          DATE,
    revisado_em    DATE,
    primeira_vista DATE NOT NULL DEFAULT CURRENT_DATE,
    ultima_vista   DATE NOT NULL DEFAULT CURRENT_DATE
);
CREATE TRIGGER historico_escassez AFTER UPDATE ON escassez FOR EACH ROW
    EXECUTE FUNCTION registrar_historico('chave', 'situacao', 'motivo');

-- 6. Vagas: registradas à mão, porque os portais proíbem robôs -----------------------
CREATE TABLE vagas (
    id            BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    -- NULL quando o anúncio não revela a empresa.
    empresa_id    BIGINT REFERENCES concorrentes (id),
    cargo         TEXT NOT NULL,
    municipio     INTEGER NOT NULL REFERENCES municipios (codigo),
    publicada_em  DATE NOT NULL,
    url           TEXT NOT NULL UNIQUE,
    registrada_em TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TRIGGER historico_vagas AFTER UPDATE ON vagas FOR EACH ROW
    EXECUTE FUNCTION registrar_historico('id', 'empresa_id', 'cargo', 'municipio',
                                         'publicada_em');

-- 7. Consultas públicas e processos do INPI -------------------------------------------
ALTER TABLE documentos ADD COLUMN inicio_em DATE, ADD COLUMN prazo_em DATE;
DROP TRIGGER historico_documentos ON documentos;
CREATE TRIGGER historico_documentos AFTER UPDATE ON documentos FOR EACH ROW
    EXECUTE FUNCTION registrar_historico('evento_id', 'numero', 'vigencia_em', 'natureza',
                                         'situacao', 'prazo_em');

CREATE TABLE processos_inpi (
    evento_id  BIGINT PRIMARY KEY REFERENCES eventos (id) ON DELETE CASCADE,
    tipo       TEXT NOT NULL CHECK (tipo IN ('marca', 'patente')),
    numero     TEXT NOT NULL,
    nome       TEXT,
    titulares  TEXT,
    classes    TEXT[] NOT NULL DEFAULT '{}',
    situacao   TEXT
);
CREATE INDEX idx_processos_inpi_numero ON processos_inpi (numero);

-- As publicações já coletadas trazem estes dados no texto, em formato fixo.
INSERT INTO processos_inpi (evento_id, tipo, numero, nome, titulares, classes, situacao)
SELECT e.id, 'marca', p.t[2], p.t[1], c.t[1],
       coalesce(string_to_array(nullif(c.t[3], 'não informada'), ', '), '{}'), p.t[3]
FROM eventos e JOIN fontes f ON f.id = e.fonte_id AND f.metodo = 'inpi',
     regexp_match(e.titulo, '^Marca (.*) \(processo (\d+)\): (.*)$') AS p(t),
     regexp_match(e.conteudo,
                  '^Titular: (.*)\. Despacho: (.*)\. Classe Nice: ([^.]*)\. Especificação:') AS c(t)
WHERE p.t IS NOT NULL AND c.t IS NOT NULL;
INSERT INTO processos_inpi (evento_id, tipo, numero, nome, titulares, classes, situacao)
SELECT e.id, 'patente', p.t[1], p.t[2], c.t[2], string_to_array(c.t[3], ', '), c.t[1]
FROM eventos e JOIN fontes f ON f.id = e.fonte_id AND f.metodo = 'patentes',
     regexp_match(e.titulo, '^Patente ([^:]+): (.*)$') AS p(t),
     regexp_match(e.conteudo, '^Situação: (.*)\. Titular: (.*)\. Classificação: (.*)\.$') AS c(t)
WHERE p.t IS NOT NULL AND c.t IS NOT NULL;
