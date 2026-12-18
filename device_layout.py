"""How songs are named and listed on a device: the flat "Artist - Title" layout and the
genre / artist / album playlists. Pure functions on song dicts (title, artist, album,
genre, year, track, duration, rel, devrel), so they're easy to test on their own.
"""
import hashlib
import os
import re
import unicodedata

# ---------------------------------------------------------------------------
# Settings kept per device (in .musicsync/device.json on the device itself)
# ---------------------------------------------------------------------------
DEFAULT_SETTINGS = {
    "layout": "folders",              # "folders": same folders as the library; "flat": Artist - Title
    "playlists": {
        "enabled": False,
        "genre": True, "artist": True, "album": True,
        "folder": "",                 # "": next to the songs; "Playlists": inside the device folder;
                                      # "\\playlist_data": from the root of the drive
        "ext": ".m3u",                # ".m3u" or ".m3u8"
        "sep": "\\",                  # path separator inside playlists: "\\" or "/"
        "bom": False,                 # start the file with a UTF-8 marker (some players need it)
        "minSongs": 1,                # leave out playlists with fewer songs than this
        "preset": "",                 # the player chosen in the settings window, if any
    },
}


def clean_settings(raw) -> dict:
    """Settings from a file or the page, with anything missing or invalid set to the default."""
    raw = raw if isinstance(raw, dict) else {}
    out = {"layout": raw.get("layout") if raw.get("layout") in ("folders", "flat") else "folders"}
    p_raw = raw.get("playlists") if isinstance(raw.get("playlists"), dict) else {}
    p = dict(DEFAULT_SETTINGS["playlists"])
    for k in ("enabled", "genre", "artist", "album", "bom"):
        if k in p_raw:
            p[k] = bool(p_raw[k])
    folder = str(p_raw.get("folder", p["folder"]) or "").strip().replace("/", "\\")
    folder = re.sub(r"\\{2,}", r"\\", folder).rstrip("\\") if folder not in ("\\",) else folder
    if ".." in folder.split("\\") or ":" in folder:
        folder = ""                    # stays on the device: no ".." or drive letters
    p["folder"] = folder
    p["preset"] = p_raw.get("preset") if p_raw.get("preset") in ("sandisk", "surfans", "g3", "custom") else ""
    p["ext"] = p_raw.get("ext") if p_raw.get("ext") in (".m3u", ".m3u8") else ".m3u"
    p["sep"] = p_raw.get("sep") if p_raw.get("sep") in ("\\", "/") else "\\"
    try:
        p["minSongs"] = max(1, min(1000, int(p_raw.get("minSongs", 1))))
    except (TypeError, ValueError):
        p["minSongs"] = 1
    out["playlists"] = p
    return out


# ---------------------------------------------------------------------------
# Safe file names (Windows, FAT32 memory cards, and players' own limits)
# ---------------------------------------------------------------------------
_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}
_REPLACE = [("/", "-"), ("\\", "-"), ("|", "-"), (":", " -"), ("*", ""), ("?", ""), ('"', "'"),
            ("<", "("), (">", ")")]
MAX_STEM = 120                         # characters before the extension


def safe_name(text: str, limit: int = MAX_STEM, whole: bool = True) -> str:
    """A name Windows and memory cards accept. whole=False for a part of a longer name."""
    s = unicodedata.normalize("NFC", str(text or ""))
    for a, b in _REPLACE:
        s = s.replace(a, b)
    s = "".join(ch for ch in s if ch >= " " and ch != "\x7f")
    s = re.sub(r"\s+", " ", s).strip()
    s = re.sub(r" - -", " -", s)
    if len(s) > limit:
        s = s[:limit].rstrip()
    s = s.rstrip(". ")                # Windows drops trailing dots and spaces
    if whole and s.split(".")[0].upper() in _RESERVED:
        s = "_" + s
    return s or "_"


# ---------------------------------------------------------------------------
# Several values in one tag
# ---------------------------------------------------------------------------
# MusicSync joins a tag's separate values with "; " when it reads them.
_GENRE_SPLIT = re.compile(r"\s*[;,/|\x00]\s*")
_ARTIST_SPLIT = re.compile(r"\s*[;\x00]\s*")          # not "/" or ",": AC/DC, Earth, Wind & Fire
_FEAT_IN_ARTIST = re.compile(r"\s+(?:feat\.?|ft\.?|featuring)\s+", re.I)
_FEAT_IN_TITLE = re.compile(r"[(\[]\s*(?:feat\.?|ft\.?|featuring)\s+([^)\]]+)[)\]]", re.I)
_FEAT_NAMES = re.compile(r"\s*(?:,|&|\band\b)\s*", re.I)


