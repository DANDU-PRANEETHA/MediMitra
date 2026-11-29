"use strict";
// MediMitra Voice: hands-free voice conversation with an animated orb.
// Flow: tap -> listen (voice activity detection) -> send WAV -> Sarvam STT -> safety -> Gemini -> Sarvam TTS -> play -> listen again.

const $ = (id) => document.getElementById(id);
const S = {
  sid: null, lang: localGet("mm.lang") || "auto", live: false, state: "idle",
  loc: null, radius: Number(localGet("mm.radius") || 25),
  ctx: null, stream: null, node: null, source: null, analyser: null, playing: null,
  vad: null, level: 0, busy: false,
};
const STATUS = {
  idle: "Tap the circle and ask your health question",
  listening: "Listening… మాట్లాడండి",
  thinking: "Thinking…",
  speaking: "Speaking… tap to interrupt",
  emergency: "Emergency – please call 108 now",
};

function localGet(k) { try { return localStorage.getItem(k); } catch { return null; } }
function localSet(k, v) { try { localStorage.setItem(k, v); } catch { /* private mode */ } }

function el(tag, attrs = {}, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") e.className = v; else if (k === "text") e.textContent = v;
    else if (k.startsWith("on")) e.addEventListener(k.slice(2), v); else if (v != null && v !== false) e.setAttribute(k, v);
  }
  for (const c of kids) if (c != null) e.append(c);
  return e;
}

function setState(st, statusText) {
  S.state = st;
  document.body.dataset.state = st;
  document.body.classList.toggle("live", S.live);
  $("status").textContent = statusText || STATUS[st];
  $("talk-label").textContent = S.live ? "Stop" : "Talk";
  $("orb").setAttribute("aria-label", S.live ? (st === "speaking" ? "Interrupt" : "Stop conversation") : "Tap to talk");
}

let toastTimer;
function toast(msg) {
  const t = $("toast"); t.textContent = msg; t.hidden = false;
  clearTimeout(toastTimer); toastTimer = setTimeout(() => { t.hidden = true; }, 4500);
}

// ---------- audio plumbing ----------
async function ensureAudio() {
  if (!S.ctx) {
    S.ctx = new (window.AudioContext || window.webkitAudioContext)();
    S.analyser = S.ctx.createAnalyser(); S.analyser.fftSize = 512;
    S.analyser.connect(S.ctx.destination);
    requestAnimationFrame(levelLoop);
  }
  if (S.ctx.state === "suspended") await S.ctx.resume();
}

const levelBuf = new Float32Array(512);
function levelLoop() {
  let target = 0;
  if (S.state === "speaking" && S.analyser) {
    S.analyser.getFloatTimeDomainData(levelBuf);
    let sum = 0; for (let i = 0; i < levelBuf.length; i++) sum += levelBuf[i] * levelBuf[i];
    target = Math.min(1, Math.sqrt(sum / levelBuf.length) * 5);
  } else if (S.state === "listening") {
    target = Math.min(1, S.level * 9);
  }
  S.smooth = (S.smooth || 0) * 0.75 + target * 0.25;
  document.documentElement.style.setProperty("--lvl", S.smooth.toFixed(3));
  requestAnimationFrame(levelLoop);
}

async function startMic() {
  if (S.stream) return;
  const stream = window.__mmTestStream || await navigator.mediaDevices.getUserMedia({
    audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 },
  });
  S.stream = stream;
  await S.ctx.audioWorklet.addModule("/static/recorder-worklet.js");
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
  S.vad = { sr, floor: 0.004, inSpeech: false, chunks: [], pre: [], preLen: 0, preMax: sr * 0.4,
            voiced: 0, silentFor: 0, heard: 0, started: performance.now() };
}

