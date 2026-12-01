"""Tabelas de preço CIA (pasta tabelas/).

Cada arquivo "TABELA CIA - AAAA.csv" ou "TABELA CIA - AAAA (dd.mm.aa).csv"
traz: Cidade Origem; Estado Origem; Cidade Destino; Estado Destino;
VL Frete; VL Frete Caminhão; VL Frete Moto; Distância.

Qual tabela vale para cada veículo
----------------------------------
A data entre parênteses é o CORTE: veículos com data DEPOIS dela usam
essa tabela. Ex.: "TABELA CIA - 2026 (31.03.26)" vale a partir de
01/04/2026. Sem data no nome, o corte é 31/12 do ano anterior.
Veículos mais antigos que todas as tabelas usam a mais antiga.

Para colocar uma tabela nova: salve o CSV na pasta tabelas/ seguindo o
mesmo padrão de nome. Não precisa mexer no código.

Pátio -> cidade da tabela
-------------------------
O banco diz o pátio ("Curitiba", "Guarulhos-Soldado"...), mas a tabela
usa a cidade de destino ("SAO JOSE DOS PINHAIS", "GUARULHOS"...). A
tradução fica no arquivo tabelas/patios.csv, que pode ser editado.
Pátio que não está lá é procurado pelo próprio nome.
"""
from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from . import config
from .leitor_csv import decodificar
from .normalizacao import nome_coluna, numero, sem_acento

_RE_NOME = re.compile(r"(\d{4})(?:\s*\((\d{2})\.(\d{2})\.(\d{2,4})\))?")


def chave_cidade(valor: str | None) -> str:
    """'São José dos Pinhais' -> 'SAOJOSEDOSPINHAIS'."""
    return re.sub(r"[^A-Z0-9]", "", sem_acento(valor or "").upper())


def variantes_cidade(cidade: str | None, uf: str | None = None) -> list[str]:
    """Formas alternativas de escrever a cidade, como aparecem no sistema:
    'RESENDE-RJ' -> RESENDE | 'GUARA (GUARAPUAVA)' -> GUARA, GUARAPUAVA."""
    s = sem_acento(cidade or "").upper().strip()
    if uf:
        s = re.sub(rf"\s*[-/]\s*{re.escape(uf.upper())}$", "", s)
    saida = [s]
    m = re.match(r"^(.*?)\s*\((.*)\)\s*$", s)
    if m:
        saida += [m.group(1), m.group(2)]
    saida += [re.sub(r"^(DISTRITO DE|DIST\.?)\s+", "", x) for x in saida]
    vistos, final = set(), []
    for x in saida:
        k = chave_cidade(x)
        if k and k not in vistos:
            vistos.add(k)
            final.append(k)
    return final


@dataclass(frozen=True)
class Preco:
    leve: float
    caminhao: float
    moto: float
    distancia_km: float | None


@dataclass
class Tabela:
    nome: str
    rotulo: str          # ex.: "2026" (vai para a coluna ANO_TABELA)
    corte: date          # vale para datas DEPOIS do corte
    precos: dict[tuple[str, str, str], Preco]

    def preco(self, cidade: str, uf: str, destino: str) -> Preco | None:
        u, d = chave_cidade(uf), chave_cidade(destino)
        for c in variantes_cidade(cidade, uf):
            p = self.precos.get((c, u, d))
            if p:
                return p
        return None


