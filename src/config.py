"""Caminhos, fontes e parâmetros do projeto."""

from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
DADOS = RAIZ / "data"
BRUTOS = DADOS / "raw"
FOTOS = DADOS / "snapshots"
PROCESSADOS = DADOS / "processed"
SQL = RAIZ / "sql"

# Histórico completo baixado da API (uma linha por município e semana, versão mais recente).
ARQUIVO_HISTORICO = BRUTOS / "infodengue_sp.parquet"
ARQUIVO_MUNICIPIOS = BRUTOS / "municipios_sp.parquet"
ARQUIVO_BANCO = PROCESSADOS / "dengue.duckdb"

# --- Fontes --------------------------------------------------------------------------
URL_INFODENGUE = "https://info.dengue.mat.br/api/alertcity"
URL_MUNICIPIOS_IBGE = (
    "https://servicodados.ibge.gov.br/api/v1/localidades/estados/35/municipios?view=nivelado"
)
ANO_INICIAL = 2010

# Colunas da API que o projeto usa.
COLUNAS_API = {
    "SE": "semana",                # semana epidemiológica AAAASS
    "data_iniSE": "inicio_semana",
    "casos": "casos",              # casos notificados até a data da consulta
    "casos_est": "casos_est",      # estimativa do InfoDengue com o atraso corrigido
    "casos_est_min": "casos_est_min",
    "casos_est_max": "casos_est_max",
    "p_inc100k": "incidencia_100k",
    "nivel": "nivel_alerta",       # 1 verde, 2 amarelo, 3 laranja, 4 vermelho
    "Rt": "rt",
    "pop": "populacao",
    "tempmed": "temp_media",
    "tempmin": "temp_min",
    "umidmed": "umid_media",
    "receptivo": "receptivo",      # clima favorável ao mosquito
    "versao_modelo": "versao",
}

# Na atualização semanal, as semanas recentes são baixadas de novo porque são revisadas.
SEMANAS_REVISADAS = 12

# --- Modelo -------------------------------------------------------------------------
HORIZONTES = [1, 2, 3, 4]          # semanas à frente
QUANTIS = [0.1, 0.5, 0.9]          # faixa de 80% e mediana
DEFASAGENS_ATRASO = 8              # semanas em que o atraso de notificação ainda pesa
