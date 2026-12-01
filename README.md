# Sistema de Auditoria de Fretes

Você cola as placas (ou a planilha da seguradora) no app. O sistema acha cada
veículo na base histórica (2010 até hoje), calcula **quanto cobrar** pela
tabela CIA e compara com o **custo pago** ao transportador.

```
arquivos_brutos/   CSVs exportados do sistema (1 linha por lançamento de custo)
tabelas/           Tabelas CIA de preço + patios.csv (pátio -> cidade da tabela)
fretes/            Motor do sistema (importação, busca, regras da auditoria)
app.py             Tela (Streamlit)
run_app.py         Abre o app no navegador (é o que vira o run_app.exe)
atualizar_banco.py Atualiza a base pelo terminal
consultar.py       Consultas pelo terminal (placa, histórico, linhas brutas, tabela)
tests/             Testes automáticos
```

## Uso diário

**Colocar planilha nova:** exporte o CSV do sistema e salve em `arquivos_brutos/`.
Qualquer nome serve. Ao abrir o app (ou clicar em *Verificar planilhas novas*), o sistema:
- lê **só** o que é novo ou foi alterado (os outros arquivos não são relidos);
- se o mesmo Nº Controle aparece em vários arquivos, vale o arquivo mais recente
  (exportações que se sobrepõem não contam em dobro);
- se você apagar um CSV da pasta, os dados dele saem da base.

> ⚠️ **Não abra e salve o CSV no Excel antes de colocar na pasta.** O Excel
> transforma números longos (sinistro) em `1,0031E+12` e o número verdadeiro
> se perde. Essas células chegam vazias na base.

**Tabela CIA nova:** salve em `tabelas/` com o nome no padrão
`TABELA CIA - 2027 (31.03.27).csv`. A data entre parênteses é o corte: a
tabela vale para veículos com data **depois** dela.

**Pátio novo:** se a tabela CIA chama o destino por outro nome
(ex.: pátio "Curitiba" = "SAO JOSE DOS PINHAIS" na tabela), acrescente uma
linha em `tabelas/patios.csv`.

## Regras da auditoria

| | Padrão (Tabela CIA) | Bradesco (por KM) |
|---|---|---|
| Frete | tabela vigente na data: leve, moto ou caminhão | km da tabela × 2 (ida e volta) × R$ 2,46; RJ fixo R$ 1.374 |
| Total a cobrar | frete + guincho + pedágio | frete + pedágio |
| Custo pago | soma de todos os lançamentos de frete do Nº Controle | |

Status: `🚨 PREJUÍZO` (custo > tabela) › `⚠️ SEM PREÇO NA TABELA` › `⚠️ FORA DE SP SEM GUINCHO` ›
`⏳ CUSTO NÃO LANÇADO` › `✅ OK`. Os demais avisos vão para a coluna **OBSERVAÇÕES**
(passagens múltiplas, munck/estadia não somados, lançamentos repetidos...).

Quando o veículo passou mais de uma vez, a passagem usada é a da **mesma vistoria**;
se não houver, a da **data mais próxima** da informada; se não houver, a mais recente.

## Instalação (PowerShell do Windows, na pasta do projeto)

```powershell
pip install -r requirements.txt
streamlit run app.py
```

Gerar o executável: `pyinstaller run_app.spec` (sai em `dist\run_app\`).

O `credenciais.json` do Google fica na pasta do projeto (fora do Git) ou em
`Z:\Sistema de Fretes\Bases\`. A base local fica em
`%LOCALAPPDATA%\SistemaFretes\banco_fretes.db`: é só um cache, pode ser apagada
a qualquer momento, e o app a remonta a partir dos CSVs (~40 s).

Para mudar caminhos sem mexer no código, crie um `config.ini` (veja `fretes/config.py`).

## Terminal

```powershell
python atualizar_banco.py              # importa planilhas novas
python atualizar_banco.py --tudo       # reimporta tudo do zero
python consultar.py AAA-1234 BBB1C23   # resumo (aceita placa antiga, Mercosul ou chassi)
python consultar.py --historico AAA-1234
python consultar.py --detalhe AAA-1234 # cada linha bruta dos CSVs, com arquivo e nº da linha
python consultar.py --tabela PITANGUEIRAS
python -m pytest -q                    # testes
```
