import pandas as pd
import duckdb
import os
import glob
import time
import shutil
import re
import unicodedata
import warnings

warnings.simplefilter(action='ignore', category=pd.errors.PerformanceWarning)

PASTA_BRUTOS = r"C:\Users\nicolas.santos\Desktop\Sistema_Fretes\arquivos_brutos"
DB_REDE = r"Z:\Sistema de Fretes\Bases\banco_sodre.db"
DB_LOCAL = r"C:\Users\nicolas.santos\Desktop\Sistema_Fretes\banco_sodre_temp.db"

def normalizar_texto(texto):
    if pd.isna(texto) or not texto: return ""
    s = str(texto).upper().strip()
    return unicodedata.normalize('NFD', s).encode('ascii', 'ignore').decode('utf-8')

def limpar_numero_br(val):
    if pd.isna(val) or val is None: return "0.0"
    s = re.sub(r'[^\d.,-]', '', str(val).strip())
    if not s: return "0.0"
    if ',' in s and '.' in s:
        s = s.replace('.', '').replace(',', '.') if s.rfind(',') > s.rfind('.') else s.replace(',', '')
    elif ',' in s:
        s = s.replace(',', '.')
    try:
        return str(float(s))
    except:
        return "0.0"

def normalizar_colunas(df):
    col_map = {}
    for col in df.columns:
        c_norm = normalizar_texto(col)
        c_clean = re.sub(r'[^A-Z0-9]', '', c_norm)
        
        if c_clean in ['PLACA', 'CPLACA']:
            col_map[col] = 'PLACA'
        elif c_clean in ['CHASSI', 'CHASSIORIG', 'CCHASSIORIG']:
            col_map[col] = 'CHASSI'
        elif c_clean in ['VALORPEDAGIO', 'PEDAGIO', 'PEDAGIOVALOR', 'VPEDAGIO', 'VALORPEDAGIOS']:
            col_map[col] = 'VALOR_PEDAGIO'
        elif c_clean in ['VALORFRETE', 'FRETE', 'VFRETE', 'VALORFRETES']:
            col_map[col] = 'VALOR_FRETE'
        elif c_clean in ['VALORGUINCHO', 'GUINCHO', 'VGUINCHO', 'VALORGUINCHEIRO', 'GUINCHEIROVALOR']:
            col_map[col] = 'VALOR_GUINCHO'
        elif c_clean in ['MODELO', 'VEICULO', 'DESCMODELO', 'CMODELO']:
            col_map[col] = 'MODELO'
        elif c_clean in ['PATIO', 'LOCALPATIO']:
            col_map[col] = 'PATIO'
        elif c_clean in ['ORIGEM', 'CIDADEORIGEM']:
            col_map[col] = 'ORIGEM'
        elif c_clean in ['UF', 'UFORIGEM', 'ESTADO']:
            col_map[col] = 'UF'
            
    df = df.rename(columns=col_map)
    # Remove colunas duplicadas mantendo a primeira ocorrência
    return df.loc[:, ~df.columns.duplicated(keep='first')]

def atualizar_banco():
    print("🔄 Iniciando Atualização do Banco com Mapeamento Universal...")
    arquivos = glob.glob(os.path.join(PASTA_BRUTOS, "*.txt")) + glob.glob(os.path.join(PASTA_BRUTOS, "*.csv"))
    
    if not arquivos:
        print(f"⚠️ Nenhum arquivo encontrado em {PASTA_BRUTOS}.")
        return
        
    dfs_validos = []
    
    for f in arquivos:
        nome_arquivo = os.path.basename(f)
        try:
            df = pd.read_csv(f, sep=';', dtype=str, encoding='latin1', on_bad_lines='skip')
            df.columns = [str(c).upper().strip() for c in df.columns]
            df = normalizar_colunas(df)
            
            if 'PLACA' in df.columns or 'CHASSI' in df.columns:
                dfs_validos.append(df)
                print(f"✅ APROVADO: {nome_arquivo} ({len(df)} linhas)")
            else:
                print(f"⚠️ IGNORADO: {nome_arquivo}")
        except Exception as e:
            print(f"❌ ERRO em '{nome_arquivo}': {e}")

    if not dfs_validos:
        print("\n❌ NENHUM ARQUIVO VÁLIDO ENCONTRADO.")
        return
        
    print("\n📦 Unificando relatórios e higienizando valores numéricos...")
    df_final = pd.concat(dfs_validos, ignore_index=True)

    colunas_obrigatorias = ['PLACA', 'CHASSI', 'MODELO', 'PATIO', 'ORIGEM', 'UF', 'VALOR_FRETE', 'VALOR_GUINCHO', 'VALOR_PEDAGIO']
    for col in colunas_obrigatorias:
        if col not in df_final.columns:
            df_final[col] = '0.0' if 'VALOR_' in col else ''

    # Converte e limpa R$, pontos e vírgulas dos valores numéricos
    df_final['VALOR_FRETE'] = df_final['VALOR_FRETE'].apply(limpar_numero_br)
    df_final['VALOR_GUINCHO'] = df_final['VALOR_GUINCHO'].apply(limpar_numero_br)
    df_final['VALOR_PEDAGIO'] = df_final['VALOR_PEDAGIO'].apply(limpar_numero_br)
    df_final.fillna('', inplace=True)

    print("⚡ Gravando banco otimizado no seu computador...")
    try:
        if os.path.exists(DB_LOCAL):
            os.remove(DB_LOCAL)
            
        con = duckdb.connect(DB_LOCAL)
        con.register('df_final_view', df_final)
        con.execute("CREATE OR REPLACE TABLE dados_brutos AS SELECT * FROM df_final_view")
        
        con.execute("""
            CREATE OR REPLACE VIEW VW_TXT_RAPIDO_OTIMIZADO AS
            SELECT 
                UPPER(TRIM(PLACA)) as PLACA_LIMPA,
                UPPER(TRIM(CHASSI)) as CHASSI_LIMPA,
                MODELO,
                PATIO,
                ORIGEM,
                UF,
                TRY_CAST(VALOR_FRETE AS DOUBLE) as VALOR_FRETE,
                TRY_CAST(VALOR_GUINCHO AS DOUBLE) as VALOR_GUINCHO,
                TRY_CAST(VALOR_PEDAGIO AS DOUBLE) as VALOR_PEDAGIO
            FROM dados_brutos
        """)
        con.close()
        
        print("🚚 Transferindo banco atualizado para a rede Z:...")
        shutil.copy2(DB_LOCAL, DB_REDE)
        os.remove(DB_LOCAL)
        
        print("🚀 SUCESSO! Banco de dados atualizado com os valores de pedágio e frete mapeados.")
        
    except Exception as e:
        print(f"❌ Erro ao gravar: {e}")

if __name__ == '__main__':
    atualizar_banco()
    time.sleep(5)