import os
import re
import io
import sys
import math
from datetime import datetime
import duckdb
import pandas as pd
import unicodedata
import streamlit as st
import gspread

st.set_page_config(page_title="Auditoria de Fretes Turbo", page_icon="⚡", layout="wide")
st.title("⚡ Sistema Logístico de Auditoria")

# --- CAMINHOS DA REDE COMPARTILHADA ---
REDE_DIR = r"Z:\Sistema de Fretes\Bases"
DB_PATH = os.path.join(REDE_DIR, "banco_sodre.db")
TABELAS_PATH = os.path.join(REDE_DIR, "tabelas.xlsx")
CREDENCIAIS_PATH = os.path.join(REDE_DIR, "credenciais.json")

# Checagem inicial de infraestrutura
with st.sidebar:
    st.header("🔍 Status dos Recursos (Rede Z:)")
    st.write("Pasta da Rede:", "✅ Acessível" if os.path.exists(REDE_DIR) else "❌ Inacessível")
    st.write("Banco de Dados:", "✅ Presente" if os.path.exists(DB_PATH) else "❌ Ausente")
    st.write("Tabela de Preços:", "✅ Presente" if os.path.exists(TABELAS_PATH) else "❌ Ausente")
    st.write("Credenciais Google:", "✅ Presente" if os.path.exists(CREDENCIAIS_PATH) else "❌ Ausente")

if not os.path.exists(REDE_DIR):
    st.error(f"🚨 SEM ACESSO À REDE: Não foi possível acessar `{REDE_DIR}`. Verifique a conexão com o disco Z:.")
    st.stop()

CORTE_2026 = pd.to_datetime("2026-03-31 23:59:59")

def unaccent(text):
    if not text or pd.isna(text): return ""
    text = str(text).upper().strip()
    return unicodedata.normalize('NFD', text).encode('ascii', 'ignore').decode('utf-8')

def normalize_strict(text):
    return re.sub(r"[^A-Z0-9]", "", unaccent(text))

def parse_num(val):
    if val is None or val == "" or pd.isna(val): return 0.0
    if isinstance(val, (int, float)): return float(val)
    s = re.sub(r"[^\d.,-]", "", str(val).strip())
    if not s: return 0.0
    if "," in s and "." in s:
        s = s.replace(".", "").replace(",", ".") if s.rfind(",") > s.rfind(".") else s.replace(",", "")
    elif "," in s: s = s.replace(",", ".")
    try: return float(s)
    except: return 0.0

def classificar_veiculo(modelo):
    m = unaccent(modelo)
    if re.search(r"MOTO|BIZ|CG|CB|TITAN|PCX", m): return "MOTO"
    elif re.search(r"CAMINHAO|ONIBUS|SCANIA|VOLVO|IVECO", m): return "PESADO"
    return "LEVE"

def build_tabela_key(cidade, uf, patio):
    return f"{normalize_strict(cidade)}|{normalize_strict(uf)}|{normalize_strict(patio)}"

def extract_cidade_uf(origem_str):
    m = re.search(r"^(.+?)\s*-\s*\[?([A-Z]{2})\]?$", unaccent(origem_str))
    if m: return m.group(1).strip(), m.group(2).strip()
    return unaccent(origem_str), ""

