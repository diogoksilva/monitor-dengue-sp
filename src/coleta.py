"""Baixa os dados de dengue do InfoDengue para os 645 municípios de SP.

Uso:
    python -m src.coleta --completo   # histórico inteiro desde 2010 (primeira vez)
    python -m src.coleta              # só as semanas recentes, que são revisadas

Cada execução também guarda uma "foto" das semanas recentes em data/snapshots/,
com a data da consulta. Com o tempo, essas fotos mostram como os números de uma
mesma semana mudam conforme as notificações atrasadas chegam.
"""

import argparse
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from io import StringIO

import pandas as pd
import requests

from . import config

SESSAO = requests.Session()
SESSAO.headers["User-Agent"] = "monitor-dengue-sp (projeto de portfólio)"


def baixar_municipios() -> pd.DataFrame:
    resposta = requests.get(config.URL_MUNICIPIOS_IBGE, timeout=60)
    resposta.raise_for_status()
    municipios = pd.DataFrame(resposta.json()).rename(
        columns={
            "municipio-id": "geocodigo",
            "municipio-nome": "municipio",
            "regiao-intermediaria-nome": "regiao",
            "regiao-imediata-nome": "regiao_imediata",
        }
    )[["geocodigo", "municipio", "regiao", "regiao_imediata"]]
    if len(municipios) != 645:
        raise ValueError(f"esperados 645 municípios, vieram {len(municipios)}")
    return municipios


def _semana_epi(dia: date) -> tuple[int, int]:
    """Aproximação suficiente para montar o intervalo da consulta (a API corrige o resto)."""
    ano, semana, _ = dia.isocalendar()
    return ano, semana


def baixar_municipio(geocodigo: int, inicio: tuple[int, int], fim: tuple[int, int]) -> pd.DataFrame:
    parametros = {
        "geocode": geocodigo,
        "disease": "dengue",
        "format": "csv",
        "ey_start": inicio[0],
        "ew_start": inicio[1],
        "ey_end": fim[0],
        "ew_end": fim[1],
    }
    for tentativa in range(4):
        try:
            resposta = SESSAO.get(config.URL_INFODENGUE, params=parametros, timeout=60)
            resposta.raise_for_status()
            break
        except requests.RequestException:
            if tentativa == 3:
                raise
            time.sleep(2 ** tentativa)
    dados = pd.read_csv(StringIO(resposta.text))
    dados = dados[list(config.COLUNAS_API)].rename(columns=config.COLUNAS_API)
    dados.insert(0, "geocodigo", geocodigo)
    return dados


def baixar_todos(inicio: tuple[int, int], fim: tuple[int, int]) -> pd.DataFrame:
    municipios = baixar_municipios()
    config.BRUTOS.mkdir(parents=True, exist_ok=True)
    municipios.to_parquet(config.ARQUIVO_MUNICIPIOS, index=False)

    # Poucas conexões simultâneas, para não sobrecarregar um serviço público.
    with ThreadPoolExecutor(max_workers=4) as executor:
        partes = list(
            executor.map(lambda g: baixar_municipio(g, inicio, fim), municipios["geocodigo"])
        )
    dados = pd.concat(partes, ignore_index=True)
    faltando = set(municipios["geocodigo"]) - set(dados["geocodigo"])
    if faltando:
        raise ValueError(f"municípios sem dados: {sorted(faltando)}")
    return dados


def salvar_foto(recentes: pd.DataFrame, dia: date) -> None:
    config.FOTOS.mkdir(parents=True, exist_ok=True)
    colunas = ["geocodigo", "semana", "casos", "casos_est", "casos_est_min", "casos_est_max"]
    recentes[colunas].assign(consultado_em=pd.Timestamp(dia)).to_parquet(
        config.FOTOS / f"infodengue_{dia.isoformat()}.parquet", index=False
    )


def atualizar(completo: bool = False) -> pd.DataFrame:
    hoje = date.today()
    fim = _semana_epi(hoje)
    if completo or not config.ARQUIVO_HISTORICO.exists():
        novos = baixar_todos((config.ANO_INICIAL, 1), fim)
        historico = novos
    else:
        inicio = _semana_epi(hoje - pd.Timedelta(weeks=config.SEMANAS_REVISADAS).to_pytimedelta())
        novos = baixar_todos(inicio, fim)
        antigo = pd.read_parquet(config.ARQUIVO_HISTORICO)
        # As semanas baixadas de novo substituem as versões antigas.
        chave = ["geocodigo", "semana"]
        historico = pd.concat([antigo, novos]).drop_duplicates(chave, keep="last")

    historico = historico.sort_values(["geocodigo", "semana"]).reset_index(drop=True)
    historico.to_parquet(config.ARQUIVO_HISTORICO, index=False)

    ultimas = historico["semana"].drop_duplicates().nlargest(config.SEMANAS_REVISADAS)
    salvar_foto(historico[historico["semana"].isin(ultimas)], hoje)
    print(
        f"{historico['geocodigo'].nunique()} municípios, semanas {historico['semana'].min()} "
        f"a {historico['semana'].max()}, {len(historico):,} linhas".replace(",", ".")
    )
    return historico


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Baixa os dados do InfoDengue para SP.")
    parser.add_argument("--completo", action="store_true", help="baixa o histórico desde 2010")
    atualizar(completo=parser.parse_args().completo)
