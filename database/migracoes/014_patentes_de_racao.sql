-- Patentes de ração guardadas antes do filtro de 'coletores.e_de_racao' saem das telas e dos números.
--
-- Nada é apagado: elas ficam como descartadas, com o motivo, e qualquer uma pode voltar na ficha
-- do acontecimento. O que uma pessoa já conferiu não é tocado.
-- Aplicada uma única vez, em uma só transação: se algo falhar, nada muda.

UPDATE eventos e
SET validacao = 'descartado', validacao_em = now(),
    validacao_nota = 'Descartada pelo Farejo: patente de ração ou de alimento, e não de medicamento.'
FROM processos_inpi p
WHERE p.evento_id = e.id AND p.tipo = 'patente' AND e.validacao = 'nao_verificado'
  AND p.nome !~* '(medicament|farmac[eê]utic|veterin[aá]ri|parasit|vacina)'
  AND (p.classes[1] LIKE 'A23K%'
       OR p.nome ~* '\y(ração|rações|racao|racoes|zoot[eé]cnic[oa]s?)\y'
       OR (p.nome ~* '\y(aliment\w*|dietas?|nutricion\w*|digestibilidade)\y'
           AND EXISTS (SELECT 1 FROM unnest(p.classes) c WHERE c LIKE 'A23K%')));
