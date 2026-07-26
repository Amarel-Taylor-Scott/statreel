/* statreel engine — canvas-first probability-simulation renderer.
 *
 * Everything visible is drawn on ONE <canvas> (text included), so canvas-only
 * recorders capture the full frame. Honors the web_animation harness contract:
 *   ?autostart=1  ?seed=N  ?hud=0  ?fixedstep=1  ?loop=0  ?music=0  ?t=SEC
 *   window.__start()  window.__READY__  window.__FATAL__
 *   window.__tick(dt)  window.__seek(t)  window.__DURATION__
 *
 * No simulation runs here. Python ran it at generate time and shipped the table
 * — sampled paths, running estimates, histograms, and the analytic value the
 * run converges to. This file maps frame time to a trial count n and draws the
 * first n trials, so every frame is a pure function of t: seeks are exact and
 * ?fixedstep=1 recording is deterministic.
 *
 * Structure: title card → simulation (one of eight scenes) with a live
 * estimate-vs-truth readout → outro card with the final numbers.
 */
(() => {
'use strict';

const PARAMS = new URLSearchParams(location.search);
const SPEC = window.SPEC;

function showFatal(title, msg) {
  window.__FATAL__ = title;
  const d = document.createElement('div');
  d.style.cssText = 'position:fixed;inset:0;z-index:99;display:flex;flex-direction:column;' +
    'align-items:center;justify-content:center;gap:14px;text-align:center;padding:32px;' +
    'background:#0a0a12;color:#e8ecff;font-family:system-ui,sans-serif';
  d.innerHTML = '<div style="font-size:13px;letter-spacing:.22em;opacity:.7">' + title + '</div>' +
    '<div style="max-width:520px;line-height:1.8;font-size:13px;opacity:.55">' + (msg || '') + '</div>';
  document.body.appendChild(d);
}

if (!SPEC || !SPEC.sim || !SPEC.scene) {
  showFatal('NO SPEC', 'window.SPEC is missing or has no sim table.');
  return;
}

const FIXED = PARAMS.get('fixedstep') === '1';
const HUD_OFF = PARAMS.get('hud') === '0';
const AUTOSTART = PARAMS.get('autostart') === '1';
const NO_MUSIC = PARAMS.get('music') === '0' || !(SPEC.music && SPEC.music.enabled);
const SEED = PARAMS.get('seed') !== null ? (parseInt(PARAMS.get('seed'), 10) >>> 0) : (SPEC.seed >>> 0);
let LOOP = (HUD_OFF || FIXED) ? false : PARAMS.get('loop') !== '0';

/* ---------------------------------------------------------------- rng */
function mulberry32(a) {
  a >>>= 0;
  return function () {
    a |= 0; a = a + 0x6D2B79F5 | 0;
    let t = Math.imul(a ^ a >>> 15, 1 | a);
    t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t;
    return ((t ^ t >>> 14) >>> 0) / 4294967296;
  };
}
function rngFor(label) {
  let h = 0x811C9DC5;
  for (let i = 0; i < label.length; i++) { h ^= label.charCodeAt(i); h = Math.imul(h, 0x01000193); }
  const f = mulberry32((SEED ^ h) >>> 0);
  return {
    f, u: (a, b) => a + (b - a) * f(), i: (a, b) => a + Math.floor(f() * (b - a + 1)),
    pick: (arr) => arr[(f() * arr.length) | 0], chance: (p) => f() < p,
  };
}

/* ---------------------------------------------------------------- utils */
const TAU = Math.PI * 2;
const clamp = (v, a = 0, b = 1) => v < a ? a : v > b ? b : v;
const lerp = (a, b, t) => a + (b - a) * t;
const eQuint = (t) => 1 - Math.pow(1 - t, 5);
const eCubic = (t) => 1 - Math.pow(1 - t, 3);
const smooth = (t) => t * t * (3 - 2 * t);
const fmtInt = (v) => Math.round(v).toLocaleString('en-US');
const fmtFix = (v, d) => (Number.isFinite(v) ? v : 0).toLocaleString('en-US',
  { minimumFractionDigits: d, maximumFractionDigits: d });

function hexRgb(hx) {
  hx = hx.replace('#', '');
  return [parseInt(hx.slice(0, 2), 16), parseInt(hx.slice(2, 4), 16), parseInt(hx.slice(4, 6), 16)];
}
const rgba = (hx, a) => { const c = hexRgb(hx); return `rgba(${c[0]},${c[1]},${c[2]},${a})`; };
function mixHex(a, b, t) {
  const x = hexRgb(a), y = hexRgb(b);
  const c = x.map((v, i) => Math.round(v + (y[i] - v) * t));
  return `rgb(${c[0]},${c[1]},${c[2]})`;
}

/* ---------------------------------------------------------------- canvas */
const canvas = document.getElementById('stage');
const ctx = canvas.getContext('2d', { alpha: false });
if (!ctx) { showFatal('NO 2D CONTEXT', 'This browser refused a 2d canvas context.'); return; }

let W = 0, H = 0, DPR = 1, BASE = 0;
const L = (() => { const c = document.createElement('canvas'); return { c, x: c.getContext('2d') }; })();

function sizeAll() {
  W = window.innerWidth; H = window.innerHeight;
  DPR = FIXED ? 1 : Math.min(window.devicePixelRatio || 1, 2);
  BASE = Math.min(W, H);
  for (const [c, x] of [[canvas, ctx], [L.c, L.x]]) {
    c.width = Math.round(W * DPR); c.height = Math.round(H * DPR);
    x.setTransform(DPR, 0, 0, DPR, 0, 0);
  }
  canvas.style.width = W + 'px'; canvas.style.height = H + 'px';
}

const P = SPEC.palette;
const R = P.roles;
const F = SPEC.fonts;
const S = SPEC.sim;
const KIND = SPEC.scene;
const TL = SPEC.timeline;
const TM = SPEC.timing;
const BG = SPEC.bg;
const TRIALS = S.trials;
const TRUTH = S.truth;

function fontStr(role, px, o = {}) {
  const fam = role === 'display' ? F.display : F.body;
  const fb = role === 'display' ? (F.display_fallback || 'serif') : (F.body_fallback || 'sans-serif');
  const w = o.w || (role === 'display' ? (F.display_weight || 600) : (F.body_weight || 400));
  return (o.i ? 'italic ' : '') + w + ' ' + px + 'px "' + fam + '", ' + fb;
}
/* Type sizes are written for a 1080-wide design. The absolute floors and caps
 * below them were sanity bounds for odd window shapes, but they also capped a
 * 1440p or 4K render at 1080p type — the layout shrank as the resolution grew.
 * clampPx scales those bounds with the frame, so a bigger render is the same
 * picture with more pixels in it. */
const DESIGN = 1080;
const clampPx = (v, lo, hi) => {
  const s = BASE / DESIGN;
  return clamp(v, lo * s, hi * s);
};

const margins = () => ({ x: Math.max(34, W * 0.075), top: H * 0.10, bot: H * 0.12 });
const upperIf = (s) => F.title_case === 'upper' ? String(s).toUpperCase() : String(s);
const seriesCol = (i) => P.series[i % P.series.length];

/* ---------------------------------------------------------------- timeline */
const DUR = SPEC.duration;
window.__DURATION__ = DUR;
const T1 = TL.title_dur, T2 = TL.title_dur + TL.viz_dur;
const XF = 0.7;

/* ================================================================ time → trials
 * Mirrors statreel.spec.trials_at. Fractional `nf` drives the in-flight motion;
 * integer `n` drives everything that is counted.
 */
const FLOOR_EPS = 1e-9;   // see statreel/spec.py trials_at — same nudge both sides

function progressAt(tv) {
  const u = clamp((tv - TM.intro) / TM.run_dur);
  const nf = TM.mapping === 'log'
    ? (u <= 0 ? 0 : Math.pow(TRIALS, u))
    : u * TRIALS;
  return { u, nf, n: Math.max(0, Math.min(TRIALS, Math.floor(nf + FLOOR_EPS))) };
}

/* Interpolate a running-estimate curve (n → value) shipped on a sparse grid. */
function curveAt(xs, ys, n) {
  if (!xs.length) return 0;
  if (n <= xs[0]) return ys[0];
  let lo = 0, hi = xs.length - 1;
  while (lo < hi) {
    const mid = (lo + hi + 1) >> 1;
    if (xs[mid] <= n) lo = mid; else hi = mid - 1;
  }
  if (lo >= xs.length - 1) return ys[ys.length - 1];
  const t = (n - xs[lo]) / (xs[lo + 1] - xs[lo]);
  return lerp(ys[lo], ys[lo + 1], t);
}

/* ---------------------------------------------------------------- text layout */
function wrapText(x2, text, maxW) {
  const words = String(text).split(/\s+/).filter(Boolean);
  const lines = []; let cur = [], curW = 0;
  const spaceW = x2.measureText(' ').width;
  for (const w of words) {
    const ww = x2.measureText(w).width;
    if (cur.length && curW + spaceW + ww > maxW) { lines.push({ words: cur, width: curW }); cur = []; curW = 0; }
    if (cur.length) curW += spaceW;
    cur.push({ t: w, w: ww, x: curW });
    curW += ww;
  }
  if (cur.length) lines.push({ words: cur, width: curW });
  return lines;
}

function fitBlock(x2, text, o) {
  const lh = o.lh || 1.16, tracking = o.tracking || 0;
  let lo = o.minPx || 13, hi = Math.max(lo, Math.round(o.maxPx));
  const test = (px) => {
    x2.letterSpacing = (tracking * px) + 'px';
    x2.font = o.font(px);
    const lines = wrapText(x2, text, o.maxW);
    const fitsW = lines.every(Ln => Ln.width <= o.maxW + 0.5);
    const fitsH = lines.length * px * lh <= o.maxH;
    return fitsW && fitsH ? lines : null;
  };
  let best = test(lo) || [{ words: [{ t: String(text), w: o.maxW, x: 0 }], width: o.maxW }];
  while (lo < hi) {
    const mid = Math.ceil((lo + hi) / 2);
    const r = test(mid);
    if (r) { lo = mid; best = r; } else hi = mid - 1;
  }
  x2.letterSpacing = (tracking * lo) + 'px';
  x2.font = o.font(lo);
  best = test(lo) || best;
  return { px: lo, lines: best, h: best.length * lo * lh, lh, tracking };
}

function toTokens(fit, cx, y0) {
  const out = [];
  fit.lines.forEach((Ln, li) => {
    const lx = cx - Ln.width / 2;
    const y = y0 + li * fit.px * fit.lh + fit.px * 0.82;
    for (const w of Ln.words) out.push({ t: w.t, x: lx + w.x, y });
  });
  return out;
}

function drawGlowText(x2, text, x, y, px, col) {
  x2.save();
  x2.shadowColor = col || P.accent; x2.shadowBlur = px * 0.45;
  x2.globalAlpha *= 0.85; x2.fillText(text, x, y);
  x2.shadowBlur = px * 0.16; x2.fillText(text, x, y);
  x2.restore();
}

function drawWordReveal(x2, b, base) {
  x2.save();
  x2.textBaseline = 'alphabetic';
  x2.letterSpacing = ((b.tracking || 0) * b.px) + 'px';
  x2.font = b.font;
  b.tokens.forEach((tok, k) => {
    const p = clamp((base - k * 0.07) / 0.6);
    if (p <= 0) return;
    const e = eQuint(p);
    x2.globalAlpha = e;
    x2.fillStyle = b.color;
    const yy = tok.y + (1 - e) * b.px * 0.45;
    if (b.glow) drawGlowText(x2, tok.t, tok.x, yy, b.px);
    x2.fillText(tok.t, tok.x, yy);
  });
  x2.restore();
}

function drawTracking(x2, o, base) {
  const p = clamp(base / 0.8);
  if (p <= 0) return;
  const e = eQuint(p);
  x2.save();
  x2.textBaseline = 'alphabetic';
  const spacing = (o.tracking || 0.3) * o.px + (1 - e) * o.px * 0.22;
  x2.letterSpacing = spacing + 'px';
  x2.font = fontStr(o.role || 'body', o.px, { w: o.weight || 600 });
  const w = x2.measureText(o.text).width;
  x2.globalAlpha = e * (o.alpha === undefined ? 1 : o.alpha);
  x2.fillStyle = o.color;
  x2.fillText(o.text, (o.cx === undefined ? W / 2 : o.cx) - w / 2, o.y);
  x2.restore();
}

function rrectPath(x2, x, y, w, h, r) {
  x2.beginPath();
  if (x2.roundRect) x2.roundRect(x, y, w, h, r);
  else x2.rect(x, y, w, h);
}

function drawChip(x2, o) {
  const px = o.px, padX = px * 0.62, padY = px * 0.42;
  x2.save();
  x2.textBaseline = 'alphabetic';
  x2.letterSpacing = ((o.tracking === undefined ? 0.06 : o.tracking) * px) + 'px';
  x2.font = fontStr('body', px, { w: o.weight || 600 });
  const tw = x2.measureText(o.text).width;
  const w = tw + padX * 2, h = px + padY * 2;
  const x = o.align === 'right' ? o.x - w : (o.align === 'center' ? o.x - w / 2 : o.x);
  const y = o.y;
  if (o.alpha !== undefined) x2.globalAlpha = o.alpha;
  if (o.fill) { x2.fillStyle = o.fill; rrectPath(x2, x, y, w, h, h * 0.34); x2.fill(); }
  if (o.stroke) {
    x2.strokeStyle = o.stroke; x2.lineWidth = Math.max(1, px * 0.07);
    rrectPath(x2, x, y, w, h, h * 0.34); x2.stroke();
  }
  x2.fillStyle = o.color;
  x2.fillText(o.text, x + padX, y + padY + px * 0.80);
  x2.restore();
  return { x, y, w, h };
}

/* Centred single line, no reveal animation. */
function line(x2, text, y, px, col, o = {}) {
  x2.save();
  x2.textBaseline = 'alphabetic';
  x2.letterSpacing = ((o.tracking || 0) * px) + 'px';
  x2.font = fontStr(o.role || 'body', px, { w: o.w || 500 });
  const w = x2.measureText(text).width;
  if (o.alpha !== undefined) x2.globalAlpha = o.alpha;
  x2.fillStyle = col;
  const x = o.align === 'left' ? o.x : (o.align === 'right' ? o.x - w : (o.cx === undefined ? W / 2 : o.cx) - w / 2);
  x2.fillText(text, x, y);
  x2.restore();
  return w;
}

/* ---------------------------------------------------------------- chart helpers */
function chartFrame(x2, r, o = {}) {
  x2.save();
  x2.strokeStyle = rgba(P.ink, 0.16);
  x2.lineWidth = Math.max(1, BASE * 0.0016);
  const rows = o.rows === undefined ? 4 : o.rows;
  for (let i = 0; i <= rows; i++) {
    const y = r.y + r.h * i / rows;
    x2.globalAlpha = i === rows ? 0.9 : 0.42;
    x2.beginPath(); x2.moveTo(r.x, y); x2.lineTo(r.x + r.w, y); x2.stroke();
  }
  x2.restore();
}

function polyline(x2, pts, col, lw, o = {}) {
  if (pts.length < 2) return;
  x2.save();
  x2.strokeStyle = col;
  x2.lineWidth = lw;
  x2.lineJoin = 'round'; x2.lineCap = 'round';
  if (o.dash) x2.setLineDash(o.dash);
  if (o.alpha !== undefined) x2.globalAlpha = o.alpha;
  x2.beginPath();
  x2.moveTo(pts[0][0], pts[0][1]);
  for (let i = 1; i < pts.length; i++) x2.lineTo(pts[i][0], pts[i][1]);
  // Two faint wide passes instead of shadowBlur: canvas blurs the whole path,
  // which costs tens of milliseconds on a several-hundred-point curve.
  if (o.glow && BG.glow) {
    const base = x2.lineWidth, a0 = x2.globalAlpha;
    x2.lineWidth = base * 3.2; x2.globalAlpha = a0 * 0.10; x2.stroke();
    x2.lineWidth = base * 1.9; x2.globalAlpha = a0 * 0.16; x2.stroke();
    x2.lineWidth = base; x2.globalAlpha = a0;
  }
  x2.stroke();
  x2.restore();
}

function hline(x2, r, y, col, label, o = {}) {
  x2.save();
  x2.strokeStyle = col;
  x2.lineWidth = Math.max(1.4, BASE * 0.0022);
  x2.setLineDash([BASE * 0.012, BASE * 0.010]);
  x2.globalAlpha = o.alpha === undefined ? 0.95 : o.alpha;
  x2.beginPath(); x2.moveTo(r.x, y); x2.lineTo(r.x + r.w, y); x2.stroke();
  x2.setLineDash([]);
  if (label) {
    const px = clampPx(BASE * 0.021, 11, 24);
    x2.textBaseline = 'alphabetic';
    x2.letterSpacing = (px * 0.08) + 'px';
    x2.font = fontStr('body', px, { w: 700 });
    const w = x2.measureText(label).width;
    x2.fillStyle = col;
    const above = o.below ? y + px * 1.45 : y - px * 0.55;
    x2.fillText(label, r.x + r.w - w, clamp(above, r.y + px, r.y + r.h + px * 1.5));
  }
  x2.restore();
}

/* Histogram bars + an optional theory outline over the same bins. */
function histogram(x2, r, counts, peak, o = {}) {
  const n = counts.length;
  const slot = r.w / n;
  const bw = Math.max(1.5, slot * (o.gap === undefined ? 0.84 : o.gap));
  x2.save();
  for (let i = 0; i < n; i++) {
    const h = (counts[i] / (peak || 1)) * r.h;
    if (h <= 0) continue;
    x2.globalAlpha = o.alpha === undefined ? 1 : o.alpha;
    x2.fillStyle = o.colorAt ? o.colorAt(i) : R.cool;
    rrectPath(x2, r.x + i * slot + (slot - bw) / 2, r.y + r.h - h, bw, h,
              Math.min(bw * 0.28, 5));
    x2.fill();
  }
  x2.restore();
  if (o.theory) {
    const pts = o.theory.map((v, i) => [r.x + (i + 0.5) * slot, r.y + r.h - (v / (peak || 1)) * r.h]);
    polyline(x2, pts, o.theoryCol || P.accent, Math.max(2, BASE * 0.003),
             { alpha: o.theoryAlpha === undefined ? 0.9 : o.theoryAlpha });
  }
}

/* ---------------------------------------------------------------- layouts */
let LAY = null;

function panelRect() {
  const m = margins();
  return { x: m.x, y: H * 0.150, w: W - m.x * 2, h: H * 0.600 };
}

function buildLayouts() {
  const m = margins();
  const maxW = W - m.x * 2;
  const x2 = L.x;
  x2.save();
  const lay = {};

  // Title card
  {
    const kick = String(SPEC.kicker || KIND).toUpperCase();
    const tFit = fitBlock(x2, upperIf(SPEC.title), {
      maxW: maxW, maxH: H * 0.30, maxPx: BASE * (F.title_case === 'upper' ? 0.098 : 0.120),
      font: (px) => fontStr('display', px), lh: 1.10,
      tracking: F.title_case === 'upper' ? 0.015 : 0,
    });
    const y0 = H * 0.40 - tFit.h / 2;
    lay.title = {
      kick, kickPx: clampPx(BASE * 0.026, 13, 30),
      fit: tFit, y0, tokens: toTokens(tFit, W / 2, y0),
      font: fontStr('display', tFit.px),
      barY: y0 + tFit.h + BASE * 0.045,
      blurb: fitBlock(x2, SPEC.blurb, {
        maxW: maxW * 0.90, maxH: H * 0.14, maxPx: clampPx(BASE * 0.024, 12, 27),
        font: (px) => fontStr('body', px, { w: 400 }), lh: 1.5,
      }),
      subPx: clampPx(BASE * 0.023, 12, 26),
    };
    if (SPEC.source) {
      const sPx = clampPx(BASE * 0.017, 11, 20);
      x2.letterSpacing = (sPx * 0.08) + 'px'; x2.font = fontStr('body', sPx, { w: 500 });
      lay.title.source = { text: SPEC.source, px: sPx, w: x2.measureText(SPEC.source).width };
    }
  }

  // Viz header
  {
    let hPx = clampPx(BASE * 0.023, 12, 28);
    const full = upperIf(SPEC.title);
    const fits = (px) => {
      x2.letterSpacing = (px * 0.14) + 'px';
      x2.font = fontStr('body', px, { w: 600 });
      return x2.measureText(full).width <= maxW;
    };
    while (hPx > 11 && !fits(hPx)) hPx -= 1;      // shrink first
    let ht = full;
    while (ht.length > 8 && x2.measureText(ht).width > maxW) ht = ht.slice(0, -2);
    if (ht !== full) ht = ht.trimEnd() + '…';
    lay.header = { text: ht, px: hPx, w: x2.measureText(ht).width, y: H * 0.088 };
    if (SPEC.source) {
      const sPx = clampPx(BASE * 0.0150, 10, 18);
      x2.letterSpacing = (sPx * 0.06) + 'px'; x2.font = fontStr('body', sPx, { w: 500 });
      lay.srcLine = { text: SPEC.source, px: sPx, w: x2.measureText(SPEC.source).width };
    }
  }

  // Outro: takeaway + the three numbers the run produced
  {
    const rows = (SPEC.stats && SPEC.stats.rows) || [];
    const rowPx = clampPx(BASE * 0.028, 13, 32);
    const rowH = rowPx * 2.35;
    const tFit = fitBlock(x2, SPEC.takeaway, {
      maxW: maxW * 0.94, maxH: H * 0.24, maxPx: BASE * 0.060,
      font: (px) => fontStr('display', px), lh: 1.26,
    });
    const notePx = clampPx(BASE * 0.021, 11, 23);
    const noteFit = (SPEC.stats && SPEC.stats.note) ? fitBlock(x2, SPEC.stats.note, {
      maxW: maxW * 0.90, maxH: H * 0.09, maxPx: notePx,
      font: (px) => fontStr('body', px, { w: 500 }), lh: 1.42,
    }) : null;
    const ctaPx = clampPx(BASE * 0.026, 13, 30);
    const statsH = rows.length * rowH;
    const noteH = noteFit ? noteFit.h + BASE * 0.024 : 0;
    const total = tFit.h + BASE * 0.06 + statsH + noteH + (SPEC.cta ? ctaPx * 3.2 : BASE * 0.03);
    const y0 = clamp(H * 0.46 - total / 2, H * 0.14, H * 0.32);
    const statsY = y0 + tFit.h + BASE * 0.06;
    lay.outro = {
      fit: tFit, y0, tokens: toTokens(tFit, W / 2, y0),
      font: fontStr('display', tFit.px),
      barY: y0 + tFit.h + BASE * 0.030,
      rowPx, rowH, statsY, rows,
      blockW: Math.min(maxW, BASE * 0.86),
      noteFit, noteY: statsY + statsH + BASE * 0.016,
      ctaPx, ctaY: statsY + statsH + noteH + BASE * 0.030,
    };
  }

  lay.panel = panelRect();
  x2.restore();
  LAY = lay;
}

/* ---------------------------------------------------------------- cards */
function drawTitleCard(x2, t) {
  const c = LAY.title;
  drawTracking(x2, {
    text: c.kick, px: c.kickPx, y: c.y0 - c.kickPx * 2.3,
    color: P.accent, tracking: 0.32, weight: 600,
  }, t - 0.1);
  drawWordReveal(x2, {
    tokens: c.tokens, px: c.fit.px, tracking: c.fit.tracking,
    font: c.font, color: P.ink, glow: !!BG.glow,
  }, t - 0.3);

  const e = eQuint(clamp((t - 0.7) / 0.6));
  if (e > 0) {
    x2.save();
    x2.fillStyle = P.accent; x2.globalAlpha = 0.95;
    const w = BASE * 0.14 * e;
    x2.fillRect(W / 2 - w / 2, c.barY, w, Math.max(3, BASE * 0.006));
    x2.restore();
  }

  const bp = clamp((t - 1.0) / 0.8);
  if (bp > 0) {
    x2.save();
    x2.globalAlpha = eQuint(bp) * 0.9;
    x2.textBaseline = 'alphabetic';
    x2.letterSpacing = '0px';
    x2.font = fontStr('body', c.blurb.px, { w: 400 });
    x2.fillStyle = P.dim;
    const by = c.barY + BASE * 0.055;
    c.blurb.lines.forEach((Ln, li) => {
      x2.fillText(Ln.words.map(w => w.t).join(' '),
        W / 2 - Ln.width / 2, by + li * c.blurb.px * c.blurb.lh + c.blurb.px * 0.82);
    });
    x2.restore();
  }

  if (c.source) {
    const p = clamp((t - 1.5) / 0.7);
    if (p > 0) {
      x2.save();
      x2.globalAlpha = eQuint(p) * 0.8;
      x2.fillStyle = P.dim;
      x2.letterSpacing = (c.source.px * 0.08) + 'px';
      x2.font = fontStr('body', c.source.px, { w: 500 });
      x2.fillText(c.source.text, W / 2 - c.source.w / 2, H * 0.90);
      x2.restore();
    }
  }
}

function drawOutro(x2, t) {
  const c = LAY.outro;
  drawWordReveal(x2, {
    tokens: c.tokens, px: c.fit.px, tracking: c.fit.tracking,
    font: c.font, color: P.ink, glow: !!BG.glow,
  }, t - 0.1);

  const e = eQuint(clamp((t - 0.55) / 0.6));
  if (e > 0) {
    x2.save();
    x2.fillStyle = P.accent; x2.globalAlpha = 0.95;
    const w = BASE * 0.10 * e;
    x2.fillRect(W / 2 - w / 2, c.barY, w, Math.max(3, BASE * 0.005));
    x2.restore();
  }

  const bx = W / 2 - c.blockW / 2;
  x2.save();
  x2.textBaseline = 'alphabetic';
  c.rows.forEach((row, i) => {
    const a = eQuint(clamp((t - 0.85 - i * 0.25) / 0.6));
    if (a <= 0) return;
    const y = c.statsY + i * c.rowH;
    const col = i === 0 ? P.accent : (i === 1 ? R.good : P.dim);
    x2.globalAlpha = a;
    x2.letterSpacing = (c.rowPx * 0.10) + 'px';
    x2.font = fontStr('body', c.rowPx * 0.78, { w: 600 });
    x2.fillStyle = P.dim;
    x2.fillText(String(row.label).toUpperCase(), bx, y + c.rowPx * 0.78);
    x2.letterSpacing = '0px';
    x2.font = fontStr('display', c.rowPx * 1.25, { w: F.display_weight });
    const vw = x2.measureText(row.value).width;
    x2.fillStyle = col;
    x2.fillText(row.value, bx + c.blockW - vw, y + c.rowPx * 0.95);
    x2.globalAlpha = a * 0.35;
    x2.fillStyle = P.dim;
    x2.fillRect(bx, y + c.rowPx * 1.45, c.blockW, Math.max(1, BASE * 0.0012));
  });
  x2.restore();

  if (c.noteFit) {
    const a = eQuint(clamp((t - 0.85 - c.rows.length * 0.25) / 0.7));
    if (a > 0) {
      x2.save();
      x2.globalAlpha = a;
      x2.textBaseline = 'alphabetic';
      x2.letterSpacing = '0px';
      x2.font = fontStr('body', c.noteFit.px, { w: 500 });
      x2.fillStyle = P.accent;
      c.noteFit.lines.forEach((Ln, li) => {
        x2.fillText(Ln.words.map(w => w.t).join(' '),
          W / 2 - Ln.width / 2, c.noteY + li * c.noteFit.px * c.noteFit.lh + c.noteFit.px * 0.82);
      });
      x2.restore();
    }
  }

  if (SPEC.cta) {
    drawTracking(x2, {
      text: SPEC.cta.toUpperCase(), px: c.ctaPx, y: c.ctaY + c.ctaPx,
      color: P.accent, tracking: 0.3, weight: 600,
    }, t - 1.5);
  }
}

/* ---------------------------------------------------------------- viz chrome */
function drawVizChrome(x2, t) {
  const hd = LAY.header;
  const p = eQuint(clamp(t / 0.6));
  x2.save();
  x2.globalAlpha = p;
  x2.textBaseline = 'alphabetic';
  x2.fillStyle = P.ink;
  x2.letterSpacing = (hd.px * 0.14) + 'px';
  x2.font = fontStr('body', hd.px, { w: 600 });
  x2.fillText(hd.text, W / 2 - hd.w / 2, hd.y);
  x2.fillStyle = P.accent;
  const bw = BASE * 0.06 * p;
  x2.fillRect(W / 2 - bw / 2, hd.y + hd.px * 0.85, bw, Math.max(2, BASE * 0.0035));
  if (LAY.srcLine) {
    x2.globalAlpha = p * 0.7;
    x2.fillStyle = P.dim;
    x2.letterSpacing = (LAY.srcLine.px * 0.06) + 'px';
    x2.font = fontStr('body', LAY.srcLine.px, { w: 500 });
    x2.fillText(LAY.srcLine.text, W / 2 - LAY.srcLine.w / 2, H * 0.965);
  }
  x2.restore();
}

/* The through-line of every scene: an estimate, the value it converges to, and
 * the gap — plus how many trials bought that. */
function drawReadout(x2, o) {
  const r = LAY.panel;
  const top = r.y + r.h + BASE * 0.035;
  const dec = o.dec === undefined ? TRUTH.dec : o.dec;
  const estPx = clampPx(BASE * 0.098, 30, 120);
  const labPx = clampPx(BASE * 0.022, 11, 25);

  x2.save();
  x2.textBaseline = 'alphabetic';
  x2.letterSpacing = (labPx * 0.22) + 'px';
  x2.font = fontStr('body', labPx, { w: 600 });
  x2.fillStyle = P.dim;
  const lab = (o.label || 'ESTIMATE').toUpperCase();
  x2.fillText(lab, r.x, top + labPx);

  x2.letterSpacing = '0px';
  x2.font = fontStr('display', estPx, { w: F.display_weight });
  const txt = o.text !== undefined ? o.text : fmtFix(o.value, dec);
  x2.fillStyle = P.ink;
  const ey = top + labPx + estPx * 0.98;
  if (BG.glow) drawGlowText(x2, txt, r.x, ey, estPx);
  x2.fillText(txt, r.x, ey);

  // Truth + error, right-aligned against the estimate.
  const tPx = clampPx(BASE * 0.024, 12, 27);
  x2.letterSpacing = '0px';
  x2.font = fontStr('body', tPx, { w: 600 });
  const tTxt = (o.truthLabel || TRUTH.label) + '  ' + fmtFix(o.truth === undefined ? TRUTH.value : o.truth, dec);
  const tw = x2.measureText(tTxt).width;
  x2.fillStyle = R.good;
  x2.fillText(tTxt, r.x + r.w - tw, top + labPx);

  const err = Math.abs((o.value === undefined ? 0 : o.value) - (o.truth === undefined ? TRUTH.value : o.truth));
  if (o.value !== undefined) {
    const eTxt = 'error  ' + fmtFix(err, Math.max(dec, 4));
    x2.font = fontStr('body', tPx, { w: 500 });
    const ew = x2.measureText(eTxt).width;
    x2.fillStyle = P.dim;
    x2.fillText(eTxt, r.x + r.w - ew, top + labPx + tPx * 1.6);
  }

  // Trial counter + progress.
  const cPx = clampPx(BASE * 0.023, 12, 26);
  const cTxt = fmtInt(o.n) + ' ' + (o.word || S.trial_word);
  x2.font = fontStr('body', cPx, { w: 500 });
  x2.fillStyle = P.dim;
  x2.fillText(cTxt, r.x, ey + cPx * 1.9);
  const barY = ey + cPx * 2.6;
  x2.globalAlpha = 0.28;
  x2.fillStyle = P.dim;
  x2.fillRect(r.x, barY, r.w, Math.max(1.6, BASE * 0.002));
  x2.globalAlpha = 1;
  x2.fillStyle = P.accent;
  x2.fillRect(r.x, barY, r.w * clamp(o.u), Math.max(1.6, BASE * 0.002));
  x2.restore();
}

/* ================================================================ scenes */

/* ---- galton ---------------------------------------------------------- */
const GALTON_FLIGHT = 9;   // balls in the air at once (in ball-index units)

function drawGalton(x2, r, pr, intro) {
  const rows = S.rows, bins = S.bins;
  const boardH = r.h * 0.52, histH = r.h * 0.40;
  const boardY = r.y, histY = r.y + r.h - histH;
  const slot = r.w / bins;
  const binX = (b) => r.x + (b + 0.5) * slot;
  const pegY = (row) => boardY + boardH * (row + 0.5) / (rows + 0.5);
  const pegX = (row, k) => r.x + r.w / 2 + (k - row / 2) * slot;

  // Pegs
  const pegR = Math.max(1.6, slot * 0.075);
  x2.save();
  x2.globalAlpha = intro * 0.45;
  x2.fillStyle = P.dim;
  x2.beginPath();                       // every peg in one path, one fill
  for (let row = 0; row < rows; row++) {
    for (let k = 0; k <= row; k++) {
      const px_ = pegX(row, k), py_ = pegY(row);
      x2.moveTo(px_ + pegR, py_);
      x2.arc(px_, py_, pegR, 0, TAU);
    }
  }
  x2.fill();
  x2.restore();

  // Landed counts (a ball is counted once its flight is over).
  const counts = new Array(bins).fill(0);
  let landed = 0, meanSum = 0;
  const paths = S.paths;
  const drawn = paths.length;
  const scale = TRIALS / drawn;             // shipped subset vs all balls
  for (let i = 0; i < drawn; i++) {
    if (pr.nf - i * scale < GALTON_FLIGHT * scale) break;
    let b = 0, m = paths[i];
    while (m) { b += m & 1; m >>= 1; }
    counts[b]++; landed++; meanSum += b;
  }
  const peak = Math.max(S.peak * (landed / Math.max(1, drawn)), 3);

  // Histogram + binomial theory outline (scaled to what has landed).
  const hist = { x: r.x, y: histY, w: r.w, h: histH };
  const theory = S.theory.map((v) => v * (landed / Math.max(1, TRIALS)));
  histogram(x2, hist, counts, peak, {
    alpha: intro, gap: 0.8,
    colorAt: (i) => mixHex(R.cool, R.good, clamp(counts[i] / (peak || 1))),
    theory: landed > drawn * 0.08 ? theory : null,
    theoryCol: P.accent2, theoryAlpha: intro * clamp((landed / drawn - 0.08) * 4) * 0.95,
  });
  chartFrame(x2, hist, { rows: 1 });

  // Balls in flight.
  x2.save();
  x2.globalAlpha = intro;
  const ballR = Math.max(2.5, slot * 0.16);
  for (let i = 0; i < drawn; i++) {
    const age = (pr.nf - i * scale) / (GALTON_FLIGHT * scale);
    if (age <= 0) continue;
    if (age >= 1) continue;
    const f = age * rows;
    const row = Math.min(rows - 1, Math.floor(f));
    const frac = f - row;
    let k = 0, m = paths[i];
    for (let rr = 0; rr < row; rr++) k += (m >> rr) & 1;
    const kNext = k + ((m >> row) & 1);
    const x = lerp(pegX(row, k), pegX(row + 1, kNext), frac);
    const y = boardY + boardH * (age * rows + 0.5) / (rows + 0.5);
    x2.fillStyle = R.active;
    if (BG.glow) { x2.shadowColor = R.active; x2.shadowBlur = ballR * 2.2; }
    x2.beginPath(); x2.arc(x, Math.min(y, histY - ballR), ballR, 0, TAU); x2.fill();
    x2.shadowBlur = 0;
  }
  x2.restore();

  const est = landed ? meanSum / landed : 0;
  drawReadout(x2, { value: est, dec: 2, u: pr.u, n: Math.round(landed * scale),
                    label: 'mean bin' });
}

/* ---- monte carlo pi -------------------------------------------------- */
function drawPi(x2, r, pr, intro) {
  const side = Math.min(r.w, r.h * 0.62);
  const sq = { x: r.x + (r.w - side) / 2, y: r.y, w: side, h: side };
  const pts = S.points, nd = S.n_drawn;

  x2.save();
  x2.globalAlpha = intro;
  x2.fillStyle = rgba(P.ink, 0.05);
  x2.fillRect(sq.x, sq.y, sq.w, sq.h);
  x2.strokeStyle = rgba(P.ink, 0.35);
  x2.lineWidth = Math.max(1, BASE * 0.0018);
  x2.strokeRect(sq.x, sq.y, sq.w, sq.h);
  // The quarter circle whose area is pi/4.
  x2.strokeStyle = P.accent;
  x2.lineWidth = Math.max(2, BASE * 0.003);
  x2.beginPath();
  x2.arc(sq.x, sq.y + sq.h, sq.w, -Math.PI / 2, 0);
  x2.stroke();

  const dotR = Math.max(1.6, side * 0.0075);
  // Each dart carries its own trial index; they are shipped in order, so the
  // first one past the current trial count ends the loop.
  for (let k = 0; k < nd; k++) {
    if (pts[k * 4] > pr.n) break;
    const x = pts[k * 4 + 1], y = pts[k * 4 + 2], ins = pts[k * 4 + 3];
    x2.fillStyle = ins ? R.good : R.hot;
    x2.globalAlpha = intro * (ins ? 0.85 : 0.75);
    x2.beginPath();
    x2.arc(sq.x + x * sq.w, sq.y + sq.h - y * sq.h, dotR, 0, TAU);
    x2.fill();
  }
  x2.restore();

  // Running estimate, log-x.
  const ch = { x: r.x, y: sq.y + sq.h + BASE * 0.045, w: r.w,
               h: r.y + r.h - (sq.y + sq.h) - BASE * 0.055 };
  drawEstimateCurve(x2, ch, S.curve_n, S.curve_est, pr, intro, TRUTH.value, 'π');

  drawReadout(x2, { value: curveAt(S.curve_n, S.curve_est, pr.n), u: pr.u, n: pr.n });
}

/* Shared: a running estimate against its target, x on a log scale. */
function drawEstimateCurve(x2, ch, xs, ys, pr, intro, target, label) {
  if (ch.h < BASE * 0.05) return;
  // Window from the curve itself, clamped around the target so one wild early
  // estimate cannot squash the whole chart flat.
  let mn = Infinity, mx = -Infinity;
  for (const v of ys) {
    if (!Number.isFinite(v) || v <= 0) continue;
    if (v < mn) mn = v;
    if (v > mx) mx = v;
  }
  if (!Number.isFinite(mn)) { mn = target; mx = target; }
  const lo = Math.max(target * 0.55, Math.min(mn, target * 0.94));
  const hi = Math.min(target * 1.75, Math.max(mx, target * 1.06));
  const yFor = (v) => ch.y + ch.h * (1 - (clamp(v, lo, hi) - lo) / (hi - lo));
  const lnMax = Math.log(Math.max(2, TRIALS));
  const xFor = (n) => ch.x + ch.w * (Math.log(Math.max(1, n)) / lnMax);

  chartFrame(x2, ch, { rows: 2 });
  hline(x2, ch, yFor(target), R.good, label, { alpha: intro * 0.9 });

  // Below ~10 trials the estimate is pure noise and just pins itself to the
  // frame edge, so the trace starts there instead of drawing a clipped shelf.
  const MIN_N = 10;
  const pts = [];
  for (let i = 0; i < xs.length && xs[i] <= pr.n; i++) {
    if (xs[i] >= MIN_N) pts.push([xFor(xs[i]), yFor(ys[i])]);
  }
  if (pr.n >= MIN_N) pts.push([xFor(pr.n), yFor(curveAt(xs, ys, pr.n))]);
  polyline(x2, pts, P.accent, Math.max(2.4, BASE * 0.0038), { alpha: intro, glow: true });
  if (pts.length) {
    const head = pts[pts.length - 1];
    x2.save();
    x2.globalAlpha = intro;
    x2.fillStyle = P.accent;
    x2.beginPath(); x2.arc(head[0], head[1], Math.max(3, BASE * 0.005), 0, TAU); x2.fill();
    x2.restore();
  }
}

/* ---- central limit theorem ------------------------------------------- */
function drawClt(x2, r, pr, intro) {
  const parentH = r.h * 0.26;
  const par = { x: r.x, y: r.y, w: r.w, h: parentH };
  const capH = BASE * 0.052;
  const hist = { x: r.x, y: r.y + parentH + capH, w: r.w, h: r.h - parentH - capH };

  // Parent distribution — deliberately not normal.
  x2.save();
  x2.globalAlpha = intro;
  const pdf = S.parent_pdf, np = pdf.length;
  const ppts = pdf.map((v, i) => [par.x + par.w * i / (np - 1), par.y + par.h * (1 - v)]);
  polyline(x2, ppts, R.hot, Math.max(2, BASE * 0.003), { alpha: intro * 0.9 });
  ppts.push([par.x + par.w, par.y + par.h], [par.x, par.y + par.h]);
  x2.beginPath();
  x2.moveTo(ppts[0][0], ppts[0][1]);
  for (const p of ppts) x2.lineTo(p[0], p[1]);
  x2.closePath();
  x2.fillStyle = rgba(R.hot, 0.14);
  x2.fill();
  const lPx = clampPx(BASE * 0.020, 11, 23);
  const capY = par.y + par.h + lPx * 1.35;
  line(x2, 'PARENT: ' + String(S.parent_label).toUpperCase(), capY, lPx, R.hot,
       { align: 'left', x: par.x, tracking: 0.12, w: 700, alpha: intro });
  line(x2, 'sample size n = ' + S.n, capY, lPx, P.dim,
       { align: 'right', x: par.x + par.w, w: 500, alpha: intro });
  x2.restore();

  // Histogram of the sample means so far.
  const means = S.means, bins = S.bins, lo = S.lo, binw = S.binw;
  const counts = new Array(bins).fill(0);
  let sum = 0, sum2 = 0;
  for (let i = 0; i < pr.n; i++) {
    const m = means[i];
    sum += m; sum2 += m * m;
    const b = Math.floor((m - lo) / binw);
    if (b >= 0 && b < bins) counts[b]++;
  }
  const frac = pr.n / TRIALS;
  const peak = Math.max(S.peak * frac, 3);
  const normal = S.normal.map((v) => v * frac);
  histogram(x2, hist, counts, peak, {
    alpha: intro, gap: 0.86, colorAt: () => R.cool,
    theory: frac > 0.06 ? normal : null,
    theoryCol: P.accent, theoryAlpha: intro * clamp((frac - 0.06) * 5) * 0.95,
  });
  chartFrame(x2, hist, { rows: 1 });
  if (frac > 0.25) {
    line(x2, 'normal(μ, σ/√n)', hist.y + lPx * 1.2, lPx, P.accent,
         { align: 'right', x: hist.x + hist.w, w: 700, alpha: intro * clamp((frac - 0.25) * 4) });
  }

  const mean = pr.n ? sum / pr.n : 0;
  const sd = pr.n > 1 ? Math.sqrt(Math.max(0, sum2 / pr.n - mean * mean)) : 0;
  drawReadout(x2, { value: sd, u: pr.u, n: pr.n, label: 'spread of the means' });
}

/* ---- monty hall ------------------------------------------------------ */
function drawMonty(x2, r, pr, intro) {
  const doorsH = r.h * 0.34;
  const dr = { x: r.x, y: r.y, w: r.w, h: doorsH };
  const ch = { x: r.x, y: r.y + doorsH + BASE * 0.05, w: r.w, h: r.h - doorsH - BASE * 0.05 };

  // One illustrative game, held for a beat each.
  const demos = S.demo.length;
  const di = Math.min(demos - 1, Math.floor(clamp(pr.u) * demos));
  const enc = S.demo[di];
  const car = Math.floor(enc / 9), pick = Math.floor(enc / 3) % 3, host = enc % 3;
  const dw = dr.w / 3.6, gap = (dr.w - dw * 3) / 2;
  const dPx = clampPx(BASE * 0.021, 11, 24);
  x2.save();
  x2.globalAlpha = intro;
  for (let d = 0; d < 3; d++) {
    const x = dr.x + d * (dw + gap);
    const open = d === host;
    const isPick = d === pick;
    x2.fillStyle = open ? rgba(P.ink, 0.06) : mixHex(P.bg, P.ink, 0.14);
    rrectPath(x2, x, dr.y + dPx * 1.6, dw, dr.h - dPx * 2.6, dw * 0.10);
    x2.fill();
    x2.strokeStyle = isPick ? P.accent : rgba(P.ink, 0.25);
    x2.lineWidth = Math.max(1.5, BASE * (isPick ? 0.0032 : 0.0016));
    rrectPath(x2, x, dr.y + dPx * 1.6, dw, dr.h - dPx * 2.6, dw * 0.10);
    x2.stroke();
    // The car is only revealed behind an opened door (the host never opens it)
    // or on the door the player is standing on at the end of the beat.
    const cy = dr.y + dPx * 1.6 + (dr.h - dPx * 2.6) / 2;
    if (open) {
      line(x2, 'GOAT', cy + dPx * 0.4, dPx * 1.1, R.hot, { cx: x + dw / 2, w: 700, tracking: 0.08 });
    } else if (d === car) {
      line(x2, 'CAR', cy + dPx * 0.4, dPx * 1.1, R.good, { cx: x + dw / 2, w: 700, tracking: 0.08 });
    } else {
      line(x2, '?', cy + dPx * 0.6, dPx * 1.5, P.dim, { cx: x + dw / 2, w: 700 });
    }
    if (isPick) {
      line(x2, 'PICKED', dr.y + dPx, dPx * 0.92, P.accent,
           { cx: x + dw / 2, w: 700, tracking: 0.14 });
    }
  }
  line(x2, 'the car is shown to you — the player only sees the closed doors',
       dr.y + dr.h + BASE * 0.004, clampPx(BASE * 0.0175, 10, 20), P.dim,
       { align: 'left', x: dr.x, w: 500, alpha: intro * 0.8 });
  x2.restore();

  // Both strategies, same trial stream.
  const stayWins = pr.n > 0 ? S.stay_cum[pr.n - 1] : 0;
  const stay = pr.n > 0 ? stayWins / pr.n : 0;
  const sw = pr.n > 0 ? 1 - stay : 0;
  const LO = 0.10, HI = 0.90;
  const yFor = (v) => ch.y + ch.h * (1 - (clamp(v, LO, HI) - LO) / (HI - LO));
  chartFrame(x2, ch, { rows: 4 });
  hline(x2, ch, yFor(2 / 3), R.good, 'switch  2/3', { alpha: intro * 0.85 });
  hline(x2, ch, yFor(1 / 3), R.hot, 'stay  1/3', { alpha: intro * 0.85, below: true });

  const step = Math.max(1, Math.floor(TRIALS / 220));
  const stayPts = [], swPts = [];
  for (let i = step; i <= pr.n; i += step) {
    const s = S.stay_cum[i - 1] / i;
    stayPts.push([ch.x + ch.w * (i / TRIALS), yFor(s)]);
    swPts.push([ch.x + ch.w * (i / TRIALS), yFor(1 - s)]);
  }
  if (pr.n > 0) {
    stayPts.push([ch.x + ch.w * (pr.n / TRIALS), yFor(stay)]);
    swPts.push([ch.x + ch.w * (pr.n / TRIALS), yFor(sw)]);
  }
  polyline(x2, swPts, seriesCol(0), Math.max(2.4, BASE * 0.0036), { alpha: intro, glow: true });
  polyline(x2, stayPts, seriesCol(1), Math.max(2.4, BASE * 0.0036), { alpha: intro });

  const kPx = clampPx(BASE * 0.022, 11, 25);
  if (swPts.length) {
    const h1 = swPts[swPts.length - 1], h2 = stayPts[stayPts.length - 1];
    line(x2, 'SWITCH ' + (sw * 100).toFixed(1) + '%', clamp(h1[1] - kPx * 0.6, ch.y + kPx, ch.y + ch.h),
         kPx, seriesCol(0), { align: 'left', x: ch.x + BASE * 0.012, w: 700, alpha: intro });
    line(x2, 'STAY ' + (stay * 100).toFixed(1) + '%', clamp(h2[1] + kPx * 1.4, ch.y + kPx, ch.y + ch.h),
         kPx, seriesCol(1), { align: 'left', x: ch.x + BASE * 0.012, w: 700, alpha: intro });
  }

  drawReadout(x2, { value: sw, dec: 3, u: pr.u, n: pr.n, label: 'switch win rate' });
}

/* ---- random walk ----------------------------------------------------- */
function drawWalk(x2, r, pr, intro) {
  const steps = S.steps, marks = S.marks, tracks = S.tracks;
  const showHist = pr.u >= 0.995;
  const histH = r.h * 0.26;
  const ch = { x: r.x, y: r.y, w: r.w, h: r.h - (showHist ? histH + BASE * 0.04 : 0) };
  const span = S.span * 1.08 || 1;
  const yFor = (v) => ch.y + ch.h * (1 - (v + span) / (2 * span));
  const xFor = (s) => ch.x + ch.w * (s / steps);
  const sNow = clamp(pr.u) * steps;

  chartFrame(x2, ch, { rows: 4 });
  // The sqrt(n) envelope: what "spreads like the square root of time" means.
  const up = [], dn = [], mid = [];
  for (let i = 0; i <= 60; i++) {
    const s = steps * i / 60;
    const sd = S.sd_coef * Math.sqrt(s);
    up.push([xFor(s), yFor(s * S.drift + sd)]);
    dn.push([xFor(s), yFor(s * S.drift - sd)]);
    mid.push([xFor(s), yFor(s * S.drift)]);
  }
  polyline(x2, mid, P.dim, Math.max(1.2, BASE * 0.0018), { alpha: intro * 0.45, dash: [6, 6] });

  // One path per colour, not one per walker: 140 separate strokes cost ~40 ms
  // a frame at 1080p and the picture is identical.
  x2.save();
  x2.globalAlpha = intro * 0.55;
  x2.lineWidth = Math.max(1, BASE * 0.0013);
  x2.lineJoin = 'round'; x2.lineCap = 'round';
  for (let ci = 0; ci < 4; ci++) {
    x2.strokeStyle = seriesCol(ci);
    x2.beginPath();
    for (let w = ci; w < tracks.length; w += 4) {
      const tr = tracks[w];
      let started = false;
      for (let i = 0; i < marks.length; i++) {
        if (marks[i] > sNow) {
          if (i > 0) {
            const t = (sNow - marks[i - 1]) / (marks[i] - marks[i - 1]);
            x2.lineTo(xFor(sNow), yFor(lerp(tr[i - 1], tr[i], t)));
          }
          break;
        }
        const X = xFor(marks[i]), Y = yFor(tr[i]);
        if (!started) { x2.moveTo(X, Y); started = true; } else x2.lineTo(X, Y);
      }
    }
    x2.stroke();
  }
  x2.restore();

  // Envelope on TOP of the walkers — it is the point of the scene.
  polyline(x2, up, R.good, Math.max(2.2, BASE * 0.0030), { alpha: intro * 0.95, dash: [11, 7] });
  polyline(x2, dn, R.good, Math.max(2.2, BASE * 0.0030), { alpha: intro * 0.95, dash: [11, 7] });
  line(x2, '± √n  (one standard deviation)', ch.y + BASE * 0.026,
       clampPx(BASE * 0.020, 11, 23), R.good,
       { align: 'right', x: ch.x + ch.w, w: 700, alpha: intro });

  // RMS readout comes from ALL walkers, not just the drawn ones.
  let mi = marks.findIndex((m) => m >= sNow);
  if (mi < 0) mi = marks.length - 1;
  const rms = S.rms[Math.min(mi, S.rms.length - 1)];

  if (showHist) {
    const hr = { x: r.x, y: r.y + r.h - histH, w: r.w, h: histH };
    const a = eQuint(clamp((pr.u - 0.995) * 400));
    histogram(x2, hr, S.hist, S.hist_peak, {
      alpha: intro * a, colorAt: () => R.cool,
      theory: S.hist_normal, theoryCol: P.accent, theoryAlpha: intro * a,
    });
    chartFrame(x2, hr, { rows: 1 });
    line(x2, 'FINAL POSITIONS', hr.y - BASE * 0.008, clampPx(BASE * 0.019, 10, 22), P.dim,
         { align: 'left', x: hr.x, tracking: 0.16, w: 600, alpha: intro * a });
  }

  drawReadout(x2, { value: rms, dec: 2, u: pr.u, n: Math.round(sNow),
                    label: 'RMS spread' });
}

/* ---- law of large numbers -------------------------------------------- */
function drawLln(x2, r, pr, intro) {
  const stripH = r.h * 0.16;
  const strip = { x: r.x, y: r.y, w: r.w, h: stripH };
  const ch = { x: r.x, y: r.y + stripH + BASE * 0.05, w: r.w, h: r.h - stripH - BASE * 0.05 };
  const flips = S.flips, nf = flips.length;
  const shownFlips = Math.min(nf, pr.n);

  // The first flips, one square each — the wild part you actually feel.
  x2.save();
  const cols = Math.min(nf, 32);
  const rowsN = Math.ceil(nf / cols);
  const cw = strip.w / cols, cs = Math.min(cw * 0.8, strip.h / rowsN * 0.8);
  for (let i = 0; i < nf; i++) {
    const cx = strip.x + (i % cols) * cw + (cw - cs) / 2;
    const cy = strip.y + Math.floor(i / cols) * (strip.h / rowsN) + (strip.h / rowsN - cs) / 2;
    const on = i < shownFlips;
    x2.globalAlpha = intro * (on ? 1 : 0.16);
    x2.fillStyle = on ? (flips[i] ? R.good : R.hot) : P.dim;
    rrectPath(x2, cx, cy, cs, cs, cs * 0.28);
    x2.fill();
  }
  x2.restore();

  const p = S.p;
  const lo = Math.max(0, p - 0.42), hi = Math.min(1, p + 0.42);
  const yFor = (v) => ch.y + ch.h * (1 - (clamp(v, lo, hi) - lo) / (hi - lo));
  const lnMax = Math.log(Math.max(2, TRIALS));
  const xFor = (n) => ch.x + ch.w * (Math.log(Math.max(1, n)) / lnMax);

  chartFrame(x2, ch, { rows: 4 });
  // ±1/sqrt(n) band: the honest shape of "converges, but slowly".
  const bu = [], bd = [];
  for (let i = 0; i <= 80; i++) {
    const n = Math.pow(TRIALS, i / 80);
    const sd = Math.sqrt(p * (1 - p) / Math.max(1, n));
    bu.push([xFor(n), yFor(p + 2 * sd)]);
    bd.push([xFor(n), yFor(p - 2 * sd)]);
  }
  x2.save();
  x2.globalAlpha = intro * 0.16;
  x2.fillStyle = R.cool;
  x2.beginPath();
  x2.moveTo(bu[0][0], bu[0][1]);
  for (const q of bu) x2.lineTo(q[0], q[1]);
  for (let i = bd.length - 1; i >= 0; i--) x2.lineTo(bd[i][0], bd[i][1]);
  x2.closePath(); x2.fill();
  x2.restore();
  polyline(x2, bu, R.cool, Math.max(1.2, BASE * 0.0018), { alpha: intro * 0.55, dash: [8, 6] });
  polyline(x2, bd, R.cool, Math.max(1.2, BASE * 0.0018), { alpha: intro * 0.55, dash: [8, 6] });
  hline(x2, ch, yFor(p), R.good, 'true p ' + fmtFix(p, 2), { alpha: intro * 0.9 });

  const pts = [];
  for (let i = 0; i < S.curve_n.length && S.curve_n[i] <= pr.n; i++) {
    pts.push([xFor(S.curve_n[i]), yFor(S.curve_prop[i])]);
  }
  const cur = curveAt(S.curve_n, S.curve_prop, pr.n);
  if (pr.n > 0) pts.push([xFor(pr.n), yFor(cur)]);
  polyline(x2, pts, P.accent, Math.max(2.4, BASE * 0.0038), { alpha: intro, glow: true });
  if (pts.length) {
    const head = pts[pts.length - 1];
    x2.save();
    x2.globalAlpha = intro;
    x2.fillStyle = P.accent;
    x2.beginPath(); x2.arc(head[0], head[1], Math.max(3, BASE * 0.005), 0, TAU); x2.fill();
    x2.restore();
  }
  line(x2, '±2/√n', ch.y + ch.h - BASE * 0.012, clampPx(BASE * 0.019, 10, 22), R.cool,
       { align: 'left', x: ch.x + BASE * 0.01, w: 600, alpha: intro * 0.8 });

  drawReadout(x2, { value: pr.n ? cur : 0, u: pr.u, n: pr.n, label: 'running proportion' });
}

/* ---- birthday problem ------------------------------------------------ */
function drawBirthday(x2, r, pr, intro) {
  const kMax = S.k_max;
  const kf = clamp(pr.u) * kMax;                 // continuous, for the curve head
  const k = Math.max(1, Math.min(kMax, Math.ceil(kf)));
  const groupH = r.h * 0.30;
  const gr = { x: r.x, y: r.y, w: r.w, h: groupH };
  const ch = { x: r.x, y: r.y + groupH + BASE * 0.05, w: r.w, h: r.h - groupH - BASE * 0.05 };

  // One illustrative group of k people; shared birthdays light up.
  const people = S.show[k - 1];
  const seen = new Map();
  const dupes = new Set();
  people.forEach((d, i) => {
    if (seen.has(d)) { dupes.add(i); dupes.add(seen.get(d)); } else seen.set(d, i);
  });
  const cols = Math.min(people.length, 14);
  const rowsN = Math.max(1, Math.ceil(people.length / cols));
  const cw = gr.w / cols, chh = gr.h / Math.max(rowsN, 2);
  const rad = Math.min(cw, chh) * 0.32;
  x2.save();
  x2.globalAlpha = intro;
  people.forEach((d, i) => {
    const cx = gr.x + (i % cols) * cw + cw / 2;
    const cy = gr.y + Math.floor(i / cols) * chh + chh / 2;
    const hit = dupes.has(i);
    x2.fillStyle = hit ? R.good : R.idle;
    if (BG.glow && hit) { x2.shadowColor = R.good; x2.shadowBlur = rad * 1.6; }
    x2.beginPath(); x2.arc(cx, cy, rad, 0, TAU); x2.fill();
    x2.shadowBlur = 0;
  });
  x2.restore();
  const lPx = clampPx(BASE * 0.020, 11, 23);
  line(x2, 'GROUP OF ' + k + (dupes.size ? '  ·  SHARED BIRTHDAY' : '  ·  ALL DIFFERENT'),
       gr.y + gr.h + lPx * 0.6, lPx, dupes.size ? R.good : P.dim,
       { align: 'left', x: gr.x, tracking: 0.12, w: 700, alpha: intro });

  const yFor = (v) => ch.y + ch.h * (1 - clamp(v, 0, 1));
  const xFor = (kk) => ch.x + ch.w * ((kk - 1) / (kMax - 1));
  chartFrame(x2, ch, { rows: 4 });
  hline(x2, ch, yFor(0.5), P.dim, '50%', { alpha: intro * 0.6 });

  const ex = [], em = [];
  for (let i = 0; i < kMax; i++) ex.push([xFor(i + 1), yFor(S.exact[i])]);
  for (let i = 0; i < k; i++) em.push([xFor(i + 1), yFor(S.emp[i])]);
  // Partial last segment: without it the curve grew one whole step at a time.
  if (k >= 1 && k < kMax) {
    const fr = clamp(kf - (k - 1));
    if (fr > 0) {
      em.push([xFor(k + fr), yFor(lerp(S.emp[k - 1], S.emp[k], fr))]);
    }
  }
  polyline(x2, ex, R.good, Math.max(2, BASE * 0.003), { alpha: intro * 0.85, dash: [9, 7] });
  polyline(x2, em, P.accent, Math.max(2.6, BASE * 0.004), { alpha: intro, glow: true });

  // The famous k = 23 crossing.
  if (k >= 23) {
    const a = eQuint(clamp((k - 23) / 3));
    x2.save();
    x2.globalAlpha = intro * a;
    x2.strokeStyle = P.accent2;
    x2.lineWidth = Math.max(1.4, BASE * 0.0022);
    x2.beginPath(); x2.moveTo(xFor(23), ch.y); x2.lineTo(xFor(23), ch.y + ch.h); x2.stroke();
    x2.fillStyle = P.accent2;
    x2.beginPath(); x2.arc(xFor(23), yFor(S.mark_p), Math.max(3.5, BASE * 0.0055), 0, TAU); x2.fill();
    line(x2, 'k = 23  →  ' + (S.mark_p * 100).toFixed(1) + '%', ch.y + BASE * 0.028,
         clampPx(BASE * 0.021, 11, 24), P.accent2,
         { align: 'left', x: Math.min(xFor(23) + BASE * 0.012, ch.x + ch.w * 0.55), w: 700, alpha: intro * a });
    x2.restore();
  }
  const legPx = clampPx(BASE * 0.019, 10, 22);
  line(x2, 'exact', ch.y + legPx * 1.4, legPx, R.good,
       { align: 'left', x: ch.x, w: 600, alpha: intro * 0.85 });
  line(x2, 'simulated', ch.y + legPx * 1.4, legPx, P.accent,
       { align: 'left', x: ch.x + BASE * 0.08, w: 600, alpha: intro * 0.95 });

  drawReadout(x2, { value: S.emp[k - 1], truth: S.exact[k - 1], dec: 3, u: pr.u, n: k,
                    label: 'P(shared) at k = ' + k, truthLabel: 'exact', word: 'people' });
}

/* ---- buffon's needle -------------------------------------------------- */
function drawBuffon(x2, r, pr, intro) {
  const boardH = r.h * 0.60;
  const bd = { x: r.x, y: r.y, w: r.w, h: boardH };
  const ch = { x: r.x, y: r.y + boardH + BASE * 0.05, w: r.w, h: r.h - boardH - BASE * 0.05 };
  const span = S.span, spacing = S.spacing;
  // A needle centred on the outer band still reaches half a length past it, so
  // the field is scaled for span + one needle length.
  const sc = bd.h / (span + S.length);
  const yFor = (y) => bd.y + (y + S.length * 0.5) * sc;

  x2.save();
  x2.globalAlpha = intro;
  x2.strokeStyle = rgba(P.ink, 0.30);
  x2.lineWidth = Math.max(1, BASE * 0.0018);
  for (let i = 0; i <= S.bands; i++) {
    const y = yFor(i * spacing);
    x2.beginPath(); x2.moveTo(bd.x, y); x2.lineTo(bd.x + bd.w, y); x2.stroke();
  }

  const shown = S.shown, nd = S.needles_drawn;
  const half = S.length * 0.5 * sc;
  x2.lineWidth = Math.max(1.4, BASE * 0.0022);
  for (let k = 0; k < nd; k++) {
    if (shown[k * 5] > pr.n) break;
    const x = shown[k * 5 + 1], y = shown[k * 5 + 2], ang = shown[k * 5 + 3], cr = shown[k * 5 + 4];
    const cx = bd.x + bd.w * (0.04 + 0.92 * x), cy = yFor(y);
    const dx = Math.cos(ang) * half, dy = Math.sin(ang) * half;
    x2.globalAlpha = intro * (cr ? 0.95 : 0.5);
    x2.strokeStyle = cr ? R.good : R.idle;
    x2.beginPath(); x2.moveTo(cx - dx, cy - dy); x2.lineTo(cx + dx, cy + dy); x2.stroke();
  }
  x2.restore();

  const lPx = clampPx(BASE * 0.019, 10, 22);
  const legY = bd.y + bd.h + lPx * 1.6;
  line(x2, 'CROSSING', legY, lPx, R.good,
       { align: 'left', x: bd.x, tracking: 0.14, w: 700, alpha: intro });
  line(x2, 'CLEAR', legY, lPx, R.idle,
       { align: 'left', x: bd.x + BASE * 0.13, tracking: 0.14, w: 700, alpha: intro });

  drawEstimateCurve(x2, ch, S.curve_n, S.curve_est, pr, intro, TRUTH.value, 'π');
  drawReadout(x2, { value: pr.n ? curveAt(S.curve_n, S.curve_est, pr.n) : 0, u: pr.u, n: pr.n });
}

const SCENE_DRAW = {
  galton: drawGalton, monte_carlo_pi: drawPi, clt: drawClt, monty_hall: drawMonty,
  random_walk: drawWalk, law_large_numbers: drawLln, birthday: drawBirthday,
  buffon: drawBuffon,
};

/* ---------------------------------------------------------------- viz */
function drawViz(x2, tv) {
  drawVizChrome(x2, tv);
  const intro = eQuint(clamp(tv / TM.intro));
  const pr = progressAt(tv);
  SCENE_DRAW[KIND](x2, LAY.panel, pr, intro);
}

/* ---------------------------------------------------------------- background */
let bgState = null;

function initBg() {
  const r = rngFor('bg');
  const st = { style: BG.style };
  if (BG.style === 'grid') {
    st.cells = r.i(10, 14);
    st.drift = r.u(0.004, 0.012);
  } else if (BG.style === 'dots') {
    st.gap = r.u(0.038, 0.052);
    st.drift = r.u(0.002, 0.008);
  }
  if (BG.glow) {
    st.glowX = r.u(0.3, 0.7);
    st.glowY = r.u(0.1, 0.3);
  }
  bgState = st;
}

function drawBg(t) {
  ctx.save();
  if (P.mode === 'light') {
    ctx.fillStyle = P.bg; ctx.fillRect(0, 0, W, H);
    const g = ctx.createRadialGradient(W / 2, H * 0.4, 0, W / 2, H * 0.4, Math.max(W, H) * 0.8);
    g.addColorStop(0, rgba(P.bg2, 0)); g.addColorStop(1, rgba(P.bg2, 0.55));
    ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);
  } else {
    const g = ctx.createLinearGradient(0, 0, 0, H);
    g.addColorStop(0, P.bg); g.addColorStop(0.55, P.bg); g.addColorStop(1, mixHex(P.bg, P.bg2, 0.6));
    ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);
  }

  if (bgState.style === 'grid') {
    const cell = W / bgState.cells;
    const off = (t * cell * bgState.drift) % cell;
    ctx.strokeStyle = rgba(P.ink, 0.05);
    ctx.lineWidth = 1;
    ctx.beginPath();
    for (let x = -cell + off; x < W + cell; x += cell) { ctx.moveTo(x, 0); ctx.lineTo(x, H); }
    for (let y = -cell + off; y < H + cell; y += cell) { ctx.moveTo(0, y); ctx.lineTo(W, y); }
    ctx.stroke();
  } else if (bgState.style === 'dots') {
    const gap = BASE * bgState.gap;
    const off = (t * gap * bgState.drift) % gap;
    ctx.fillStyle = rgba(P.ink, 0.07);
    for (let y = -gap + off; y < H + gap; y += gap) {
      for (let x = -gap + off; x < W + gap; x += gap) ctx.fillRect(x, y, 1.6, 1.6);
    }
  }

  if (BG.glow && bgState.glowX !== undefined) {
    const gx = W * bgState.glowX, gy = H * bgState.glowY;
    const g = ctx.createRadialGradient(gx, gy, 0, gx, gy, BASE * 0.75);
    g.addColorStop(0, rgba(P.accent, 0.07 + 0.02 * Math.sin(t * 0.4)));
    g.addColorStop(1, rgba(P.accent, 0));
    ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);
  }
  ctx.restore();
}