def load_todas_bases():
    cache_cia = {"2024": {}, "2026": {}}
    cache_dist = {}
    if os.path.exists(TABELAS_PATH):
        try:
            xls = pd.ExcelFile(TABELAS_PATH)
            for sheet in xls.sheet_names:
                sheet_upper = sheet.upper().strip()
                ano_detectado = None
                if "2024" in sheet_upper: ano_detectado = "2024"
                elif "2026" in sheet_upper: ano_detectado = "2026"
                
                if ano_detectado:
                    df = pd.read_excel(xls, sheet_name=sheet)
                    cols_upper = [unaccent(str(c)) for c in df.columns]
                    
                    # Localização dinâmica de colunas por nome
                    idx_cid = next((i for i, c in enumerate(cols_upper) if "CIDADE" in c or "ORIGEM" in c), 0)
                    idx_uf = next((i for i, c in enumerate(cols_upper) if "UF" in c or "ESTADO" in c), 1)
                    idx_patio = next((i for i, c in enumerate(cols_upper) if "PATIO" in c or "DESTINO" in c), 2)
                    idx_leve = next((i for i, c in enumerate(cols_upper) if "LEVE" in c or "PASSEIO" in c or "FRETE" in c), 4)
                    idx_moto = next((i for i, c in enumerate(cols_upper) if "MOTO" in c), 6 if len(cols_upper) > 6 else idx_leve)

                    for _, row in df.iterrows():
                        if len(row) > max(idx_cid, idx_uf, idx_patio, idx_leve):
                            c, u, p = str(row.iloc[idx_cid]), str(row.iloc[idx_uf]), str(row.iloc[idx_patio])
                            leve = parse_num(row.iloc[idx_leve])
                            moto = parse_num(row.iloc[idx_moto]) if idx_moto < len(row) else 0.0
                            
                            chave = build_tabela_key(c, u, p)
                            cache_cia[ano_detectado][chave] = {"leve": leve, "moto": moto}
                            
                if "DIST" in sheet_upper:
                    df_dist = pd.read_excel(xls, sheet_name=sheet)
                    cols_d = [unaccent(str(c)) for c in df_dist.columns]
                    idx_orig = next((i for i, c in enumerate(cols_d) if "ORIGEM" in c or "CIDADE" in c), 0)
                    idx_uf = next((i for i, c in enumerate(cols_d) if "UF" in c), 1)
                    idx_dest = next((i for i, c in enumerate(cols_d) if "DESTINO" in c or "PATIO" in c), 2)
                    idx_km = next((i for i, c in enumerate(cols_d) if "KM" in c or "DISTANCIA" in c), 4)

                    for _, row in df_dist.iterrows():
                        if len(row) > max(idx_orig, idx_uf, idx_dest, idx_km):
                            c_orig, u_orig, c_dest = str(row.iloc[idx_orig]), str(row.iloc[idx_uf]), str(row.iloc[idx_dest])
                            cache_dist[build_tabela_key(c_orig, u_orig, c_dest)] = parse_num(row.iloc[idx_km])
                            
        except Exception as e:
            st.error(f"⚠️ Erro ao ler a `tabelas.xlsx` na rede Z: {e}")
    return cache_cia, cache_dist