def _unique(values) -> list[str]:
    seen, out = set(), []
    for v in values:
        v = re.sub(r"\s+", " ", str(v or "")).strip()
        if v and v.lower() not in seen:
            seen.add(v.lower())
            out.append(v)
    return out


def genres_of(t: dict) -> list[str]:
    return _unique(_GENRE_SPLIT.split(t.get("genre") or ""))


def artists_of(t: dict) -> list[str]:
    """Every artist on the song: each value of the artist tag, the "feat." artists in it,
    and "(feat. X)" in the title."""
    names = []
    for part in _ARTIST_SPLIT.split(t.get("artist") or ""):
        main, *featured = _FEAT_IN_ARTIST.split(part, maxsplit=1)
        names.append(main)
        for f in featured:
            names += _FEAT_NAMES.split(f)
    for m in _FEAT_IN_TITLE.finditer(t.get("title") or ""):
        names += _FEAT_NAMES.split(m.group(1))
    return _unique(names)


# ---------------------------------------------------------------------------
# Live recordings
# ---------------------------------------------------------------------------
_LIVE_IN_TITLE = re.compile(r"(?:[(\[]\s*live\b|[-–—]\s*live\b|\blive\s*[)\]]|\blive$)", re.I)
_LIVE_ALBUM = re.compile(
    r"(?:[(\[]\s*live\b|\blive\s*[)\]]"                           # "(Live)", "[Live 1999]"
    r"|\blive\s+(?:at|in|from)\b"                                 # "Live at Wembley", "Live in Paris"
    r"|^live\b|\blive$|\blive!"                                   # "Live Killers", "… Live", "Live!"
    r"|\bunplugged\b|\bin concert\b|\bon stage\b)", re.I)


def is_live(t: dict) -> bool:
    if _LIVE_IN_TITLE.search(t.get("title") or ""):
        return True
    if _LIVE_ALBUM.search(t.get("album") or ""):
        return True
    return any(g.lower() == "live" for g in genres_of(t))


def title_says_live(t: dict) -> bool:
    return bool(_LIVE_IN_TITLE.search(t.get("title") or ""))


# ---------------------------------------------------------------------------
# Flat names: "Artist - Title.mp3", "Artist - Title (live).mp3"
# ---------------------------------------------------------------------------
def flat_stem(t: dict) -> str:
    artist = ", ".join(_unique(_ARTIST_SPLIT.split(t.get("artist") or ""))) or "Unknown Artist"
    title = (t.get("title") or "").strip() or os.path.splitext(os.path.basename(t.get("rel") or ""))[0] or "Untitled"
    live = " (live)" if is_live(t) and not title_says_live(t) else ""
    artist = safe_name(artist, 60, whole=False)
    room = MAX_STEM - len(artist) - 3 - len(live)
    return safe_name(f"{artist} - {safe_name(title, max(20, room), whole=False)}{live}", MAX_STEM + 12)


def flat_candidates(t: dict, limit: int = 50):
    """Names to try, in order: the plain name; then with the album in brackets, for a
    different recording with the same artist and title; then numbered, as a last resort."""
    ext = os.path.splitext(t.get("rel") or "")[1].lower()
    stem = flat_stem(t)
    yield stem + ext
    album = (t.get("album") or "").strip()
    extra = (safe_name(album, 50, whole=False) if album else "") or (str(t["year"]) if t.get("year") else "") or "other"
    yield f"{stem} [{extra}]{ext}"
    for n in range(2, limit):
        yield f"{stem} [{extra}] ({n}){ext}"


def name_key(rel: str) -> str:
    """How a file system that ignores case (FAT32, exFAT, NTFS) sees a name."""
    return unicodedata.normalize("NFC", rel.replace("/", "\\")).casefold()


def assign_flat_names(tracks: list[dict], copies: dict, taken_by_others: set) -> None:
    """Sets t["devrel"] for every song. Songs already on the device keep a name they already
    have, if it's one of theirs, so ticking new songs never renames files that are there.
    copies: song id -> device paths holding it. taken_by_others: name keys of device files
    that aren't songs in the list (never overwritten)."""
    taken = set(taken_by_others)
    rest = []
    for t in sorted(tracks, key=lambda x: (not copies.get(x["id"]), not x.get("selected"), x["id"])):
        have = {name_key(c): c for c in copies.get(t["id"], [])}
        if have:
            for cand in flat_candidates(t, 6):
                k = name_key(cand)
                if k in have and k not in taken:
                    t["devrel"] = have[k]
                    taken.add(k)
                    break
            else:
                rest.append(t)
        else:
            rest.append(t)
    for t in rest:
        for cand in flat_candidates(t):
            k = name_key(cand)
            if k not in taken:
                t["devrel"] = cand
                taken.add(k)
                break
        else:                                  # 50 songs with the same name: give up gracefully
            t["devrel"] = f"{flat_stem(t)} ({t['id']}){os.path.splitext(t.get('rel') or '')[1].lower()}"
            taken.add(name_key(t["devrel"]))