/* ---------------------------------------------------------------- post fx
 * Post-processing used to cost 30-55 ms of every frame: ~60 tiled drawImages
 * for the grain (in `overlay` mode, i.e. a full-frame per-pixel blend each),
 * a pattern fill for the scanlines and a fresh radial gradient for the
 * vignette. All of it is static except the grain's offset, so it is baked once
 * per resize into two device-resolution layers and blitted twice per frame.
 */
let grainLayers = [], grainSeq = [], staticOverlay = null;
const GRAIN_PAD = 256;

function initPost() {
  const dw = Math.max(1, Math.round(W * DPR)), dh = Math.max(1, Math.round(H * DPR));
  grainLayers = []; grainSeq = [];
  const r = rngFor('grain');
  if ((BG.grain || 0) > 0.001) {
    // One 256px noise tile per layer, pre-tiled into a frame-sized canvas with
    // a margin, so the per-frame offset still animates it with ONE drawImage.
    for (let k = 0; k < 3; k++) {
      const tile = document.createElement('canvas');
      tile.width = 256; tile.height = 256;
      const tx = tile.getContext('2d');
      const id = tx.createImageData(256, 256);
      for (let i = 0; i < id.data.length; i += 4) {
        const v = (r.f() * 255) | 0;
        id.data[i] = v; id.data[i + 1] = v; id.data[i + 2] = v; id.data[i + 3] = 255;
      }
      tx.putImageData(id, 0, 0);
      const layer = document.createElement('canvas');
      layer.width = dw + GRAIN_PAD; layer.height = dh + GRAIN_PAD;
      const lx = layer.getContext('2d');
      for (let y = 0; y < layer.height; y += 256) {
        for (let x = 0; x < layer.width; x += 256) lx.drawImage(tile, x, y);
      }
      grainLayers.push(layer);
    }
    for (let i = 0; i < 64; i++) grainSeq.push([r.i(0, GRAIN_PAD - 1), r.i(0, GRAIN_PAD - 1), r.i(0, 2)]);
  }

  // Scanlines + vignette never change: bake both into one layer, alpha included.
  staticOverlay = null;
  const vig = BG.vignette || 0;
  if (BG.scanlines || vig > 0.005) {
    const c = document.createElement('canvas');
    c.width = dw; c.height = dh;
    const x2 = c.getContext('2d');
    if (BG.scanlines) {
      const pat = document.createElement('canvas');
      pat.width = 4; pat.height = 3;
      const px = pat.getContext('2d');
      px.fillStyle = 'rgba(0,0,0,1)';
      px.fillRect(0, 2, 4, 1);
      x2.globalAlpha = BG.scanlines;
      x2.fillStyle = x2.createPattern(pat, 'repeat');
      x2.fillRect(0, 0, dw, dh);
      x2.globalAlpha = 1;
    }
    if (vig > 0.005) {
      const dark = P.mode !== 'light';
      const base = Math.min(dw, dh);
      const g = x2.createRadialGradient(dw / 2, dh / 2, base * 0.35,
                                        dw / 2, dh / 2, Math.max(dw, dh) * 0.75);
      g.addColorStop(0, 'rgba(0,0,0,0)');
      g.addColorStop(1, dark ? `rgba(0,0,6,${vig})` : `rgba(46,32,14,${vig})`);
      x2.fillStyle = g; x2.fillRect(0, 0, dw, dh);
    }
    staticOverlay = c;
  }
}

