import duckdb
import os

DB_PATH = r"Z:\Sistema de Fretes\Bases\banco_sodre.db"
placa_teste = input("Digite a placa para investigar: ").strip().upper()

if not os.path.exists(DB_PATH):
    print("❌ Banco não encontrado na rede Z:")
else:
    con = duckdb.connect(DB_PATH, read_only=True)
    
    print(f"\n--- 1. BUSCA NOS DADOS BRUTOS (dados_brutos) ---")
    try:
        df_bruto = con.execute(f"SELECT * FROM dados_brutos WHERE UPPER(CAST(PLACA AS VARCHAR)) LIKE '%{placa_teste}%' OR UPPER(CAST(CPLACA AS VARCHAR)) LIKE '%{placa_teste}%'").df()
        if not df_bruto.empty:
            print(f"Linhas encontradas: {len(df_bruto)}")
            # Mostra todas as colunas do arquivo bruto e os valores dessa placa
            for col in df_bruto.columns:
                print(f"  • {col}: {df_bruto[col].values}")
        else:
            print("⚠️ Placa não encontrada em dados_brutos!")
    except Exception as e:
        print(f"Erro: {e}")

    print(f"\n--- 2. BUSCA NA VIEW OTIMIZADA (VW_TXT_RAPIDO_OTIMIZADO) ---")
    try:
        df_view = con.execute(f"SELECT * FROM VW_TXT_RAPIDO_OTIMIZADO WHERE PLACA_LIMPA = '{placa_teste}'").df()
        if not df_view.empty:
            print(df_view[['PLACA_LIMPA', 'MODELO', 'VALOR_FRETE', 'VALOR_GUINCHO', 'VALOR_PEDAGIO']])
        else:
            print("⚠️ Placa não encontrada na View otimizada!")
    except Exception as e:
        print(f"Erro: {e}")

    con.close()