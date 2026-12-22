const PALETTES = {
  warm: [[1,.45,0],[1,.15,0],[.9,0,.05],[1,.7,.2]],
  cool: [[0,.3,1],[0,.8,1],[.45,0,1],[.1,.1,.9]],
  neon: [[1,0,.8],[.4,1,0],[0,1,.9],[.8,0,1]],
  fire: [[1,0,0],[1,.35,0],[1,.9,.7],[.8,.05,0]],
  ice: [[.85,.95,1],[.3,.8,1],[.1,.35,1],[1,1,1]],
  sunset: [[1,.1,.45],[1,.4,0],[.5,0,.9],[1,.6,.1]],
  ocean: [[0,.7,.65],[0,.25,.9],[0,1,.85],[.3,.9,1]],
  ultraviolet: [[.45,0,1],[.9,0,.7],[.1,0,.85],[.7,.2,1]],
  emerald: [[0,.85,.3],[0,.7,.6],[.85,1,.9],[.2,1,.2]],
  aurora: [[.1,1,.5],[0,.75,1],[.55,0,1],[.9,0,.6]],
  crimson: [[.85,0,.1],[1,0,.5],[1,.8,.85],[.55,0,.2]],
  citrus: [[1,.85,0],[.5,1,0],[1,.45,0],[1,1,.4]],
  candy: [[1,.3,.7],[.3,.7,1],[.75,.45,1],[1,.6,.85]],
  miami: [[1,0,.6],[0,.85,1],[.6,0,1],[1,.3,.8]],
  royal: [[.05,.15,.9],[1,.7,.1],[.3,0,.8],[1,.85,.4]],
  rose: [[1,.25,.45],[.9,0,.15],[1,.75,.7],[1,.45,.6]],
  tungsten: [[1,.5,.05],[1,.7,.3],[1,.95,.8],[.85,.35,0]],
  contrast: [[1,0,.05],[.05,.15,1],[1,1,1],[.6,0,.9]],
  gold: [[1,.65,.1],[.55,0,.9],[1,.85,.45],[.9,.3,.6]],
  disco: [[1,0,.55],[.55,0,1],[1,.7,.05],[0,.85,.8]],
  rave: [[1,0,.5],[0,.55,1],[1,.85,0],[.3,1,0]],
  fiesta: [[1,0,.45],[0,.8,.75],[1,.8,0],[.2,.9,0],[1,.35,0],[.55,0,1]],
  tropical: [[0,.75,.8],[1,.3,.25],[1,.6,0],[.45,1,.1],[1,0,.5]],
  toxic: [[.35,1,0],[.55,0,1],[0,.9,1],[1,0,.6]],
  stage: [[1,.85,.65],[1,.55,.1],[.1,.2,.9],[1,1,1]],
  prydz: [[1,0,0],[.75,0,.02],[1,1,1],[1,.05,.05]],
  prydz_blue: [[0,.06,.55],[1,0,0],[1,1,1],[0,.1,.8]],
  prydz_green: [[0,.55,.12],[1,0,0],[1,1,1],[0,.7,.2]],
};
const SECTIONS = ["intro","groove","buildup","drop","breakdown","outro","verse","chorus","bridge"];
const BANDS = ["sub","bass","mid","high","air"];
const $ = id => document.getElementById(id);
const css = n => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
const fmt = t => `${Math.floor(t/60)}:${String(Math.floor(t%60)).padStart(2,"0")}`;
const rgb = (c, a=1) => `rgba(${c.map(v => Math.round(Math.min(1, v) * 255)).join(",")},${a})`;

let show = null, frame = null, shownPhrase = -1;

// ---------- static UI
$("meters").innerHTML = BANDS.map(b => `<div class="meter"><div class="tube"><b id="m-${b}"></b></div><span>${b}</span></div>`).join("");
$("legend").innerHTML = SECTIONS.map(s => `<span><i style="background:var(--${s})"></i>${s}</span>`).join("");

// gobo pictures (the hello's): light passes where they are light; drawn tinted in the beam's colour into the spots
let goboPics = [], goboTint = new Map(), goboTurn = {}, goboClock = performance.now();
// over a gobo: how far a head's second wheel has scrolled (gobos) and its animation wheel's angle, on our own clock
const layerScroll = {}, animTurn = {};
let beeRoll = {};  // each bee eye's front, turned this far (radians)

// A bee eye's lenses on its front, in the order of its pixels (amadeus/library/fixtures.py honeycomb, the Mac's
// FixtureModels): the middle one, then ring by ring from the top round; one lens apart. And how many rings.
function honeycomb(n) {
  const out = [[0, 0]];
  const corner = (c, r) => [Math.sin(c * Math.PI / 3) * r, Math.cos(c * Math.PI / 3) * r];
  let r = 0;
  while (out.length < n) {
    r += 1;
    for (let k = 0; k < 6 * r && out.length < n; k++) {
      const c = Math.floor(k / r), j = (k % r) / r, a = corner(c, r), b = corner(c + 1, r);
      out.push([a[0] + (b[0] - a[0]) * j, a[1] + (b[1] - a[1]) * j]);
    }
  }
  return { spots: out, rings: r };
}
// a second wheel's gobo as a shade: black where its metal holds the light back, clear where light passes
const goboShades = new Map();
function goboShade(k) {
  const im = goboPics[k];
  if (!im || !im.complete || !im.naturalWidth) return null;
  if (goboShades.has(k)) return goboShades.get(k);
  const cv2 = document.createElement("canvas"); cv2.width = cv2.height = 96;
  const g = cv2.getContext("2d"); g.drawImage(im, 0, 0, 96, 96);
  const px = g.getImageData(0, 0, 96, 96), d = px.data;
  for (let p = 0; p < d.length; p += 4) {
    const light = (d[p] + d[p + 1] + d[p + 2]) / 765;
    d[p] = d[p + 1] = d[p + 2] = 0; d[p + 3] = Math.round(255 * (1 - light));
  }
  g.putImageData(px, 0, 0);
  goboShades.set(k, cv2);
  return cv2;
}
function goboTinted(k, c) {
  const im = goboPics[k];
  if (!im || !im.complete || !im.naturalWidth) return null;
  const q = c.map(x => Math.round(Math.min(1, x) * 15));
  const key = `${k}:${q}`;
  if (goboTint.has(key)) return goboTint.get(key);
  if (goboTint.size > 400) goboTint.clear();
  const cv2 = document.createElement("canvas"); cv2.width = cv2.height = 96;
  const g = cv2.getContext("2d");
  g.fillStyle = `rgb(${q.map(x => x * 17).join(",")})`; g.fillRect(0, 0, 96, 96);
  g.globalCompositeOperation = "multiply"; g.drawImage(im, 0, 0, 96, 96);
  g.globalCompositeOperation = "destination-in"; g.beginPath(); g.arc(48, 48, 47, 0, 7); g.fill();
  goboTint.set(key, cv2);
  return cv2;
}

function onHello(msg) {
  show = msg;
  goboPics = (msg.gobos || []).map(g => { const im = new Image(); im.src = `data:image/${g.img.startsWith("/9j") ? "jpeg" : "png"};base64,${g.img}`; return im; });
  goboTint = new Map(); goboShades.clear();
  // how big the rig is: the camera, floor grid and back wall follow (a DJ booth or a 16 m truss grid)
  const ps = msg.fixtures.map(f => f.pos);
  const trussBack = (msg.trusses || []).map(t => t.vertical ? t.y_m          // the back wall clears the trusses too
    : t.shape === "circle" ? t.y_m - (t.diameter_m || 4) / 2                  // (a ring: its whole circle, to be safe)
    : t.shape === "carre" ? t.y_m - Math.hypot(t.width_m || 3, t.depth_m || 3) / 2  // (a carré: round its corners)
    : t.y_m - Math.abs(Math.sin((t.rot_deg || 0) * Math.PI / 180)) * (t.length_m || 2) / 2);
  show.ext = {top: Math.max(2, ...ps.map(p => p[2])), back: Math.min(-1, ...ps.map(p => p[1]), ...trussBack) - 1.5};
  if (msg.stage.room_back_m != null) show.ext.back = -msg.stage.room_back_m;  // the rig says where the back wall stands
  $("waiting").style.display = "none";
  $("track").textContent = msg.track;
  $("bpm").textContent = `${msg.bpm} BPM`;
  const dir = $("director");
  dir.textContent = msg.director === "openai" ? "Decisions API · gpt-6-luna" : "rule-based director";
  dir.className = "badge " + msg.director;
  const g = $("genre");  // the genre; a program of its own (cinematic) stands out
  const unknown = !msg.genre && msg.genre_source === "unknown";  // nothing but a tempo to go by
  g.style.display = msg.genre || unknown ? "" : "none";
  const styled = msg.style && msg.style !== msg.genre ? ` · ${msg.style.toUpperCase()} STYLE` : "";
  const banner = { cinematic: ["🎬 CINEMATIC PROGRAM", "Every hit played by its own fixtures, exactly on time"],
    lightshow: ["✨ LIGHTSHOW", "Every hit played, building up section by section (switched on by hand)"] }[msg.program];
  g.textContent = banner ? banner[0] : unknown ? "GENRE UNKNOWN" : msg.genre.toUpperCase() + styled;
  g.style.background = banner ? "linear-gradient(90deg, #f2731a, #8c1a99)" : "";
  g.style.color = banner ? "#fff" : "";
  g.title = banner ? banner[1] : unknown ? "It plays the everyday show. The Genre recognition pack lets Amadeus hear it (amadeus packs install genre)" : `genre (${msg.genre_source || "audio"})`;
  const tl = $("timeline");
  tl.querySelectorAll(".seg").forEach(e => e.remove());
  msg.plan.forEach((d, i) => {
    const seg = document.createElement("div");
    seg.className = "seg"; seg.id = `seg-${i}`;
    seg.style.flex = `${d.end - d.start} 0 0`;
    seg.style.background = `var(--${d.section})`;
    seg.title = `${fmt(d.start)}  ${d.section}${(d.drop_score || 0) >= 0.6 ? " ⚡ drop" : ""} · pars ${d.par_base} + ${d.par_accent} on ${d.trigger} · heads ${d.head_light} / ${d.movement} / ${d.formation} / ${d.aim} / ${d.head_color} / ${d.beam_fx} · ${d.dynamics} · ${d.palette}`;
    tl.insertBefore(seg, $("playhead"));
  });
  // a leading gap before the first phrase
  const lead = document.createElement("div");
  lead.className = "seg"; lead.style.flex = `${msg.plan[0]?.start || 0} 0 0`; lead.style.background = "var(--line)";
  tl.insertBefore(lead, tl.firstChild);
  const tail = msg.duration - (msg.plan.at(-1)?.end || msg.duration);
  if (tail > 0) { const t = document.createElement("div"); t.className = "seg"; t.style.flex = `${tail} 0 0`; t.style.background = "var(--line)"; tl.insertBefore(t, $("playhead")); }
  shownPhrase = -1;
  drawEnergy();
}