function drawPost(t) {
  const grain = BG.grain || 0;
  ctx.save();
  ctx.setTransform(1, 0, 0, 1, 0, 0);          // layers are device-resolution
  if (grain > 0.001 && grainLayers.length) {
    const [ox, oy, ti] = grainSeq[Math.floor(t * 24) % grainSeq.length];
    ctx.globalAlpha = grain;
    ctx.globalCompositeOperation = 'overlay';
    ctx.drawImage(grainLayers[ti], -ox, -oy);
    ctx.globalCompositeOperation = 'source-over';
    ctx.globalAlpha = 1;
  }
  if (staticOverlay) ctx.drawImage(staticOverlay, 0, 0);
  ctx.restore();
}

/* ---------------------------------------------------------------- audio */
let ac = null, master = null, schedTimer = null;
let plan = null;

const MOODS = {
  ambient:   { padType: 'sawtooth', padGain: 0.050, filter: 900,  pluck: 'triangle', pDecay: 0.55, pGain: 0.15, bass: 'held',  hat: 0 },
  warm:      { padType: 'triangle', padGain: 0.075, filter: 1400, pluck: 'marimba',  pDecay: 0.45, pGain: 0.17, bass: 'held',  hat: 0.30 },
  soft:      { padType: 'triangle', padGain: 0.045, filter: 1100, pluck: 'felt',     pDecay: 0.65, pGain: 0.15, bass: 'held',  hat: 0 },
  darksynth: { padType: 'sawtooth', padGain: 0.055, filter: 650,  pluck: 'square',   pDecay: 0.16, pGain: 0.07, bass: 'pulse', hat: 0.75 },
  playful:   { padType: 'triangle', padGain: 0.045, filter: 1600, pluck: 'marimba',  pDecay: 0.30, pGain: 0.17, bass: 'held',  hat: 0.45 },
  spacey:    { padType: 'sawtooth', padGain: 0.060, filter: 600,  pluck: 'sine',     pDecay: 1.1,  pGain: 0.12, bass: 'drone', hat: 0 },
  techy:     { padType: 'triangle', padGain: 0.030, filter: 1000, pluck: 'square',   pDecay: 0.11, pGain: 0.08, bass: 'drone', hat: 0.35 },
};

