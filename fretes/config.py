"""Configuração de caminhos.

Por padrão tudo é procurado na pasta do projeto (onde ficam
arquivos_brutos/ e tabelas/). Para mudar algum caminho sem mexer no
código, crie um arquivo `config.ini` na pasta do projeto, por exemplo:

    [caminhos]
    arquivos_brutos = Z:\\DESCARTE\\Sistema_Fretes\\arquivos_brutos
    credenciais     = Z:\\Sistema de Fretes\\Bases\\credenciais.json

    [google]
    planilha = https://docs.google.com/spreadsheets/d/.../edit
"""
from __future__ import annotations

import configparser
import os
import sys
from pathlib import Path

PLANILHA_PADRAO = "https://docs.google.com/spreadsheets/d/1V4E4uqKJWuzCfi08UMFMu43Fjh5FVC4qfaADD0fjVTQ/edit"
CREDENCIAIS_ANTIGO = Path(r"Z:\Sistema de Fretes\Bases\credenciais.json")


def _pasta_projeto() -> Path:
    """Pasta que contém arquivos_brutos/.

    No .exe do PyInstaller o programa fica em dist/run_app/, então
    subimos algumas pastas até achar o projeto.
    """
    if getattr(sys, "frozen", False):
        inicio = Path(sys.executable).resolve().parent
    else:
        inicio = Path(__file__).resolve().parent.parent
    for pasta in (inicio, *list(inicio.parents)[:3]):
        if (pasta / "arquivos_brutos").is_dir() or (pasta / "config.ini").is_file():
            return pasta
    return inicio


PASTA_PROJETO = _pasta_projeto()

_ini = configparser.ConfigParser()
_ini.read(PASTA_PROJETO / "config.ini", encoding="utf-8")


def _caminho(chave: str, env: str, padrao: Path) -> Path:
    valor = os.environ.get(env) or _ini.get("caminhos", chave, fallback="").strip()
    return Path(valor) if valor else padrao


def _banco_padrao() -> Path:
    # O banco é só um "cache" montado a partir dos CSVs. Fica no PC de cada
    # usuário: consulta rápida e sem brigar por arquivo na rede.
    local = os.environ.get("LOCALAPPDATA")
    if local:
        return Path(local) / "SistemaFretes" / "banco_fretes.db"
    return PASTA_PROJETO / "banco_fretes.db"


def _credenciais_padrao() -> Path:
    no_projeto = PASTA_PROJETO / "credenciais.json"
    if not no_projeto.exists() and CREDENCIAIS_ANTIGO.exists():
        return CREDENCIAIS_ANTIGO
    return no_projeto


PASTA_BRUTOS = _caminho("arquivos_brutos", "FRETES_PASTA_BRUTOS", PASTA_PROJETO / "arquivos_brutos")
PASTA_TABELAS = _caminho("tabelas", "FRETES_PASTA_TABELAS", PASTA_PROJETO / "tabelas")
CAMINHO_BANCO = _caminho("banco", "FRETES_BANCO", _banco_padrao())
CREDENCIAIS = _caminho("credenciais", "FRETES_CREDENCIAIS", _credenciais_padrao())
PLANILHA_GOOGLE = (os.environ.get("FRETES_PLANILHA")
                   or _ini.get("google", "planilha", fallback="").strip()
                   or PLANILHA_PADRAO)
