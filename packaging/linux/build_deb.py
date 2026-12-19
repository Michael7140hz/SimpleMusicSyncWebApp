"""Builds musicsync_<version>_amd64.deb for Ubuntu 24.04+, Linux Mint 22+, Pop!_OS 24.04+ and
Debian 12+ (anything with Python 3.11 or newer). Run on Linux after packaging/prepare.py:

    python packaging/prepare.py
    python packaging/linux/build_deb.py

What goes in:
  /opt/musicsync/app/          MusicSync itself (run with the system's Python 3), its web page,
                               and FFmpeg (from the imageio-ffmpeg package, for converting)
  /opt/musicsync/wheels/       the Python packages, for every Python from 3.11 up that they
                               support, so installing needs no internet; the install checks
                               each against requirements-lock.txt's hashes
  /opt/musicsync/update-helper installs an update (run through pkexec, after a password prompt)
  /usr/bin/musicsync           the command; the menu entry and autostart run it
  plus the menu entry, icons and the password prompt's wording (polkit).

Needs: pip (with internet access, to fetch the locked packages), dpkg-deb, and Pillow (for the
icons). The result is packaging/Output/musicsync_<version>_amd64.deb.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
BUILD = ROOT / "packaging" / "build"
OUT = ROOT / "packaging" / "Output"
sys.path.insert(0, str(ROOT))

PYTHONS = ["3.11", "3.12", "3.13", "3.14"]        # tried in turn; those with every wheel are kept
PLATFORMS = ["manylinux_2_28_x86_64", "manylinux_2_17_x86_64", "manylinux2014_x86_64"]
APP_FILES = ["server.py", "device_layout.py", "musicsync_icon.py", "LICENSE", "CHANGELOG.md"]
# Shell scripts that must be executable in the package. Their permissions aren't taken from the
# checkout: a commit made on Windows records every file as non-executable.
SCRIPTS = ["musicsync", "update-helper", "postinst", "postrm"]
ICON_SIZES = [32, 48, 64, 128, 256]


def run(*cmd, **kw):
    print("+", " ".join(str(c) for c in cmd), flush=True)
    return subprocess.run([str(c) for c in cmd], check=True, **kw)


def pip_download(lock: Path, dest: Path, python: str, deps: bool = True) -> bool:
    """Fetches the locked wheels for one Python version. False if one has no wheel for it."""
    cmd = [sys.executable, "-m", "pip", "download", "--disable-pip-version-check", "--quiet",
           "--require-hashes", "--only-binary=:all:", "--implementation", "cp",
           "--python-version", python, "-d", str(dest), "-r", str(lock)]
    for p in PLATFORMS:
        cmd += ["--platform", p]
    if not deps:
        cmd.append("--no-deps")
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        print(f"  Python {python}: not every package has a wheel for it, so it's left out.\n"
              + "\n".join("    " + line for line in r.stderr.strip().splitlines()[-3:]))
        return False
    return True


def main() -> None:
    version = re.search(r'^VERSION = "([^"]+)"', (ROOT / "server.py").read_text(encoding="utf-8"), re.M).group(1)
    for script in SCRIPTS:
        if b"\r" in (HERE / script).read_bytes():
            sys.exit(f"packaging/linux/{script} has Windows line endings (CRLF), which break shell scripts. "
                     "Save it with Unix (LF) line endings; .gitattributes keeps them that way in Git.")
    info_file = BUILD / "build_info.json"
    if not info_file.is_file():
        sys.exit("Run packaging/prepare.py first (it writes packaging/build/build_info.json).")
    info = json.loads(info_file.read_text(encoding="utf-8"))
    repo = info.get("repo") or "Michael7140hz/SimpleMusicSyncWebApp"
    name = f"musicsync_{version}_amd64"
    stage = BUILD / "deb" / name
    shutil.rmtree(stage, ignore_errors=True)
    opt = stage / "opt" / "musicsync"
    app = opt / "app"
    (app).mkdir(parents=True)

    # MusicSync itself.
    for f in APP_FILES:
        shutil.copy2(ROOT / f, app / f)
    shutil.copytree(ROOT / "static", app / "static")
    (app / "build_info.json").write_text(json.dumps({**info, "version": version, "repo": repo,
                                                     "package": "deb"}), encoding="utf-8")

    # The Python packages, for each Python version they all have wheels for.
    wheels = opt / "wheels"
    wheels.mkdir()
    lock = HERE / "requirements-lock.txt"
    pythons = []
    for py in PYTHONS:
        tmp = BUILD / "deb" / f"wheels-{py}"
        shutil.rmtree(tmp, ignore_errors=True)
        tmp.mkdir(parents=True)
        if pip_download(lock, tmp, py):
            pythons.append(py)
            for w in tmp.iterdir():
                shutil.copy2(w, wheels / w.name)
    if not pythons or pythons[0] != PYTHONS[0]:
        sys.exit("The packages have no wheels for Python 3.11; check requirements-lock.txt.")
    shutil.copy2(lock, opt / "requirements-lock.txt")
    newest = pythons[-1]
    next_minor = f"3.{int(newest.split('.')[1]) + 1}"
    print(f"Python versions covered: {', '.join(pythons)}")

    # FFmpeg, taken out of the imageio-ffmpeg package (as the Windows build does).
    tmp = BUILD / "deb" / "ffmpeg"
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    if not pip_download(HERE / "ffmpeg-lock.txt", tmp, PYTHONS[0], deps=False):
        sys.exit("Couldn't fetch imageio-ffmpeg.")
    whl = next(tmp.glob("imageio_ffmpeg-*.whl"))
    with zipfile.ZipFile(whl) as z:
        member = next(n for n in z.namelist() if re.search(r"binaries/ffmpeg-linux[^/]*$", n))
        (app / "ffmpeg").write_bytes(z.read(member))
    (app / "ffmpeg").chmod(0o755)
    print(f"FFmpeg: {member}")

    # The command, the updater, the menu entry, icons, polkit's wording, licence notes.
    (stage / "usr" / "bin").mkdir(parents=True)
    shutil.copy2(HERE / "musicsync", stage / "usr" / "bin" / "musicsync")
    shutil.copy2(HERE / "update-helper", opt / "update-helper")
    apps = stage / "usr" / "share" / "applications"
    apps.mkdir(parents=True)
    shutil.copy2(HERE / "musicsync.desktop", apps / "musicsync.desktop")
    from musicsync_icon import draw_icon
    for size in ICON_SIZES:
        d = stage / "usr" / "share" / "icons" / "hicolor" / f"{size}x{size}" / "apps"
        d.mkdir(parents=True)
        draw_icon(size).save(d / "musicsync.png")
    polkit = stage / "usr" / "share" / "polkit-1" / "actions"
    polkit.mkdir(parents=True)
    (polkit / "io.github.musicsync.update.policy").write_text(f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE policyconfig PUBLIC "-//freedesktop//DTD PolicyKit Policy Configuration 1.0//EN"
 "http://www.freedesktop.org/standards/PolicyKit/1/policyconfig.dtd">
<policyconfig>
  <vendor>MusicSync</vendor>
  <vendor_url>https://github.com/{repo}</vendor_url>
  <action id="io.github.musicsync.update">
    <description>Install a MusicSync update</description>
    <message>Enter your password to install the MusicSync update</message>
    <icon_name>musicsync</icon_name>
    <defaults>
      <allow_any>auth_admin</allow_any>
      <allow_inactive>auth_admin</allow_inactive>
      <allow_active>auth_admin</allow_active>
    </defaults>
    <annotate key="org.freedesktop.policykit.exec.path">/opt/musicsync/update-helper</annotate>
  </action>
</policyconfig>
""", encoding="utf-8")
    doc = stage / "usr" / "share" / "doc" / "musicsync"
    doc.mkdir(parents=True)
    (doc / "copyright").write_text(
        f"MusicSync {version}\nhttps://github.com/{repo}\n\n"
        "MusicSync is licensed under the GNU General Public License version 3 (see\n"
        "/opt/musicsync/app/LICENSE or /usr/share/common-licenses/GPL-3).\n\n"
        "It includes FFmpeg (/opt/musicsync/app/ffmpeg), licensed under the GNU GPL version 3,\n"
        "from the imageio-ffmpeg package (https://github.com/imageio/imageio-ffmpeg), and the\n"
        "Python packages in /opt/musicsync/wheels under their own licences (listed in the\n"
        "release's SBOM, musicsync-<version>-linux.sbom.cdx.json).\n", encoding="utf-8")

    # Package metadata and scripts.
    debian = stage / "DEBIAN"
    debian.mkdir()
    for script in ("postinst", "postrm"):
        shutil.copy2(HERE / script, debian / script)
        (debian / script).chmod(0o755)
    shutil.copy2(HERE / "triggers", debian / "triggers")      # rebuild the venv when Python changes
    size_kb = sum(f.stat().st_size for f in stage.rglob("*") if f.is_file()) // 1024 + 1
    (debian / "control").write_text(f"""Package: musicsync
Version: {version}
Architecture: amd64
Maintainer: MusicSync maintainers <https://github.com/{repo}/issues>
Installed-Size: {size_kb}
Depends: python3 (>= 3.11), python3 (<< {next_minor}), python3-venv, python3-gi, gir1.2-ayatanaappindicator3-0.1 | gir1.2-appindicator3-0.1, pkexec | policykit-1
Recommends: zenity, xdg-utils
Section: sound
Priority: optional
Homepage: https://github.com/{repo}
Description: Play your music and keep an MP3 player in sync
 MusicSync lists the songs in your music folders with their tags, plays them,
 and copies the ones you tick to an MP3 player or SD card, with playlists by
 genre, artist and album. It opens in your web browser and only answers this
 computer (127.0.0.1); a tray icon keeps it running in the background.
""", encoding="utf-8")
    sums = []
    for f in sorted(stage.rglob("*")):
        if f.is_file() and debian not in f.parents:
            sums.append(f"{hashlib.md5(f.read_bytes()).hexdigest()}  {f.relative_to(stage)}")
    (debian / "md5sums").write_text("\n".join(sums) + "\n", encoding="utf-8")

    # Permissions as dpkg expects: programs and scripts executable, everything else not.
    executable = {stage / "usr" / "bin" / "musicsync", opt / "update-helper", app / "ffmpeg",
                  debian / "postinst", debian / "postrm"}
    for p in stage.rglob("*"):
        if p.is_dir():
            p.chmod(0o755)
        elif p.is_file():
            p.chmod(0o755 if p in executable else 0o644)
    OUT.mkdir(parents=True, exist_ok=True)
    deb = OUT / f"{name}.deb"
    run("dpkg-deb", "--root-owner-group", "-Zxz", "--build", stage, deb)
    print(f"Built {deb} ({deb.stat().st_size / 1e6:.1f} MB) for Python {', '.join(pythons)}")


if __name__ == "__main__":
    main()
