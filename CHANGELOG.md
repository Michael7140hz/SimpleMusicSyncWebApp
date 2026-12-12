# Changelog

All notable changes to MusicSync are listed here, newest first.

Versions are numbered **major.minor.patch** ([semantic versioning](https://semver.org/)):

- **patch** (1.1.**1**): bug fixes only;
- **minor** (1.**2**.0): new features, still working with your existing settings and library;
- **major** (**2**.0.0): changes that need you to do something, such as setting things up again.

For each release, the version is set in one place, `VERSION` at the top of
`server.py`, and the release is tagged `v` plus that number (for example `v1.1.0`).
The notes of each GitHub release, and what MusicSync shows under "What's new"
before updating, come from that version's section below. To add notes for the
next release, start a new `## [x.y.z] - date` section at the top.

## [1.2.1] - 2026-12-12

### Fixed
- **Check for updates** on the tray icon's menu now says the same as the About &
  updates window (click the version number in MusicSync): the result, when it last
  checked, and which GitHub repo updates come from. Before, each wrote its own
  shorter message.

## [1.2.0] - 2026-12-12

### Added
- **Mini player.** Pops the player out into a small window that stays on top of
  everything, so you can control the music while using other sites or apps. It
  shows the cover, artist and title, a seek bar, previous/play/next, repeat and
  shuffle, and **keep on device**. Open it with the **Mini Player** button in the
  player bar, the same button in Theater mode, or the **M** key. Click it again
  (or close the small window) to close it.
  - Drag the window wider for a compact side-by-side layout, or make it small to
    show only the controls. MusicSync remembers its size.
  - Keys inside it: Space play/pause, ← → previous/next.
  - Works in Chrome and Edge (version 116 or newer). In other browsers the
    button isn't shown. The music keeps playing in the MusicSync tab, so leave
    that tab open; closing it closes the mini player too.

## [1.1.0] - 2026-12-12

### Added
- **On device view.** A **Library / On device** switch next to the filter shows only
  what's on the device, with a count. It includes music on the device that isn't in
  your music folders (put there another way, or from a folder you've removed from
  the list), marked *Not in library*. Those songs can be played and shown in the
  file manager. MusicSync never deletes them, so they can't be ticked. The filter,
  sorting and playback order follow the view. MusicSync remembers
  which view you used last.
- **Updates.** MusicSync checks the GitHub repo it was built from for a newer
  release, once a day, and shows a magenta dot by the version number at the
  bottom right when there is one. Click the version number to see what's new and
  **Install** it: MusicSync downloads the installer, checks it against the
  release's checksum, and runs it. Windows asks for permission, and MusicSync
  restarts as the new version (the page reloads by itself).
  - **Install updates automatically** (off by default) installs new versions
    without asking, once nothing is playing or syncing.
  - Both options can be turned off in the same window, and the tray menu has
    **Check for updates**.
  - When run from source, MusicSync only says that a new version is out, with a
    link to the release.
- The version number is shown at the bottom right of the page (**About & updates**).
- This changelog. Each release's notes on GitHub now come from it.

## [1.0.0] - 2026-12-08

The first numbered release: everything MusicSync could do up to this point.

### Library
- Lists the music in one or more **music folders** (add with **Add folder…**,
  remove with ×), with or without subfolders, so you can sync only the finished
  parts of a big folder.
- Columns for title, artist, album, genre, year, track, length, bitrate, type, size
  and file, with sorting and a filter.
- A **library index** remembers tags and ticks, so the library appears straight
  away and rescans only read new or changed files. Songs moved or renamed (also
  between music folders) keep their ticks.

### Device and sync
- Choose a drive or any folder as the **device**. Tick songs to keep on it, untick
  to remove. **Sync to device** copies and deletes, and **Auto-sync** does it a few
  seconds after you stop clicking.
- Songs moved or renamed on the device are still recognised by a **fingerprint**
  of the file, so they aren't copied again.
- **Detect Duplicates** finds songs on the device more than once (same title and
  artist, ignoring "(1)" and similar copy markers) and removes the extra copies.
- An activity panel in the status bar lists what happened (click it to open).

### Playing
- Plays every common format, converting WMA, AIFF, ALAC and others on the fly with
  the bundled **FFmpeg**.
- Shuffle, repeat, and **resume where you left off**. A spectrum **visualizer** has
  bars and wave styles (click it to switch).
- **Theater mode**: a full-window player on a wall of album art, Zune style.
- Songs that can't be played are marked, with the reason when you hover.

### Look and feel
- Zune brand colours and Segoe/Selawik fonts, with light and dark themes.

### Windows app
- Runs in the **system tray**, with **Start with Windows** per user.
- **Installer** (`MusicSync-Setup-<version>.exe`) with Python, the packages and
  FFmpeg built in. It installs to Program Files and keeps each Windows user's
  settings, library and logs in their own profile. Built by GitHub Actions for
  each tagged release.
- Can also run from source with `start.bat`, including fully offline (bundled
  packages in `wheels`).
