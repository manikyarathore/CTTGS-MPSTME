# PyInstaller spec — builds a self-contained offline app for the OS it runs on.
#   pip install -r requirements.txt pyinstaller
#   pyinstaller timetable.spec        ->  dist/TimetableGenerator/
from PyInstaller.utils.hooks import collect_all, collect_submodules

datas, binaries, hidden = [("app/static", "app/static")], [], []
for pkg in ("ortools", "openpyxl"):
    d, b, h = collect_all(pkg)
    datas += d; binaries += b; hidden += h
hidden += collect_submodules("uvicorn") + collect_submodules("app") + ["sqlalchemy.dialects.sqlite"]

a = Analysis(["launcher.py"], pathex=["."], binaries=binaries, datas=datas, hiddenimports=hidden,
             excludes=["tkinter", "matplotlib", "IPython", "pytest"], noarchive=False)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="TimetableGenerator", console=True)
coll = COLLECT(exe, a.binaries, a.datas, name="TimetableGenerator")
