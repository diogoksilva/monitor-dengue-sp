"""Painel de monitoramento e previsão de dengue nos municípios de São Paulo.

Uso:
    streamlit run src/app.py
"""

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src import config  # noqa: E402

# Cores validadas (contraste e daltonismo) com o validador de paletas do projeto.
COR_OBSERVADO = "#257de0"
COR_PREVISAO = "#f47230"
COR_TEXTO_2 = "#666666"
CORES_FAIXAS = ["#84b9f3", "#519ced", "#2370cd", "#1757ac", "#0e3d7e"]
# Faixas fixas de incidência semanal (casos por 100 mil habitantes por semana).
LIMITES_INCIDENCIA = [0, 5, 20, 50, 100, np.inf]
ROTULOS_INCIDENCIA = ["até 5", "5 a 20", "20 a 50", "50 a 100", "mais de 100"]
ESTADO = "Estado de São Paulo (total)"
CONFIG_PLOTLY = {"scrollZoom": False, "displaylogo": False, "locale": "pt-BR"}
POP_MINIMA_RANKING = 20_000

st.set_page_config(page_title="Dengue em SP: monitor e previsão", layout="wide")


# --- Formatação pt-BR --------------------------------------------------------------
def fmt_int(valor: float) -> str:
    return f"{valor:,.0f}".replace(",", ".")


def fmt_dec(valor: float, casas: int = 1) -> str:
    return f"{valor:,.{casas}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def fmt_pct(fracao: float, casas: int = 0) -> str:
    return fmt_dec(fracao * 100, casas) + "%"


def fmt_data(data: pd.Timestamp) -> str:
    return f"{data:%d/%m/%Y}"


MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]


def eixo_datas(fig: go.Figure, inicio: pd.Timestamp, fim: pd.Timestamp) -> None:
    """Marcas do eixo de datas em português (o Plotly não traduz os meses)."""
    meses = max(1, round((fim - inicio).days / 30.4))
    passo = 1 if meses <= 8 else 2 if meses <= 16 else 3 if meses <= 30 else 6
    marcas = pd.date_range(inicio.to_period("M").to_timestamp(), fim, freq=f"{passo}MS")
    fig.update_xaxes(tickvals=marcas, ticktext=[f"{MESES[d.month - 1]}/{d:%y}" for d in marcas])


# --- Dados ---------------------------------------------------------------------------
def versao_dos_dados() -> str:
    """Muda sempre que algum arquivo de dados muda (por exemplo, na atualização semanal)."""
    arquivos = sorted(config.PROCESSADOS.glob("*.*"))
    return "|".join(f"{a.name}:{a.stat().st_mtime_ns}:{a.stat().st_size}" for a in arquivos)


@st.cache_data(max_entries=1)
def carregar(versao: str) -> dict:
    """Lê os dados do painel. A versão entra na chave do cache: dados novos invalidam o cache."""
    p = config.PROCESSADOS
    dados = {
        nome: pd.read_parquet(p / f"{nome}.parquet")
        for nome in [
            "serie", "previsoes", "atraso", "municipios", "backtest_estado", "backtest_metricas",
            "analise_anual", "analise_sazonalidade", "analise_capital", "analise_porte",
        ]
    }
    dados["faixa_estado"] = pd.read_parquet(p / "faixa_estado.parquet")
    dados["metadados"] = json.loads((p / "metadados.json").read_text(encoding="utf-8"))
    with open(p / "malha_sp.geojson", encoding="utf-8") as f:
        dados["malha"] = json.load(f)
    return dados


def recorte(dados: dict, local: str) -> tuple[pd.DataFrame, pd.DataFrame, int]:
    """Série semanal e previsões do local escolhido (um município ou o estado)."""
    serie, previsoes, municipios = dados["serie"], dados["previsoes"], dados["municipios"]
    if local == ESTADO:
        s = serie.groupby("inicio_semana", as_index=False)[
            ["casos", "casos_corrigido", "casos_est", "casos_est_min", "casos_est_max", "populacao"]
        ].sum()
        s["defasagem"] = serie.groupby("inicio_semana")["defasagem"].first().to_numpy()
        p = previsoes.groupby(["horizonte", "inicio_semana_alvo"], as_index=False)["media"].sum()
        p = p.merge(dados["faixa_estado"], left_on="horizonte", right_index=True)
        p["q50"] = p["media"]
        p["q10"] = p["media"] * p["fator_q10"]
        p["q90"] = p["media"] * p["fator_q90"]
        populacao = int(s["populacao"].iloc[-1])
    else:
        geocodigo = municipios.loc[municipios["municipio"] == local, "geocodigo"].iloc[0]
        s = serie[serie["geocodigo"] == geocodigo].copy()
        p = previsoes[previsoes["geocodigo"] == geocodigo].copy()
        populacao = int(s["populacao"].iloc[-1])
    return s.sort_values("inicio_semana"), p.sort_values("horizonte"), populacao