function midiF(m) { return 440 * Math.pow(2, (m - 69) / 12); }

function buildPlan() {
  const M = SPEC.music;
  if (!M || !M.enabled || NO_MUSIC) return null;
  const r = rngFor('music' + (M.seed || 0));
  const mood = MOODS[M.mood] || MOODS.ambient;
  const stepDur = 60 / M.tempo / 2;
  const totalSteps = Math.ceil(DUR / stepDur) + 8;
  const bars = Math.ceil(totalSteps / 8);
  const mode = M.mode, Lm = mode.length;
  const degAt = (i) => M.root + mode[((i % Lm) + Lm) % Lm] + 12 * Math.floor(i / Lm);
  const progPool = [0, 1, 2, 3, 4].slice(0, Lm);
  const prog = [0];
  for (let i = 1; i < 4; i++) {
    const opts = progPool.filter(d => d !== prog[i - 1]);
    prog.push(opts[r.i(0, opts.length - 1)]);
  }
  const chords = [];
  for (let b = 0; b < bars; b++) {
    const d = prog[b % 4];
    chords.push([degAt(d), degAt(d + 2), degAt(d + 4)]);
  }
  const steps = [];
  for (let k = 0; k < totalSteps; k++) {
    const bar = Math.floor(k / 8);
    const chord = chords[Math.min(bar, chords.length - 1)];
    let pluck = null;
    if (r.chance(M.density)) {
      const oct = r.chance(0.35) ? 24 : 12;
      pluck = (r.chance(0.7) ? chord[r.i(0, 2)] : degAt(prog[bar % 4] + r.i(0, Lm - 1))) + oct;
    }
    steps.push({
      pluck,
      hat: mood.hat > 0 && (M.mood === 'darksynth' ? k % 2 === 1 : r.chance(mood.hat * 0.5)),
      hatV: r.u(0.5, 1),
    });
  }
  return { stepDur, steps, chords, mood, M };
}

