# PyInstaller build file:  pyinstaller --noconfirm ModShot.spec
# -*- mode: python ; coding: utf-8 -*-

a = Analysis(
    ["modshot/__main__.py"],
    pathex=["."],
    datas=[("modshot/resources/modshot.ico", "modshot/resources"),
           ("modshot/resources/modshot.png", "modshot/resources"),
           ("modshot/resources/tour_picture.jpg", "modshot/resources"),
           ("modshot/resources/palettes.json", "modshot/resources")],
    hiddenimports=[],
    excludes=["tkinter", "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.Qt3DCore",
              "PySide6.QtQuick", "PySide6.QtQml", "PySide6.QtMultimedia", "PySide6.QtCharts",
              "PySide6.QtDataVisualization", "PySide6.QtPdf"],
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="ModShot",
    icon="modshot/resources/modshot.ico",
    console=False,
    version=None,
)
coll = COLLECT(exe, a.binaries, a.datas, name="ModShot")
