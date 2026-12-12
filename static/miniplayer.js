"use strict";
// =====================================================================
// Mini player: pops the player out into a small always-on-top window
// (Document Picture-in-Picture, Chrome and Edge 116+), so you can control
// the music while using other sites or apps. The music keeps playing in the
// MusicSync tab; closing that tab closes the mini player too.
// Opened from the player bar, Theater mode, or with the M key.
// The buttons are hidden in browsers that can't do this (Firefox, Safari).
// =====================================================================
(() => {
  const supported = "documentPictureInPicture" in window && window.isSecureContext;
  const buttons = [$("#pipBtn"), $("#thPip")].filter(Boolean);
  const audioEl = $("#audio");
  let pip = null, ui = null, artId = null, dragging = false;

  for (const b of buttons) b.hidden = !supported;
  if (!supported) return;

  const ICONS = {
    play: '<path class="fill" d="M8 5v14l11-7z"/>',
    pause: '<path class="fill" d="M7 5h4v14H7zM13 5h4v14h-4z"/>',
    prev: '<path class="fill" d="M11.5 6v12L3.5 12zM20.5 6v12l-8-6z"/>',
    next: '<path class="fill" d="M12.5 6v12l8-6zM3.5 6v12l8-6z"/>',
    repeat: '<path d="M4 11V9a3 3 0 0 1 3-3h12M16 3l3 3-3 3M20 13v2a3 3 0 0 1-3 3H5M8 21l-3-3 3-3"/>',
    shuffle: '<path d="M3 7h3.5c2 0 3.2 1 4.3 2.7l2.4 4.6C14.3 16 15.5 17 17.5 17H21M3 17h3.5c1.4 0 2.4-.5 3.3-1.4M14.2 8.4C15.1 7.5 16.1 7 17.5 7H21M18 4l3 3-3 3M18 14l3 3-3 3"/>',
    device: '<rect x="7" y="3" width="10" height="18" rx="2"/><path d="M11 18h2"/>',
  };
  const svg = (name) => `<svg viewBox="0 0 24 24" aria-hidden="true">${ICONS[name]}</svg>`;

  // Styles for the mini player's own window (it doesn't share the page's stylesheet).
  const CSS = `
  @font-face { font-family: "Brand Segoe"; font-weight: 300;
    src: local("Segoe UI Light"), local("SegoeUI-Light"), url("${location.origin}/static/fonts/Selawik-Light.woff2") format("woff2"); }
  @font-face { font-family: "Brand Segoe"; font-weight: 400;
    src: local("Segoe UI"), local("SegoeUI"), url("${location.origin}/static/fonts/Selawik-Regular.woff2") format("woff2"); }
  @font-face { font-family: "Brand Segoe"; font-weight: 700;
    src: local("Segoe UI Bold"), local("SegoeUI-Bold"), url("${location.origin}/static/fonts/Selawik-Bold.woff2") format("woff2"); }
  :root { color-scheme: dark; --orange: #F58113; --magenta: #EC008C; --magenta-text: #FF5DB8; }
  * { box-sizing: border-box; }
  html, body { margin: 0; height: 100%; overflow: hidden; }
  body {
    font-family: "Brand Segoe", "Segoe UI", Selawik, system-ui, sans-serif; color: #fff;
    background: #1C191A; user-select: none; -webkit-user-select: none;
  }
  .bg { position: fixed; inset: -40px; background: center / cover no-repeat; filter: blur(28px) saturate(1.3);
        opacity: .55; transform: scale(1.1); transition: background-image .4s; }
  .shade { position: fixed; inset: 0; background: linear-gradient(180deg, rgb(28 25 26 / .35), rgb(28 25 26 / .9) 70%); }
  .wrap { position: relative; height: 100%; display: grid; gap: 10px; padding: 14px;
          grid-template-rows: minmax(0, 1fr) auto auto auto; justify-items: center; }
  .energy { position: fixed; top: 0; left: 0; width: 100%; height: 3px; background: linear-gradient(90deg, var(--orange), var(--magenta)); }
  .cover { position: relative; height: 100%; max-height: 100%; aspect-ratio: 1; max-width: 100%; min-height: 0;
           border-radius: 2px; overflow: hidden; background: linear-gradient(135deg, var(--orange), var(--magenta));
           box-shadow: 0 8px 28px rgb(0 0 0 / .45); }
  .cover img { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; }
  .cover img[hidden] { display: none; }
  .cover .letter { position: absolute; inset: 0; display: grid; place-items: center; font-weight: 300;
                   font-size: clamp(40px, 22vmin, 120px); color: rgb(255 255 255 / .9); }
  .meta { width: 100%; text-align: center; min-width: 0; }
  .artist { font-size: 11px; font-weight: 700; letter-spacing: .06em; text-transform: uppercase; color: rgb(255 255 255 / .7);
            white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .title { font-size: 22px; font-weight: 300; line-height: 1.2; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .seek { width: 100%; display: grid; grid-template-columns: auto 1fr auto; gap: 8px; align-items: center;
          font-size: 11px; color: rgb(255 255 255 / .7); font-variant-numeric: tabular-nums; }
  input[type=range] { -webkit-appearance: none; appearance: none; width: 100%; height: 16px; background: transparent; margin: 0; cursor: pointer; }
  input[type=range]::-webkit-slider-runnable-track { height: 4px; border-radius: 2px;
    background: linear-gradient(90deg, var(--orange), var(--magenta)) 0 / var(--p, 0%) 100% no-repeat, rgb(255 255 255 / .22); }
  input[type=range]::-webkit-slider-thumb { -webkit-appearance: none; width: 12px; height: 12px; margin-top: -4px; border-radius: 50%;
    background: #fff; border: 0; }
  input[type=range]:focus-visible { outline: 2px solid var(--magenta-text); outline-offset: 2px; }
  .controls { display: flex; align-items: center; justify-content: center; gap: 6px; }
  button { font: inherit; color: inherit; cursor: pointer; border: 0; background: none; padding: 0;
           display: inline-grid; place-items: center; border-radius: 50%; }
  button:focus-visible { outline: 2px solid var(--magenta-text); outline-offset: 2px; }
  button svg { fill: none; stroke: currentColor; stroke-width: 2; stroke-linecap: round; stroke-linejoin: round; }
  button svg .fill { fill: currentColor; stroke: none; }
  .ring { width: 36px; height: 36px; border: 2px solid rgb(255 255 255 / .85); }
  .ring svg { width: 14px; height: 14px; }
  .ring.play { width: 46px; height: 46px; }
  .ring.play svg { width: 18px; height: 18px; }
  .ring:hover { background: rgb(255 255 255 / .12); }
  .mode { width: 32px; height: 32px; color: rgb(255 255 255 / .65); position: relative; }
  .mode svg { width: 18px; height: 18px; }
  .mode:hover { color: #fff; }
  .mode[aria-pressed="true"] { color: var(--magenta-text); }
  .mode[aria-pressed="true"]::after { content: ""; position: absolute; bottom: 1px; left: 50%; width: 4px; height: 4px;
    margin-left: -2px; border-radius: 50%; background: currentColor; }
  .mode:disabled { opacity: .35; cursor: default; }

  /* Wide and short (dragged out sideways): cover on the left, everything else beside it. */
  @media (min-aspect-ratio: 8/5) {
    .wrap { grid-template-columns: auto minmax(0, 1fr); grid-template-rows: auto auto auto; align-content: center;
            justify-items: stretch; column-gap: 14px; }
    .cover { grid-row: 1 / span 3; height: calc(100vh - 28px); width: auto; }
    .meta { text-align: left; }
    .controls { justify-content: flex-start; }
  }
  /* Very small: just the buttons and the song. */
  @media (max-height: 210px) and (max-aspect-ratio: 8/5) {
    .cover { display: none; }
    .wrap { grid-template-rows: auto auto auto; align-content: center; }
  }`;

  const HTML = `
    <div class="bg" id="bg"></div><div class="shade"></div><div class="energy"></div>
    <div class="wrap">
      <div class="cover" id="cover"><span class="letter" id="letter"></span><img id="art" alt="" hidden></div>
      <div class="meta"><div class="artist" id="artist"></div><div class="title" id="title"></div></div>
      <div class="seek"><span id="elapsed">0:00</span>
        <input type="range" id="seek" min="0" max="0" step="0.1" value="0" aria-label="Position">
        <span id="remain">-0:00</span></div>
      <div class="controls">
        <button class="mode" id="repeat" aria-pressed="false">${svg("repeat")}</button>
        <button class="ring" id="prev" title="Previous (←)" aria-label="Previous">${svg("prev")}</button>
        <button class="ring play" id="play" title="Play / pause (Space)" aria-label="Play">${svg("play")}</button>
        <button class="ring" id="next" title="Next (→)" aria-label="Next">${svg("next")}</button>
        <button class="mode" id="shuffle" aria-pressed="false">${svg("shuffle")}</button>
        <button class="mode" id="synced" aria-pressed="false">${svg("device")}</button>
      </div>
    </div>`;

  // ---------------------------------------------------------------
  // Keeping it up to date
  // ---------------------------------------------------------------
  function updateSong() {
    if (!ui) return;
    const t = player.current;
    const playing = player.state === "playing";
    ui.play.innerHTML = svg(playing ? "pause" : "play");
    ui.play.setAttribute("aria-label", playing ? "Pause" : "Play");
    ui.artist.textContent = t ? (t.artist || "Unknown artist") : "MusicSync";
    ui.title.textContent = t ? t.title : "Nothing playing";
    ui.doc.title = t ? `${t.title} - MusicSync` : "MusicSync";
    ui.letter.textContent = t ? ((t.album || t.title || "?").trim()[0] || "?").toUpperCase() : "♪";
    const canTick = !!(t && !t.other && state.device);
    ui.synced.disabled = !canTick;
    ui.synced.setAttribute("aria-pressed", String(!!(t && t.selected && !t.other)));
    ui.synced.title = !t ? "Keep on device" : t.other ? "Not in your music folders" : !state.device
      ? "Choose a device in MusicSync first" : t.selected ? "On your device list (click to untick)" : "Keep on device (ticks Sync)";
    ui.synced.setAttribute("aria-label", ui.synced.title);
    for (const b of [ui.prev, ui.next]) b.disabled = !t;
    const id = t ? t.id : null;
    if (id !== artId) {
      artId = id;
      ui.art.hidden = true;
      ui.bg.style.backgroundImage = "";
      if (t) ui.art.src = `${location.origin}/api/art/${t.id}?size=large`;
      else ui.art.removeAttribute("src");
    }
    updateModes();
    updateProgress();
  }

  function updateModes() {
    if (!ui) return;
    for (const [mine, theirs] of [[ui.repeat, $("#repeatBtn")], [ui.shuffle, $("#shuffleBtn")]]) {
      mine.setAttribute("aria-pressed", theirs.getAttribute("aria-pressed") || "false");
      mine.title = theirs.title;
      mine.setAttribute("aria-label", theirs.title);
    }
  }

  function updateProgress() {
    if (!ui || dragging) return;
    const t = player.current;
    const dur = isFinite(audioEl.duration) && audioEl.duration ? audioEl.duration : (t ? t.duration || 0 : 0);
    const pos = t ? audioEl.currentTime || 0 : 0;
    ui.seek.max = String(dur || 0);
    ui.seek.value = String(pos);
    ui.seek.style.setProperty("--p", dur ? `${(pos / dur) * 100}%` : "0%");
    ui.elapsed.textContent = fmtTime(pos);
    ui.remain.textContent = "-" + fmtTime(Math.max(0, dur - pos));
  }

  // ---------------------------------------------------------------
  // Opening and closing
  // ---------------------------------------------------------------
  async function open() {
    if (pip) { pip.close(); return; }
    let size = { width: 320, height: 430 };
    try { Object.assign(size, JSON.parse(loadPref("musicsync.miniSize", "{}"))); } catch { /* default size */ }
    try {
      pip = await documentPictureInPicture.requestWindow({ width: size.width, height: size.height });
    } catch (err) {
      message("Couldn't open the mini player", err.message || String(err));
      return;
    }
    const doc = pip.document;
    doc.title = "MusicSync";
    const style = doc.createElement("style");
    style.textContent = CSS;
    doc.head.append(style);
    doc.body.innerHTML = HTML;
    const g = (id) => doc.getElementById(id);
    ui = { doc, bg: g("bg"), cover: g("cover"), art: g("art"), letter: g("letter"), artist: g("artist"), title: g("title"),
           seek: g("seek"), elapsed: g("elapsed"), remain: g("remain"), play: g("play"), prev: g("prev"), next: g("next"),
           repeat: g("repeat"), shuffle: g("shuffle"), synced: g("synced") };

    ui.art.addEventListener("load", () => { ui.art.hidden = false; ui.bg.style.backgroundImage = `url("${ui.art.src}")`; });
    ui.art.addEventListener("error", () => { ui.art.hidden = true; });
    ui.play.addEventListener("click", () => $("#playBtn").click());
    ui.prev.addEventListener("click", () => player.previous());
    ui.next.addEventListener("click", () => player.next());
    ui.repeat.addEventListener("click", () => { $("#repeatBtn").click(); updateModes(); });
    ui.shuffle.addEventListener("click", () => { $("#shuffleBtn").click(); updateModes(); });
    ui.synced.addEventListener("click", () => {
      const t = player.current;
      if (t && !t.other) { setChecked([t.id], !t.selected); updateSong(); }   // same as ticking Sync
    });
    ui.seek.addEventListener("input", () => {
      dragging = true;
      const v = +ui.seek.value, max = +ui.seek.max || 0;
      ui.seek.style.setProperty("--p", max ? `${(v / max) * 100}%` : "0%");
      ui.elapsed.textContent = fmtTime(v);
    });
    ui.seek.addEventListener("change", () => {
      dragging = false;
      if (player.current) audioEl.currentTime = +ui.seek.value;
    });
    doc.addEventListener("keydown", (e) => {
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      const onButton = e.target.matches("button");
      if (e.key === " " && !onButton) { e.preventDefault(); $("#playBtn").click(); }
      else if (e.key === "ArrowRight" && !e.target.matches("input")) { e.preventDefault(); player.next(); }
      else if (e.key === "ArrowLeft" && !e.target.matches("input")) { e.preventDefault(); player.previous(); }
    });
    pip.addEventListener("resize", () => {
      savePref("musicsync.miniSize", JSON.stringify({ width: pip.innerWidth, height: pip.innerHeight }));
    });
    pip.addEventListener("pagehide", () => {
      pip = null; ui = null; artId = null; dragging = false;
      for (const b of buttons) b.setAttribute("aria-pressed", "false");
    });
    for (const b of buttons) b.setAttribute("aria-pressed", "true");
    updateSong();
  }

  for (const b of buttons) b.addEventListener("click", open);

  // M opens or closes it, from the library or Theater mode.
  document.addEventListener("keydown", (e) => {
    if (e.ctrlKey || e.metaKey || e.altKey || (e.key !== "m" && e.key !== "M")) return;
    if (e.target.matches("input:not([type=range]):not([type=checkbox]), textarea, select") || document.querySelector("dialog[open]")) return;
    e.preventDefault();
    open();
  });

  // Follow the main player.
  const before = player.onchange;
  player.onchange = () => { before(); updateSong(); };
  for (const ev of ["play", "pause", "timeupdate", "durationchange", "seeked", "emptied"]) {
    audioEl.addEventListener(ev, () => (ev === "timeupdate" ? updateProgress() : updateSong()));
  }
  new MutationObserver(updateModes).observe($("#repeatBtn"), { attributes: true });
  new MutationObserver(updateModes).observe($("#shuffleBtn"), { attributes: true });
})();
