"""Atualiza o banco com o que estiver na pasta arquivos_brutos.

Uso (PowerShell do Windows, dentro da pasta do projeto):
    python atualizar_banco.py            -> importa só arquivos novos/alterados
    python atualizar_banco.py --tudo     -> reimporta tudo do zero
"""
import sys

from fretes import atualizar
from fretes.config import CAMINHO_BANCO, PASTA_BRUTOS


def main() -> int:
    forcar = "--tudo" in sys.argv
    print(f"Pasta: {PASTA_BRUTOS}")
    print(f"Banco: {CAMINHO_BANCO}\n")
    r = atualizar(forcar=forcar)
    print()
    if not r.mudou and not forcar:
        print(f"Nada novo. {r.sem_mudanca} arquivo(s) já importado(s).")
    print(f"{r.total_remocoes:,} remoções disponíveis para consulta ({r.segundos:.1f}s).".replace(",", "."))
    for erro in r.erros:
        print(f"ERRO: {erro}")
    return 1 if r.erros else 0


if __name__ == "__main__":
    sys.exit(main())