# --- Gráficos ------------------------------------------------------------------------
def layout_base(fig: go.Figure, altura: int) -> go.Figure:
    fig.update_layout(
        height=altura,
        margin=dict(l=0, r=0, t=10, b=0),
        hoverlabel=dict(bgcolor="white", font_size=13),
        separators=",.",
        plot_bgcolor="white",
    )
    return fig


def grafico_serie(s: pd.DataFrame, p: pd.DataFrame, semanas: int) -> go.Figure:
    s = s.tail(semanas)
    recente = s[s["defasagem"] < config.DEFASAGENS_ATRASO]
    consolidado = s[s["defasagem"] >= config.DEFASAGENS_ATRASO - 1]
    fig = go.Figure()

    # Faixa de 80% da previsão.
    fig.add_trace(
        go.Scatter(
            x=list(p["inicio_semana_alvo"]) + list(p["inicio_semana_alvo"][::-1]),
            y=list(p["q90"]) + list(p["q10"][::-1]),
            fill="toself",
            mode="lines",
            fillcolor="rgba(244,114,48,0.18)",
            line=dict(width=0),
            hoverinfo="skip",
            name="Faixa de 80% da previsão",
        )
    )
    # Casos consolidados.
    fig.add_trace(
        go.Scatter(
            x=consolidado["inicio_semana"],
            y=consolidado["casos"],
            mode="lines",
            line=dict(color=COR_OBSERVADO, width=2),
            name="Notificações (consolidadas)",
            customdata=consolidado["casos"].map(fmt_int),
            hovertemplate="Semana de %{x|%d/%m/%Y}<br>%{customdata} notificações<extra></extra>",
        )
    )
    # Semanas recentes: estimativa com o atraso corrigido...
    fig.add_trace(
        go.Scatter(
            x=recente["inicio_semana"],
            y=recente["casos_corrigido"],
            mode="lines+markers",
            line=dict(color=COR_OBSERVADO, width=2, dash="dot"),
            marker=dict(size=8),
            name="Estimativa com atraso corrigido",
            customdata=np.column_stack(
                [recente["casos_corrigido"].map(fmt_int), recente["casos"].map(fmt_int)]
            ),
            hovertemplate=(
                "Semana de %{x|%d/%m/%Y}<br>Estimativa final: %{customdata[0]}"
                "<br>Notificadas até agora: %{customdata[1]}<extra></extra>"
            ),
        )
    )
    # ... e o que já foi notificado.
    fig.add_trace(
        go.Bar(
            x=recente["inicio_semana"],
            y=recente["casos"],
            marker=dict(color="rgba(37,125,224,0.35)", cornerradius=3),
            name="Já notificadas",
            width=4 * 24 * 3600 * 1000,
            hoverinfo="skip",
        )
    )
    # Previsão (mediana/média) ligada à última semana.
    ultima = recente.iloc[[-1]] if len(recente) else consolidado.iloc[[-1]]
    fig.add_trace(
        go.Scatter(
            x=list(ultima["inicio_semana"]) + list(p["inicio_semana_alvo"]),
            y=list(ultima["casos_corrigido"]) + list(p["q50"]),
            mode="lines+markers",
            line=dict(color=COR_PREVISAO, width=2, dash="dash"),
            marker=dict(size=8),
            name="Previsão",
            customdata=np.column_stack(
                [
                    [""] + list(p["q50"].map(fmt_int)),
                    [""] + list(p["q10"].map(fmt_int)),
                    [""] + list(p["q90"].map(fmt_int)),
                ]
            ),
            hovertemplate=(
                "Semana de %{x|%d/%m/%Y}<br>Previsão: %{customdata[0]} notificações"
                "<br>Faixa de 80%: %{customdata[1]} a %{customdata[2]}<extra></extra>"
            ),
        )
    )
    fig.update_xaxes(showgrid=False)
    eixo_datas(fig, s["inicio_semana"].min(), p["inicio_semana_alvo"].max())
    fig.update_yaxes(gridcolor="#eeeeee", rangemode="tozero", tickformat=",.0f")
    fig.update_layout(
        legend=dict(orientation="h", y=1.08, x=0, itemclick=False, itemdoubleclick=False),
        bargap=0,
    )
    return layout_base(fig, 420)


