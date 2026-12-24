-- "Minha empresa": quem usa o sistema escolhe de que lado olha o mercado.
--
-- Aplicada uma única vez, em uma só transação: se algo falhar, nada muda.
-- Antes, a empresa própria era fixa no catálogo. Agora todas são iguais nele, e a escolha fica
-- aqui: entra no backup e pode ser trocada sem mexer em arquivos.

CREATE TABLE minha_empresa (
    id           SMALLINT PRIMARY KEY DEFAULT 1 CHECK (id = 1),
    -- NULL: a pessoa preferiu ver o setor inteiro. Tabela vazia: ainda não escolheu.
    empresa      TEXT REFERENCES concorrentes (nome) ON UPDATE CASCADE,
    escolhida_em TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TRIGGER historico_minha_empresa AFTER UPDATE ON minha_empresa FOR EACH ROW
    EXECUTE FUNCTION registrar_historico('id', 'empresa');

-- Falso para todas quando ninguém foi escolhido.
CREATE FUNCTION minha(nome TEXT) RETURNS BOOLEAN LANGUAGE sql STABLE AS $$
    SELECT coalesce(nome = (SELECT m.empresa FROM public.minha_empresa m), FALSE)
$$;

-- Um banco que já dizia qual era a rede própria continua com a mesma visão.
INSERT INTO minha_empresa (empresa)
SELECT nome FROM concorrentes WHERE tipo = 'propria' ORDER BY id LIMIT 1;
UPDATE concorrentes SET tipo = 'franquia' WHERE tipo = 'propria';

ALTER TABLE concorrentes DROP CONSTRAINT concorrentes_tipo_check;
ALTER TABLE concorrentes ADD CONSTRAINT concorrentes_tipo_check
    CHECK (tipo IN ('franquia', 'farmacia_local', 'referencia_global', 'outro'));
ALTER TABLE redes DROP COLUMN propria;

-- Para quem cada lote e cada análise foram feitos. É o nome na época, por isso não é uma ligação.
-- NULL: visão do setor, sem empresa escolhida.
ALTER TABLE lotes ADD COLUMN empresa TEXT;
ALTER TABLE briefings ADD COLUMN empresa TEXT;
UPDATE lotes SET empresa = (SELECT empresa FROM minha_empresa);
UPDATE briefings SET empresa = (SELECT empresa FROM minha_empresa);

UPDATE eventos SET titulo = 'Panorama de expansão: cidades por índice exploratório'
WHERE tipo = 'panorama' AND titulo = 'Panorama de expansão: onde há clínicas e falta unidade';