# ---------------------------------------------------------------------------
# Playlists
# ---------------------------------------------------------------------------
def _natural(s: str):
    return [int(x) if x.isdigit() else x.casefold() for x in re.split(r"(\d+)", s or "")]


def _song_order(t: dict):
    return ((t.get("artist") or "").casefold(), (t.get("album") or "").casefold(),
            t.get("track") or 0, _natural(t.get("rel") or ""))


def _album_order(songs: list[dict]) -> list[dict]:
    """Track order. When numbers repeat (several discs numbered from 1), file order instead."""
    numbers = [t.get("track") or 0 for t in songs]
    if all(numbers) and len(set(numbers)) == len(numbers):
        return sorted(songs, key=lambda t: (t.get("track") or 0, _natural(t.get("rel") or "")))
    return sorted(songs, key=lambda t: _natural(t.get("rel") or ""))


def build_playlists(songs: list[dict], settings: dict) -> dict:
    """{file name: [songs in order]} for the songs that will be on the device.
    A song with several genres or artists is in each of their playlists."""
    p = settings["playlists"]
    lists: dict[str, tuple[dict, list]] = {}          # key -> (spellings seen, songs)

    def add(kind: str, name: str, t: dict, key=None):
        k = (kind, key if key is not None else name.casefold())
        if k not in lists:
            lists[k] = ({}, [])
        lists[k][0][name] = lists[k][0].get(name, 0) + 1
        lists[k][1].append(t)

    def spelling(seen: dict) -> str:
        """The most used spelling ("Pop" over "pop"); on a tie, one with capitals."""
        return max(seen, key=lambda n: (seen[n], n != n.lower(), n))


    for t in songs:
        if p["genre"]:
            for g in genres_of(t):
                add("Genre", g, t)
        if p["artist"]:
            for a in artists_of(t):
                add("Artist", a, t)
        if p["album"] and (t.get("album") or "").strip():
            # One album = same album name in the same folder, so two "Greatest Hits" stay apart
            # while a compilation's many artists stay together.
            rel = (t.get("rel") or "").replace("\\", "/")
            folder = rel.rsplit("/", 1)[0].casefold() if "/" in rel else ""
            add("Album", t["album"].strip(), t, (t["album"].strip().casefold(), folder))

    named = {k: (spelling(seen), items) for k, (seen, items) in lists.items()}
    # Albums sharing a name get the main artist added: "Album - Greatest Hits (Queen)".
    album_names: dict[str, int] = {}
    for (kind, _k), (name, _s) in named.items():
        if kind == "Album":
            album_names[name.casefold()] = album_names.get(name.casefold(), 0) + 1

    out: dict[str, list] = {}
    for (kind, _k), (name, items) in sorted(named.items(), key=lambda kv: (kv[0][0], kv[1][0].casefold())):
        if len(items) < p["minSongs"]:
            continue
        shown = name
        if kind == "Album" and album_names.get(name.casefold(), 0) > 1:
            artists = [a for t in items for a in artists_of(t)[:1]]
            main = max(set(artists), key=artists.count) if artists else ""
            if main:
                shown = f"{name} ({main})"
        file = safe_name(f"{kind} - {shown}", 100) + p["ext"]
        base, n = file, 2
        while name_key(file) in {name_key(f) for f in out}:
            file = f"{os.path.splitext(base)[0]} ({n}){p['ext']}"
            n += 1
        out[file] = _album_order(items) if kind == "Album" else sorted(items, key=_song_order)
    return out


def playlist_text(songs: list[dict], song_paths: list[str], settings: dict) -> bytes:
    """Extended M3U, Windows line endings, UTF-8 (optionally with the BOM marker)."""
    lines = ["#EXTM3U"]
    for t, path in zip(songs, song_paths):
        secs = int(round(float(t.get("duration") or 0))) or -1
        shown = f"{', '.join(_unique(_ARTIST_SPLIT.split(t.get('artist') or ''))) or 'Unknown Artist'} - {t.get('title') or ''}"
        lines.append(f"#EXTINF:{secs},{shown.replace(chr(10), ' ').replace(chr(13), ' ')}")
        lines.append(path)
    text = "\r\n".join(lines) + "\r\n"
    data = text.encode("utf-8")
    return (b"\xef\xbb\xbf" + data) if settings["playlists"]["bom"] else data


def content_hash(data: bytes) -> str:
    return hashlib.sha1(data).hexdigest()