def processar_e_enviar_nuvem(df_in, url_planilha, status_container):
    try:
        status_container.write("1/4 🔗 Conectando ao Banco de Dados DuckDB...")
        if not os.path.exists(DB_PATH):
            return False, "Arquivo banco_sodre.db não encontrado na rede Z:", 0

        con = duckdb.connect(DB_PATH, read_only=True)
        
        status_container.write("2/4 📊 Carregando tabelas de frete e distâncias...")
        tabelas_cache, distancias_cache = load_todas_bases()

        cols_upper = [str(c).upper().strip() for c in df_in.columns]
        
        # BLINDAGEM 1: Evita o erro de JSON (NaN) ao pegar valores vazios
        def get_val(row, col_name):
            try:
                val = row.iloc[cols_upper.index(col_name)]
                if pd.isna(val): return ""
                return val
            except: 
                return ""

        # BLINDAGEM 2: Busca a data correta independentemente do nome da coluna
        def get_data_cad(row):
            for col_nome in ["CADASTRADO", "DT.LOCALIZACAO", "DT_LOCALIZACAO", "DATA", "DATA_CADASTRO", "DT_CAD"]:
                val = get_val(row, col_nome)
                if val and str(val).strip():
                    return str(val).strip()
            return ""

        primeira_seg = unaccent(get_val(df_in.iloc[0], "COMITENTE") or get_val(df_in.iloc[0], "SEGURADORA"))
        is_bradesco = "BRADESCO" in primeira_seg
        regra_calculo = "Bradesco (Por KM)" if is_bradesco else "Tabela CIA Padrão"

        status_container.write("3/4 🔍 Pesquisando placas no banco de dados...")
        buscas = []
        for _, row in df_in.iterrows():
            np, nc, nv = normalize_strict(get_val(row, "PLACA")), normalize_strict(get_val(row, "CHASSI")), normalize_strict(get_val(row, "VISTORIA"))
            if np: buscas.append(np)
            if nc: buscas.append(nc)
            if nv: buscas.append(nv)
            
        historico_db = {}
        if buscas:
            chaves_sql = "','".join(list(set(buscas)))
            query = f"SELECT PLACA_LIMPA, CHASSI_LIMPA, MODELO, PATIO, ORIGEM, UF, VALOR_FRETE, VALOR_GUINCHO, VALOR_PEDAGIO FROM VW_TXT_RAPIDO_OTIMIZADO WHERE PLACA_LIMPA IN ('{chaves_sql}') OR CHASSI_LIMPA IN ('{chaves_sql}')"
            for r in con.execute(query).fetchall():
                placa, chassi = str(r[0] or ""), str(r[1] or "")
                dados = {
                    "modelo": str(r[2] or "N/A"), 
                    "patio": str(r[3] or "N/A"), 
                    "origem": f"{r[4]} - {r[5]}" if r[4] and r[5] else "N/A", 
                    "frete": float(r[6] or 0), 
                    "guincho": float(r[7] or 0), 
                    "pedagio": float(r[8] or 0)
                }
                
                # Garante que um registro vazio do banco não sobrescreva um pedágio preenchido
                if placa and (placa not in historico_db or dados["pedagio"] > historico_db[placa]["pedagio"]):
                    historico_db[placa] = dados
                if chassi and (chassi not in historico_db or dados["pedagio"] > historico_db[chassi]["pedagio"]):
                    historico_db[chassi] = dados

        out_data = []
        for _, row in df_in.iterrows():
            seguradora = get_val(row, "COMITENTE") or get_val(row, "SEGURADORA")
            vistoria, sinistro = get_val(row, "VISTORIA"), get_val(row, "SINISTRO")
            placa, chassi, origem_in = get_val(row, "PLACA"), get_val(row, "CHASSI"), get_val(row, "ORIGEM")
            
            # Puxa a data usando o novo sistema
            data_cad = get_data_cad(row)
            
            np, nc, nv = normalize_strict(placa), normalize_strict(chassi), normalize_strict(vistoria)
            if not np and not nc and not nv: continue
                
            res = historico_db.get(np) or historico_db.get(nc) or historico_db.get(nv)
            modelo, patio_bq, custo_frete, guincho, pedagio, origem_bq = "N/A", "N/A", 0.0, 0.0, 0.0, origem_in 
            if res:
                modelo, patio_bq = res["modelo"], res["patio"]
                if not origem_in: origem_bq = res["origem"]
                custo_frete, guincho, pedagio = res["frete"], res["guincho"], res["pedagio"]

            tipo_veic = classificar_veiculo(modelo)
            cidade, uf = extract_cidade_uf(origem_bq)
            chave_busca = build_tabela_key(cidade, uf, patio_bq)
            
            if is_bradesco:
                frete_tab = 0.0
                km_ida_volta = ""
                if uf.upper() == "RJ": frete_tab, km_ida_volta = 1374.00, "FIXO RJ"
                elif patio_bq != "N/A":
                    km = distancias_cache.get(chave_busca, 0.0)
                    if km > 0: km_ida_volta, frete_tab = km * 2, km * 2 * 2.46
                out_data.append([seguradora, vistoria, sinistro, placa, chassi, modelo, origem_bq, patio_bq, km_ida_volta, frete_tab, pedagio, frete_tab + pedagio, regra_calculo])
                
            else:
                frete_tab = 0.0
                ano_tabela = "2024"
                
                # BLINDAGEM 3: Define se é 2024 ou 2026 com base na data (formato brasileiro)
                if data_cad:
                    try: 
                        dt_parsed = pd.to_datetime(data_cad, format='mixed', dayfirst=True, errors='coerce')
                        if dt_parsed and dt_parsed > CORTE_2026: 
                            ano_tabela = "2026"
                    except: pass
                
                if patio_bq != "N/A": 
                    frete_tab = tabelas_cache[ano_tabela].get(chave_busca, {}).get("moto" if tipo_veic == "MOTO" else "leve", 0.0)
                
                if tipo_veic == "PESADO": frete_tab = 0.0
                
                status = "✅ OK"
                if not res: status = "❌ NÃO LOCALIZADO"
                elif custo_frete > frete_tab and frete_tab > 0: status = "🚨 PREJUÍZO (Custo > Tabela)"
                if uf and uf.upper() != "SP" and guincho == 0: status = "⚠️ FORA DE SP SEM GUINCHO"
                
                out_data.append([seguradora, vistoria, sinistro, placa, chassi, modelo, tipo_veic, origem_bq, patio_bq, frete_tab, guincho, pedagio, frete_tab + guincho + pedagio, custo_frete, status, ano_tabela, regra_calculo])

        status_container.write("4/4 ☁️ Enviando planilha processada para o Google Sheets...")
        
        # Última varredura para garantir que nenhum Float quebre o Sheets
        def limpar_celula(val):
            if pd.isna(val) or val is None: return ""
            if isinstance(val, float) and math.isnan(val): return 0.0
            return val
            
        out_data_limpo = [[limpar_celula(item) for item in linha] for linha in out_data]

        if not os.path.exists(CREDENCIAIS_PATH):
            return False, "Arquivo credenciais.json não encontrado na rede Z:", 0

        gc = gspread.service_account(filename=CREDENCIAIS_PATH)
        sh = gc.open_by_url(url_planilha)
        
        try: ws_aud = sh.worksheet("Auditoria")
        except: ws_aud = sh.add_worksheet(title="Auditoria", rows="1000", cols="20")
        ws_aud.clear()
        
        cabecalho = ["SEGURADORA", "VISTORIA", "SINISTRO", "PLACA", "CHASSI", "MODELO", "ORIGEM", "PATIO", "KM IDA E VOLTA", "FRETE", "PEDÁGIOS", "TOTAL", "REGRA_OCULTA"] if is_bradesco else ["SEGURADORA", "VISTORIA", "SINISTRO", "PLACA", "CHASSI", "MODELO", "TIPO", "ORIGEM", "PATIO", "FRETE", "GUINCHO", "PEDÁGIOS", "TOTAL", "CUSTO PAGO", "STATUS", "ANO_TABELA_OCULTO", "REGRA_OCULTA"]
        
        ws_aud.append_rows([cabecalho] + out_data_limpo, value_input_option='USER_ENTERED')
        
        return True, regra_calculo, len(out_data)

    except Exception as e:
        return False, f"FALHA DETALHADA: {type(e).__name__} - {str(e)}", 0

