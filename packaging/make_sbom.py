"""Writes a CycloneDX 1.5 SBOM (software bill of materials) for MusicSync: everything the
installed program contains, with exact versions, licences and where each part comes from.

It's read from the build environment, so it describes exactly what was built:
  - the Python packages MusicSync uses, and the packages they need (for Windows);
  - the Python runtime that PyInstaller bundles, and PyInstaller's bootloader;
  - FFmpeg (the ffmpeg.exe bundled in the build) and the Selawik font in the web page.

  python packaging/make_sbom.py                       # -> sbom.cdx.json at the top of the repo
  python packaging/make_sbom.py --ffmpeg path\\to\\ffmpeg.exe --out MusicSync-1.3.1.sbom.cdx.json

The GitHub workflow runs it for every release and attaches the result to the release.
"""
import argparse
import hashlib
import json
import os
import platform
import re
import sys
import uuid
from datetime import datetime, timezone
from importlib import metadata
from pathlib import Path

from packaging.markers import Marker
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

ROOT = Path(__file__).resolve().parent.parent
TOP_LEVEL = ["flask", "mutagen", "pystray", "pillow"]        # requirements.txt (imageio-ffmpeg: see FFmpeg)
# Markers are evaluated as on the computers each package runs on: 64-bit Windows for the
# installer, 64-bit Linux for the .deb.
MARKERS = {
    "windows": {"sys_platform": "win32", "platform_system": "Windows", "os_name": "nt",
                "platform_machine": "AMD64", "implementation_name": "cpython", "extra": ""},
    "linux-deb": {"sys_platform": "linux", "platform_system": "Linux", "os_name": "posix",
                  "platform_machine": "x86_64", "implementation_name": "cpython", "extra": ""},
}

# Licences some packages don't state in SPDX form in their metadata.
KNOWN_LICENSES = {
    "jinja2": "BSD-3-Clause", "itsdangerous": "BSD-3-Clause", "blinker": "MIT",
    "pystray": "LGPL-3.0-only", "six": "MIT", "python-xlib": "LGPL-2.1-or-later", "pyinstaller": "GPL-2.0-or-later WITH Bootloader-exception",
}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def license_of(dist) -> dict | None:
    name = canonicalize_name(dist.metadata["Name"])
    expr = dist.metadata.get("License-Expression") or KNOWN_LICENSES.get(name)
    if not expr:
        lic = (dist.metadata.get("License") or "").strip()
        if lic and "\n" not in lic and len(lic) < 60:
            return {"license": {"name": lic}}
        return None
    return {"expression": expr}


def refs_of(dist) -> list[dict]:
    out = []
    for entry in dist.metadata.get_all("Project-URL") or []:
        label, _, url = entry.partition(",")
        label, url = label.strip().lower(), url.strip()
        kind = ("vcs" if label in ("source", "source code", "code", "repository", "github")
                else "issue-tracker" if "issue" in label or "tracker" in label
                else "documentation" if "doc" in label
                else "release-notes" if "change" in label or "release" in label
                else "website" if label in ("homepage", "home") else None)
        if kind and url.startswith("http"):
            out.append({"type": kind, "url": url})
    home = dist.metadata.get("Home-page")
    if home and home.startswith("http") and not any(r["url"] == home for r in out):
        out.append({"type": "website", "url": home})
    return out


def python_packages(markers: dict):
    """The packages MusicSync needs, and what they need on that system: {name: (dist, [dependency names])}."""
    found, todo = {}, list(TOP_LEVEL)
    while todo:
        name = canonicalize_name(todo.pop())
        if name in found:
            continue
        dist = metadata.distribution(name)
        needs = []
        for spec in dist.requires or []:
            req = Requirement(spec)
            if req.marker and not req.marker.evaluate(markers):
                continue
            needs.append(canonicalize_name(req.name))
        found[name] = (dist, needs)
        todo += needs
    return found


