"""Envio do resultado para o Google Sheets (conta de serviço: credenciais.json)."""
from __future__ import annotations

import math
import os
import sys
from pathlib import Path

from . import config


def preparar_certificados() -> Path | None:
    """Monta um arquivo de certificados (CA) para a conexão segura com o Google.

    Junta o cacert.pem do pacote certifi (se existir) com os certificados
    instalados no Windows. Assim funciona mesmo se o .exe vier sem o
    cacert.pem, e também em redes de empresa que inspecionam o tráfego
    com certificado próprio.
    """
    import ssl

    pems: list[str] = []
    try:
        import certifi
        origem = Path(certifi.where())
        if origem.exists():
            pems.append(origem.read_text(encoding="utf-8", errors="ignore"))
    except Exception:
        pass
    if sys.platform == "win32":
        for loja in ("ROOT", "CA"):
            try:
                for cert, codificacao, _ in ssl.enum_certificates(loja):
                    if codificacao == "x509_asn":
                        pems.append(ssl.DER_cert_to_PEM_cert(cert))
            except Exception:
                continue
    if not pems:
        return None
    destino = config.CAMINHO_BANCO.parent / "certificados.pem"
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text("\n".join(pems), encoding="utf-8")
    os.environ["REQUESTS_CA_BUNDLE"] = str(destino)
    os.environ["SSL_CERT_FILE"] = str(destino)
    return destino


def _celula(v):
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return ""
    return v


def enviar(abas: dict[str, tuple[list[str], list[dict]]], url: str | None = None,
           credenciais: Path | str | None = None) -> str:
    """abas = {"Auditoria": (cabecalho, linhas), ...}. Cada aba é limpa e
    reescrita. Devolve a URL da planilha."""
    preparar_certificados()
    import gspread  # importado aqui: o resto do sistema funciona sem ele

    credenciais = Path(credenciais or config.CREDENCIAIS)
    url = url or config.PLANILHA_GOOGLE
    if not credenciais.exists():
        raise FileNotFoundError(f"credenciais.json não encontrado em {credenciais}")

    planilha = gspread.service_account(filename=str(credenciais)).open_by_url(url)
    for nome, (cabecalho, linhas) in abas.items():
        valores = [cabecalho] + [[_celula(lin.get(c)) for c in cabecalho] for lin in linhas]
        try:
            aba = planilha.worksheet(nome)
        except gspread.WorksheetNotFound:
            aba = planilha.add_worksheet(title=nome, rows=max(len(valores) + 10, 100), cols=len(cabecalho) + 2)
        aba.clear()
        if aba.row_count < len(valores) or aba.col_count < len(cabecalho):
            aba.resize(rows=max(aba.row_count, len(valores) + 10), cols=max(aba.col_count, len(cabecalho)))
        aba.update(values=valores, range_name="A1", value_input_option="USER_ENTERED")
    return url
