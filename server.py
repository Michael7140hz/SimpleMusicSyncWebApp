r"""
MusicSync (local web app)

Runs a small server on http://127.0.0.1:8765 that reads your music folder,
streams songs to the browser and copies/removes songs on an external drive.
Only your own computer can reach it.

By default it lives in the system tray (no window). Run with --console to get
a console window instead.

Where things are kept:
  - the program and its web page: next to MusicSync.exe (e.g. Program Files), read-only;
  - each Windows user's settings and library index: %AppData%\MusicSync;
  - each user's caches (album art, converted songs) and logs: %LocalAppData%\MusicSync.
So people sharing a PC each have their own folders, ticks, settings and history.
"""
import base64
import collections
import faulthandler
import hashlib
import io
import itertools
import json
import logging
import logging.handlers
import mimetypes
import re
import os
import shutil
import sqlite3
import stat
import subprocess
import sys
import threading
import time
import traceback
import unicodedata
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path

import mutagen
import device_layout as layout
from flask import Flask, abort, jsonify, request, send_file, send_from_directory
from werkzeug.exceptions import HTTPException

if sys.stdout is None:          # started with pythonw.exe (tray mode)
    sys.stdout = open(os.devnull, "w")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w")

VERSION = "1.4.1"   # also add the changes to CHANGELOG.md
HOST = "127.0.0.1"
PORT = int(os.environ.get("MUSICSYNC_PORT", "8765"))
IS_WIN = os.name == "nt"
IS_MAC = sys.platform == "darwin"
# Packaged as MusicSync.exe (PyInstaller)? Then the program files are in the install folder,
# and the web page etc. in its _internal subfolder.
FROZEN = bool(getattr(sys, "frozen", False))
APP_DIR = Path(sys.executable).resolve().parent if FROZEN else Path(__file__).resolve().parent
RES_DIR = Path(getattr(sys, "_MEIPASS", APP_DIR))
# Per-user folders. Nothing is ever written to the program's own folder.
#   Windows: %APPDATA%\MusicSync (settings, library index) and %LOCALAPPDATA%\MusicSync (log, cache)
#   Linux:   ~/.config/MusicSync and ~/.cache/MusicSync (or $XDG_CONFIG_HOME / $XDG_CACHE_HOME)
#   macOS:   ~/Library/Application Support/MusicSync and ~/Library/Caches/MusicSync
# APPDATA / LOCALAPPDATA, when set, win everywhere (handy for testing with a throwaway profile).
if os.environ.get("APPDATA") or IS_WIN:
    _CONFIG = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    _CACHE = Path(os.environ.get("LOCALAPPDATA") or _CONFIG)
elif IS_MAC:
    _CONFIG = Path.home() / "Library" / "Application Support"
    _CACHE = Path.home() / "Library" / "Caches"
else:
    _CONFIG = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    _CACHE = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
DATA_DIR = _CONFIG / "MusicSync"
LOCAL_DIR = _CACHE / "MusicSync"


