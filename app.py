"""Tela do Sistema de Auditoria de Fretes (Streamlit).

Toda a regra de negócio fica no pacote `fretes/`; aqui só tem tela.
Para rodar:  streamlit run app.py   (ou o run_app.exe)
"""
import io

import pandas as pd
import streamlit as st

from fretes import auditoria, config, google_sheets
from fretes import tabelas as tabelas_mod
from fretes.banco import atualizar, conectar, listar_csvs, situacao
from fretes.consulta import buscar, extrair_placas, moeda, para_linhas

st.set_page_config(page_title="Auditoria de Fretes", page_icon="⚡", layout="wide")


# ---------------------------------------------------------------- base de dados

def sincronizar(forcar: bool = False) -> None:
    """Importa planilhas novas/alteradas da pasta arquivos_brutos."""
    with st.status("Verificando planilhas novas em arquivos_brutos...", expanded=True) as caixa:
        st.caption("Na primeira vez lê todos os CSVs pela rede e pode levar alguns minutos. "
                   "Depois, só os arquivos novos ou alterados são lidos.")

        def avisar(msg: str) -> None:
            caixa.write(msg)
            print(msg, flush=True)  # aparece também na janela do PowerShell

        r = atualizar(avisar=avisar, forcar=forcar)
        for erro in r.erros:
            st.warning(erro)
        if r.mudou or forcar:
            caixa.update(label=f"Base atualizada: {r.total_remocoes:,} remoções ({r.segundos:.0f}s)".replace(",", "."),
                         state="complete", expanded=False)
        else:
            caixa.update(label="Base em dia", state="complete", expanded=False)
    st.session_state.sincronizado = True


@st.cache_resource(show_spinner=False)
def _tabelas_cache(assinatura):
    return tabelas_mod.carregar()


def carregar_tabelas() -> tabelas_mod.Tabelas:
    pasta = config.PASTA_TABELAS
    arqs = sorted(pasta.glob("*.csv")) if pasta.exists() else []
    return _tabelas_cache(tuple((a.name, a.stat().st_mtime, a.stat().st_size) for a in arqs))


if not config.PASTA_BRUTOS.exists():
    st.error(f"🚨 Pasta de planilhas não encontrada: `{config.PASTA_BRUTOS}`. "
             "Verifique a conexão com o disco Z: ou o config.ini.")
    st.stop()

st.title("⚡ Sistema Logístico de Auditoria")
if not st.session_state.get("sincronizado"):
    sincronizar()

tabelas = carregar_tabelas()

with st.sidebar:
    st.header("Recursos")
    st.write(f"📁 Planilhas: **{len(listar_csvs(config.PASTA_BRUTOS))}** em `{config.PASTA_BRUTOS}`")
    st.write(f"💲 Tabelas CIA: **{', '.join(t.rotulo for t in tabelas.lista) or 'nenhuma'}**")
    st.write("🔑 Google:", "✅ credenciais ok" if config.CREDENCIAIS.exists() else "❌ credenciais.json ausente")
    for erro in tabelas.erros:
        st.warning(erro)
    if st.button("🔄 Verificar planilhas novas", use_container_width=True):
        sincronizar()


# ---------------------------------------------------------------- telas

aba_aud, aba_cons, aba_base = st.tabs(["🔎 Auditoria", "🚗 Consulta rápida", "📁 Base de dados"])


def _df(linhas: list[dict], colunas: list[str]) -> pd.DataFrame:
    return pd.DataFrame(linhas, columns=colunas)


def _excel(abas: dict[str, pd.DataFrame]) -> bytes:
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as w:
        for nome, df in abas.items():
            df.to_excel(w, sheet_name=nome[:31], index=False)
    return buf.getvalue()


def _abas_google(res: auditoria.Resultado) -> dict:
    """Mesmo formato de antes: tudo Bradesco -> aba 'Auditoria' no layout
    Bradesco. Lote misto -> Bradesco vai para a aba 'Auditoria Bradesco'."""
    abas = {}
    if res.padrao:
        abas["Auditoria"] = (auditoria.CABECALHO_PADRAO, res.padrao)
    if res.bradesco:
        nome = "Auditoria Bradesco" if res.padrao else "Auditoria"
        abas[nome] = (auditoria.CABECALHO_BRADESCO, res.bradesco)
    return abas


