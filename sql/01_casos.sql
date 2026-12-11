-- Série semanal tratada: uma linha por município e semana epidemiológica.
-- Entrada: views historico_bruto (API do InfoDengue) e municipios (IBGE).
CREATE OR REPLACE TABLE casos AS
WITH base AS (
    SELECT
        h.geocodigo,
        m.municipio,
        m.regiao,
        CAST(h.semana AS INTEGER)                 AS semana,
        CAST(h.inicio_semana AS DATE)             AS inicio_semana,
        CAST(h.casos AS INTEGER)                  AS casos,
        h.casos_est,
        h.casos_est_min,
        h.casos_est_max,
        CAST(h.nivel_alerta AS INTEGER)           AS nivel_alerta,
        h.rt,
        CAST(h.populacao AS INTEGER)              AS populacao,
        h.temp_media,
        h.temp_min,
        h.umid_media,
        CAST(h.receptivo AS INTEGER)              AS receptivo
    FROM historico_bruto h
    JOIN municipios m USING (geocodigo)
)
SELECT
    *,
    -- Índice da semana (0, 1, 2...) comum a todos os municípios, para calcular defasagens.
    DENSE_RANK() OVER (ORDER BY inicio_semana) - 1 AS t
FROM base;
