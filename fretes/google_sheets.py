"""Envio do resultado para o Google Sheets (conta de serviço: credenciais.json)."""
from __future__ import annotations

import math
from pathlib import Path

from . import config


def _celula(v):
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return ""
    return v


def enviar(abas: dict[str, tuple[list[str], list[dict]]], url: str | None = None,
           credenciais: Path | str | None = None) -> str:
    """abas = {"Auditoria": (cabecalho, linhas), ...}. Cada aba é limpa e
    reescrita. Devolve a URL da planilha."""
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