def grafico_atraso(atraso: pd.DataFrame) -> go.Figure:
    a = atraso.sort_values("defasagem")
    rotulos = ["última semana" if d == 0 else f"{d} sem. antes" for d in a["defasagem"]]
    fig = go.Figure(
        go.Bar(
            x=rotulos,
            y=a["completude"],
            marker=dict(color=COR_OBSERVADO, cornerradius=4),
            text=[fmt_pct(c) for c in a["completude"]],
            textposition="outside",
            cliponaxis=False,
            hovertemplate="%{x}: %{text} das notificações já registradas<extra></extra>",
        )
    )
    fig.update_yaxes(visible=False, range=[0, 1.15])
    fig.update_xaxes(showgrid=False, tickfont=dict(size=11))
    return layout_base(fig, 200)


def grafico_mapa(tabela: pd.DataFrame, malha: dict) -> go.Figure:
    dados = tabela.copy()
    dados["faixa"] = pd.cut(
        dados["incidencia_prevista"], LIMITES_INCIDENCIA, labels=ROTULOS_INCIDENCIA, right=False
    ).astype(str)
    fig = go.Figure()
    for rotulo, cor in zip(ROTULOS_INCIDENCIA, CORES_FAIXAS):
        parte = dados[dados["faixa"] == rotulo]
        fig.add_trace(
            go.Choropleth(
                geojson=malha,
                featureidkey="properties.code_muni",
                locations=parte["geocodigo"].astype(str),
                z=np.ones(len(parte)),
                colorscale=[[0, cor], [1, cor]],
                showscale=False,
                showlegend=True,
                name=rotulo,
                marker_line_color="white",
                marker_line_width=0.5,
                customdata=np.column_stack(
                    [
                        parte["municipio"],
                        parte["incidencia_prevista"].map(fmt_dec),
                        parte["casos_previstos"].map(fmt_int),
                    ]
                ),
                hovertemplate=(
                    "<b>%{customdata[0]}</b><br>%{customdata[1]} notificações por 100 mil hab. por semana"
                    "<br>%{customdata[2]} notificações previstas nas próximas 4 semanas<extra></extra>"
                ),
            )
        )
    fig.update_geos(fitbounds="locations", visible=False)
    fig.update_layout(
        legend=dict(
            title_text="Notificações por 100 mil hab. por semana",
            orientation="h",
            y=1.02,
            x=0,
            itemclick=False,
            itemdoubleclick=False,
        )
    )
    return layout_base(fig, 460)


def grafico_ranking(tabela: pd.DataFrame) -> go.Figure:
    top = (
        tabela[tabela["populacao"] >= POP_MINIMA_RANKING]
        .nlargest(15, "incidencia_prevista")
        .sort_values("incidencia_prevista")
    )
    fig = go.Figure(
        go.Bar(
            x=top["incidencia_prevista"],
            y=top["municipio"],
            orientation="h",
            marker=dict(color=COR_OBSERVADO, cornerradius=4),
            text=top["incidencia_prevista"].map(fmt_dec),
            textposition="outside",
            cliponaxis=False,
            customdata=top["casos_previstos"].map(fmt_int),
            hovertemplate="<b>%{y}</b><br>%{text} por 100 mil hab. por semana"
            "<br>%{customdata} notificações previstas em 4 semanas<extra></extra>",
        )
    )
    fig.update_xaxes(visible=False, range=[0, top["incidencia_prevista"].max() * 1.15])
    fig.update_layout(bargap=0.3)
    return layout_base(fig, 460)


def grafico_backtest(estado: pd.DataFrame, horizonte: int) -> go.Figure:
    b = estado[(estado["metodo"] == "modelo") & (estado["horizonte"] == horizonte)]
    real = b[b["cenario"] == "dados_completos"].sort_values("inicio_semana")
    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=real["inicio_semana"], y=real["real"], mode="lines",
            line=dict(color="#191919", width=2), name="Notificações reais",
            customdata=real["real"].map(fmt_int),
            hovertemplate="%{x|%d/%m/%Y}<br>Real: %{customdata}<extra></extra>",
        )
    )
    for cenario, nome, cor, traco in [
        ("com_correcao", "Previsão corrigindo o atraso", COR_PREVISAO, "solid"),
        ("sem_correcao", "Previsão ignorando o atraso", "#9c9c9c", "dot"),
    ]:
        c = b[b["cenario"] == cenario].sort_values("inicio_semana")
        fig.add_trace(
            go.Scatter(
                x=c["inicio_semana"], y=c["media"], mode="lines",
                line=dict(color=cor, width=2, dash=traco), name=nome,
                customdata=c["media"].map(fmt_int),
                hovertemplate="%{x|%d/%m/%Y}<br>" + nome + ": %{customdata}<extra></extra>",
            )
        )
    fig.update_xaxes(showgrid=False)
    eixo_datas(fig, real["inicio_semana"].min(), real["inicio_semana"].max())
    fig.update_yaxes(gridcolor="#eeeeee", rangemode="tozero", tickformat=",.0f")
    fig.update_layout(legend=dict(orientation="h", y=1.1, x=0, itemclick=False, itemdoubleclick=False))
    return layout_base(fig, 380)


