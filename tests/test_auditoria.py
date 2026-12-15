"""Testes das regras de auditoria, tabelas CIA e classificação de veículo."""
import pytest

from fretes import atualizar
from fretes.auditoria import (ST_FORA_SP, ST_NAO_LOCALIZADO, ST_OK, ST_PREJUIZO, ST_SEM_TABELA, auditar,
                              ler_texto_colado, separar_origem)
from fretes.banco import conectar
from fretes.tabelas import carregar
from fretes.veiculos import classificar

from .test_fretes import grava, linha


def _linha(controle, placa, origem, uf, patio, modelo="GOL", frete="300", guincho="0", pedagio="20",
           dt="10/06/2026", empresa="SEGURADORA X"):
    base = linha(controle, placa=placa, dt=dt, patio=patio, frete=frete, guincho=guincho, pedagio=pedagio,
                 modelo=modelo)
    return base.replace("SAO PAULO;SP;", f"{origem};{uf};").replace("SEGURADORA X", empresa)


TABELA_2024 = ("Cidade Origem;Estado Origem;Cidade Destino;Estado Destino; VL Frete ; VL Frete Caminhão ;"
               " VL Frete Moto ;Distância\r\n"
               "COTIA;SP;GUARULHOS;SP; R$ 400,00 ; R$ -   ; R$ 200,00 ;60\r\n"
               "CASCAVEL;PR;SAO JOSE DOS PINHAIS;PR;900;0;450;500\r\n")
TABELA_2026 = TABELA_2024.replace("400,00", "500,00").replace(";900;", ";1000;")


@pytest.fixture
def cenario(tmp_path):
    brutos, tab = tmp_path / "brutos", tmp_path / "tabelas"
    brutos.mkdir()
    tab.mkdir()
    (tab / "TABELA CIA - 2024.csv").write_bytes(TABELA_2024.encode("cp1252"))
    (tab / "TABELA CIA - 2026 (31.03.26).csv").write_bytes(TABELA_2026.encode("cp1252"))
    (tab / "patios.csv").write_text("Pátio;Cidade\nCuritiba;SAO JOSE DOS PINHAIS\n", encoding="utf-8")
    grava(brutos, "dados.csv", [
        _linha(1, "AAA-1111", "COTIA", "SP", "Guarulhos", frete="300"),                 # ok
        _linha(1, "AAA-1111", "COTIA", "SP", "Guarulhos", frete="0", guincho="50", pedagio="0"),
        _linha(2, "BBB-2222", "COTIA", "SP", "Guarulhos", frete="650"),                 # prejuízo
        _linha(3, "CCC-3333", "CASCAVEL", "PR", "Curitiba", frete="700", guincho="0"),   # fora SP sem guincho
        _linha(4, "DDD-4444", "COTIA", "SP", "Guarulhos", modelo="CG 160 FAN", frete="150"),  # moto
        _linha(5, "EEE-5555", "ITU", "SP", "Guarulhos"),                                 # sem tabela
        _linha(6, "FFF-6666", "COTIA", "SP", "Guarulhos", dt="10/01/2025", frete="300"), # tabela 2024
        _linha(7, "GGG-7777", "CASCAVEL", "PR", "Curitiba", empresa="BRADESCO SEGUROS S/A"),
        _linha(8, "HHH-8888", "NITEROI", "RJ", "Guarulhos", empresa="BRADESCO SEGUROS S/A"),
    ])
    db = tmp_path / "t.db"
    atualizar(brutos, db, avisar=lambda m: None)
    con = conectar(db)
    yield con, carregar(tab)
    con.close()


def _por_placa(res):
    return {r["PLACA"]: r for r in res.padrao + res.bradesco}


