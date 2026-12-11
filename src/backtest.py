"""Backtest: o modelo teria acertado se fosse usado nas temporadas passadas?

Uso:
    python -m src.backtest

Para cada semana de 2023 a 2026 ("origem"), o modelo prevê as 4 semanas seguintes
usando só o que se sabia naquela data. A API do InfoDengue devolve a versão atual
(já consolidada) dos dados, e não o que estava registrado em cada data passada.
Por isso o atraso de notificação é simulado: em cada origem, os casos das 8 semanas
mais recentes são sorteados (distribuição binomial) na proporção registrada até
então, segundo o perfil de atraso de sql/02_atraso.sql.

Três cenários de entrada são comparados, com o mesmo modelo treinado:
  * sem_correcao:  usa os números incompletos como se fossem finais;
  * com_correcao:  divide os números incompletos pela completude esperada;
  * dados_completos: referência ideal, como se não houvesse atraso.
E dois métodos: o modelo e a persistência ("a próxima semana repete a última"),
que serve de referência mínima.
"""

import numpy as np
import pandas as pd

from . import config
from .banco import calcular_variaveis, conectar, tabela
from .modelo import ModeloQuantis, serie_completa

ANOS_TESTE = [2023, 2024, 2025, 2026]
JANELA = 57  # semanas de histórico que as variáveis usam
CENARIOS = ["sem_correcao", "com_correcao", "dados_completos"]
SEMENTE = 42


def perfil_completude(atraso: pd.DataFrame) -> np.ndarray:
    """completude[d] = fração dos casos registrada d semanas depois; 1 a partir de DEFASAGENS."""
    completude = np.ones(config.DEFASAGENS_ATRASO)
    completude[atraso["defasagem"].to_numpy()] = atraso["completude"].to_numpy()
    return completude


def series_simuladas(
    casos: pd.DataFrame, origens: list[int], completude: np.ndarray, rng: np.random.Generator
) -> dict[str, pd.DataFrame]:
    """Para cada origem, a série das últimas JANELA semanas como era conhecida na época."""
    partes = []
    for origem in origens:
        janela = casos.loc[casos["t"].between(origem - JANELA + 1, origem), ["geocodigo", "t", "casos"]]
        partes.append(janela.assign(origem=origem))
    base = pd.concat(partes, ignore_index=True)

    defasagem = (base["origem"] - base["t"]).to_numpy()
    p = np.where(defasagem < len(completude), completude[np.minimum(defasagem, len(completude) - 1)], 1.0)
    incompleto = rng.binomial(base["casos"].to_numpy(), p)

    colunas = ["origem", "geocodigo", "t"]
    return {
        "sem_correcao": base[colunas].assign(casos_entrada=incompleto),
        "com_correcao": base[colunas].assign(casos_entrada=incompleto / p),
        "dados_completos": base[colunas].assign(casos_entrada=base["casos"]),
    }


def persistencia(serie: pd.DataFrame) -> pd.DataFrame:
    """Previsão ingênua: todas as semanas futuras repetem a última semana conhecida."""
    ultima = serie[serie["t"] == serie["origem"]][["origem", "geocodigo", "t", "casos_entrada"]]
    partes = [
        ultima.assign(
            horizonte=h, t_alvo=ultima["t"] + h, q50=ultima["casos_entrada"], media=ultima["casos_entrada"]
        )
        for h in config.HORIZONTES
    ]
    return pd.concat(partes, ignore_index=True).drop(columns="casos_entrada")