with aba_aud:
    modo = st.radio("Como enviar os dados:", ["Colar (Ctrl+C / Ctrl+V)", "Carregar arquivo Excel"], horizontal=True)
    linhas, descricao = [], ""
    if modo.startswith("Carregar"):
        arq = st.file_uploader("Planilha Excel", type=["xlsx", "xls"])
        if arq:
            bruto = pd.read_excel(arq, sheet_name=0, dtype=str, header=None).fillna("")
            linhas, descricao = auditoria.linhas_de_tabela(bruto.values.tolist())
    else:
        texto = st.text_area("Copie do Excel (com o cabeçalho PLACA, CHASSI, VISTORIA, ORIGEM...) "
                             "ou cole só uma lista de placas:", height=200)
        if texto.strip():
            linhas, descricao = auditoria.ler_texto_colado(texto)

    if descricao:
        (st.success if linhas else st.error)(f"Entendi: {descricao}")

    enviar_auto = st.toggle("Enviar para o Google Sheets ao processar", value=True)
    if linhas and st.button("⚡ Processar", type="primary", use_container_width=True):
        con = conectar()
        try:
            st.session_state.resultado = auditoria.auditar(linhas, con, tabelas)
        finally:
            con.close()
        st.session_state.enviado = None
        if enviar_auto:
            try:
                with st.spinner("Enviando para o Google Sheets..."):
                    google_sheets.enviar(_abas_google(st.session_state.resultado))
                st.session_state.enviado = True
            except Exception as e:  # mostra o erro sem perder o resultado
                st.session_state.enviado = f"{type(e).__name__}: {e}"

    res: auditoria.Resultado | None = st.session_state.get("resultado")
    if res:
        pad = _df(res.padrao, auditoria.CABECALHO_PADRAO)
        bra = _df(res.bradesco, auditoria.CABECALHO_BRADESCO)
        st.divider()
        cont = res.contagem_status()
        c = st.columns(5)
        c[0].metric("Linhas", res.total_linhas)
        c[1].metric("✅ OK", cont.get(auditoria.ST_OK, 0))
        c[2].metric("🚨 Prejuízo", cont.get(auditoria.ST_PREJUIZO, 0))
        c[3].metric("❌ Não localizadas", cont.get(auditoria.ST_NAO_LOCALIZADO, 0))
        c[4].metric("A cobrar (total)", moeda(float(pad["TOTAL"].sum() + bra["TOTAL"].sum())))

        if st.session_state.get("enviado") is True:
            st.success("☁️ Enviado para o Google Sheets.")
            st.link_button("🔗 Abrir planilha", config.PLANILHA_GOOGLE)
        elif isinstance(st.session_state.get("enviado"), str):
            st.error(f"Não consegui enviar ao Google Sheets: {st.session_state.enviado}")

        dinheiro = {col: st.column_config.NumberColumn(format="R$ %.2f")
                    for col in ("FRETE", "GUINCHO", "PEDÁGIOS", "TOTAL", "CUSTO PAGO")}
        if len(pad):
            st.subheader(f"Tabela CIA ({len(pad)})")
            filtro = st.multiselect("Filtrar status", sorted(pad["STATUS"].unique()))
            st.dataframe(pad[pad["STATUS"].isin(filtro)] if filtro else pad, hide_index=True,
                         use_container_width=True, column_config=dinheiro)
        if len(bra):
            st.subheader(f"Bradesco por KM ({len(bra)})")
            st.dataframe(bra, hide_index=True, use_container_width=True, column_config=dinheiro)
        if res.ignoradas:
            st.caption(f"{res.ignoradas} linha(s) sem placa, chassi ou vistoria foram ignoradas.")

        b1, b2 = st.columns(2)
        abas_xlsx = {n: df for n, df in (("Auditoria", pad), ("Bradesco", bra)) if len(df)}
        b1.download_button("⬇️ Baixar Excel", _excel(abas_xlsx), "auditoria_fretes.xlsx", use_container_width=True)
        if b2.button("☁️ Enviar para o Google Sheets", use_container_width=True):
            try:
                with st.spinner("Enviando..."):
                    google_sheets.enviar(_abas_google(res))
                st.session_state.enviado = True
            except Exception as e:
                st.session_state.enviado = f"{type(e).__name__}: {e}"
            st.rerun()


with aba_cons:
    st.caption("Cole placas (antigas ou Mercosul) ou chassis, uma por linha ou separadas por espaço.")
    texto = st.text_area("Placas", key="consulta", height=150)
    historico = st.checkbox("Mostrar todas as passagens (histórico)")
    placas = extrair_placas(texto)
    if placas:
        con = conectar()
        try:
            resultados = buscar(placas, con=con)
        finally:
            con.close()
        df = pd.DataFrame(para_linhas(resultados, todas_passagens=historico))
        achadas = sum(r.encontrado for r in resultados)
        st.write(f"**{achadas}** de **{len(resultados)}** encontrada(s).")
        st.dataframe(df, hide_index=True, use_container_width=True)
        st.download_button("⬇️ Baixar Excel", _excel({"Consulta": df}), "consulta_placas.xlsx")


with aba_base:
    st.subheader("Planilhas importadas")
    st.caption(f"Para incluir dados novos, salve o CSV exportado em `{config.PASTA_BRUTOS}` "
               "e clique em verificar. Arquivo apagado da pasta sai da base.")
    st.dataframe(pd.DataFrame(situacao()), hide_index=True, use_container_width=True)
    c1, c2 = st.columns(2)
    if c1.button("🔄 Verificar planilhas novas", key="sync2", use_container_width=True):
        sincronizar()
        st.rerun()
    if c2.button("♻️ Reimportar tudo do zero", use_container_width=True):
        sincronizar(forcar=True)
        st.rerun()

    st.subheader("Tabelas CIA")
    for t in tabelas.lista:
        st.write(f"**{t.nome}**: vale para datas depois de {t.corte:%d/%m/%Y} ({len(t.precos)} rotas)")
    cidade = st.text_input("Procurar cidade nas tabelas")
    if cidade.strip():
        st.dataframe(pd.DataFrame(tabelas.procurar_cidade(cidade)), hide_index=True, use_container_width=True)
