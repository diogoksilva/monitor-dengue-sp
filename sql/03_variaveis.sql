-- Variáveis do modelo para cada município e data de previsão ("origem").
--
-- Entrada: view serie_entrada(origem, geocodigo, t, casos_entrada), a série de casos
-- como o modelo a enxerga em cada origem:
--   * produção: casos notificados com o atraso corrigido, origem = última semana;
--   * backtest: para cada origem do passado, as semanas mais recentes são "cortadas"
--     na proporção do atraso, imitando o que se sabia naquela data;
--   * treino: série consolidada, com origem = -1 ("todas as semanas são origem").
-- O mesmo SQL serve aos três casos.
--
-- Contagens vão em log(1 + x): epidemias crescem de forma multiplicativa.
CREATE OR REPLACE TABLE variaveis AS
WITH s AS (
    SELECT
        e.origem, c.geocodigo, c.t, c.inicio_semana, c.populacao,
        c.temp_media, c.temp_min, c.umid_media, c.receptivo,
        LN(1 + e.casos_entrada) AS y
    FROM serie_entrada e
    JOIN casos c USING (geocodigo, t)
),
janelas AS (
    SELECT
        *,
        LAG(y, 1) OVER w AS y_l1,
        LAG(y, 2) OVER w AS y_l2,
        LAG(y, 3) OVER w AS y_l3,
        LAG(y, 4) OVER w AS y_l4,
        AVG(y) OVER (w ROWS BETWEEN 3 PRECEDING AND CURRENT ROW)   AS y_media4,
        AVG(y) OVER (w ROWS BETWEEN 11 PRECEDING AND 4 PRECEDING)  AS y_media_ant8,
        -- Mesma época do ano anterior (48 a 56 semanas atrás).
        AVG(y) OVER (w ROWS BETWEEN 56 PRECEDING AND 48 PRECEDING) AS y_ano_anterior,
        COUNT(*) OVER (w ROWS BETWEEN 56 PRECEDING AND CURRENT ROW) AS semanas_disponiveis,
        AVG(temp_media) OVER (w ROWS BETWEEN 3 PRECEDING AND CURRENT ROW) AS temp_media4,
        AVG(temp_min)   OVER (w ROWS BETWEEN 3 PRECEDING AND CURRENT ROW) AS temp_min4,
        AVG(umid_media) OVER (w ROWS BETWEEN 3 PRECEDING AND CURRENT ROW) AS umid_media4,
        SUM(receptivo)  OVER (w ROWS BETWEEN 3 PRECEDING AND CURRENT ROW) AS receptivo4
    FROM s
    WINDOW w AS (PARTITION BY origem, geocodigo ORDER BY t)
)
SELECT
    origem, geocodigo, t, inicio_semana,
    y, y_l1, y_l2, y_l3, y_l4, y_media4, y_media_ant8, y_ano_anterior,
    y - y_media_ant8                                   AS tendencia,
    y - LN(1 + populacao / 1e5)                        AS y_por_100k,
    LN(populacao)                                      AS log_populacao,
    SIN(2 * PI() * WEEKOFYEAR(inicio_semana) / 52.18)  AS semana_sen,
    COS(2 * PI() * WEEKOFYEAR(inicio_semana) / 52.18)  AS semana_cos,
    temp_media4, temp_min4, umid_media4, receptivo4
FROM janelas
WHERE semanas_disponiveis = 57              -- histórico completo de 57 semanas
  AND (origem = -1 OR t = origem);
