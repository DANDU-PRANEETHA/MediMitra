"use strict";
// MediMitra Voice: hands-free voice conversation with an animated orb.
// Flow: tap -> listen (voice activity detection) -> send WAV -> Sarvam STT -> safety -> Gemini -> Sarvam TTS -> play -> listen again.

const $ = (id) => document.getElementById(id);
const DEBUG = new URLSearchParams(location.search).has("debug");
const IOS = /iP(hone|ad|od)/.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);

const S = {
  sid: localGet("mm.sid"), lang: localGet("mm.lang") || "auto", voice: localGet("mm.voice") === "male" ? "male" : "female", live: false, state: "idle",
  loc: null, place: localGet("mm.place") || "", country: localGet("mm.country") || "", regions: {}, radius: Number(localGet("mm.radius") || 25),
  ctx: null, stream: null, node: null, source: null, analyser: null, audioEl: null, elSource: null,
  vad: null, level: 0, busy: false, lastFrame: 0, watchdog: null, stopWait: null,
  epoch: 0, abort: null, cancel: null,
};
// A request with no answer after SLOW_MS shows the call strip and can be cancelled; GIVE_UP_MS ends it.
const SLOW_MS = 12000, GIVE_UP_MS = 60000, PATIENCE_MS = 5000;
const STATUS = {
  idle: "Tap the circle and ask your health question",
  listening: "Listening… మాట్లాడండి",
  thinking: "Thinking…",
  speaking: "Speaking… tap to interrupt",
  emergency: "Emergency – call your emergency number now",
};
// Voice activity detection tuning (seconds / RMS).
const VAD = { minThresh: 0.006, floorMult: 2.6, startAfter: 0.12, endSilence: 1.1, maxUtterance: 30,
  minSpeech: 0.35, nudgeAfter: 10, pauseAfter: 45, preRoll: 0.4 };

function localGet(k) { try { return localStorage.getItem(k); } catch { return null; } }
function localSet(k, v) { try { if (v == null || v === "") localStorage.removeItem(k); else localStorage.setItem(k, v); } catch { /* private mode */ } }
// ---------- country (emergency numbers, units) ----------
// Fallback used until /api/regions loads or if it fails: never guess a number.
const INTL = { code: "INTL", name: "Other country", configured: false, distance_unit: "km", resources: [], timezones: [] };
const region = () => S.regions[S.country] || S.regions.INTL || INTL;
const emergencyOf = (r) => (r.resources || []).find((x) => x.kind === "emergency");
function suggestCountry() {
  let tz = ""; try { tz = Intl.DateTimeFormat().resolvedOptions().timeZone || ""; } catch { /* old browser */ }
  const hit = Object.values(S.regions).find((r) => (r.timezones || []).includes(tz));
  return hit ? hit.code : "INTL";
}
function setCountry(code, why) {
  S.country = S.regions[code] ? code : "INTL"; S.countryWhy = why;
  if (why !== "timezone") localSet("mm.country", S.country);
  renderRegion();
}
function renderRegion() {
  const r = region(), e = emergencyOf(r);
  const line = $("fine-emergency"), sos = $("consent-sos");
  line.replaceChildren(); sos.replaceChildren();
  if (e) {
    line.append("Emergency? Call ", el("a", { href: "tel:" + e.number, text: e.number }));
    for (const x of r.resources.filter((x) => x.kind !== "emergency"))
      line.append(" · ", el("a", { href: "tel:" + x.number, title: x.purpose, text: x.label }));
    sos.append(el("a", { class: "call sos", href: "tel:" + e.number }, `📞 Emergency? Call ${e.number} now`));
  } else {
    line.append("Emergency? Call your local emergency number");
    sos.append(el("p", { class: "call sos", text: "Emergency? Call your local emergency number now" }));
  }
  $("sos-calls").replaceChildren(...(e ?
    [e, ...r.resources.filter((x) => x !== e)].map((x, i) =>
      el("a", { class: "call" + (i ? " alt" : ""), href: "tel:" + x.number, title: x.purpose }, "📞 " + (i ? x.label : x.number))) :
    [el("p", { class: "call", text: "Call your local emergency number" })]));
  const sel = $("loc-country"); if (sel) sel.value = r.code;
  $("country-note").textContent = r.configured ?
    `Emergency numbers for ${r.name}${S.countryWhy === "timezone" ? " (guessed from your device time zone – change if wrong)" : ""}.` :
    "We have no verified emergency numbers for your country yet. In an emergency call your local emergency number.";
}
async function loadRegions() {
  try {
    const { regions } = await api("/api/regions");
    S.regions = Object.fromEntries(regions.map((r) => [r.code, r]));
  } catch { S.regions = { INTL }; }
  const sel = $("loc-country");
  sel.replaceChildren(...Object.values(S.regions).map((r) => el("option", { value: r.code, text: r.name })));
  if (S.country && S.regions[S.country]) setCountry(S.country, "saved"); else setCountry(suggestCountry(), "timezone");
}
// A place saved before country support (or by an older version) has no saved country: the time-zone guess could then
// show another country's emergency numbers next to it. Resolve the place once and take the country from it.
async function syncCountryWithPlace() {
  if (!S.place || localGet("mm.country") || S.countryWhy !== "timezone") return;
  try {
    const r = await api("/api/locate", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ query: S.place }) });
    if (r && r.region) setCountry(r.region, "manual");
  } catch { /* not consented yet, offline or not found: keep the guess, the location dialog lets people fix it */ }
}
const distance = (km) => region().distance_unit === "mi" ? `${(km * 0.621371).toFixed(1)} mi` : `${km} km`;
const radiusLabel = (km) => region().distance_unit === "mi" ? `${Math.round(km * 0.621371)} mi` : `${km} km`;

// Identity lives in an HttpOnly cookie set by the server; this script never sees it.
localSet("mm.device", "");  // remove the old browser-visible id from earlier versions

function el(tag, attrs = {}, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") e.className = v; else if (k === "text") e.textContent = v;
    else if (k.startsWith("on")) e.addEventListener(k.slice(2), v); else if (v != null && v !== false) e.setAttribute(k, v);
  }
  for (const c of kids) if (c != null) e.append(c);
  return e;
}

// Set a line of text and, when it has changed, let it fade in (class "fresh", restarted each time).
// The language of a piece of text, from its script, so a screen reader speaks Telugu with a Telugu voice.
function textLang(text) {
  if (/[\u0C00-\u0C7F]/.test(text)) return "te";
  if (/[\u0900-\u097F]/.test(text)) return "hi";
  return "en";
}

function swapText(id, text) {
  const e = $(id);
  if (e.textContent === text) return;
  e.textContent = text;
  e.setAttribute("lang", textLang(text));
  e.classList.remove("fresh");
  if (text) { void e.offsetWidth; e.classList.add("fresh"); }
}

