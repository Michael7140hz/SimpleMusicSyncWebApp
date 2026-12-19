# Building MusicSync: the Windows installer and the Linux .deb

MusicSync is packaged with **PyInstaller** (a "one-folder" build: the program
plus its own copy of Python, the packages and FFmpeg) and **Inno Setup** (which
turns that folder into `MusicSync-Setup-<version>.exe`).

| File | What it is |
|---|---|
| `get_ffmpeg.py` | Downloads FFmpeg for the installer or the .deb: BtbN's static build of the newest stable series, checked against BtbN's SHA-256 and a minimum version. |
| `prepare.py` | Makes the program icon (`build/musicsync.ico`, drawn by `musicsync_icon.py`, the same as the tray icon) and the exe's version details. |
| `musicsync.spec` | The PyInstaller recipe. |
| `MusicSync.iss` | The Inno Setup script for the installer. |
| `build.bat` | Does all of the above on a Windows PC. |
| `requirements-build.txt` | PyInstaller (only needed for building). |
| `linux/` | The Linux .deb: `build_deb.py` and the files it packs (see "The Linux .deb" below). |
| `../.github/workflows/build-installer.yml` | Builds both at GitHub, on a Windows and a Linux machine. |

The version comes from `VERSION = "x.y.z"` at the top of `server.py`. That's
the only place to change it.

## Release a new version (GitHub builds it)

1. Change `VERSION` in `server.py` (say to `1.1.0`), add a `## [1.1.0] - date`
   section at the top of `CHANGELOG.md` saying what changed, and commit. That
   section becomes the release's notes on GitHub, and it's what MusicSync shows
   under "what's new" before updating.
2. Tag that commit `v1.1.0` and push the tag. In GitHub Desktop: History >
   right-click the commit > Create Tag, then Push. Or on the command line:

       git tag v1.1.0
       git push origin v1.1.0

3. The **Build installers** workflow (Actions tab) builds and checks the
   Windows installer and the Linux .deb side by side. When both pass, it
   creates a **release** for the tag with four files: `MusicSync-Setup-1.1.0.exe`,
   `musicsync_1.1.0_amd64.deb` and each one's SBOM. It takes about 5 minutes.
   If the tag doesn't match `VERSION`, it stops with a message saying so.

To try a build without releasing it: Actions > Build installers > Run
workflow. The files are then downloads on that run's page.

Installed copies of MusicSync check the repo's **latest release** for updates
(see "Updates" in the main README), so publishing a release is what makes an
update available. Drafts and pre-releases are skipped. The build records which
repo it came from (`build_info.json`), so a fork's builds check the fork.

## Build it on your own PC

You need Python 3.11 or newer (3.13 recommended), and
[Inno Setup 6](https://jrsoftware.org/isdl.php) for the installer step. Then
double-click `packaging\build.bat`. It:

1. makes a build environment in `packaging\.venv-build` and installs the
   packages and PyInstaller into it (internet needed the first time);
2. makes the icon and version details, and downloads FFmpeg (`get_ffmpeg.py`);
3. builds `packaging\dist\MusicSync\` with `MusicSync.exe` and
   `MusicSync-console.exe`;
4. checks the build: `MusicSync-console.exe --self-test` confirms the web page,
   FFmpeg and the tray icon are all there;
5. builds `packaging\Output\MusicSync-Setup-<version>.exe`.

Without Inno Setup it stops after step 4. The `dist\MusicSync` folder works on
its own too: copy it anywhere and run `MusicSync.exe`.

## What the installer does

- Installs to `C:\Program Files\MusicSync`, so it asks for administrator
  approval. Only program files go there; MusicSync never writes to it.
- Adds **MusicSync** and **MusicSync (console)** to the Start menu for all
  users, plus an optional desktop shortcut.
- Offers **Start MusicSync when I sign in to Windows** for the person
  installing it. It's a per-user setting (in the registry's
  `HKCU\...\CurrentVersion\Run`), which anyone can change from the tray icon's
  menu.
- If MusicSync is running (for any signed-in user), it asks for it to be
  closed before updating or uninstalling.
- Updating replaces the program files and keeps everyone's settings.
- Uninstalling removes the program files and the uninstalling user's
  "Start with Windows" entry. Users' settings, library indexes, caches and logs
  are left in their profiles (see "Where things are kept" in the main README).

## Program switches

| Switch | What it does |
|---|---|
| `--console` | Runs with a console window (what `MusicSync-console.exe` does). |
| `--no-browser` | Starts without opening the browser (used when starting with Windows). |
| `--self-test` | Checks the build has what it needs, prints the result and exits (0 = fine). |
| `--set-autostart on` / `off` | Turns "Start with Windows" on or off for the current user and exits (used by the installer). |

## Code signing (optional)

The installer isn't signed, so Windows SmartScreen warns about it ("Windows
protected your PC" > More info > Run anyway) until it has been downloaded by
enough people. Signing removes the warning. Microsoft's own cloud signing
service is the cheapest route, at a few dollars a month. A traditional code-signing
certificate also works. Either way, the workflow needs two signing steps: one
after "Build MusicSync.exe" (for `MusicSync.exe` and `MusicSync-console.exe`)
and one after "Build the installer" (for the setup file).

## The Linux .deb

`linux/build_deb.py` builds `Output/musicsync_<version>_amd64.deb` for Ubuntu
24.04+, Linux Mint 22+, Pop!_OS 24.04+ and Debian 12+. Unlike the Windows
build, it doesn't bundle Python: it uses the system's Python 3 (3.11 or newer),
so the tray icon can use the desktop's own AppIndicator support (python3-gi).

| File | What it is |
|---|---|
| `linux/build_deb.py` | Builds the .deb. Run `prepare.py` first. |
| `linux/requirements-lock.txt` | The packages, exact versions with hashes. The .deb carries their wheels for Python 3.11 to 3.14, and installing checks every hash. |
| `linux/musicsync` | The `musicsync` command (`--console`, `--no-browser`). |
| `linux/musicsync.desktop` | The app menu entry. |
| `linux/postinst`, `postrm`, `triggers` | Set up `/opt/musicsync/venv` from the bundled wheels when installed, again whenever the system's Python changes (a release upgrade), and remove it when uninstalled. |
| `linux/update-helper` | Installs an update. MusicSync runs it through `pkexec`, which asks for the password; it re-checks the download's SHA-256 on a copy only root can write, and only installs the musicsync package. |

To build it on Linux (internet needed, to fetch the locked packages):

    python3 -m venv .venv-build && . .venv-build/bin/activate
    pip install --require-hashes -r packaging/linux/requirements-lock.txt
    python packaging/prepare.py
    python packaging/get_ffmpeg.py linux
    python packaging/linux/build_deb.py
    sudo apt install ./packaging/Output/musicsync_<version>_amd64.deb

Its SBOM: `python packaging/make_sbom.py --target linux-deb --out <file>`.
