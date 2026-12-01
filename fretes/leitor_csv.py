"""Leitura robusta dos CSVs exportados do sistema da empresa.

Problemas reais encontrados nos arquivos e tratados aqui:
- Encoding Windows (cp1252/latin-1), não UTF-8.
- Colunas extras sem cabeçalho no fim da linha (telefones, observações).
- Registros "quebrados" em duas linhas, quando um campo tem ENTER no meio
  (ex.: modelo "FORD" numa linha e "FIESTA;..." na seguinte).
- Data "zero" do Delphi (30/12/1899) no lugar de data vazia.
- Valores com vírgula decimal ("126,6").
- A ordem das colunas pode mudar entre exportações: lemos pelo NOME.
"""
from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterator

from .normalizacao import chave_placa, data_iso, limpar_placa, nome_coluna, numero, parece_data, texto

# nome da coluna no CSV (já normalizado) -> nome do campo no sistema
MAPA_COLUNAS = {
    "dtpend": "dt_pend",
    "entrada": "dt_entrada",
    "dtlocalizacao": "dt_localizacao",
    "empresa": "empresa",
    "ncontrole": "controle",
    "nocontrole": "controle",
    "controle": "controle",
    "vistoria": "vistoria",
    "vendido": "vendido",
    "placa": "placa",
    "cplaca": "placa_conferida",
    "chassiorig": "chassi",
    "cchassiorig": "chassi_conferido",
    "modelo": "modelo",
    "patio": "patio",
    "origem": "origem",
    "uf": "uf",
    "guincheiro": "guincheiro",
    "valorguincho": "guincho",
    "frete": "frete",
    "pedagio": "pedagio",
    "munck": "munck",
    "estadiaorig": "estadia",
    "estadia": "estadia",
    "sinistro": "sinistro",
    "contrato": "contrato",
}
OBRIGATORIAS = {"controle", "placa", "frete"}
CAMPOS_VALOR = ("guincho", "frete", "pedagio", "munck", "estadia")

# Campos gravados no banco, na ordem das colunas da tabela "lancamentos".
CAMPOS_LANCAMENTO = (
    "linha", "controle", "dt_pend", "dt_entrada", "dt_localizacao", "empresa",
    "vistoria", "vendido", "placa", "placa_conferida", "chave_placa",
    "chave_placa_conferida", "chassi", "modelo", "patio", "origem", "uf",
    "guincheiro", "guincho", "frete", "pedagio", "munck", "estadia",
    "sinistro", "contrato",
)

_RE_NOTACAO_CIENTIFICA = re.compile(r"^\d+(,\d+)?E\+\d+$", re.IGNORECASE)


class ArquivoInvalido(Exception):
    """O arquivo não tem o formato esperado (ex.: falta coluna obrigatória)."""


@dataclass
class Relatorio:
    arquivo: str
    linhas_lidas: int = 0
    importadas: int = 0
    reparadas: int = 0
    descartadas: list[tuple[int, str]] = field(default_factory=list)
    sinistros_estragados: int = 0

    def resumo(self) -> str:
        partes = [f"{self.importadas} lançamentos"]
        if self.reparadas:
            partes.append(f"{self.reparadas} linha(s) quebrada(s) consertada(s)")
        if self.descartadas:
            partes.append(f"{len(self.descartadas)} linha(s) ignorada(s)")
        if self.sinistros_estragados:
            partes.append(f"{self.sinistros_estragados} sinistro(s) em notação científica (ver README)")
        return ", ".join(partes)


def decodificar(dados: bytes) -> str:
    try:
        return dados.decode("utf-8-sig")
    except UnicodeDecodeError:
        return dados.decode("cp1252", errors="replace")


def _registros(leitor) -> Iterator[tuple[int, list[str], bool]]:
    """Junta registros quebrados em várias linhas.

    Todo registro válido começa com uma data (Dt.Pend). Uma linha que NÃO
    começa com data é continuação da anterior: o último campo preenchido
    da anterior é emendado com o primeiro campo desta.
    """
    pendente: list[str] | None = None
    linha_pendente = 0
    reparado = False
    for campos in leitor:
        num = leitor.line_num
        if not any(c.strip() for c in campos):
            continue
        if pendente is None or parece_data(campos[0]):
            if pendente is not None:
                yield linha_pendente, pendente, reparado
            pendente, linha_pendente, reparado = campos, num, False
        else:
            base = list(pendente)
            while base and not base[-1].strip():
                base.pop()
            if base:
                base[-1] = f"{base[-1].rstrip()} {campos[0].strip()}"
            pendente = base + campos[1:]
            reparado = True
    if pendente is not None:
        yield linha_pendente, pendente, reparado