const BUZZ = { listening: 12, speaking: 8, emergency: [60, 40, 60] };
function setState(st, statusText) {
  if (st !== S.state && BUZZ[st] && navigator.vibrate && !matchMedia("(prefers-reduced-motion: reduce)").matches) navigator.vibrate(BUZZ[st]);
  S.state = st;
  document.body.dataset.state = st;
  document.body.classList.toggle("live", S.live);
  swapText("status", statusText || STATUS[st]);
  $("talk-label").textContent = S.live ? "Stop" : "Talk";
  $("orb").setAttribute("aria-label", S.live ? (st === "speaking" ? "Interrupt" : "Stop conversation") : "Tap to talk");
}

let orbErrTimer;
// Visual-only: briefly mutes and nudges the orb when something fails; the voice state itself is unchanged.
function orbError() {
  document.body.classList.add("orb-error");
  clearTimeout(orbErrTimer); orbErrTimer = setTimeout(() => document.body.classList.remove("orb-error"), 2500);
}

let toastTimer;
function toast(msg) {
  const t = $("toast"); t.textContent = msg; t.hidden = false;
  clearTimeout(toastTimer); toastTimer = setTimeout(() => { t.hidden = true; }, 5000);
}

function setSid(sid) { S.sid = sid; localSet("mm.sid", sid); }

// ---------- audio plumbing ----------
async function ensureAudio() {
  if (!S.ctx) {
    S.ctx = new (window.AudioContext || window.webkitAudioContext)();
    S.analyser = S.ctx.createAnalyser(); S.analyser.fftSize = 512;
    S.analyser.connect(S.ctx.destination);
    requestAnimationFrame(levelLoop);
  }
  // iOS reports "interrupted" (calls, other apps), others "suspended": resume both.
  if (S.ctx.state !== "running") { try { await S.ctx.resume(); } catch { /* resumes on next gesture */ } }
}

// Call inside a tap: lets later answers play on iOS/Safari without another tap.
function unlockPlayback() {
  if (!S.audioEl) {
    S.audioEl = new Audio(); S.audioEl.playsInline = true; S.audioEl.preload = "auto";
    S.audioEl.setAttribute("playsinline", "");
  }
  if (S.unlocked) return;
  S.unlocked = true;
  S.audioEl.src = URL.createObjectURL(encodeWav([new Float32Array(1600)], 16000, 16000));
  S.audioEl.play().catch(() => { S.unlocked = false; });
}

const levelBuf = new Float32Array(512);
function levelLoop() {
  let target = 0;
  if (S.state === "speaking" || S.state === "emergency") {
    if (S.elSource || S.playingNode) {
      S.analyser.getFloatTimeDomainData(levelBuf);
      let sum = 0; for (let i = 0; i < levelBuf.length; i++) sum += levelBuf[i] * levelBuf[i];
      target = Math.min(1, Math.sqrt(sum / levelBuf.length) * 5);
    } else if (S.audioEl && !S.audioEl.paused) { // iOS path: no analyser, gentle synthetic pulse
      const t = performance.now() / 1000;
      target = 0.25 + 0.2 * Math.abs(Math.sin(t * 7.3)) * Math.abs(Math.sin(t * 2.1));
    }
  } else if (S.state === "listening") {
    target = Math.min(1, S.level * 9);
  }
  S.smooth = (S.smooth || 0) * 0.75 + target * 0.25;
  document.documentElement.style.setProperty("--lvl", S.smooth.toFixed(3));
  requestAnimationFrame(levelLoop);
}

async function startMic() {
  if (S.stream) return;
  if (!window.isSecureContext) throw new Error("insecure");
  const stream = window.__mmTestStream || await navigator.mediaDevices.getUserMedia({
    audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 },
  });
  S.stream = stream;
  if (!S.workletLoaded) { await S.ctx.audioWorklet.addModule("/static/recorder-worklet.js"); S.workletLoaded = true; }
  S.source = S.ctx.createMediaStreamSource(stream);
  S.node = new AudioWorkletNode(S.ctx, "mic-tap");
  S.node.port.onmessage = (e) => onFrame(e.data);
  S.source.connect(S.node);
}

function stopMic() {
  try { S.source && S.source.disconnect(); S.node && S.node.disconnect(); } catch { /* already gone */ }
  if (S.stream && !window.__mmTestStream) S.stream.getTracks().forEach((t) => t.stop());
  S.stream = S.node = S.source = null; S.level = 0;
}

// ---------- voice activity detection ----------
function resetVad() {
  const sr = S.ctx.sampleRate;
  S.vad = { sr, floor: 0.003, inSpeech: false, chunks: [], pre: [], preLen: 0, preMax: sr * VAD.preRoll,
            voiced: 0, silentFor: 0, heard: 0, started: performance.now(), nudged: false };
  S.lastFrame = performance.now();
  startWatchdog();
}

function onFrame(f) {
  S.lastFrame = performance.now();
  let sum = 0; for (let i = 0; i < f.length; i++) sum += f[i] * f[i];
  const rms = Math.sqrt(sum / f.length);
  S.level = rms;
  if (S.state !== "listening" || !S.vad) return;
  const v = S.vad, dt = f.length / v.sr;
  const thresh = Math.max(VAD.minThresh, v.floor * VAD.floorMult);
  if (DEBUG) showDebug(rms, thresh, v);
  if (!v.inSpeech) {
    v.floor = v.floor * 0.98 + Math.min(rms, 0.03) * 0.02;
    v.pre.push(f); v.preLen += f.length;
    while (v.preLen > v.preMax) v.preLen -= v.pre.shift().length;
    // Count voiced time, but let short dips between syllables only slow it down instead of resetting it.
    v.voiced = rms > thresh ? v.voiced + dt : Math.max(0, v.voiced - dt * 0.5);
    if (v.voiced > VAD.startAfter) { v.inSpeech = true; v.chunks = v.pre.slice(); v.heard = 0; return; }
    const waited = (performance.now() - v.started) / 1000;
    if (waited > VAD.pauseAfter) pauseConversation("Paused – tap the circle when you are ready to talk.");
    else if (waited > VAD.nudgeAfter && !v.nudged) { v.nudged = true; swapText("status", "Still listening… take your time"); }
    return;
  }
  v.chunks.push(f); v.heard += dt;
  v.silentFor = rms < thresh * 0.8 ? v.silentFor + dt : 0;
  if (v.silentFor > VAD.endSilence || v.heard > VAD.maxUtterance) finishUtterance();
}