def grafico_anual(anual: pd.DataFrame) -> go.Figure:
    a = anual.copy()
    ultimo = a["ano"].max()
    cores = [COR_OBSERVADO if ano != ultimo else "rgba(37,125,224,0.45)" for ano in a["ano"]]
    fig = go.Figure(
        go.Bar(
            x=a["ano"].astype(str),
            y=a["por_100k"],
            marker=dict(color=cores, cornerradius=4),
            text=a["por_100k"].map(fmt_int),
            textposition="outside",
            cliponaxis=False,
            customdata=np.column_stack([a["notificacoes"].map(fmt_int)]),
            hovertemplate="<b>%{x}</b><br>%{text} por 100 mil hab.<br>%{customdata[0]} notificações<extra></extra>",
        )
    )
    fig.update_yaxes(visible=False, range=[0, a["por_100k"].max() * 1.12])
    fig.update_xaxes(showgrid=False, tickfont=dict(size=11))
    return layout_base(fig, 300)


def grafico_sazonalidade(saz: pd.DataFrame) -> go.Figure:
    fig = go.Figure(
        go.Bar(
            x=[MESES[m - 1] for m in saz["mes"]],
            y=saz["participacao"],
            marker=dict(color=COR_OBSERVADO, cornerradius=4),
            text=[fmt_pct(v) for v in saz["participacao"]],
            textposition="outside",
            cliponaxis=False,
            hovertemplate="%{x}: %{text} das notificações do ano<extra></extra>",
        )
    )
    fig.update_yaxes(visible=False, range=[0, saz["participacao"].max() * 1.15])
    fig.update_xaxes(showgrid=False)
    return layout_base(fig, 260)


def grafico_capital(cap: pd.DataFrame) -> go.Figure:
    c = cap[cap["ano"] >= cap["ano"].max() - 9]
    fig = go.Figure()
    fig.add_trace(
        go.Bar(
            x=c["ano"].astype(str), y=c["fatia_notificacoes"], name="Fatia das notificações do estado",
            marker=dict(color=COR_OBSERVADO, cornerradius=4),
            text=[fmt_pct(v) for v in c["fatia_notificacoes"]], textposition="outside", cliponaxis=False,
            hovertemplate="%{x}: %{text} das notificações<extra></extra>",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=c["ano"].astype(str), y=c["fatia_populacao"], name="Fatia da população do estado",
            mode="lines", line=dict(color="#191919", width=2, dash="dash"),
            hovertemplate="População: %{y:.1%}<extra></extra>",
        )
    )
    fig.update_yaxes(visible=False, range=[0, max(c["fatia_notificacoes"].max(), 0.3) * 1.2])
    fig.update_xaxes(showgrid=False)
    fig.update_layout(legend=dict(orientation="h", y=1.15, x=0, itemclick=False, itemdoubleclick=False))
    return layout_base(fig, 280)


def tabela_regioes(dados: dict, ultima: pd.Timestamp, nivel: str = "regiao") -> pd.DataFrame:
    """Últimas 4 semanas x mesmas 4 semanas do ano anterior, por região.

    nivel: "regiao" (11 regiões intermediárias do IBGE) ou "regiao_imediata" (53).
    """
    municipios = dados["municipios"][["geocodigo", nivel]].rename(columns={nivel: "regiao"})
    serie = dados["serie"].merge(municipios, on="geocodigo")
    atual = serie[serie["inicio_semana"] > ultima - pd.Timedelta(weeks=4)]
    inicio_ant = ultima - pd.Timedelta(weeks=55)
    anterior = serie[serie["inicio_semana"].between(inicio_ant, inicio_ant + pd.Timedelta(weeks=3))]
    pop = serie[serie["inicio_semana"] == ultima].groupby("regiao")["populacao"].sum()
    prev = dados["previsoes"].merge(municipios, on="geocodigo")
    r = pd.DataFrame(
        {
            "atual": atual.groupby("regiao")["casos_corrigido"].sum(),
            "anterior": anterior.groupby("regiao")["casos"].sum(),
            "previsto": prev.groupby("regiao")["media"].sum(),
            "populacao": pop,
        }
    )
    r["por_100k"] = r["atual"] / r["populacao"] * 1e5
    r["var_ano"] = r["atual"] / r["anterior"] - 1
    r["var_prev"] = r["previsto"] / r["atual"] - 1
    return r.sort_values("por_100k", ascending=False).reset_index()


