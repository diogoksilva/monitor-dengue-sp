-- Perfil do atraso de notificação: que fração dos casos de cada semana recente
-- já estava registrada na data da consulta.
-- defasagem 0 = semana mais recente; 1 = a anterior; e assim por diante.
-- Usa a estimativa corrigida do próprio InfoDengue (casos_est) como referência
-- e soma todos os municípios, para que cidades pequenas não distorçam a proporção.
CREATE OR REPLACE TABLE atraso AS
WITH ultima AS (SELECT MAX(t) AS t_max FROM casos)
SELECT
    u.t_max - c.t                                AS defasagem,
    SUM(c.casos)                                 AS casos_notificados,
    SUM(c.casos_est)                             AS casos_estimados,
    LEAST(SUM(c.casos) / SUM(c.casos_est), 1.0)  AS completude
FROM casos c, ultima u
WHERE u.t_max - c.t < getvariable('defasagens_atraso')
  AND c.casos_est > 0
GROUP BY ALL
ORDER BY defasagem;
