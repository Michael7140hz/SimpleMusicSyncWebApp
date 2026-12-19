# Security

## Reporting a problem

Please report security problems **privately**, not in a public issue: on GitHub, open the
repo's **Security** tab and choose **Report a vulnerability**
(https://github.com/Michael7140hz/SimpleMusicSyncWebApp/security/advisories/new).

Say what you found, which version, and how to reproduce it. You'll get a reply within a
week. A fix goes out as a new release, which installed copies offer within a day, and the
report is credited in the release notes unless you'd rather not be named.

## Supported versions

Only the latest release gets fixes. MusicSync updates itself, so keeping it current
is one click.

## How MusicSync is built to be safe

- **It only listens to this computer.** The server binds to `127.0.0.1` and answers
  only requests addressed to `127.0.0.1` or `localhost` (which stops DNS rebinding).
- **Other web pages can't drive it.** Requests that a browser marks as coming from
  another site are refused, GETs included. Changes also need a custom header and,
  when the browser sends one, MusicSync's own `Origin`. The page can't be framed
  (`X-Frame-Options: DENY`, `frame-ancestors 'none'`), and its songs and covers
  can't be embedded elsewhere (`Cross-Origin-Resource-Policy: same-origin`).
- **Song tags are treated as untrusted.** Everything from a file's tags is escaped
  before it is shown.
- **Updates are verified.** The installer is downloaded over HTTPS from the repo's
  GitHub releases and is only run if its SHA-256 matches the checksum GitHub lists
  for it.
  On Linux, the root-owned `/opt/musicsync/update-helper` (run through `pkexec`,
  after the password prompt) copies the .deb where only root can write, checks
  its SHA-256 again and only installs the `musicsync` package, so the file can't
  be swapped between the check and the install.
- **Its parts are known.** Each release has a CycloneDX SBOM, the installer is built
  from hash-pinned packages, and `pip-audit` and CodeQL run on every change and
  weekly (see MAINTAINERS.md).

## Out of scope

- Someone who can already run programs as you on your computer: they can do anything
  MusicSync can.
- Problems in a crafted media file decoded by FFmpeg or Pillow are fixed by updating
  those parts. Report them upstream too.