# --- Abas ----------------------------------------------------------------------------
def aba_monitor(dados: dict, ultima: pd.Timestamp) -> None:
    municipios = dados["municipios"]
    locais = [ESTADO] + sorted(municipios["municipio"])
    c1, c2 = st.columns([2, 3])
    local = c1.selectbox("Local", locais)
    semanas = c2.segmented_control(
        "Período do gráfico", ["6 meses", "1 ano", "2 anos"], default="1 ano"
    ) or "1 ano"
    n_semanas = {"6 meses": 26, "1 ano": 52, "2 anos": 104}[semanas]

    s, p, populacao = recorte(dados, local)
    ultima_linha = s.iloc[-1]
    prev_4 = p["q50"].sum() if local != ESTADO else p["media"].sum()
    ultimas_4 = s["casos_corrigido"].tail(4).sum()

    k1, k2, k3, k4 = st.columns(4)
    k1.metric(
        "Notificações estimadas na última semana",
        fmt_int(ultima_linha["casos_corrigido"]),
        f"{fmt_int(ultima_linha['casos'])} já registradas",
        delta_color="off",
        delta_arrow="off",
        help="O número final será maior que o já registrado: parte das notificações chega com atraso.",
    )
    k2.metric(
        "Por 100 mil habitantes",
        fmt_dec(ultima_linha["casos_corrigido"] / populacao * 1e5),
        "na última semana",
        delta_color="off",
        delta_arrow="off",
    )
    variacao = prev_4 / ultimas_4 - 1 if ultimas_4 else np.nan
    k3.metric(
        "Previsão para as próximas 4 semanas",
        fmt_int(prev_4),
        (("+" if variacao >= 0 else "") + fmt_pct(variacao) + " vs. últimas 4 semanas")
        if np.isfinite(variacao) else None,
        delta_color="inverse",
    )
    if local == ESTADO:
        ultima_sem = dados["serie"][dados["serie"]["inicio_semana"] == ultima]
        alerta = int((ultima_sem["nivel_alerta"] >= 3).sum())
        k4.metric("Municípios em alerta laranja ou vermelho", fmt_int(alerta), "nível do InfoDengue",
                  delta_color="off", delta_arrow="off")
    else:
        nomes = {1: "Verde", 2: "Amarelo", 3: "Laranja", 4: "Vermelho"}
        k4.metric("Nível de alerta (InfoDengue)", nomes.get(int(ultima_linha["nivel_alerta"]), "-"),
                  "na última semana", delta_color="off", delta_arrow="off")

    st.subheader(f"Notificações por semana: {local}")
    st.plotly_chart(grafico_serie(s, p, n_semanas), width="stretch", config=CONFIG_PLOTLY)

    col_txt, col_graf = st.columns([1, 1], vertical_alignment="center")
    with col_txt:
        st.markdown(
            """
**Por que as últimas semanas parecem cair?** Uma notificação de dengue leva dias ou
semanas para chegar ao sistema. Na semana mais recente, só uma parte já foi registrada;
o restante aparece nas semanas seguintes. As barras claras mostram o que já foi
registrado, e a linha pontilhada, a estimativa do total depois que os atrasos chegarem.
O modelo usa essa estimativa: com os números crus, ele veria uma queda que não existe.
"""
        )
    with col_graf:
        st.caption("Quanto das notificações já estava registrado, por semana (todo o estado)")
        st.plotly_chart(grafico_atraso(dados["atraso"]), width="stretch", config=CONFIG_PLOTLY)

    prev = dados["previsoes"].groupby("geocodigo", as_index=False)["q50"].sum()
    tabela = municipios.merge(prev, on="geocodigo").merge(
        dados["serie"][dados["serie"]["inicio_semana"] == ultima][["geocodigo", "populacao"]],
        on="geocodigo",
    )
    tabela["casos_previstos"] = tabela["q50"]
    tabela["incidencia_prevista"] = tabela["q50"] / 4 / tabela["populacao"] * 1e5

    col_mapa, col_rank = st.columns([3, 2])
    with col_mapa:
        st.subheader("Onde a dengue deve crescer")
        st.plotly_chart(grafico_mapa(tabela, dados["malha"]), width="stretch", config=CONFIG_PLOTLY)
        st.caption(
            "Média semanal prevista para as próximas 4 semanas, por 100 mil habitantes. A taxa "
            "permite comparar cidades de tamanhos diferentes (veja a aba Metodologia)."
        )
    with col_rank:
        st.subheader("Maior taxa prevista")
        st.plotly_chart(grafico_ranking(tabela), width="stretch", config=CONFIG_PLOTLY)
        st.caption(
            f"Municípios com {fmt_int(POP_MINIMA_RANKING)} habitantes ou mais. Em cidades muito "
            "pequenas, poucas notificações já geram taxas altas."
        )