function initAudio() {
  if (!plan || ac) return;
  try {
    ac = new (window.AudioContext || window.webkitAudioContext)();
  } catch (e) { return; }
  const mood = plan.mood;
  master = ac.createGain(); master.gain.value = 0.8;
  const comp = ac.createDynamicsCompressor();
  comp.threshold.value = -20; comp.knee.value = 18; comp.ratio.value = 3;
  comp.attack.value = 0.01; comp.release.value = 0.24;
  master.connect(comp); comp.connect(ac.destination);

  const bus = ac.createGain(); bus.gain.value = 1; bus.connect(master);
  const echo = ac.createDelay(2.0);
  echo.delayTime.value = plan.stepDur * 3;
  const fb = ac.createGain(); fb.gain.value = 0.30;
  const elp = ac.createBiquadFilter(); elp.type = 'lowpass'; elp.frequency.value = 3200;
  echo.connect(fb); fb.connect(elp); elp.connect(echo);
  const wet = ac.createGain(); wet.gain.value = 0.18;
  echo.connect(wet); wet.connect(master);

  const padFilter = ac.createBiquadFilter();
  padFilter.type = 'lowpass'; padFilter.frequency.value = mood.filter; padFilter.Q.value = 0.6;
  const lfo = ac.createOscillator(); lfo.frequency.value = 0.07;
  const lfoG = ac.createGain(); lfoG.gain.value = mood.filter * 0.4;
  lfo.connect(lfoG); lfoG.connect(padFilter.frequency); lfo.start();
  padFilter.connect(bus);

  const noiseBuf = ac.createBuffer(1, ac.sampleRate * 0.2, ac.sampleRate);
  { const d = noiseBuf.getChannelData(0); const nr = rngFor('noise'); for (let i = 0; i < d.length; i++) d[i] = nr.f() * 2 - 1; }

  const t0 = ac.currentTime + 0.12;
  const stepDur = plan.stepDur;
  const barDur = stepDur * 8;
  const endT = t0 + DUR;

  const padVoice = (freq, at, dur) => {
    const g = ac.createGain(); g.gain.value = 0;
    g.gain.setValueAtTime(0, at);
    g.gain.linearRampToValueAtTime(plan.mood.padGain, at + Math.min(1.2, dur * 0.4));
    g.gain.setValueAtTime(plan.mood.padGain, Math.max(at, at + dur - 0.4));
    g.gain.linearRampToValueAtTime(0.0001, at + dur + 0.3);
    for (const det of [-6, 6]) {
      const o = ac.createOscillator();
      o.type = plan.mood.padType; o.frequency.value = freq; o.detune.value = det;
      o.connect(g); o.start(at); o.stop(at + dur + 0.5);
    }
    g.connect(padFilter);
  };
  const pluckAt = (midi, at, vel) => {
    const f = midiF(midi);
    const g = ac.createGain();
    const peak = plan.mood.pGain * vel;
    g.gain.setValueAtTime(0, at);
    g.gain.linearRampToValueAtTime(peak, at + 0.010);
    g.gain.exponentialRampToValueAtTime(0.0001, at + plan.mood.pDecay);
    const mk = (type, freq, mult) => {
      const o = ac.createOscillator(); o.type = type; o.frequency.value = freq;
      const og = ac.createGain(); og.gain.value = mult;
      o.connect(og); og.connect(g); o.start(at); o.stop(at + plan.mood.pDecay + 0.1);
    };
    if (plan.mood.pluck === 'marimba') { mk('sine', f, 0.8); mk('sine', f * 3.02, 0.15); }
    else if (plan.mood.pluck === 'felt') { mk('triangle', f, 0.75); mk('sine', f * 2, 0.12); }
    else mk(plan.mood.pluck, f, 0.85);
    g.connect(bus); g.connect(echo);
  };
  const bassAt = (midi, at, dur, gain) => {
    const o = ac.createOscillator(); o.type = 'sine'; o.frequency.value = midiF(midi - 12);
    const g = ac.createGain();
    g.gain.setValueAtTime(0, at);
    g.gain.linearRampToValueAtTime(gain, at + 0.06);
    g.gain.setValueAtTime(gain, Math.max(at, at + dur - 0.15));
    g.gain.linearRampToValueAtTime(0.0001, at + dur);
    o.connect(g); g.connect(bus); o.start(at); o.stop(at + dur + 0.1);
  };
  const hatAt = (at, vel) => {
    const src = ac.createBufferSource(); src.buffer = noiseBuf;
    const hp = ac.createBiquadFilter(); hp.type = 'highpass'; hp.frequency.value = 6500;
    const g = ac.createGain();
    g.gain.setValueAtTime(0.045 * vel, at);
    g.gain.exponentialRampToValueAtTime(0.0001, at + 0.045);
    src.connect(hp); hp.connect(g); g.connect(bus);
    src.start(at); src.stop(at + 0.06);
  };

  let bar = 0, step = 0;
  const nBars = Math.ceil(DUR / barDur);
  const schedule = () => {
    const horizon = ac.currentTime + 0.45;
    while (bar < nBars && t0 + bar * barDur < horizon) {
      const at = t0 + bar * barDur;
      if (at < endT - 0.5) {
        const chord = plan.chords[Math.min(bar, plan.chords.length - 1)];
        for (const m of chord) padVoice(midiF(m), at, barDur);
        if (plan.mood.bass === 'held') bassAt(chord[0], at, barDur, 0.13);
        else if (plan.mood.bass === 'drone') bassAt(chord[0], at, barDur + 0.2, 0.11);
      }
      bar++;
    }
    while (step < plan.steps.length && t0 + step * stepDur < horizon) {
      const at = t0 + step * stepDur;
      if (at < endT - 0.6) {
        const st = plan.steps[step];
        if (st.pluck !== null) pluckAt(st.pluck, at, 1);
        if (st.hat) hatAt(at, st.hatV);
        if (plan.mood.bass === 'pulse' && step % 2 === 0) {
          const chord = plan.chords[Math.min(Math.floor(step / 8), plan.chords.length - 1)];
          bassAt(chord[0], at, stepDur * 0.85, 0.12);
        }
      }
      step++;
    }
    if (ac.currentTime > endT + 0.5 && schedTimer) { clearInterval(schedTimer); schedTimer = null; }
  };
  master.gain.setValueAtTime(0.8, endT - 1.0);
  master.gain.linearRampToValueAtTime(0.0001, endT - 0.05);
  schedule();
  schedTimer = setInterval(schedule, 110);
}

