"""Banco SQLite: importação incremental dos CSVs e tabela consolidada.

Como funciona
-------------
1. Cada CSV da pasta arquivos_brutos é registrado na tabela `arquivos`
   com um "hash" (impressão digital do conteúdo).
2. Ao atualizar, só é lido o que é NOVO ou foi ALTERADO. Arquivo apagado
   da pasta tem os dados removidos do banco. Ou seja: o banco sempre
   espelha exatamente o que está na pasta.
3. Cada linha do CSV vira um registro em `lancamentos`. Um mesmo
   Nº Controle costuma ter várias linhas (uma com o frete, outra com o
   guincho, etc.), então os valores são SOMADOS.
4. Se o mesmo Nº Controle aparece em mais de um arquivo (exportações que
   se sobrepõem), vale só o arquivo mais recente (o que tem a data mais
   nova), para não contar duas vezes.
5. O resultado vai para a tabela `remocoes`: 1 linha por Nº Controle,
   já pronta para busca por placa.
"""
from __future__ import annotations

import hashlib
import sqlite3
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable

from . import config
from .leitor_csv import CAMPOS_LANCAMENTO, ArquivoInvalido, Relatorio, ler_csv

VERSAO_ESQUEMA = "4"  # mude quando alterar as tabelas: o banco é recriado sozinho

_ESQUEMA = """
CREATE TABLE IF NOT EXISTS meta (
    chave TEXT PRIMARY KEY,
    valor TEXT
);
CREATE TABLE IF NOT EXISTS arquivos (
    id           INTEGER PRIMARY KEY,
    nome         TEXT NOT NULL UNIQUE,
    hash         TEXT NOT NULL,
    tamanho      INTEGER,
    mtime        REAL,
    data_ref     TEXT,        -- define qual arquivo é o mais recente        -- data mais recente encontrada no arquivo
    lancamentos  INTEGER,
    importado_em TEXT
);
CREATE TABLE IF NOT EXISTS lancamentos (
    arquivo_id            INTEGER NOT NULL,
    linha                 INTEGER,
    controle              INTEGER NOT NULL,
    dt_pend               TEXT,
    dt_entrada            TEXT,
    dt_localizacao        TEXT,
    empresa               TEXT,
    vistoria              TEXT,
    vendido               TEXT,
    placa                 TEXT,
    placa_conferida       TEXT,
    chave_placa           TEXT,
    chave_placa_conferida TEXT,
    chassi                TEXT,
    modelo                TEXT,
    patio                 TEXT,
    origem                TEXT,
    uf                    TEXT,
    guincheiro            TEXT,
    guincho               REAL,
    frete                 REAL,
    pedagio               REAL,
    munck                 REAL,
    estadia               REAL,
    sinistro              TEXT,
    contrato              TEXT
);
CREATE INDEX IF NOT EXISTS ix_lanc_arquivo  ON lancamentos(arquivo_id);
CREATE INDEX IF NOT EXISTS ix_lanc_controle ON lancamentos(controle, arquivo_id);
"""

_CONSOLIDAR = """
DROP TABLE IF EXISTS remocoes;
CREATE TABLE remocoes AS
WITH fonte AS (
    SELECT controle, arquivo_id FROM (
        SELECT d.controle, d.arquivo_id,
               ROW_NUMBER() OVER (PARTITION BY d.controle
                                  ORDER BY a.data_ref DESC, a.id DESC) AS ordem
        FROM (SELECT DISTINCT controle, arquivo_id FROM lancamentos) d
        JOIN arquivos a ON a.id = d.arquivo_id
    ) WHERE ordem = 1
)
SELECT
    l.controle,
    MAX(l.dt_pend)                AS dt_pend,
    MAX(l.dt_entrada)             AS dt_entrada,
    MAX(l.dt_localizacao)         AS dt_localizacao,
    MAX(l.empresa)                AS empresa,
    MAX(l.vistoria)               AS vistoria,
    MAX(l.vendido)                AS vendido,
    MAX(l.placa)                  AS placa,
    MAX(l.placa_conferida)        AS placa_conferida,
    MAX(l.chave_placa)            AS chave_placa,
    MAX(l.chave_placa_conferida)  AS chave_placa_conferida,
    MAX(l.chassi)                 AS chassi,
    MAX(l.modelo)                 AS modelo,
    MAX(l.patio)                  AS patio,
    MAX(l.origem)                 AS origem,
    MAX(l.uf)                     AS uf,
    GROUP_CONCAT(DISTINCT l.guincheiro) AS guincheiro,
    SUM(l.guincho)                AS guincho,
    SUM(l.frete)                  AS frete,
    SUM(l.pedagio)                AS pedagio,
    SUM(l.munck)                  AS munck,
    SUM(l.estadia)                AS estadia,
    MAX(l.sinistro)               AS sinistro,
    MAX(l.contrato)               AS contrato,
    COUNT(*)                      AS n_lancamentos,
    COUNT(*) - COUNT(DISTINCT printf('%s|%s|%s|%s|%s|%s', l.guincheiro,
          l.guincho, l.frete, l.pedagio, l.munck, l.estadia)) AS lancamentos_repetidos,
    l.arquivo_id
FROM lancamentos l
JOIN fonte f ON f.controle = l.controle AND f.arquivo_id = l.arquivo_id
GROUP BY l.controle;

CREATE INDEX ix_rem_placa      ON remocoes(chave_placa);
CREATE INDEX ix_rem_placa_conf ON remocoes(chave_placa_conferida);
CREATE INDEX ix_rem_chassi     ON remocoes(chassi);
CREATE INDEX ix_rem_vistoria   ON remocoes(vistoria);
ANALYZE;
"""


