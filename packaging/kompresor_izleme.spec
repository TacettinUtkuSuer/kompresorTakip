# -*- mode: python ; coding: utf-8 -*-
# PyInstaller tarifi — KompresorIzleme.exe (onedir).
#
# Çalıştırma (repo kökünden):  pyinstaller --noconfirm --clean packaging/kompresor_izleme.spec
# Çıktı: dist/KompresorIzleme/KompresorIzleme.exe  (+ _internal/ klasörü)
#
# Neden onedir (tek dosya değil)?  Onefile exe her açılışta kendini geçici klasöre açar;
# açılış yavaşlar, çökmede %TEMP%'te _MEI klasörleri birikir ve antivirüsler
# daha sık takılır. Kullanıcıya giden TEK dosya zaten
# Inno Setup'ın ürettiği kur.exe'dir (ister K-1).
#
# console=False: v8'den beri servis yok; exe kullanıcı oturumunda arka planda çalışır ve
# pencere açmamalıdır (ister Y-3). stdout/stderr run_server.py tarafından
# %LOCALAPPDATA%\KompresorIzleme\logs\console.log'a yönlendirilir.
import os

from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_submodules

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))

datas = [
    (os.path.join(ROOT, "static"), "static"),
    (os.path.join(ROOT, "samples"), "samples"),
]
binaries = []
hiddenimports = []

# Plotly: arayüzün kullandığı plotly.min.js package_data içinden servis edilir (internet gerekmez);
# figure_export.py sunucu tarafı figür için graph_objects + validators kullanır.
datas += collect_data_files("plotly", includes=["package_data/**/*"])
hiddenimports += collect_submodules("plotly.graph_objs") + collect_submodules("plotly.validators")

# Kaleido (sunucu tarafı PNG export): kendi chromium tabanlı çalıştırılabilirini getirir.
k_datas, k_bins, k_hidden = collect_all("kaleido")
datas += k_datas
binaries += k_bins
hiddenimports += k_hidden

# Uvicorn bazı protokol/loop modüllerini adla, dinamik içe aktarır.
hiddenimports += collect_submodules("uvicorn")
hiddenimports += ["pyads", "multipart", "python_multipart",
                  "scipy.interpolate", "scipy.spatial", "pandas"]

a = Analysis(
    [os.path.join(ROOT, "run_server.py")],
    pathex=[ROOT],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "IPython", "PyQt5", "PySide6", "pytest", "notebook"],
    noarchive=False,
)
# Derleyen PC'de TwinCAT kuruluysa PyInstaller TcAdsDll.dll'i pakete katabilir; hedef PC kendi
# TwinCAT sürümünün DLL'ini kullanmalı -> paketten çıkar.
a.binaries = [b for b in a.binaries if "tcadsdll" not in b[0].lower()]

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="KompresorIzleme",
    icon=os.path.join(ROOT, "assets", "app.ico"),
    console=False,          # pencere/konsol açılmaz (ister Y-3)
    upx=False,
    debug=False,
    strip=False,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    name="KompresorIzleme",
    upx=False,
    strip=False,
)
