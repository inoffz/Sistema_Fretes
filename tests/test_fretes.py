"""Testes do motor. Rodar com:  python -m pytest -q"""
from pathlib import Path

import pytest

from fretes import atualizar, buscar, extrair_placas
from fretes.leitor_csv import ler_csv
from fretes.normalizacao import chave_placa, data_iso, numero

CAB = ("Dt.Pend;Dt.Limite;Entrada;Responsavel;Empresa;Nº Controle;Vistoria;Vendido;Placa;CPlaca;"
       "ChassiOrig;CChassiOrig;Modelo;CModelo;Dt.Localizacao;Patio;Responsavel;Origem;UF;Guincheiro;"
       "Valor Guincho;Frete;Pedagio;Munck;Estadia Orig.;Sinistro")


def linha(controle, placa="ABC-1234", dt="10/01/2026", patio="Guarulhos", guincho="0", frete="230",
          pedagio="50", vendido="NAO", modelo="GOL", outros="0"):
    return (f"{dt};{dt};{dt};Fulano;SEGURADORA X;{controle};1;{vendido};{placa};{placa};"
            f"9BWZZZ377VT004251;9BWZZZ377VT004251;{modelo};{modelo};{dt};{patio};Fulano;"
            f"SAO PAULO;SP;Rodocar;{guincho};{frete};{pedagio};{outros};{outros};123")


def grava(pasta: Path, nome: str, linhas: list[str]) -> None:
    (pasta / nome).write_bytes(("\r\n".join([CAB, *linhas]) + "\r\n").encode("cp1252"))


@pytest.fixture
def ambiente(tmp_path):
    pasta = tmp_path / "arquivos_brutos"
    pasta.mkdir()
    return pasta, tmp_path / "teste.db"


# ---------------------------------------------------------------- normalização

def test_placa_antiga_e_mercosul_tem_mesma_chave():
    assert chave_placa("AXD-1113") == chave_placa("axd1b13") == "AXD1113"


def test_data_zero_do_delphi_vira_vazio():
    assert data_iso("30/12/1899") is None
    assert data_iso("05/01/2011") == "2011-01-05"


def test_numero_brasileiro():
    assert numero("126,6") == 126.6
    assert numero("1.234,56") == 1234.56
    assert numero("") is None  # vazio = não lançado, diferente de zero
    assert numero("0") == 0


def test_extrair_placas_coladas():
    texto = "AAA-1234\nbbb1c23 , AAA1234\t\nXX\n9BWZZZ377VT004251"
    assert extrair_placas(texto) == ["AAA-1234", "bbb1c23", "9BWZZZ377VT004251"]


# ---------------------------------------------------------------- leitura

def test_conserta_registro_quebrado_em_duas_linhas(tmp_path):
    quebrada = ("03/06/2026;08/06/2026;08/06/2026;Nic;SUHAI;10155703;110831;SIM;FYG-1074;FYG-1074;;"
                "9BFZD55P8FB775132;FORD ;;;;;;;;;;;;;;;;;;\r\n"
                "FIESTA;FIESTA HA 1.6L;08/06/2026;Guarulhos-Soldado;santapps;GUARULHOS;SP;Totalmaster;"
                "0;260;0;0;0;1,0031E+12;;;;;")
    arq = tmp_path / "x.csv"
    arq.write_bytes(f"{CAB}\r\n{quebrada}\r\n{linha(1)}\r\n".encode("cp1252"))
    regs, rel = ler_csv(arq)
    assert rel.reparadas == 1 and len(regs) == 2
    r = regs[0]
    assert r["modelo"] == "FORD FIESTA"
    assert r["patio"] == "Guarulhos-Soldado"
    assert r["frete"] == 260
    assert r["sinistro"] is None  # estragado pelo Excel
    assert rel.sinistros_estragados == 1


# ---------------------------------------------------------------- banco + busca

def test_soma_lancamentos_do_mesmo_controle(ambiente):
    pasta, db = ambiente
    grava(pasta, "a.csv", [
        linha(1, frete="230", guincho="0", pedagio="50"),
        linha(1, frete="0", guincho="200", pedagio="0"),
    ])
    atualizar(pasta, db, avisar=lambda m: None)
    rem = buscar(["ABC1234"], db)[0].mais_recente
    assert (rem.frete, rem.guincho, rem.pedagio, rem.custo_total) == (230, 200, 50, 480)
    assert rem.patio == "Guarulhos"


def test_arquivos_sobrepostos_nao_contam_duas_vezes(ambiente):
    pasta, db = ambiente
    grava(pasta, "antigo.csv", [linha(1, frete="", guincho="", pedagio="", dt="10/01/2026")])
    grava(pasta, "novo.csv", [linha(1, frete="300", dt="10/01/2026"), linha(2, placa="XYZ-9999", dt="20/01/2026")])
    atualizar(pasta, db, avisar=lambda m: None)
    rem = buscar(["ABC-1234"], db)[0].mais_recente
    assert rem.frete == 300  # veio do arquivo mais recente, sem somar o antigo


def test_valores_vazios_ficam_pendentes(ambiente):
    pasta, db = ambiente
    grava(pasta, "a.csv", [linha(1, frete="", guincho="", pedagio="", outros="")])
    atualizar(pasta, db, avisar=lambda m: None)
    rem = buscar(["ABC-1234"], db)[0].mais_recente
    assert rem.valores_pendentes and rem.custo_total is None


def test_incremental_novo_alterado_e_removido(ambiente):
    pasta, db = ambiente
    grava(pasta, "a.csv", [linha(1)])
    assert len(atualizar(pasta, db, avisar=lambda m: None).novos) == 1
    r = atualizar(pasta, db, avisar=lambda m: None)
    assert not r.mudou and r.sem_mudanca == 1

    grava(pasta, "b.csv", [linha(2, placa="DEF-5678")])
    r = atualizar(pasta, db, avisar=lambda m: None)
    assert [x.arquivo for x in r.novos] == ["b.csv"]
    assert buscar(["DEF5678"], db)[0].encontrado

    (pasta / "b.csv").unlink()
    r = atualizar(pasta, db, avisar=lambda m: None)
    assert r.removidos == ["b.csv"]
    assert not buscar(["DEF5678"], db)[0].encontrado


def test_busca_por_mercosul_chassi_e_historico(ambiente):
    pasta, db = ambiente
    grava(pasta, "a.csv", [
        linha(1, dt="10/01/2020", patio="Curitiba"),
        linha(2, dt="10/01/2026", patio="Guarulhos"),
    ])
    atualizar(pasta, db, avisar=lambda m: None)
    res = buscar(["ABC1C34", "9BWZZZ377VT004251", "NAO-0000"], db)
    assert [r.mais_recente.patio for r in res[:2]] == ["Guarulhos", "Guarulhos"]
    assert len(res[0].remocoes) == 2  # histórico: 2 passagens
    assert not res[2].encontrado


def test_arquivo_sem_colunas_obrigatorias_nao_derruba(ambiente):
    pasta, db = ambiente
    (pasta / "lixo.csv").write_text("a;b;c\n1;2;3\n")
    grava(pasta, "bom.csv", [linha(1)])
    r = atualizar(pasta, db, avisar=lambda m: None)
    assert len(r.erros) == 1 and len(r.novos) == 1
