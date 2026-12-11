"""Modelo de previsão de casos de dengue 1 a 4 semanas à frente, por município.

Modelos globais (todos os municípios juntos) de gradient boosting, por horizonte:
  * quantis 10%, 50% (mediana) e 90% de log(1 + casos): a faixa de 80% de cada município;
  * média de casos: usada para somar municípios. A soma das medianas subestima o
    total, porque com contagens pequenas e assimétricas a mediana fica abaixo da média.
    O modelo da média prevê a taxa por 100 mil habitantes (perda Poisson, ponderada
    pela população). Prever a contagem direto fazia o modelo extrapolar sem limite
    nas maiores cidades.
As variáveis vêm de sql/03_variaveis.sql.
"""

from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor

from . import config

VARIAVEIS = [
    "y", "y_l1", "y_l2", "y_l3", "y_l4", "y_media4", "y_media_ant8", "y_ano_anterior",
    "tendencia", "y_por_100k", "log_populacao", "semana_sen", "semana_cos",
    "temp_media4", "temp_min4", "umid_media4", "receptivo4",
]


def _exposicao(variaveis: pd.DataFrame) -> np.ndarray:
    """População em unidades de 100 mil habitantes."""
    return np.exp(variaveis["log_populacao"].to_numpy()) / 1e5


def serie_completa(casos: pd.DataFrame) -> pd.DataFrame:
    """Série consolidada no formato de serie_entrada, para treino (origem = -1)."""
    return casos[["geocodigo", "t"]].assign(origem=-1, casos_entrada=casos["casos"])


def montar_alvos(variaveis: pd.DataFrame, casos: pd.DataFrame, horizonte: int) -> pd.Series:
    """log(1 + casos consolidados) da semana t + horizonte, alinhado às linhas de variaveis."""
    futuro = casos[["geocodigo", "t", "casos"]].assign(t=casos["t"] - horizonte)
    alinhado = variaveis[["geocodigo", "t"]].merge(futuro, on=["geocodigo", "t"], how="left")
    return np.log1p(alinhado["casos"]).set_axis(variaveis.index)


@dataclass
class ModeloQuantis:
    """Um regressor por (horizonte, quantil)."""

    modelos: dict = field(default_factory=dict)

    def treinar(self, variaveis: pd.DataFrame, casos: pd.DataFrame, ultima_semana_alvo: int) -> "ModeloQuantis":
        """Treina só com alvos até ultima_semana_alvo, para não usar o futuro."""
        for h in config.HORIZONTES:
            alvo = montar_alvos(variaveis, casos, h)
            ok = alvo.notna() & (variaveis["t"] + h <= ultima_semana_alvo)
            X, y = variaveis.loc[ok, VARIAVEIS], alvo[ok]
            for q in config.QUANTIS:
                self.modelos[(h, q)] = HistGradientBoostingRegressor(
                    loss="quantile",
                    quantile=q,
                    max_iter=250,
                    learning_rate=0.08,
                    max_leaf_nodes=31,
                    min_samples_leaf=100,
                    random_state=42,
                ).fit(X, y)
            self.modelos[(h, "media")] = HistGradientBoostingRegressor(
                loss="poisson",
                max_iter=250,
                learning_rate=0.08,
                max_leaf_nodes=31,
                min_samples_leaf=100,
                random_state=42,
            ).fit(X, np.expm1(y) / _exposicao(X), sample_weight=_exposicao(X))
        return self

    def prever(self, variaveis: pd.DataFrame) -> pd.DataFrame:
        """Uma linha por (município, origem, horizonte) com os quantis em número de casos."""
        partes = []
        for h in config.HORIZONTES:
            previsto = np.column_stack(
                [self.modelos[(h, q)].predict(variaveis[VARIAVEIS]) for q in config.QUANTIS]
            )
            previsto = np.sort(previsto, axis=1)  # garante q10 <= q50 <= q90
            partes.append(
                variaveis[["origem", "geocodigo", "t"]].assign(
                    horizonte=h,
                    t_alvo=variaveis["t"] + h,
                    q10=np.expm1(previsto[:, 0]).clip(min=0),
                    q50=np.expm1(previsto[:, 1]).clip(min=0),
                    q90=np.expm1(previsto[:, 2]).clip(min=0),
                    media=self.modelos[(h, "media")].predict(variaveis[VARIAVEIS])
                    * _exposicao(variaveis),
                )
            )
        return pd.concat(partes, ignore_index=True)