let dbgAt = 0;
function showDebug(rms, thresh, v) {
  if (performance.now() - dbgAt < 150) return; dbgAt = performance.now();
  $("hint").textContent = `rms ${rms.toFixed(4)} · thresh ${thresh.toFixed(4)} · floor ${v.floor.toFixed(4)} · ${v.inSpeech ? "SPEECH" : "waiting"} · sr ${v.sr}`;
}

// If the microphone stops delivering audio (device unplugged, OS interruption), say so instead of waiting forever.
function startWatchdog() {
  clearInterval(S.watchdog);
  S.watchdog = setInterval(async () => {
    if (S.state !== "listening") { clearInterval(S.watchdog); return; }
    const gap = performance.now() - S.lastFrame;
    if (gap > 2500) await ensureAudio();
    if (gap > 6000) pauseConversation("The microphone stopped sending sound. Tap the circle to try again.");
  }, 1000);
}

function pauseConversation(msg) {
  clearInterval(S.watchdog);
  S.live = false; S.vad = null; stopMic(); setState("idle", msg);
}

function finishUtterance() {
  const v = S.vad; S.vad = null;
  if (!v || v.heard < VAD.minSpeech) { listen(); return; }
  const wav = encodeWav(v.chunks, v.sr, 16000);
  sendTurn({ audio: wav });
}

function encodeWav(chunks, inRate, outRate) {
  let len = 0; for (const c of chunks) len += c.length;
  const all = new Float32Array(len); let o = 0; for (const c of chunks) { all.set(c, o); o += c.length; }
  const ratio = inRate / outRate, n = Math.floor(len / ratio), pcm = new Int16Array(n);
  for (let i = 0; i < n; i++) {
    const a = Math.floor(i * ratio), b = Math.min(len, Math.floor((i + 1) * ratio));
    let s = 0; for (let j = a; j < b; j++) s += all[j];
    const x = Math.max(-1, Math.min(1, s / Math.max(1, b - a)));
    pcm[i] = x < 0 ? x * 0x8000 : x * 0x7fff;
  }
  const buf = new ArrayBuffer(44 + pcm.length * 2), d = new DataView(buf);
  const w = (p, s) => { for (let i = 0; i < s.length; i++) d.setUint8(p + i, s.charCodeAt(i)); };
  w(0, "RIFF"); d.setUint32(4, 36 + pcm.length * 2, true); w(8, "WAVE"); w(12, "fmt ");
  d.setUint32(16, 16, true); d.setUint16(20, 1, true); d.setUint16(22, 1, true); d.setUint32(24, outRate, true);
  d.setUint32(28, outRate * 2, true); d.setUint16(32, 2, true); d.setUint16(34, 16, true); w(36, "data");
  d.setUint32(40, pcm.length * 2, true); new Int16Array(buf, 44).set(pcm);
  return new Blob([buf], { type: "audio/wav" });
}

// ---------- call strip (a slow or failed request must never leave someone without a number) ----------
function showSos(lead) {
  $("sos-text").textContent = `${lead} If this is urgent, don't wait – call now.`;
  $("sos-strip").hidden = false;
}
const hideSos = () => { $("sos-strip").hidden = true; };

// ---------- conversation ----------
async function api(path, opts = {}) {
  const headers = { "X-MediMitra": "1", ...(opts.headers || {}) };  // CSRF guard: only this page sends it
  let r;
  try { r = await fetch(path, { credentials: "same-origin", ...opts, headers }); }
  catch (e) { if (e.name === "AbortError") throw e; throw new Error("Cannot connect to MediMitra."); }
  let data = null; try { data = await r.json(); } catch (e) { if (e.name === "AbortError") throw e; /* non-JSON */ }
  if (r.status === 403 && data && data.detail === "consent_required") {
    showConsent();
    const e = new Error("Please read and accept the notice first."); e.status = 403; throw e;
  }
  if (!r.ok) { const e = new Error((data && data.detail) || `Request failed (${r.status})`); e.status = r.status; throw e; }
  if (data === null) throw new Error("MediMitra sent a reply that could not be read.");
  return data;
}

function abortAfter(ms) { const c = new AbortController(); setTimeout(() => c.abort(), ms); return c.signal; }

// Abandon whatever is in flight: its answer, audio or error must not appear after this.
function newTurn() {
  if (S.abort) S.abort.abort();
  S.abort = S.cancel = null; S.busy = false;
  return ++S.epoch;
}

// Run a request the person is waiting for, with the slow warning, the cancel tap and the final time limit.
async function watched(request) {
  const ctl = new AbortController();
  let cancelled = false;
  const slow = setTimeout(() => {
    if (S.abort !== ctl) return;
    S.cancel = () => { cancelled = true; ctl.abort(); };
    showSos("Still working.");
    swapText("status", "Still working… tap the circle to cancel");
    $("orb").setAttribute("aria-label", "Cancel");
  }, SLOW_MS);
  const giveUp = setTimeout(() => ctl.abort(), GIVE_UP_MS);
  // Plain reassurance, not a progress report: the server does not say which stage it is in.
  const patience = setTimeout(() => {
    if (S.abort === ctl && !S.cancel && $("status").textContent === STATUS.thinking) swapText("status", "Still thinking… one moment");
  }, PATIENCE_MS);
  S.abort = ctl;
  try { return await request(ctl.signal); }
  catch (e) {
    if (e.name !== "AbortError") throw e;
    const err = new Error(cancelled ? "Cancelled." : "MediMitra took too long to answer."); err.gaveUp = true; throw err;
  } finally {
    clearTimeout(slow); clearTimeout(giveUp); clearTimeout(patience);
    if (S.abort === ctl) S.abort = S.cancel = null;
  }
}

// `speak: false` when a question is already waiting, so no greeting audio is made first.
async function ensureSession({ speak = true, signal } = {}) {
  if (S.sid) return null;
  const s = await api("/api/session", { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ language: S.lang, speak, voice: S.voice }), signal });
  setSid(s.session_id);
  return s;
}

async function listen() {
  if (!S.live) return;
  try { await startMic(); } catch (e) {
    S.live = false;
    const msg = e.message === "insecure" ? "The microphone needs a secure (https) page." :
      e.name === "NotAllowedError" ? "Microphone is blocked for this site. Allow it in the browser's site settings, or tap Type." :
      e.name === "NotFoundError" ? "No microphone found. Connect one, or tap Type." : "Could not start the microphone. Tap Type to type instead.";
    setState("idle", "Microphone not available"); toast(msg); orbError(); return;
  }
  resetVad(); setState("listening");
}

