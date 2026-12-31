# Maintainers

| Maintainer | GitHub | Role |
|---|---|---|
| Michael | [@Michael7140hz](https://github.com/Michael7140hz) | Owner and lead maintainer: reviews and merges changes, publishes releases, handles security reports |

Questions and bug reports go to the repo's
[Issues](https://github.com/Michael7140hz/SimpleMusicSyncWebApp/issues). Security problems
should be reported privately instead: see [SECURITY.md](SECURITY.md).

## What maintainers look after

- **Reviewing changes.** Every change goes through a pull request, including the
  maintainer's own when practical. Check it runs from source (`start-console.bat`)
  and that the installer build on GitHub passes, including its self-test.
- **Releases.** See "Making a release" below. Installed copies update themselves
  from the repo's latest release, so a release reaches users within a day.
- **Dependencies.** Keep the pinned versions current and free of known
  vulnerabilities (see "Dependencies").
- **The changelog.** Every user-visible change gets a line in
  [CHANGELOG.md](CHANGELOG.md) under the version it ships in.

## Making a release

1. Set `VERSION` at the top of `server.py`. Versions are
   **major.minor.patch**: patch for fixes, minor for new features, major for
   changes that need users to do something.
2. Add a `## [x.y.z] - date` section at the top of `CHANGELOG.md`. It becomes the
   release's notes on GitHub and the "what's new" text MusicSync shows before
   updating.
3. Commit, then create the release with the tag `vx.y.z` (Releases > Draft a new
   release > Create new tag on publish). The tag must match `VERSION`.
4. The **Build installers** workflow builds and checks the Windows installer
   and the Linux .deb, then attaches four files to the release, in about 5
   minutes: `MusicSync-Setup-x.y.z.exe`, `musicsync_x.y.z_amd64.deb` and each
   one's SBOM (`MusicSync-x.y.z.sbom.cdx.json`, `musicsync-x.y.z-linux.sbom.cdx.json`).
5. Check the release page has all four files. Installed copies offer the update
   within a day, or at once with **Check now**.

Details of the build are in [packaging/README.md](packaging/README.md).

## Dependencies

- `requirements.txt` and `requirements-convert.txt` give the minimum versions
  for running from source. `packaging/requirements-lock.txt` pins the exact
  versions the installer is built with, so every build of a version is the
  same and its SBOM is exact.
- The `wheels` folder holds the packages for installing offline (see
  `get-packages.bat`). Refresh it when the pinned versions change.
- The minimums in `requirements.txt` are the first versions without known
  security problems (for example Werkzeug 3.1.9 and Pillow 13.0). Raise them
  when a fix comes out.
- **Updating the lock file.** It is hash-checked (`pip install
  --require-hashes`), so it is regenerated rather than edited by hand, for
  Windows and the Python the build uses:

  ```
  pip install uv
  uv pip compile requirements.txt packaging/requirements-build.txt ^
     --python-platform x86_64-pc-windows-msvc --python-version 3.13 ^
     --generate-hashes --no-header --annotation-style line -o packaging/requirements-lock.txt
  ```

  Add `--upgrade-package <name>` to move one package to its newest version.
  The Linux .deb has its own lock file, for any Python from 3.11 up:

  ```
  uv pip compile requirements.txt --python-platform x86_64-manylinux_2_28 --python-version 3.11 ^
     --generate-hashes --no-header --annotation-style line -o packaging/linux/requirements-lock.txt
  ```
- **FFmpeg** isn't a Python package: `packaging/get_ffmpeg.py` downloads BtbN's
  static build of the FFmpeg series named in its `SERIES` (with `MIN_VERSION`
  as a floor), checking BtbN's SHA-256. When FFmpeg publishes a new series or a
  security release (https://ffmpeg.org/download.html), check BtbN builds it,
  then raise `SERIES`/`MIN_VERSION`. Dependabot doesn't watch FFmpeg, so look at
  the FFmpeg news when you release.
- **Dependabot** (`.github/dependabot.yml`) opens pull requests each week when
  a package or a GitHub Action has a new version, and at once for a security
  fix. Before merging one for a pip package, regenerate the lock file in the
  same pull request.
- The **Security check** workflow runs `pip-audit` on the lock files and CodeQL
  on MusicSync's own Python and JavaScript, on every push, every pull request
  and every Monday. It fails when a locked package has a known vulnerability;
  CodeQL's findings are under the repo's Security tab. The installer build runs
  `pip-audit` too and stops rather than ship a known-vulnerable package.
- **Known exceptions.** `pip-audit` skips CVE-2026-137940 (`--ignore-vuln` in both
  workflows): a crash in Pillow's `ImageMath`, which MusicSync never uses, with no
  fixed Pillow released yet (December 2026). When Dependabot offers the fixed Pillow,
  merge it, regenerate both lock files (above) and delete the `--ignore-vuln` parts.
  Add an exception only for a CVE in code MusicSync doesn't use, with a note why.
- `sbom.cdx.json` at the top of the repo describes the current version: what's
  bundled, with versions, licences and sources. Regenerate it after changing
  dependencies: `python packaging/make_sbom.py` (in an environment with the
  locked packages installed, after a build so it finds `ffmpeg.exe`). Each
  release also gets its own SBOM from the build.

## Licences

MusicSync is GPL-3.0. Everything it bundles is compatible, and the SBOM lists
each part's licence. One part needs care when distributing: **FFmpeg** (bundled
as `ffmpeg.exe`) is a GPL-3.0 build from gyan.dev. Its source is linked from
https://www.gyan.dev/ffmpeg/builds/, and that link must stay in the SBOM and
README.

## Becoming a maintainer

Someone who has contributed for a while and wants to help can be added by the
owner: add them to the table above in a pull request, and give them write
access to the repo.
