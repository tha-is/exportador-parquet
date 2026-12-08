-- Modelo da consulta (versionado, com nomes fictícios).
-- Copie para queries/processos.sql e ajuste filtros e colunas.
-- Regra: manter "competencia IN :comps"; o script preenche com as 12 competências do ano (MM/AAAA).
SELECT
    competencia,
    cnpj,
    empresa,
    unidade,
    numero_nf,
    serie,
    emissao_nf,
    valor,
    valor_liquido,
    data_pagamento,
    status_processo
FROM processos
WHERE competencia IN :comps
  AND status_processo NOT IN (
      'CANCELADO',
      'PROCESSO CANCELADO')
  AND (
      empresa LIKE 'EMPRESA EXEMPLO A%' OR
      empresa LIKE 'EMPRESA EXEMPLO B%' OR
      empresa LIKE 'EMPRESA EXEMPLO C')