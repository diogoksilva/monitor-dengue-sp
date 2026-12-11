"""Executa as transformações em SQL (DuckDB) a partir dos arquivos da pasta sql/."""

import duckdb
import pandas as pd

from . import config


def _rodar(con: duckdb.DuckDBPyConnection, arquivo: str) -> None:
    con.execute((config.SQL / arquivo).read_text(encoding="utf-8"))


def conectar() -> duckdb.DuckDBPyConnection:
    """Banco em memória com as tabelas casos e atraso prontas."""
    con = duckdb.connect()
    con.execute(f"SET VARIABLE defasagens_atraso = {config.DEFASAGENS_ATRASO}")
    con.read_parquet(str(config.ARQUIVO_HISTORICO)).create_view("historico_bruto")
    con.read_parquet(str(config.ARQUIVO_MUNICIPIOS)).create_view("municipios")
    _rodar(con, "01_casos.sql")
    _rodar(con, "02_atraso.sql")
    return con


def tabela(con: duckdb.DuckDBPyConnection, nome: str) -> pd.DataFrame:
    return con.table(nome).df()


def calcular_variaveis(con: duckdb.DuckDBPyConnection, serie_entrada: pd.DataFrame) -> pd.DataFrame:
    """Roda 03_variaveis.sql sobre a série informada (origem, geocodigo, t, casos_entrada)."""
    con.register("serie_entrada", serie_entrada)
    try:
        _rodar(con, "03_variaveis.sql")
    finally:
        con.unregister("serie_entrada")
    # Ordem fixa: o DuckDB não garante a ordem das linhas, e o modelo separa parte dos
    # dados para validação conforme a ordem. Sem isso, cada execução daria outro resultado.
    return con.sql("SELECT * FROM variaveis ORDER BY origem, geocodigo, t").df()