function onFrame(f) {
  let sum = 0; for (let i = 0; i < f.length; i++) sum += f[i] * f[i];
  const rms = Math.sqrt(sum / f.length);
  S.level = rms;
  if (S.state !== "listening" || !S.vad) return;
  const v = S.vad, dt = f.length / v.sr;
  const thresh = Math.max(0.012, v.floor * 3.2);
  if (!v.inSpeech) {
    v.floor = v.floor * 0.97 + Math.min(rms, 0.05) * 0.03;
    v.pre.push(f); v.preLen += f.length;
    while (v.preLen > v.preMax) v.preLen -= v.pre.shift().length;
    if (rms > thresh) { v.voiced += dt; if (v.voiced > 0.12) { v.inSpeech = true; v.chunks = v.pre.slice(); v.heard = 0; } }
    else v.voiced = 0;
    if (performance.now() - v.started > 12000) { // nobody spoke
      S.live = false; S.vad = null; stopMic(); setState("idle", "I didn't hear anything. Tap to try again.");
    }
    return;
  }
  v.chunks.push(f); v.heard += dt;
  v.silentFor = rms < thresh * 0.8 ? v.silentFor + dt : 0;
  if (v.silentFor > 1.1 || v.heard > 30) finishUtterance();
}

function finishUtterance() {
  const v = S.vad; S.vad = null;
  if (!v || v.heard < 0.35) { listen(); return; }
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

// ---------- conversation ----------
async function api(path, opts = {}) {
  const r = await fetch(path, opts);
  let data = null; try { data = await r.json(); } catch { /* non-JSON */ }
  if (!r.ok) throw new Error((data && data.detail) || `Request failed (${r.status})`);
  return data;
}

async function ensureSession() {
  if (S.sid) return null;
  const s = await api("/api/session", { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ language: S.lang }) });
  S.sid = s.session_id;
  return s;
}

async function listen() {
  if (!S.live) return;
  try { await startMic(); } catch (e) {
    S.live = false; setState("idle", "Microphone blocked. Allow it, or tap Type.");
    toast("Please allow microphone access in your browser, or use Type."); return;
  }
  resetVad(); setState("listening");
}

async function startConversation() {
  await ensureAudio();
  S.live = true; setState("thinking", "Connecting…");
  try {
    const s = await ensureSession();
    if (s) {
      $("cap-you").textContent = ""; $("cap-mitra").textContent = s.greeting;
      if (s.audio_b64) { await play(s.audio_b64); }
    }
    await listen();
  } catch (e) { S.live = false; setState("idle"); toast(e.message); }
}

function stopConversation() {
  S.live = false; S.vad = null; stopPlayback(); stopMic(); setState("idle");
}

async function sendTurn({ audio, text }) {
  if (S.busy) return;
  S.busy = true; setState("thinking");
  try {
    await ensureSession();
    const fd = new FormData();
    fd.append("session_id", S.sid); fd.append("language", S.lang); fd.append("radius_km", String(S.radius));
    if (S.loc) { fd.append("lat", S.loc.lat); fd.append("lng", S.loc.lng); }
    if (audio) fd.append("audio", audio, "speech.wav"); else fd.append("text", text);
    let r;
    try { r = await api("/api/turn", { method: "POST", body: fd }); }
    catch (e) {
      if (/Session not found/.test(e.message)) { S.sid = null; await ensureSession(); fd.set("session_id", S.sid); r = await api("/api/turn", { method: "POST", body: fd }); }
      else throw e;
    }
    $("cap-you").textContent = r.transcript;
    $("cap-mitra").textContent = r.reply;
    renderCards(r);
    S.busy = false;
    if (r.emergency) { S.live = false; stopMic(); }
    if (r.audio_b64) await play(r.audio_b64, r.emergency ? "emergency" : "speaking");
    if (r.emergency) { setState("emergency"); return; }
    if (S.live) await listen(); else setState("idle", "Tap the circle to ask another question");
  } catch (e) {
    S.busy = false;
    toast(e.message);
    if (S.live) { setState("listening"); await listen(); } else setState("idle");
  }
}