def conectar(caminho: Path | str | None = None) -> sqlite3.Connection:
    caminho = Path(caminho or config.CAMINHO_BANCO)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(caminho, timeout=30)
    con.row_factory = sqlite3.Row
    # O banco pode ficar em pasta de rede (Z:). Nesse caso o modo WAL NÃO é
    # seguro, por isso fica o modo padrão (journal DELETE).
    con.execute("PRAGMA journal_mode=DELETE")
    con.execute("PRAGMA synchronous=NORMAL")
    con.execute("PRAGMA temp_store=MEMORY")
    _preparar(con)
    return con


def _preparar(con: sqlite3.Connection) -> None:
    versao = None
    try:
        row = con.execute("SELECT valor FROM meta WHERE chave='versao'").fetchone()
        versao = row[0] if row else None
    except sqlite3.OperationalError:
        pass
    if versao != VERSAO_ESQUEMA:
        # Estrutura antiga ou banco novo: recria tudo (os CSVs são a fonte).
        for tabela in ("remocoes", "lancamentos", "arquivos", "meta"):
            con.execute(f"DROP TABLE IF EXISTS {tabela}")
        con.executescript(_ESQUEMA)
        con.execute("INSERT INTO meta VALUES ('versao', ?)", (VERSAO_ESQUEMA,))
        con.commit()


def listar_csvs(pasta: Path) -> list[Path]:
    """CSVs da pasta (ignora arquivos temporários do Excel '~$...')."""
    if not pasta.exists():
        return []
    return sorted(
        p for p in pasta.iterdir()
        if p.is_file() and p.suffix.lower() == ".csv" and not p.name.startswith("~$")
    )


@dataclass
class ResultadoAtualizacao:
    novos: list[Relatorio] = field(default_factory=list)
    removidos: list[str] = field(default_factory=list)
    sem_mudanca: int = 0
    erros: list[str] = field(default_factory=list)
    total_remocoes: int = 0
    segundos: float = 0.0

    @property
    def mudou(self) -> bool:
        return bool(self.novos or self.removidos)