def ler_csv(caminho: Path, dados: bytes | None = None) -> tuple[list[dict], Relatorio]:
    """Lê um CSV bruto e devolve (lançamentos limpos, relatório).
    `dados`: conteúdo já lido (evita ler o arquivo da rede duas vezes)."""
    caminho = Path(caminho)
    rel = Relatorio(arquivo=caminho.name)
    conteudo = decodificar(dados if dados is not None else caminho.read_bytes())

    primeira_linha = conteudo.split("\n", 1)[0]
    separador = ";" if primeira_linha.count(";") >= primeira_linha.count(",") else ","
    leitor = csv.reader(io.StringIO(conteudo, newline=""), delimiter=separador)

    try:
        cabecalho = next(leitor)
    except StopIteration:
        return [], rel

    # posição de cada campo; se o nome se repete (ex.: "Responsavel"), vale o 1º
    posicoes: dict[str, int] = {}
    for i, nome in enumerate(cabecalho):
        campo = MAPA_COLUNAS.get(nome_coluna(nome))
        if campo and campo not in posicoes:
            posicoes[campo] = i
    faltando = OBRIGATORIAS - posicoes.keys()
    if faltando:
        raise ArquivoInvalido(
            f"{caminho.name}: colunas obrigatórias não encontradas: {', '.join(sorted(faltando))}. "
            f"Cabeçalho lido: {cabecalho[:10]}..."
        )

    pos_modelo = posicoes.get("modelo")
    pos_dtloc = posicoes.get("dt_localizacao")

    resultado: list[dict] = []
    for num_linha, campos, reparado in _registros(leitor):
        rel.linhas_lidas += 1

        # Modelo com ";" no nome (ex.: "SAVEIRO S; SURF") empurra todas as
        # colunas seguintes para a direita. Detectamos porque a data de
        # localização aparece 1-3 casas depois do lugar dela.
        if (pos_modelo is not None and pos_dtloc is not None and pos_modelo < pos_dtloc
                and pos_dtloc < len(campos) and not parece_data(campos[pos_dtloc])):
            for k in (1, 2, 3):
                if pos_dtloc + k < len(campos) and parece_data(campos[pos_dtloc + k]):
                    juntos = ";".join(campos[pos_modelo:pos_modelo + k + 1])
                    campos = campos[:pos_modelo] + [juntos] + campos[pos_modelo + k + 1:]
                    reparado = True
                    break

        def pega(campo: str) -> str:
            i = posicoes.get(campo)
            return campos[i] if i is not None and i < len(campos) else ""

        controle = pega("controle").strip()
        if not controle.isdigit():
            rel.descartadas.append((num_linha, f"Nº Controle inválido: {controle!r}"))
            continue

        placa = limpar_placa(pega("placa"))
        placa_conf = limpar_placa(pega("placa_conferida"))
        sinistro = texto(pega("sinistro"))
        if sinistro and _RE_NOTACAO_CIENTIFICA.match(sinistro):
            # "1,0031E+12" = número já destruído pelo Excel; não dá para
            # recuperar, e guardar o valor errado só confundiria a busca.
            rel.sinistros_estragados += 1
            sinistro = None

        vendido = (pega("vendido").strip().upper() or None)
        if vendido not in (None, "SIM", "NAO"):
            vendido = None

        reg = {
            "linha": num_linha,
            "controle": int(controle),
            "dt_pend": data_iso(pega("dt_pend")),
            "dt_entrada": data_iso(pega("dt_entrada")),
            "dt_localizacao": data_iso(pega("dt_localizacao")),
            "empresa": texto(pega("empresa")),
            "vistoria": texto(pega("vistoria")),
            "vendido": vendido,
            "placa": placa or None,
            "placa_conferida": placa_conf or None,
            "chave_placa": chave_placa(placa) or None,
            "chave_placa_conferida": chave_placa(placa_conf) or None,
            "chassi": texto(pega("chassi_conferido")) or texto(pega("chassi")),
            "modelo": texto(pega("modelo")),
            "patio": texto(pega("patio")),
            "origem": texto(pega("origem")),
            "uf": (texto(pega("uf")) or "").upper() or None,
            "guincheiro": texto(pega("guincheiro")),
            "sinistro": sinistro,
            "contrato": texto(pega("contrato")),
        }
        for campo in CAMPOS_VALOR:
            reg[campo] = numero(pega(campo))

        if reg["chassi"]:
            reg["chassi"] = reg["chassi"].upper().replace(" ", "")
        # Pátio com texto enorme = lixo de linha quebrada que não deu pra salvar
        if reg["patio"] and (len(reg["patio"]) > 40 or parece_data(reg["patio"])):
            rel.descartadas.append((num_linha, "Pátio inválido (linha corrompida)"))
            continue

        if reparado:
            rel.reparadas += 1
        resultado.append(reg)

    rel.importadas = len(resultado)
    return resultado, rel
