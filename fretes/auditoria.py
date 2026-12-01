"""Regras da auditoria de fretes (sem nada de tela: dá para testar sozinho).

Para cada linha colada pelo usuário:
1. acha o veículo no banco (placa antiga/Mercosul, chassi ou vistoria);
2. se o veículo passou mais de uma vez, escolhe a passagem certa
   (mesma vistoria > data mais próxima da informada > a mais recente);
3. calcula quanto COBRAR:
   - Padrão: tabela CIA vigente na data (leve, moto ou caminhão) + guincho + pedágio;
   - Bradesco: km da tabela x 2 (ida e volta) x R$ 2,46 + pedágio; RJ é fixo.
4. compara com o CUSTO PAGO ao transportador e gera o STATUS.
"""
from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass, field
from datetime import date

from .consulta import Remocao, buscar_por
from .normalizacao import chave_placa, limpar_placa, nome_coluna, sem_acento
from .tabelas import Tabelas
from .veiculos import classificar

# ---------------------------------------------------------------- regras fixas
REGRA_PADRAO = "Tabela CIA Padrão"
REGRA_BRADESCO = "Bradesco (Por KM)"
BRADESCO_VALOR_KM = 2.46
BRADESCO_FIXO_RJ = 1374.00

ST_OK = "✅ OK"
ST_NAO_LOCALIZADO = "❌ NÃO LOCALIZADO"
ST_PREJUIZO = "🚨 PREJUÍZO (Custo > Tabela)"
ST_SEM_TABELA = "⚠️ SEM PREÇO NA TABELA"
ST_FORA_SP = "⚠️ FORA DE SP SEM GUINCHO"
ST_PENDENTE = "⏳ CUSTO NÃO LANÇADO"

CABECALHO_PADRAO = ["SEGURADORA", "VISTORIA", "SINISTRO", "PLACA", "CHASSI", "MODELO", "TIPO", "ORIGEM",
                    "PATIO", "FRETE", "GUINCHO", "PEDÁGIOS", "TOTAL", "CUSTO PAGO", "STATUS",
                    "ANO_TABELA_OCULTO", "REGRA_OCULTA", "OBSERVAÇÕES"]
CABECALHO_BRADESCO = ["SEGURADORA", "VISTORIA", "SINISTRO", "PLACA", "CHASSI", "MODELO", "ORIGEM", "PATIO",
                      "KM IDA E VOLTA", "FRETE", "PEDÁGIOS", "TOTAL", "REGRA_OCULTA", "OBSERVAÇÕES"]

# nome da coluna colada (normalizado) -> campo
SINONIMOS = {
    "seguradora": ["comitente", "seguradora", "cia", "cliente", "empresa"],
    "vistoria": ["vistoria", "nvistoria", "numvistoria"],
    "sinistro": ["sinistro", "nsinistro"],
    "placa": ["placa", "cplaca"],
    "chassi": ["chassi", "chassiorig", "cchassiorig"],
    "origem": ["origem", "cidadeorigem", "cidade"],
    "uf": ["uf", "uforigem", "estado", "estadoorigem"],
    "data": ["cadastrado", "dtlocalizacao", "dtlocal", "datalocalizacao", "data", "datacadastro",
             "dtcad", "dtentrada", "entrada"],
}


# ---------------------------------------------------------------- entrada

def mapear_colunas(colunas: list[str]) -> dict[str, str]:
    """{campo: nome original da coluna}. Usa o primeiro sinônimo que existir."""
    normal = {nome_coluna(str(c)): c for c in reversed(colunas)}  # reversed: vale a 1ª ocorrência
    mapa = {}
    for campo, nomes in SINONIMOS.items():
        for n in nomes:
            if n in normal:
                mapa[campo] = normal[n]
                break
    return mapa


def _data(valor) -> date | None:
    s = str(valor or "").strip()
    m = re.match(r"^(\d{1,2})/(\d{1,2})/(\d{2,4})", s)
    try:
        if m:
            d, mes, a = (int(x) for x in m.groups())
            return date(a + 2000 if a < 100 else a, mes, d)
        m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", s)
        if m:
            return date(*(int(x) for x in m.groups()))
    except ValueError:
        return None
    return None


def separar_origem(texto: str | None) -> tuple[str, str]:
    """'COTIA - SP', 'COTIA/SP', 'COTIA - [SP]' -> ('COTIA', 'SP')."""
    s = sem_acento(str(texto or "")).upper().strip()
    m = re.match(r"^(.+?)\s*[-/]\s*\[?([A-Z]{2})\]?$", s)
    return (m.group(1).strip(), m.group(2)) if m else (s, "")