function stopAudio() {
  if (schedTimer) { clearInterval(schedTimer); schedTimer = null; }
  if (ac) { try { ac.close(); } catch (e) {} ac = null; master = null; }
}

/* ---------------------------------------------------------------- frame */
function renderSection(fn, tLocal, alpha) {
  // Opaque section: draw straight to the stage. The offscreen layer only earns
  // its full-frame clear + composite during the two crossfades.
  if (alpha >= 0.999) {
    ctx.save();
    fn(ctx, tLocal);
    ctx.restore();
    return;
  }
  const x2 = L.x;
  x2.save();
  x2.setTransform(DPR, 0, 0, DPR, 0, 0);
  x2.clearRect(0, 0, W, H);
  fn(x2, tLocal);
  x2.restore();
  ctx.save();
  ctx.globalAlpha = alpha;
  ctx.drawImage(L.c, 0, 0, W, H);
  ctx.restore();
}

const xfp = (t, b) => smooth(clamp((t - (b - XF / 2)) / XF));

function renderFrame(t) {
  t = clamp(t, 0, DUR);
  drawBg(t);
  const p1 = xfp(t, T1), p2 = xfp(t, T2);
  if (p1 < 1) renderSection(drawTitleCard, t, 1 - p1);
  const vizA = p1 * (1 - p2);
  if (vizA > 0.001) renderSection(drawViz, t - T1, vizA);
  if (p2 > 0.001) renderSection(drawOutro, t - T2, p2);
  drawPost(t);
  updateHud(t);
}

