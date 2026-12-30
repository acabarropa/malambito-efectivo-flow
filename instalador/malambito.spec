# PyInstaller: carpeta autónoma para Windows. Uso: pyinstaller instalador/malambito.spec
import os

root = os.path.dirname(SPECPATH)
a = Analysis(
    [os.path.join(root, "malambito", "__main__.py")],
    pathex=[root],
    datas=[(os.path.join(root, "assets", "malambito.ico"), "assets")],
    hiddenimports=["pystray._win32", "keyring.backends.Windows"],
    excludes=[
        "numpy", "PIL._avif", "PIL._webp", "PIL._imagingcms", "PIL._imagingft", "PIL._imagingmath",
        "pytest", "unittest", "pydoc", "doctest", "lib2to3", "sqlite3", "xmlrpc", "curses", "test",
        "rich", "pygments", "click", "trio",
    ],
    optimize=1,
)
# Fuera lo que Tk y PortAudio traen y aquí no se usa.
skip = ("tzdata", "demos", "msgs", os.path.join("images", ""), "asio", "32bit", "arm64")
a.datas = [d for d in a.datas if not (("tcl" in d[0].lower() or "tk" in d[0].lower() or "portaudio" in d[0].lower()) and any(s in d[0].lower() for s in skip))]
a.binaries = [b for b in a.binaries if not ("portaudio" in b[0].lower() and any(s in b[0].lower() for s in skip))]
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [], exclude_binaries=True, name="malambito", console=False,
    icon=os.path.join(root, "assets", "malambito.ico"),
)
coll = COLLECT(exe, a.binaries, a.datas, name="malambito")