def test_regras_padrao(cenario):
    con, tab = cenario
    texto = "COMITENTE\tPLACA\tCADASTRADO\n" + "\n".join(
        f"SEG\t{p}\t{d}" for p, d in [("AAA-1111", "10/06/2026"), ("BBB-2222", "10/06/2026"),
                                      ("CCC-3333", "10/06/2026"), ("DDD-4444", "10/06/2026"),
                                      ("EEE-5555", "10/06/2026"), ("FFF-6666", "10/01/2025"),
                                      ("ZZZ-0000", "")])
    linhas, _ = ler_texto_colado(texto)
    r = _por_placa(auditar(linhas, con, tab))

    a = r["AAA-1111"]  # frete da tabela 2026 + guincho somado das 2 linhas + pedágio
    assert (a["FRETE"], a["GUINCHO"], a["PEDÁGIOS"], a["TOTAL"], a["CUSTO PAGO"]) == (500, 50, 20, 570, 300)
    assert a["STATUS"] == ST_OK and a["ANO_TABELA_OCULTO"] == "2026" and a["ORIGEM"] == "COTIA - SP"
    assert r["BBB-2222"]["STATUS"] == ST_PREJUIZO
    assert r["CCC-3333"]["STATUS"] == ST_FORA_SP and r["CCC-3333"]["FRETE"] == 1000  # Curitiba -> SJP
    assert r["DDD-4444"]["TIPO"] == "MOTO" and r["DDD-4444"]["FRETE"] == 200
    assert r["EEE-5555"]["STATUS"] == ST_SEM_TABELA
    assert r["FFF-6666"]["FRETE"] == 400 and r["FFF-6666"]["ANO_TABELA_OCULTO"] == "2024"
    assert r["ZZZ-0000"]["STATUS"] == ST_NAO_LOCALIZADO


def test_bradesco_por_km_e_rj_fixo(cenario):
    con, tab = cenario
    linhas, _ = ler_texto_colado("GGG7777\nHHH8888")  # sem cabeçalho; seguradora vem do banco
    res = auditar(linhas, con, tab)
    assert not res.padrao and len(res.bradesco) == 2
    g, h = res.bradesco
    assert g["KM IDA E VOLTA"] == 1000 and g["FRETE"] == 2460.0 and g["TOTAL"] == 2480.0
    assert h["KM IDA E VOLTA"] == "FIXO RJ" and h["FRETE"] == 1374.0


def test_escolhe_passagem_pela_data(tmp_path):
    brutos = tmp_path / "b"
    brutos.mkdir()
    grava(brutos, "d.csv", [linha(1, dt="10/01/2020", patio="Curitiba"),
                            linha(2, dt="10/01/2026", patio="Guarulhos")])
    atualizar(brutos, tmp_path / "t.db", avisar=lambda m: None)
    con = conectar(tmp_path / "t.db")
    linhas, _ = ler_texto_colado("PLACA\tCADASTRADO\nABC-1234\t15/01/2020")
    r = auditar(linhas, con, carregar(tmp_path))
    assert r.padrao[0]["PATIO"] == "Curitiba"
    assert "2 passagens" in r.padrao[0]["OBSERVAÇÕES"]
    con.close()


def test_separar_origem():
    assert separar_origem("Cotia - SP") == ("COTIA", "SP")
    assert separar_origem("SÃO PAULO/SP") == ("SAO PAULO", "SP")
    assert separar_origem("COTIA - [SP]") == ("COTIA", "SP")


@pytest.mark.parametrize("modelo,tipo", [
    ("CG 160 FAN", "MOTO"), ("FZ25 250 FAZER FLEX", "MOTO"), ("NMAX 160", "MOTO"), ("XRE 300", "MOTO"),
    ("KATANA 125CC", "MOTO"), ("PEUGEOT 207 XR 1.4", "LEVE"), ("JETTA", "LEVE"), ("COBALT ELITE 1.8", "LEVE"),
    ("VOLVO XC 60 T-5", "LEVE"), ("C180CGI", "LEVE"), ("TRACKER MIDNIGHT", "LEVE"),
    ("VOLVO FH 440 6X2", "PESADO"), ("LINHA R (2012 A 2019) R-440 - CABINE LEI", "PESADO"),
    ("XF (2012 A 2020) 105 FTT 510", "PESADO"), ("XF 2.0 GTDI SPORT LUXURY", "LEVE"), ("TANQUE ELLFEN", "PESADO"),
    ("CARGA SECA", "PESADO"), ("FH-460 GLOBETROTTER", "PESADO"), ("G 650 GS", "MOTO"), ("XT 660 R 660 CC", "MOTO"),
    ("Strada Hard Working 1.4 - Cabine Simples", "LEVE"), ("HR-V EXL 1.8", "LEVE"), ("Range Rover Evoque P240", "LEVE"), ("CARGO 2428", "PESADO"), ("SEMI REBOQUE", "PESADO"), ("24.250", "PESADO"),
])
def test_classificacao(modelo, tipo):
    assert classificar(modelo) == tipo