/* ---------------------------------------------------------------- playback */
let started = false, paused = false, tPlay = 0, lastNow = 0, elapsed = 0;

const $ = (id) => document.getElementById(id);

function updateHud(t) {
  if (HUD_OFF) return;
  const bar = $('barfill');
  if (bar) bar.style.width = (clamp(t / DUR) * 100).toFixed(2) + '%';
}

function start() {
  if (started) return;
  started = true;
  const boot = $('boot');
  if (boot) boot.classList.add('gone');
  const hud = $('hud');
  if (hud && !HUD_OFF) {
    hud.classList.add('on');
    setTimeout(() => { const k = $('keys'); if (k) k.classList.add('ghost'); }, 4200);
  }
  if (!FIXED && !NO_MUSIC) { try { initAudio(); if (ac && ac.state === 'suspended') ac.resume(); } catch (e) {} }
  lastNow = performance.now();
}

function restart() {
  tPlay = 0;
  stopAudio();
  if (started && !FIXED && !NO_MUSIC) { try { initAudio(); } catch (e) {} }
}

function animate() {
  requestAnimationFrame(animate);
  const now = performance.now();
  let dt = (now - lastNow) / 1000;
  lastNow = now;
  if (dt > 0.1) dt = 0.1;
  if (started && !paused) {
    tPlay += dt;
    if (tPlay >= DUR) {
      if (LOOP) restart();
      else tPlay = DUR;
    }
  }
  renderFrame(started ? tPlay : Math.min(0.0, tPlay));
}