def aba_analise(dados: dict, ultima: pd.Timestamp) -> None:
    anual = dados["analise_anual"]
    completos = anual[anual["semanas"] >= 52]
    recorde = completos.loc[completos["por_100k"].idxmax()]
    antes = completos[completos["ano"] < recorde["ano"]]
    maior_antes = antes.loc[antes["por_100k"].idxmax()]
    saz = dados["analise_sazonalidade"]
    mar_abr = saz.loc[saz["mes"].isin([3, 4]), "participacao"].sum()
    fev_mai = saz.loc[saz["mes"].between(2, 5), "participacao"].sum()
    cap = dados["analise_capital"]
    cap10 = cap[cap["ano"] >= cap["ano"].max() - 9]
    menor_cap = cap10.loc[cap10["fatia_notificacoes"].idxmin()]
    maior_cap = cap10.loc[cap10["fatia_notificacoes"].idxmax()]
    regioes = tabela_regioes(dados, ultima)
    lider = regioes.iloc[0]
    subindo = regioes[regioes["var_ano"] > 0]
    altas = regioes.sort_values("var_prev", ascending=False)
    var_estado = regioes["previsto"].sum() / regioes["atual"].sum() - 1
    sinal = lambda v: ("+" if v >= 0 else "") + fmt_pct(v)

    st.subheader("Principais conclusões")
    st.markdown(
        f"""
1. **{int(recorde['ano'])} foi a maior epidemia da série.** Foram {fmt_int(recorde['notificacoes'])}
   notificações, {fmt_int(recorde['por_100k'])} por 100 mil habitantes: cerca de
   {fmt_pct(recorde['por_100k'] / 1e5, 1)} da população do estado. É
   {fmt_dec(recorde['por_100k'] / maior_antes['por_100k'])} vezes o maior ano anterior
   ({int(maior_antes['ano'])}).
2. **A dengue se concentra no fim do verão e no outono.** Março e abril reúnem {fmt_pct(mar_abr)} das notificações
   do ano, e de fevereiro a maio, {fmt_pct(fev_mai)}. A previsão para as próximas semanas
   pega o início dessa subida.
3. **Números absolutos enganam.** A capital tem {fmt_pct(maior_cap['fatia_populacao'], 1)} da
   população, mas sua fatia nas notificações foi de {fmt_pct(menor_cap['fatia_notificacoes'], 1)}
   em {int(menor_cap['ano'])} a {fmt_pct(maior_cap['fatia_notificacoes'], 1)} em {int(maior_cap['ano'])}.
   Por isso o painel compara municípios pela taxa por 100 mil habitantes.
4. **Agora:** nas últimas 4 semanas, a maior taxa é a da região de {lider['regiao']}
   ({fmt_dec(lider['por_100k'])} por 100 mil). """
        + (
            (
                f"Só a região de {subindo['regiao'].iloc[0]} está"
                if len(subindo) == 1
                else f"{len(subindo)} de {len(regioes)} regiões ({', '.join(subindo['regiao'])}) estão"
            )
            + " acima do mesmo período do ano passado; as demais estão abaixo."
            if len(subindo)
            else "Todas as regiões estão abaixo do mesmo período do ano passado."
        )
        + f"""
5. **Para as próximas 4 semanas,** as maiores altas previstas são nas regiões de
   {altas.iloc[0]['regiao']} ({sinal(altas.iloc[0]['var_prev'])}), {altas.iloc[1]['regiao']}
   ({sinal(altas.iloc[1]['var_prev'])}) e {altas.iloc[2]['regiao']} ({sinal(altas.iloc[2]['var_prev'])}).
   No estado, a previsão é de {sinal(var_estado)} em relação às últimas 4 semanas."""
    )

    c1, c2 = st.columns([3, 2])
    with c1:
        st.markdown("**Notificações por ano, por 100 mil habitantes**")
        st.plotly_chart(grafico_anual(anual), width="stretch", config=CONFIG_PLOTLY)
        st.caption(
            f"Barra clara: {int(anual['ano'].max())}, ano ainda incompleto. Taxas calculadas com a "
            "população atual, para comparar os anos na mesma base."
        )
    with c2:
        st.markdown("**Em que mês acontecem as notificações**")
        st.plotly_chart(grafico_sazonalidade(saz), width="stretch", config=CONFIG_PLOTLY)
        st.caption("Participação de cada mês no total, somando os anos completos desde 2010.")

    c3, c4 = st.columns([2, 3])
    with c3:
        st.markdown("**Capital: fatia das notificações x fatia da população**")
        st.plotly_chart(grafico_capital(cap), width="stretch", config=CONFIG_PLOTLY)
    with c4:
        st.markdown("**Regiões: últimas 4 semanas**")
        nivel = st.segmented_control(
            "Divisão regional",
            ["11 regiões intermediárias", "53 regiões imediatas"],
            default="11 regiões intermediárias",
            label_visibility="collapsed",
        ) or "11 regiões intermediárias"
        tabela = (
            regioes if nivel.startswith("11") else tabela_regioes(dados, ultima, "regiao_imediata")
        )
        exibir = tabela.rename(
            columns={
                "regiao": "Região",
                "atual": "Notificações (4 sem.)",
                "por_100k": "Por 100 mil hab.",
                "var_ano": "vs. ano anterior",
                "var_prev": "Previsão p/ 4 sem.",
            }
        )[["Região", "Notificações (4 sem.)", "Por 100 mil hab.", "vs. ano anterior", "Previsão p/ 4 sem."]]
        st.dataframe(
            exibir.style.format(fmt_int, subset=["Notificações (4 sem.)"])
            .format(fmt_dec, subset=["Por 100 mil hab."])
            .format(sinal, subset=["vs. ano anterior", "Previsão p/ 4 sem."]),
            hide_index=True,
            width="stretch",
            height=min(35 * (len(exibir) + 1) + 3, 455),
        )
        st.caption(
            "Divisão regional do IBGE: as 53 regiões imediatas detalham as 11 intermediárias. "
            "\"vs. ano anterior\" compara com as mesmas 4 semanas de "
            "um ano antes; \"Previsão\" compara as próximas 4 semanas previstas com as últimas 4."
        )