function drawEnergy() {
  const c = $("energy"), r = c.getBoundingClientRect();
  c.width = r.width * devicePixelRatio; c.height = r.height * devicePixelRatio;
  const g = c.getContext("2d"), W = c.width, H = c.height, e = show.energy || [];
  g.clearRect(0, 0, W, H);
  // loudness as a filled curve
  g.beginPath(); g.moveTo(0, H);
  e.forEach((v, i) => g.lineTo(i / (e.length - 1) * W, H - v * H * 0.9));
  g.lineTo(W, H); g.closePath();
  g.fillStyle = "rgba(255,255,255,0.18)"; g.fill();
  g.strokeStyle = "rgba(255,255,255,0.55)"; g.lineWidth = devicePixelRatio; g.stroke();
  // ⚡ at detected drops
  g.font = `${13 * devicePixelRatio}px system-ui`; g.textAlign = "center";
  show.plan.filter(d => (d.drop_score || 0) >= 0.6).forEach(d => {
    const x = d.start / show.duration * W;
    g.fillStyle = "#fff"; g.fillRect(x - devicePixelRatio, 0, 2 * devicePixelRatio, H);
    g.fillText("⚡", x + 9 * devicePixelRatio, 15 * devicePixelRatio);
  });
}
addEventListener("resize", () => show && drawEnergy());

function showDecision(i) {
  const d = show.plan[i];
  document.querySelectorAll(".seg.active").forEach(e => e.classList.remove("active"));
  $(`seg-${i}`)?.classList.add("active");
  const c = k => d.confidence?.[k] != null ? `<span class="conf">${Math.round(d.confidence[k] * 100)}%</span>` : "";
  $("d-section").innerHTML = `<span style="color:var(--${d.section})">●</span> ${d.section}${c("section")}`;
  const LAYERS = ["par_base", "par_accent", "trigger", "head_light", "movement", "formation", "aim", "head_color", "beam_fx", "gobo_style", "dynamics", "head_trigger"];
  LAYERS.forEach(k => $(`d-${k}`).innerHTML = String(d[k]).replaceAll("_", " ") + c(k));
  $("d-palette").innerHTML = `${d.palette}<span class="swatches">${(PALETTES[d.palette] || []).map(x => `<i style="background:${rgb(x)}"></i>`).join("")}</span>${c("palette")}`;
  $("d-intensity").innerHTML = `<span class="pip">${[0,1,2,3].map(k => `<i class="${k <= d.intensity ? "on" : ""}"></i>`).join("")}</span>${c("intensity")}`;
  $("d-source").textContent = { openai: "Decisions API", "openai+hold": "API (unsure → held previous look)", rules: "rule-based" }[d.source] || d.source;
  const probs = Object.entries(d.probabilities?.par_accent || {}).sort((a, b) => b[1] - a[1]);
  $("probs").innerHTML = probs.length
    ? `<div class="note" style="margin:0 0 6px">How sure: pars on a hit</div>` + probs.map(([k, p]) =>
        `<div class="prob"><span>${k.replace("_", " ")}</span><span class="bar"><b style="width:${p * 100}%"></b></span><span class="n">${Math.round(p * 100)}%</span></div>`).join("")
    : `<div class="note" id="rulesNote">${rulesNote()}</div>`;
  $("prompt").textContent = d.prompt || "(rule-based: no prompt)";
}

// ---------- stage rendering
const cv = $("stage"), ctx = cv.getContext("2d");
function resize() { const r = cv.getBoundingClientRect(); cv.width = r.width * devicePixelRatio; cv.height = r.height * devicePixelRatio; }
addEventListener("resize", resize); resize();

function colourOf(f) { // [dim, r, g, b, white, pan, tilt]
  const [dim, r, g, b, w] = f;
  return { c: [r + w, g + w, b + w], dim: Math.min(1, dim) };
}