def metricas(previsoes: pd.DataFrame) -> pd.DataFrame:
    """Erros por cenário, método e horizonte."""
    erro = (previsoes["q50"] - previsoes["real"]).abs()
    erro_log = (np.log1p(previsoes["q50"]) - np.log1p(previsoes["real"])).abs()
    dentro = (previsoes["real"] >= previsoes["q10"]) & (previsoes["real"] <= previsoes["q90"])
    vies = np.log1p(previsoes["q50"]) - np.log1p(previsoes["real"])
    return (
        previsoes.assign(erro=erro, erro_log=erro_log, dentro=dentro.where(previsoes["q10"].notna()), vies=vies)
        .groupby(["cenario", "metodo", "horizonte"], as_index=False)
        .agg(
            mae=("erro", "mean"),
            mae_log=("erro_log", "mean"),
            vies_log=("vies", "mean"),
            cobertura_80=("dentro", "mean"),
            n=("erro", "size"),
        )
    )


def executar() -> None:
    con = conectar()
    casos = tabela(con, "casos")
    completude = perfil_completude(tabela(con, "atraso"))
    rng = np.random.default_rng(SEMENTE)

    t_max = int(casos["t"].max())
    # Só avalia semanas-alvo já consolidadas (fora da janela de atraso).
    ultimo_alvo_avaliavel = t_max - config.DEFASAGENS_ATRASO
    treino = calcular_variaveis(con, serie_completa(casos))
    reais = casos[["geocodigo", "t", "casos"]].rename(columns={"t": "t_alvo", "casos": "real"})
    ano_da_semana = casos.drop_duplicates("t").set_index("t")["inicio_semana"].map(lambda d: d.year)

    resultados = []
    for ano in ANOS_TESTE:
        origens = [
            int(t) for t, a in ano_da_semana.items()
            if a == ano and t + max(config.HORIZONTES) <= ultimo_alvo_avaliavel
        ]
        if not origens:
            continue
        # Treino com o que estava consolidado na primeira origem do ano.
        modelo = ModeloQuantis().treinar(treino, casos, origens[0] - config.DEFASAGENS_ATRASO)
        for cenario, serie in series_simuladas(casos, origens, completude, rng).items():
            variaveis = calcular_variaveis(con, serie)
            for metodo, prev in [("modelo", modelo.prever(variaveis)), ("persistencia", persistencia(serie))]:
                resultados.append(prev.assign(cenario=cenario, metodo=metodo, ano=ano))
        print(f"{ano}: {len(origens)} semanas de origem")

    previsoes = pd.concat(resultados, ignore_index=True).merge(reais, on=["geocodigo", "t_alvo"])
    resumo = metricas(previsoes)

    # Total do estado: soma das médias previstas dos municípios contra o total real.
    estado = (
        previsoes.groupby(["cenario", "metodo", "horizonte", "origem", "t_alvo"], as_index=False)[["media", "real"]]
        .sum()
        .merge(casos.drop_duplicates("t")[["t", "inicio_semana"]].rename(columns={"t": "t_alvo"}), on="t_alvo")
    )

    config.PROCESSADOS.mkdir(parents=True, exist_ok=True)
    resumo.to_parquet(config.PROCESSADOS / "backtest_metricas.parquet", index=False)
    estado.to_parquet(config.PROCESSADOS / "backtest_estado.parquet", index=False)

    tabela_resumo = resumo.pivot_table(index=["metodo", "horizonte"], columns="cenario", values="mae_log")
    print("\nErro médio em log(1 + casos), por município e semana (menor é melhor):")
    print(tabela_resumo[CENARIOS].round(3).to_string())
    erro_estado = (estado["media"] - estado["real"]).abs() / estado["real"]
    print("\nErro percentual mediano no total do estado:")
    print(
        estado.assign(erro=erro_estado)
        .pivot_table(index=["metodo", "horizonte"], columns="cenario", values="erro", aggfunc="median")[CENARIOS]
        .round(3)
        .to_string()
    )
    print("\nCobertura da faixa de 80% (modelo):")
    print(
        resumo[resumo["metodo"] == "modelo"]
        .pivot_table(index="horizonte", columns="cenario", values="cobertura_80")[CENARIOS]
        .round(3)
        .to_string()
    )


if __name__ == "__main__":
    executar()