def linhas_de_tabela(tabela: list[list[str]]) -> tuple[list[dict], str]:
    """Converte a tabela colada/carregada em linhas para auditar.

    Aceita (a) planilha COM cabeçalho (PLACA, CHASSI, VISTORIA, ORIGEM...)
    ou (b) só uma lista de placas/chassis, sem cabeçalho.
    Devolve (linhas, descrição do que foi entendido)."""
    tabela = [[str(c if c is not None else "").strip() for c in lin] for lin in tabela]
    tabela = [lin for lin in tabela if any(lin)]
    if not tabela:
        return [], "nada para ler"
    mapa = mapear_colunas(tabela[0])
    if {"placa", "chassi", "vistoria"} & mapa.keys():
        idx = {campo: tabela[0].index(col) for campo, col in mapa.items()}
        linhas = [{campo: (lin[i] if i < len(lin) else "") for campo, i in idx.items()} for lin in tabela[1:]]
        return linhas, f"{len(linhas)} linha(s) com cabeçalho; colunas reconhecidas: {', '.join(sorted(mapa))}"
    # sem cabeçalho: cada célula que parece placa ou chassi vira uma linha
    linhas = []
    for lin in tabela:
        for cel in lin:
            p = limpar_placa(cel)
            if len(p) == 17:
                linhas.append({"chassi": cel})
            elif 7 <= len(p) <= 8:
                linhas.append({"placa": cel})
    return linhas, f"{len(linhas)} placa(s)/chassi(s) sem cabeçalho"


def ler_texto_colado(texto: str) -> tuple[list[dict], str]:
    """Texto copiado do Excel (colunas separadas por TAB)."""
    tabela = [lin.split("\t") for lin in (texto or "").replace("\r", "").split("\n")]
    return linhas_de_tabela(tabela)


# ---------------------------------------------------------------- resultado

@dataclass
class Resultado:
    padrao: list[dict] = field(default_factory=list)
    bradesco: list[dict] = field(default_factory=list)
    ignoradas: int = 0

    @property
    def total_linhas(self) -> int:
        return len(self.padrao) + len(self.bradesco)

    def contagem_status(self) -> dict[str, int]:
        cont: dict[str, int] = {}
        for linha in self.padrao:
            cont[linha["STATUS"]] = cont.get(linha["STATUS"], 0) + 1
        return cont


def _dias(rem: Remocao) -> date | None:
    for d in (rem.dt_localizacao, rem.dt_entrada, rem.dt_pend):
        if d:
            return date.fromisoformat(d)
    return None


def escolher_passagem(cands: list[Remocao], vistoria: str, data_ref: date | None) -> Remocao:
    """cands vem ordenado do mais recente para o mais antigo."""
    if vistoria:
        mesma = [c for c in cands if (c.vistoria or "").lstrip("0") == vistoria.lstrip("0")]
        if mesma:
            cands = mesma
    if data_ref and len(cands) > 1:
        com_data = [c for c in cands if _dias(c)]
        if com_data:
            return min(com_data, key=lambda c: abs((_dias(c) - data_ref).days))
    return cands[0]


def _br(d: str | None) -> str:
    return f"{d[8:10]}/{d[5:7]}/{d[:4]}" if d else "?"


def _moeda(v: float) -> str:
    return "R$ " + f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


# ---------------------------------------------------------------- auditoria

