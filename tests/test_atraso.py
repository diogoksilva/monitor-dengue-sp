import unittest

import numpy as np
import pandas as pd

from src.backtest import perfil_completude, persistencia, series_simuladas
from src.previsao import serie_corrigida


def casos_ficticios(semanas: int = 70, valor: int = 100) -> pd.DataFrame:
    inicio = pd.Timestamp("2025-01-05")
    return pd.DataFrame(
        {
            "geocodigo": 1,
            "t": np.arange(semanas),
            "inicio_semana": [inicio + pd.Timedelta(weeks=i) for i in range(semanas)],
            "casos": valor,
            "casos_est": np.nan,
        }
    )


class TestPerfil(unittest.TestCase):
    def test_semanas_antigas_ficam_completas(self):
        atraso = pd.DataFrame({"defasagem": [0, 1, 2], "completude": [0.3, 0.8, 0.95]})
        perfil = perfil_completude(atraso)
        self.assertEqual(len(perfil), 8)
        np.testing.assert_allclose(perfil[:3], [0.3, 0.8, 0.95])
        self.assertTrue((perfil[3:] == 1).all())


class TestSerieCorrigida(unittest.TestCase):
    def test_usa_estimativa_do_infodengue_e_nunca_reduz(self):
        casos = casos_ficticios(10)
        casos.loc[9, ["casos", "casos_est"]] = [30, 90]    # última semana: estimativa disponível
        casos.loc[8, ["casos", "casos_est"]] = [80, np.nan]  # sem estimativa: usa o perfil
        casos.loc[7, ["casos", "casos_est"]] = [100, 50]   # estimativa abaixo do notificado
        completude = np.array([0.3, 0.8, 0.9, 1, 1, 1, 1, 1])
        r = serie_corrigida(casos, completude)
        self.assertEqual(r.loc[9, "casos_corrigido"], 90)
        self.assertAlmostEqual(r.loc[8, "casos_corrigido"], 100)  # 80 / 0,8
        self.assertEqual(r.loc[7, "casos_corrigido"], 100)        # nunca menos que o notificado
        self.assertEqual(r.loc[0, "casos_corrigido"], 100)        # semana antiga intacta


class TestSimulacao(unittest.TestCase):
    def test_atraso_simulado_so_nas_semanas_recentes(self):
        casos = casos_ficticios(70, valor=1000)
        completude = np.array([0.3, 0.8, 0.9, 0.95, 1, 1, 1, 1])
        series = series_simuladas(casos, [69], completude, np.random.default_rng(0))
        sem = series["sem_correcao"].set_index("t")["casos_entrada"]
        com = series["com_correcao"].set_index("t")["casos_entrada"]
        completo = series["dados_completos"].set_index("t")["casos_entrada"]

        self.assertTrue((completo == 1000).all())
        self.assertLess(sem[69], 400)                 # ~30% de 1000
        self.assertTrue((sem[sem.index <= 65] == 1000).all())  # semanas antigas intactas
        self.assertAlmostEqual(com[69], sem[69] / 0.3)

    def test_persistencia_repete_ultima_semana(self):
        serie = pd.DataFrame(
            {"origem": 5, "geocodigo": 1, "t": [4, 5], "casos_entrada": [10.0, 20.0]}
        )
        p = persistencia(serie)
        self.assertEqual(sorted(p["horizonte"]), [1, 2, 3, 4])
        self.assertTrue((p["q50"] == 20).all())
        self.assertEqual(list(p.sort_values("horizonte")["t_alvo"]), [6, 7, 8, 9])


if __name__ == "__main__":
    unittest.main()
