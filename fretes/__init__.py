"""Motor do Sistema de Fretes: importa os CSVs brutos e consulta placas.

Uso rápido:
    from fretes import atualizar, buscar
    atualizar()                       # sincroniza o banco com arquivos_brutos/
    for r in buscar(["AAA-1234", "BBB1C23"]):
        print(r.digitado, r.mais_recente)
"""
from .banco import atualizar, conectar, situacao
from .consulta import buscar, extrair_placas, para_linhas, resumo_texto

__all__ = ["atualizar", "conectar", "situacao", "buscar", "extrair_placas", "para_linhas", "resumo_texto"]