def aba_confiabilidade(dados: dict) -> None:
    st.subheader("O modelo é confiável? Teste nas temporadas de 2023 a 2026")
    st.markdown(
        """
Para cada semana desde 2023, o modelo foi treinado só com os dados anteriores e previu as
semanas seguintes. Como a API entrega os dados já consolidados, o atraso de notificação
foi **simulado**: em cada data, as semanas mais recentes foram "cortadas" na proporção
que costuma estar registrada. A linha cinza mostra o que acontece se esse atraso for ignorado.
"""
    )
    h = st.segmented_control(
        "Previsão feita com antecedência de", [1, 2, 3, 4], default=2,
        format_func=lambda x: f"{x} semana" + ("s" if x > 1 else ""),
    ) or 2
    st.plotly_chart(grafico_backtest(dados["backtest_estado"], h), width="stretch", config=CONFIG_PLOTLY)

    estado = dados["backtest_estado"].assign(
        erro=lambda d: (d["media"] - d["real"]).abs() / d["real"]
    )
    erro = estado.groupby(["metodo", "cenario", "horizonte"])["erro"].median()
    cob = dados["backtest_metricas"].set_index(["metodo", "cenario", "horizonte"])["cobertura_80"]
    b1, b2, b3 = st.columns(3)
    b1.metric("Erro no total do estado", fmt_pct(erro[("modelo", "com_correcao", h)], 1),
              f"ignorando o atraso: {fmt_pct(erro[('modelo', 'sem_correcao', h)], 1)}",
              delta_color="off", delta_arrow="off")
    b2.metric("Referência: repetir a última semana", fmt_pct(erro[("persistencia", "com_correcao", h)], 1),
              "erro do método ingênuo", delta_color="off", delta_arrow="off")
    b3.metric("Faixa de 80% acertou", fmt_pct(cob[("modelo", "com_correcao", h)], 1),
              "dos municípios e semanas", delta_color="off", delta_arrow="off")
    st.caption("Erro percentual mediano da previsão do total semanal do estado.")
    st.markdown(
        """
**Leitura:** ignorar o atraso faz a previsão errar por volta de 2/3, sempre para baixo. Com a
correção, o erro fica perto do que se teria com dados completos, e o modelo erra menos que a
referência ingênua. **Limite:** no pico recorde de 2024, a previsão ficou abaixo do real e
indicou a queda antes da hora. Modelos treinados com o histórico têm dificuldade com eventos
maiores que tudo o que já viram.
"""
    )