def auditar(linhas: list[dict], con: sqlite3.Connection, tabelas: Tabelas) -> Resultado:
    """linhas: dicionários com as chaves de SINONIMOS (valores em texto)."""
    res = Resultado()
    entradas = []
    for ln in linhas:
        placa = limpar_placa(ln.get("placa"))
        chassi = limpar_placa(ln.get("chassi"))
        vistoria = re.sub(r"\D", "", str(ln.get("vistoria") or ""))
        if not (placa or chassi or vistoria):
            res.ignoradas += 1
            continue
        entradas.append((ln, chave_placa(placa) if placa else "", chassi, vistoria))

    # busca TUDO de uma vez (3 consultas no total, não uma por placa)
    por_placa = buscar_por(con, "placa", (e[1] for e in entradas))
    por_chassi = buscar_por(con, "chassi", (e[2] for e in entradas))
    por_vistoria = buscar_por(con, "vistoria", (e[3] for e in entradas))

    for ln, k_placa, chassi, vistoria in entradas:
        obs: list[str] = []
        cands = por_placa.get(k_placa) or por_chassi.get(chassi) or []
        if not cands and vistoria and vistoria in por_vistoria:
            cands = por_vistoria[vistoria]
            obs.append("localizado só pelo nº da vistoria")
        elif cands and not por_placa.get(k_placa) and k_placa:
            obs.append("localizado pelo chassi (placa não bate)")

        data_inf = _data(ln.get("data"))
        rem = escolher_passagem(cands, vistoria, data_inf) if cands else None
        if rem and len(cands) > 1:
            obs.append(f"veículo tem {len(cands)} passagens; usada a de {_br(rem.dt_localizacao or rem.dt_pend)}")
        if rem and limpar_placa(ln.get("placa")) and rem.placa and \
                chave_placa(rem.placa) == k_placa and limpar_placa(ln.get("placa")) != rem.placa:
            obs.append(f"placa no sistema: {rem.placa} (Mercosul/antiga)")

        # origem: a digitada tem prioridade sobre a do banco
        cidade, uf = separar_origem(ln.get("origem"))
        if ln.get("uf"):
            uf = sem_acento(str(ln["uf"])).upper().strip()[:2]
        if not cidade and rem:
            cidade, uf = sem_acento(rem.origem or "").upper(), (rem.uf or "").upper()
        origem_txt = f"{cidade} - {uf}" if cidade and uf else (cidade or "N/A")

        modelo = rem.modelo if rem and rem.modelo else "N/A"
        patio = rem.patio if rem and rem.patio else "N/A"
        destino = tabelas.destino_do_patio(patio) if rem else ""

        seguradora = str(ln.get("seguradora") or "").strip() or (rem.empresa if rem else "") or ""
        base = {"SEGURADORA": seguradora, "VISTORIA": ln.get("vistoria") or "", "SINISTRO": ln.get("sinistro") or "",
                "PLACA": ln.get("placa") or (rem.placa if rem else ""), "CHASSI": ln.get("chassi") or "",
                "MODELO": modelo, "ORIGEM": origem_txt, "PATIO": patio}

        guincho = (rem.guincho or 0.0) if rem else 0.0
        pedagio = (rem.pedagio or 0.0) if rem else 0.0
        custo = (rem.frete or 0.0) if rem else 0.0
        pendente = bool(rem and rem.valores_pendentes)
        if rem:
            if rem.munck:
                obs.append(f"munck {_moeda(rem.munck)} não somado")
            if rem.estadia:
                obs.append(f"estadia {_moeda(rem.estadia)} não somada")
            if rem.lancamentos_repetidos:
                obs.append(f"{rem.lancamentos_repetidos} lançamento(s) de custo idêntico(s) repetido(s) no sistema")
            if pendente:
                obs.append("custos ainda não lançados no sistema")

        if "BRADESCO" in sem_acento(seguradora).upper():
            km_txt, frete = "", 0.0
            if uf == "RJ":
                km_txt, frete = "FIXO RJ", BRADESCO_FIXO_RJ
            elif rem:
                km = tabelas.distancia(cidade, uf, destino)
                if km:
                    km_txt, frete = round(km * 2, 1), round(km * 2 * BRADESCO_VALOR_KM, 2)
                else:
                    obs.insert(0, f"distância {cidade}/{uf} → {destino or patio} não encontrada na tabela")
            if not rem:
                obs.insert(0, "NÃO LOCALIZADO no banco")
            res.bradesco.append({**base, "KM IDA E VOLTA": km_txt, "FRETE": frete, "PEDÁGIOS": pedagio,
                                 "TOTAL": round(frete + pedagio, 2), "REGRA_OCULTA": REGRA_BRADESCO,
                                 "OBSERVAÇÕES": "; ".join(obs)})
            continue

        tipo = classificar(modelo if rem else "")
        data_tab = data_inf.isoformat() if data_inf else (
            (rem.dt_localizacao or rem.dt_entrada or rem.dt_pend) if rem else None)
        tabela = tabelas.vigente(data_tab)
        frete = 0.0
        if rem and tabela:
            p = tabela.preco(cidade, uf, destino)
            if p is None:
                obs.insert(0, f"rota {cidade}/{uf} → {destino} não está na {tabela.nome}")
            else:
                frete = {"MOTO": p.moto, "PESADO": p.caminhao}.get(tipo, p.leve)
                if frete == 0:
                    obs.insert(0, f"tabela sem preço de {tipo.lower()} para essa rota")

        status = ST_OK
        if not rem:
            status = ST_NAO_LOCALIZADO
        elif frete and custo > frete:
            status = ST_PREJUIZO
        elif frete == 0:
            status = ST_SEM_TABELA
        elif uf and uf != "SP" and guincho == 0 and not pendente:
            status = ST_FORA_SP
        elif pendente:
            status = ST_PENDENTE
        if status != ST_FORA_SP and rem and uf and uf != "SP" and guincho == 0 and not pendente:
            obs.append("fora de SP sem guincho")

        res.padrao.append({**base, "TIPO": tipo, "FRETE": frete, "GUINCHO": guincho, "PEDÁGIOS": pedagio,
                           "TOTAL": round(frete + guincho + pedagio, 2), "CUSTO PAGO": custo, "STATUS": status,
                           "ANO_TABELA_OCULTO": tabela.rotulo if tabela else "", "REGRA_OCULTA": REGRA_PADRAO,
                           "OBSERVAÇÕES": "; ".join(obs)})
    return res
