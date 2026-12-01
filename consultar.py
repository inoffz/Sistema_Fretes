"""Consultas pelo terminal (substitui investigar_placa.py e investigar_tabela.py).

Uso (PowerShell do Windows, dentro da pasta do projeto):
    python consultar.py AAA-1234 BBB1C23        -> resumo de cada placa
    python consultar.py --historico AAA-1234    -> todas as passagens
    python consultar.py --detalhe AAA-1234      -> cada linha bruta do CSV (arquivo e nº da linha)
    python consultar.py --tabela PITANGUEIRAS   -> procura a cidade nas tabelas CIA
"""
import sys

from fretes import atualizar, buscar, extrair_placas, resumo_texto
from fretes.banco import conectar
from fretes.consulta import moeda
from fretes.normalizacao import chave_placa
from fretes.tabelas import carregar


def detalhe(placas):
    con = conectar()
    try:
        for p in placas:
            k = chave_placa(p)
            rows = con.execute(
                "SELECT a.nome, l.linha, l.controle, l.dt_pend, l.patio, l.guincheiro, l.frete, l.guincho, "
                "l.pedagio, l.munck, l.estadia, r.arquivo_id = l.arquivo_id AS usado "
                "FROM lancamentos l JOIN arquivos a ON a.id = l.arquivo_id "
                "LEFT JOIN remocoes r ON r.controle = l.controle "
                "WHERE l.chave_placa = ? OR l.chave_placa_conferida = ? ORDER BY l.dt_pend, l.controle, a.nome",
                (k, k)).fetchall()
            print(f"\n=== {p}: {len(rows)} linha(s) nos CSVs")
            for r in rows:
                marca = "*" if r["usado"] else " "
                print(f" {marca} {r['nome']}:{r['linha']}  controle {r['controle']}  {r['dt_pend']}  {r['patio']}  "
                      f"{r['guincheiro']}  frete {moeda(r['frete'])}  guincho {moeda(r['guincho'])}  "
                      f"pedágio {moeda(r['pedagio'])}")
        print("\n* = linha que entra na conta (arquivo mais recente daquele controle)")
    finally:
        con.close()


def main() -> int:
    args = sys.argv[1:]
    opcoes = {a for a in args if a.startswith("--")}
    resto = " ".join(a for a in args if not a.startswith("--"))

    if "--tabela" in opcoes:
        for lin in carregar().procurar_cidade(resto):
            print(f"{lin['tabela']}: {lin['origem']}/{lin['uf']} -> {lin['destino']}  leve {moeda(lin['leve'])}  "
                  f"moto {moeda(lin['moto'])}  caminhão {moeda(lin['caminhao'])}  {lin['km'] or '?'} km")
        return 0

    placas = extrair_placas(resto)
    if not placas:
        print(__doc__)
        return 1
    atualizar(avisar=lambda msg: None)  # garante que o banco está em dia
    if "--detalhe" in opcoes:
        detalhe(placas)
        return 0

    historico = "--historico" in opcoes
    for res in buscar(placas):
        if not res.encontrado:
            print(f"{res.digitado}: NÃO ENCONTRADA")
            continue
        for rem in (res.remocoes if historico else res.remocoes[:1]):
            alerta = f"  [!] {'; '.join(rem.alertas)}" if rem.alertas else ""
            print(f"{resumo_texto(rem)}  (controle {rem.controle}){alerta}")
        if not historico and len(res.remocoes) > 1:
            print(f"   ... mais {len(res.remocoes) - 1} passagem(ns) anterior(es). Use --historico")
    return 0


if __name__ == "__main__":
    sys.exit(main())
