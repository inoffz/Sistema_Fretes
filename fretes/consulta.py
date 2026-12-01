"""Busca de placas (ou chassis) no banco consolidado."""
from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

from .banco import conectar
from .normalizacao import chave_placa, formatar_placa, limpar_placa

_RE_CHASSI = re.compile(r"^[A-HJ-NPR-Z0-9]{17}$")
_LOTE = 300  # limite de parâmetros por consulta no SQLite


@dataclass
class Remocao:
    controle: int
    dt_pend: str | None
    dt_entrada: str | None
    dt_localizacao: str | None
    empresa: str | None
    vistoria: str | None
    vendido: str | None
    placa: str | None
    placa_conferida: str | None
    chassi: str | None
    modelo: str | None
    patio: str | None
    origem: str | None
    uf: str | None
    guincheiro: str | None
    guincho: float | None
    frete: float | None
    pedagio: float | None
    munck: float | None
    estadia: float | None
    sinistro: str | None
    contrato: str | None
    n_lancamentos: int
    lancamentos_repetidos: int

    @property
    def valores_pendentes(self) -> bool:
        """True quando nenhum valor foi lançado ainda (diferente de 'zero')."""
        return all(v is None for v in (self.guincho, self.frete, self.pedagio, self.munck, self.estadia))

    @property
    def custo_total(self) -> float | None:
        if self.valores_pendentes:
            return None
        return round(sum(v or 0 for v in (self.guincho, self.frete, self.pedagio, self.munck, self.estadia)), 2)

    @property
    def alertas(self) -> list[str]:
        a = []
        if self.valores_pendentes:
            a.append("valores ainda não lançados")
        if self.lancamentos_repetidos:
            a.append(f"{self.lancamentos_repetidos} lançamento(s) idêntico(s) repetido(s): conferir")
        if self.placa and self.placa_conferida and chave_placa(self.placa) != chave_placa(self.placa_conferida):
            a.append(f"placa difere da conferida ({formatar_placa(self.placa_conferida)})")
        return a


@dataclass
class ResultadoBusca:
    digitado: str
    chave: str
    remocoes: list[Remocao] = field(default_factory=list)

    @property
    def encontrado(self) -> bool:
        return bool(self.remocoes)

    @property
    def mais_recente(self) -> Remocao | None:
        return self.remocoes[0] if self.remocoes else None


def extrair_placas(texto: str) -> list[str]:
    """Separa as placas coladas pelo usuário (uma por linha, ou separadas
    por espaço, vírgula, ponto e vírgula, tab). Remove repetidas."""
    vistos, saida = set(), []
    for pedaco in re.split(r"[\s,;|]+", texto or ""):
        p = limpar_placa(pedaco)
        if len(p) < 7:
            continue
        chave = p if _RE_CHASSI.match(p) else chave_placa(p)
        if chave not in vistos:
            vistos.add(chave)
            saida.append(pedaco.strip())
    return saida


def _chave_busca(texto: str) -> tuple[str, str]:
    p = limpar_placa(texto)
    if _RE_CHASSI.match(p):
        return "chassi", p
    return "placa", chave_placa(p)


def buscar_por(con: sqlite3.Connection, coluna: str, chaves: Iterable[str]) -> dict[str, list[Remocao]]:
    """Busca em lote numa coluna indexada. coluna: 'placa', 'chassi' ou 'vistoria'.
    Devolve {chave: [remoções]}."""
    colunas_sql = {
        "placa": ("chave_placa", "chave_placa_conferida"),
        "chassi": ("chassi",),
        "vistoria": ("vistoria",),
    }[coluna]
    chaves = sorted({c for c in chaves if c})
    campos = ", ".join(Remocao.__dataclass_fields__)
    extras = ", ".join(c for c in colunas_sql if c not in Remocao.__dataclass_fields__)
    selecao = f"{campos}, {extras}" if extras else campos
    achados: dict[str, list[Remocao]] = {}
    for i in range(0, len(chaves), _LOTE):
        lote = chaves[i:i + _LOTE]
        m = ",".join("?" * len(lote))
        onde = " OR ".join(f"{c} IN ({m})" for c in colunas_sql)
        conjunto = set(lote)
        for row in con.execute(f"SELECT {selecao} FROM remocoes WHERE {onde}", lote * len(colunas_sql)):
            rem = Remocao(**{k: row[k] for k in Remocao.__dataclass_fields__})
            for k in {row[c] for c in colunas_sql}:
                if k in conjunto:
                    achados.setdefault(k, []).append(rem)
    for lista in achados.values():
        lista.sort(key=lambda r: (r.dt_pend or "", r.controle), reverse=True)
    return achados