def ffmpeg_component(path: Path | None, target: str):
    if not path or not path.is_file():
        return None
    with open(path, "rb") as f:
        data = f.read()
    m = re.search(rb"[Ff][Ff]mpeg version (n?[0-9][\w.+~-]*)", data)
    full = m.group(1).decode("ascii", "replace") if m else "unknown"
    num = re.match(r"n?([0-9][0-9.]*)", full)
    version = num.group(1).rstrip(".") if num else full
    gpl3 = b"--enable-version3" in data and b"--enable-gpl" in data
    comp = {
        "type": "application", "bom-ref": "ffmpeg", "name": "FFmpeg", "version": version,
        "description": f"Converts formats the browser can't play (build {full}). Bundled as "
                       + ("ffmpeg.exe." if target == "windows" else "/opt/musicsync/app/ffmpeg."),
        "licenses": [{"expression": "GPL-3.0-or-later" if gpl3 else "LGPL-2.1-or-later"}],
        "hashes": [{"alg": "SHA-256", "content": sha256(path)}],
        "purl": f"pkg:generic/ffmpeg@{version}",
        "externalReferences": [{"type": "website", "url": "https://ffmpeg.org/"},
                               {"type": "vcs", "url": "https://git.ffmpeg.org/ffmpeg.git"}],
    }
    if "gyan.dev" in full:
        comp["supplier"] = {"name": "gyan.dev (FFmpeg Windows builds)", "url": ["https://www.gyan.dev/ffmpeg/builds/"]}
        comp["externalReferences"].append({"type": "distribution", "url": "https://www.gyan.dev/ffmpeg/builds/",
                                           "comment": "Build source and the libraries' sources are linked from this page."})
    elif b"/ffbuild/" in data:
        comp["supplier"] = {"name": "BtbN FFmpeg-Builds", "url": ["https://github.com/BtbN/FFmpeg-Builds"]}
        comp["externalReferences"].append({"type": "distribution", "url": "https://github.com/BtbN/FFmpeg-Builds",
                                           "comment": "Build scripts, and the sources of the libraries it includes."})
    source_file = path.parent / "ffmpeg-source.json"
    if source_file.is_file():          # written by get_ffmpeg.py: the exact download it came from
        src = json.loads(source_file.read_text(encoding="utf-8"))
        comp["externalReferences"].append({
            "type": "distribution", "url": src["url"],
            "hashes": [{"alg": "SHA-256", "content": src["archiveSha256"]}],
            "comment": f"Downloaded by packaging/get_ffmpeg.py as {src['archive']} and checked against "
                       "the SHA-256 the builder publishes."})
    return comp


