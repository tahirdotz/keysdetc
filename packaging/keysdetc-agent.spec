# PyInstaller spec. Build on Windows:  pyinstaller packaging\keysdetc-agent.spec --noconfirm
# One-folder build (not one-file): no self-extraction to %TEMP% at start-up,
# which is faster and triggers far fewer antivirus heuristics.
from pathlib import Path

root = Path(SPECPATH).parent
agent = root / "src" / "keysdetc" / "agent"
datas = [(str(agent / n), "keysdetc/agent") for n in ("categories.yaml", "consent_text.txt", "agent.example.yaml")]

a = Analysis(
    [str(root / "packaging" / "entry.py")],
    pathex=[str(root / "src")],
    datas=datas,
    hiddenimports=["pystray._win32", "comtypes.stream", "PIL._tkinter_finder"],
    excludes=["numpy", "pandas", "matplotlib", "pytest"],
)
pyz = PYZ(a.pure)
common = dict(exclude_binaries=True, upx=False, version=str(root / "packaging" / "version_info.txt"))
# tray agent (no console window)
exe = EXE(pyz, a.scripts, [], name="keysdetc-agent", console=False, **common)
# same code with a console, for: diagnose / status / dump / delete-data
exec_c = EXE(pyz, a.scripts, [], name="keysdetc-agentc", console=True, **common)
coll = COLLECT(exe, exec_c, a.binaries, a.datas, name="KeySDetc", upx=False)