async function startConversation() {
  const turn = newTurn(); stopPlayback();
  await ensureAudio();
  S.live = true; setState("thinking", "Connecting…");
  try {
    const s = await watched((signal) => ensureSession({ signal }));
    if (turn !== S.epoch) return;
    hideSos();
    if (s) {
      swapText("cap-you", ""); swapText("cap-mitra", s.greeting);
      await speakReply(s);
      if (turn !== S.epoch) return;
    }
    await listen();
  } catch (e) {
    if (turn !== S.epoch) return;
    S.live = false; setState("idle"); toast(e.message); orbError();
    if (e.status !== 403) showSos("Could not connect.");
  }
}

function stopConversation() {
  clearInterval(S.watchdog);
  newTurn();
  S.live = false; S.vad = null; stopPlayback(); stopMic(); setState("idle");
}

function buildForm(extra) {
  const fd = new FormData();
  fd.append("session_id", S.sid); fd.append("language", S.lang); fd.append("voice", S.voice); fd.append("radius_km", String(S.radius));
  fd.append("country", region().code);
  if (S.loc) { fd.append("lat", S.loc.lat); fd.append("lng", S.loc.lng); } else if (S.place) fd.append("place", S.place);
  for (const [k, v] of Object.entries(extra)) fd.append(k, ...v);
  return fd;
}

async function sendTurn({ audio, text }) {
  if (S.busy) return;
  const turn = newTurn(); stopPlayback();
  S.busy = true; setState("thinking");
  const extra = audio ? { audio: [audio, "speech.wav"] } : { text: [text] };
  let r;
  try {
    r = await watched(async (signal) => {
      const post = () => api("/api/turn", { method: "POST", body: buildForm(extra), signal });
      await ensureSession({ speak: false, signal });
      try { return await post(); }
      catch (e) {
        if (e.status !== 404) throw e;
        setSid(null); await ensureSession({ speak: false, signal }); return post();
      }
    });
  } catch (e) {
    if (turn !== S.epoch) return;
    S.busy = false;
    toast(e.message); orbError();
    if (e.status === 403) hideSos(); else showSos("No answer from MediMitra.");
    if (S.live && !e.gaveUp && ![403, 413, 429, 503].includes(e.status)) await listen();
    else { S.live = false; stopMic(); setState("idle"); }
    return;
  }
  if (turn !== S.epoch) return;
  S.busy = false;
  await showReply(r, turn);
}

// Typed while another answer is pending. The server still answers a typed emergency and turns anything else away,
// in which case the text stays in the box.
async function sendWhileBusy(text) {
  showSos("Still waiting for the last answer.");
  if (!S.sid) return;
  let r;
  try { r = await api("/api/turn", { method: "POST", body: buildForm({ text: [text] }), signal: abortAfter(GIVE_UP_MS) }); }
  catch { return; }
  if ($("typed").value.trim() === text) $("typed").value = "";
  await showReply(r, newTurn());
}

async function showReply(r, turn) {
  hideSos();
  swapText("cap-you", r.transcript);
  swapText("cap-mitra", r.reply);
  const card = renderCards(r);
  if (r.emergency) {
    // The numbers are on screen before anything else is requested; voice and hospitals follow on their own.
    S.live = false; stopMic(); setState("emergency");
    if (r.emergency.find_hospitals) addHospitals(card);
    if (r.emergency.speak) speakEmergency(r.reply, turn); else speakReply(r, "emergency");
    return;
  }
  await speakReply(r);
  if (turn !== S.epoch) return;
  if (S.live) await listen(); else setState("idle", "Tap the circle to ask another question");
}

async function speakEmergency(text, turn) {
  let ok = false;
  try {
    const res = await fetch("/api/tts", { method: "POST", credentials: "same-origin", signal: abortAfter(15000),
      headers: { "X-MediMitra": "1", "Content-Type": "application/json" }, body: JSON.stringify({ text, voice: S.voice }) });
    if (!res.ok) throw new Error("no audio");
    const bytes = new Uint8Array(await res.arrayBuffer());
    if (turn !== S.epoch) return;
    ok = await playBytes(bytes, "audio/mpeg", "emergency");
  } catch { /* the written message is already on screen */ }
  if (turn !== S.epoch) return;
  // No toast here: the emergency card and its call button are on screen and nothing should sit over them.
  setState("emergency");
}

// Added under the emergency card, never replacing it. Dropped if the card has left the screen.
async function addHospitals(card) {
  const wait = el("p", { class: "src", text: "Looking for hospitals nearby…" });
  card.after(wait);
  const where = S.loc ? { lat: Number(S.loc.lat), lng: Number(S.loc.lng) } : { place: S.place };
  let found;
  try {
    found = doctorCard(await api("/api/doctors", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ specialty: "hospital emergency", radius_km: 20, country: region().code, ...where }),
      signal: abortAfter(30000) }));
  } catch {
    const q = "emergency hospital near " + (!S.loc && S.place ? S.place : "me");
    found = el("div", { class: "card" },
      el("p", { class: "sub", text: "Could not load nearby hospitals. Call first, or search the map." }),
      el("a", { class: "pill go", target: "_blank", rel: "noopener",
        href: "https://www.google.com/maps/search/?api=1&query=" + encodeURIComponent(q) }, "Search Google Maps"));
  }
  if (wait.isConnected) wait.replaceWith(found);
}

async function speakReply(r, st = "speaking") {
  if (!r.audio_b64) {
    if (r.voice_problem && !r.emergency) toast("Voice is unavailable right now, so the answer is shown as text.");  // never over the emergency card
    if (st === "emergency") setState("emergency");
    return;
  }
  const ok = await play(r.audio_b64, r.audio_mime || "audio/mpeg", st);
  if (!ok) { toast("Could not play the voice on this device. The answer is shown as text."); orbError(); }
}

function stopPlayback() {
  if (S.audioEl) { S.audioEl.pause(); S.audioEl.removeAttribute("src"); }
  if (S.playingNode) { try { S.playingNode.onended = null; S.playingNode.stop(); } catch { /* ended */ } S.playingNode = null; }
  if (S.stopWait) { const f = S.stopWait; S.stopWait = null; f(); }
}

const play = (b64, mime, st) => playBytes(Uint8Array.from(atob(b64), (c) => c.charCodeAt(0)), mime, st);

async function playBytes(bytes, mime, st) {
  await ensureAudio(); stopPlayback();
  // On iPhone, an open microphone routes sound to the quiet earpiece; release it while the answer plays.
  if (IOS) stopMic();
  setState(st, st === "emergency" ? STATUS.emergency : undefined);
  let ok = await playWithElement(new Blob([bytes], { type: mime }));
  if (ok === null) ok = await playWithWebAudio(bytes);
  await new Promise((r) => setTimeout(r, 200)); // let the speaker tail die before listening again
  return ok !== false;
}

