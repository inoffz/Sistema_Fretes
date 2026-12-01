import glob
import os
import re
import duckdb
import pandas as pd

# 1. Conecta ao banco de dados local permanente
db_path = "banco_sodre.db"
con = duckdb.connect(db_path)

print("🚀 A iniciar a leitura resiliente dos ficheiros brutos...")

# 2. Localiza todos os ficheiros CSV e TXT na pasta
arquivos = glob.glob("arquivos_brutos/*.csv") + glob.glob(
    "arquivos_brutos/*.txt"
)

if not arquivos:
    print("❌ Nenhum ficheiro encontrado na pasta 'arquivos_brutos'!")
else:
    print(f"📁 Encontrados {len(arquivos)} ficheiro(s). A processar...")

    colunas_esperadas = [
        "dt_pend",
        "dt_limite",
        "entrada",
        "responsa",
        "empresa",
        "num_controle",
        "vistoria",
        "vendido",
        "placa",
        "cplaca",
        "chassi_orig",
        "cchassi_orig",
        "modelo",
        "cmodelo",
        "dt_localizacao",
        "patio",
        "responsavel",
        "origem",
        "uf",
        "guincheiro",
        "valor_guincho",
        "frete",
        "pedagio",
        "munck",
        "estadia_orig",
        "sinistro",
        "contrato",
    ]

    dfs = []
    for f in arquivos:
        nome_f = os.path.basename(f)
        try:
            # Tenta ler com ponto e vírgula (;); se detetar poucas colunas, tenta vírgula (,)
            df = pd.read_csv(
                f, sep=";", dtype=str, encoding="latin1", on_bad_lines="skip"
            )
            if len(df.columns) < 10:
                df = pd.read_csv(
                    f,
                    sep=",",
                    dtype=str,
                    encoding="latin1",
                    on_bad_lines="skip",
                )

            # Garante que o dataframe tem pelo menos 27 colunas
            if len(df.columns) >= 27:
                df = df.iloc[:, :27]
                df.columns = colunas_esperadas
                dfs.append(df)
                print(
                    f"  ✓ {nome_f}: Lido com sucesso ({len(df):,} linhas)."
                )
            else:
                print(
                    f"  ⚠️ {nome_f}: Ignorado (detetadas apenas {len(df.columns)} colunas)."
                )
        except Exception as e:
            print(f"  ❌ Erro ao ler {nome_f}: {e}")

    if dfs:
        print("\n⏳ A consolidar dados e a tratar valores monetários...")
        df_final = pd.concat(dfs, ignore_index=True)

        # Limpeza de texto
        for col in df_final.columns:
            df_final[col] = df_final[col].fillna("").astype(str).str.strip()

        # Função de tratamento perfeito de moeda brasileira
        def clean_money(val):
            val = str(val).strip()
            val = re.sub(r"[^\d.,-]", "", val)
            if not val:
                return 0.0
            if "," in val and "." in val:
                if val.rfind(",") > val.rfind("."):
                    val = val.replace(".", "").replace(",", ".")
                else:
                    val = val.replace(",", "")
            elif "," in val:
                val = val.replace(",", ".")
            try:
                return float(val)
            except:
                return 0.0

        colunas_moeda = [
            "valor_guincho",
            "frete",
            "pedagio",
            "munck",
            "estadia_orig",
        ]
        for col in colunas_moeda:
            df_final[col] = df_final[col].apply(clean_money)

        # Regista no DuckDB
        con.execute("DROP TABLE IF EXISTS TXT_RAPIDO")
        con.register("df_temp", df_final)
        con.execute("CREATE TABLE TXT_RAPIDO AS SELECT * FROM df_temp")

        # Cria a VIEW de otimização
        con.execute("""
        CREATE OR REPLACE VIEW VW_TXT_RAPIDO_OTIMIZADO AS
        SELECT 
            UPPER(placa) AS PLACA,
            REGEXP_REPLACE(UPPER(CAST(placa AS VARCHAR)), '[^A-Z0-9]', '', 'g') AS PLACA_LIMPA,
            UPPER(chassi_orig) AS CHASSI,
            REGEXP_REPLACE(UPPER(CAST(chassi_orig AS VARCHAR)), '[^A-Z0-9]', '', 'g') AS CHASSI_LIMPA,
            UPPER(origem) AS ORIGEM,
            UPPER(uf) AS UF,
            UPPER(modelo) AS MODELO,
            UPPER(patio) AS PATIO,
            frete AS VALOR_FRETE,
            valor_guincho AS VALOR_GUINCHO,
            pedagio AS VALOR_PEDAGIO
        FROM TXT_RAPIDO;
        """)

        qtd = con.execute("SELECT COUNT(*) FROM TXT_RAPIDO").fetchone()[0]
        print(
            f"\n✅ SUCESSO! Banco de dados criado com {qtd:,} linhas"
            " registradas."
        )
        print(
            "💾 O ficheiro 'banco_sodre.db' foi guardado no seu computador e"
            " NUNCA expira."
        )
    else:
        print("❌ Nenhum ficheiro válido pôde ser processado.")

con.close()