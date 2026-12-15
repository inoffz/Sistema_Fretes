# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_submodules

# Gerar o .exe (PowerShell, na pasta do projeto):  pyinstaller run_app.spec
# O .exe fica em dist\run_app\ e procura arquivos_brutos\ e tabelas\
# subindo as pastas até achar o projeto (ou use um config.ini).
datas = [('app.py', '.')]
binaries = []
hiddenimports = collect_submodules('fretes') + ['openpyxl', 'gspread']
tmp_ret = collect_all('streamlit')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
# Certificados de segurança (cacert.pem) e bibliotecas do Google: sem eles o
# envio ao Google Sheets falha com "Could not find a suitable TLS CA certificate bundle".
datas += collect_data_files('certifi')
for pacote in ('gspread', 'google.auth', 'google.oauth2'):
    tmp_ret = collect_all(pacote)
    datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]


a = Analysis(
    ['run_app.py'],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='run_app',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='run_app',
)