window.addEventListener('pointerdown', start);
window.addEventListener('keydown', (e) => {
  if (e.code === 'Space') { if (!started) start(); else { paused = !paused; if (ac) (paused ? ac.suspend() : ac.resume()); const pi = $('paused'); if (pi) pi.style.opacity = paused ? 1 : 0; } e.preventDefault(); }
  else if (e.key === 'ArrowRight') { tPlay = clamp(tPlay + 5, 0, DUR); }
  else if (e.key === 'ArrowLeft') { tPlay = clamp(tPlay - 5, 0, DUR); }
  else if (e.key === 'r' || e.key === 'R') restart();
  else if (e.key === 'l' || e.key === 'L') { LOOP = !LOOP; }
  else if (e.key === 'h' || e.key === 'H') { const hud = $('hud'); if (hud) hud.classList.toggle('on'); }
});

let resizeT = null;
window.addEventListener('resize', () => {
  clearTimeout(resizeT);
  resizeT = setTimeout(() => { sizeAll(); initBg(); initPost(); buildLayouts(); renderFrame(started ? tPlay : 0); }, 140);
});

/* ---------------------------------------------------------------- harness */
window.__start = start;
window.__tick = (dt) => { elapsed = clamp(elapsed + dt, 0, DUR); tPlay = elapsed; if (!started) started = true; renderFrame(elapsed); };
window.__seek = (t) => { elapsed = clamp(t, 0, DUR); tPlay = elapsed; if (!started) started = true; renderFrame(elapsed); };

/* ---------------------------------------------------------------- boot */
async function preloadFonts() {
  const wants = [
    fontStr('display', 64),
    fontStr('body', 32),
    fontStr('body', 32, { w: 500 }),
    fontStr('body', 32, { w: 600 }),
    fontStr('body', 32, { w: 700 }),
  ];
  try {
    await Promise.race([
      Promise.allSettled(wants.map(f => document.fonts.load(f, 'AaBb019'))).then(() => document.fonts.ready),
      new Promise(res => setTimeout(res, 2500)),
    ]);
  } catch (e) { /* fallback stacks are fine */ }
}

(async function init() {
  try {
    sizeAll();
    await preloadFonts();
    plan = buildPlan();
    initBg();
    initPost();
    buildLayouts();
    const t0 = parseFloat(PARAMS.get('t') || '0') || 0;
    if (t0 > 0) tPlay = elapsed = clamp(t0, 0, DUR);
    renderFrame(tPlay);
    if (!FIXED) animate();
    window.__READY__ = true;
    if (AUTOSTART) setTimeout(start, 120);
  } catch (err) {
    showFatal('ENGINE INIT FAILED', String(err && err.stack || err));
  }
})();

})();