def aba_metodologia() -> None:
    st.subheader("Escolhas do projeto e por quê")
    st.markdown(
        f"""
**Notificações, não casos confirmados.** O InfoDengue conta as notificações de dengue (casos
suspeitos). Parte delas é descartada depois da investigação, que leva semanas ou meses. As
notificações são o sinal mais rápido e o mesmo que o InfoDengue usa nos alertas, por isso o
projeto prevê notificações. O número oficial de casos prováveis é menor.

**Taxa por 100 mil habitantes.** Em números absolutos, as cidades grandes sempre aparecem no
topo só porque têm mais gente. A capital, sozinha, tem cerca de 1/4 da população do estado.
Dividir pela população e multiplicar por 100 mil põe todos os municípios na mesma escala:
1.000 notificações significam uma epidemia em uma cidade de 30 mil habitantes e uma semana
tranquila em São Paulo. 100 mil é a base usada pelo Ministério da Saúde e pelo InfoDengue.

**Correção do atraso.** Usa a estimativa do InfoDengue para cada município, que modela o atraso
local. Sem ela, divide as notificações pela fração que costuma estar registrada no estado.

**Escala logarítmica no modelo.** Epidemias crescem de forma multiplicativa (dobram, triplicam),
e as contagens vão de 0 a dezenas de milhares. Em log, um aumento de 10 para 20 e outro de
1.000 para 2.000 têm o mesmo peso, e o modelo aprende o ritmo de crescimento.

**Um modelo para todos os municípios.** Com as variáveis em escala relativa (log e taxa), cidades
pequenas, com poucos dados, aprendem com o padrão das grandes.

**Mediana e faixa de 80%.** Uma previsão sem incerteza engana. Para cada município, o modelo
prevê a mediana e uma faixa onde o valor real deve cair 8 em cada 10 vezes. O teste confirmou
essa calibração.

**Média para somar o estado.** Com contagens pequenas, a mediana fica abaixo da média, e somar
as medianas de 645 municípios subestima o total. O total do estado usa a previsão da média, feita
como taxa por 100 mil habitantes (modelo Poisson ponderado pela população). A faixa do total vem
dos erros observados no teste.

**Faixas fixas no mapa.** As cores do mapa usam limites fixos de notificações por 100 mil
habitantes por semana, e não quintis. Assim, quando a dengue sobe, o mapa escurece; com
quintis, ele pareceria igual em qualquer época.

**Ranking com {fmt_int(POP_MINIMA_RANKING)} habitantes ou mais.** Em uma cidade de 2 mil
habitantes, 5 notificações já viram 250 por 100 mil. O corte evita que o ranking seja
dominado por esse ruído.

**Dados e código:** [InfoDengue](https://info.dengue.mat.br) (Fiocruz/FGV), com dados do SINAN e
de clima. Código, SQL e testes em
[github.com/diogoksilva/monitor-dengue-sp](https://github.com/diogoksilva/monitor-dengue-sp).
Atualização semanal automática pelo GitHub Actions.
"""
    )


# --- Página --------------------------------------------------------------------------
def main() -> None:
    try:
        dados = carregar(versao_dos_dados())
    except FileNotFoundError:
        st.warning("Dados não encontrados. Rode `python -m src.previsao` antes de abrir o painel.")
        st.stop()

    meta = dados["metadados"]
    ultima = pd.Timestamp(meta["ultima_semana"])
    st.title("Dengue em São Paulo: monitor e previsão")
    st.caption(
        f"Notificações semanais de dengue nos 645 municípios paulistas e previsão para as próximas "
        f"4 semanas. Dados do InfoDengue até a semana de {fmt_data(ultima)}; atualizado em "
        f"{fmt_data(pd.Timestamp(meta['atualizado_em']))}."
    )
    monitor, analise, confiabilidade, metodologia = st.tabs(
        ["Monitor e previsão", "Análise", "O modelo é confiável?", "Metodologia e escolhas"]
    )
    with monitor:
        aba_monitor(dados, ultima)
    with analise:
        aba_analise(dados, ultima)
    with confiabilidade:
        aba_confiabilidade(dados)
    with metodologia:
        aba_metodologia()


if __name__ == "__main__":
    main()