def _build_info() -> dict:
    """build_info.json, written when MusicSync is packaged: the repo it came from, and on Linux
    "package": "deb" for a copy installed from the .deb."""
    try:
        return json.loads((RES_DIR / "build_info.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


BUILD_INFO = _build_info()
# Installed from the .deb (Ubuntu, Linux Mint, Pop!_OS...): it can update itself and start at login.
DEB = not IS_WIN and BUILD_INFO.get("package") == "deb"
INSTALLED = (FROZEN and IS_WIN) or DEB

META_DIR = ".musicsync"     # on each device: its settings and the playlists MusicSync made
EXTENSIONS = {".mp3", ".m4a", ".aac", ".wav", ".flac", ".ogg", ".opus", ".wma", ".aif", ".aiff",
              ".ape", ".wv", ".mpc", ".tta", ".dsf"}
AUDIO_TYPES = {
    ".mp3": "audio/mpeg", ".m4a": "audio/mp4", ".aac": "audio/aac", ".wav": "audio/wav",
    ".flac": "audio/flac", ".ogg": "audio/ogg", ".opus": "audio/ogg", ".wma": "audio/x-ms-wma",
    ".aif": "audio/aiff", ".aiff": "audio/aiff",
    ".ape": "audio/x-ape", ".wv": "audio/x-wavpack", ".mpc": "audio/x-musepack",
    ".tta": "audio/x-tta", ".dsf": "audio/x-dsf",
}
PARTIAL = ".musicsync-partial"

app = Flask(__name__, static_folder=str(RES_DIR / "static"), static_url_path="/static")

# ---------------------------------------------------------------------------
# Logging: everything important also goes to musicsync.log in
# %LocalAppData%\MusicSync\logs, so problems can be traced after the fact.
# ---------------------------------------------------------------------------
LOG_FILE = LOCAL_DIR / "logs" / "musicsync.log"
log = logging.getLogger("musicsync")
log.setLevel(logging.INFO)
try:
    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    _fh = logging.handlers.RotatingFileHandler(LOG_FILE, maxBytes=1_000_000, backupCount=2, encoding="utf-8")
    _fh.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    log.addHandler(_fh)
    _crash_file = open(LOG_FILE.with_suffix(".crash.log"), "a", encoding="utf-8")
    faulthandler.enable(file=_crash_file)   # records hard crashes of the Python process
except OSError:
    pass
if sys.stderr is not None and getattr(sys.stderr, "name", "") != os.devnull:
    log.addHandler(logging.StreamHandler())
# Only show errors from the web server in the console, not every request.
logging.getLogger("werkzeug").setLevel(logging.ERROR)


# ---------------------------------------------------------------------------
# Activity feed: short, plain-language entries shown in the page's status bar
# (hover for history). Also written to musicsync.log.
# ---------------------------------------------------------------------------
_activity = collections.deque(maxlen=200)
_activity_lock = threading.Lock()
_activity_seq = 0


def activity(message: str, level: str = "info") -> None:
    """level: "info", "success", "warning" or "error"."""
    global _activity_seq
    message = " ".join(str(message).split())[:400]
    with _activity_lock:
        _activity_seq += 1
        _activity.append({"seq": _activity_seq, "time": time.time(), "level": level, "message": message})
    {"warning": log.warning, "error": log.error}.get(level, log.info)("Activity: %s", message)


def disable_quick_edit() -> None:
    """Clicking in a Windows console window normally pauses the program until a key is
    pressed ("QuickEdit"), which freezes the server. Turn that off for this window."""
    if not IS_WIN:
        return
    try:
        import ctypes
        k32 = ctypes.windll.kernel32
        handle = k32.GetStdHandle(-10)          # STD_INPUT_HANDLE
        mode = ctypes.c_uint32()
        if k32.GetConsoleMode(handle, ctypes.byref(mode)):
            ENABLE_QUICK_EDIT_MODE, ENABLE_EXTENDED_FLAGS = 0x0040, 0x0080
            k32.SetConsoleMode(handle, (mode.value & ~ENABLE_QUICK_EDIT_MODE) | ENABLE_EXTENDED_FLAGS)
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------

def _settings_file() -> Path:
    return DATA_DIR / "web-settings.json"


def load_settings() -> dict:
    try:
        return json.loads(_settings_file().read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_settings(data: dict) -> None:
    try:
        f = _settings_file()
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(data, indent=2), encoding="utf-8")
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def norm_rel(rel: str) -> str:
    """A path on the device, as its file system sees it. Players use FAT32 or exFAT, which ignore
    case ("Song.mp3" and "song.mp3" are one file), on Linux and macOS as much as on Windows."""
    if IS_WIN:
        return os.path.normcase(os.path.normpath(rel))
    return unicodedata.normalize("NFC", os.path.normpath(rel)).lower()


def paths_overlap(a: str, b: str) -> bool:
    x = os.path.normcase(os.path.abspath(a)).rstrip("\\/") + os.sep
    y = os.path.normcase(os.path.abspath(b)).rstrip("\\/") + os.sep
    return x.startswith(y) or y.startswith(x)


def device_available(folder) -> bool:
    """True when the drive holding the device folder is plugged in."""
    if not folder:
        return False
    if IS_WIN:
        anchor = Path(folder).anchor
        return bool(anchor) and os.path.exists(anchor)
    folder = os.path.abspath(folder).rstrip("/")
    return os.path.isdir(folder) or os.path.isdir(os.path.dirname(folder))


def disk_space(path: str):
    p = os.path.abspath(path)
    while not os.path.exists(p):           # target folder may not exist yet
        parent = os.path.dirname(p)
        if parent == p:
            return None
        p = parent
    try:
        u = shutil.disk_usage(p)
        return {"free": u.free, "total": u.total}
    except OSError:
        return None


def _first(tags, *keys) -> str:
    if not tags:
        return ""
    for k in keys:
        try:
            v = tags.get(k)
        except Exception:
            v = None
        if not v:
            continue
        if isinstance(v, list):
            seen, parts = set(), []
            for x in v:                      # some formats store the same value twice
                x = str(x).strip()
                if x and x.lower() not in seen:
                    seen.add(x.lower()); parts.append(x)
            v = "; ".join(parts)             # several values (artists, genres): kept apart by "; "
        v = str(v).strip()
        if v:
            return v
    return ""


def _leading_int(text: str) -> int:
    digits = ""
    for ch in text.strip():
        if ch.isdigit():
            digits += ch
        else:
            break
    return int(digits) if digits else 0


def read_tags(path: str, size: int) -> dict:
    """Reads tags and audio properties. Never raises: unreadable files keep their file name as title."""
    t = {
        "title": os.path.splitext(os.path.basename(path))[0],
        "artist": "", "album": "", "genre": "", "year": 0, "track": 0,
        "duration": 0.0, "bitrate": 0, "sampleRate": 0,
    }
    try:
        f = mutagen.File(path, easy=True)
        if f is not None:
            tags = f.tags
            # easy keys (MP3/MP4/FLAC/OGG), ID3 frames (WAV/AIFF), ASF names (WMA)
            t["title"] = _first(tags, "title", "TIT2", "Title") or t["title"]
            t["artist"] = _first(tags, "artist", "TPE1", "Author", "albumartist", "TPE2", "WM/AlbumArtist")
            t["album"] = _first(tags, "album", "TALB", "WM/AlbumTitle")
            t["genre"] = _first(tags, "genre", "TCON", "WM/Genre")
            t["year"] = _leading_int(_first(tags, "date", "TDRC", "WM/Year", "year"))
            t["track"] = _leading_int(_first(tags, "tracknumber", "TRCK", "WM/TrackNumber"))
            info = f.info
            if info is not None:
                t["duration"] = float(getattr(info, "length", 0) or 0)
                bitrate = int(getattr(info, "bitrate", 0) or 0)
                if not bitrate and t["duration"] > 0:
                    bitrate = int(size * 8 / t["duration"])  # estimate
                t["bitrate"] = round(bitrate / 1000)
                t["sampleRate"] = int(getattr(info, "sample_rate", 0) or 0)
    except Exception:
        pass
    return t


# ---------------------------------------------------------------------------
# Library index (SQLite in %AppData%\MusicSync): remembers every file's size,
# modified time, tags and sync choice, so rescans only read new/changed files.
# ---------------------------------------------------------------------------

TAGS_VERSION = 2          # bump to have tags read again (see scan_library)
TAG_FIELDS = ("title", "artist", "album", "genre", "year", "track", "duration", "bitrate", "sampleRate")
DB_COLS = ("title", "artist", "album", "genre", "year", "track", "duration", "bitrate", "sample_rate")


def libraries_key(folders) -> str:
    """One key for a set of music folders (used to tell whether a saved spot belongs to them)."""
    return "|".join(sorted(library_key(f) for f in folders))


def library_key(folder: str) -> str:
    return os.path.normcase(os.path.abspath(folder)).rstrip("\\/")


class LibraryIndex:
    def __init__(self, path: Path):
        self.path = path
        self.lock = threading.Lock()
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            self.db = self._open()
        except sqlite3.DatabaseError:
            log.warning("Library index was damaged; starting a fresh one.")
            try:
                path.replace(path.with_suffix(".damaged"))
            except OSError:
                pass
            self.db = self._open()

    def _open(self):
        db = sqlite3.connect(self.path, check_same_thread=False)
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("""CREATE TABLE IF NOT EXISTS tracks (
            id INTEGER PRIMARY KEY,
            library TEXT NOT NULL,
            relkey TEXT NOT NULL,          -- normalised relative path, used for matching
            rel TEXT NOT NULL,             -- relative path as found on disk
            size INTEGER, mtime_ns INTEGER,
            title TEXT, artist TEXT, album TEXT, genre TEXT,
            year INTEGER, track INTEGER, duration REAL, bitrate INTEGER, sample_rate INTEGER,
            selected INTEGER,              -- 1 keep on device, 0 don't, NULL not decided yet
            UNIQUE (library, relkey))""")
        cols = {r[1] for r in db.execute("PRAGMA table_info(tracks)")}
        if "qhash" not in cols:                          # added in a later version
            db.execute("ALTER TABLE tracks ADD COLUMN qhash TEXT")
        # Fingerprints of files on devices, so a device rescan doesn't read them again.
        db.execute("""CREATE TABLE IF NOT EXISTS device_files (
            device TEXT NOT NULL, relkey TEXT NOT NULL,
            size INTEGER, mtime_ns INTEGER, qhash TEXT,
            PRIMARY KEY (device, relkey))""")
        # Songs already ticked once because they were found elsewhere on a device (so an untick sticks).
        db.execute("""CREATE TABLE IF NOT EXISTS device_protected (
            device TEXT NOT NULL, song_id INTEGER NOT NULL, PRIMARY KEY (device, song_id))""")
        db.execute("SELECT count(*) FROM tracks").fetchone()   # fails fast if the file is damaged
        db.commit()
        return db

    def load(self, library: str) -> dict:
        """relkey -> row dict for every indexed file of this library."""
        with self.lock:
            cur = self.db.execute(
                "SELECT id, relkey, rel, size, mtime_ns, " + ", ".join(DB_COLS) + ", selected, qhash "
                "FROM tracks WHERE library = ?", (library,))
            rows = {}
            for r in cur:
                row = {"id": r[0], "relkey": r[1], "rel": r[2], "size": r[3], "mtime_ns": r[4]}
                row.update(zip(TAG_FIELDS, r[5:14]))
                row["selected"] = None if r[14] is None else bool(r[14])
                row["qhash"] = r[15]
                rows[r[1]] = row
            return rows

    def update(self, upserts: list[dict], removed_ids: list[int],
               moves: list[tuple[int, dict]] = ()) -> None:
        """Each upsert and move carries its music folder's key in "library"."""
        with self.lock, self.db:
            # Songs moved or renamed (even into another chosen folder) keep their id, so their tick stays.
            self.db.executemany(
                "UPDATE tracks SET library = ?, relkey = ?, rel = ?, size = ?, mtime_ns = ? WHERE id = ?",
                [(u["library"], u["relkey"], u["rel"], u["size"], u["mtime_ns"], song_id) for song_id, u in moves])
            self.db.executemany(
                "INSERT INTO tracks (library, relkey, rel, size, mtime_ns, " + ", ".join(DB_COLS) + ") "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT (library, relkey) DO UPDATE SET rel = excluded.rel, size = excluded.size, "
                "mtime_ns = excluded.mtime_ns, " + ", ".join(f"{c} = excluded.{c}" for c in DB_COLS) + ", "
                "qhash = CASE WHEN tracks.size = excluded.size AND tracks.mtime_ns = excluded.mtime_ns "
                "THEN tracks.qhash ELSE NULL END",       # a changed file needs a new fingerprint
                [(u["library"], u["relkey"], u["rel"], u["size"], u["mtime_ns"], *(u[f] for f in TAG_FIELDS))
                 for u in upserts])
            self.db.executemany("DELETE FROM tracks WHERE id = ?", [(i,) for i in removed_ids])

    def set_fingerprints(self, items: list[tuple[int, str]]) -> None:
        if items:
            with self.lock, self.db:
                self.db.executemany("UPDATE tracks SET qhash = ? WHERE id = ?", [(h, i) for i, h in items])

    def device_fingerprints(self, device: str) -> dict:
        with self.lock:
            return {r[0]: (r[1], r[2], r[3]) for r in self.db.execute(
                "SELECT relkey, size, mtime_ns, qhash FROM device_files WHERE device = ?", (device,))}

    def protected(self, device: str) -> set:
        with self.lock:
            return {r[0] for r in self.db.execute("SELECT song_id FROM device_protected WHERE device = ?", (device,))}

    def add_protected(self, device: str, ids: list[int]) -> None:
        if ids:
            with self.lock, self.db:
                self.db.executemany("INSERT OR IGNORE INTO device_protected (device, song_id) VALUES (?, ?)",
                                    [(device, i) for i in ids])

    def set_device_fingerprints(self, device: str, items: list[tuple[str, int, int, str]]) -> None:
        if items:
            with self.lock, self.db:
                self.db.executemany(
                    "INSERT OR REPLACE INTO device_files (device, relkey, size, mtime_ns, qhash) VALUES (?, ?, ?, ?, ?)",
                    [(device, *it) for it in items])

    def set_selected(self, changes: list[tuple[int, bool]]) -> None:
        if not changes:
            return
        with self.lock, self.db:
            self.db.executemany("UPDATE tracks SET selected = ? WHERE id = ?",
                                [(1 if v else 0, i) for i, v in changes])


def _index_path() -> Path:
    return DATA_DIR / "library-index.sqlite"


INDEX = LibraryIndex(_index_path())

FINGERPRINT_CHUNK = 16 * 1024


def fingerprint(path: str, size: int):
    """A quick fingerprint of a file: its size plus 16 KB from the start, middle and end.
    Two different songs of exactly the same size practically never share it, and it reads
    48 KB instead of the whole file. None if the file can't be read."""
    h = hashlib.blake2b(digest_size=16)
    h.update(int(size).to_bytes(8, "little"))
    try:
        with open(path, "rb") as f:
            for offset in sorted({0, max(0, size // 2 - FINGERPRINT_CHUNK // 2), max(0, size - FINGERPRINT_CHUNK)}):
                f.seek(offset)
                h.update(f.read(FINGERPRINT_CHUNK))
    except OSError:
        return None
    return h.hexdigest()


# ---------------------------------------------------------------------------
# Converting formats the browser can't play (WMA, AIFF, ALAC, APE, ...).
# FFmpeg turns them into FLAC (lossless sources) or 320 kbps MP3 (lossy sources),
# which every modern browser plays. Results are cached so each file is only
# converted once; the cache is trimmed to CONVERT_CACHE_LIMIT.
# ---------------------------------------------------------------------------

CONVERT_CACHE_LIMIT = 2 * 1024 ** 3      # 2 GB
LOSSLESS_CODECS = ("pcm_", "alac", "flac", "wmalossless", "ape", "wavpack", "tta", "mlp", "truehd", "dsd_")
NO_WINDOW = 0x08000000 if IS_WIN else 0  # CREATE_NO_WINDOW: no console flash in tray mode


FFMPEG_PROBLEM = ""


def find_ffmpeg():
    """FFmpeg bundled with MusicSync.exe or the .deb; else (running from source) an ffmpeg in the
    app folder, which lets you use a newer FFmpeg than the package has; else the imageio-ffmpeg
    package's; else one on PATH."""
    global FFMPEG_PROBLEM
    problems = []
    name = "ffmpeg.exe" if IS_WIN else "ffmpeg"
    for bundled in (RES_DIR / name, RES_DIR / "ffmpeg" / name):
        if (FROZEN or DEB) and bundled.is_file():     # MusicSync.exe's, or the .deb's
            return str(bundled)
    local = APP_DIR / name
    if local.is_file():
        return str(local)
    try:
        import imageio_ffmpeg
        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and os.path.isfile(exe):
            return exe
        problems.append("imageio-ffmpeg is installed but has no FFmpeg program for this PC")
    except ImportError:
        problems.append("the imageio-ffmpeg package isn't installed (see converter-install.log)")
    except Exception as e:
        problems.append(f"imageio-ffmpeg failed: {e}")
    found = shutil.which("ffmpeg")
    if found:
        return found
    problems.append(f"no {local.name} in the app folder and none on PATH")
    FFMPEG_PROBLEM = "; ".join(problems)
    return None


FFMPEG = find_ffmpeg()


def _convert_dir() -> Path:
    return LOCAL_DIR / "converted"


CONVERT_DIR = _convert_dir()
_convert_locks: dict[str, threading.Lock] = {}
_convert_locks_guard = threading.Lock()


class ConvertError(Exception):
    pass


# FFmpeg works out a file's format from its contents, whatever its name, and some formats
# (playlists, RTSP, concat lists) tell it to open other files or network addresses. Songs are
# local files, so FFmpeg is only allowed to read local files.
FFMPEG_INPUT = ["-protocol_whitelist", "file"]


def _probe_audio(path: str) -> tuple[str, int]:
    """(codec name, sample rate) of the first audio stream, read from FFmpeg's description."""
    r = subprocess.run([FFMPEG, "-hide_banner", *FFMPEG_INPUT, "-i", path], capture_output=True, text=True,
                       errors="replace", creationflags=NO_WINDOW, timeout=60)
    import re
    m = re.search(r"Audio:\s*([\w-]+)[^\n]*?(\d+)\s*Hz", r.stderr)
    if not m:
        raise ConvertError("FFmpeg found no audio in this file. It may be damaged.")
    return m.group(1).lower(), int(m.group(2))


def converted_file(t: dict) -> Path:
    """Returns a browser-friendly copy of the song, converting it first if needed."""
    if not FFMPEG:
        raise ConvertError("FFmpeg isn't installed, so this format can't be converted for playback.")
    src = t["path"]
    try:
        st = os.stat(src)
    except OSError as e:
        raise ConvertError(f"Couldn't read the file ({e.strerror or e}).")
    stem = f"{t.get('cachekey', t['id'])}-{st.st_size}-{st.st_mtime_ns}"

    with _convert_locks_guard:
        lock = _convert_locks.setdefault(stem, threading.Lock())
    with lock:                                   # one conversion per song at a time
        for ext in (".flac", ".mp3"):
            done = CONVERT_DIR / (stem + ext)
            if done.is_file():
                os.utime(done)                   # mark as recently used
                return done

        codec, rate = _probe_audio(src)
        lossless = codec.startswith(LOSSLESS_CODECS)
        CONVERT_DIR.mkdir(parents=True, exist_ok=True)
        out = CONVERT_DIR / (stem + (".flac" if lossless else ".mp3"))
        tmp = out.with_name(out.stem + ".part" + out.suffix)
        cmd = [FFMPEG, "-hide_banner", "-loglevel", "error", "-y", *FFMPEG_INPUT, "-i", src, "-vn", "-map", "0:a:0",
               "-map_metadata", "-1"]
        if lossless:
            # FLAC tops out at 655 kHz; DSD sources get a sensible high-resolution rate.
            cmd += ["-c:a", "flac"] + (["-ar", "88200", "-sample_fmt", "s32"] if codec.startswith("dsd_") else [])
        else:
            cmd += ["-c:a", "libmp3lame", "-b:a", "320k"] + (["-ar", "48000"] if rate > 48000 else [])
        cmd.append(str(tmp))
        started = time.monotonic()
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, errors="replace",
                               creationflags=NO_WINDOW, timeout=600)
        except subprocess.TimeoutExpired:
            _try_remove(str(tmp))
            raise ConvertError("Converting took too long and was stopped.")
        if r.returncode != 0 or not tmp.is_file() or tmp.stat().st_size == 0:
            _try_remove(str(tmp))
            detail = (r.stderr or "").strip().splitlines()[-1:] or ["unknown error"]
            log.warning("Conversion failed for %s: %s", src, r.stderr.strip()[-500:])
            activity(f"Couldn't convert “{t['title']}” for playback; the file may be damaged.", "error")
            raise ConvertError(f"FFmpeg couldn't convert it ({detail[0][:160]}). The file may be damaged.")
        os.replace(tmp, out)
        activity(f"Converted “{t['title']}” from {os.path.splitext(src)[1][1:].upper()} to "
                 f"{out.suffix[1:].upper()} for playback ({time.monotonic() - started:.1f}s).")
    _trim_convert_cache()
    return out


def _trim_convert_cache() -> None:
    try:
        files = [f for f in CONVERT_DIR.iterdir() if f.is_file()]
    except OSError:
        return
    stats = []
    for f in files:
        try:
            stats.append((f.stat().st_mtime, f.stat().st_size, f))
        except OSError:
            pass
    total = sum(s for _, s, _ in stats)
    for _, size, f in sorted(stats, key=lambda x: x[0]):   # oldest first
        if total <= CONVERT_CACHE_LIMIT:
            break
        if ".part" in f.name:
            continue
        try:
            f.unlink()
            total -= size
        except OSError:
            pass


def public_track(t: dict) -> dict:
    return {k: v for k, v in t.items() if k not in ("path", "qhash", "devrel", "root", "cachekey", "folderrel", "mtime", "stale")}


# ---------------------------------------------------------------------------
# Album art (for Theater mode and the player): taken from the song's tags, or
# from a cover/folder image next to it. Resized copies are cached per album in
# %LocalAppData%\MusicSync\art so each album is only read once.
# ---------------------------------------------------------------------------

ART_SIZES = {"small": 300, "large": 800}
ART_DIR = CONVERT_DIR.parent / "art"
ART_NAMES = ("cover", "folder", "front", "album", "albumart", "albumartlarge")
ART_EXTS = (".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif")
_art_locks: dict[str, threading.Lock] = {}
_art_locks_guard = threading.Lock()

try:
    from PIL import Image as _PILImage
except Exception:          # Pillow missing: art is served unresized
    _PILImage = None


def album_key(t: dict) -> str:
    folder = os.path.normcase(os.path.dirname(t["path"]))
    return hashlib.sha1(f"{folder}|{(t.get('album') or '').strip().lower()}".encode("utf-8", "replace")).hexdigest()[:24]


def _asf_picture(raw: bytes):
    """WM/Picture: type, size, mime and description (UTF-16, zero-terminated), then the image."""
    try:
        size = int.from_bytes(raw[1:5], "little")
        pos = 5
        for _ in range(2):                         # skip mime type and description
            end = pos
            while raw[end:end + 2] != b"\0\0":
                end += 2
            pos = end + 2
        return raw[pos:pos + size] or None
    except Exception:
        return None


def embedded_art(path: str):
    """Image bytes stored in the file's tags, or None."""
    try:
        f = mutagen.File(path)
    except Exception:
        return None
    if f is None:
        return None
    pics = getattr(f, "pictures", None)            # FLAC
    if pics:
        front = [p for p in pics if p.type == 3]
        return (front or pics)[0].data
    tags = f.tags
    if not tags:
        return None
    try:
        if hasattr(tags, "getall"):                # ID3: MP3, WAV, AIFF
            apic = tags.getall("APIC")
            if apic:
                front = [a for a in apic if a.type == 3]
                return (front or apic)[0].data
        if "covr" in tags:                         # MP4 / M4A
            return bytes(tags["covr"][0])
        if "metadata_block_picture" in tags:       # OGG / Opus
            from mutagen.flac import Picture
            return Picture(base64.b64decode(tags["metadata_block_picture"][0])).data
        if "WM/Picture" in tags:                   # WMA
            return _asf_picture(bytes(tags["WM/Picture"][0].value))
        for key in ("Cover Art (Front)", "Cover Art (Other)"):   # APE, WavPack, Musepack
            if key in tags:
                raw = bytes(tags[key].value)
                return raw.split(b"\0", 1)[1] if b"\0" in raw[:256] else raw
    except Exception:
        return None
    return None


def folder_art(folder: str):
    """A cover image file in the song's folder, or None."""
    try:
        names = [n for n in os.listdir(folder) if os.path.splitext(n)[1].lower() in ART_EXTS]
    except OSError:
        return None
    def rank(name):
        stem = os.path.splitext(name)[0].lower().replace(" ", "").replace("_", "")
        if "small" in stem:
            return 90
        for i, wanted in enumerate(ART_NAMES):
            if stem == wanted or stem.startswith(wanted):
                return i
        return 50 if "cover" in stem or "front" in stem else 99
    names = sorted((n for n in names if rank(n) < 99), key=rank)
    return os.path.join(folder, names[0]) if names else None


def album_art(t: dict, size: str) -> Path | None:
    """Path to a cached JPEG of the song's album art at the given size, or None."""
    key = album_key(t)
    ART_DIR.mkdir(parents=True, exist_ok=True)
    out = ART_DIR / f"{key}-{size}.jpg"
    none = ART_DIR / f"{key}.none"
    if out.is_file():
        return out
    if none.is_file() and time.time() - none.stat().st_mtime < 86400:   # re-check missing art daily
        return None
    with _art_locks_guard:
        lock = _art_locks.setdefault(key, threading.Lock())
    with lock:
        if out.is_file():
            return out
        # The song itself, then a few others from the same album, then a cover image file.
        with S.lock:
            same = [o for o in S.tracks if o is not t and album_key(o) == key][:4]
        data = None
        for cand in [t, *same]:
            data = embedded_art(cand["path"])
            if data:
                break
        if not data:
            img_file = folder_art(os.path.dirname(t["path"]))
            if img_file:
                try:
                    with open(img_file, "rb") as fh:
                        data = fh.read()
                except OSError:
                    data = None
        if not data:
            none.touch()
            return None
        try:
            if _PILImage is None:
                out.write_bytes(data)
            else:
                with _PILImage.open(io.BytesIO(data)) as im:
                    im = im.convert("RGB")
                    for name, px in ART_SIZES.items():
                        copy = im.copy()
                        copy.thumbnail((px, px), _PILImage.LANCZOS)
                        copy.save(ART_DIR / f"{key}-{name}.jpg", "JPEG", quality=86, optimize=True)
        except Exception as e:
            log.warning("Couldn't read album art for %s: %s", t["rel"], e)
            none.touch()
            return None
        _try_remove(str(none))
    return out if out.is_file() else None


# ---------------------------------------------------------------------------
# Device
# ---------------------------------------------------------------------------

class Device:
    """A folder on an external drive that mirrors the checked songs.

    A song counts as on the device when a file there is the same song:
      1. the same path and size as in your music folder (most files), or
      2. anywhere else on the device, with the same size and fingerprint, so songs
         moved or renamed on the device still count. Only files left over from
         step 1 are fingerprinted, and only against songs of exactly their size."""

    def __init__(self, folder: str):
        self.folder = os.path.abspath(folder)
        self.key = os.path.normcase(self.folder)
        self.files: dict[str, tuple[str, int, int]] = {}   # relkey -> (rel, size, mtime_ns)
        self.matches: dict[int, list[str]] = {}            # song id -> device paths (rel) holding it
        # Music files on the device that aren't any song in the music folders (see others()).
        self.other_ids: dict[str, int] = {}                 # relkey -> id (negative, stable while it runs)
        self.other_tags: dict[str, tuple] = {}              # relkey -> (size, mtime_ns, tags)
        # This device's own settings and the playlists MusicSync made on it, kept on the device
        # in .musicsync/device.json so they travel with it (see device_layout.DEFAULT_SETTINGS).
        self.settings = layout.clean_settings(None)
        self.made: dict[str, str] = {}                      # playlist path (from self.folder) -> content hash
        # Which library file each device file was copied from, and that file's size and time
        # then: device relkey -> {"rel", "src" (library path in its folder), "size", "mtime"}.
        # Finds songs renamed by a tag change, and songs changed since they were copied.
        self.manifest: dict[str, dict] = {}
        self.manifest_dirty = False
        self.load_meta()

    # ---- settings kept on the device ----
    @property
    def meta_file(self) -> str:
        return os.path.join(self.folder, META_DIR, "device.json")

    def load_meta(self) -> None:
        try:
            with open(self.meta_file, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            data = {}
        self.settings = layout.clean_settings(data.get("settings"))
        made = data.get("playlists")
        self.made = {str(k): str(v) for k, v in made.items()} if isinstance(made, dict) else {}
        files = data.get("files")
        self.manifest = {}
        if isinstance(files, list):
            for e in files:
                if isinstance(e, dict) and isinstance(e.get("rel"), str) and isinstance(e.get("src"), str):
                    self.manifest[norm_rel(e["rel"])] = {"rel": e["rel"], "src": e["src"],
                                                         "size": int(e.get("size") or 0), "mtime": int(e.get("mtime") or 0)}

    def save_meta(self) -> None:
        folder = os.path.dirname(self.meta_file)
        os.makedirs(folder, exist_ok=True)
        if IS_WIN:
            try:                                  # hidden, so players' folder views skip it
                import ctypes
                ctypes.windll.kernel32.SetFileAttributesW(folder, 0x2)
            except Exception:
                pass
        tmp = self.meta_file + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"app": "MusicSync", "version": VERSION, "settings": self.settings,
                       "playlists": self.made, "files": list(self.manifest.values())},
                      f, separators=(",", ":"), ensure_ascii=False)
        os.replace(tmp, self.meta_file)
        self.manifest_dirty = False

    def save_meta_quietly(self) -> None:
        try:
            self.save_meta()
        except OSError as e:
            log.warning("Couldn't save %s: %r", self.meta_file, e)

    def record(self, t: dict, rel: str) -> None:
        """Notes that the device file at rel is song t, as its library file is now."""
        self.manifest[norm_rel(rel)] = {"rel": rel, "src": t["folderrel"], "size": t["size"], "mtime": t.get("mtime", 0)}
        self.manifest_dirty = True

    def forget(self, rel: str) -> None:
        if self.manifest.pop(norm_rel(rel), None) is not None:
            self.manifest_dirty = True

    @property
    def flat(self) -> bool:
        return self.settings["layout"] == "flat"

    def scan(self) -> None:
        files = {}
        if os.path.isdir(self.folder):
            for dirpath, dirs, names in os.walk(self.folder):
                dirs[:] = [d for d in dirs if d != META_DIR]
                for name in names:
                    full = os.path.join(dirpath, name)
                    if name.endswith(PARTIAL):        # leftover from an interrupted copy
                        try:
                            os.remove(full)
                        except OSError:
                            pass
                        continue
                    try:
                        st = os.stat(full)
                        rel = os.path.relpath(full, self.folder)
                        files[norm_rel(rel)] = (rel, st.st_size, st.st_mtime_ns)
                    except OSError:
                        pass
        self.files = files

    def match(self, tracks: list[dict]) -> int:
        """Works out which device files hold which songs. Returns how many were found
        somewhere other than their usual path (moved or renamed)."""
        matches: dict[int, list[str]] = {}
        claimed = set()
        flat = self.flat
        # 0. Files MusicSync copied: the record says which library file each came from, even if
        #    the song has been renamed since (a tag change) or changed (it then needs updating).
        by_src = {norm_rel(t["folderrel"]): t for t in tracks}
        for k, e in list(self.manifest.items()):
            f = self.files.get(k)
            if not f:
                self.forget(e["rel"])                       # gone from the device
                continue
            t = by_src.get(norm_rel(e["src"]))
            if t is None or f[1] != e["size"]:
                continue                                    # not in the list now, or changed on the device
            matches.setdefault(t["id"], []).append(f[0])
            claimed.add(k)
            if t["size"] != e["size"] or t.get("mtime") != e["mtime"]:
                t["stale"] = True                           # the library file changed since it was copied
        for t in tracks:
            if t["id"] not in matches:
                t["stale"] = False
        for t in tracks:                                  # 1. the expected path, same size
            if t["id"] in matches:
                if not flat:
                    t["devrel"] = t["folderrel"]
                continue
            if not flat:
                t["devrel"] = t["folderrel"]
                tries = [t["devrel"]]
            else:
                # Its flat names, or where the "same folders" layout put it (after switching).
                tries = [*itertools.islice(layout.flat_candidates(t), 3), t["folderrel"]]
            for rel in tries:
                k = norm_rel(rel)
                f = self.files.get(k)
                if f and f[1] == t["size"] and k not in claimed:
                    matches[t["id"]] = [f[0]]
                    claimed.add(k)
                    break

        leftovers: dict[int, list[str]] = {}             # 2. the rest, grouped by size
        for k, (rel, size, _mt) in self.files.items():
            if k not in claimed and os.path.splitext(k)[1].lower() in EXTENSIONS:
                leftovers.setdefault(size, []).append(k)
        moved = 0
        if leftovers:
            by_size: dict[int, list[dict]] = {}
            for t in tracks:
                if t["size"] in leftovers:
                    by_size.setdefault(t["size"], []).append(t)
            known = INDEX.device_fingerprints(self.key) if by_size else {}
            new_lib, new_dev = [], []
            for size, keys in leftovers.items():
                candidates = by_size.get(size)
                if not candidates:
                    continue
                lib_by_hash: dict[str, list[dict]] = {}
                for t in candidates:
                    h = t.get("qhash")
                    if not h:
                        h = fingerprint(t["path"], t["size"])
                        if h:
                            t["qhash"] = h
                            new_lib.append((t["id"], h))
                    if h:
                        lib_by_hash.setdefault(h, []).append(t)
                for k in keys:
                    rel, _size, mtime = self.files[k]
                    cached = known.get(k)
                    h = cached[2] if cached and cached[0] == size and cached[1] == mtime else None
                    if not h:
                        h = fingerprint(os.path.join(self.folder, rel), size)
                        if h:
                            new_dev.append((k, size, mtime, h))
                    songs = lib_by_hash.get(h) if h else None
                    if songs:
                        # Prefer a song not already on the device (identical files in the library).
                        t = next((x for x in songs if x["id"] not in matches), songs[0])
                        matches.setdefault(t["id"], []).append(rel)
                        moved += 1
            INDEX.set_fingerprints(new_lib)
            INDEX.set_device_fingerprints(self.key, new_dev)
        if flat:
            held = {norm_rel(r) for rels in matches.values() for r in rels}
            others = {layout.name_key(rel) for k, (rel, _s, _m) in self.files.items() if k not in held}
            layout.assign_flat_names(tracks, matches, others)
        # Note the songs found by path or fingerprint, so a later tag change is followed too.
        for t in tracks:
            for rel in matches.get(t["id"], []):
                if norm_rel(rel) not in self.manifest:
                    self.record(t, rel)
        self.matches = matches
        if self.manifest_dirty and os.path.isdir(self.folder):
            self.save_meta_quietly()
        return moved

    def updates(self, tracks: list[dict]) -> list[dict]:
        """Ticked songs on the device whose library file changed after they were copied."""
        return [t for t in tracks if t.get("stale") and t.get("selected") and t["id"] in self.matches]

    # ---- renames (the flat layout, and switching back) ----
    def made_names(self, t: dict) -> set:
        """Names MusicSync itself may have given this song on a device."""
        return {norm_rel(n) for n in itertools.islice(layout.flat_candidates(t), 3)} | {norm_rel(t["folderrel"])}

    def renames(self, tracks: list[dict]) -> list[tuple[dict, str]]:
        """(song, its device path now) for ticked songs on the device that need moving to their
        name. Flat layout: every copy not at its name. Same-folders layout: only copies at a
        flat name MusicSync gave them (after switching back); files you moved stay put."""
        out = []
        for t in tracks:
            copies = self.matches.get(t["id"])
            if not copies or not t.get("selected"):
                continue
            want = norm_rel(t["devrel"])
            if any(norm_rel(c) == want for c in copies):
                continue
            if self.flat:
                out.append((t, copies[0]))
            else:
                flat_names = {norm_rel(n) for n in itertools.islice(layout.flat_candidates(t), 3)}
                src = next((c for c in copies if norm_rel(c) in flat_names), None)
                if src:
                    out.append((t, src))
        return out

    # ---- playlists ----
    def volume_root(self) -> str:
        drive, _ = os.path.splitdrive(self.folder)
        if drive:
            return drive + os.sep
        d = self.folder
        while not os.path.ismount(d) and os.path.dirname(d) != d:
            d = os.path.dirname(d)
        return d

    def playlist_dir(self, settings=None) -> str:
        folder = (settings or self.settings)["playlists"]["folder"]
        if not folder:
            return self.folder
        rel = folder.lstrip("\\").replace("\\", os.sep)
        base = self.volume_root() if folder.startswith("\\") else self.folder
        return os.path.normpath(os.path.join(base, rel))

    def desired_playlists(self, tracks: list[dict], settings=None) -> dict:
        """{path from the device folder: file contents} for the ticked songs."""
        settings = settings or self.settings
        p = settings["playlists"]
        if not p["enabled"]:
            return {}
        songs = [t for t in tracks if t.get("selected") and not t.get("other")]
        pdir = self.playlist_dir(settings)
        out = {}
        for name, items in layout.build_playlists(songs, settings).items():
            paths = [os.path.relpath(os.path.join(self.folder, t["devrel"]), pdir).replace(os.sep, p["sep"])
                     for t in items]
            out[os.path.relpath(os.path.join(pdir, name), self.folder)] = layout.playlist_text(items, paths, settings)
        return out

    def playlists_stale(self, tracks: list[dict]) -> bool:
        want = self.desired_playlists(tracks)
        if set(want) != set(self.made):
            return True
        return any(self.made[k] != layout.content_hash(v) or not os.path.isfile(os.path.join(self.folder, k))
                   for k, v in want.items())

    def write_playlists(self, tracks: list[dict]) -> tuple[int, int, list[str]]:
        """Writes the playlists that changed, deletes ones MusicSync made that aren't wanted
        any more (never anyone else's). Returns (written, deleted, problems)."""
        songs = [t for t in tracks if t.get("onDevice")]          # only what really is there
        want = self.desired_playlists(songs)
        root = os.path.normcase(self.volume_root())
        written = deleted = 0
        problems = []
        for rel, data in want.items():
            path = os.path.join(self.folder, rel)
            h = layout.content_hash(data)
            if self.made.get(rel) == h and os.path.isfile(path):
                continue
            try:
                os.makedirs(os.path.dirname(path), exist_ok=True)
                tmp = path + PARTIAL
                with open(tmp, "wb") as f:
                    f.write(data)
                os.replace(tmp, path)
                self.made[rel] = h
                written += 1
            except OSError as e:
                problems.append(f"Playlist {os.path.basename(path)}: {e.strerror or e}")
        for rel in [r for r in self.made if r not in want]:
            path = os.path.normpath(os.path.join(self.folder, rel))
            if os.path.normcase(path).startswith(root):
                try:
                    if os.path.isfile(path):
                        os.remove(path)
                    deleted += 1
                except OSError as e:
                    problems.append(f"Playlist {os.path.basename(path)}: {e.strerror or e}")
                    continue
            del self.made[rel]
        self.save_meta()
        return written, deleted, problems

    def pending(self, tracks: list[dict]) -> dict:
        return {"renames": len(self.renames(tracks)), "updates": len(self.updates(tracks)),
                "playlists": self.playlists_stale(tracks)}

    def has(self, t: dict) -> bool:
        return t["id"] in self.matches

    def others(self) -> list[dict]:
        """Songs on the device that aren't in the music folders (put there some other way, or
        from a music folder that's no longer listed). Tags are read from the device, once."""
        held = {norm_rel(r) for rels in self.matches.values() for r in rels}
        out = []
        for k, (rel, size, mtime) in sorted(self.files.items()):
            if k in held or os.path.splitext(k)[1].lower() not in EXTENSIONS:
                continue
            path = os.path.join(self.folder, rel)
            cached = self.other_tags.get(k)
            if cached and cached[0] == size and cached[1] == mtime:
                tags = cached[2]
            else:
                tags = read_tags(path, size)
                self.other_tags[k] = (size, mtime, tags)
            if k not in self.other_ids:
                self.other_ids[k] = -(len(self.other_ids) + 1)
            t = {"id": self.other_ids[k], "rel": rel, "size": size, **{f: tags[f] for f in TAG_FIELDS},
                 "path": path, "devrel": rel, "folder": None, "selected": False, "onDevice": True,
                 "deviceRel": rel, "other": True,
                 # converted copies are kept by this, as ids are only stable while MusicSync runs
                 "cachekey": "dev" + hashlib.sha1(os.path.normcase(path).encode()).hexdigest()[:16]}
            out.append(t)
        return out

    def copies(self, t: dict) -> list[str]:
        """Where the song is on the device (paths relative to the device folder)."""
        return self.matches.get(t["id"], [])

    def dest(self, t: dict) -> str:
        return os.path.join(self.folder, t["devrel"])

    def remove_empty_dirs(self, d: str) -> None:
        root = os.path.normcase(self.folder)
        while d and len(d) > len(self.folder) and os.path.normcase(d).startswith(root):
            try:
                if os.listdir(d):
                    return
                os.rmdir(d)
            except OSError:
                return
            d = os.path.dirname(d)

    def to_json(self) -> dict:
        return {"folder": self.folder, "space": disk_space(self.folder), "settings": self.settings}


# ---------------------------------------------------------------------------
# Background jobs (one at a time: a library scan or a sync)
# ---------------------------------------------------------------------------

class Cancelled(Exception):
    pass


class Job:
    def __init__(self, kind: str):
        self.kind = kind
        self.done = 0
        self.total = 0
        self.message = ""
        self.running = True
        self.cancelled = False
        self.errors: list[str] = []
        self.events: list[list] = []   # [track_id, on_device] changes made by a sync
        self.cancel = threading.Event()
        self.started = time.time()

    def to_json(self, since: int = 0) -> dict:
        return {
            "kind": self.kind, "running": self.running, "cancelled": self.cancelled,
            "done": self.done, "total": self.total, "message": self.message,
            "errors": self.errors, "events": self.events[since:], "eventCount": len(self.events),
            "started": self.started,
        }


class State:
    def __init__(self):
        self.lock = threading.RLock()
        self.settings = load_settings()
        # Music folders. Older versions saved a single "library" folder.
        saved = self.settings.get("libraries")
        if not isinstance(saved, list):
            saved = [self.settings["library"]] if self.settings.get("library") else []
        self.libraries: list[str] = [str(f) for f in saved]
        self.shown_key: str | None = None
        self.others_by_id: dict[int, dict] = {}   # device files not in the music folders (see Device.others)
        self.recursive = bool(self.settings.get("recursive", True))
        self.tracks: list[dict] = []
        self.by_id: dict[int, dict] = {}
        self.tracks_version = 0                         # bumps whenever the loaded library changes
        self.device: Device | None = None              # connected device
        self.saved_device: str | None = self.settings.get("device")  # remembered, even when unplugged
        self.job: Job | None = None

    def save(self):
        self.settings["libraries"] = self.libraries
        self.settings.pop("library", None)
        self.settings["recursive"] = self.recursive
        self.settings["device"] = self.saved_device
        save_settings(self.settings)

    def start_job(self, kind: str, target, *args) -> Job:
        with self.lock:
            if self.job and self.job.running:
                raise RuntimeError("Another task is still running.")
            job = Job(kind)
            self.job = job

        def run():
            try:
                target(job, *args)
            except Cancelled:
                job.cancelled = True
                job.message = ("Sync cancelled. Songs already copied stay on the device."
                               if kind == "sync" else "Library scan cancelled.")
            except Exception as e:  # report instead of dying silently
                log.error("%s job failed:\n%s", kind, traceback.format_exc())
                job.errors.append(str(e))
                job.message = f"Stopped: {e}"
            finally:
                job.running = False
                log.info("%s job finished: %s (%d problem(s))", kind, job.message, len(job.errors))
                label = "Library scan" if kind == "scan" else "Sync"
                if job.cancelled:
                    activity(job.message, "warning")
                elif job.errors and job.message.startswith("Stopped"):
                    activity(f"{label} stopped: {job.errors[-1]}", "error")
                elif job.errors:
                    activity(f"{job.message} {len(job.errors)} file(s) had problems; "
                             f"first: {job.errors[0]}", "warning")
                else:
                    activity(job.message if kind == "sync" else f"Library scanned: {job.message}",
                             "success" if kind == "sync" else "info")

        threading.Thread(target=run, daemon=True).start()
        return job


S = State()


def walk_music(folder: str, recursive: bool, job: Job) -> list[tuple[str, int, int]]:
    """(path, size, mtime_ns) for every music file. os.scandir gets size and time from the
    directory listing itself on Windows, so no extra disk access per file."""
    found, stack, last = [], [folder], 0.0
    while stack:
        d = stack.pop()
        try:
            it = os.scandir(d)
        except OSError:
            continue
        with it:
            for e in it:
                if job.cancel.is_set():
                    raise Cancelled()
                try:
                    if e.is_dir(follow_symlinks=False):
                        if recursive and not e.name.startswith(("$", ".")):
                            stack.append(e.path)
                    elif os.path.splitext(e.name)[1].lower() in EXTENSIONS:
                        st = e.stat()
                        found.append((e.path, st.st_size, st.st_mtime_ns))
                except OSError:
                    pass
        if time.monotonic() - last > 0.25:
            job.message = f"Checking the music folder… {len(found):,} files found"
            last = time.monotonic()
    return found


def folder_label(folder: str) -> str:
    return os.path.basename(folder.rstrip("\\/")) or folder


def make_track(folder: str, row: dict) -> dict:
    t = {k: row[k] for k in ("id", "rel", "size", *TAG_FIELDS)}
    t["path"] = os.path.join(folder, row["rel"])
    t["devrel"] = row["rel"]                     # where it goes on the device (see publish_library)
    t["folderrel"] = row["rel"]                  # ...with the "same folders" layout (see Device.match)
    t["folder"] = None
    t["root"] = folder
    t["selected"] = row.get("selected")
    t["onDevice"] = False
    t["deviceRel"] = None
    t["qhash"] = row.get("qhash")
    t["mtime"] = row.get("mtime_ns") or 0         # to notice when the file changed after it was copied
    return t


def apply_device(device) -> int:
    """Copies the device's matches onto the loaded songs. Call with S.lock held.

    A song found away from its usual path that isn't ticked gets ticked, so a file put
    there some other way is never deleted by surprise (the same rule as choosing a
    device). That happens once per song and device, so if you then untick it, it's removed.
    Returns how many were ticked that way."""
    protect = []
    already = INDEX.protected(device.key) if device else set()
    to_rename = {t["id"] for t, _src in device.renames(S.tracks)} if device else set()
    for t in S.tracks:
        copies = device.copies(t) if device else []
        t["onDevice"] = bool(copies)
        away = [c for c in copies if norm_rel(c) != norm_rel(t["devrel"])]
        # Only worth showing when it's somewhere other than the usual path, or there's more than one.
        t["deviceRel"] = copies if (len(copies) > 1 or away) else None
        t["rename"] = t["id"] in to_rename
        t["update"] = bool(t.get("stale") and t["selected"] and copies)
        # Copies at a name MusicSync gives songs (either layout) were put there by MusicSync.
        strays = [c for c in away if norm_rel(c) not in device.made_names(t)] if away else []
        if strays and len(strays) == len(copies) and t["selected"] is False and t["id"] not in already:
            t["selected"] = True
            protect.append((t["id"], True))
    INDEX.set_selected(protect)
    if device:
        INDEX.add_protected(device.key, [i for i, _ in protect])
    if protect:
        activity(f"Ticked {len(protect):,} song(s) found elsewhere on the device that weren't ticked, "
                 "so they aren't removed. Untick them to remove them.", "warning")
    return len(protect)


def resolve_undecided() -> None:
    """Songs never ticked or unticked by you start out matching the device. Call with S.lock held."""
    if not S.device:
        return
    changes = []
    for t in S.tracks:
        if t["selected"] is None:
            t["selected"] = t["onDevice"]
            changes.append((t["id"], t["selected"]))
    INDEX.set_selected(changes)


def publish_library(roots: list[str], recursive: bool, rows_by_root: list) -> None:
    """Makes the songs of all music folders the loaded library, keeping ticks made meanwhile.
    rows_by_root: [(folder, rows), ...] in the order the folders were chosen."""
    with S.lock:
        device = S.device
    tracks = []
    for root, rows in rows_by_root:
        for row in rows:
            t = make_track(root, row)
            if len(roots) > 1:
                t["folder"] = folder_label(root)  # shown in the File column when there are several
            tracks.append(t)
    # On the device, each song keeps its path inside its own music folder. If two folders have a
    # file at the same path, the later folder's songs get that folder's name in front, so neither
    # overwrites the other.
    taken = set()
    for t in tracks:
        k = norm_rel(t["devrel"])
        if k in taken:
            label, n = folder_label(t["root"]), 1
            while True:                          # two folders with the same name: "Name (2)"
                t["devrel"] = os.path.join(label if n == 1 else f"{label} ({n})", t["rel"])
                k = norm_rel(t["devrel"])
                if k not in taken:
                    break
                n += 1
        taken.add(k)
        t["folderrel"] = t["devrel"]
    tracks.sort(key=lambda t: t["rel"].lower())
    moved = device.match(tracks) if device else 0        # may read files: done outside the lock
    with S.lock:
        previous = S.by_id
        for t in tracks:
            if t["id"] in previous:                      # ticks made while this was running
                t["selected"] = previous[t["id"]]["selected"]
        S.recursive, S.tracks = recursive, tracks
        S.shown_key = libraries_key(roots)       # which folders' songs are in the list
        S.by_id = {t["id"]: t for t in tracks}
        apply_device(S.device if S.device is device else None)
        resolve_undecided()
        S.tracks_version += 1
        S.save()
    report_moved(device, moved)


def report_moved(device, moved: int) -> None:
    """Mentions songs found away from their usual path, once (not on every rescan)."""
    if device and device.flat:
        moved = 0                    # flat layout: they're simply renamed at the next sync
    if device and moved and moved != getattr(device, "reported_moved", 0):
        activity(f"Found {moved:,} song(s) elsewhere on {device.folder} (moved or renamed there); "
                 "they count as on the device.")
    if device:
        device.reported_moved = moved


def scan_library(job: Job, roots: list[str], recursive: bool) -> None:
    job.message = "Opening the library index…"
    with S.lock:
        S.libraries = list(roots)            # including any that can't be reached right now
    keys = {root: library_key(root) for root in roots}
    cached = {root: INDEX.load(keys[root]) for root in roots}

    with S.lock:
        device = S.device
    if device:
        job.message = "Checking which songs are on the device…"
        device.scan()

    # Folders that can't be reached (a drive unplugged) are skipped for now; their songs and
    # ticks are kept in the index for when they're back.
    available = [r for r in roots if os.path.isdir(r)]
    for r in roots:
        if r not in available:
            activity(f"{r} can't be reached right now (drive unplugged?). Its songs are hidden until it's back.",
                     "warning")

    # 1. Show the saved library straight away, so it's usable while the folders are checked.
    with S.lock:
        already_shown = S.tracks and S.shown_key == libraries_key(available)
    if any(cached[r] for r in available) and not already_shown:
        publish_library(available, recursive, [(r, cached[r].values()) for r in available])

    # 2. See what's actually in the folders now.
    upserts, gone, total = [], {}, 0
    for root in available:
        found = walk_music(root, recursive, job)
        total += len(found)
        seen = set()
        for path, size, mtime_ns in found:
            rel = os.path.relpath(path, root)
            relkey = norm_rel(rel)
            seen.add(relkey)
            c = cached[root].get(relkey)
            # Versions before 1.3 joined several artists with ", ", which can't be told apart from a
            # name like "Earth, Wind & Fire": read those songs' tags again, once.
            reread = TAGS_VERSION > S.settings.get("tagsVersion", 1) and c and ", " in (c["artist"] or "")
            if not c or c["size"] != size or c["mtime_ns"] != mtime_ns or c["rel"] != rel or reread:
                upserts.append({"path": path, "rel": rel, "relkey": relkey, "size": size, "mtime_ns": mtime_ns,
                                "library": keys[root], "changed": c is not None})
        for k, c in cached[root].items():
            if k not in seen:
                gone[c["id"]] = c

    # 3. Read tags only for new or changed files.
    job.total = len(upserts)
    last = 0.0
    for i, u in enumerate(upserts):
        if job.cancel.is_set():
            raise Cancelled()
        u.update(read_tags(u["path"], u["size"]))
        job.done = i + 1
        if time.monotonic() - last > 0.25 or i + 1 == len(upserts):
            job.message = f"Reading tags of new or changed files… {i + 1:,} of {len(upserts):,}"
            last = time.monotonic()

    # 4. A new file with the same size and tags as one that's gone is the same song moved or
    #    renamed (also between chosen folders): keep its id, so its Sync tick stays.
    def signature(x):
        return (x["size"], (x["title"] or "").lower(), (x["artist"] or "").lower(),
                (x["album"] or "").lower(), round(float(x["duration"] or 0), 1))
    gone_by_sig: dict = {}
    for c in gone.values():
        gone_by_sig.setdefault(signature(c), []).append(c)
    moves = []
    for u in upserts:
        if not u["changed"] and gone_by_sig.get(signature(u)):
            c = gone_by_sig[signature(u)].pop(0)
            moves.append((c["id"], u))
            del gone[c["id"]]
    moved_ids = {id(u) for _, u in moves}
    upserts = [u for u in upserts if id(u) not in moved_ids]
    removed = list(gone)

    # 5. Save the changes and load the updated library.
    with S.lock:
        shown_now = S.shown_key == libraries_key(available)
    if upserts or removed or moves or not shown_now:
        INDEX.update(upserts, removed, moves)
        publish_library(available, recursive, [(r, INDEX.load(keys[r]).values()) for r in available])
    with S.lock:
        S.libraries, S.recursive = list(roots), recursive   # keep unreachable folders in the list
        S.settings["tagsVersion"] = TAGS_VERSION
        S.save()

    new = sum(1 for u in upserts if not u["changed"])
    changed = len(upserts) - new
    parts = [f"{new:,} new" if new else "", f"{changed:,} changed" if changed else "",
             f"{len(moves):,} moved" if moves else "", f"{len(removed):,} removed" if removed else ""]
    detail = ", ".join(p for p in parts if p) or "no changes"
    where = f" in {len(available)} folders" if len(available) > 1 else ""
    job.message = f"{total:,} songs{where} ({detail})."


def run_sync(job: Job, device: Device, to_copy: list, to_remove: list) -> None:
    job.total = len(to_copy) + len(to_remove)

    # Removals first so their space is free for the copies.
    for t in to_remove:
        if job.cancel.is_set():
            raise Cancelled()
        # Remove the song wherever it actually is on the device (it may have been moved there).
        rels = device.copies(t) or [t["devrel"]]
        try:
            for rel in rels:
                dest = os.path.join(device.folder, rel)
                if os.path.exists(dest):
                    os.chmod(dest, stat.S_IWRITE)
                    os.remove(dest)
                device.files.pop(norm_rel(rel), None)
                device.forget(rel)
                device.remove_empty_dirs(os.path.dirname(dest))
            device.matches.pop(t["id"], None)
            t["onDevice"] = False
            t["deviceRel"] = None
            job.events.append([t["id"], False])
            job.message = f"Removed {os.path.basename(rels[0])}"
        except OSError as e:
            job.errors.append(f"Remove {t['rel']}: {e.strerror or e}")
            log.warning("Remove failed for %s: %r", rels, e)
        job.done += 1

    # Songs that need a new name or place on the device: moved, not copied again.
    with S.lock:
        renames = device.renames(list(S.tracks))
    renamed = rename_on_device(job, device, renames)

    # Songs changed in the library since they were copied (new tags, say): copied again, over
    # the old copy (now at its new name).
    with S.lock:
        updates = device.updates(list(S.tracks))
    job.total += len(updates)
    for t in updates + to_copy:
        if job.cancel.is_set():
            raise Cancelled()
        dest = device.dest(t)
        tmp = dest + PARTIAL
        job.message = f"Copying {os.path.basename(dest)}"
        try:
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            # Copy to a temp name first so a half-copied file never looks complete.
            with open(t["path"], "rb") as src, open(tmp, "wb") as out:
                while chunk := src.read(1024 * 1024):
                    if job.cancel.is_set():
                        raise Cancelled()
                    out.write(chunk)
            os.replace(tmp, dest)
            st = os.stat(dest)
            device.files[norm_rel(t["devrel"])] = (t["devrel"], st.st_size, st.st_mtime_ns)
            device.matches[t["id"]] = [t["devrel"]] + [c for c in device.matches.get(t["id"], [])
                                                       if norm_rel(c) != norm_rel(t["devrel"])]
            device.record(t, t["devrel"])
            t["stale"] = False
            INDEX.add_protected(device.key, [t["id"]])   # put there by you: an untick always removes it
            t["onDevice"] = True
            t["deviceRel"] = None
            job.events.append([t["id"], True])
        except Cancelled:
            _try_remove(tmp)
            raise
        except OSError as e:
            _try_remove(tmp)
            job.errors.append(f"Copy {t['rel']}: {e.strerror or e}")
            log.warning("Copy failed for %s: %r", dest, e)
        job.done += 1

    copy_errors = sum(1 for e in job.errors if e.startswith("Copy "))
    copied = len(to_copy) + len(updates) - copy_errors
    removed = len(to_remove) - sum(1 for e in job.errors if e.startswith("Remove "))
    parts = [f"{max(0, copied - len(updates)):,} copied", f"{removed:,} removed"]
    if updates:
        parts.append(f"{len(updates):,} updated")
    if renamed:
        parts.append(f"{renamed:,} renamed")

    # Playlists: rebuilt from what's on the device now.
    if device.settings["playlists"]["enabled"] or device.made:
        job.message = "Updating playlists…"
        with S.lock:
            tracks = list(S.tracks)
        written, deleted, problems = device.write_playlists(tracks)
        job.errors += problems
        if written or deleted:
            parts.append(f"{written:,} playlist(s) updated" + (f", {deleted:,} removed" if deleted else ""))
    if device.manifest_dirty:
        device.save_meta_quietly()
    with S.lock:
        apply_device(device)
    job.message = f"Synced to {device.folder}: {', '.join(parts)}."


def rename_on_device(job: Job, device: Device, renames: list) -> int:
    """Moves songs to their name on the device (same drive, so it's instant). A name still
    held by another song that's moving too is freed first, via a temporary name."""
    if not renames:
        return 0
    job.message = f"Renaming {len(renames):,} song(s) on the device…"
    moving_from = {norm_rel(src) for _t, src in renames}
    later, done = [], 0

    def relocate(t, old_rel, new_rel):
        """Moves one file and keeps the device's list of files and songs up to date."""
        old_abs, new_abs = os.path.join(device.folder, old_rel), os.path.join(device.folder, new_rel)
        os.makedirs(os.path.dirname(new_abs), exist_ok=True)
        os.rename(old_abs, new_abs)                        # never overwrites: fails if the name is taken
        st = os.stat(new_abs)
        device.files.pop(norm_rel(old_rel), None)
        device.files[norm_rel(new_rel)] = (new_rel, st.st_size, st.st_mtime_ns)
        device.matches[t["id"]] = [new_rel if norm_rel(c) == norm_rel(old_rel) else c
                                   for c in device.matches.get(t["id"], [])]
        entry = device.manifest.pop(norm_rel(old_rel), None)
        if entry:
            device.manifest[norm_rel(new_rel)] = {**entry, "rel": new_rel}
            device.manifest_dirty = True
        device.remove_empty_dirs(os.path.dirname(old_abs))

    for t, src in renames:
        if job.cancel.is_set():
            raise Cancelled()
        try:
            if os.path.exists(device.dest(t)) and norm_rel(t["devrel"]) in moving_from:
                # Its new name is another moving song's old name: step aside first.
                tmp_rel = f".msync-rename-{t['id']}{os.path.splitext(src)[1]}"
                relocate(t, src, tmp_rel)
                later.append((t, src, tmp_rel))
            else:
                relocate(t, src, t["devrel"])
                done += 1
                job.events.append([t["id"], True])
        except OSError as e:
            job.errors.append(f"Rename {os.path.basename(src)}: {e.strerror or e}")
            log.warning("Rename failed for %s -> %s: %r", src, t["devrel"], e)
    for t, src, tmp_rel in later:
        try:
            relocate(t, tmp_rel, t["devrel"])
            done += 1
            job.events.append([t["id"], True])
        except OSError as e:
            job.errors.append(f"Rename {os.path.basename(src)}: {e.strerror or e}")
            log.warning("Rename failed for %s -> %s: %r", tmp_rel, t["devrel"], e)
    with S.lock:
        apply_device(device)
    return done


def _try_remove(p: str) -> None:
    try:
        if os.path.exists(p):
            os.remove(p)
    except OSError:
        pass


# ---------------------------------------------------------------------------
# Drives
# ---------------------------------------------------------------------------

def list_drives() -> list[dict]:
    drives = []
    if IS_WIN:
        import ctypes
        k32 = ctypes.windll.kernel32
        system = (os.environ.get("SystemDrive", "C:") + "\\").upper()
        mask = k32.GetLogicalDrives()
        for i in range(26):
            if not mask & (1 << i):
                continue
            root = f"{chr(65 + i)}:\\"
            kind = k32.GetDriveTypeW(root)       # 2 = removable, 3 = fixed
            if kind not in (2, 3) or (kind == 3 and root == system):
                continue
            space = disk_space(root)
            if space is None:                    # card reader with no card, etc.
                continue
            buf = ctypes.create_unicode_buffer(261)
            k32.GetVolumeInformationW(root, buf, 261, None, None, None, None, 0)
            label = buf.value or ("Removable drive" if kind == 2 else "Local disk")
            drives.append({"root": root, "label": label, "removable": kind == 2,
                           "free": space["free"], "musicPath": os.path.join(root, "Music")})
    else:
        user = os.environ.get("USER", "")
        for base in (f"/media/{user}", f"/run/media/{user}", "/Volumes", "/mnt"):
            if not os.path.isdir(base):
                continue
            for name in sorted(os.listdir(base)):
                root = os.path.join(base, name)
                if not os.path.isdir(root) or name == "Macintosh HD":
                    continue
                space = disk_space(root)
                if space:
                    drives.append({"root": root, "label": name, "removable": True,
                                   "free": space["free"], "musicPath": os.path.join(root, "Music")})
    drives.sort(key=lambda d: not d["removable"])
    return drives


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@app.before_request
def guard():
    # Only answer requests addressed to this machine, and require a custom
    # header on changes so other websites can't drive the API.
    host = (request.host or "").rsplit(":", 1)[0].strip("[]")
    if host not in ("127.0.0.1", "localhost"):
        abort(403)
    # Browsers say where a request comes from. Anything a web page elsewhere (another site, or
    # another program's page on localhost) asks for is refused, GETs included: an <audio> or <img>
    # there could otherwise play songs, show covers or start conversions. Missing (MusicSync's own
    # checks, older browsers) or "none" (typed, a bookmark, the tray) is fine.
    if request.headers.get("Sec-Fetch-Site", "same-origin") not in ("same-origin", "none"):
        abort(403)
    if request.method != "GET":
        if request.headers.get("X-MusicSync") != "1":
            abort(403)
        origin = request.headers.get("Origin")
        if origin and origin.rstrip("/") != f"{request.scheme}://{request.host}":
            abort(403)


@app.after_request
def security_headers(resp):
    # The page is never shown inside another site's frame (clickjacking), nothing it serves is
    # read by another site, and responses are taken as the type they say they are.
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("X-Frame-Options", "DENY")
    resp.headers.setdefault("Content-Security-Policy",
                            "frame-ancestors 'none'; object-src 'none'; base-uri 'none'; form-action 'self'")
    resp.headers.setdefault("Cross-Origin-Resource-Policy", "same-origin")
    resp.headers.setdefault("Referrer-Policy", "no-referrer")
    return resp


@app.errorhandler(Exception)
def unexpected_error(e):
    if isinstance(e, HTTPException):
        return e
    log.error("Error handling %s %s:\n%s", request.method, request.path, traceback.format_exc())
    return jsonify({"error": f"Unexpected error: {e}. Details are in the log ({LOG_FILE})."}), 500


@app.get("/api/activity")
def get_activity():
    since = request.args.get("since", default=0, type=int)
    with _activity_lock:
        items = [a for a in _activity if a["seq"] > since]
        latest = _activity_seq
    return jsonify({"items": items, "latest": latest, "now": time.time()})


@app.post("/api/activity")
def post_activity():
    """Lets the page record things only it knows about, such as a song that wouldn't play."""
    body = request.get_json(silent=True) or {}
    level = body.get("level") if body.get("level") in ("info", "success", "warning", "error") else "info"
    message = str(body.get("message", "")).strip()
    if message:
        activity(message, level)
    return jsonify({"ok": True})


# Identifies whose MusicSync this is: on a shared PC, each signed-in user runs their own
# copy (on its own port), with their own settings and library.
OWNER = hashlib.sha256(os.path.normcase(str(DATA_DIR)).encode()).hexdigest()[:16]


@app.get("/api/ping")
def ping():
    return jsonify({"ok": True, "owner": OWNER, "version": VERSION})


def error(msg: str, code: int = 400):
    return jsonify({"error": msg}), code


@app.get("/")
def index():
    return send_from_directory(RES_DIR / "static", "index.html")


@app.get("/api/state")
def get_state():
    with S.lock:
        return jsonify({
            "version": VERSION,
            "libraries": S.libraries,
            "missingLibraries": [f for f in S.libraries if not os.path.isdir(f)],
            "recursive": S.recursive,
            "device": S.device.to_json() if S.device else None,
            "savedDevice": S.saved_device,
            "job": S.job.to_json(len(S.job.events)) if S.job else None,
            "trackCount": len(S.tracks),
            "canConvert": bool(FFMPEG),
            "tracksVersion": S.tracks_version,
            "platform": "windows" if IS_WIN else sys.platform,
        })


@app.get("/api/tracks")
def get_tracks():
    with S.lock:
        return jsonify({"tracks": [public_track(t) for t in S.tracks], "version": S.tracks_version,
                        "devicePending": S.device.pending(S.tracks) if S.device else None})


@app.post("/api/library")
def set_library():
    """Sets the music folders (a list; "folder" is accepted for a single one) and rescans."""
    body = request.get_json(silent=True) or {}
    raw = body.get("folders")
    if raw is None:
        raw = [body.get("folder", "")]
    folders = []
    for f in raw if isinstance(raw, list) else []:
        f = str(f or "").strip()
        if f:
            f = os.path.abspath(os.path.expanduser(f))
            if os.path.normcase(f) not in {os.path.normcase(x) for x in folders}:
                folders.append(f)
    with S.lock:
        known = {os.path.normcase(x) for x in S.libraries}
    for f in folders:
        # Folders already in the list may be on a drive that's unplugged; new ones must exist.
        if os.path.normcase(f) not in known and not os.path.isdir(f):
            return error(f"{f} doesn't exist.")
    for i, a in enumerate(folders):
        for b in folders[i + 1:]:
            if paths_overlap(a, b):
                inner, outer = (a, b) if len(a) > len(b) else (b, a)
                return error(f"{inner} is inside {outer}, which is already in the list, so its songs "
                             "would be listed twice. Remove one of them first.")
    warning = None
    with S.lock:
        if S.device and any(paths_overlap(f, S.device.folder) for f in folders):
            S.device = None
            S.others_by_id = {}
            S.saved_device = None
            warning = "A music folder overlapped the device folder, so the device was cleared. Choose it again."
    try:
        S.start_job("scan", scan_library, folders, bool(body.get("recursive", True)))
    except RuntimeError as e:
        return error(str(e), 409)
    return jsonify({"ok": True, "warning": warning, "folders": folders})


def _device_response():
    with S.lock:
        return jsonify({
            "device": S.device.to_json() if S.device else None,
            "savedDevice": S.saved_device,
            "onDevice": [t["id"] for t in S.tracks if t["onDevice"]],
            "deviceRel": {t["id"]: t["deviceRel"] for t in S.tracks if t["deviceRel"]},
            "selected": [t["id"] for t in S.tracks if t["selected"]],
            "rename": [t["id"] for t in S.tracks if t.get("rename")],
            "update": [t["id"] for t in S.tracks if t.get("update")],
            "pending": S.device.pending(S.tracks) if S.device else None,
        })


@app.get("/api/device/status")
def device_status():
    return _device_response()


def _settings_from(body) -> dict:
    return layout.clean_settings(body.get("settings") if isinstance(body, dict) else None)


@app.post("/api/device/preview")
def device_preview():
    """Examples for the device settings window: a song's name, and a playlist line."""
    body = request.get_json(silent=True) or {}
    settings = _settings_from(body)
    with S.lock:
        device = S.device
        tracks = [dict(t) for t in S.tracks]            # copies: names are worked out for a preview
    if not device:
        return error("Choose a device first.")
    sample = next((t for t in tracks if t.get("selected") and t.get("genre")), None) or \
        next((t for t in tracks if t.get("selected")), None) or (tracks[0] if tracks else None)
    if settings["layout"] == "flat":
        layout.assign_flat_names(tracks, {}, set())
    else:
        for t in tracks:
            t["devrel"] = t["folderrel"]
    out = {"folder": device.folder, "song": None, "playlist": None, "line": None, "count": 0}
    if sample:
        sample = next(t for t in tracks if t["id"] == sample["id"])
        out["song"] = os.path.join(device.folder, sample["devrel"])
    if settings["playlists"]["enabled"]:
        want = device.desired_playlists(tracks, settings)
        out["count"] = len(want)
        pick = None
        if sample:
            for rel, data in want.items():
                if os.path.basename(sample["devrel"]).encode("utf-8") in data:
                    pick = rel
                    break
        pick = pick or next(iter(want), None)
        if pick:
            text = want[pick].decode("utf-8-sig").splitlines()
            out["playlist"] = os.path.normpath(os.path.join(device.folder, pick))
            out["line"] = next((ln for ln in text[1:] if not ln.startswith("#")), None)
            if sample:
                name = os.path.basename(sample["devrel"])
                out["line"] = next((ln for ln in text if ln.endswith(name.replace(os.sep, settings["playlists"]["sep"]))), out["line"])
    return jsonify(out)


@app.post("/api/device/settings")
def device_settings():
    """Saves this device's layout and playlist settings (on the device), and works out
    what that changes. Nothing moves until the next sync."""
    body = request.get_json(silent=True) or {}
    settings = _settings_from(body)
    with S.lock:
        if S.job and S.job.running:
            return error("Wait for the current task to finish.", 409)
        device, tracks = S.device, list(S.tracks)
    if not device:
        return error("Choose a device first.")
    before = device.settings
    device.settings = settings
    try:
        device.save_meta()
    except OSError as e:
        device.settings = before
        return error(f"Couldn't save the settings on the device: {e.strerror or e}")
    moved = device.match(tracks)
    with S.lock:
        if S.device is device:
            apply_device(device)
    if before["layout"] != settings["layout"]:
        activity(f"{device.folder}: songs will be " + ("named Artist - Title in one folder"
                 if settings["layout"] == "flat" else "kept in the same folders as your library")
                 + " from the next sync.")
    report_moved(device, moved)
    return _device_response()


@app.post("/api/device")
def set_device():
    body = request.get_json(silent=True) or {}
    folder = str(body.get("folder", "")).strip()
    if not folder:
        return error("Choose a folder.")
    folder = os.path.abspath(os.path.expanduser(folder))
    with S.lock:
        if S.job and S.job.running:
            return error("Wait for the current task to finish.", 409)
        if any(paths_overlap(folder, lib) for lib in S.libraries):
            return error("The device folder can't be the same as (or inside) one of your music folders, "
                         "otherwise unchecking a song would delete your original file.")
        if not device_available(folder):
            return error("That drive isn't connected.")
        tracks = list(S.tracks)
    dev = Device(folder)
    dev.scan()
    moved = dev.match(tracks)                            # may read files: done outside the lock
    with S.lock:
        S.device = dev
        S.others_by_id = {}
        S.saved_device = dev.folder
        apply_device(dev)
        # Songs already on the chosen device get ticked, so nothing there is proposed for deletion.
        changes = []
        for t in S.tracks:
            if t["onDevice"] and not t["selected"]:
                t["selected"] = True
                changes.append((t["id"], True))
        INDEX.set_selected(changes)
        resolve_undecided()
        S.save()
        on = sum(1 for t in S.tracks if t["onDevice"])
        activity(f"Device set to {dev.folder}. {on:,} of your songs are already on it.")
    report_moved(dev, moved)
    return _device_response()


@app.post("/api/device/refresh")
def refresh_device():
    """Re-reads the device. Also disconnects an unplugged device, and reconnects the
    remembered device once its drive is plugged back in."""
    with S.lock:
        if S.job and S.job.running:
            return error("Wait for the current task to finish.", 409)
        if S.device and not device_available(S.device.folder):
            activity(f"{S.device.folder} was disconnected. Your ticks are kept for when it's back.", "warning")
            S.device = None
            S.others_by_id = {}
        elif (not S.device and S.saved_device and device_available(S.saved_device)
              and not any(paths_overlap(S.saved_device, lib) for lib in S.libraries)):
            activity(f"{S.saved_device} reconnected.", "success")
            S.device = Device(S.saved_device)
            S.others_by_id = {}
        device, tracks = S.device, list(S.tracks)
    moved = 0
    if device:
        device.scan()
        moved = device.match(tracks)                     # may read files: done outside the lock
    with S.lock:
        if S.device is device:
            apply_device(device)
            resolve_undecided()
    report_moved(device, moved)
    return _device_response()


@app.delete("/api/device")
def clear_device():
    with S.lock:
        S.device = None
        S.others_by_id = {}
        S.saved_device = None
        for t in S.tracks:
            t["onDevice"] = False
        S.save()
    return _device_response()


@app.get("/api/drives")
def drives():
    with S.lock:
        current = S.device.folder if S.device else None
        saved = S.saved_device
    return jsonify({
        "drives": list_drives(),
        # lets the page notice a device being unplugged or plugged back in
        "deviceAvailable": device_available(current) if current else None,
        "savedAvailable": device_available(saved) if saved else None,
    })


# ---------------------------------------------------------------------------
# Where you left off: the page saves the playing song, position and queue every
# few seconds, so it can pick up there next time, even after a crash.
# ---------------------------------------------------------------------------

def _playback_file() -> Path:
    return _settings_file().parent / "playback.json"


@app.get("/api/playback")
def get_playback():
    try:
        data = json.loads(_playback_file().read_text(encoding="utf-8"))
    except Exception:
        return jsonify(None)
    with S.lock:
        libs = list(S.libraries)
    if not libs or data.get("library") != libraries_key(libs):
        return jsonify(None)          # saved for different music folders
    return jsonify(data)


@app.post("/api/playback")
def save_playback():
    body = request.get_json(silent=True)
    f = _playback_file()
    if body and body.get("track") and body.get("playing"):
        UPDATES.last_playback = time.time()      # automatic updates wait until you're not listening
    if not body or not body.get("track"):
        _try_remove(str(f))           # nothing to resume (stopped, or the list finished)
        return jsonify({"ok": True})
    with S.lock:
        libs = list(S.libraries)
    ids = lambda v: [int(i) for i in v if isinstance(i, int)][:50000] if isinstance(v, list) else []
    data = {
        "library": libraries_key(libs) if libs else None,
        "track": int(body["track"]),
        "position": max(0.0, float(body.get("position") or 0)),
        "order": ids(body.get("order")),
        "source": ids(body.get("source")),
        "index": int(body.get("index") or 0),
        "shuffle": bool(body.get("shuffle")),
        "repeat": "on" if body.get("repeat") == "on" else "off",
        "saved": time.time(),
    }
    try:
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(".tmp")
        tmp.write_text(json.dumps(data), encoding="utf-8")
        os.replace(tmp, f)            # never leaves a half-written file, even if the app is killed
    except OSError as e:
        return error(f"Couldn't save the playback position: {e}", 500)
    return jsonify({"ok": True})


@app.post("/api/selection")
def set_selection():
    """Saves ticks/unticks so they survive restarts."""
    body = request.get_json(silent=True) or {}
    value = bool(body.get("selected"))
    with S.lock:
        changes = []
        for i in body.get("ids", []):
            t = S.by_id.get(i)
            if t is not None and t["selected"] != value:
                t["selected"] = value
                changes.append((i, value))
    INDEX.set_selected(changes)
    return jsonify({"ok": True, "changed": len(changes)})


@app.post("/api/sync")
def sync():
    body = request.get_json(silent=True) or {}
    with S.lock:
        device = S.device
        if not device:
            return error("Choose a device first.")
        by_id = S.by_id
        to_copy = [by_id[i] for i in body.get("copy", []) if i in by_id and not by_id[i]["onDevice"]]
        to_remove = [by_id[i] for i in body.get("remove", []) if i in by_id and by_id[i]["onDevice"]]
    with S.lock:
        pending = device.pending(S.tracks)
    if not to_copy and not to_remove and not pending["renames"] and not pending["playlists"]:
        return error("Nothing to sync.")

    needed = sum(t["size"] for t in to_copy) - sum(t["size"] for t in to_remove)
    space = disk_space(device.folder)
    if space and needed > space["free"]:
        return error(f"Not enough space on the device. It needs {needed / 1e9:.2f} GB more but has "
                     f"{space['free'] / 1e9:.2f} GB free. Uncheck some songs and try again.")
    log.info("Sync requested: %d to copy, %d to remove, device %s", len(to_copy), len(to_remove), device.folder)
    try:
        S.start_job("sync", run_sync, device, to_copy, to_remove)
    except RuntimeError as e:
        return error(str(e), 409)
    return jsonify({"ok": True})


@app.get("/api/job")
def job_status():
    since = request.args.get("since", default=0, type=int)
    with S.lock:
        if not S.job:
            return jsonify(None)
        data = S.job.to_json(since)
        data["tracksVersion"] = S.tracks_version
        return jsonify(data)


@app.post("/api/job/cancel")
def cancel_job():
    with S.lock:
        if S.job:
            S.job.cancel.set()
    return jsonify({"ok": True})


def find_song(track_id):
    """A song in the list, or (negative ids) a device file that isn't in the music folders."""
    with S.lock:
        if not isinstance(track_id, int):
            return None
        if track_id >= 0:
            return S.by_id.get(track_id)
        return S.others_by_id.get(track_id)


@app.get("/api/device/others")
def device_others():
    """Music files on the device that aren't songs in the music folders, with their tags."""
    with S.lock:
        device = S.device
    if not device:
        return jsonify({"tracks": []})
    others = device.others()                    # may read tags from the device: outside the lock
    with S.lock:
        if S.device is device:
            S.others_by_id = {t["id"]: t for t in others}
    return jsonify({"tracks": [public_track(t) for t in others]})


@app.get("/api/audio/<int(signed=True):track_id>")
def audio(track_id: int):
    t = find_song(track_id)
    if not t or not os.path.isfile(t["path"]):
        abort(404)
    ext = os.path.splitext(t["path"])[1].lower()
    # conditional=True enables range requests, which the browser needs for seeking
    return send_file(t["path"], mimetype=AUDIO_TYPES.get(ext) or mimetypes.guess_type(t["path"])[0],
                     conditional=True)


@app.post("/api/convert/<int(signed=True):track_id>")
def convert(track_id: int):
    """Prepares a browser-friendly copy of a song. Can take a few seconds."""
    t = find_song(track_id)
    if not t:
        return error("Unknown song.", 404)
    try:
        out = converted_file(t)
    except ConvertError as e:
        return error(str(e), 422)
    return jsonify({"ok": True, "format": out.suffix[1:].upper()})


@app.get("/api/art/<int(signed=True):track_id>")
def art(track_id: int):
    size = request.args.get("size", "small")
    if size not in ART_SIZES:
        size = "small"
    t = find_song(track_id)
    if not t:
        abort(404)
    path = album_art(t, size)
    if not path:
        abort(404)
    resp = send_file(path, mimetype="image/jpeg" if _PILImage else None, conditional=True)
    resp.headers["Cache-Control"] = "private, max-age=86400"   # the browser keeps art for a day
    return resp


@app.get("/api/converted/<int(signed=True):track_id>")
def converted_audio(track_id: int):
    t = find_song(track_id)
    if not t:
        abort(404)
    try:
        out = converted_file(t)      # instant when already converted
    except ConvertError:
        abort(404)
    mime = "audio/flac" if out.suffix == ".flac" else "audio/mpeg"
    return send_file(out, mimetype=mime, conditional=True)


@app.get("/api/check/<int(signed=True):track_id>")
def check_file(track_id: int):
    """Called by the page when a song won't play, to work out why."""
    t = find_song(track_id)
    if not t:
        return jsonify({"known": False})
    path = t["path"]
    ext = os.path.splitext(path)[1].lower()
    result = {"known": True, "exists": os.path.isfile(path), "readable": False, "size": 0,
              "parses": False, "ext": ext, "mime": AUDIO_TYPES.get(ext, ""), "error": ""}
    if not result["exists"]:
        return jsonify(result)
    try:
        result["size"] = os.path.getsize(path)
        with open(path, "rb") as f:
            f.read(4096)
        result["readable"] = True
    except OSError as e:
        result["error"] = e.strerror or str(e)
        return jsonify(result)
    try:
        f = mutagen.File(path)
        result["parses"] = bool(f is not None and getattr(f.info, "length", 0))
    except Exception as e:
        result["error"] = str(e)
    return jsonify(result)


@app.post("/api/reveal")
def reveal():
    body = request.get_json(silent=True) or {}
    t = find_song(body.get("id"))
    if not t:
        return error("Unknown song.")
    try:
        if IS_WIN:
            subprocess.Popen(["explorer.exe", "/select,", t["path"]])
        elif sys.platform == "darwin":
            subprocess.Popen(["open", "-R", t["path"]])
        else:
            subprocess.Popen(["xdg-open", os.path.dirname(t["path"])])
    except OSError as e:
        return error(str(e))
    return jsonify({"ok": True})


@app.get("/api/browse")
def browse():
    """Lists sub-folders so the page can offer a folder picker."""
    path = request.args.get("path", "").strip()
    if not path:
        if IS_WIN:
            roots = [f"{c}:\\" for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ" if os.path.exists(f"{c}:\\")]
            return jsonify({"path": "", "parent": None, "dirs": [{"name": r, "path": r} for r in roots]})
        path = str(Path.home())
    path = os.path.abspath(os.path.expanduser(path))
    if not os.path.isdir(path):
        return error("That folder doesn't exist.", 404)
    dirs = []
    try:
        with os.scandir(path) as it:
            for e in it:
                try:
                    if e.is_dir() and not e.name.startswith((".", "$")):
                        dirs.append({"name": e.name, "path": e.path})
                except OSError:
                    pass
    except PermissionError:
        return error("Windows didn't allow access to that folder.", 403)
    dirs.sort(key=lambda d: d["name"].lower())
    parent = os.path.dirname(path)
    if parent == path:
        parent = "" if IS_WIN else None
    return jsonify({"path": path, "parent": parent, "dirs": dirs})


# ---------------------------------------------------------------------------
# Startup
# ---------------------------------------------------------------------------

def restore_last_session():
    activity("MusicSync started.")
    if not FFMPEG:
        activity("FFmpeg wasn't found, so WMA, AIFF and similar formats won't play. "
                 "The log says why (tray icon > Show log file).", "warning")
    dev = S.saved_device
    if dev and device_available(dev):
        S.device = Device(dev)
        S.others_by_id = {}
    elif dev:
        activity(f"{dev} isn't connected. Plug the drive in and it reconnects automatically.", "warning")
    if S.libraries:
        S.start_job("scan", scan_library, list(S.libraries), S.recursive)


def show_message(text: str, ask: bool = False) -> bool:
    """A message box (tray mode has no console to print to): Windows' own, or on Linux zenity or
    kdialog, which the usual desktops have. With ask=True, shows Yes/No and returns True for Yes."""
    log.info("Message: %s", text)
    if IS_WIN:
        try:
            import ctypes
            MB_YESNO, MB_ICONWARNING, MB_ICONINFO, MB_TOPMOST = 0x4, 0x30, 0x40, 0x40000
            flags = (MB_YESNO | MB_ICONWARNING if ask else MB_ICONINFO) | MB_TOPMOST
            return ctypes.windll.user32.MessageBoxW(None, text, "MusicSync", flags) == 6  # IDYES
        except Exception:
            pass
    elif os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"):
        try:
            if shutil.which("zenity"):
                cmd = ["zenity", "--question" if ask else "--info", "--title=MusicSync", "--no-markup",
                       "--width=440", f"--text={text}"]
            elif shutil.which("kdialog"):
                cmd = ["kdialog", "--title", "MusicSync", "--yesno" if ask else "--msgbox", text]
            else:
                cmd = None
            if cmd:
                return subprocess.run(cmd, timeout=3600).returncode == 0
        except Exception:
            pass
    print(text)
    return True


# ---------------------------------------------------------------------------
# Updates: MusicSync checks the GitHub repo it was built from for a newer release.
# The installed version can download that release's installer and run it quietly;
# Windows asks for permission (it updates Program Files), then MusicSync restarts.
# Running from source, it only says that a newer version is out, with a link.
# ---------------------------------------------------------------------------
UPDATE_INTERVAL = 24 * 3600            # automatic checks: once a day
GITHUB_API = os.environ.get("MUSICSYNC_GITHUB_API", "https://api.github.com")   # changeable for testing
INSTALLER_NAME = re.compile(r"^MusicSync-Setup-[0-9.]+\.exe$", re.I)
DEB_NAME = re.compile(r"^musicsync_[0-9.]+_amd64\.deb$")
DEB_HELPER = "/opt/musicsync/update-helper"     # root-owned, from the .deb; run through pkexec
_stop_hooks: list = []                  # how to quit this run (set by main / run_tray)


def git_remote_repo(folder: Path):
    """owner/name of the GitHub repo that a source folder was cloned from, if any."""
    try:
        text = (folder / ".git" / "config").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    m = re.search(r'\[remote "origin"\][^\[]*?url\s*=\s*\S*github\.com[:/]([\w.-]+/[\w.-]+?)(?:\.git)?\s*$', text, re.M)
    return m.group(1) if m else None


def update_repo():
    """The repo to check: MUSICSYNC_UPDATE_REPO, else the one the build came from
    (build_info.json, written by packaging/prepare.py), else the source folder's git remote."""
    if os.environ.get("MUSICSYNC_UPDATE_REPO"):
        return os.environ["MUSICSYNC_UPDATE_REPO"].strip() or None
    return BUILD_INFO.get("repo") or git_remote_repo(APP_DIR)


def version_tuple(v: str):
    m = re.match(r"^v?(\d+)\.(\d+)\.(\d+)$", (v or "").strip())
    return tuple(int(x) for x in m.groups()) if m else None


def can_install_updates() -> bool:
    """The installed version updates itself: on Windows by running the new installer, on Linux by
    installing the new .deb (after asking for an administrator's password, as apt does)."""
    if IS_WIN:
        return FROZEN
    return DEB and os.path.isfile(DEB_HELPER) and bool(shutil.which("pkexec"))


def update_asset_name():
    return DEB_NAME if DEB else INSTALLER_NAME


def update_file_name(version: str) -> str:
    return f"musicsync_{version}_amd64.deb" if DEB else f"MusicSync-Setup-{version}.exe"


class Updates:
    def __init__(self):
        self.lock = threading.Lock()
        self.repo = update_repo()
        self.available = None           # {version, notes, url, asset, size, sha256}
        self.error = ""
        self.state = "idle"             # idle | checking | downloading | installing
        self.progress = 0.0
        self.installer: Path | None = None
        self.last_playback = 0.0        # when the page last said music was playing

    @property
    def auto_check(self) -> bool:
        return S.settings.get("updateCheck", True) is not False

    @property
    def auto_install(self) -> bool:
        return bool(S.settings.get("updateInstall", False))

    def summary(self) -> str:
        """What the update check found, in one place, so the About & updates window, the tray
        icon's notice and the activity list all say the same thing."""
        with self.lock:
            state, avail, error, progress = self.state, self.available, self.error, self.progress
        last = S.settings.get("updateLastCheck")
        when = ""
        if last:
            d = time.localtime(last)
            hour = d.tm_hour % 12 or 12
            when = f" Last checked {time.strftime('%b', d)} {d.tm_mday}, {hour}:{d.tm_min:02d} {'PM' if d.tm_hour >= 12 else 'AM'}."
        if not self.repo:
            return "This copy doesn't know which GitHub repo it came from, so it can't check for updates."
        if state == "checking":
            return "Checking for updates…"
        if state == "downloading" and avail:
            return f"Downloading MusicSync {avail['version']}… {round(progress * 100)}%"
        if state == "installing" and avail:
            return (f"Installing MusicSync {avail['version']}. Windows will ask for permission, "
                    "then MusicSync restarts.")
        if avail:
            return f"MusicSync {avail['version']} is available. You have {VERSION}."
        if error:
            return error + when
        if last:
            return f"You have the latest version ({VERSION}).{when}"
        return f"Not checked yet. You have {VERSION}."

    def source(self) -> str:
        return f"Updates come from github.com/{self.repo}" if self.repo else ""

    def to_json(self) -> dict:
        summary, source = self.summary(), self.source()
        with self.lock:
            return {
                "summary": summary, "source": source,
                "current": VERSION, "repo": self.repo, "canInstall": can_install_updates(),
                "autoCheck": self.auto_check, "autoInstall": self.auto_install,
                "lastCheck": S.settings.get("updateLastCheck"),
                "available": {k: self.available[k] for k in ("version", "notes", "url")} if self.available else None,
                "error": self.error, "state": self.state, "progress": self.progress,
            }

    def _get(self, url: str, timeout: float = 20):
        req = urllib.request.Request(url, headers={"User-Agent": f"MusicSync/{VERSION}",
                                                   "Accept": "application/vnd.github+json"})
        return urllib.request.urlopen(req, timeout=timeout)

    def check(self, quiet: bool = False) -> None:
        """Asks GitHub for the latest release. quiet: only say something when there's news."""
        with self.lock:
            if self.state != "idle":
                return
            if not self.repo:
                self.error = "This copy doesn't know which GitHub repo it came from, so it can't check."
                return
            self.state, self.error = "checking", ""
        try:
            with self._get(f"{GITHUB_API}/repos/{self.repo}/releases/latest") as r:
                rel = json.loads(r.read().decode("utf-8"))
            latest = version_tuple(rel.get("tag_name", ""))
            found = None
            if latest and latest > version_tuple(VERSION):
                pattern = update_asset_name()
                asset = next((a for a in rel.get("assets", []) if pattern.match(a.get("name", ""))), None)
                digest = (asset or {}).get("digest") or ""
                found = {
                    "version": ".".join(map(str, latest)),
                    "notes": (rel.get("body") or "").strip()[:20000],
                    "url": rel.get("html_url") or f"https://github.com/{self.repo}/releases/latest",
                    "asset": asset.get("browser_download_url") if asset else None,
                    "size": asset.get("size") if asset else None,
                    "sha256": digest[7:].lower() if digest.startswith("sha256:") else None,
                }
            with self.lock:
                news = found and (not self.available or self.available["version"] != found["version"])
                self.available = found
            S.settings["updateLastCheck"] = time.time()
            save_settings(S.settings)
            if news:
                activity(f"MusicSync {found['version']} is available. You have {VERSION}. "
                         "Click the version number at the bottom right to see what's new.", "success")
                if quiet:                      # a manual check from the tray says so itself
                    tray_notify(f"MusicSync {found['version']} is available. You have {VERSION}.\n{self.source()}")
            elif not quiet:
                activity(f"You have the latest version ({VERSION}).")
            log.info("Update check: latest release %s, this is %s", rel.get("tag_name"), VERSION)
        except urllib.error.HTTPError as e:
            msg = ("No releases found in the repo yet." if e.code == 404 else
                   "GitHub is limiting checks from this network right now; try again later." if e.code in (403, 429)
                   else f"GitHub answered with an error ({e.code}).")
            with self.lock:
                self.error = msg
            if not quiet:
                activity("Couldn't check for updates: " + msg, "warning")
        except Exception as e:
            with self.lock:
                self.error = f"Couldn't reach GitHub ({getattr(e, 'reason', e)})."
            log.info("Update check failed: %s", e)
            if not quiet:
                activity("Couldn't check for updates: " + self.error, "warning")
        finally:
            with self.lock:
                self.state = "idle"

    def download(self) -> Path:
        """Downloads the available release's installer (once) and checks it arrived intact."""
        info = self.available
        if not info or not info.get("asset"):
            raise RuntimeError("That release has no installer attached. Download it from the release page instead.")
        # Only an installer that GitHub vouches for is run: fetched over HTTPS (unless a test
        # server stands in for GitHub) and matching the SHA-256 that GitHub lists for it.
        if not info.get("sha256"):
            raise RuntimeError("That release lists no checksum for its installer, so MusicSync won't "
                               "install it by itself. Download it from the release page instead.")
        if not info["asset"].lower().startswith("https://") and GITHUB_API == "https://api.github.com":
            raise RuntimeError("That release's installer isn't on a secure (HTTPS) link, so it wasn't used.")
        folder = LOCAL_DIR / "updates"
        folder.mkdir(parents=True, exist_ok=True)
        out = folder / update_file_name(info["version"])
        if out.is_file() and info.get("size") == out.stat().st_size and self._hash_ok(out, info):
            return out
        tmp = out.with_suffix(".part")
        with self.lock:
            self.state, self.progress = "downloading", 0.0
        try:
            with self._get(info["asset"], timeout=60) as r, open(tmp, "wb") as f:
                total = int(r.headers.get("Content-Length") or info.get("size") or 0)
                done = 0
                while chunk := r.read(1 << 16):
                    f.write(chunk)
                    done += len(chunk)
                    if total:
                        self.progress = min(1.0, done / total)
            if info.get("size") and tmp.stat().st_size != info["size"]:
                raise RuntimeError("The download was incomplete.")
            if not self._hash_ok(tmp, info):
                raise RuntimeError("The download didn't match the release's checksum, so it wasn't used.")
            os.replace(tmp, out)
            return out
        finally:
            _try_remove(str(tmp))
            with self.lock:
                if self.state == "downloading":
                    self.state = "idle"

    @staticmethod
    def _hash_ok(path: Path, info: dict) -> bool:
        if not info.get("sha256"):
            return False                      # nothing to check it against: never trusted
        h = hashlib.sha256()
        with open(path, "rb") as f:
            while chunk := f.read(1 << 20):
                h.update(chunk)
        return h.hexdigest() == info["sha256"]

    def install(self, reason: str = "") -> None:
        """Downloads and runs the installer, then quits so it can replace the program files.
        A small script waits for MusicSync to close, runs the installer quietly (Windows asks
        for permission), and starts MusicSync again, whether or not the update went in."""
        if not can_install_updates():
            raise RuntimeError("Only the installed version can update itself. Download the new version "
                               "from the release page.")
        with self.lock:
            if self.state != "idle":
                raise RuntimeError("An update is already in progress.")
        path = self.download()
        version = self.available["version"]
        with self.lock:
            self.state = "installing"
        if DEB:
            self._install_deb(path, version, self.available["sha256"], reason)
            return
        log_file = path.parent / "install.log"
        script = path.parent / "install-update.cmd"
        script.write_text(
            "@echo off\r\n"
            "rem Written by MusicSync to install an update. Safe to delete.\r\n"
            "ping -n 4 127.0.0.1 >nul\r\n"
            f'start "" /wait "{path}" /SILENT /SP- /SUPPRESSMSGBOXES /NORESTART /CLOSEAPPLICATIONS /LOG="{log_file}"\r\n'
            f'start "" "{sys.executable}" --no-browser\r\n', encoding="utf-8")
        S.settings["updatePending"] = version
        save_settings(S.settings)
        activity(f"Installing MusicSync {version}{reason}. Windows will ask for permission; "
                 "MusicSync restarts when it's done.", "info")
        log.info("Starting update to %s with %s", version, path)
        subprocess.Popen(["cmd.exe", "/c", str(script)], cwd=str(path.parent),
                         creationflags=NO_WINDOW | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
                         close_fds=True)
        threading.Timer(1.0, quit_now).start()   # let the page get its answer first

    def _install_deb(self, path: Path, version: str, sha256: str, reason: str) -> None:
        """Installs the new .deb, then restarts. The root-owned helper copies the file somewhere
        only root can write, checks its SHA-256 again and installs it with apt-get."""
        S.settings["updatePending"] = version
        save_settings(S.settings)
        activity(f"Installing MusicSync {version}{reason}. Enter your password when asked; "
                 "MusicSync restarts when it's done.", "info")
        log.info("Starting update to %s with %s", version, path)

        def run():
            try:
                r = subprocess.run(["pkexec", DEB_HELPER, str(path), sha256],
                                   capture_output=True, text=True, timeout=1800)
                code, out = r.returncode, (r.stdout + r.stderr).strip()
            except Exception as e:
                code, out = -1, str(e)
            if code == 0:
                log.info("Update to %s installed; restarting.", version)
                subprocess.Popen(["sh", "-c", f'sleep 2; exec "{LINUX_LAUNCHER}" --no-browser'],
                                 start_new_session=True, close_fds=True,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                quit_now()
                return
            S.settings.pop("updatePending", None)
            save_settings(S.settings)
            if code in (126, 127):          # pkexec: the password prompt was dismissed or failed
                msg = "The update wasn't installed: the password prompt was cancelled."
            else:
                last = out.splitlines()[-1] if out else f"exit code {code}"
                msg = f"The update to {version} didn't install ({last})."
            log.warning("%s\n%s", msg, out)
            with self.lock:
                self.state, self.error = "idle", msg
            activity(msg, "warning")

        threading.Thread(target=run, daemon=True, name="update-install").start()

    def after_start(self) -> None:
        """Reports how an update started by the previous run went, and tidies up."""
        pending = S.settings.pop("updatePending", None)
        if pending:
            save_settings(S.settings)
            if version_tuple(VERSION) >= (version_tuple(pending) or (0,)):
                activity(f"Updated to MusicSync {VERSION}. See what's new: click the version number "
                         "at the bottom right.", "success")
            else:
                if DEB:
                    activity(f"The update to {pending} didn't install, so this is still {VERSION}. "
                             f"Details are in the log ({LOG_FILE}).", "warning")
                else:
                    log_file = LOCAL_DIR / "updates" / "install.log"
                    activity(f"The update to {pending} didn't install, so this is still {VERSION}. If someone else "
                             "on this PC has MusicSync open, it can only be updated once they quit it. "
                             f"Setup's log: {log_file}", "warning")
        folder = LOCAL_DIR / "updates"
        if folder.is_dir():
            for f in [*folder.glob("MusicSync-Setup-*.exe"), *folder.glob("musicsync_*_amd64.deb")]:
                v = version_tuple(re.split(r"[-_]", f.stem)[-2 if f.suffix == ".deb" else -1])
                if v and v <= version_tuple(VERSION):
                    _try_remove(str(f))

    def idle(self) -> bool:
        with S.lock:
            busy = bool(S.job and S.job.running)
        return not busy and time.time() - self.last_playback > 120

    def loop(self) -> None:
        """Automatic checks (once a day), and automatic installs when nothing's going on."""
        time.sleep(15)
        while True:
            try:
                last = S.settings.get("updateLastCheck") or 0
                if self.auto_check and time.time() - last > UPDATE_INTERVAL:
                    self.check(quiet=True)
                if (self.auto_install and self.available and self.available.get("asset")
                        and can_install_updates() and self.state == "idle" and self.idle()):
                    self.install(" automatically")
                    return
            except Exception:
                log.warning("Update loop: %s", traceback.format_exc())
            time.sleep(300)


UPDATES = Updates()


QUITTING = threading.Event()             # set once MusicSync has been asked to quit


def quit_now() -> None:
    QUITTING.set()
    for hook in _stop_hooks:
        try:
            hook()
        except Exception:
            pass


_tray_icon = None


def tray_notify(text: str) -> None:
    try:
        if _tray_icon is not None:
            _tray_icon.notify(text, "MusicSync")
    except Exception:
        pass


@app.get("/api/update")
def update_status():
    return jsonify(UPDATES.to_json())


@app.post("/api/update/check")
def update_check():
    UPDATES.check()
    return jsonify(UPDATES.to_json())


@app.post("/api/update/settings")
def update_settings():
    body = request.get_json(silent=True) or {}
    if "autoCheck" in body:
        S.settings["updateCheck"] = bool(body["autoCheck"])
    if "autoInstall" in body:
        S.settings["updateInstall"] = bool(body["autoInstall"])
    save_settings(S.settings)
    return jsonify(UPDATES.to_json())


@app.post("/api/update/install")
def update_install():
    if not UPDATES.available:
        return error("There's no update to install.")
    with S.lock:
        if S.job and S.job.running:
            return error("Wait for the current task to finish, then install the update.", 409)

    def run():
        try:
            UPDATES.install()
        except Exception as e:
            with UPDATES.lock:
                UPDATES.state, UPDATES.error = "idle", str(e)
            activity(f"Couldn't install the update: {e}", "error")
    threading.Thread(target=run, daemon=True).start()
    return jsonify({"ok": True})


def running_copy(url: str):
    """Who's answering at url: "mine" (this user's MusicSync), "other" (someone else's, or
    another program), or None (nothing)."""
    try:
        with urllib.request.urlopen(url + "api/ping", timeout=1.5) as r:
            info = json.loads(r.read().decode("utf-8") or "{}")
    except Exception:
        return None
    if not isinstance(info, dict) or not info.get("ok"):
        return "other"
    return "mine" if info.get("owner", OWNER) == OWNER else "other"   # older versions: no owner


def candidate_ports():
    """The port this user had last time first (so the browser keeps its preferences), then
    the usual one and the next few. Each signed-in user's copy needs a port of its own."""
    ports = []
    if "MUSICSYNC_PORT" not in os.environ:
        last = load_settings().get("port")
        if isinstance(last, int) and 1024 < last < 65536:
            ports.append(last)
    ports += [p for p in range(PORT, PORT + 10) if p not in ports]
    return ports


def hold_instance_mutex() -> None:
    """Named mutex the installer checks, so it can ask to close MusicSync before updating it.
    "Global\\" covers copies other signed-in users are running."""
    if not IS_WIN:
        return
    try:
        import ctypes
        k32 = ctypes.windll.kernel32
        k32.CreateMutexW.restype = ctypes.c_void_p
        globals()["_mutexes"] = [k32.CreateMutexW(None, False, n) for n in ("MusicSyncRunning", "Global\\MusicSyncRunning")]
    except Exception:
        pass


def make_tray_image():
    from musicsync_icon import draw_icon
    return draw_icon(64)


# Starting at sign-in, chosen by each person for themselves: on Windows an entry in the registry's
# Run key, on Linux a .desktop file in ~/.config/autostart (the freedesktop.org standard that GNOME,
# Cinnamon, COSMIC, KDE and others follow).
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
AUTOSTART_LABEL = "Start with Windows" if IS_WIN else "Start when I log in"
LINUX_LAUNCHER = "/usr/bin/musicsync"


def _autostart_file() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "autostart" / "musicsync.desktop"


def autostart_supported() -> bool:
    return (IS_WIN and FROZEN) or DEB


def autostart_enabled() -> bool:
    if not autostart_supported():
        return False
    if not IS_WIN:
        try:
            text = _autostart_file().read_text(encoding="utf-8")
        except OSError:
            return False
        return not re.search(r"^(Hidden=true|X-GNOME-Autostart-enabled=false)\s*$", text, re.M)
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            value, _ = winreg.QueryValueEx(k, "MusicSync")
        return bool(value)
    except OSError:
        return False


def set_autostart(on: bool) -> None:
    if not IS_WIN:
        f = _autostart_file()
        if on:
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text("[Desktop Entry]\nType=Application\nName=MusicSync\n"
                         "Comment=Keeps your music player in sync\n"
                         f"Exec={LINUX_LAUNCHER} --no-browser\nIcon=musicsync\nTerminal=false\n"
                         "X-GNOME-Autostart-enabled=true\n", encoding="utf-8")
        else:
            try:
                f.unlink()
            except FileNotFoundError:
                pass
        return
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
        if on:
            winreg.SetValueEx(k, "MusicSync", 0, winreg.REG_SZ, f'"{sys.executable}" --no-browser')
        else:
            try:
                winreg.DeleteValue(k, "MusicSync")
            except FileNotFoundError:
                pass


def run_tray(server, url: str) -> None:
    import pystray

    def open_app(icon=None, item=None):
        webbrowser.open(url)

    def open_log(icon, item):
        try:
            if IS_WIN:
                os.startfile(LOG_FILE)
            else:
                webbrowser.open(LOG_FILE.as_uri())
        except OSError as e:
            show_message(f"Couldn't open the log: {e}")

    def quit_app(icon, item):
        with S.lock:
            syncing = bool(S.job and S.job.running and S.job.kind == "sync")
        if syncing and not show_message(
                "A sync is still running. Stop it and quit MusicSync?\n\n"
                "Songs already copied stay on the device.", ask=True):
            return
        if S.job:
            S.job.cancel.set()
        QUITTING.set()
        icon.stop()

    def toggle_autostart(icon, item):
        try:
            set_autostart(not autostart_enabled())
        except OSError as e:
            show_message(f"Couldn't change whether MusicSync starts when you sign in: {e}")

    items = [
        pystray.MenuItem("Open MusicSync", open_app, default=True),  # also on click / double-click
        pystray.MenuItem("Show log file", open_log),
    ]
    if autostart_supported():
        items.append(pystray.MenuItem(AUTOSTART_LABEL, toggle_autostart,
                                      checked=lambda item: autostart_enabled()))
    def check_updates(icon, item):
        def run():
            UPDATES.check()
            # The same words as the About & updates window (click the version number in MusicSync).
            tray_notify("\n".join(x for x in (UPDATES.summary(), UPDATES.source()) if x))
        threading.Thread(target=run, daemon=True).start()

    items.append(pystray.MenuItem("Check for updates", check_updates))
    items += [pystray.Menu.SEPARATOR, pystray.MenuItem("Quit MusicSync", quit_app)]
    icon = pystray.Icon("MusicSync", make_tray_image(), f"MusicSync {VERSION}", menu=pystray.Menu(*items))
    global _tray_icon
    _tray_icon = icon
    _stop_hooks.append(icon.stop)

    def setup(icon):
        icon.visible = True
        if not S.settings.get("trayHintShown"):
            try:
                icon.notify("MusicSync is running here in the system tray. "
                            "Click the icon to open it, right-click to quit.", "MusicSync")
            except Exception:
                pass
            S.settings["trayHintShown"] = True
            save_settings(S.settings)

    icon.run(setup)        # blocks until Quit


def self_test() -> int:
    """Checks a build has everything it needs (used by the installer build). Exit code 0 = fine."""
    problems = []
    if not (RES_DIR / "static" / "index.html").is_file():
        problems.append(f"web page missing from {RES_DIR / 'static'}")
    if not FFMPEG:
        problems.append(f"FFmpeg missing: {FFMPEG_PROBLEM}")
    else:
        try:
            out = subprocess.run([FFMPEG, "-hide_banner", "-version"], capture_output=True, text=True,
                                 timeout=30, creationflags=NO_WINDOW)
            if out.returncode != 0:
                problems.append(f"FFmpeg didn't run: {out.stderr[:200]}")
        except Exception as e:
            problems.append(f"FFmpeg didn't run: {e}")
    try:
        import pystray  # noqa: F401  (picks the tray backend for this system)
        make_tray_image()
    except Exception as e:
        problems.append(f"tray icon: {e}")
    with app.test_client() as c:
        for path in ("/", "/static/app.js", "/static/style.css", "/api/ping"):
            if c.get(path).status_code != 200:
                problems.append(f"{path} didn't load")
    print(f"MusicSync {VERSION} self-test. Program files: {RES_DIR}. FFmpeg: {FFMPEG}")
    for p in problems:
        print("PROBLEM:", p)
    print("OK" if not problems else "FAILED")
    return 1 if problems else 0


def main() -> None:
    # Used by the installer: turn "Start with Windows" on or off for the user running it, then exit.
    if "--set-autostart" in sys.argv:
        i = sys.argv.index("--set-autostart")
        on = i + 1 < len(sys.argv) and sys.argv[i + 1].lower() == "on"
        if autostart_supported():
            set_autostart(on)
        return
    if "--self-test" in sys.argv:
        sys.exit(self_test())
    no_browser = "--no-browser" in sys.argv
    # "MusicSync (console).exe" is the same program with a console window.
    console = "--console" in sys.argv or "console" in Path(sys.executable).stem.lower() and FROZEN

    # Started a second time? Just bring up the page of this user's copy that's running.
    # Another user's copy on the same PC is left alone: this one gets a port of its own.
    from werkzeug.serving import make_server
    server, url, bind_error = None, None, None
    for port in candidate_ports():
        url = f"http://{HOST}:{port}/"
        who = running_copy(url)
        if who == "mine":
            if not no_browser:
                webbrowser.open(url)
            return
        if who == "other":
            continue
        try:
            server = make_server(HOST, port, app, threaded=True)
            break
        except OSError as e:
            bind_error = e
    if server is None:
        show_message(f"MusicSync couldn't start because ports {PORT} to {PORT + 9} are all in use "
                     f"by other programs.\n\nDetails: {bind_error}")
        return
    if S.settings.get("port") != server.server_port:
        S.settings["port"] = server.server_port
        save_settings(S.settings)
    hold_instance_mutex()

    tray = not console
    if tray:
        try:
            import pystray  # noqa: F401
            import PIL      # noqa: F401
        except Exception as e:
            log.warning("Tray icon unavailable (%s); running with a console window instead.", e)
            tray = False

    if not tray:
        disable_quick_edit()
    log.info("MusicSync %s starting at %s (Python %s, %s mode%s)", VERSION, url, sys.version.split()[0],
             "tray" if tray else "console", ", installed" if FROZEN else "")
    if FFMPEG:
        log.info("FFmpeg for converting: %s", FFMPEG)
    else:
        log.warning("FFmpeg not found, so WMA, AIFF and similar won't play: %s", FFMPEG_PROBLEM)
    restore_last_session()
    UPDATES.after_start()
    threading.Thread(target=UPDATES.loop, daemon=True, name="updates").start()

    if not no_browser:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()

    if tray:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            run_tray(server, url)
        except Exception as e:
            if QUITTING.is_set():
                # Closing the tray can fail on its way out (on Linux, clearing a notification
                # when the desktop has no notification service): MusicSync is quitting anyway.
                log.info("The tray icon reported a problem while closing (%s); quitting anyway.", e)
            else:
                log.error("Tray icon failed:\n%s", traceback.format_exc())
                if IS_WIN:
                    console_hint = ("Start \"MusicSync (console)\" from the Start menu instead"
                                    if FROZEN else "Use start-console.bat instead")
                else:
                    console_hint = ("Run \"musicsync --console\" in a terminal instead"
                                    if DEB else "Run \"python3 server.py --console\" in a terminal instead")
                show_message("The tray icon couldn't be shown, so MusicSync has stopped. "
                             f"{console_hint}, and see the log for details:\n{LOG_FILE}")
        server.shutdown()
        log.info("MusicSync stopped from the tray menu.")
    else:
        _stop_hooks.append(lambda: threading.Thread(target=server.shutdown, daemon=True).start())
        print(f"MusicSync is running at {url}\nKeep this window open while you use it. Press Ctrl+C to stop.\n"
              f"A log is kept in {LOG_FILE}")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    try:
        main()
    except Exception:
        log.error("MusicSync crashed:\n%s", traceback.format_exc())
        show_message(f"MusicSync stopped because of an unexpected error. Details are in the log:\n{LOG_FILE}")
        raise