function stopPlayback() {
  if (S.playing) { try { S.playing.onended = null; S.playing.stop(); } catch { /* ended */ } S.playing = null; }
}

async function play(b64, st = "speaking") {
  await ensureAudio(); stopPlayback();
  const bytes = Uint8Array.from(atob(b64), (c) => c.charCodeAt(0));
  let buf;
  try { buf = await S.ctx.decodeAudioData(bytes.buffer); } catch { return; }
  setState(st, st === "emergency" ? STATUS.emergency : undefined);
  await new Promise((resolve) => {
    const src = S.ctx.createBufferSource(); src.buffer = buf; src.connect(S.analyser);
    src.onended = () => { if (S.playing === src) S.playing = null; resolve(); };
    S.playing = src; src.start();
    S.stopWait = resolve;
  });
  await new Promise((r) => setTimeout(r, 200)); // let the speaker tail die before listening again
}

function onOrb() {
  if (S.state === "speaking") { stopPlayback(); if (S.stopWait) S.stopWait(); return; }
  if (S.state === "thinking") return;
  if (S.live) stopConversation(); else startConversation();
}

// ---------- cards ----------
function renderCards(r) {
  const box = $("cards"); box.replaceChildren();
  if (r.emergency) {
    const e = r.emergency;
    box.append(el("div", { class: "card emergency" },
      el("h3", { text: e.crisis ? "You don't have to face this alone" : "This may be an emergency" }),
      el("p", { class: "sub", text: e.reasons.join(" · ") }),
      el("div", { class: "call-row" }, ...e.numbers.map((n, i) =>
        el("a", { class: "call" + (i ? " alt" : ""), href: "tel:" + n.tel }, "📞 " + n.label)))));
  }
  if (r.doctors) box.append(doctorCard(r.doctors));
  document.body.classList.toggle("compact", box.children.length > 0);
  if (r.emergency) requestAnimationFrame(() => box.scrollIntoView({ behavior: "smooth", block: "nearest" }));
}

function doctorCard(d) {
  const card = el("div", { class: "card" },
    el("h3", { text: `${cap(d.query)} near ${short(d.near)}` }),
    el("p", { class: "sub", text: `Within ${d.radius_km} km · ${d.places.length ? "sorted by " + (d.places.some((p) => p.rating) ? "rating and distance" : "distance") : "no listings found"}` }));
  for (const p of d.places) {
    const acts = el("div", { class: "acts" });
    if (p.phone) acts.append(el("a", { class: "pill go", href: "tel:" + p.phone.replace(/\s+/g, "") }, "Call"));
    if (p.maps_url) acts.append(el("a", { class: "pill", href: p.maps_url, target: "_blank", rel: "noopener" }, "Directions"));
    card.append(el("div", { class: "place" },
      el("span", { class: "n", text: p.name }),
      p.rating ? el("span", { class: "rt", text: `★ ${p.rating.toFixed(1)}${p.reviews ? ` (${p.reviews})` : ""}` }) : el("span"),
      el("span", { class: "meta" }, `${p.distance_km} km away`,
        p.open_now === true ? el("span", { class: "open", text: " · Open now" }) : null,
        p.open_now === false ? el("span", { class: "closed", text: " · Closed now" }) : null,
        p.address ? ` · ${p.address.split(",").slice(0, 3).join(",")}` : ""),
      acts));
  }
  card.append(el("div", { class: "acts", style: null },
    el("a", { class: "pill go", href: d.maps_search_url, target: "_blank", rel: "noopener" }, "See all on Google Maps")));
  card.append(el("p", { class: "src", text: `Source: ${d.source}. Public listings, not endorsements. Call ahead to confirm the doctor is available.` + (d.note ? " " + d.note : "") }));
  return card;
}
const cap = (s) => (s || "").replace(/^./, (c) => c.toUpperCase());
const short = (s) => (s || "you").split(",")[0];

