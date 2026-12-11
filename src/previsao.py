"""Pipeline semanal: baixa os dados, corrige o atraso, treina, prevê e salva o painel.

Uso:
    python -m src.previsao              # atualização semanal (o que o GitHub Actions roda)
    python -m src.previsao --sem-coleta # usa os dados já baixados
"""

import argparse
import json
from datetime import datetime, timedelta

import numpy as np
import pandas as pd

from . import config
from .backtest import perfil_completude
from .banco import calcular_variaveis, conectar, tabela
from .coleta import atualizar as coletar
from .modelo import ModeloQuantis, serie_completa

ANO_INICIAL_PAINEL = 2023
ARQUIVO_PREVISOES = config.PROCESSADOS / "previsoes.parquet"
PASTA_ARQUIVO = config.DADOS / "previsoes_arquivo"


def serie_corrigida(casos: pd.DataFrame, completude: np.ndarray) -> pd.DataFrame:
    """Casos das semanas recentes com o atraso de notificação corrigido.

    Usa a estimativa do próprio InfoDengue para cada município (casos_est), que modela
    o atraso local. Se ela faltar, divide os casos notificados pela fração que
    costuma estar notificada no estado (perfil de sql/02_atraso.sql). No backtest só
    a segunda opção é possível, porque as estimativas antigas do InfoDengue não estão
    disponíveis; por isso o teste é conservador.
    """
    t_max = casos["t"].max()
    defasagem = (t_max - casos["t"]).to_numpy()
    recente = defasagem < len(completude)
    fator = np.ones(len(casos))
    fator[recente] = completude[defasagem[recente]]
    pelo_perfil = casos["casos"] / fator
    estimativa = casos["casos_est"].where(recente & casos["casos_est"].notna(), pelo_perfil)
    corrigido = np.maximum(estimativa, casos["casos"])  # nunca menos do que já foi notificado
    return casos.assign(casos_corrigido=corrigido, defasagem=defasagem)


def faixa_estado(backtest_estado: pd.DataFrame) -> pd.DataFrame:
    """Faixa de 80% do total do estado, a partir dos erros relativos do backtest.

    Quantis não podem ser somados entre municípios; a média pode. A faixa do total
    usa a distribuição de real / previsto observada no backtest, por horizonte.
    """
    ok = (backtest_estado["cenario"] == "com_correcao") & (backtest_estado["metodo"] == "modelo")
    razao = backtest_estado[ok].assign(razao=lambda d: d["real"] / d["media"])
    return razao.groupby("horizonte")["razao"].quantile([0.1, 0.9]).unstack().rename(
        columns={0.1: "fator_q10", 0.9: "fator_q90"}
    )


def executar(coletar_dados: bool = True) -> None:
    if coletar_dados:
        coletar()
    con = conectar()
    casos = tabela(con, "casos")
    atraso = tabela(con, "atraso")
    completude = perfil_completude(atraso)
    t_max = int(casos["t"].max())
    semana_atual = casos.loc[casos["t"] == t_max, "inicio_semana"].iloc[0]

    # Treino com tudo o que já está consolidado; previsão a partir da última semana.
    treino = calcular_variaveis(con, serie_completa(casos))
    modelo = ModeloQuantis().treinar(treino, casos, t_max - config.DEFASAGENS_ATRASO)

    corrigida = serie_corrigida(casos, completude)
    entrada = corrigida.loc[corrigida["t"] > t_max - 60, ["geocodigo", "t", "casos_corrigido"]]
    entrada = entrada.rename(columns={"casos_corrigido": "casos_entrada"}).assign(origem=t_max)
    previsoes = modelo.prever(calcular_variaveis(con, entrada))
    previsoes["inicio_semana_alvo"] = semana_atual + pd.to_timedelta(previsoes["horizonte"] * 7, unit="D")
    previsoes = previsoes.drop(columns=["origem", "t", "t_alvo"])

    # --- Saídas do painel -----------------------------------------------------------
    config.PROCESSADOS.mkdir(parents=True, exist_ok=True)
    serie = corrigida[corrigida["inicio_semana"] >= pd.Timestamp(f"{ANO_INICIAL_PAINEL}-01-01")]
    serie[
        [
            "geocodigo", "inicio_semana", "casos", "casos_corrigido", "defasagem",
            "casos_est", "casos_est_min", "casos_est_max", "nivel_alerta", "populacao",
        ]
    ].to_parquet(config.PROCESSADOS / "serie.parquet", index=False)
    previsoes.to_parquet(ARQUIVO_PREVISOES, index=False)
    atraso.to_parquet(config.PROCESSADOS / "atraso.parquet", index=False)
    tabela(con, "municipios").to_parquet(config.PROCESSADOS / "municipios.parquet", index=False)

    # Tabelas da aba de análise (sql/04_analises.sql).
    con.execute((config.SQL / "04_analises.sql").read_text(encoding="utf-8"))
    for nome in ["analise_anual", "analise_sazonalidade", "analise_capital", "analise_porte"]:
        tabela(con, nome).to_parquet(config.PROCESSADOS / f"{nome}.parquet", index=False)

    arquivo_backtest = config.PROCESSADOS / "backtest_estado.parquet"
    if arquivo_backtest.exists():
        faixa_estado(pd.read_parquet(arquivo_backtest)).to_parquet(
            config.PROCESSADOS / "faixa_estado.parquet"
        )

    # Arquivo das previsões: daqui a algumas semanas dá para conferir o acerto real.
    PASTA_ARQUIVO.mkdir(parents=True, exist_ok=True)
    previsoes.assign(semana_origem=semana_atual).to_parquet(
        PASTA_ARQUIVO / f"previsao_{semana_atual:%Y-%m-%d}.parquet", index=False
    )

    metadados = {
        "atualizado_em": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "ultima_semana": f"{semana_atual:%Y-%m-%d}",
        "fim_ultima_semana": f"{semana_atual + timedelta(days=6):%Y-%m-%d}",
    }
    (config.PROCESSADOS / "metadados.json").write_text(json.dumps(metadados, indent=2), encoding="utf-8")

    total = previsoes.groupby("horizonte")["media"].sum()
    print(f"Última semana: {semana_atual:%d/%m/%Y}. Total previsto para SP (média):")
    for h, valor in total.items():
        print(f"  +{h} semana(s): {valor:,.0f}".replace(",", "."))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--sem-coleta", action="store_true", help="não baixa dados novos")
    executar(coletar_dados=not parser.parse_args().sem_coleta)