# --- INTERFACE ---
modo_entrada = st.radio("Método de Entrada:", ["Colar Dados (Ctrl+C / Ctrl+V)", "Carregar Arquivo (Excel)"], horizontal=True)
df_in = None

if modo_entrada == "Carregar Arquivo (Excel)":
    file_upload = st.file_uploader("Carregue a planilha Excel bruta", type=["xlsx"])
    if file_upload: df_in = pd.read_excel(file_upload, sheet_name=0, dtype=str)
else:
    texto_colado = st.text_area("Copie os dados com o cabeçalho no Excel e cole aqui (Ctrl+V):", height=200)
    if texto_colado:
        try:
            df_in = pd.read_csv(io.StringIO(texto_colado), sep='\t', dtype=str)
            st.success(f"✅ Identificamos {len(df_in)} linhas copiadas!")
        except Exception as err: 
            st.error(f"Erro ao ler os dados colados: {err}")

LINK_FIXO_PLANILHA = "https://docs.google.com/spreadsheets/d/1V4E4uqKJWuzCfi08UMFMu43Fjh5FVC4qfaADD0fjVTQ/edit"

if df_in is not None and not df_in.empty:
    if st.button("⚡ Processar Turbo e Enviar", use_container_width=True):
        status_box = st.status("Processando dados...", expanded=True)
        sucesso, regra_usada, total_processado = processar_e_enviar_nuvem(df_in, LINK_FIXO_PLANILHA, status_box)
        
        if sucesso:
            status_box.update(label="✅ Processamento Concluído com Sucesso!", state="complete", expanded=False)
            st.success(f"✅ Enviado para o Google Sheets! Regra aplicada: **{regra_usada}** ({total_processado} linhas).")
            st.link_button("🔗 ABRIR PLANILHA NO GOOGLE SHEETS", LINK_FIXO_PLANILHA, use_container_width=True)
        else:
            status_box.update(label="❌ Falha no Processamento!", state="error", expanded=True)
            st.error(f"🚨 Ocorreu um erro no processamento:\n\n`{regra_usada}`")