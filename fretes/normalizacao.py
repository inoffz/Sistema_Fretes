"""Funções puras de limpeza: placa, data, número, texto e cabeçalho.

Nada aqui acessa disco ou banco, então tudo é fácil de testar.
"""
from __future__ import annotations

import re
import unicodedata
from datetime import date

# Na conversão para Mercosul, o 2º dígito da placa vira letra: 0=A, 1=B ... 9=J.
# Ex.: AXD-1113  ->  AXD1B13
_LETRA_PARA_DIGITO = {chr(ord("A") + i): str(i) for i in range(10)}
_RE_PLACA = re.compile(r"^[A-Z]{3}[0-9][0-9A-J][0-9]{2}$")
_RE_DATA = re.compile(r"^\s*(\d{1,2})/(\d{1,2})/(\d{4})\s*$")


def limpar_placa(valor: str | None) -> str:
    """'aaa-1b23 ' -> 'AAA1B23'. Tira tudo que não é letra/número."""
    if not valor:
        return ""
    return re.sub(r"[^A-Z0-9]", "", valor.upper())


def chave_placa(valor: str | None) -> str:
    """Chave de busca que iguala a placa antiga e a Mercosul.

    'AXD-1113' e 'AXD1B13' viram a mesma chave 'AXD1113'.
    Se não parecer uma placa, devolve só a versão limpa.
    """
    p = limpar_placa(valor)
    if _RE_PLACA.match(p):
        return p[:4] + _LETRA_PARA_DIGITO.get(p[4], p[4]) + p[5:]
    return p


def eh_placa(valor: str | None) -> bool:
    return bool(_RE_PLACA.match(limpar_placa(valor)))


def formatar_placa(valor: str | None) -> str:
    """'AAA1B23' -> 'AAA-1B23' (só para exibir)."""
    p = limpar_placa(valor)
    return f"{p[:3]}-{p[3:]}" if _RE_PLACA.match(p) else p


def data_iso(valor: str | None) -> str | None:
    """'05/01/2011' -> '2011-01-05'. Datas vazias, inválidas ou a
    data "zero" do Delphi (30/12/1899) viram None."""
    if not valor:
        return None
    m = _RE_DATA.match(valor)
    if not m:
        return None
    dia, mes, ano = (int(x) for x in m.groups())
    if ano < 1990:
        return None
    try:
        return date(ano, mes, dia).isoformat()
    except ValueError:
        return None


def parece_data(valor: str | None) -> bool:
    return bool(valor) and bool(_RE_DATA.match(valor))


def numero(valor: str | None) -> float | None:
    """Converte valor monetário brasileiro. Vazio -> None (= não lançado).

    '126,6' -> 126.6 | '1.234,56' -> 1234.56 | '0' -> 0.0 | '' -> None
    """
    if valor is None:
        return None
    s = valor.strip().replace("R$", "").replace(" ", "")
    if not s:
        return None
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    try:
        return round(float(s), 2)
    except ValueError:
        return None


def texto(valor: str | None) -> str | None:
    """Tira espaços sobrando (inclusive TAB e espaços duplos). Vazio -> None."""
    if valor is None:
        return None
    s = " ".join(valor.split())
    return s or None


def sem_acento(valor: str) -> str:
    nfkd = unicodedata.normalize("NFKD", valor)
    return "".join(c for c in nfkd if not unicodedata.combining(c))


def nome_coluna(valor: str) -> str:
    """'Nº Controle' -> 'ncontrole' | 'Estadia Orig.' -> 'estadiaorig'."""
    s = sem_acento(valor.replace("º", "").replace("°", "")).lower()
    return re.sub(r"[^a-z0-9]", "", s)