def atualizar(
    pasta: Path | str | None = None,
    banco: Path | str | None = None,
    avisar: Callable[[str], None] = print,
    forcar: bool = False,
) -> ResultadoAtualizacao:
    """Sincroniza o banco com a pasta arquivos_brutos.

    forcar=True reimporta tudo do zero.
    """
    inicio = time.perf_counter()
    pasta = Path(pasta or config.PASTA_BRUTOS)
    res = ResultadoAtualizacao()
    con = conectar(banco)
    try:
        if forcar:
            con.execute("DELETE FROM lancamentos")
            con.execute("DELETE FROM arquivos")
            con.commit()

        no_banco = {r["nome"]: r for r in con.execute("SELECT id, nome, hash, tamanho, mtime FROM arquivos")}
        na_pasta = {p.name: p for p in listar_csvs(pasta)}

        for nome in sorted(set(no_banco) - set(na_pasta)):
            con.execute("DELETE FROM lancamentos WHERE arquivo_id=?", (no_banco[nome]["id"],))
            con.execute("DELETE FROM arquivos WHERE id=?", (no_banco[nome]["id"],))
            con.commit()
            res.removidos.append(nome)
            avisar(f"- {nome}: saiu da pasta, dados removidos")

        total = len(na_pasta)
        for i, (nome, caminho) in enumerate(na_pasta.items(), 1):
            info = caminho.stat()
            antigo = no_banco.get(nome)
            # Atalho: mesmo tamanho e mesma data de modificação = não mudou.
            # (evita reler centenas de MB pela rede toda vez que o app abre)
            if antigo and antigo["tamanho"] == info.st_size and antigo["mtime"] == info.st_mtime:
                res.sem_mudanca += 1
                continue
            avisar(f"Lendo {nome} ({i}/{total}, {info.st_size / 1e6:.0f} MB)...")
            try:
                dados = caminho.read_bytes()  # lê da rede UMA vez só
            except OSError as e:
                res.erros.append(f"{nome}: {e}")
                avisar(f"! {nome}: {e}")
                continue
            h = hashlib.sha1(dados).hexdigest()
            if antigo and antigo["hash"] == h:  # só a data mudou (ex.: git pull)
                con.execute("UPDATE arquivos SET mtime=? WHERE id=?", (info.st_mtime, antigo["id"]))
                con.commit()
                res.sem_mudanca += 1
                continue
            try:
                registros, rel = ler_csv(caminho, dados)
            except ArquivoInvalido as e:
                res.erros.append(str(e))
                avisar(f"! {e}")
                continue
            _gravar_arquivo(con, nome, h, info, registros, antigo["id"] if antigo else None)
            res.novos.append(rel)
            del dados
            avisar(f"+ {nome}: {rel.resumo()}")

        if res.mudou or forcar or not _tem_tabela(con, "remocoes"):
            avisar("Consolidando (juntando os arquivos e somando os custos)...")
            con.executescript(_CONSOLIDAR)
            con.commit()
        res.total_remocoes = con.execute("SELECT COUNT(*) FROM remocoes").fetchone()[0]
    finally:
        con.close()
    res.segundos = time.perf_counter() - inicio
    return res


def _gravar_arquivo(con, nome, h, info, registros, id_antigo) -> None:
    # "Data" do arquivo = pendência mais nova; desempate pela localização
    # mais nova (ignorando datas futuras digitadas errado).
    hoje = datetime.now().date().isoformat()
    max_pend = max((r["dt_pend"] for r in registros if r["dt_pend"] and r["dt_pend"] <= hoje), default="")
    max_loc = max((r["dt_localizacao"] for r in registros
                   if r["dt_localizacao"] and r["dt_localizacao"] <= hoje), default="")
    data_ref = f"{max_pend}|{max_loc}"
    colunas = ", ".join(("arquivo_id",) + CAMPOS_LANCAMENTO)
    marcas = ", ".join("?" * (len(CAMPOS_LANCAMENTO) + 1))
    with con:  # transação: ou grava tudo, ou nada
        if id_antigo is not None:
            con.execute("DELETE FROM lancamentos WHERE arquivo_id=?", (id_antigo,))
            con.execute("DELETE FROM arquivos WHERE id=?", (id_antigo,))
        cur = con.execute(
            "INSERT INTO arquivos (nome, hash, tamanho, mtime, data_ref, lancamentos, importado_em) "
            "VALUES (?,?,?,?,?,?,?)",
            (nome, h, info.st_size, info.st_mtime, data_ref, len(registros),
             datetime.now().isoformat(timespec="seconds")),
        )
        arquivo_id = cur.lastrowid
        con.executemany(
            f"INSERT INTO lancamentos ({colunas}) VALUES ({marcas})",
            ((arquivo_id, *(r[c] for c in CAMPOS_LANCAMENTO)) for r in registros),
        )


def _tem_tabela(con, nome: str) -> bool:
    return con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (nome,)).fetchone() is not None


def situacao(banco: Path | str | None = None) -> list[dict]:
    """Lista os arquivos importados (para mostrar na tela)."""
    con = conectar(banco)
    try:
        return [dict(r) for r in con.execute(
            "SELECT nome, substr(data_ref, 1, 10) AS dados_ate, lancamentos, importado_em "
            "FROM arquivos ORDER BY data_ref, nome")]
    finally:
        con.close()
