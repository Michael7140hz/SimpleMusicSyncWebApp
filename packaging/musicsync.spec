# PyInstaller recipe for MusicSync: a "one-folder" build in packaging/dist/MusicSync with
#   MusicSync.exe          - the normal program (system tray, no window)
#   MusicSync-console.exe  - the same program with a console window, for troubleshooting
#   _internal\             - Python, the packages, the web page (static) and ffmpeg.exe
# Run packaging/prepare.py and packaging/get_ffmpeg.py first (the icon and version details, and
# FFmpeg). See packaging/README.md.
import os
import sys

HERE = SPECPATH
ROOT = os.path.abspath(os.path.join(HERE, ".."))
BUILD = os.path.join(HERE, "build")
WIN = sys.platform == "win32"
ICON = os.path.join(BUILD, "musicsync.ico")
VERSION_FILE = os.path.join(BUILD, "version_info.txt")

# FFmpeg: the checked build that packaging/get_ffmpeg.py fetched, shipped as plain ffmpeg.exe.
ffmpeg = os.path.join(BUILD, "ffmpeg", "windows" if WIN else "linux", "ffmpeg.exe" if WIN else "ffmpeg")
if not os.path.isfile(ffmpeg):
    raise SystemExit(f"{ffmpeg} is missing: run packaging/get_ffmpeg.py {'windows' if WIN else 'linux'} first.")

a = Analysis(
    [os.path.join(ROOT, "server.py")],
    pathex=[ROOT],
    binaries=[(ffmpeg, ".")],
    datas=[(os.path.join(ROOT, "static"), "static"), (os.path.join(ROOT, "LICENSE"), "."),
           (os.path.join(ROOT, "CHANGELOG.md"), "."),
           (os.path.join(BUILD, "build_info.json"), ".")],     # which repo to check for updates
    # pystray chooses its tray backend at run time, so PyInstaller can't see it.
    hiddenimports=["pystray._win32"] if WIN else ["pystray._xorg", "pystray._dummy"],
    # imageio_ffmpeg isn't used by the build (FFmpeg comes from get_ffmpeg.py), so it's left out.
    # The rest are optional extras of the packages that MusicSync never uses.
    excludes=["imageio_ffmpeg", "tkinter", "unittest", "pydoc_data", "numpy", "scipy", "cryptography",
              "gi", "matplotlib", "pandas", "IPython"],
    noarchive=False,
)
pyz = PYZ(a.pure)

common = dict(exclude_binaries=True, icon=ICON, version=VERSION_FILE if WIN else None,
              upx=False, strip=False, debug=False)
exe = EXE(pyz, a.scripts, [], name="MusicSync", console=False, **common)
exe_console = EXE(pyz, a.scripts, [], name="MusicSync-console", console=True, **common)

coll = COLLECT(exe, exe_console, a.binaries, a.datas, name="MusicSync", upx=False, strip=False)