// Media element playback is not muted by the iPhone silent switch and survives most autoplay rules once unlocked.
async function playWithElement(blob) {
  unlockPlayback();
  const a = S.audioEl, url = URL.createObjectURL(blob);
  if (!IOS && !S.elSource) {
    try { S.elSource = S.ctx.createMediaElementSource(a); S.elSource.connect(S.analyser); } catch { /* plays directly */ }
  }
  a.src = url;
  try { await a.play(); } catch { URL.revokeObjectURL(url); return null; }
  await new Promise((resolve) => {
    S.stopWait = resolve;
    a.onended = a.onerror = () => { if (S.stopWait === resolve) S.stopWait = null; resolve(); };
  });
  URL.revokeObjectURL(url);
  return true;
}

async function playWithWebAudio(bytes) {
  let buf;
  try { buf = await S.ctx.decodeAudioData(bytes.buffer.slice(0)); } catch { return false; }
  await new Promise((resolve) => {
    const src = S.ctx.createBufferSource(); src.buffer = buf; src.connect(S.analyser);
    src.onended = () => { if (S.playingNode === src) S.playingNode = null; resolve(); };
    S.playingNode = src; S.stopWait = resolve; src.start();
  });
  return true;
}

function onOrb() {
  unlockPlayback();
  if (S.state === "speaking") { stopPlayback(); return; }
  if (S.state === "thinking") { if (S.cancel) S.cancel(); return; }  // cancel only once it is clearly slow
  if (S.live) stopConversation(); else startConversation();
}

// ---------- quick emergency check ----------
// Four yes/no questions in big buttons. The wording comes from /static/quickcheck.json and the numbers from the person's
// region: nothing here needs the microphone, the model or any other request.
const QC = { data: null, lastFocus: null };
const QC_LOCAL = { en: "your local emergency number", te: "మీ స్థానిక అత్యవసర నంబర్", hi: "अपने स्थानीय आपातकालीन नंबर" };
const qcLangs = () => S.lang === "en-IN" ? ["en"] : S.lang === "hi-IN" ? ["hi"] : S.lang === "te-IN" ? ["te"] : ["te", "en"];
const qcFill = (s, l) => { const e = emergencyOf(region()); return s.replace("{num}", e ? e.number : QC_LOCAL[l]); };
const qcLines = (node, cls) => qcLangs().map((l) => el("p", { class: cls, lang: l, text: qcFill(node[l], l) }));

async function openQuick() {
  if (S.live) stopConversation();
  QC.lastFocus = document.activeElement;
  if (!QC.data) {
    try { const r = await fetch("/static/quickcheck.json", { credentials: "same-origin" }); QC.data = r.ok ? await r.json() : null; }
    catch { QC.data = null; }
  }
  const d = $("quick");
  if (!d.open) d.showModal();
  d.addEventListener("close", () => { if (QC.lastFocus && QC.lastFocus.focus) QC.lastFocus.focus(); }, { once: true });
  quickStep(0);
}

function quickCall() {  // only the emergency number: a mental-health line is not what someone needs in this moment
  const e = emergencyOf(region());
  return [e ? el("a", { class: "call", href: "tel:" + e.number, title: e.purpose }, "📞 " + e.number) :
    el("p", { class: "call", text: "Call your local emergency number" })];
}

function quickStep(i) {
  const d = QC.data, body = $("quick-body");
  if (!d) {  // the file could not be loaded: still give the way to call
    $("quick-title").textContent = "Emergency";
    $("quick-step").textContent = ""; $("quick-note").textContent = "";
    body.replaceChildren(el("p", { class: "quick-q", text: "If someone is in danger, call your emergency number now." }),
      el("div", { class: "call-row" }, ...quickCall()));
    return;
  }
  $("quick-title").textContent = qcLangs().map((l) => d.title[l]).join(" · ");
  $("quick-note").textContent = qcLangs().map((l) => d.source_note[l])[0];
  const q = d.questions[i];
  if (!q) {  // all four answered "no"
    $("quick-step").textContent = "";
    body.replaceChildren(...qcLines(d.none_of_these, "quick-q"), el("div", { class: "call-row" }, ...quickCall()),
      el("div", { class: "qc-actions single" }, el("button", { type: "button", class: "qc-btn", onclick: () => $("quick").close() },
        ...qcLangs().map((l) => el("span", { lang: l, text: d.back[l] })))));
    return;
  }
  $("quick-step").textContent = `${i + 1} / ${d.questions.length}`;
  const yes = el("button", { type: "button", class: "qc-btn yes", onclick: () => quickYes(q) }, ...qcLangs().map((l) => el("span", { lang: l, text: d.yes[l] })));
  const no = el("button", { type: "button", class: "qc-btn no", onclick: () => quickStep(i + 1) }, ...qcLangs().map((l) => el("span", { lang: l, text: d.no[l] })));
  body.replaceChildren(...qcLines(q.ask, "quick-q"), el("div", { class: "qc-actions" }, yes, no));
  yes.focus();
}

function quickYes(q) {
  const d = QC.data;
  $("quick-step").textContent = "";
  $("quick-body").replaceChildren(el("div", { class: "quick-alert" }, ...qcLines(d.call_now, "quick-q strong")),
    el("div", { class: "call-row" }, ...quickCall()), ...qcLines(q.first_aid, "quick-aid"));
  $("quick-body").querySelector("a.call").focus();
}

// ---------- cards ----------
function renderCards(r) {
  const box = $("cards"); box.replaceChildren();
  if (r.emergency) {
    const e = r.emergency;
    box.append(el("div", { class: "card emergency" },
      el("h3", { text: e.crisis ? "You don't have to face this alone" : "This may be an emergency" }),
      el("p", { class: "sub", text: e.reasons.join(" · ") }),
      e.numbers.length ? el("div", { class: "call-row" }, ...e.numbers.map((n, i) =>
        el("a", { class: "call" + (i ? " alt" : ""), href: "tel:" + n.tel }, "📞 " + n.label))) :
        el("p", { class: "call", text: "Call your local emergency number now. Set your country under the location button to see the number." })));
  }
  if (r.doctors) box.append(doctorCard(r.doctors));
  document.body.classList.toggle("compact", box.children.length > 0);
  // Jump, do not glide: the call buttons must be on screen at once.
  if (r.emergency) requestAnimationFrame(() => box.firstElementChild.scrollIntoView({ behavior: "instant", block: "nearest" }));
  return box.firstElementChild;
}