def find_ffmpeg(target: str) -> Path | None:
    fetched = ROOT / "packaging" / "build" / "ffmpeg" / ("windows" if target == "windows" else "linux") / \
        ("ffmpeg.exe" if target == "windows" else "ffmpeg")
    if fetched.is_file():               # get_ffmpeg.py's download, with its ffmpeg-source.json
        return fetched
    try:
        import imageio_ffmpeg
        return Path(imageio_ffmpeg.get_ffmpeg_exe())
    except Exception:
        return None


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--target", choices=sorted(MARKERS), default="windows",
                    help="which package it describes: the Windows installer (default) or the Linux .deb")
    ap.add_argument("--ffmpeg", type=Path, help="the FFmpeg that's bundled (default: the build's, if built)")
    ap.add_argument("--out", type=Path, default=ROOT / "sbom.cdx.json")
    ap.add_argument("--python-version", help="the bundled Python's version (default: this one's)")
    args = ap.parse_args()

    version = re.search(r'^VERSION = "([^"]+)"', (ROOT / "server.py").read_text(encoding="utf-8"), re.M).group(1)
    try:
        repo = json.loads((ROOT / "packaging" / "build" / "build_info.json").read_text(encoding="utf-8")).get("repo")
    except (OSError, ValueError):
        repo = os.environ.get("GITHUB_REPOSITORY")
    repo = repo or "Michael7140hz/SimpleMusicSyncWebApp"

    app = {
        "type": "application", "bom-ref": "musicsync", "name": "MusicSync", "version": version,
        "description": "Lists your music, plays it, and syncs ticked songs to a music player or memory card.",
        "licenses": [{"expression": "GPL-3.0-only"}],
        "purl": f"pkg:github/{repo}@v{version}",
        "externalReferences": [{"type": "vcs", "url": f"https://github.com/{repo}"},
                               {"type": "issue-tracker", "url": f"https://github.com/{repo}/issues"},
                               {"type": "distribution", "url": f"https://github.com/{repo}/releases/tag/v{version}"}],
    }
    components, deps = [], []
    pkgs = python_packages(MARKERS[args.target])
    for name, (dist, needs) in sorted(pkgs.items()):
        comp = {"type": "library", "bom-ref": f"pypi:{name}", "name": dist.metadata["Name"],
                "version": dist.version, "purl": f"pkg:pypi/{name}@{dist.version}"}
        if dist.metadata.get("Summary"):
            comp["description"] = dist.metadata["Summary"]
        if lic := license_of(dist):
            comp["licenses"] = [lic]
        if refs := refs_of(dist):
            comp["externalReferences"] = refs
        components.append(comp)
        deps.append({"ref": f"pypi:{name}", "dependsOn": sorted(f"pypi:{n}" for n in set(needs) if n in pkgs)})

    py_version = args.python_version or platform.python_version()
    linux = args.target == "linux-deb"
    if not linux:
        components.append({
        "type": "platform", "bom-ref": "cpython", "name": "CPython", "version": py_version,
        "description": "The Python runtime, bundled into MusicSync.exe by PyInstaller.",
        "licenses": [{"expression": "PSF-2.0"}], "purl": f"pkg:generic/cpython@{py_version}",
        "externalReferences": [{"type": "website", "url": "https://www.python.org/"}],
    })
    if not linux:
        deps.append({"ref": "cpython", "dependsOn": []})
    try:
        if linux:
            raise metadata.PackageNotFoundError("pyinstaller")   # the .deb runs on the system's Python
        pyi = metadata.version("pyinstaller")
        components.append({
            "type": "application", "bom-ref": "pyinstaller-bootloader", "name": "PyInstaller bootloader",
            "version": pyi, "description": "Starts MusicSync.exe and MusicSync-console.exe.",
            "licenses": [{"expression": KNOWN_LICENSES["pyinstaller"]}], "purl": f"pkg:pypi/pyinstaller@{pyi}",
            "externalReferences": [{"type": "vcs", "url": "https://github.com/pyinstaller/pyinstaller"}],
        })
        deps.append({"ref": "pyinstaller-bootloader", "dependsOn": []})
    except metadata.PackageNotFoundError:
        pass
    ff = ffmpeg_component(args.ffmpeg or find_ffmpeg(args.target), args.target)
    if ff:
        components.append(ff)
        deps.append({"ref": "ffmpeg", "dependsOn": []})
    fonts = sorted((ROOT / "static" / "fonts").glob("Selawik-*.woff2"))
    if fonts:
        components.append({
            "type": "file", "bom-ref": "selawik", "name": "Selawik font",
            "description": "Open-source stand-in for Segoe UI, used by the web page when Segoe UI isn't installed.",
            "licenses": [{"expression": "OFL-1.1"}],
            "hashes": [{"alg": "SHA-256", "content": sha256(fonts[0])}],
            "externalReferences": [{"type": "vcs", "url": "https://github.com/microsoft/Selawik"}],
            "properties": [{"name": "musicsync:files", "value": ", ".join(f.name for f in fonts)}],
        })
        deps.append({"ref": "selawik", "dependsOn": []})

    direct = [f"pypi:{canonicalize_name(n)}" for n in TOP_LEVEL] + \
        [c["bom-ref"] for c in components if c["bom-ref"] in ("cpython", "pyinstaller-bootloader", "ffmpeg", "selawik")]
    deps.insert(0, {"ref": "musicsync", "dependsOn": direct})

    bom = {
        "bomFormat": "CycloneDX", "specVersion": "1.5", "serialNumber": f"urn:uuid:{uuid.uuid4()}", "version": 1,
        "metadata": {
            "timestamp": datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
            "tools": {"components": [{"type": "application", "name": "packaging/make_sbom.py",
                                      "description": "MusicSync's SBOM script"}]},
            "component": app,
            "properties": [{"name": "musicsync:platform", "value": "Linux x86_64 (.deb)" if linux
                            else "Windows x64 (installer build)"}] + ([
                {"name": "musicsync:runtime", "value": "The distribution's Python 3 (3.11 or newer), python3-gi and "
                                                       "AppIndicator, which are installed as dependencies, not included"}]
                if linux else []),
        },
        "components": components,
        "dependencies": deps,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(bom, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"SBOM for MusicSync {version}: {len(components)} components -> {args.out}")


if __name__ == "__main__":
    main()