// Perspective view from the audience. World: x across the stage, y towards the audience, z up (metres).
function camera(W, H) {
  const st = show.stage, cx = st.width_m / 2, ext = show.ext || {top: 2, back: -2.5};
  const f = W * 1.05;
  // Fit the room: its height (floor → ceiling, or the rig) and width must fit this canvas. Small rigs keep
  // the classic view (9.5 m away, eye height 2.2 m); a 16 m truss grid moves the camera back and up.
  const roomH = Math.max(ext.top + 1, Math.min(st.ceiling_m || 4.5, ext.top + 4));
  const tz = Math.max(1.3, roomH * 0.5);
  const distH = (roomH - tz + 0.5) * f / (H * 0.55);
  const distW = (st.width_m / 2 + 2) * f / (W / 2);
  const dist = Math.max(9.5, distH, distW);
  const eye = [cx, dist, Math.max(2.2, roomH * 0.3)], target = [cx, Math.max(-0.5, ext.back / 3), tz];
  show.eye = eye;
  const sub = (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
  const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
  const norm = v => { const l = Math.hypot(...v); return v.map(x => x / l); };
  const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
  const fwd = norm(sub(target, eye)), right = norm(cross(fwd, [0, 0, 1])), up = cross(right, fwd);
  return p => {
    const v = sub(p, eye), z = dot(v, fwd);
    if (z < 0.2) return null;
    return [W / 2 + f * dot(v, right) / z, H * 0.55 - f * dot(v, up) / z, z, f / z];
  };
}

// what stands in the room and stops a beam (the DJ booth, its riser): [lo, hi] boxes, set as the scenery is drawn
let solids = [];

// where a ray enters the box lo..hi: [t, "floor" for its top, else "wall"], or null (misses, or starts inside)
function enterBox(lo, hi, pos, d) {
  let tIn = -Infinity, tOut = Infinity, axis = -1;
  for (let i = 0; i < 3; i++) {
    if (Math.abs(d[i]) < 1e-6) { if (pos[i] < lo[i] || pos[i] > hi[i]) return null; continue; }
    const a = (lo[i] - pos[i]) / d[i], b = (hi[i] - pos[i]) / d[i];
    if (Math.min(a, b) > tIn) { tIn = Math.min(a, b); axis = i; }
    tOut = Math.min(tOut, Math.max(a, b));
  }
  return tIn > 0 && tIn <= tOut ? [tIn, axis === 2 && d[2] < 0 ? "floor" : "wall"] : null;
}

function beamEnd(pos, d, st, nearCam = 4) {
  // the room: floor, ceiling, far wall (audience side), back wall and side walls: beams stop where they would
  const W = st.width_m, depth = st.room_depth_m || 6, side = Math.max(0, ((st.room_width_m || W + 4) - W) / 2);
  const hits = [];
  if (d[2] < -1e-3) hits.push([-pos[2] / d[2], "floor"]);
  if (d[2] > 1e-3 && !st.outdoor) hits.push([(st.ceiling_m - pos[2]) / d[2], "ceiling"]);  // outdoors: the sky
  if (d[1] > 1e-3) hits.push([(depth - pos[1]) / d[1], "wall"]);
  // beams scanning the audience: drawn until a few metres in front of the viewer (not through the camera)
  if (d[1] > 1e-3 && show.eye && show.eye[1] - nearCam < depth) hits.push([(show.eye[1] - nearCam - pos[1]) / d[1], "air"]);
  if (d[1] < -1e-3) hits.push([(Math.min(-2.5, show.ext?.back ?? -2.5) - pos[1]) / d[1], "wall"]);
  if (d[0] > 1e-3) hits.push([(W + side - pos[0]) / d[0], "wall"]);
  if (d[0] < -1e-3) hits.push([(-side - pos[0]) / d[0], "wall"]);
  for (const [lo, hi] of solids) { const h = enterBox(lo, hi, pos, d); if (h) hits.push(h); }
  const [t, surf] = hits.reduce((a, b) => (b[0] < a[0] ? b : a), [12, "air"]);
  return { p: [pos[0] + d[0] * t, pos[1] + d[1] * t, pos[2] + d[2] * t], t, surf };
}

// How bright a head's beam is drawn (mac/Sources/AmadeusKit/BeamLight.swift, windows/AmadeusKit/BeamLight.cs): at its
// real beam angle with a faint field cone round it; its light is the engine's flux. A shaft in the haze is as bright as
// its light over its width there (fading as it widens with the throw), a spot as bright as its light over its size;
// both against a reference beam, a 4° beam 4 m out (gain 1).
const BeamLight = {
  refRadius: 4 * Math.tan(2 * Math.PI / 180),
  fieldGlow: 0.12,  // the field cone's light against the beam's own
  maxGain: 3,       // the most a narrow beam close to its lens is brightened
  field: 1.8,       // field angle over beam angle when the fixture doesn't say
  haze: 0.3,        // the haze shaft's strength (the spot's is 0.8)
  fieldDeg: (beamDeg, field) => Math.min(beamDeg * field, beamDeg + 30),
  gain: radius => Math.min(BeamLight.maxGain, BeamLight.refRadius / Math.max(radius, 0.02)),
  // a head's shaft along its length (0 at the lens .. 1 at the end): its light over its width there, a little lost
  // in the haze on the way, softly ending (the Mac's beam shader)
  stops(len, R, r0 = 0.04) {
    return [0, 0.25, 0.5, 0.75, 0.875, 1].map(u => {
      const x = Math.min(1, Math.max(0, (u - 0.75) / 0.25)), soft = 1 - 0.5 * x * x * (3 - 2 * x);
      return [u, BeamLight.gain(r0 + (R - r0) * u) * Math.exp(-u * len * 0.035) * soft];
    });
  },
};

// stops: [[0..1 along, alpha factor], …] for a shaft's own fade (a head's, BeamLight); without: the plain fade
function drawBeam(P, from, to, len, beamDeg, c, a, stops = null) {
  const s = P(from), e = P(to);
  if (!s || !e) return;
  const rEnd = Math.max(2, len * Math.tan(beamDeg * Math.PI / 360) * e[3]);
  const rStart = Math.max(1.5, 0.05 * s[3]);
  const dx = e[0] - s[0], dy = e[1] - s[1], l = Math.hypot(dx, dy) || 1, nx = -dy / l, ny = dx / l;
  const g = ctx.createLinearGradient(s[0], s[1], e[0], e[1]);
  if (stops) stops.forEach(([u, k]) => g.addColorStop(u, rgb(c, Math.min(1, k * a))));
  else { g.addColorStop(0, rgb(c, 0.75 * a)); g.addColorStop(1, rgb(c, 0.12 * a)); }
  ctx.fillStyle = g;
  ctx.beginPath();
  ctx.moveTo(s[0] + nx * rStart, s[1] + ny * rStart); ctx.lineTo(e[0] + nx * rEnd, e[1] + ny * rEnd);
  ctx.lineTo(e[0] - nx * rEnd, e[1] - ny * rEnd); ctx.lineTo(s[0] - nx * rStart, s[1] - ny * rStart);
  ctx.fill();
  return { e, rEnd };
}

// ---------- scenery: a stage with a DJ riser and booth for big rigs, just a DJ booth for a mobile setup
const wallView = new URLSearchParams(location.search).has("wall") ? (() => {
  const c = document.createElement("canvas");
  c.width = 1280; c.height = 720;
  c.style.cssText = "position:fixed;inset:0;width:100vw;height:100vh;object-fit:contain;background:#000;z-index:99";
  document.body.appendChild(c);
  return c;
})() : null;

function drawScenery(P, st) {
  const heads = show.fixtures.filter(f => f.kind === "head").length;
  const big = st.width_m >= 6 || heads >= 8;
  const cx = st.width_m / 2;
  const poly = (pts, fill, stroke) => {
    const q = pts.map(P); if (q.some(v => !v)) return;
    ctx.beginPath(); ctx.moveTo(q[0][0], q[0][1]); q.slice(1).forEach(v => ctx.lineTo(v[0], v[1])); ctx.closePath();
    ctx.fillStyle = fill; ctx.fill();
    if (stroke) { ctx.strokeStyle = stroke; ctx.lineWidth = Math.max(1, cv.width / 1200); ctx.stroke(); }
  };
  // a box: x0..x1, y0..y1 (y0 = back), z0..z1; front, top and the visible side
  const box = (x0, x1, y0, y1, z0, z1, front, top, edge) => {
    poly([[x0, y0, z1], [x1, y0, z1], [x1, y1, z1], [x0, y1, z1]], top, edge);
    poly([[x0, y1, z0], [x1, y1, z0], [x1, y1, z1], [x0, y1, z1]], front, edge);
    const eye = show.eye || [cx, 10, 2];
    const sx = eye[0] < x0 ? x0 : eye[0] > x1 ? x1 : null;  // the side facing the viewer
    if (sx != null) poly([[sx, y0, z0], [sx, y1, z0], [sx, y1, z1], [sx, y0, z1]], front, edge);
  };
  // the LED wall behind the DJ (web/js/screen.js): dark unless the director gives it something to show
  const now = performance.now(), dt = Math.min(0.1, (now - (drawScenery.last || now)) / 1000) || 1 / 60;
  drawScenery.last = now;
  const wall = Screen.update(frame, show, dt);
  if (wall && wallView) {  // ?wall: the wall's own picture, full-window (what a real LED wall would get)
    const wc = wallView.getContext("2d");
    wc.globalAlpha = 1; wc.fillStyle = "#000"; wc.fillRect(0, 0, wallView.width, wallView.height);
    wc.globalAlpha = Math.max(0, Math.min(1, wall.level));
    // fitted, its shape kept (the rig's screen_px), black bars aside
    const k = Math.min(wallView.width / wall.canvas.width, wallView.height / wall.canvas.height);
    const dw = wall.canvas.width * k, dh = wall.canvas.height * k;
    wc.drawImage(wall.canvas, (wallView.width - dw) / 2, (wallView.height - dh) / 2, dw, dh);
  }
  if (wall) {
    let sw = big ? Math.min(10, st.width_m * 0.55) : 2.6;
    // a scaffold wall carries it on its front (the widest facing the audience: Truss.screenWall)
    const carrier = (show.trusses || []).filter(t => t.type === "scaffold" && !t.vertical && Math.abs(t.rot_deg || 0) < 1)
      .sort((a, b) => b.length_m - a.length_m)[0];
    const sy = carrier ? carrier.y_m + (carrier.depth_m ?? 1) / 2 + 0.37
      : st.room_back_m != null ? Math.max(big ? Math.min(-4.5, -st.room_back_m + 1.5) - 2.2 : -2.0, -st.room_back_m + 0.45)
      : big ? Math.min(-4.5, (show.ext?.back ?? -6) + 1.5) - 2.2 : -2.0;
    const sz = (big ? 1.4 : 1.15) + (carrier ? st.deck_m || 0 : 0);
    // its shape from the rig's pixels (trusses.screen_rect): a wall taller than 16:9 stays under the ceiling
    const px = show.screen_px, aspect = px?.[0] > 0 && px?.[1] > 0 ? Math.min(6, Math.max(0.25, px[0] / px[1])) : 16 / 9;
    let sh = sw / aspect;
    if (aspect < 16 / 9 && !st.outdoor && st.ceiling_m) {
      const room = Math.max(1, st.ceiling_m - sz - 0.3);
      if (sh > room) { sh = room; sw = room * aspect; }
    }
    // the picture's left edge goes on the corner that appears on the left (seen from the audience; else mirrored)
    let lx = cx - sw / 2, rx = cx + sw / 2;
    const a = P([lx, sy, sz]), b = P([rx, sy, sz]);
    if (a && b && a[0] > b[0]) [lx, rx] = [rx, lx];
    const TL = P([lx, sy, sz + sh]), TR = P([rx, sy, sz + sh]), BL = P([lx, sy, sz]);
    if (TL && TR && BL) {
      const w = wall.canvas.width, h = wall.canvas.height;
      // frame
      ctx.save();
      ctx.setTransform((TR[0] - TL[0]) / w, (TR[1] - TL[1]) / w, (BL[0] - TL[0]) / h, (BL[1] - TL[1]) / h, TL[0], TL[1]);
      ctx.fillStyle = "#050507"; ctx.fillRect(-w * 0.012, -h * 0.02, w * 1.024, h * 1.04);
      ctx.globalAlpha = Math.max(0, Math.min(1, wall.level));
      ctx.drawImage(wall.canvas, 0, 0);
      // one colour scheme with the lights: tint the wall towards the phrase's palette (dark stays dark)
      const pal = wall.tint && PALETTES[show.plan?.[frame.phrase]?.palette];
      if (pal) {
        const grad = ctx.createLinearGradient(0, 0, w, h);
        pal.forEach((col, i) => grad.addColorStop(i / Math.max(pal.length - 1, 1), rgb(col)));
        ctx.globalCompositeOperation = "color"; ctx.globalAlpha = 0.55;
        ctx.fillStyle = grad; ctx.fillRect(0, 0, w, h);
      }
      ctx.restore();
      // the wall's own light, faintly on the stage around it
      const mid = P([cx, sy + 0.3, sz + sh / 2]);
      if (mid) {
        ctx.save(); ctx.globalCompositeOperation = "lighter";
        const r = Math.hypot(TR[0] - TL[0], BL[1] - TL[1]) * 0.75;
        const g = ctx.createRadialGradient(mid[0], mid[1], 0, mid[0], mid[1], r);
        g.addColorStop(0, `rgba(120,140,255,${0.06 * wall.level})`); g.addColorStop(1, "rgba(0,0,0,0)");
        ctx.fillStyle = g; ctx.beginPath(); ctx.arc(mid[0], mid[1], r, 0, 7); ctx.fill(); ctx.restore();
      }
    }
  }

  // where the DJ stands: by the y of the booth front, bz the floor under it. A DJ on the floor (stage.dj_floor) has no
  // deck or riser and a lower, narrower console; bh the console's height
  const onFloor = !!st.dj_floor;
  let by = st.dj_y_m ?? -1.3, bz = 0;
  solids = [];
  if (big) {
    const back = Math.min(-3, (show.ext?.back ?? -6) + 1.0);
    const ry = st.dj_y_m != null ? st.dj_y_m + 0.4 : Math.max(back + 0.5, -4.5), rd = 2.2, rw = Math.min(5, st.width_m * 0.3);
    by = ry - 0.4;
    if (!onFloor) {
      box(-0.5, st.width_m + 0.5, back, -0.2, 0, 0.15, "#0c0d12", "#101219", "#1d2029");       // stage deck
      box(cx - rw / 2, cx + rw / 2, ry - rd, ry, 0.15, 0.95, "#11131a", "#161922", "#262a35");  // DJ riser
      solids.push([[cx - rw / 2, ry - rd, 0.15], [cx + rw / 2, ry, 0.95]]);
      bz = 0.95;
    }
  }
  const bw = big && !onFloor ? 2.4 : 1.6, bh = onFloor ? 0.85 : 1.05;
  // the DJ (behind the booth): body and head
  const dy = by - 0.55;
  poly([[cx - 0.25, dy, bz + 0.9], [cx + 0.25, dy, bz + 0.9], [cx + 0.22, dy, bz + 1.5], [cx - 0.22, dy, bz + 1.5]], "#07080b");
  const hp = P([cx, dy, bz + 1.68]);
  if (hp) { ctx.fillStyle = "#07080b"; ctx.beginPath(); ctx.arc(hp[0], hp[1], 0.12 * hp[3], 0, 7); ctx.fill(); }
  // the booth: a table with a front panel, decks on top with a few lit controls
  box(cx - bw / 2, cx + bw / 2, by - 0.7, by, bz, bz + bh, "#14161e", "#1b1e28", "#2a2e3a");
  solids.push([[cx - bw / 2, by - 0.7, bz], [cx + bw / 2, by, bz + bh]]);  // beams stop on it, not the floor past it
  for (const off of [-0.55, 0, 0.55]) {
    const w = off === 0 ? 0.35 : 0.42;
    box(cx + off * (bw / 2.4) - w / 2, cx + off * (bw / 2.4) + w / 2, by - 0.55, by - 0.12, bz + bh, bz + bh + 0.05,
        "#0d0e13", "#22252f", null);
    const led = P([cx + off * (bw / 2.4), by - 0.3, bz + bh + 0.06]);
    if (led) { ctx.fillStyle = off === 0 ? "rgba(255,204,51,.8)" : "rgba(122,162,255,.75)";
               ctx.beginPath(); ctx.arc(led[0], led[1], Math.max(1.2, 0.025 * led[3]), 0, 7); ctx.fill(); }
  }
  // a thin LED line along the booth front that picks up the pars' colour
  const pars = show.fixtures.map((f, i) => [f, frame.fx[i]]).filter(([f, x]) => f.kind === "par" && x);
  let c = [0.25, 0.3, 0.45], k = 0.35;
  if (pars.length) {
    c = [0, 1, 2].map(m => pars.reduce((t, [, x]) => t + x[1 + m] * x[0], 0) / pars.length);
    const mx = Math.max(...c, 1e-3); c = c.map(v => v / mx); k = Math.min(1, 0.25 + pars.reduce((t, [, x]) => t + x[0], 0) / pars.length);
  }
  const a = P([cx - bw / 2, by, bz + bh - 0.1]), b = P([cx + bw / 2, by, bz + bh - 0.1]);
  if (a && b) { ctx.strokeStyle = rgb(c, 0.8 * k); ctx.lineWidth = Math.max(1.5, 0.02 * a[3]);
                ctx.beginPath(); ctx.moveTo(a[0], a[1]); ctx.lineTo(b[0], b[1]); ctx.stroke(); }
}

// a 30 cm box truss (quatro): four chords with lacing; vertical ones stand on a base plate, round ones follow the arc
function drawTruss(P, t, line) {
  const r = (t.rot_deg || 0) * Math.PI / 180, L = t.length_m || 2, h = 0.15, col = "#3a3f4e";
  if (t.vertical) {
    const z0 = 0, z1 = (t.z_m || 0) + L / 2;
    for (const [dx, dy] of [[-h, -h], [h, -h], [h, h], [-h, h]]) line([t.x_m + dx, t.y_m + dy, z0], [t.x_m + dx, t.y_m + dy, z1], col);
    for (let z = 0.25; z < z1; z += 0.5) line([t.x_m - h, t.y_m - h, z], [t.x_m + h, t.y_m - h, z + 0.25], "#2a2e3a");
    return;
  }
  if (t.type === "case") {  // a flight case on the floor: its box, the lid at z_m, corner edges darker
    const w = L / 2, d = (t.depth_m || 0.6) / 2, z = t.z_m || 0.7, c = Math.cos(r), s = Math.sin(r);
    const at = (lx, ly, zz) => [t.x_m + c * lx - s * ly, t.y_m + s * lx + c * ly, zz];
    const cs = [[-w, -d], [w, -d], [w, d], [-w, d]];
    for (let k = 0; k < 4; k++) {
      const [ax, ay] = cs[k], [bx, by] = cs[(k + 1) % 4];
      line(at(ax, ay, z), at(bx, by, z), col);
      line(at(ax, ay, 0), at(bx, by, 0), "#2a2e3a");
      line(at(ax, ay, 0), at(ax, ay, z), col);
    }
    return;
  }
  if (t.shape === "carre") {  // a carré: four straight trusses round it, a tower under each corner (to the floor)
    const w = (t.width_m || 3) / 2, d = (t.depth_m || 3) / 2, c = Math.cos(r), s = Math.sin(r);
    const at = (lx, ly) => [t.x_m + c * lx - s * ly, t.y_m + s * lx + c * ly];
    for (const [lx, ly, len, rot] of [[0, d, 2 * w, 0], [0, -d, 2 * w, 0], [w, 0, 2 * d, 90], [-w, 0, 2 * d, 90]]) {
      const [x, y] = at(lx, ly);
      drawTruss(P, {x_m: x, y_m: y, z_m: t.z_m, length_m: len, rot_deg: (t.rot_deg || 0) + rot}, line);
    }
    for (const [lx, ly] of [[w, d], [w, -d], [-w, -d], [-w, d]]) {
      const [x, y] = at(lx, ly), H = t.z_m + h;
      drawTruss(P, {x_m: x, y_m: y, z_m: H / 2, length_m: H, rot_deg: t.rot_deg || 0, vertical: true}, line);
    }
    return;
  }
  if (t.shape === "circle") {  // a round truss: the chords follow the arc (amadeus/rig/trusses.py), its middle
    const R = (t.diameter_m || 4) / 2, arc = Math.min(360, t.arc_deg || 360) * Math.PI / 180;  // facing the audience
    const ring = (u, sv, sz) => { const a = r + Math.PI / 2 - u / R, q = R + sv;
                                  return [t.x_m + q * Math.cos(a), t.y_m + q * Math.sin(a), t.z_m + sz]; };
    const C = arc * R, n = Math.max(12, Math.ceil(C / 0.3));
    for (let k = 0; k < n; k++) {
      const u0 = -C / 2 + C * k / n, u1 = -C / 2 + C * (k + 1) / n;
      for (const [sv, sz] of [[-h, -h], [h, -h], [h, h], [-h, h]]) line(ring(u0, sv, sz), ring(u1, sv, sz), col);
      if (k % 2 === 0) { line(ring(u0, -h, -h), ring(u1, -h, h), "#2a2e3a"); line(ring(u0, h, -h), ring(u1, h, h), "#2a2e3a"); }
    }
    return;
  }
  const ax = [Math.cos(r), Math.sin(r)], nx = [-Math.sin(r), Math.cos(r)];
  if (t.type === "scaffold") {  // a wall of tube: two frames of standards and ledgers, every other bay braced
    const H = t.z_m, D = t.depth_m ?? 1, bays = Math.max(1, Math.round(L / (t.bay_m || 2.5))), lifts = Math.max(1, Math.round(H / (t.lift_m || 1)));
    const at = (u, v, z) => [t.x_m + ax[0] * u + nx[0] * v, t.y_m + ax[1] * u + nx[1] * v, z];
    for (const v of [D / 2, -D / 2]) {
      for (let k = 0; k <= bays; k++) { const u = -L / 2 + L * k / bays; line(at(u, v, 0), at(u, v, H + 0.3), col); }
      for (let j = 1; j <= lifts; j++) line(at(-L / 2, v, H * j / lifts), at(L / 2, v, H * j / lifts), col);
      for (let k = 0; k < bays; k += 2) {
        const u = -L / 2 + L * k / bays, u1 = u + L / bays;
        for (let j = 0; j < lifts; j++) line(at(j % 2 ? u1 : u, v, H * j / lifts), at(j % 2 ? u : u1, v, H * (j + 1) / lifts), "#2a2e3a");
      }
    }
    for (let k = 0; k <= bays; k++) { const u = -L / 2 + L * k / bays;
      for (let j = 1; j <= lifts; j++) line(at(u, -D / 2, H * j / lifts), at(u, D / 2, H * j / lifts), "#2a2e3a"); }
    return;
  }
  if (t.type === "bridge" || t.type === "tbar") {  // a light stand: the bar, a tripod under each end (a T-bar: the middle)
    const z = t.z_m, on = u => [t.x_m + ax[0] * u, t.y_m + ax[1] * u, z];
    if (t.bar === "deco") {  // a triangle of deco truss, point up, laced
      const pts = [[-0.11, -0.095], [0.11, -0.095], [0, 0.095]];
      const de = (u, [sv, sz]) => [t.x_m + ax[0] * u + nx[0] * sv, t.y_m + ax[1] * u + nx[1] * sv, z + sz];
      for (const p of pts) line(de(-L / 2, p), de(L / 2, p), col);
      const bays = Math.max(1, Math.round(L / 0.22));
      for (let i = 0; i < 3; i++) for (let k = 0; k < bays; k++) {
        const a = pts[i], b = pts[(i + 1) % 3], u = -L / 2 + L * k / bays;
        line(de(u, k % 2 ? b : a), de(u + L / bays, k % 2 ? a : b), "#2a2e3a");
      }
    } else line(on(-L / 2), on(L / 2), col);
    const spread = Math.min(0.75, 0.25 + z * 0.15), hub = Math.min(0.7, z * 0.3);
    for (const u of t.type === "tbar" ? [0] : [-(L / 2 - 0.05), L / 2 - 0.05]) {
      const [fx, fy] = on(u);
      line([fx, fy, 0], [fx, fy, t.bar === "deco" ? z - 0.095 : z], col);
      // a bridge's tripods with one leg in along the bar (they stick out least past its ends), a T-bar's to the crowd
      const first = t.type === "tbar" ? r + Math.PI / 2 : Math.atan2(t.y_m - fy, t.x_m - fx);
      for (let k = 0; k < 3; k++) {
        const a = k / 3 * 2 * Math.PI + first;
        line([fx, fy, hub], [fx + Math.cos(a) * spread, fy + Math.sin(a) * spread, 0], "#2a2e3a");
      }
    }
    return;
  }
  const at = (u, sv, sz) => [t.x_m + ax[0] * u + nx[0] * sv, t.y_m + ax[1] * u + nx[1] * sv, t.z_m + sz];
  for (const [sv, sz] of [[-h, -h], [h, -h], [h, h], [-h, h]]) line(at(-L / 2, sv, sz), at(L / 2, sv, sz), col);
  for (let u = -L / 2; u < L / 2 - 0.25; u += 0.5) {
    line(at(u, -h, -h), at(u + 0.25, -h, h), "#2a2e3a"); line(at(u, h, -h), at(u + 0.25, h, h), "#2a2e3a");
  }
}

// a zone (rig editor): dashed outline, blue = keep out, green = keep in, red = laser safety
function drawZone(P, z) {
  const r = (z.rot_deg || 0) * Math.PI / 180, t = (z.tilt_deg || 0) * Math.PI / 180, c = z.center, sz = z.size;
  const u = [Math.cos(r), Math.sin(r), 0], f = [-Math.sin(r), Math.cos(r), 0];
  let v, n, pts;
  const at = (a, b, k) => [0, 1, 2].map(i => c[i] + u[i] * a + v[i] * b + (n ? n[i] * k : 0));
  if (z.shape === "box") {
    v = f; n = [0, 0, 1];
    const [w, d, h] = [sz[0] / 2, (sz[1] || 1) / 2, (sz[2] || 1) / 2];
    pts = [[-w, -d, -h], [w, -d, -h], [w, d, -h], [-w, d, -h], [-w, -d, h], [w, -d, h], [w, d, h], [-w, d, h]].map(p => at(...p));
  } else {
    v = [0, 1, 2].map(i => [0, 0, 1][i] * Math.cos(t) - f[i] * Math.sin(t)); n = null;
    const [w, h] = [sz[0] / 2, (sz[1] || 1) / 2];
    pts = [[-w, -h], [w, -h], [w, h], [-w, h]].map(p => at(p[0], p[1], 0));
  }
  const edges = z.shape === "box" ? [[0,1],[1,2],[2,3],[3,0],[4,5],[5,6],[6,7],[7,4],[0,4],[1,5],[2,6],[3,7]] : [[0,1],[1,2],[2,3],[3,0]];
  ctx.save();
  ctx.globalCompositeOperation = "source-over";
  ctx.setLineDash([6, 5]);
  ctx.lineWidth = Math.max(1, cv.width / 900);
  ctx.strokeStyle = z.kind === "laser_out" ? "rgba(255,80,60,0.8)" : z.kind === "keep_in" ? "rgba(60,230,130,0.7)" : "rgba(90,150,255,0.8)";
  edges.forEach(([a, b]) => { const p = P(pts[a]), q = P(pts[b]); if (!p || !q) return;
    ctx.beginPath(); ctx.moveTo(p[0], p[1]); ctx.lineTo(q[0], q[1]); ctx.stroke(); });
  ctx.restore();
}

// smoke machines: each burst leaves a plume that drifts out of the nozzle and lingers, and the room slowly
// fills with haze (the engine sends each machine's output now, 0..1, in frame.fog)
const puffs = {};
let roomHaze = 0, fogAt = performance.now();
function updateFog() {
  const now = performance.now(), dt = Math.min(0.2, (now - fogAt) / 1000); fogAt = now;
  let sum = 0;
  for (const fx of show.fixtures) {
    if (fx.kind !== "smoke") continue;
    const out = frame.fog?.[fx.id] || 0, p = (puffs[fx.id] ||= { v: 0, age: 9 });
    if (out > 0) { p.v = Math.max(p.v, out); p.age = 0; } else { p.v *= Math.exp(-dt / 2.5); p.age += dt; }
    sum += out;
  }
  roomHaze = Math.min(1, roomHaze * Math.exp(-dt / 90) + sum * dt * 0.08);
}
function drawSmoke(P, fx, t) {
  const p = puffs[fx.id]; if (!p || p.v < 0.02) return;
  const d = fx.dir || [0, 0.98, 0.17], reach = 0.6 + 2.2 * Math.min(1, p.age / 2 + p.v * 0.6);
  for (let k = 0; k < 9; k++) {
    const u = (k + 0.5) / 9, wob = Math.sin(t * 0.7 + k * 1.7) * 0.12 * u;
    const q = P([fx.pos[0] + d[0] * reach * u + wob, fx.pos[1] + d[1] * reach * u, fx.pos[2] + d[2] * reach * u + 0.35 * u * u]);
    if (!q) continue;
    const r = (0.12 + 0.75 * u) * q[3], a = 0.16 * p.v * (1 - 0.6 * u);
    const g = ctx.createRadialGradient(q[0], q[1], 0, q[0], q[1], r);
    g.addColorStop(0, `rgba(205,210,222,${a})`); g.addColorStop(1, "rgba(205,210,222,0)");
    ctx.fillStyle = g; ctx.beginPath(); ctx.arc(q[0], q[1], r, 0, 7); ctx.fill();
  }
}

function draw() {
  requestAnimationFrame(draw);
  const W = cv.width, H = cv.height;
  ctx.globalCompositeOperation = "source-over";
  ctx.fillStyle = "#020205"; ctx.fillRect(0, 0, W, H);
  if (!show || !frame) return;
  const st = show.stage, P = camera(W, H);

  // floor grid: stage (y < 0) and dance floor (y > 0)
  ctx.lineWidth = Math.max(1, W / 900);
  const line = (a, b, col) => { const p = P(a), q = P(b); if (!p || !q) return;
    ctx.strokeStyle = col; ctx.beginPath(); ctx.moveTo(p[0], p[1]); ctx.lineTo(q[0], q[1]); ctx.stroke(); };
  const back = Math.floor(Math.min(-3, show.ext?.back ?? -3)), front = Math.ceil(Math.max(7, (st.room_depth_m || 6)));
  for (let x = -2; x <= st.width_m + 2; x += 1) line([x, back, 0], [x, front, 0], "#10121a");
  for (let y = back; y <= front; y += 1) line([-2, y, 0], [st.width_m + 2, y, 0], y === 0 ? "#2a2f3d" : "#10121a");

  drawScenery(P, st);

  // trusses from the set (the rig editor places them); without them: a short stand/hang line per head
  const trusses = show.trusses || [];
  trusses.forEach(t => drawTruss(P, t, line));
  if (new URLSearchParams(location.search).has("zones")) (show.zones || []).forEach(z => drawZone(P, z));
  show.fixtures.forEach(fx => {
    if (fx.kind !== "head" || trusses.length || fx.part_of) return;  // (a GigBAR's movers: its own stand, below)
    if (fx.mount === "hang") line([fx.pos[0], fx.pos[1], fx.pos[2] + 0.15], [fx.pos[0], fx.pos[1], fx.pos[2] + 0.6], "#2a2e3a");
    else line([fx.pos[0], fx.pos[1], 0], [fx.pos[0], fx.pos[1], fx.pos[2] - 0.15], "#2a2e3a");
  });

  ctx.globalCompositeOperation = "lighter";
  updateFog();
  if (roomHaze > 0.01) { ctx.fillStyle = `rgba(150,158,175,${0.07 * roomHaze})`; ctx.fillRect(0, 0, cv.width, cv.height); }
  show.fixtures.forEach(fx => { if (fx.kind === "smoke") drawSmoke(P, fx, frame.t); });
  const spots = [];
  // many beams add up: keep the total brightness of a 60-head rig in range (2-4 heads: unchanged)
  const nHeads = show.fixtures.filter(f => f.kind === "head").length;
  const density = Math.min(1, 3 / Math.sqrt(Math.max(nHeads, 1)));
  const now = performance.now(), gdt = Math.min(0.2, (now - goboClock) / 1000);
  goboClock = now;
  const laserBeams = (fx, beams, dim) => {
    const s = P(fx.pos); if (!s) return;
    const thin = 1 / Math.sqrt(Math.max(1, beams.length / 6));  // dense fans: thinner, fainter lines
    let hot = [0, 0, 0];
    beams.forEach(b => {
      const rd = [b[0], b[1], b[2]], col = [b[3], b[4], b[5]], a = b[6] * dim;
      if (a <= 0.02) return;
      const end = beamEnd(fx.pos, rd, st, 1.2), e = P(end.p); if (!e) return;
      for (const [w, al] of [[5, 0.08], [1.8, 0.35], [0.7, 0.9]]) {
        ctx.strokeStyle = rgb(col, al * a * (w > 1 ? thin : 1)); ctx.lineWidth = w * devicePixelRatio * (w > 1 ? thin : 1);
        ctx.beginPath(); ctx.moveTo(s[0], s[1]); ctx.lineTo(e[0], e[1]); ctx.stroke();
      }
      hot = hot.map((x, m) => x + col[m] * a / beams.length);
      if (end.surf !== "air") spots.push({ e, rEnd: 2.5 * devicePixelRatio, c: col, dim: a * 0.7, surf: end.surf, d: rd });
    });
    const hm = Math.max(...hot, 0.01), r = 9 * devicePixelRatio;
    const g = ctx.createRadialGradient(s[0], s[1], 0, s[0], s[1], r);
    g.addColorStop(0, `rgba(255,255,255,${Math.min(1, dim)})`); g.addColorStop(0.3, rgb(hot.map(x => x / hm), 0.8 * dim));
    g.addColorStop(1, rgb(hot.map(x => x / hm), 0));
    ctx.fillStyle = g; ctx.beginPath(); ctx.arc(s[0], s[1], r, 0, 7); ctx.fill();
  };
  show.fixtures.forEach((fx, i) => {
    const f = frame.fx[i]; if (!f) return;
    const { c, dim } = colourOf(f);
    // an effect light's party laser, while the show lights it: its dots, whatever its LEDs do (dark or not)
    if (fx.kind !== "laser" && frame.lz?.[i]?.length) laserBeams(fx, frame.lz[i], 1);
    if (dim <= 0.01) return;
    if (fx.kind === "head") {
      const d = frame.dirs?.[i]; if (!d) return;
      const fxName = frame.beam?.[i] || "open";
      // a gobo in the beam: [picture, next, slide, turns/s, shakes/s, prism]; it turns on our own clock
      const gobo = frame.gobo?.[i];
      if (gobo) goboTurn[i] = ((goboTurn[i] || 0) + gobo[3] * 2 * Math.PI * gdt) % (2 * Math.PI);
      if (gobo?.length >= 10) {  // [6] second wheel's picture, [7] its scroll, [8] animation wheel, [9] its turn
        layerScroll[i] = ((layerScroll[i] || 0) + gobo[7] * gdt) % 64;
        animTurn[i] = ((animTurn[i] || 0) + gobo[9] * 2 * Math.PI * gdt) % (2 * Math.PI);
      }
      // prism: three beams a few degrees apart (rotating for prism_spin, or with the gobo); frost: one wide, soft beam
      const rays = (fxName.startsWith("prism") || gobo?.[5]) ? [0, 1, 2].map(k => {
        const a = (gobo ? goboTurn[i] : fxName !== "prism" ? frame.t * 2.5 : 0) + k * 2.094, off = 0.07;
        const side = Math.abs(d[2]) > 0.9 ? [1, 0, 0] : [0, 0, 1];
        const u = [d[1] * side[2] - d[2] * side[1], d[2] * side[0] - d[0] * side[2], d[0] * side[1] - d[1] * side[0]];
        const ul = Math.hypot(...u), v = [d[1] * u[2] - d[2] * u[1], d[2] * u[0] - d[0] * u[2], d[0] * u[1] - d[1] * u[0]];
        const r = [0, 1, 2].map(m => d[m] + off * (Math.cos(a) * u[m] / ul + Math.sin(a) * v[m] / ul));
        const rl = Math.hypot(...r); return r.map(x => x / rl);
      }) : [d];
      // the real lens with the zoom the show sends (the same light spread wider: dimmer, BeamLight); frost: wide, soft
      const frost = fxName === "frost", zoom = frame.zoom?.[i] ?? 0;
      const lens = fx.beam_deg + ((fx.beam_wide ?? fx.beam_deg) - fx.beam_deg) * zoom;
      const light = (rays.length > 1 ? dim * 0.6 : dim) * density * (fx.flux ?? 1);
      const tan = deg => Math.tan(deg * Math.PI / 360);
      if (fx.lenses) {  // a bee eye: a narrow beam from each lens it lights, fanning apart as the zoom opens, turning
        const bee = frame.bee?.[i], n = fx.lenses, { spots: cells, rings } = honeycomb(n);
        if (bee) beeRoll[i] = ((beeRoll[i] || 0) + bee[0] * 2 * Math.PI * gdt) % (2 * Math.PI);
        const up = fx.up || [0, 0, -1], cr = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
        let t = cr(up, d);
        if (Math.hypot(...t) < 0.05) t = Math.abs(d[2]) > 0.9 ? [1, 0, 0] : cr(d, [0, 0, 1]);
        const tl = Math.hypot(...t), bx = t.map(x => x / tl), by = cr(d, bx), ro = beeRoll[i] || 0;
        const ax = bx.map((x, m) => x * Math.cos(ro) + by[m] * Math.sin(ro)), ay = by.map((y, m) => y * Math.cos(ro) - bx[m] * Math.sin(ro));
        const scale = Math.min(1.5, Math.max(0.6, Math.max(fx.size?.[0] ?? 0.55, fx.size?.[2] ?? 0.55) / 0.55));
        const pitch = 0.175 * scale * 0.9 / (rings + 0.5), front = 0.24 * scale * 0.35;
        const fan = Math.tan((7 + lens * 0.3) * Math.PI / 180) / Math.max(rings, 1), each = light * 1.1 / Math.sqrt(n);
        cells.forEach((q, k) => {
          const share = bee ? (bee[k + 1] ?? 1) : 1; if (share <= 0.01) return;
          const off = [0, 1, 2].map(m => ax[m] * q[0] + ay[m] * q[1]);
          const from = [0, 1, 2].map(m => fx.pos[m] + d[m] * front + off[m] * pitch);
          let rd = [0, 1, 2].map(m => d[m] + off[m] * fan); const rl = Math.hypot(...rd); rd = rd.map(x => x / rl);
          const end = beamEnd(from, rd, st), deg = Math.max(lens, 0.5), R = Math.max(0.02, end.t * tan(deg));
          const b = drawBeam(P, from, end.p, end.t, deg, c, each * share * BeamLight.haze, BeamLight.stops(end.t, R));
          if (b && end.surf !== "air") spots.push({ ...b, c, dim: each * share * 0.8 * BeamLight.gain(R), surf: end.surf, d: rd, gobo: -1 });
        });
        return;
      }
      rays.forEach(rd => {
        const end = beamEnd(fx.pos, rd, st), lands = end.surf !== "air";
        if (gobo) {
          // a gobo is projected with the lens as it is: its shaft as bright as its light at half its width, its
          // picture as its light over its size
          const deg = Math.max(lens, 1), R = Math.max(0.06, end.t * tan(deg)), a = light * 1.1;
          const b = drawBeam(P, fx.pos, end.p, end.t, deg, c, a * BeamLight.gain((0.05 + R) / 2));
          if (b && lands) {
            const wobble = gobo[4] ? Math.sin(frame.t * gobo[4] * 2 * Math.PI) * 0.25 : 0;
            const pic = gobo[2] < 0.5 ? gobo[0] : gobo[1];  // the wheel between two: the nearer one
            const more = gobo.length >= 10;
            spots.push({ ...b, c, dim: a * 0.75 * BeamLight.gain(R), surf: end.surf, d: rd, gobo: pic,
                         turn: (gobo[5] ? 0 : goboTurn[i] || 0) + wobble,
                         layer: more && gobo[6] > -1.5 ? { pic: gobo[6], scroll: layerScroll[i] || 0 } : null,
                         anim: more && gobo[8] ? animTurn[i] || 0 : null });
          }
          return;
        }
        // the field cone first (a faint glow round it), then the core at the beam angle
        const beamDeg = frost ? Math.max(fx.beam_wide ?? 25, 25) : Math.max(lens, 0.5);
        const field = frost ? 1.4 : (fx.field ?? BeamLight.field);
        for (const [deg, k] of [[BeamLight.fieldDeg(beamDeg, field), BeamLight.fieldGlow], [beamDeg, 1]]) {
          const R = Math.max(0.03, end.t * tan(deg));
          const b = drawBeam(P, fx.pos, end.p, end.t, deg, c, light * k * BeamLight.haze, BeamLight.stops(end.t, R));
          if (b && lands) spots.push({ ...b, c, dim: light * k * 0.8 * BeamLight.gain(R), surf: end.surf, d: rd, gobo: -1 });
        }
      });
    } else if (fx.kind === "laser") {
      // lasers: razor-thin beams, each with its own colour and brightness (fans, sheets, tunnels, ripples),
      // reaching out over the crowd almost to the viewer; a hot spot at the aperture
      const beams = frame.lz?.[i]; if (beams) laserBeams(fx, beams, dim);
    } else if (fx.kind === "blinder") {
      // stage blinder: two warm lamp faces and a wide, short blast of light into the audience
      const p = P(fx.pos); if (!p) return;
      const d = fx.dir || [0, 1, 0.12], end = beamEnd(fx.pos, d, st);
      drawBeam(P, fx.pos, end.p, Math.min(end.t, 5), 70, c, dim * 0.55);
      for (const off of [-0.07, 0.07]) {
        const q = P([fx.pos[0] + off, fx.pos[1] + 0.05, fx.pos[2]]); if (!q) continue;
        const r = 0.16 * q[3] * (1 + 2.5 * dim), g = ctx.createRadialGradient(q[0], q[1], 0, q[0], q[1], r);
        g.addColorStop(0, `rgba(255,255,240,${Math.min(1, dim * 1.2)})`); g.addColorStop(0.35, rgb(c, 0.8 * dim)); g.addColorStop(1, rgb(c, 0));
        ctx.fillStyle = g; ctx.beginPath(); ctx.arc(q[0], q[1], r, 0, 7); ctx.fill();
      }
    } else if (fx.kind === "strobe") {
      // a strobe: a white flash from its face that lights the room for a moment, kept gentle on screen (ten of
      // them flashing on the beat must not hurt the eyes of whoever watches)
      const p = P(fx.pos); if (!p) return;
      const d = fx.dir || [0, 1, 0.14], end = beamEnd(fx.pos, d, st);
      drawBeam(P, fx.pos, end.p, Math.min(end.t, 7), 100, [1, 1, 1], dim * 0.3);
      const r = 0.5 * p[3] * (1 + 1.5 * dim), g = ctx.createRadialGradient(p[0], p[1], 0, p[0], p[1], r);
      g.addColorStop(0, `rgba(255,255,255,${Math.min(0.8, dim * 0.8)})`); g.addColorStop(0.3, `rgba(220,235,255,${0.25 * dim})`);
      g.addColorStop(1, "rgba(200,220,255,0)");
      ctx.fillStyle = g; ctx.beginPath(); ctx.arc(p[0], p[1], r, 0, 7); ctx.fill();
      ctx.fillStyle = `rgba(255,255,255,${0.02 * dim})`; ctx.fillRect(0, 0, cv.width, cv.height);  // the room lights up
    } else if (fx.body === "tube") {  // an LED tube glows all round, no beam: a soft halo along the cell
      const p = P(fx.pos);
      if (p) {
        const r = Math.max(0.12, 1.5 * (fx.length || 1) / (fx.cells || 1)) * p[3], g = ctx.createRadialGradient(p[0], p[1], 0, p[0], p[1], r);
        g.addColorStop(0, rgb(c, 0.45 * dim)); g.addColorStop(1, rgb(c, 0));
        ctx.fillStyle = g; ctx.beginPath(); ctx.arc(p[0], p[1], r, 0, 7); ctx.fill();
      }
    } else {
      const d = fx.dir || [0, 0.18, 1], end = beamEnd(fx.pos, d, st);  // up-lighter, slightly towards the crowd
      // the cells of a bar share its light: many small beams, not many full-strength ones
      const cellK = fx.cells > 1 ? 1 / Math.sqrt(fx.cells) : 1;
      const zoom = frame.zoom?.[i];  // a wash with a zoom opens as the show sends it
      const lens = zoom != null ? fx.beam_deg + ((fx.beam_wide ?? fx.beam_deg) - fx.beam_deg) * zoom : Math.min(fx.beam_deg || 28, 40);
      drawBeam(P, fx.pos, end.p, Math.min(end.t, 3.5), lens, c, dim * 0.8 * cellK);
      const p = P(fx.pos);
      if (p) {
        const r = 0.6 * p[3], g = ctx.createRadialGradient(p[0], p[1], 0, p[0], p[1], r);
        g.addColorStop(0, rgb(c, 0.5 * dim)); g.addColorStop(1, rgb(c, 0));
        ctx.fillStyle = g; ctx.beginPath(); ctx.ellipse(p[0], p[1], r, r * 0.4, 0, 0, 7); ctx.fill();
      }
    }
  });
  // where beams land: the clearest view of sync / mirror / focus / cross
  spots.forEach(({ e, rEnd, c, dim, surf, d, gobo, turn, layer, anim }) => {
    const squash = surf === "floor" ? Math.max(0.25, Math.min(1, Math.abs(d[2]) * 0.8)) : surf === "wall" ? 0.9 : 0.5;
    const pic = gobo >= 0 ? goboTinted(gobo, c) : null;
    if (pic) {  // the gobo's pattern where the beam lands, turning in its slot
      const r = rEnd * 1.15;
      ctx.save(); ctx.translate(e[0], e[1]); ctx.scale(1, squash); ctx.rotate(turn || 0);
      ctx.globalAlpha = Math.min(1, dim * 1.2); ctx.drawImage(pic, -r, -r, 2 * r, 2 * r);
      if (layer || anim !== null) {  // what lies over the gobo: shade the spot where it holds the light back
        ctx.beginPath(); ctx.arc(0, 0, r, 0, 7); ctx.clip();
        ctx.globalCompositeOperation = "source-over"; ctx.fillStyle = "#000";
        if (layer) {  // the second wheel's gobo sliding by: a picture's dark parts, or soft leaves
          const off = (((layer.scroll % 1) + 1.5) % 1 - 0.5) * 2.3 * r;
          const two = layer.pic >= 0 ? goboShade(layer.pic) : null;
          ctx.globalAlpha = two ? 0.85 : 0.45;
          if (two) ctx.drawImage(two, off - r, -r, 2 * r, 2 * r);
          else for (let k = -3; k <= 3; k++) { ctx.beginPath(); ctx.ellipse(off + k * r * 0.55, (k % 2) * r * 0.3, r * 0.16, r * 0.3, k, 0, 7); ctx.fill(); }
        }
        if (anim !== null) {  // the animation wheel: slits of a big turning disc below the gate run across the beam
          ctx.globalAlpha = 0.5;
          for (let k = 0; k < 34; k++) {
            const a = anim + k * 2 * Math.PI / 34;
            ctx.beginPath(); ctx.moveTo(0, 2.4 * r); ctx.arc(0, 2.4 * r, 3.6 * r, a, a + Math.PI / 68); ctx.fill();
          }
        }
      }
      ctx.restore();
      return;
    }
    const r = rEnd * 1.4, g = ctx.createRadialGradient(e[0], e[1], 0, e[0], e[1], r);
    g.addColorStop(0, rgb(c, 0.9 * dim)); g.addColorStop(1, rgb(c, 0));
    ctx.fillStyle = g; ctx.beginPath(); ctx.ellipse(e[0], e[1], r, r * squash, 0, 0, 7); ctx.fill();
  });

  // housings of bars (LED bars, moving bars, Sunstrips): one box along the bar, behind its cells
  ctx.globalCompositeOperation = "source-over";
  const bars = {};
  show.fixtures.forEach(fx => { if (fx.cells > 1 || fx.body === "tube") (bars[fx.fixture] ||= []).push(fx); });
  Object.values(bars).forEach(cells => {
    const f = cells[0], L = f.length || 1, r = (f.rot || 0) * Math.PI / 180;
    const cx = cells.reduce((t, c) => t + c.pos[0], 0) / cells.length, cy = cells.reduce((t, c) => t + c.pos[1], 0) / cells.length;
    const cz = cells.reduce((t, c) => t + c.pos[2], 0) / cells.length;
    // a standing tube: upright from its base; a bar (or a hung tube): along its rotation
    const a = f.upright ? P([cx, cy, cz - L / 2]) : P([cx - Math.cos(r) * L / 2, cy - Math.sin(r) * L / 2, f.pos[2]]);
    const b = f.upright ? P([cx, cy, cz + L / 2]) : P([cx + Math.cos(r) * L / 2, cy + Math.sin(r) * L / 2, f.pos[2]]);
    if (!a || !b) return;
    const tube = f.body === "tube";  // a slim frosted stick, not a box
    ctx.strokeStyle = tube ? "#4a4e58" : "#2a2e3a"; ctx.lineCap = "round";
    ctx.lineWidth = Math.max(tube ? 2 : 3, (tube ? 0.05 : 0.14) * (a[3] + b[3]) / 2);
    ctx.beginPath(); ctx.moveTo(a[0], a[1]); ctx.lineTo(b[0], b[1]); ctx.stroke(); ctx.lineCap = "butt";
  });

  // a GigBAR (several lights on one bar, part_of): the black rail under its lights, a T-bar post down to the floor
  const gigs = {};
  show.fixtures.forEach(fx => { if (fx.part_of) (gigs[fx.part_of] ||= []).push(fx); });
  Object.values(gigs).forEach(parts => {
    const f = parts[0], r = (f.rot || 0) * Math.PI / 180, ux = Math.cos(r), uy = Math.sin(r);
    const cx = parts.reduce((t, q) => t + q.pos[0], 0) / parts.length, cy = parts.reduce((t, q) => t + q.pos[1], 0) / parts.length;
    const reach = Math.max(...parts.map(q => Math.abs((q.pos[0] - cx) * ux + (q.pos[1] - cy) * uy))) + 0.08;
    const z = f.pos[2] + (f.mount === "hang" ? 0.1 : -0.1);
    const a = P([cx - ux * reach, cy - uy * reach, z]), b = P([cx + ux * reach, cy + uy * reach, z]);
    if (!a || !b) return;
    ctx.strokeStyle = "#2a2e3a";
    if (f.mount === "stand" && !f.truss) {  // its stand
      const top = P([cx, cy, z]), foot = P([cx, cy, 0]);
      if (top && foot) {
        ctx.lineWidth = Math.max(1, 0.03 * top[3]);
        ctx.beginPath(); ctx.moveTo(top[0], top[1]); ctx.lineTo(foot[0], foot[1]); ctx.stroke();
      }
    }
    ctx.lineWidth = Math.max(2, 0.06 * (a[3] + b[3]) / 2);
    ctx.beginPath(); ctx.moveTo(a[0], a[1]); ctx.lineTo(b[0], b[1]); ctx.stroke();
  });

  // fixture bodies and lenses on top
  show.fixtures.forEach((fx, i) => {
    const p0 = P(fx.pos), f = frame.fx[i]; if (!p0 || !f) return;
    // a light on a GigBAR is small: ~11 cm apart along its bar
    const p = fx.part_of ? [p0[0], p0[1], p0[2], p0[3] * 0.45] : p0;
    const { c, dim } = colourOf(f);
    ctx.globalCompositeOperation = "source-over";
    ctx.fillStyle = "#2a2e3a";
    if (fx.kind === "smoke") {  // a long box with its nozzle; a small ready light, bright while it fires
      const s = 0.12 * p[3], out = frame.fog?.[fx.id] || 0;
      ctx.fillRect(p[0] - s * 1.6, p[1] - s * 0.7, s * 3.2, s * 1.4);
      ctx.fillStyle = "#3a3f4e"; ctx.beginPath(); ctx.arc(p[0], p[1], s * 0.45, 0, 7); ctx.fill();
      ctx.fillStyle = out > 0 ? "rgba(255,170,60,0.95)" : "rgba(80,200,120,0.6)";
      ctx.beginPath(); ctx.arc(p[0] + s * 1.2, p[1] - s * 0.35, Math.max(1.2, s * 0.12), 0, 7); ctx.fill();
      return;
    }
    if (fx.body === "effect") {  // a party effect light: a box, the dome lens in its middle, LED windows either side
      const s = 0.12 * p[3];
      ctx.fillRect(p[0] - s * 1.3, p[1] - s, s * 2.6, s * 2);
      ctx.fillStyle = "#3a3f4e"; ctx.beginPath(); ctx.arc(p[0], p[1], s * 0.75, 0, 7); ctx.fill();
      ctx.globalCompositeOperation = "lighter";
      ctx.fillStyle = rgb(c, Math.min(1, dim * 1.2));
      ctx.beginPath(); ctx.arc(p[0], p[1], s * 0.62, 0, 7); ctx.fill();
      for (const x of [-1, 1]) for (const y of [-1, 1]) ctx.fillRect(p[0] + x * s * 1.05 - s * 0.15, p[1] + y * s * 0.45 - s * 0.15, s * 0.3, s * 0.3);
      return;
    }
    if (fx.body === "tube") {  // its stretch of the stick, lit in its colour
      const L = (fx.length || 1) / (fx.cells || 1) / 2, r = (fx.rot || 0) * Math.PI / 180;
      const ax = fx.upright ? [0, 0, L] : [Math.cos(r) * L, Math.sin(r) * L, 0];
      const a = P(fx.pos.map((v, k) => v - ax[k])), b = P(fx.pos.map((v, k) => v + ax[k]));
      if (!a || !b || dim <= 0.01) return;
      ctx.globalCompositeOperation = "lighter";
      ctx.strokeStyle = rgb(c, Math.min(1, dim * 1.3)); ctx.lineWidth = Math.max(1.5, 0.045 * p[3]);
      ctx.beginPath(); ctx.moveTo(a[0], a[1]); ctx.lineTo(b[0], b[1]); ctx.stroke();
      return;
    }
    const size = (fx.cells > 1 ? 0.05 : fx.kind === "head" ? 0.16 : fx.kind === "strobe" ? 0.2 : 0.1) * p[3];
    if (!(fx.cells > 1)) ctx.fillRect(p[0] - size, p[1] - size * 0.8, size * 2, size * 1.6);
    ctx.globalCompositeOperation = "lighter";
    // a head pointing at the viewer shows its bright lens (audience scanning: the hot spots you see)
    let flare = 1;
    const d = frame.dirs?.[i];
    if (fx.kind === "head" && d && show.eye) {
      const v = [show.eye[0] - fx.pos[0], show.eye[1] - fx.pos[1], show.eye[2] - fx.pos[2]], l = Math.hypot(...v);
      const facing = Math.max(0, (d[0] * v[0] + d[1] * v[1] + d[2] * v[2]) / l);
      flare = 1 + 3 * facing ** 6;
    }
    const R = size * 2.2 * flare;
    const g = ctx.createRadialGradient(p[0], p[1], 0, p[0], p[1], R);
    g.addColorStop(0, rgb(c, dim)); g.addColorStop(0.25, rgb(c, dim * (flare > 1.5 ? 0.6 : 0.4))); g.addColorStop(1, rgb(c, 0));
    ctx.fillStyle = g; ctx.beginPath(); ctx.arc(p[0], p[1], R, 0, 7); ctx.fill();
    const ring = frame.ring?.[i];  // a head's LED ring round the lens, in the colour it plays
    if (ring) {
      ctx.strokeStyle = rgb(ring, 0.9); ctx.lineWidth = Math.max(1, size * 0.22);
      ctx.beginPath(); ctx.arc(p[0], p[1], size * 0.75, 0, 7); ctx.stroke();
    }
    if (fx.lenses && dim > 0.01) {  // a bee eye's honeycomb: its lit lenses, turning with the front
      const bee = frame.bee?.[i], { spots: cells, rings } = honeycomb(fx.lenses), ro = beeRoll[i] || 0;
      const pitch = size * 0.85 / (rings + 0.5);
      cells.forEach((q, k) => {
        if (bee && !((bee[k + 1] ?? 1) > 0.01)) return;
        const x = q[0] * Math.cos(ro) - q[1] * Math.sin(ro), y = q[0] * Math.sin(ro) + q[1] * Math.cos(ro);
        ctx.fillStyle = rgb(c, Math.min(1, dim * 1.3));
        ctx.beginPath(); ctx.arc(p[0] + x * pitch, p[1] - y * pitch, Math.max(0.8, pitch * 0.38), 0, 7); ctx.fill();
      });
    }
  });
}
requestAnimationFrame(draw);

// why the quick (rule-based) plan is running: the AI plan is still being made, or rules were chosen
function rulesNote() {
  const st = (frame?.decks || []).map(d => d.status || {}).find(s => s.lights === "rules") || {};
  if (st.ai === "running")
    return `Quick plan for now: the AI is still deciding this track (${st.ai_done || 0}/${st.ai_total || "…"} phrases). ` +
           `It takes over as soon as it is done.`;
  if (st.stems === "running")
    return "Quick plan for now: the instruments are being separated first; then the AI decides this track.";
  if (st.ai === "failed") return "OpenAI refused the API key: the rule-based director lights this track.";
  return "The rule-based director has no probabilities. Choose OpenAI or a local decision model on the " +
         "<a href='/setup.html' style='color:inherit'>setup page</a> to let the AI decide.";
}

// what is ready per track: analysis, separated instruments, AI plan, and which plan the lights use now
const mmss = s => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
function stepChip(label, state, extra = "") {
  const icon = {done: "✓", running: "⧗", failed: "⚠", "n/a": "–"}[state] || "·";
  return `<span class="step ${state || "wait"}">${label} ${icon}${extra}</span>`;
}
function deckLine(d) {
  const s = d.status || {}, esc = t => String(t).replace(/[&<>]/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;"}[c]));
  const run = st => st === "running" && s.elapsed != null ? " " + mmss(s.elapsed) : "";
  const ai = s.ai === "running" ? ` ${s.ai_done || 0}/${s.ai_total || "…"}` : s.ai === "done" ? ` ${s.ai_total}` : "";
  const lights = s.lights ? ({rules: "quick plan", tempo: "tempo groove"}[s.lights] || "AI plan") : "dark";
  return `<div class="deck"><b>Deck ${d.deck} ${d.play ? "▶" : "⏸"}</b> <span>${esc(d.track)}</span>
    <span>${Math.round(d.vol * 100)}%</span>
    ${s.stream ? stepChip(`${s.stream[0].toUpperCase()}${s.stream.slice(1)} copy`, s.copy === "waiting" ? "running" : s.copy) : ""}
    ${stepChip("analysis", s.analysis === "running" ? "running" : (s.analysis || (d.ready ? "done" : "running")))}
    ${stepChip("instruments", s.stems, run(s.stems))}
    ${stepChip("AI plan", s.ai || (s.lights && s.lights !== "rules" && s.lights !== "tempo" ? "done" : undefined), ai + run(s.ai))}
    <span class="step ${s.lights ? (s.lights === "rules" || s.lights === "tempo" ? "running" : "done") : "wait"}">lights: ${lights}</span></div>`;
}

function onFrame(msg) {
  frame = msg;
  const lim = msg.limit ?? 1;  // the brightness limiter: the visualiser shows the show, the lights get at most this
  $("limitBar").hidden = lim >= 1;
  if (lim < 1) $("limitText").textContent = `⚠ Brightness limited to ${Math.round(lim * 100)}% · the lights get at most this; set it to 100% for a show`;
  $("keyBar").hidden = !msg.ai_key;
  if (msg.ai_key) $("keyText").textContent = `⚠ ${msg.ai_key}`;
  if (msg.decks) $("decks").innerHTML = msg.decks.map(deckLine).join("");
  const rn = document.getElementById("rulesNote");
  if (rn) { const t = rulesNote(); if (rn.innerHTML !== t) rn.innerHTML = t; }
  if (!show) return;
  $("clock").textContent = `${fmt(msg.t)} / ${fmt(show.duration)}`;
  $("playhead").style.left = `${(msg.t / show.duration) * 100}%`;
  BANDS.forEach((b, i) => $(`m-${b}`).style.height = `${(msg.bands[i] || 0) * 100}%`);
  if (msg.phrase !== shownPhrase) { shownPhrase = msg.phrase; showDecision(msg.phrase); }
}

// ---------- connection (reconnects so the page can stay open between runs)
function connect() {
  const wsPort = new URLSearchParams(location.search).get("ws") || 8765;  // ?ws=8766 for a second show
  const ws = new WebSocket(`ws://${location.hostname || "localhost"}:${wsPort}`);
  ws.onopen = () => $("status").textContent = "live";
  ws.onmessage = e => { const m = JSON.parse(e.data); m.type === "hello" ? onHello(m) : onFrame(m); };
  ws.onclose = () => { $("status").textContent = "player stopped · reconnecting…"; setTimeout(connect, 1500); };
}
connect();
