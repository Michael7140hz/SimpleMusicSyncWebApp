# MusicSync (local web app)

Web app created with Claude. Nothing fancy and needs some more work. A
small Python server on your PC reads your music folders, streams songs to the
page, and copies/removes songs on your external drive. It only listens on
`127.0.0.1`, so nothing else on your network can reach it.

What's changed in each version: [CHANGELOG.md](CHANGELOG.md).

## Highlights video

[![Play the one-minute MusicSync highlights, narrated](docs/video/highlights-cover.jpg)](docs/video/musicsync-highlights.mp4)

<!-- To play the video right here on GitHub: edit README.md on github.com, drag
     docs/video/musicsync-highlights.mp4 from your computer onto the blank line below,
     wait for the upload link to appear, then delete the cover picture line above. -->

A one-minute tour, narrated (click the picture to watch, with sound). Music: "Lofi Coffee Shop"
by Alex Morgan, from [Pixabay](https://pixabay.com/music/lofi-lofi-coffee-shop-568150/) under the
Pixabay Content License. Voice: Kokoro TTS (af_heart). The music isn't covered by MusicSync's GPL licence.

## Screenshots

![Song list with a device connected and a song playing](docs/screenshots/main-light.png)

Theater mode, a full-window player over a wall of album art:

![Theater mode](docs/screenshots/theater.png)

| Dark mode | Detect Duplicates |
|---|---|
| ![Dark mode](docs/screenshots/main-dark.png) | ![Duplicates dialog](docs/screenshots/duplicates-dark.png) |
| **Right-click menu** | **Folder picker** |
| ![Right-click menu on several highlighted songs](docs/screenshots/context-menu.png) | ![Folder picker](docs/screenshots/folder-picker.png) |
| **Theater mode with song details** | **Recent activity (click the status bar)** |
| ![Theater mode with the details panel open](docs/screenshots/theater-details.png) | ![Recent activity panel](docs/screenshots/activity.png) |

A WMA file playing in the browser after being converted on the fly:

![Player showing a WMA converted for playback](docs/screenshots/playback-conversion.png)

The visualizer's two styles, bars and wave (click it to switch):

![Visualizer: bars and wave](docs/screenshots/visualizer.png)

Two music folders listed (the finished Rock and Jazz subfolders of a bigger folder, leaving out one that still needs sorting):

![Two music folders in the library bar, with the folder name at the start of the File column](docs/screenshots/music-folders.png)

Player controls, with repeat on (lit, with a dot) and shuffle off:

![Player controls](docs/screenshots/player-controls.png)

The screenshots use a made-up demo library with generated cover art.

## Install it

### On Windows

Download **MusicSync-Setup-x.y.z.exe** from the repo's
[Releases](../../releases) page and run it. It installs MusicSync to
`C:\Program Files\MusicSync` with everything it needs built in (Python, the
packages and FFmpeg), so there's nothing else to set up and no internet needed.

- MusicSync is added to the Start menu for everyone on the PC; tick the box
  for a desktop shortcut too if you'd like one.
- At the end, you can choose **Start MusicSync when I sign in to Windows**.
  Anyone can change this later for themselves: right-click the tray icon >
  **Start with Windows**.
- Each Windows user has their own music folders, ticks, settings, history and
  logs (see [Where things are kept](#where-things-are-kept)). If two people are
  signed in at once, each gets their own copy of MusicSync.
- MusicSync checks for new versions and can install them for you (see
  [Updates](#updates)). Or run a newer installer yourself; your settings are kept. To remove it, use
  Settings > Apps > Installed apps > MusicSync > Uninstall. Your settings and
  library index stay in case you install it again; delete the folders listed
  under [Where things are kept](#where-things-are-kept) to remove them too.
- Windows may show "Windows protected your PC" the first time, because the
  installer isn't digitally signed. Click **More info > Run anyway**.

### On Linux (Ubuntu, Linux Mint, Pop!_OS)

Download **musicsync_x.y.z_amd64.deb** from the repo's [Releases](../../releases)
page and open it: Ubuntu's App Center, Mint's Software Manager and Pop!_OS's
installer all install it, after asking for your password. Or in a terminal:

    sudo apt install ./musicsync_x.y.z_amd64.deb

- It needs **Ubuntu 24.04 or newer, Linux Mint 22 or newer, Pop!_OS 24.04 or
  newer, or Debian 12 or newer** (64-bit PCs). Older releases, such as Ubuntu
  22.04 and Mint 21, have Python 3.10, which is too old for the image library's
  security fixes.
- MusicSync goes in your app menu. It runs in the background with a **tray
  icon** in the top bar or panel (on Ubuntu, top right; on Mint, by the clock):
  click it for **Open MusicSync**, **Start when I log in**, **Check for
  updates** and **Quit MusicSync**. Opening MusicSync from the menu while it's
  running just opens the page.
- No tray icon? Some desktops need an extension for them (on plain GNOME,
  "AppIndicator and KStatusNotifierItem Support"). MusicSync still works: open
  it from the menu, or run `musicsync --console` in a terminal to keep it there
  instead (Ctrl+C stops it).
- Players and SD cards show up under `/media/<you>/` when plugged in, and
  MusicSync lists them in the device box.
- It uses your system's Python 3 and installs its own copies of the packages it
  needs (bundled in the .deb, so no internet needed), plus FFmpeg for
  converting. It updates itself like the Windows version (see [Updates](#updates)).
  To remove it: `sudo apt remove musicsync`. Your settings stay in your home
  folder (see [Where things are kept](#where-things-are-kept)).

How the installer and the .deb are built is in [packaging/README.md](packaging/README.md).

## Run it from source instead

1. Install **Python 3.11 or newer** from https://www.python.org/downloads/
   (the Python Install Manager or the classic installer both work).
2. Double-click **start.bat**. The first run installs the packages MusicSync
   needs into a `.venv` folder. They're bundled in the `wheels` folder, so no
   internet is needed (see "Offline install" below).
3. MusicSync starts in the **system tray** (by the clock; on Windows 11 it may
   be under the ^ arrow) and opens in your browser.
   - Click the tray icon to open MusicSync again after closing the browser tab.
   - Right-click it for **Show log file** and **Quit MusicSync**.
   - Running `start.bat` while MusicSync is already running just opens it.
   - To keep the icon always visible, drag it from under the ^ arrow onto
     the taskbar.

Prefer a console window? Use **start-console.bat** instead (Ctrl+C stops it).
When installed, the Start menu has **MusicSync (console)** for the same thing.

Manual start on any OS (on Linux, first `sudo apt install python3-venv python3-gi
gir1.2-ayatanaappindicator3-0.1` for the tray icon, and make the virtual environment
with `python3 -m venv --system-site-packages .venv` so it can use them):

    pip install -r requirements.txt
    pip install -r requirements-convert.txt   # optional: FFmpeg for WMA, AIFF, ALAC...
    python server.py              # tray icon
    python server.py --console    # console window

Use `MUSICSYNC_PORT=9000` to change the port, or `--no-browser` to skip opening
the browser.

## Using it

- **Music folders → Add folder…** opens a folder picker. Add as many
  folders as you like (see [Several music folders](#several-music-folders));
  the × on a folder takes it off the list. Click a column header to
  sort; type in the filter box to narrow the list. The *Type* column shows
  each file's format (MP3, FLAC, M4A, WMA…).
- **Library / On device:** the switch next to the filter chooses what's
  listed (see [On device view](#on-device-view)).
- **Device Settings…** chooses folders or one-folder *Artist - Title* names on
  the device, and playlists by genre, artist and album (see [Device
  settings](#device-settings-file-names-and-playlists)).
- **Playing:** double-click a song or press Enter. Songs play one after
  another in the list's current sort and filter order. Keyboard media keys
  work too. The controls at the bottom left: **repeat** and **shuffle**
  (they light up, with a dot underneath, when on), then previous,
  play/pause and next. Hover over a control to see what it does.
  - **Repeat** (off by default): when on, the list starts over at the end;
    when off, playback stops after the last song.
  - **Shuffle** (off by default): random order, reshuffled each time the list
    starts over.

  Formats the browser can't play are converted automatically (see "Playing
  every format").
- **Visualizer:** while a song plays, a spectrum visualizer fills the space
  in the player bar, in the same orange-to-magenta gradient (low notes on the
  left, high on the right). Click it to switch between **bars** (slim bars
  with falling peak caps; wider windows get more bars, not fatter ones) and
  **wave** (a smooth glowing line along a baseline, with a faint reflection).
  Your choice is remembered. It starts after your first click or key press on
  the page, because browsers only allow audio analysis after you've
  interacted. It's hidden in narrow windows and when Windows' "reduce
  motion" setting (Animation effects off) is on.
- **Where you left off:** the playing song, position, queue, shuffle and
  repeat are saved every few seconds (and on pause, seek, song change and
  closing the page). Next time you open MusicSync, even after a crash or
  restart, that song is back in the player, paused at the same spot; press
  play to carry on. Browsers don't let a page start playing sound by itself,
  so it waits for you. Nothing is resumed once the list has played to the end.
- **Light/dark:** the sun/moon button at the top right switches themes. Until
  you use it, the app follows your Windows setting.
- **Device:** pick a drive (songs go into `X:\Music\`) or **Choose folder…**.
  The list then shows the mapped folder, and songs already there are ticked.
  The folder is remembered: if the drive isn't plugged in, the app says so and
  reconnects by itself within a few seconds of you plugging it in (or press
  the refresh button). Your ticks are kept while it's unplugged.
- **Ticking songs:** use the *Sync* checkboxes, or highlight rows
  (Shift/Ctrl-click, Ctrl+A) and press Space. Right-click for more options.
  The *Status* column shows **To copy**, **On device** or **To remove**.
- **Auto-sync** (on by default, next to Sync to device): 5 seconds after you
  stop ticking or unticking, newly ticked songs are copied and unticked ones
  removed from the device. The wait lets you change your mind: a song ticked
  by mistake and unticked within those 5 seconds is never copied (and the
  other way round), and the status bar shows the countdown. It also applies changes you made while the drive
  was unplugged, as soon as it's back. If one change would remove more than 25
  songs, it asks first; say no and it holds those removals until you press
  Sync to device. Choosing a different device doesn't start a sync by itself.
  Turn Auto-sync off to review changes and press **Sync to device** yourself.
- **Status bar:** shows progress while something runs, otherwise the latest
  activity and how long ago it happened. The ▸ means there's more: click the
  status bar to open the recent history, and click it again, click anywhere
  else or press Esc to close it. The history lists scans, syncs, files that
  couldn't be copied, devices plugged in or out, conversions and songs that
  wouldn't play. The full log is under tray icon > Show log file.

## Look and feel

The colours and type follow the 2008 Zune brand guidelines:

- **Mostly white**, with the Cool Greys (`#F2F2F2`, `#DAD9D9`, `#A09D9E`,
  `#7B7678`) and near-black Pantone 426C (`#252122`) for text.
- **Magenta** (`#EC008C`) as the accent: the playing song, toggles that are
  on, checkboxes, focus. For small text it's deepened a little (`#C8007A`) so
  it stays readable on white.
- The **orangenta** gradient (Zune Orange `#F58113` to Magenta, left to
  right) only as a small signature: the bar at the top left, dialog headings
  and the played part of the seek bar. Orange is never used on its own.
- **Segoe**: small bold uppercase for labels, column headings and buttons
  ("MUSIC FOLDER", "SYNC"), light lowercase for dialog titles, regular for
  everything else. Windows has Segoe UI built in. On other systems the app
  uses **Selawik**, Microsoft's free, open-licensed stand-in for Segoe UI,
  which is bundled in `static/fonts` (SIL Open Font License, included).
- **Dark mode** keeps the same rules on near-black (`#1C191A` and Pantone
  426C), with Cool Grey text and a lighter magenta for small text.

## Mini player

The **Mini Player** button in the player bar (also in Theater mode, or press
**M**) pops the player out into a small window that stays on top of other
windows, so you can skip songs or pause while using other sites or apps.

- It shows the cover, artist and title, a seek bar, previous/play/next, repeat,
  shuffle and **keep on device** (the same as the *Sync* tick).
- Resize it as you like: tall shows a big cover, wide puts the cover beside the
  controls, and very small shows only the controls. The size is remembered.
- Keys inside it: Space play/pause, ← → previous/next.
- Click the button again, press M, or close the small window to close it.
- Needs **Chrome or Edge 116 or newer**; the button is hidden in other browsers.
  The music keeps playing in the MusicSync tab, so leave that tab open (it can
  be in the background). Closing the tab closes the mini player too.

![The mini player at three sizes](docs/screenshots/mini-player.png)

## Theater mode

A full-window player, for when the music is the point. Open it with the
**Theater Mode** button in the player bar, **Play in Theater Mode** on the
right-click menu, or the **T** key.

- The background is a wall of your album covers in mixed tile sizes, turned
  monochrome and tinted with a colour taken from the playing song's cover. It
  drifts slowly, tiles change every few seconds, and the playing album moves
  onto a big tile when the song changes. Albums without art get lettered tiles.
- Bottom left: the cover, artist, album and title, with buttons for **song
  details** (format, bitrate, file, device status), **keep on device** (same as
  the *Sync* tick, so Auto-sync follows) and **show in library**.
- Right: **up next**, with the playing song highlighted. Click a song to jump
  to it; the list button at the bottom right hides or shows it.
- Bottom: progress (click to seek), repeat, shuffle, previous/play/next,
  mini player, full screen, and volume.
- Keys: Space play/pause, ← → previous/next, M mini player, F full screen, Esc
  back to the library.

Album art comes from the songs' tags (MP3, M4A, FLAC, OGG, WMA, APE/WavPack),
or a cover image in the album folder (`cover.jpg`, `folder.jpg`, `front.png`
and so on). Resized copies are cached on disk next to the converted files
(`%LocalAppData%\MusicSync\art\`), so each album is only read once, and the
browser keeps them for a day. The wall is sized for your whole screen, so
switching between windowed and full screen doesn't rebuild it, and it's kept
when you leave Theater mode. The cover also shows in the player bar and in
Windows' media overlay.

## On device view

The **Library / On device** switch next to the filter chooses what's listed:

- **Library:** every song in your music folders, with its Sync tick.
- **On device (n):** only what's on the device, with how many songs that is.
  The filter, sorting and playback work as usual, so it's also a quick way to
  play just what's on your device.

The On device view also lists music on the device that isn't in your music
folders: songs put there some other way, or from a music folder you've taken
off the list. They show as *Not in library*, with their tags read from the
device, and play from the device. MusicSync never deletes them, so they can't
be ticked. Delete them in File Explorer if you want them gone. Unticking a
song in this view works as in Library: it's marked *To remove* and leaves the
list once it's synced. MusicSync remembers which view you used last.

![The On device view, with a song that isn't in the music folders](docs/screenshots/on-device.png)

## Updates

The version number at the bottom right opens **About & updates**. A magenta dot
next to it means a newer version is out.

- MusicSync checks the GitHub repo it was built from for a newer release once a
  day (and when you click **Check now**, or tray icon > **Check for updates**).
  You can turn that off in the same window.
- **Install** downloads the new installer, checks it against the checksum
  GitHub publishes for it, and runs it. Windows asks for permission (it updates
  Program Files), MusicSync restarts as the new version, and the page reloads
  by itself. Your settings, ticks and music aren't touched.
- On Linux, **Install** downloads the new .deb and checks it the same way, then
  asks for your password, the same as installing any app. The .deb is checked
  again after the password and installed with apt, and MusicSync restarts as
  the new version.
- **Install updates automatically** (off by default) does that by itself as
  soon as nothing is playing or syncing. Windows still asks for permission each
  time (Linux, for your password).
- If someone else on the PC has MusicSync open, the update can only go in once
  they quit it. MusicSync then says the update didn't install, and still works
  as before.
- When running from source, MusicSync only tells you a new version is out, with
  a link to the release.

![About & updates, with a new version's notes](docs/screenshots/updates.png)

## Several music folders

You can list songs from more than one folder. That's handy when one big
folder holds both your finished library and music that still needs sorting
or tagging: add just the finished subfolders (say `D:\Music\Rock` and
`D:\Music\Jazz`, leaving out `D:\Music\To sort`), and only those are
listed and synced. Move a song into one of them once it's tidy and it turns
up on the next rescan.

- On the device, each song keeps its path **inside its own folder**:
  `D:\Music\Rock\Band\Album\01.mp3` goes to `Band\Album\01.mp3`. If two
  folders have a file at the same path, the later folder's file goes under
  that folder's name (`Jazz\Band\Album\01.mp3`) so neither overwrites the
  other.
- With more than one folder, the *File* column starts with the folder's name
  (`Rock › Band\Album\01.mp3`), and the filter matches it too.
- A song moved from one listed folder to another keeps its Sync tick.
- Removing a folder from the list doesn't touch any files, on your PC or on
  the device: syncing only ever removes songs that are in the list and
  unticked. To take a folder's songs off the device, untick them and sync
  first. Ticks are remembered if you add the folder again.
- A folder that can't be reached (a drive that's unplugged) stays in the
  list, shown with a dashed outline; its songs are hidden until it's back.
- A folder can't be inside another listed folder (its songs would be listed
  twice), and none can overlap the device folder.

## Device settings: file names and playlists

**Device Settings…** in the device bar sets how this device is filled. The
settings are saved on the device itself (in a hidden `.musicsync` folder), so
they go wherever the device goes, even to another PC. Nothing changes on the
device until the next sync (Auto-sync does it a moment after you save).

![Device settings](docs/screenshots/device-settings.png)

### Song files

- **Same folders as your library** (the default): `Artist\Album\01 Song.mp3`,
  just as in your music folder.
- **One folder, named Artist - Title:** every song directly in the device
  folder, named from its tags, for players that sort by file name:
  - `Queen - Bohemian Rhapsody.mp3`;
  - live recordings end in `(live)`, spotted from the title ("(Live)",
    "- Live"), the album ("Live at…", "Live in…", "Live Killers", "(Live)",
    "Unplugged", "In Concert") or a genre of "Live". If the title already says
    live, nothing is added. An album that starts with "Live" but isn't one
    (Hole's *Live Through This*) is counted as live too;
  - several artists are joined with commas: `Artist A, Artist B - Duet.mp3`;
  - a different recording with the same artist and title (the album version
    and the greatest-hits version, say) gets its album in brackets:
    `Queen - Bohemian Rhapsody [Greatest Hits].mp3`. A song already on the
    device keeps its name, so ticking more songs never renames ones that are
    there;
  - characters Windows doesn't allow are replaced (`AC/DC` → `AC-DC`), and very
    long names are shortened.

Switching layouts **moves and renames** the songs already on the device
(instant: nothing is copied again) and removes the folders left empty. The
*Status* column shows **To rename** until that sync. If you change a song's
tags in your library later, its file on the device is renamed to match and
updated (**To update**).

A memory card formatted as FAT32 (most players) holds roughly 15,000–20,000
files with names this long in one folder.

### Playlists

Tick **Make playlists on the device** for playlists by **genre**, **artist**
and/or **album**, rebuilt at every sync from the ticked songs:

- `Genre - Rock.m3u`, `Artist - Queen.m3u`, `Album - A Night at the Opera.m3u`.
- A song with several genres or artists is in **each** of their playlists: a
  song tagged *Rock; Pop; Emo* is in the Rock, Pop and Emo playlists, not in a
  "Rock, Pop, Emo" one. Genres are split at `;` `,` `/` and `|`. Artists are
  split only where the tag really holds several (and at "feat.", in the artist
  or in the title: `Song (feat. Guest)` is in Guest's playlist too), so
  *AC/DC* and *Earth, Wind & Fire* stay whole. "Rock" and "rock" are the same
  playlist.
- Album playlists are in track order. Two albums with the same name by
  different artists are kept apart: `Album - Greatest Hits (Queen).m3u`.
- Playlists that end up empty are deleted. Playlists you made yourself are
  never touched.
- **Leave out playlists with fewer than…** keeps a big library from getting
  a playlist for every artist with one song.

Where playlists go and how they point to songs differs between players, so
pick yours under **Player**:

| Player | Playlists go | On the player |
|---|---|---|
| SanDisk Clip Sport | next to the songs | Music or Card mode (not Folder mode) |
| Surfans F28 (and other HiBy players) | `\playlist_data` at the top of the card, with paths like `..\Music\Song.mp3`; use the card's `Music` folder as the device folder | My music › My song list › Load playlist |
| Innioasis G3 | next to the songs | Playlist tab › Import playlist (import again after a sync changes it); run Music scan after syncing |
| Other player | wherever you set: next to the songs, a folder inside the device folder, or a folder from the top of the drive; `.m3u` or `.m3u8`; `\` or `/` in paths; optional UTF-8 marker | |

The window shows an example song name and playlist line as you change things.
These presets come from each player's manual and owners' reports; if a
playlist shows up empty on yours, try **Other player** with the other path
style, or send a note about what worked.

## How songs are matched on the device

A song counts as on the device when a file in the device folder is that song:

0. **MusicSync's own record:** each device keeps a list of the files MusicSync
   copied there and which library file each came from (in its `.musicsync`
   folder). That's how a song renamed after a tag change is still found, and
   how MusicSync notices that a song changed in your library after it was
   copied.
1. **Same place:** a file with the same path (relative to its music folder;
   see above for clashes) and the same size. Most songs match this way, instantly.
2. **Anywhere else:** files left over from step 1 are compared with your songs
   of exactly the same size using a quick **fingerprint** (the size plus 16 KB
   from the start, middle and end of the file). So a song moved or renamed on
   the device, by you or by a phone that files music its own way, still counts
   as synced: it isn't copied again, and if you untick it, the copy that's
   actually there is removed (every copy, if there's more than one).

Only files that need it are fingerprinted, and fingerprints are remembered in
the library index, so rescans don't read files again unless they've changed.
Two different songs practically never share both size and fingerprint.

In the *Status* column, a song found away from its usual path shows **On
device** with a small asterisk; hover over it to see where it is. Song
details in Theater mode say the same.

Good to know:

- If a song's tags are edited **on the device** (not in your music folder),
  its bytes change, so it no longer matches and looks like a different file.
  Edits made in your music folder are fine: the song shows **To update**, and
  the next sync copies the new version over the old one (renaming it first,
  with the one-folder layout).
- A song from your library that turns up elsewhere on the device but isn't
  ticked (say, a copy you put in a backup folder yourself) is ticked rather
  than removed, and the activity history says so. This happens once per song
  and device; untick it afterwards and it's removed.
- Only files in the device folder are ever deleted, and the app refuses a
  device folder that overlaps any of your music folders.

## Library index

What’s stored: each file’s size, modified time and tags, plus whether you ticked it for the device. It lives in %AppData%\MusicSync\library-index.sqlite.
On startup: your saved library appears straight away and is usable, including playback, while the folders are checked in the background.
On rescan: only new or changed files have their tags read, and files that are gone are dropped. A song moved or renamed within or between your music folders is recognised (same size and the same title, artist, album and length), so it keeps its Sync tick. The status bar sums it up, for example “12,345 songs (20 new, 3 changed, 4 moved, 5 removed)”.
Your ticks are saved as you make them. An unticked song still shows To remove after a restart, even if the drive wasn’t plugged in at the time.
Songs you’ve never ticked or unticked start out ticked if they’re already on the device, as before.
To rebuild the index from scratch (for example to re-read every song’s tags), quit MusicSync and delete library-index.sqlite. Your ticks are stored in it too, so they’ll be reset.

## Detect Duplicates

The button sits next to Sync to device and works whenever a device is connected.

What counts as a duplicate: songs on the device with the same song title and the same artist.
Upper/lower case is ignored, and so are copy markers at the end of a title such as (1), [2], - Copy or Copy (3), so “Hello (1)” and “Hello - Copy” count as “Hello”.
Versions such as “Hello (Live)” and years such as “Song (2021)” are kept apart.
Songs without an artist tag are skipped, since there’s nothing to compare.
Songs with the same title by different artists are left alone.
When duplicates are found: a list opens with each copy’s file name and folder, file type, length, bitrate, size and album.
The best copy in each group (lossless formats such as FLAC and WAV first, then highest bitrate, then a file name without a copy marker, then largest file) is left unticked, and the others are ticked for removal. You can change the ticks to keep a different version or file type.
If the lengths in a group differ by more than a few seconds, a note warns that they may be different versions (live, remix, edit).
If you tick every copy of a song, a warning says it will be gone from the device.
The button shows the count, for example Remove 1 from device. Pressing Cancel changes nothing.
When you confirm: the ticked files are deleted from the device and unticked in the list, so the next sync won’t copy them back. Your original files aren’t touched.
When there are none: a message says no duplicates were found.

## Playing every format

Browsers only play some audio formats natively (MP3, AAC/M4A, WAV, FLAC, and
OGG/Opus in most). For everything else, MusicSync converts the song with
**FFmpeg** when you play it, so the same files play in Chrome, Edge, Firefox
and Safari:

- WMA, AIFF, Apple Lossless (ALAC) in .m4a, APE, WavPack (.wv), Musepack
  (.mpc), TTA and DSD (.dsf) are converted automatically.
- Lossless sources become FLAC (no quality lost); lossy sources become
  320 kbps MP3.
- If a file in a "normal" format still won't play in your browser (an unusual
  codec inside, for example), a converted copy is tried before giving up.
- Conversion takes a moment the first time; the result is cached in
  `%LocalAppData%\MusicSync\converted` (up to 2 GB, oldest removed first),
  so later plays start straight away. The next song in the queue is converted
  ahead of time.
- The player shows "converted from WMA for playback" (or similar) while a
  converted copy is playing.
- Syncing is unaffected: your device always gets the original files.

### Songs that won't play

A red warning marker appears before the title of any song that couldn't be
played, even after trying a converted copy. Hover over it to see why: file not
found (moved or deleted, so rescan), file can't be read (drive busy, failing or
disconnected), file is empty, file is damaged, or the format isn't supported
and FFmpeg isn't installed to convert it. The marker disappears if the song
plays successfully later.

### Where FFmpeg comes from

The Windows installer and the Linux .deb have FFmpeg built in: a static build
from [BtbN's FFmpeg-Builds](https://github.com/BtbN/FFmpeg-Builds) of the newest
stable FFmpeg (9.1 or later), checked against its published checksum when
MusicSync is built. MusicSync only lets FFmpeg read local files, never network
addresses, whatever a file claims to be.

Running from source, FFmpeg comes from the `imageio-ffmpeg` package and is
installed by `start.bat` as an optional extra. The `wheels` folder includes the
64-bit Windows build. If it can't be installed (e.g. ARM64 or 32-bit Windows
while offline), MusicSync still runs, and unsupported formats show the warning
marker instead. Running **get-packages.bat** on a PC with internet adds the
right build for that PC. That package's FFmpeg can lag behind FFmpeg's security
releases (0.8.2 has FFmpeg 9.0.2), so for the newest, put an `ffmpeg.exe` from
https://github.com/BtbN/FFmpeg-Builds/releases in the app folder: it's used
before the package's. FFmpeg on your PATH is used if neither is there.

`start.bat` installs the converter from the `wheels` folder, or downloads it if
it isn't there and the PC is online, and keeps trying on each start until it
succeeds. If the log says FFmpeg wasn't found, the reason is on the same
line, and `converter-install.log` in the app folder shows what the install did.

Note for the GitHub repo: the FFmpeg package
(`wheels/imageio_ffmpeg-0.8.2-py3-none-win_amd64.whl`) is about 39 MB. GitHub's
website only accepts uploads up to 25 MB, so add it with GitHub Desktop or
`git push` (which allow files up to 100 MB).

## Offline install

The `wheels` folder holds Flask, mutagen, pystray, Pillow and everything they
need, built for
**Python 3.15 on Windows** (64-bit, ARM64 and 32-bit), plus the optional
FFmpeg converter for 64-bit Windows. `start.bat` installs from
it automatically when it's there.

For a different Python version: on any PC with internet and that same Python
version, run **get-packages.bat**. It refills `wheels` with the right files.
Then copy the whole folder to the offline PC and run `start.bat`. Delete the
`wheels` folder if you'd rather always download from the internet.

## If start.bat can't find Python

- Open a **new** Command Prompt and run `py --version`. A Python that was just
  installed only shows up in newly opened windows (sometimes only after signing
  out and back in).
- If `where python` points into `...\WindowsApps\`, it may be the Microsoft Store
  placeholder. Go to Settings > Apps > Advanced app settings > App execution
  aliases, and turn off the `python.exe` / `python3.exe` entries labelled
  "App Installer". Leave the ones labelled "Python install manager" on.
- You can always start the app by hand with the full path to Python, e.g.
  `"C:\Path\To\python.exe" -m pip install -r requirements.txt` (and, for the
  converter, `-r requirements-convert.txt`) followed by
  `"C:\Path\To\python.exe" server.py`.

## If a sync says the server isn't answering

- Check the MusicSync tray icon is still there. If it's gone, start MusicSync
  again from the Start menu (or `start.bat`).
- Security software can block or stop programs that delete files from USB
  drives. Check whether it flagged `MusicSync.exe` (or `pythonw.exe` /
  `python.exe` when running from source), and allow it if so.
- `musicsync.log` (and `musicsync.crash.log`, if it crashed) in
  `%LocalAppData%\MusicSync\logs` record what happened, including the exact
  error for any file that couldn't be copied or removed. Tray icon > **Show log
  file** opens it.

## Notes

- File types found by the scan: MP3, M4A, AAC, WAV, FLAC, OGG, Opus, WMA, AIFF,
  APE, WavPack (.wv), Musepack (.mpc), TTA and DSD (.dsf).
- Phones that connect as "media devices" (MTP) have no drive letter, so they
  can't be chosen.
- Very large libraries are fine: only the rows on screen are drawn.
- Auto-sync, play mode, volume, Theater mode's up-next panel and the
  light/dark choice are remembered by the browser.

## Where things are kept

MusicSync never writes to its own folder (`C:\Program Files\MusicSync` when
installed). Everything else is per Windows user, so people sharing a PC don't
see each other's folders, ticks, settings or history:

| What | Where |
|---|---|
| Settings (`web-settings.json`), the library index (`library-index.sqlite`) and where you left off (`playback.json`) | `%AppData%\MusicSync\` |
| Converted copies for playback (up to 2 GB) and album art; safe to delete, rebuilt as needed | `%LocalAppData%\MusicSync\converted\` and `\art\` |
| Logs: `musicsync.log`, `musicsync.crash.log` (tray icon > Show log file) | `%LocalAppData%\MusicSync\logs\` |

On Linux the same files are in your home folder: settings, the library index
and where you left off in `~/.config/MusicSync/`; converted copies, album art,
downloaded updates and logs in `~/.cache/MusicSync/`. The program itself is in
`/opt/musicsync/`.

Caches and logs are in *Local* AppData because they're specific to the PC and
can be large; settings are in the usual (Roaming) AppData. Both are inside
each user's own profile.

## Security

MusicSync only answers this computer and its own page, and only installs updates whose
checksum matches. To report a security problem privately, see [SECURITY.md](SECURITY.md).
Each release comes with an SBOM (`MusicSync-x.y.z.sbom.cdx.json`) listing everything in
the installer; who looks after the project is in [MAINTAINERS.md](MAINTAINERS.md).