def _ler_tabela(caminho: Path) -> Tabela:
    m = _RE_NOME.search(caminho.stem)
    if not m:
        raise ValueError(f"{caminho.name}: o nome precisa ter o ano (ex.: 'TABELA CIA - 2026 (31.03.26).csv')")
    ano = int(m.group(1))
    if m.group(2):
        a = int(m.group(4))
        corte = date(a + 2000 if a < 100 else a, int(m.group(3)), int(m.group(2)))
    else:
        corte = date(ano - 1, 12, 31)

    leitor = csv.reader(io.StringIO(decodificar(caminho.read_bytes()), newline=""), delimiter=";")
    cab = [nome_coluna(c) for c in next(leitor)]

    def pos(*nomes):
        for n in nomes:
            if n in cab:
                return cab.index(n)
        raise ValueError(f"{caminho.name}: coluna {nomes[0]!r} não encontrada")

    i_cid, i_uf = pos("cidadeorigem"), pos("estadoorigem", "uforigem")
    i_dest = pos("cidadedestino")
    i_leve, i_cam, i_moto = pos("vlfrete"), pos("vlfretecaminhao"), pos("vlfretemoto")
    try:
        i_km = pos("distancia")
    except ValueError:
        i_km = None

    precos: dict[tuple[str, str, str], Preco] = {}
    for campos in leitor:
        campos += [""] * (len(cab) - len(campos))
        cid, uf, dest = chave_cidade(campos[i_cid]), chave_cidade(campos[i_uf]), chave_cidade(campos[i_dest])
        if not (cid and dest):
            continue
        p = Preco(
            leve=numero(campos[i_leve]) or 0.0,
            caminhao=numero(campos[i_cam]) or 0.0,
            moto=numero(campos[i_moto]) or 0.0,
            distancia_km=numero(campos[i_km]) if i_km is not None else None,
        )
        chaves = {(cid, uf, dest)}
        if "(" in campos[i_cid]:  # "VITORIA BRASIL (JALES)" também acha por "VITORIA BRASIL"
            chaves.add((chave_cidade(campos[i_cid].split("(")[0]), uf, dest))
        for k in chaves:
            atual = precos.get(k)
            if atual is None:
                precos[k] = p
            elif atual.distancia_km is None and p.distancia_km:  # linha repetida: completa a distância
                precos[k] = Preco(atual.leve, atual.caminhao, atual.moto, p.distancia_km)
    return Tabela(nome=caminho.name, rotulo=str(ano), corte=corte, precos=precos)


def _ler_patios(caminho: Path) -> dict[str, str]:
    if not caminho.exists():
        return {}
    mapa = {}
    texto = decodificar(caminho.read_bytes())
    for campos in csv.reader(io.StringIO(texto), delimiter=";"):
        if len(campos) < 2 or campos[0].strip().startswith("#") or nome_coluna(campos[0]) == "patio":
            continue
        if campos[1].strip():
            mapa[chave_cidade(campos[0])] = campos[1].strip()
    return mapa


@dataclass
class Tabelas:
    lista: list[Tabela]        # da mais antiga para a mais nova
    patios: dict[str, str]
    erros: list[str]

    def destino_do_patio(self, patio: str | None) -> str:
        return self.patios.get(chave_cidade(patio), patio or "")

    def vigente(self, data_iso: str | None) -> Tabela | None:
        if not self.lista:
            return None
        if not data_iso:
            return self.lista[-1]
        d = date.fromisoformat(data_iso)
        validas = [t for t in self.lista if d > t.corte]
        return validas[-1] if validas else self.lista[0]

    def distancia(self, cidade: str, uf: str, destino: str) -> float | None:
        """Km entre origem e destino, olhando da tabela mais nova para a mais antiga."""
        for t in reversed(self.lista):
            p = t.preco(cidade, uf, destino)
            if p and p.distancia_km:
                return p.distancia_km
        return None

    def procurar_cidade(self, texto: str) -> list[dict]:
        """Todas as linhas de todas as tabelas que contêm a cidade (para investigar)."""
        alvo = chave_cidade(texto)
        saida = []
        for t in self.lista:
            for (cid, uf, dest), p in t.precos.items():
                if alvo in cid:
                    saida.append({"tabela": t.nome, "origem": cid, "uf": uf, "destino": dest,
                                  "leve": p.leve, "moto": p.moto, "caminhao": p.caminhao, "km": p.distancia_km})
        return saida


def carregar(pasta: Path | str | None = None) -> Tabelas:
    pasta = Path(pasta or config.PASTA_TABELAS)
    lista, erros = [], []
    for arq in sorted(pasta.glob("*.csv")) if pasta.exists() else []:
        if arq.name.lower() == "patios.csv":
            continue
        try:
            lista.append(_ler_tabela(arq))
        except (ValueError, StopIteration, OSError) as e:
            erros.append(f"{arq.name}: {e}")
    lista.sort(key=lambda t: t.corte)
    return Tabelas(lista=lista, patios=_ler_patios(pasta / "patios.csv"), erros=erros)