const RADII = [10, 25, 50, 100];
function doctorCard(d) {
  const radius = el("select", { class: "chip radius", "aria-label": "Search distance" },
    ...RADII.map((km) => el("option", { value: String(km), text: radiusLabel(km), selected: km === d.radius_km ? "" : null })));
  radius.addEventListener("change", () => researchDoctors(d, Number(radius.value), card));
  const sorted = d.places.length ? "Sorted by " + (d.places.some((p) => p.rating) ? "rating and distance" : "distance") : "No listings found";
  const card = el("div", { class: "card" },
    el("h3", { text: `${cap(d.query)} near ${short(d.near)}` }),
    el("div", { class: "card-tools" },
      el("label", { class: "sub" }, "Search within ", radius),
      el("span", { class: "sub", text: `${sorted} · straight-line distance` })));
  for (const p of d.places) {
    const acts = el("div", { class: "acts" });
    if (p.phone) acts.append(el("a", { class: "pill go", href: "tel:" + p.phone.replace(/\s+/g, "") }, "Call"));
    if (p.maps_url) acts.append(el("a", { class: "pill", href: p.maps_url, target: "_blank", rel: "noopener" }, "Directions"));
    card.append(el("div", { class: "place" },
      el("span", { class: "n", text: p.name }),
      p.rating ? el("span", { class: "rt", text: `★ ${p.rating.toFixed(1)}${p.reviews ? ` (${p.reviews})` : ""}` }) : el("span"),
      el("span", { class: "meta" }, `${distance(p.distance_km)} away`,
        p.open_now === true ? el("span", { class: "open", text: " · Open now" }) : null,
        p.open_now === false ? el("span", { class: "closed", text: " · Closed now" }) : null,
        p.address ? ` · ${p.address.split(",").slice(0, 3).join(",")}` : ""),
      acts));
  }
  card.append(el("div", { class: "acts" },
    el("a", { class: "pill go", href: d.maps_search_url, target: "_blank", rel: "noopener" }, "See all on Google Maps")));
  card.append(el("p", { class: "src", text: `Source: ${d.source}. Public listings, not endorsements. Call ahead to confirm the doctor is available.` + (d.note ? " " + d.note : "") }));
  return card;
}

async function researchDoctors(d, km, card) {
  S.radius = km; localSet("mm.radius", String(km));
  card.classList.add("loading");
  try {
    const r = await api("/api/doctors", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ specialty: d.specialty || d.query, lat: d.center.lat, lng: d.center.lng, radius_km: km, country: region().code }) });
    card.replaceWith(doctorCard({ ...r, near: d.near }));
  } catch (e) { toast(e.message); card.classList.remove("loading"); }
}
const cap = (s) => (s || "").replace(/^./, (c) => c.toUpperCase());
const short = (s) => (s || "you").split(",")[0];

// ---------- location ----------
function renderLoc() {
  const on = !!(S.loc || S.place);
  $("btn-loc").classList.toggle("on", on);
  $("loc-label").textContent = S.loc ? (S.loc.source === "gps" ? "Near me" : short(S.loc.label)) : S.place ? S.place : "Set location";
  $("loc-clear").hidden = !on;
}

function openLocation() {
  $("loc-town").value = S.loc && S.loc.source === "manual" ? S.loc.label : S.place;
  locMsg(S.loc ? (S.loc.source === "gps" ? `Location detected: ${S.loc.label || "near you"}.` : `Location entered: ${S.loc.label}.`) :
    "Used only to find doctors and hospitals near you, and to show the right emergency numbers.");
  if (!$("loc-dlg").open) $("loc-dlg").showModal();
}

function locMsg(text, kind = "") { const m = $("loc-msg"); m.textContent = text; m.dataset.kind = kind; }

const GEO_ERRORS = {
  1: "Location is blocked for this site. Allow it in your browser's site settings (lock icon next to the address), or type your town below.",
  2: "Your device could not find a location. Check that location services are on, or type your town below.",
  3: "Finding your location took too long. Try again, or type your town below.",
};

function applyPlace(r) {
  S.loc = { lat: r.lat.toFixed(5), lng: r.lng.toFixed(5), label: r.label, source: r.status === "detected" ? "gps" : "manual" };
  S.place = r.status === "detected" ? "" : r.label; localSet("mm.place", S.place);
  setCountry(r.region, r.status);
  renderLoc();
  const what = r.status === "detected" ? "Location detected" : "Location entered";
  if (!r.supported) { locMsg(`${what}: ${r.label}. ${r.message}`, "warn"); return false; }
  return true;
}

async function useGps() {
  if (!window.isSecureContext) { locMsg("Location needs a secure (https) page. Type your town below.", "error"); return; }
  if (!navigator.geolocation) { locMsg("This browser cannot share location. Type your town below.", "error"); return; }
  try {
    const p = await navigator.permissions?.query({ name: "geolocation" });
    if (p && p.state === "denied") { locMsg(GEO_ERRORS[1], "error"); return; }
  } catch { /* Permissions API not supported: just ask */ }
  locMsg("Finding your location…");
  navigator.geolocation.getCurrentPosition(
    async (pos) => {
      const lat = pos.coords.latitude, lng = pos.coords.longitude;
      try {
        const r = await api("/api/locate", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ lat, lng }) });
        if (applyPlace(r)) { $("loc-dlg").close(); toast(`Location detected: ${short(r.label)}. Ask: “suggest a doctor near me”.`); }
      } catch (e) {
        // Coordinates still work for doctor search; only the country is unknown.
        S.loc = { lat: lat.toFixed(5), lng: lng.toFixed(5), label: "near you", source: "gps" }; renderLoc();
        locMsg(`Location detected, but the area name could not be looked up (${e.message}). Choose your country below for the right emergency numbers.`, "warn");
      }
    },
    (err) => { locMsg(GEO_ERRORS[err.code] || GEO_ERRORS[2], "error"); },
    { enableHighAccuracy: false, timeout: 15000, maximumAge: 600000 });
}

async function saveTown(e) {
  e.preventDefault();
  const t = $("loc-town").value.trim().slice(0, 120);
  if (!t) { locMsg("Type a town, city or postcode, for example “Guntur”, “SW1A 1AA” or “10001”.", "error"); return; }
  locMsg("Looking it up…");
  try {
    const r = await api("/api/locate", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ query: t, country: region().code }) });
    if (applyPlace(r)) { $("loc-dlg").close(); toast(`Location entered: ${short(r.label)}.`); }
  } catch (err) {
    locMsg(err.status === 404 ? `We could not find “${t}”. Check the spelling, or try a nearby town or a postcode.` : err.message, "error");
  }
}

function clearLocation() { S.loc = null; S.place = ""; localSet("mm.place", ""); renderLoc(); $("loc-dlg").close(); }

// ---------- conversations drawer ----------
const fmtDate = (iso) => { try { return new Date(iso).toLocaleString([], { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }); } catch { return ""; } };

async function openHistory() {
  $("drawer").hidden = false;
  showList(); refreshMe();
}

