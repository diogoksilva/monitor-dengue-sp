"""Abre o dashboard no Streamlit Cloud e o acorda se estiver hibernando."""

from playwright.sync_api import sync_playwright

URL = "https://dengue-sao-paulo.streamlit.app/"
BOTAO_ACORDAR = "Yes, get this app back up!"


def main() -> None:
    with sync_playwright() as p:
        navegador = p.chromium.launch()
        pagina = navegador.new_page()
        pagina.goto(URL, wait_until="domcontentloaded", timeout=60_000)
        pagina.wait_for_timeout(10_000)

        botao = pagina.get_by_role("button", name=BOTAO_ACORDAR)
        if botao.count() > 0:
            print("App hibernando: acordando...")
            botao.first.click()
            pagina.wait_for_timeout(90_000)
        else:
            print("App já estava acordado.")

        navegador.close()


if __name__ == "__main__":
    main()