// ---------- location ----------
function setLoc(loc) {
  S.loc = loc;
  $("btn-loc").classList.toggle("on", !!loc);
  $("loc-label").textContent = loc ? loc.label : "Use my location";
}

function askLocation() {
  if (S.loc) { setLoc(null); return; }
  if (!navigator.geolocation) { toast("Location is not available. Say your town name instead."); return; }
  $("loc-label").textContent = "Locating…";
  navigator.geolocation.getCurrentPosition(
    (p) => { setLoc({ lat: p.coords.latitude.toFixed(5), lng: p.coords.longitude.toFixed(5), label: "Near me" }); toast("Location on. Ask: “suggest a doctor near me”."); },
    () => { setLoc(null); toast("Location was blocked. You can just say your town, e.g. “I am in Guntur”."); },
    { enableHighAccuracy: false, timeout: 10000, maximumAge: 600000 });
}

// ---------- history, summary ----------
async function openHistory() {
  const list = $("thread"); list.replaceChildren();
  $("drawer").hidden = false;
  if (!S.sid) { list.append(el("li", { class: "assistant", text: "No conversation yet. Tap the circle to start." })); return; }
  try {
    const h = await api(`/api/session/${encodeURIComponent(S.sid)}`);
    for (const t of h.turns) list.append(el("li", { class: `${t.role}${t.kind === "emergency" ? " emergency" : ""}`, text: t.text }));
    list.scrollTop = list.scrollHeight;
  } catch (e) { toast(e.message); }
}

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

async function newChat(del) {
  stopConversation();
  if (del && S.sid) { try { await api(`/api/session/${encodeURIComponent(S.sid)}`, { method: "DELETE" }); toast("Conversation deleted."); } catch (e) { toast(e.message); } }
  S.sid = null; $("cap-you").textContent = ""; $("cap-mitra").textContent = ""; $("cards").replaceChildren(); document.body.classList.remove("compact");
  $("drawer").hidden = true;
}

// ---------- wiring ----------
document.addEventListener("DOMContentLoaded", async () => {
  $("lang").value = S.lang;
  $("radius").value = String(S.radius);
  $("orb").addEventListener("click", onOrb);
  $("btn-talk").addEventListener("click", onOrb);
  $("lang").addEventListener("change", (e) => { S.lang = e.target.value; localSet("mm.lang", S.lang); });
  $("radius").addEventListener("change", (e) => { S.radius = Number(e.target.value); localSet("mm.radius", String(S.radius)); });
  $("btn-loc").addEventListener("click", askLocation);
  $("btn-type").addEventListener("click", () => { const f = $("typebar"); f.hidden = !f.hidden; if (!f.hidden) $("typed").focus(); });
  $("typebar").addEventListener("submit", async (e) => {
    e.preventDefault(); const t = $("typed").value.trim(); if (!t) return;
    $("typed").value = ""; await ensureAudio(); sendTurn({ text: t });
  });
  $("btn-history").addEventListener("click", openHistory);
  $("btn-close-drawer").addEventListener("click", () => { $("drawer").hidden = true; });
  $("btn-new").addEventListener("click", () => newChat(false));
  $("btn-delete").addEventListener("click", () => { if (confirm("Delete this conversation from the server?")) newChat(true); });
  $("btn-summary").addEventListener("click", openSummary);
  $("btn-close-summary").addEventListener("click", () => $("summary-dlg").close());
  $("btn-print").addEventListener("click", () => window.print());
  $("btn-copy").addEventListener("click", async () => {
    try { await navigator.clipboard.writeText($("summary-body").innerText); toast("Summary copied."); } catch { toast("Copy is not allowed here."); }
  });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") $("drawer").hidden = true; });
  setState("idle");
  try {
    const st = await api("/api/status");
    if (!st.voice_ready || !st.ai_ready) $("hint").textContent = `Setup needed: ${!st.voice_ready ? "SARVAM_API_KEY " : ""}${!st.ai_ready ? "GEMINI_API_KEY" : ""}`;
  } catch { /* offline */ }
});
