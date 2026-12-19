"""Fetches the FFmpeg that MusicSync's installer and .deb include.

    python packaging/get_ffmpeg.py windows     ->  packaging/build/ffmpeg/windows/ffmpeg.exe
    python packaging/get_ffmpeg.py linux       ->  packaging/build/ffmpeg/linux/ffmpeg

It's BtbN's static GPL build of the newest stable FFmpeg series (https://github.com/BtbN/FFmpeg-Builds),
the same for Windows and Linux. The download is checked against the SHA-256 that BtbN publishes
with it, and the program's version against MIN_VERSION, so an older FFmpeg can't slip in. What was
fetched (file, checksum, version) is written next to it as ffmpeg-source.json for the SBOM.

When a new FFmpeg series comes out (or one has security fixes), change SERIES and MIN_VERSION.
"""
import hashlib
import io
import json
import re
import sys
import tarfile
import urllib.request
import zipfile
from pathlib import Path

SERIES = "9.1"               # BtbN keeps the newest build of each release branch under "latest"
MIN_VERSION = (9, 1)         # refuse anything older (9.0.2 and earlier have known CVEs)
BASE = "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/"
FILES = {
    "windows": (f"ffmpeg-n{SERIES}-latest-win64-gpl-{SERIES}.zip", "ffmpeg.exe"),
    "linux": (f"ffmpeg-n{SERIES}-latest-linux64-gpl-{SERIES}.tar.xz", "ffmpeg"),
}
ROOT = Path(__file__).resolve().parent.parent


def fetch(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "MusicSync-build"})
    with urllib.request.urlopen(req, timeout=300) as r:
        return r.read()


def version_of(binary: bytes) -> tuple[str, tuple[int, ...]]:
    m = re.search(rb"[Ff][Ff]mpeg version (n?[0-9][\w.+~-]*)", binary)
    if not m:
        sys.exit("Couldn't find FFmpeg's version in the downloaded program.")
    full = m.group(1).decode("ascii", "replace")
    nums = tuple(int(x) for x in re.match(r"n?([0-9][0-9.]*)", full).group(1).rstrip(".").split("."))
    return full, nums


def main() -> None:
    if len(sys.argv) != 2 or sys.argv[1] not in FILES:
        sys.exit("usage: python packaging/get_ffmpeg.py windows|linux")
    target = sys.argv[1]
    archive, program = FILES[target]
    out_dir = ROOT / "packaging" / "build" / "ffmpeg" / target
    out_dir.mkdir(parents=True, exist_ok=True)

    sums = fetch(BASE + "checksums.sha256").decode("utf-8")
    expected = next((line.split()[0] for line in sums.splitlines()
                     if line.strip().endswith("  " + archive) or line.split()[-1:] == [archive]), None)
    if not expected:
        sys.exit(f"{archive} isn't in BtbN's checksum list; the series may have moved on (change SERIES).")
    print(f"Downloading {archive} ...", flush=True)
    data = fetch(BASE + archive)
    actual = hashlib.sha256(data).hexdigest()
    if actual != expected:
        sys.exit(f"{archive} doesn't match BtbN's checksum (got {actual}, expected {expected}).")

    if archive.endswith(".zip"):
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            member = next(n for n in z.namelist() if n.endswith("/bin/" + program))
            binary = z.read(member)
    else:
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:xz") as t:
            member = next(m for m in t.getmembers() if m.isfile() and m.name.endswith("/bin/" + program))
            binary = t.extractfile(member).read()

    full, nums = version_of(binary)
    if nums < MIN_VERSION:
        sys.exit(f"The downloaded FFmpeg is {full}, older than {'.'.join(map(str, MIN_VERSION))}.")
    out = out_dir / program
    out.write_bytes(binary)
    out.chmod(0o755)
    (out_dir / "ffmpeg-source.json").write_text(json.dumps({
        "url": BASE + archive, "archive": archive, "archiveSha256": actual,
        "programSha256": hashlib.sha256(binary).hexdigest(), "version": full,
        "supplier": "BtbN FFmpeg-Builds", "supplierUrl": "https://github.com/BtbN/FFmpeg-Builds",
    }, indent=2), encoding="utf-8")
    print(f"FFmpeg {full} ({target}) -> {out}")


if __name__ == "__main__":
    main()
