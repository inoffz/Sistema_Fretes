"""Abre o sistema no navegador. É este arquivo que vira o run_app.exe."""
import os
import sys
import threading
import time
import webbrowser

# Imports só para o PyInstaller enxergar e empacotar as dependências do app.py
import gspread  # noqa: F401
import openpyxl  # noqa: F401
import pandas  # noqa: F401
import streamlit.web.cli as stcli

import fretes  # noqa: F401
import fretes.auditoria  # noqa: F401
import fretes.google_sheets  # noqa: F401
import certifi  # noqa: F401
import fretes.tabelas  # noqa: F401

PORTA = 8501


def abrir_navegador():
    time.sleep(3)
    webbrowser.open(f"http://localhost:{PORTA}")


def main():
    pasta = sys._MEIPASS if getattr(sys, "frozen", False) else os.path.dirname(os.path.abspath(__file__))
    os.chdir(pasta)
    threading.Thread(target=abrir_navegador, daemon=True).start()
    sys.argv = [
        "streamlit", "run", os.path.join(pasta, "app.py"),
        "--server.headless=true",
        "--global.developmentMode=false",
        f"--server.port={PORTA}",
        "--server.maxUploadSize=200",
    ]
    sys.exit(stcli.main())


if __name__ == "__main__":
    main()
