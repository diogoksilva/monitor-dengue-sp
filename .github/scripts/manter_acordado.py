"""Abre os dashboards no Streamlit Cloud e acorda os que estiverem hibernando.

Os dois repositórios do portfólio (dengue e MPE) rodam este mesmo script e
visitam os dois apps. Assim, se o agendamento do GitHub atrasar ou pular uma
execução em um repositório, o outro cobre.
"""

import sys

from playwright.sync_api import TimeoutError as PlaywrightTimeout
from playwright.sync_api import sync_playwright

APPS = [
    "https://dengue-sao-paulo.streamlit.app/",
    "https://mpe-sp.streamlit.app/",
]
BOTAO_ACORDAR = "Yes, get this app back up!"


def visitar(navegador, url: str) -> bool:
    """Visita o app; se estiver hibernando, clica para acordar. Retorna se deu certo."""
    pagina = navegador.new_page()
    try:
        pagina.goto(url, wait_until="domcontentloaded", timeout=60_000)
        pagina.wait_for_timeout(10_000)

        botao = pagina.get_by_role("button", name=BOTAO_ACORDAR)
        if botao.count() == 0:
            print(f"{url}: já estava acordado.")
            return True

        print(f"{url}: hibernando, acordando...")
        botao.first.click()
        try:
            botao.first.wait_for(state="detached", timeout=180_000)
        except PlaywrightTimeout:
            print(f"{url}: o botão continuou na tela; o app pode não ter acordado.")
            return False
        pagina.wait_for_timeout(30_000)  # deixa o app terminar de carregar
        print(f"{url}: acordado.")
        return True
    except Exception as erro:  # noqa: BLE001 - registra e segue para o próximo app
        print(f"{url}: falha ao visitar ({erro}).")
        return False
    finally:
        pagina.close()


def main() -> None:
    with sync_playwright() as p:
        navegador = p.chromium.launch()
        resultados = [visitar(navegador, url) for url in APPS]
        navegador.close()
    if not all(resultados):
        sys.exit(1)  # marca a execução como falha no GitHub


if __name__ == "__main__":
    main()