async function showList() {
  $("view-thread").hidden = true; $("view-list").hidden = false;
  const list = $("chat-list"); list.replaceChildren(el("li", { class: "muted", text: "Loading…" }));
  try {
    const { sessions } = await api("/api/sessions");
    list.replaceChildren();
    if (!sessions.length) list.append(el("li", { class: "muted", text: "No conversations yet. Tap the circle and ask a health question." }));
    for (const s of sessions) {
      list.append(el("li", { class: "chat" + (s.id === S.sid ? " current" : "") },
        el("button", { class: "chat-open", onclick: () => showThread(s) },
          el("span", { class: "t", text: s.title }),
          el("span", { class: "d", text: `${fmtDate(s.updated_at)} · ${s.questions} question${s.questions === 1 ? "" : "s"}${s.id === S.sid ? " · current" : ""}` })),
        el("button", { class: "icon-btn small", "aria-label": "Delete this conversation", title: "Delete", onclick: () => removeChat(s.id) },
          trashIcon())));
    }
  } catch (e) { list.replaceChildren(el("li", { class: "muted", text: e.message })); }
}

function trashIcon() {
  const ns = "http://www.w3.org/2000/svg", svg = document.createElementNS(ns, "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  const p = document.createElementNS(ns, "path"); p.setAttribute("d", "M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13M10 11v6M14 11v6");
  svg.append(p); return svg;
}

async function showThread(s) {
  $("view-list").hidden = true; $("view-thread").hidden = false;
  $("thread-title").textContent = s.title;
  $("btn-continue").hidden = s.id === S.sid;
  $("btn-continue").onclick = () => continueChat(s.id);
  $("btn-rename").onclick = () => renameChat(s);
  $("btn-delete").onclick = () => removeChat(s.id);
  const list = $("thread"); list.replaceChildren();
  try {
    const h = await api(`/api/session/${encodeURIComponent(s.id)}`);
    S.viewTurns = h.turns;
    for (const t of h.turns) list.append(el("li", { class: `${t.role}${t.kind === "emergency" ? " emergency" : ""}`, text: t.text }));
    list.scrollTop = list.scrollHeight;
  } catch (e) { toast(e.message); }
}

function continueChat(id) {
  stopConversation();
  setSid(id);
  const turns = S.viewTurns || [];
  const lastUser = [...turns].reverse().find((t) => t.role === "user");
  const lastBot = [...turns].reverse().find((t) => t.role === "assistant");
  swapText("cap-you", lastUser ? lastUser.text : "");
  swapText("cap-mitra", lastBot ? lastBot.text : "");
  $("cards").replaceChildren(); document.body.classList.remove("compact");
  $("drawer").hidden = true;
  setState("idle", "Tap the circle to continue this conversation");
}

async function removeChat(id) {
  if (!confirm("Delete this conversation? This cannot be undone.")) return;
  try { await api(`/api/session/${encodeURIComponent(id)}`, { method: "DELETE" }); toast("Conversation deleted."); }
  catch (e) { toast(e.message); return; }
  if (id === S.sid) resetScreen();
  showList();
}

async function renameChat(s) {
  const t = prompt("New name for this conversation:", s.title);
  if (t == null || !t.trim()) return;
  try {
    const r = await api(`/api/session/${encodeURIComponent(s.id)}`, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ title: t.trim().slice(0, 80) }) });
    s.title = r.title; $("thread-title").textContent = r.title; toast("Renamed.");
  } catch (e) { toast(e.message); }
}

async function deleteAll() {
  if (!confirm("Delete ALL your conversations from this server? This cannot be undone.")) return;
  try { const r = await api("/api/sessions?confirm=delete-all", { method: "DELETE" }); toast(`Deleted ${r.deleted} conversation(s).`); resetScreen(); showList(); }
  catch (e) { toast(e.message); }
}

async function forgetMe() {
  if (!confirm("Delete all your conversations and your recovery code, and withdraw consent? This cannot be undone.")) return;
  try {
    await api("/api/me", { method: "DELETE" });
    resetScreen(); $("drawer").hidden = true; toast("Everything was deleted and consent withdrawn.");
    S.me = null; showConsent();
  } catch (e) { toast(e.message); }
}

// ---------- recovery codes ----------
async function refreshMe() {
  try { S.me = await api("/api/me"); } catch { S.me = null; }
  if (S.me) $("rc-state").textContent = S.me.has_recovery_code ?
    "You have a recovery code. Creating a new one replaces the old one." : "You have no recovery code yet.";
  return S.me;
}

function codeDialog(mode, code) {
  $("code-show").hidden = mode !== "show"; $("code-form").hidden = mode !== "enter";
  $("code-title").textContent = mode === "show" ? "Your recovery code" : "Use a recovery code";
  if (code) $("code-value").textContent = code;
  $("code-dlg").showModal();
  if (mode === "enter") { $("code-input").value = ""; $("code-input").focus(); }
}

async function makeCode() {
  if (S.me && S.me.has_recovery_code && !confirm("Create a new recovery code? Your old code will stop working.")) return;
  try { const r = await api("/api/recovery-code", { method: "POST" }); codeDialog("show", r.code); refreshMe(); }
  catch (e) { toast(e.message); }
}

async function useCode(e) {
  e.preventDefault();
  const code = $("code-input").value.trim(); if (!code) return;
  try {
    const r = await api("/api/recover", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ code }) });
    resetScreen();
    codeDialog("show", r.new_code);
    $("code-title").textContent = `Recovered – ${r.conversations} conversation(s). Your NEW code:`;
    refreshMe(); showList();
  } catch (err) { toast(err.message); }
}

async function signOut() {
  if (!confirm("Disconnect this browser from your conversations? You will need your recovery code to see them again.")) return;
  try { await api("/api/signout", { method: "POST" }); resetScreen(); $("drawer").hidden = true; toast("This browser is disconnected."); S.me = null; showConsent(); }
  catch (e) { toast(e.message); }
}

// ---------- consent and privacy notice ----------
function showConsent() {
  const d = $("consent-dlg"); if (d.open) return;
  $("consent-ok").checked = false; $("consent-accept").disabled = true; d.showModal();
}

async function acceptConsent() {
  try {
    const me = S.me || await refreshMe();
    await api("/api/consent", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ version: me.notice_version }) });
    $("consent-dlg").close(); refreshMe(); syncCountryWithPlace();
  } catch (e) { toast(e.message); }
}

function showPrivacy() {
  const me = S.me || {};
  $("notice-ver").textContent = me.notice_version || "";
  $("notice-backup").textContent = String(me.backup_retention_days || 14);
  $("notice-contact").textContent = me.grievance_contact || "Contact details for the grievance officer have not been published yet for this beta.";
  $("privacy-dlg").showModal();
}

