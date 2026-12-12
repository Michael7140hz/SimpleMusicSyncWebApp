"""Gets things ready for PyInstaller: the program icon and the exe's version details.

Writes into packaging/build:
  - musicsync.ico: the program icon;
  - version_info.txt: the exe's version details;
  - build_info.json: the version and the GitHub repo it's built from, so the program knows
    where to look for updates (GITHUB_REPOSITORY at GitHub, else this folder's git remote);
  - release_notes.md: this version's section of CHANGELOG.md, for the GitHub release.
It prints the version (also to GitHub Actions' outputs when run there). The version comes
from VERSION in server.py, so that's the one place to change it.
"""
import json
import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
BUILD = HERE / "build"
sys.path.insert(0, str(ROOT))

from musicsync_icon import draw_icon  # noqa: E402

version = re.search(r'^VERSION = "([0-9]+\.[0-9]+\.[0-9]+)"', (ROOT / "server.py").read_text(encoding="utf-8"),
                    re.M).group(1)
BUILD.mkdir(exist_ok=True)

sizes = [16, 20, 24, 32, 40, 48, 64, 128, 256]
draw_icon(256).save(BUILD / "musicsync.ico", sizes=[(s, s) for s in sizes],
                    append_images=[draw_icon(s) for s in sizes[:-1]])

nums = tuple(int(x) for x in version.split(".")) + (0,)
(BUILD / "version_info.txt").write_text(f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers={nums}, prodvers={nums}, mask=0x3f, flags=0x0, OS=0x40004,
                    fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('040904B0', [
      StringStruct('ProductName', 'MusicSync'),
      StringStruct('FileDescription', 'MusicSync'),
      StringStruct('FileVersion', '{version}'),
      StringStruct('ProductVersion', '{version}'),
      StringStruct('InternalName', 'MusicSync'),
      StringStruct('OriginalFilename', 'MusicSync.exe'),
      StringStruct('LegalCopyright', 'GPL-3.0 licence')])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
""", encoding="utf-8")

(BUILD / "version.txt").write_text(version, encoding="utf-8")


def git_remote_repo(folder: Path):
    try:
        text = (folder / ".git" / "config").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    m = re.search(r'\[remote "origin"\][^\[]*?url\s*=\s*\S*github\.com[:/]([\w.-]+/[\w.-]+?)(?:\.git)?\s*$', text, re.M)
    return m.group(1) if m else None


repo = os.environ.get("GITHUB_REPOSITORY") or git_remote_repo(ROOT)
(BUILD / "build_info.json").write_text(json.dumps({"version": version, "repo": repo}), encoding="utf-8")
if not repo:
    print("Note: couldn't tell which GitHub repo this is, so this build can't check for updates. "
          "Set GITHUB_REPOSITORY=owner/name to fix that.")

# This version's notes from CHANGELOG.md: from its "## [x.y.z]" heading to the next "## [".
changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8") if (ROOT / "CHANGELOG.md").is_file() else ""
m = re.search(rf"^## \[{re.escape(version)}\][^\n]*\n(.*?)(?=^## \[|\Z)", changelog, re.M | re.S)
notes = m.group(1).strip() if m else ""
if not notes:
    print(f"Note: CHANGELOG.md has no section for {version} yet.")
(BUILD / "release_notes.md").write_text(notes or f"MusicSync {version}", encoding="utf-8")
print(f"MusicSync {version}: icon and version details written to {BUILD}")
if os.environ.get("GITHUB_OUTPUT"):
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as f:
        f.write(f"version={version}\n")
