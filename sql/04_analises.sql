-- Tabelas de análise exibidas no painel (aba "Análise").
-- Unidade: notificações de dengue (casos suspeitos), como no restante do projeto.
-- Taxas usam a população mais recente de cada município, para comparar anos na mesma base.

CREATE OR REPLACE TEMP VIEW populacao_atual AS
SELECT geocodigo, regiao, populacao
FROM casos
WHERE t = (SELECT MAX(t) FROM casos);

-- 1. Notificações por ano no estado e taxa por 100 mil habitantes.
CREATE OR REPLACE TABLE analise_anual AS
SELECT
    YEAR(c.inicio_semana)                                           AS ano,
    SUM(c.casos)                                                    AS notificacoes,
    SUM(c.casos) / (SELECT SUM(populacao) FROM populacao_atual) * 1e5 AS por_100k,
    COUNT(DISTINCT c.inicio_semana)                                 AS semanas
FROM casos c
GROUP BY ALL
ORDER BY ano;

-- 2. Sazonalidade: participação de cada mês nas notificações (anos completos).
CREATE OR REPLACE TABLE analise_sazonalidade AS
SELECT
    MONTH(inicio_semana)                                  AS mes,
    SUM(casos) / SUM(SUM(casos)) OVER ()                  AS participacao
FROM casos
WHERE YEAR(inicio_semana) < (SELECT YEAR(MAX(inicio_semana)) FROM casos)
GROUP BY ALL
ORDER BY mes;

-- 3. Peso da capital: fatia das notificações x fatia da população, por ano.
CREATE OR REPLACE TABLE analise_capital AS
SELECT
    YEAR(c.inicio_semana)                                                   AS ano,
    SUM(c.casos) FILTER (WHERE c.geocodigo = 3550308) / SUM(c.casos)        AS fatia_notificacoes,
    (SELECT populacao FROM populacao_atual WHERE geocodigo = 3550308)
        / (SELECT SUM(populacao) FROM populacao_atual)                      AS fatia_populacao
FROM casos c
GROUP BY ALL
ORDER BY ano;

-- 4. Taxa anual por porte de município (mostra por que comparar por 100 mil habitantes).
CREATE OR REPLACE TABLE analise_porte AS
WITH anual AS (
    SELECT geocodigo, YEAR(inicio_semana) AS ano, SUM(casos) AS notificacoes
    FROM casos
    GROUP BY ALL
)
SELECT
    a.ano,
    CASE
        WHEN p.populacao < 20000  THEN 'até 20 mil'
        WHEN p.populacao < 100000 THEN '20 a 100 mil'
        WHEN p.populacao < 500000 THEN '100 a 500 mil'
        ELSE '500 mil ou mais'
    END                                                    AS porte,
    COUNT(*)                                               AS municipios,
    SUM(a.notificacoes)                                    AS notificacoes,
    SUM(a.notificacoes) / SUM(p.populacao) * 1e5           AS por_100k
FROM anual a
JOIN populacao_atual p USING (geocodigo)
GROUP BY ALL
ORDER BY a.ano, MIN(p.populacao);