function resetScreen() {
  newTurn(); hideSos();
  if (S.state === "thinking") { S.live = false; stopMic(); setState("idle"); }
  setSid(null); swapText("cap-you", ""); swapText("cap-mitra", "");
  $("cards").replaceChildren(); document.body.classList.remove("compact");
}

function newChat() {
  stopConversation(); resetScreen(); $("drawer").hidden = true;
  setState("idle", "New conversation – tap the circle to start");
}

// ---------- summary ----------
async function openSummary() {
  if (!S.sid) { toast("Talk to MediMitra first, then make a summary."); return; }
  const body = $("summary-body"); body.replaceChildren(el("p", { text: "Preparing summary…" }));
  $("summary-dlg").showModal();
  try {
    const s = await api("/api/summary", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ session_id: S.sid }) });
    const rows = [["Main concern", s.main_concern], ["Symptoms", (s.symptoms || []).join(", ")], ["Duration", s.duration],
      ["Severity", s.severity], ["Existing conditions", s.existing_conditions], ["Current medicines", s.current_medicines],
      ["Allergies", s.allergies], ["Suggested specialist", s.suggested_specialist], ["Questions for doctor", (s.questions_for_doctor || []).join(" • ")]];
    const dl = el("dl");
    for (const [k, v] of rows) dl.append(el("dt", { text: k }), el("dd", { text: v && String(v).trim() ? v : "Not mentioned" }));
    body.replaceChildren(dl, el("p", { class: "src", text: "Made from what you said. Not a diagnosis. Show it to your doctor." }));
  } catch (e) { body.replaceChildren(el("p", { text: e.message })); }
}

// ---------- wiring ----------
// Leaving the page while the microphone is open stops it: nothing should keep listening in the background.
document.addEventListener("visibilitychange", () => {
  if (document.hidden && S.state === "listening") stopConversation();
});

document.addEventListener("DOMContentLoaded", async () => {
  $("lang").value = S.lang;
  $("voice").value = S.voice;
  const regionsReady = loadRegions();
  $("loc-country").addEventListener("change", (e) => { setCountry(e.target.value, "manual"); });
  renderLoc();
  $("orb").addEventListener("click", onOrb);
  $("btn-talk").addEventListener("click", onOrb);
  $("lang").addEventListener("change", (e) => { S.lang = e.target.value; localSet("mm.lang", S.lang); });
  $("voice").addEventListener("change", (e) => { S.voice = e.target.value === "male" ? "male" : "female"; localSet("mm.voice", S.voice); });
  $("btn-loc").addEventListener("click", openLocation);
  $("loc-gps").addEventListener("click", useGps);
  $("loc-form").addEventListener("submit", saveTown);
  $("loc-clear").addEventListener("click", clearLocation);
  $("loc-close").addEventListener("click", () => $("loc-dlg").close());
  $("btn-type").addEventListener("click", () => { const f = $("typebar"); f.hidden = !f.hidden; if (!f.hidden) $("typed").focus(); });
  $("typebar").addEventListener("submit", async (e) => {
    e.preventDefault(); const t = $("typed").value.trim(); if (!t) return;
    if (S.busy) { sendWhileBusy(t); return; }
    unlockPlayback(); $("typed").value = ""; await ensureAudio(); sendTurn({ text: t });
  });
  $("sos-close").addEventListener("click", hideSos);
  $("btn-quick").addEventListener("click", openQuick);
  $("quick-close").addEventListener("click", () => $("quick").close());
  $("btn-history").addEventListener("click", openHistory);
  $("btn-delete-all").addEventListener("click", deleteAll);
  $("btn-forget").addEventListener("click", forgetMe);
  $("btn-make-code").addEventListener("click", makeCode);
  $("btn-use-code").addEventListener("click", () => codeDialog("enter"));
  $("btn-signout").addEventListener("click", signOut);
  $("code-form").addEventListener("submit", useCode);
  $("code-close").addEventListener("click", () => $("code-dlg").close());
  $("code-copy").addEventListener("click", async () => {
    try { await navigator.clipboard.writeText($("code-value").textContent); toast("Code copied."); } catch { toast("Copy is not allowed here; write it down."); }
  });
  $("consent-ok").addEventListener("change", (e) => { $("consent-accept").disabled = !e.target.checked; });
  $("consent-accept").addEventListener("click", acceptConsent);
  $("consent-more").addEventListener("click", showPrivacy);
  $("consent-dlg").addEventListener("cancel", (e) => e.preventDefault());
  $("btn-privacy").addEventListener("click", showPrivacy);
  $("btn-privacy2").addEventListener("click", showPrivacy);
  $("privacy-close").addEventListener("click", () => $("privacy-dlg").close());
  $("btn-close-drawer").addEventListener("click", () => { $("drawer").hidden = true; });
  $("btn-new").addEventListener("click", newChat);
  $("btn-back").addEventListener("click", showList);
  $("btn-summary").addEventListener("click", openSummary);
  $("btn-close-summary").addEventListener("click", () => $("summary-dlg").close());
  $("btn-print").addEventListener("click", () => window.print());
  $("btn-copy").addEventListener("click", async () => {
    try { await navigator.clipboard.writeText($("summary-body").innerText); toast("Summary copied."); } catch { toast("Copy is not allowed here."); }
  });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") $("drawer").hidden = true; });
  const calm = matchMedia("(prefers-reduced-motion: reduce)");
  if (matchMedia("(hover: hover)").matches) {
    const orb = $("orb");
    document.addEventListener("pointermove", (e) => {
      if (calm.matches) return;
      const r = orb.getBoundingClientRect(), dx = (e.clientX - (r.left + r.width / 2)) / innerWidth, dy = (e.clientY - (r.top + r.height / 2)) / innerHeight;
      orb.style.setProperty("--tx", (dx * 14).toFixed(1) + "px"); orb.style.setProperty("--ty", (dy * 14).toFixed(1) + "px");
    }, { passive: true });
  }
  document.querySelector(".stage").addEventListener("scroll", (e) => document.body.classList.toggle("scrolled", e.target.scrollTop > 4), { passive: true });
  setState("idle", S.sid ? "Tap the circle to continue, or open your conversations" : undefined);
  if (DEBUG) $("hint").textContent = "Debug mode: microphone levels show here while listening.";
  const me = await refreshMe();
  if (me && !me.consented) showConsent();
  else regionsReady.then(syncCountryWithPlace);
  try {
    const st = await api("/api/status");
    if (!st.voice_ready || !st.ai_ready) $("hint").textContent = `Setup needed: ${!st.voice_ready ? "SARVAM_API_KEY " : ""}${!st.ai_ready ? "GEMINI_API_KEY" : ""}`;
  } catch { /* offline */ }
});
