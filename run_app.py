import gspread
import pandas
import duckdb
import os
import sys
import threading
import webbrowser
import time
import streamlit.web.cli as stcli

def abrir_navegador():
    time.sleep(3)
    webbrowser.open("http://localhost:8501")

def main():
    if getattr(sys, 'frozen', False):
        application_path = sys._MEIPASS
    else:
        application_path = os.path.dirname(os.path.abspath(__file__))
        
    os.chdir(application_path)
    script_path = os.path.join(application_path, 'app.py')

    threading.Thread(target=abrir_navegador, daemon=True).start()

    sys.argv = [
        "streamlit",
        "run",
        script_path,
        "--server.headless=true",
        "--global.developmentMode=false"
    ]
    
    sys.exit(stcli.main())

if __name__ == '__main__':
    main()