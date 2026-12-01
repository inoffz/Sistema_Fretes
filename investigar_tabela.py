import pandas as pd
import os

TABELAS_PATH = r"Z:\Sistema de Fretes\Bases\tabelas.xlsx"
cidade_busca = "PITANGUEIRAS"

if not os.path.exists(TABELAS_PATH):
    print(f"❌ Arquivo não encontrado na rede: {TABELAS_PATH}")
else:
    xls = pd.ExcelFile(TABELAS_PATH)
    print(f"📄 Abas identificadas no Excel: {xls.sheet_names}\n")
    
    for sheet in xls.sheet_names:
        print(f"================ ABA: {sheet} ================")
        df = pd.read_excel(xls, sheet_name=sheet)
        
        # Procura por Pitangueiras em qualquer coluna
        mask = df.astype(str).apply(lambda row: row.str.contains(cidade_busca, case=False, na=False)).any(axis=1)
        df_filtro = df[mask]
        
        if df_filtro.empty:
            print("  ⚠️ Nenhuma linha encontrada para PITANGUEIRAS nesta aba.\n")
        else:
            for idx, row in df_filtro.iterrows():
                print(f"  📍 Linha {idx + 2} do Excel:")
                for col_idx, val in enumerate(row.values):
                    nome_col = df.columns[col_idx]
                    print(f"     • Coluna [{col_idx}] ({nome_col}): {val}")
                print("-" * 50)