def buscar(entradas: Iterable[str], banco: Path | str | None = None,
           con: sqlite3.Connection | None = None) -> list[ResultadoBusca]:
    """Busca várias placas/chassis de uma vez. Mantém a ordem digitada.
    Cada resultado traz TODAS as passagens do veículo, a mais recente primeiro."""
    resultados = []
    for e in entradas:
        tipo, chave = _chave_busca(e)
        resultados.append((tipo, ResultadoBusca(digitado=e.strip(), chave=chave)))

    fechar = con is None
    con = con or conectar(banco)
    try:
        por_placa = buscar_por(con, "placa", (r.chave for t, r in resultados if t == "placa"))
        por_chassi = buscar_por(con, "chassi", (r.chave for t, r in resultados if t == "chassi"))
    finally:
        if fechar:
            con.close()

    for tipo, res in resultados:
        res.remocoes = (por_chassi if tipo == "chassi" else por_placa).get(res.chave, [])
    return [r for _, r in resultados]


# --------------------------------------------------------------------------
# Formatação para tela / Excel
# --------------------------------------------------------------------------

def _data_br(iso: str | None) -> str:
    return f"{iso[8:10]}/{iso[5:7]}/{iso[:4]}" if iso else ""


def moeda(v: float | None) -> str:
    if v is None:
        return "-"
    return "R$ " + f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def resumo_texto(rem: Remocao) -> str:
    """Ex.: 'AAA-1B23 entregue em Guarulhos (origem COTIA/SP), frete R$ 230,00,
    guincho R$ 200,00, pedágio R$ 50,00'."""
    placa = formatar_placa(rem.placa or rem.placa_conferida)
    partes = [f"{placa} entregue em {rem.patio or '?'} (origem {rem.origem or '?'}/{rem.uf or '?'})"]
    if rem.valores_pendentes:
        partes.append("valores ainda não lançados")
    else:
        partes.append(f"frete {moeda(rem.frete)}")
        for nome, v in (("guincho", rem.guincho), ("pedágio", rem.pedagio),
                        ("munck", rem.munck), ("estadia", rem.estadia)):
            if v:
                partes.append(f"{nome} {moeda(v)}")
        partes.append(f"total {moeda(rem.custo_total)}")
    return ", ".join(partes)


def para_linhas(resultados: list[ResultadoBusca], todas_passagens: bool = False) -> list[dict]:
    """Achata o resultado numa tabela (lista de dicionários) pronta para
    mostrar na tela ou salvar em Excel. Por padrão traz só a passagem mais
    recente de cada placa; todas_passagens=True traz o histórico completo."""
    linhas = []
    for res in resultados:
        if not res.encontrado:
            linhas.append({"Placa digitada": res.digitado, "Situação": "NÃO ENCONTRADA"})
            continue
        for rem in (res.remocoes if todas_passagens else res.remocoes[:1]):
            linhas.append({
                "Placa digitada": res.digitado,
                "Situação": "OK" if not rem.alertas else "; ".join(rem.alertas),
                "Placa": formatar_placa(rem.placa or rem.placa_conferida),
                "Nº Controle": rem.controle,
                "Passagens": len(res.remocoes),
                "Pátio (entregue em)": rem.patio,
                "Origem": rem.origem,
                "UF": rem.uf,
                "Empresa": rem.empresa,
                "Modelo": rem.modelo,
                "Guincheiro": rem.guincheiro,
                "Frete": rem.frete,
                "Guincho": rem.guincho,
                "Pedágio": rem.pedagio,
                "Munck": rem.munck,
                "Estadia": rem.estadia,
                "Custo total": rem.custo_total,
                "Vendido": rem.vendido,
                "Dt. Pendência": _data_br(rem.dt_pend),
                "Dt. Entrada": _data_br(rem.dt_entrada),
                "Dt. Localização": _data_br(rem.dt_localizacao),
                "Sinistro": rem.sinistro,
                "Chassi": rem.chassi,
            })
    return linhas
