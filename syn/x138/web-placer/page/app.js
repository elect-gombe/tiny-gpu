// The page: what is asked for, what is shown. The circuit is loaded here only to look at; the work is in engine.js.
import { load, F_ALONE, BSRAM, DSP, FIXED, FF, RAM, MUX, ROWS, COLS, rowOf, colOf, at } from './core.js';
import { View } from './view.js';
import { loadRoutes, Routes } from './routes.js';
import { trade, shift, vacate, vacateSites, strip, delta, nearest, apply } from './edit.js';
const $ = (s) => document.querySelector(s), el = (t, o = {}, ...c) => { const e = Object.assign(document.createElement(t), o); e.append(...c.filter((x) => x != null)); return e; };
const name = new URLSearchParams(location.search).get('data') ?? 'okq', base = `data/${/^[\w-]+$/.test(name) ? name : 'okq'}/`;
let HUES = ['#338ced', '#e76624', '#00a888', '#d28e05', '#e24d8b', '#0aac23', '#9887ef', '#eb6263'], GREY = '#5c6866', KIND = [0, 1, 2, 3, 4, 5, 6, -1].map((k) => k < 0 ? GREY : HUES[k]);
const keep = new URLSearchParams(location.search).get('store') ?? ''; const rgb = (h) => [1, 3, 5].map((k) => parseInt(h.slice(k, k + 2), 16)), num = (v, n = 0) => v.toLocaleString('ja-JP', { minimumFractionDigits: n, maximumFractionDigits: n });
const SLACK = [[0, '#f0525a', '間に合わない（0 ns未満）'], [1, '#e76624', '余裕 1 ns 未満'], [3, '#d28e05', '余裕 1〜3 ns'], [1e9, '#3f5a78', '余裕 3 ns 以上']];
const st = { mode: 'part', off: new Set(), pick: null, net: null, path: null, region: null, run: null, live: null, shown: 0, history: [], look: null, lookFor: null, trace: [], names: null };
let d, view, worker, dirty = true, occ, occFor, ends, over, ctx, W = 1, H = 1, period = 19.2;
const cur = () => st.live ?? st.history[st.shown]?.pos ?? d.pos0, redraw = () => { dirty = true; };

const fail = (e) => { $('#cover').hidden = false; $('#coverText').textContent = `動かせませんでした: ${e.message ?? e}`; };
addEventListener('unhandledrejection', (e) => fail(e.reason));

async function start() {
  over = $('#over'); ctx = over.getContext('2d'); d = await load(base, true); if (d.head.hues) HUES = d.head.hues; period = d.head.period; view = new View($('#gl'), d); view.size(); view.fit(); paint(); loop();
  $('#sub').textContent = `${num(d.N)}部品・${num(d.M)}配線（${d.head.name}）`; $('#coverText').textContent = 'タイミングを計算中'; parts();
  d.text(base).then(([c, n]) => { st.names = c; st.nets = n; panel(); }).catch(() => { $('#cell').textContent = '部品名を読み込めませんでした。'; });
  worker = new Worker('engine.js', { type: 'module' }); worker.onmessage = ({ data }) => got(data); worker.onerror = (e) => fail(e.message || 'ワーカーを起動できません'); worker.postMessage({ type: 'load', base: new URL(base, location.href).href, period });
}

function got(m) {
  if (m.type === 'helper') { const w = new Worker('route-worker.js', { type: 'module' }); w.onmessage = () => { w.onmessage = null; w.postMessage({ port: m.port }, [m.port]); }; w.onerror = (e) => worker.postMessage({ type: 'lost', text: e.message ?? '' }); (st.helpers ??= []).push(w); return; }
  if (m.type === 'ready') {
    st.history = [{ name: '元の配置', pos: d.pos0, m: m.m, fixed: true }]; $('#cover').hidden = true; $('#go').disabled = $('#lay').disabled = false; fetch(base + 'pins.bin', { method: 'HEAD' }).then((r) => { $('#lay').hidden = $('#loopRow').hidden = !r.ok; }); $('#sub').textContent = `${num(d.N)}部品・${num(d.M)}配線（${d.head.name}）／ GPU: ${m.gpu || '名前は不明'}`;
    $('#basis').textContent = d.head.gowin.mhz === null ? '数字はすべて見積もりで、この回路のGowin実測には合わせていません。比べるのは、同じ条件の回路どうしにしてください。' : `速度は見積もりです。元の配置のGowin実測（${num(d.head.gowin.mhz, 1)} MHz）に合わせてあります。DDR3と映像の回路は含みません。最終の確認はGowinの配線で行ってください。`;
    st.movable = m.movable; restore().then(() => { show(st.history.length - 1); return known(); });
  } else if (m.type === 'round') {
    if (st.ok) ways(); st.run.f = m.f; if (m.s.rounds) st.trace.push([m.f, m.m.mhz, m.m.sum, m.best.mhz]); if (m.pos) { st.live = m.pos; view.place(m.pos, 170); st.look = null; if (st.mode === 'slack') ask(); else if (st.mode === 'move') paint(); redraw(); }
    st.now = m.m; st.best = m.best; numbers(); chart(); $('#prog i').style.width = `${m.f * 100}%`; $('#state').textContent = m.s.rounds ? `入れ替え ${num(m.s.swaps)}回${m.s.pushed ? `・押しのけ ${num(m.s.pushed)}回` : ''} ／ ここまでの最良 ${num(m.best.mhz, 1)} MHz・配線 ${num(m.best.sum)}` : '始めています';
  } else if (m.type === 'routing') { if (!st.run) return; st.run.f = m.f; $('#prog i').style.width = `${100 * m.f}%`; $('#state').textContent = `配線中${m.rounds ? `（${m.k + 1}/${m.rounds + 1}回目）` : ''}：取り合っている配線 ${num(m.over)}本${m.mhz ? ` ／ いまの経路で ${num(m.mhz, 1)} MHz` : ''}`; }
  else if (m.type === 'wired') {
    st.run = null; busy(false); laid(m, st.history[st.shown]); $('#state').textContent = verdict(m.head.real); save(); ways(); wires(); numbers(); history(); panel(); redraw();
  } else if (m.type === 'done') {
    const o = st.run.o, same = m.pos.every((p, i) => p === st.run.from[i]); st.live = null; st.run = null; st.best = null; busy(false);
    if (m.bad.length) { $('#state').textContent = `規則に反する配置になったため捨てました: ${m.bad[0]}`; $('#state').className = 'note bad'; show(st.shown); return; }
    if (same) { $('#state').textContent = '今の配置より良いものは見つかりませんでした。「大きく」か、長めの時間で試せます。' + (m.wires ? ' ' + verdict(m.wires.head.real) : ''); if (m.wires) { laid(m.wires, st.history[st.shown]); save(); } show(st.shown); return; }
    st.history.push({ pins: o.pins, shut: o.shut, name: `結果 ${1 + Math.max(0, ...st.history.map((h) => +(/^結果 (\d+)$/.exec(h.name)?.[1] ?? 0)))}`, pos: m.pos, m: m.m, about: `${{ timing: '速度', wire: '配線の長さ' }[o.goal]}${o.wires ? '・配線しながら' : ''}・${num(m.seconds)}秒・入れ替え ${num(m.swaps)}回${m.laps ? `・配線の取り合い ${m.laps.map((l) => num(l.shared)).join('→')}本` : ''}${o.region ? '・範囲指定' : ''}` });
    if (m.wires) { laid(m.wires, st.history.at(-1)); st.laps = m.laps; }
    $('#state').textContent = `${m.stopped ? '止めました' : '終わりました'}。配置の規則はすべて守られています。${m.wires ? verdict(m.wires.head.real) : ''}`; save(); show(st.history.length - 1);
  } else if (m.type === 'look') { if (m.id !== st.lookFor) return; st.lookFor = null; if (st.again) { st.again = false; ask(); return; } st.look = m; const h = st.history[st.shown]; if ((h?.hand || h?.guess) && !st.live) { h.m = m.m; h.guess = false; numbers(); history(); if (m.bad.length) say(`規則に反しています: ${m.bad[0]}`, true); save(); } paint(); if (!st.live) paths(); }
  else if (m.type === 'error') { st.live = null; if (st.run) { st.run = null; busy(false); } if (!st.history.length) fail(m.text); else { $('#state').textContent = `止まりました: ${m.text}`; $('#state').className = 'note bad'; show(st.shown); } }
}
const verdict = (r) => r.shared + r.open ? `配線は通りきらず、${num(r.shared + r.open)}本が取り合いのまま残りました。` : `全部の配線が通り、引いた経路では ${num(r.mhz, 1)} MHzです。`;
function laid(w, h) { const s = new Routes({ ...w.head, name: h.name }, w.a); st.sets ??= []; const old = st.sets.filter((q) => q.head.ours); if (old.length > 2) st.sets.splice(st.sets.indexOf(old.at(-1)), 1); st.sets = [s, ...st.sets]; h.real = w.head.real; if (!routed()) $('#wires').value = 'route'; }   // the wires of our own router, kept while the page is open
const ask = () => { if (st.lookFor) { st.again = true; return; } st.lookFor = Math.random(); worker.postMessage({ type: 'look', id: st.lookFor, pos: cur(), period, shut: st.history[st.shown]?.shut, check: !!st.history[st.shown]?.hand && !st.live }); };

// ---- what is shown
function show(k) { if (st.shown !== k) st.undo = st.redo = []; st.shown = k; st.live = null; st.now = st.history[k].m; st.look = null; st.path = null; view.place(cur(), 500); ways(); paint(); numbers(); history(); ask(); panel(); wires(); buttons(); redraw(); }

function paint() {                        // a colour for every cell
  const { a, N } = d, c = new Uint8Array(4 * N), pos = cur(), part = HUES.map(rgb), kind = KIND.map(rgb), slack = SLACK.map((s) => rgb(s[1]));
  for (let i = 0; i < N; i++) {
    let q, on = 255; const k = a.kind[i];
    if (st.mode === 'kind') { q = kind[k]; if (st.off.has(k)) on = 0; } else if (st.mode === 'slack') { const s = st.look?.slack[i] ?? 1e9, b = SLACK.findIndex((e) => s < e[0]); q = slack[b < 0 ? 3 : b]; if (st.off.has(b < 0 ? 3 : b)) on = 0; else if (b === 3 || b < 0) on = 150; }
    else if (st.mode === 'move') { const p = pos[i], o = d.pos0[i], l = Math.abs(rowOf(p) - rowOf(o)) + Math.abs(colOf(p) - colOf(o)), t = Math.min(1, l / 40); q = l ? [30 + 175 * t, 90 + 135 * t, 170 + 83 * t] : [58, 68, 70]; }
    else { q = part[a.part[i]]; if (st.off.has(a.part[i])) on = 0; }
    if (k === FIXED && st.mode !== 'kind') on = 90; if (on && st.mode === 'real') on = 90;
    c[4 * i] = q[0]; c[4 * i + 1] = q[1]; c[4 * i + 2] = q[2]; c[4 * i + 3] = on;
  }
  view.hot = st.mode === 'real'; view.colour(c); if (st.set && st.offFor !== [...st.off].join()) ways(); legend(); redraw();
}

function legend() {
  const L = $('#legend'), { a, head } = d, count = (v, n) => { const c = new Array(n).fill(0); for (const x of v) c[x]++; return c; };
  const rows = (names, cols, n) => names.map((t, k) => n[k] ? el('button', { type: 'button', className: st.off.has(k) ? 'off' : '', title: '押すと表示／非表示', onclick: () => { st.off.has(k) ? st.off.delete(k) : st.off.add(k); paint(); } }, el('i', { style: `background:${cols[k]}` }), el('span', { textContent: t }), el('b', { textContent: num(n[k]) })) : null).filter(Boolean);
  const ramp = (css, x, y) => [el('div', { className: 'ramp', style: `background:linear-gradient(90deg,${css})` }), el('div', { className: 'ends' }, el('span', { textContent: x }), el('span', { textContent: y }))];
  if (st.mode === 'part') L.replaceChildren(...rows(head.parts, HUES, st.np ??= count(a.part, 8)));
  else if (st.mode === 'kind') L.replaceChildren(...rows(head.kinds, KIND, st.nk ??= count(a.kind, 8)));
  else if (st.mode === 'slack') { const n = [0, 0, 0, 0]; if (st.look) for (const s of st.look.slack) { const b = SLACK.findIndex((e) => s < e[0]); n[b < 0 ? 3 : b]++; } L.replaceChildren(...rows(SLACK.map((s) => s[2]), SLACK.map((s) => s[1]), st.look ? n : [1, 1, 1, 1])); }
  else if (st.mode === 'real') L.replaceChildren(...ramp('#202527,#1763bf,#cce3fd', '配線 0本', `${st.sets?.[0]?.head.tracks ?? 102}本（1タイルの縦・横それぞれの上限）`), el('p', { className: 'note', textContent: st.set ? `「${st.set.head.name}」${st.set.head.ours ? 'をこの画面の配線器で' : 'をGowinが'}配線したときの、縦横で多いほう` : '経路のデータがありません' }));
  else L.replaceChildren(...ramp('#3a4446,#1e5aaa,#cde1fd', '動いていない', '40タイル以上'));
}

function occupied() { const p = cur(); if (occFor !== p) { d.reserve(st.live ? null : st.history[st.shown]?.shut, p); occ = d.occupancy(p); occFor = p; ends = new Map(); for (let i = 0; i < d.N; i++) if (d.a.s[i] >= 8) { const y = rowOf(p[i]), x = colOf(p[i]), k = d.a.kind[i]; for (let q = 0; q <= (k === FIXED ? 0 : d.a.typ[i] === d.wide ? 5 : 2); q++) { const t = y * 256 + x + q; ends.has(t) ? ends.get(t).push(i) : ends.set(t, [i]); } } } return occ; }
function under(mx, my) {
  const { cam } = view, tx = (mx - cam.x) / cam.z, ty = (my - cam.y) / cam.z, x = Math.floor(tx), y = Math.floor(ty); if (x < 0 || y < 0 || x >= COLS || y >= ROWS) return null;
  const o = occupied(), h = ends.get(y * 256 + x); if (h) { const p = cur(); const i = h.length === 1 ? h[0] : h.find((i) => (p[i] & 3) === (tx - colOf(p[i]) < 1.5 ? 1 : 2)) ?? h[0]; return { x, y, i }; }
  if (cam.z < 14) return { x, y, i: null };
  const u = Math.floor((tx - x - 0.06) / 0.22), v = Math.floor((ty - y - 0.06) / 0.22); if (u < 0 || v < 0 || u > 3 || v > 3) return { x, y, i: null };
  const s = v * 2 + (u >> 1), q = 4 * at(y, x, s), l = u & 1 ? o[q + 1] : o[q]; if (l >= 0) return { x, y, i: l }; if (!(u & 1) && o[q + 2] >= 0) return { x, y, i: o[q + 2] };
  const r = o[4 * at(y, x, 0)]; return { x, y, i: r >= 0 && d.a.kind[r] === RAM && v < 3 ? r : null };
}

// ---- wires
const unit = (i, w = 200) => [...rgb(HUES[d.a.part[i]]), w];
function net(n, c, w, out, near) {   // near: only what begins or ends at one of these cells
  if (st.ok?.[n] && routed()) { if (!near) st.set.lines(n, c, w, out); return; }
  const { np0, npin } = d.a, pos = cur(), s = npin[np0[n]], a = view.mid(s, pos); for (let k = np0[n] + 1; k < np0[n + 1] && k < np0[n] + 3000; k++) { if (near && !near.has(s) && !near.has(npin[k])) continue; const b = view.mid(npin[k], pos); out.push({ p: [...a, ...b], c, w }); } }
const len = (n) => { const { np0, npin } = d.a, p = cur(); let y0 = 999, y1 = 0, x0 = 999, x1 = 0; for (let k = np0[n]; k < np0[n + 1]; k++) { const q = p[npin[k]], y = rowOf(q), x = colOf(q); y0 = Math.min(y0, y); y1 = Math.max(y1, y); x0 = Math.min(x0, x); x1 = Math.max(x1, x); } return y1 - y0 + x1 - x0; };
function seen() {                         // the cells on screen, when they are few enough to tell apart
  const { cam } = view, x0 = Math.max(0, Math.floor(-cam.x / cam.z)), y0 = Math.max(0, Math.floor(-cam.y / cam.z)), x1 = Math.min(COLS - 1, Math.floor((W - cam.x) / cam.z)), y1 = Math.min(ROWS - 1, Math.floor((H - cam.y) / cam.z)); if ((x1 - x0 + 1) * (y1 - y0 + 1) > 700) return null;
  const o = occupied(), c = new Set(); for (let y = y0; y <= y1; y++) for (let x = x0; x <= x1; x++) { for (let s = 0; s < 8; s++) for (let l = 0; l < 3; l++) { const i = o[4 * at(y, x, s) + l]; if (i >= 0) c.add(i); } for (const i of ends.get(y * 256 + x) ?? []) if (d.a.kind[i] !== FIXED) c.add(i); } return c;
}
function wires() {
  const out = [], c = st.view = view.cam.z >= 30 ? seen() : null; st.viewNets = c ? new Set() : null;
  if (c) for (const i of c) for (let e = d.cn0[i]; e < d.cn0[i + 1]; e++) st.viewNets.add(d.cn[e]);
  if (c && $('#wires').value !== 'none' && !st.path && st.pick == null && st.net == null) for (const n of st.viewNets) if (out.length < 40000) net(n, unit(d.a.npin[d.a.np0[n]], Math.max(35, Math.min(170, 90000 / c.size))), 1, out, c);
  if (st.pick != null) for (const n of netsOf(st.pick)) net(n, unit(d.a.npin[d.a.np0[n]], 190), 1.3, out);
  if (st.net != null) net(st.net, [255, 255, 255, 230], 2, out);
  if (st.path) st.path.hops.forEach((h, k) => { const c = h.wire > 2 ? [240, 82, 90, 255] : [255, 255, 255, 235], b = k && way(st.path.hops[k - 1].cell, h.cell); if (b) for (const p of b) out.push({ p, c, w: 2.4 }); else if (k) out.push({ p: [...view.mid(st.path.hops[k - 1].cell, cur()), ...view.mid(h.cell, cur())], c: h.wire > 2 ? [240, 82, 90, 255] : [255, 255, 255, 235], w: 2.6 }); });
  view.wire(out, !st.path && st.pick == null && st.net == null); fade(); wayNote();
}
const netsOf = (i) => [...d.cn.subarray(d.cn0[i], d.cn0[i + 1])];

// ---- over the drawing: names, the chosen range, what is chosen
function overlay() {
  const r = devicePixelRatio || 1, { cam } = view; ctx.setTransform(r, 0, 0, r, 0, 0); ctx.clearRect(0, 0, W, H); const pos = cur(), px = ([x, y]) => [x * cam.z + cam.x, y * cam.z + cam.y];
  if (cam.z >= 130 && st.view && st.names && !st.live) { ctx.font = `${Math.min(12, cam.z * 0.052)}px ui-monospace, Consolas, monospace`; ctx.fillStyle = '#fff'; ctx.textBaseline = 'middle'; for (const i of st.view) { if (d.a.kind[i] === MUX) continue; const [x, y] = px(view.mid(i, pos)), w = d.a.s[i] >= 8 ? cam.z * 2.6 : cam.z * 0.2; const t = short(i), m = Math.floor(w / (Math.min(12, cam.z * 0.052) * 0.56)); if (m >= 4) ctx.fillText(t.length > m ? '…' + t.slice(1 - m) : t, x - w / 2 + 2, y); } }
  const own = st.ddr && st.history[st.shown]?.shut?.length ? st.ddr.map ??= st.ddr.tiles.reduce((m, [y, x, n]) => { m[y * COLS + x] = n; return m; }, new Uint8Array(ROWS * COLS)) : null; if ($('#ddr').checked && (own || st.set && !st.live)) { ctx.fillStyle = '#ffffff'; const T = own ?? st.set.ddrTiles, z = cam.z; for (let y = 0; y < ROWS; y++) for (let x = 0; x < COLS; x++) { const n = T[y * COLS + x]; if (!n) continue; const [a, b] = px([x, y]); if (a > W || b > H || a + z < 0 || b + z < 0) continue; ctx.globalAlpha = 0.25 + 0.06 * n; if (z < 14) ctx.fillRect(a, b, z, z); else { ctx.strokeStyle = '#fff'; ctx.strokeRect(a + 1, b + 1, z - 2, z - 2); } } ctx.globalAlpha = 1; }
  if (st.mode === 'part' && cam.z < 12 && !st.pick && !st.path) label(pos, px);
  for (const [y0, y1, x0, x1] of (st.history[st.shown]?.shut ?? []).filter(Array.isArray)) { const a = px([x0, y0]), b = px([x1 + 1, y1 + 1]); ctx.save(); ctx.beginPath(); ctx.rect(a[0], a[1], b[0] - a[0], b[1] - a[1]); ctx.clip(); ctx.strokeStyle = '#ffffff30'; for (let k = a[0] - (b[1] - a[1]); k < b[0]; k += 12) { ctx.beginPath(); ctx.moveTo(k, b[1]); ctx.lineTo(k + b[1] - a[1], a[1]); ctx.stroke(); } ctx.restore(); ctx.strokeStyle = '#ffffffa0'; ctx.strokeRect(a[0], a[1], b[0] - a[0], b[1] - a[1]); }
  if (st.region) { const [y0, y1, x0, x1] = st.region, a = px([x0, y0]), b = px([x1 + 1, y1 + 1]); ctx.strokeStyle = '#fff'; ctx.setLineDash([6, 4]); ctx.strokeRect(a[0], a[1], b[0] - a[0], b[1] - a[1]); ctx.setLineDash([]); }
  const mark = (i, c) => { const [x, y] = px(view.mid(i, pos)); ctx.strokeStyle = c; ctx.lineWidth = 2; ctx.beginPath(); ctx.arc(x, y, Math.max(6, cam.z * 0.17), 0, 7); ctx.stroke(); ctx.lineWidth = 1; };
  pinned(px); if (st.drag?.to) ghost(px); if (st.pick != null) mark(st.pick, '#fff'); if (st.path) { mark(st.path.hops[0].cell, '#8fe3d4'); mark(st.path.hops.at(-1).cell, '#fff'); }
}
function label(pos, px) {                 // each part's name where most of it is
  if (st.live && st.labelAt && performance.now() - st.labelT < 600) return draw(); st.labelT = performance.now(); const n = 23, m = 14; st.labelAt = [];
  for (let k = 0; k < d.head.parts.length; k++) { if (st.off.has(k)) continue; const c = new Uint16Array(n * m); for (let i = 0; i < d.N; i++) if (d.a.part[i] === k) c[(rowOf(pos[i]) >> 3) * n + (colOf(pos[i]) >> 3)]++; let b = 0, v = -1; for (let y = 0; y < m; y++) for (let x = 0; x < n; x++) { let s = 0; for (let p = -1; p < 2; p++) for (let q = -1; q < 2; q++) s += c[(y + p) * n + x + q] || 0; if (s > v) { v = s; b = y * n + x; } } st.labelAt.push([k, (b % n) * 8 + 4, (b / n | 0) * 8 + 4]); }
  draw();
  function draw() { const used = []; ctx.font = '600 12px "Yu Gothic UI", "Hiragino Sans", system-ui'; ctx.textBaseline = 'middle'; for (const [k, x, y] of st.labelAt) { const t = d.head.parts[k], w = ctx.measureText(t).width; let [a, b] = px([x, y]); a = Math.max(w / 2 + 6, Math.min(W - w / 2 - 6, a)); while (used.some((u) => Math.abs(u[1] - b) < 20 && Math.abs(u[0] - a) < (u[2] + w) / 2 + 16)) b += 20; used.push([a, b, w]); ctx.fillStyle = '#12181acc'; ctx.fillRect(a - w / 2 - 6, b - 9, w + 12, 18); ctx.fillStyle = HUES[k]; ctx.fillRect(a - w / 2 - 6, b - 9, 3, 18); ctx.fillStyle = '#fff'; ctx.fillText(t, a - w / 2 + 1, b); } }
}
const short = (i) => st.names?.[i]?.split('/').pop() ?? String(i);

function loop() { requestAnimationFrame(loop); if (over.clientWidth !== W || over.clientHeight !== H) { const first = W === 1; W = over.clientWidth; H = over.clientHeight; const r = devicePixelRatio || 1; over.width = W * r; over.height = H * r; view.size(); if (first) view.fit(); dirty = true; } if (!dirty) return; dirty = view.draw(); overlay(); }

// ---- the panel
function numbers() {
  const z = st.history[0].m, m = st.live ? st.now : st.history[st.shown].m, g = st.live ? null : exact(st.shown)?.head.gowin, rows = [['最高速度（推定MHz）', 'mhz', 1, 1], ['間に合わない終点', 'late', 0, -1], ['配線の長さ（タイル）', 'sum', 0, -1]];
  const a = st.history[0].real, b = st.live ? null : st.history[st.shown].real; if (a || b) { const G = (r, k) => r ? k === 'mhz' ? r.mhz : r.shared + r.open : null; for (const [t, k, n, good] of [['配線した後の速度（MHz）', 'mhz', 1, 1], ['通らずに残った配線', 'left', 0, -1]]) rows.push([t, k, n, good, G(a, k), G(b, k)]); }
  $('#nowHead').textContent = st.live ? 'いま' : st.history[st.shown].name;
  $('#nums tbody').replaceChildren(...rows.map(([t, k, n, good, z0 = z[k], m0 = m[k]]) => { const none = z0 == null || m0 == null, v = none ? 0 : m0 - z0, p = k === 'sum' ? z0 ? 100 * v / z0 : 0 : v, zero = Math.abs(p) < 0.05; return el('tr', {}, el('td', { textContent: t }), el('td', { textContent: z0 == null ? '—' : num(z0, n) }), el('td', { textContent: m0 == null ? '—' : num(m0, n) }), el('td', { className: zero ? '' : v * good > 0 ? 'up' : 'down', textContent: zero ? '—' : `${v > 0 ? '+' : '−'}${num(Math.abs(p), k === 'late' || k === 'left' ? 0 : 1)}${k === 'sum' ? '%' : ''}` })); }));
}
function chart() {
  const C = $('#chart'); C.hidden = st.trace.length < 2; if (C.hidden) return; const z = st.history[0].m, one = (t, k, base, n, u) => {
    const v = st.trace.map((p) => p[k]), lo = Math.min(base, ...v), hi = Math.max(base, ...v), y = (q) => 40 - 36 * (q - lo) / (hi - lo || 1), pts = st.trace.map((p) => `${(p[0] * 160).toFixed(1)},${y(p[k]).toFixed(1)}`).join(' ');
    const f = el('figure', {}, el('figcaption', {}, el('span', { textContent: t }), el('span', { textContent: num(v.at(-1), n) + u }))); f.insertAdjacentHTML('beforeend', `<svg viewBox="0 0 160 44" preserveAspectRatio="none" role="img" aria-label="${t}の移り変わり"><line x1="0" x2="160" y1="${y(base)}" y2="${y(base)}" stroke="#a9a491" stroke-dasharray="3 3" vector-effect="non-scaling-stroke"/><polyline points="${pts}" fill="none" stroke="#0f766e" stroke-width="2" vector-effect="non-scaling-stroke"/></svg>`); return f; };
  C.replaceChildren(one('いまの速度（点線：元）', 1, z.mhz, 1, ' MHz'), one('配線の長さ（点線：元）', 2, z.sum, 0, ''));
}
const item = (left, right, click, on) => el('li', {}, el('button', { type: 'button', onclick: click, className: on ? 'on' : '' }, left, el('span', { className: 'num' }, right)));
const nm = (t) => el('span', { className: 'name', textContent: t }), place = (i) => { const p = cur()[i]; return `R${rowOf(p)}C${colOf(p)}${d.a.s[i] < 8 && ![RAM].includes(d.a.kind[i]) ? `[${(p & 7) >> 1}][${'AB'[p & 1]}]` : ''}`; };
function panel() {
  const real = (n, i) => { if (!st.ok?.[n] || !routed()) return null; const { np0, npin } = d.a, two = np0[n + 1] - np0[n] === 2, t = i ?? (two ? npin[np0[n] + 1] : null), v = t === null ? null : st.set.way(d, n, t); return v === null ? `経路の合計 ${num(st.set.size(n))}` : `経路 ${v}`; };
  const box = $('#cell'), q = $('#find').value.trim().toLowerCase(); if (!st.names) { box.textContent = '部品名を読み込み中'; return; }
  if (q.length > 1) { const hit = []; for (let i = 0; i < d.N && hit.length < 60; i++) if (st.names[i].toLowerCase().includes(q)) hit.push(i); box.replaceChildren(el('p', { className: 'note', textContent: hit.length ? `${hit.length === 60 ? '最初の60' : hit.length}件` : '見つかりません' }), el('ul', { className: 'list' }, ...hit.map((i) => item(nm(st.names[i]), d.head.types[d.a.typ[i]], () => { $('#find').value = ''; pick(i, true); })))); return; }
  if (st.pick != null) {
    const i = st.pick, { np0, npin, driven } = d.a, ns = netsOf(i), side = (out) => ns.filter((n) => (npin[np0[n]] === i && driven[n] === 1) === out).map((n) => [n, len(n)]).sort((a, b) => b[1] - a[1]);
    const row = ([n, l]) => { const s = npin[np0[n]], o = s === i ? np0[n + 1] - np0[n] === 2 ? short(npin[np0[n] + 1]) : `${np0[n + 1] - np0[n] - 1}か所` : short(s); return item(el('span', {}, nm(st.nets?.[n].split('/').pop() ?? n), el('br'), el('small', { textContent: s === i ? `→ ${o}` : `← ${o}` })), real(n, s === i ? null : i) ? `直線 ${l} ／ ${real(n, s === i ? null : i)}` : `直線 ${l}タイル`, () => { if (st.net === n) { const t = npin[np0[n] + (s === i ? 1 : 0)]; pick(t, true); return; } st.net = n; wires(); panel(); redraw(); }, st.net === n); }, s = st.look?.slack[i];
    box.replaceChildren(el('p', { className: 'name', textContent: st.names[i] }), el('p', { className: 'note', textContent: `${d.head.types[d.a.typ[i]]}・${d.head.parts[d.a.part[i]]}・${place(i)}${s < 100 ? `・余裕 ${num(s, 2)} ns` : ''}` }), acts(i),
      ...[[true, '出ていく配線'], [false, '入ってくる配線']].flatMap(([o, t]) => { const l = side(o); return l.length ? [el('b', { textContent: `${t} ${l.length}本` }), el('ul', { className: 'list' }, ...l.slice(0, 80).map(row))] : []; }), el('p', { className: 'note', textContent: '配線を押すと白く表示、もう一度押すと相手の部品へ移ります。行き先が64か所を超える配線は省いています。' }), el('div', {}, el('button', { className: 'small', type: 'button', textContent: '選択を外す', onclick: () => pick(null) }))); return;
  }
  if (st.viewNets && !st.live) { const { np0, npin } = d.a, l = [...st.viewNets].map((n) => [n, len(n)]).sort((a, b) => b[1] - a[1]); box.replaceChildren(el('b', { textContent: `見えている範囲の配線 ${num(l.length)}本（長い順）` }), el('ul', { className: 'list' }, ...l.slice(0, 60).map(([n, q]) => item(el('span', {}, nm(st.nets?.[n].split('/').pop() ?? n), el('br'), el('small', { textContent: `${short(npin[np0[n]])} → ${np0[n + 1] - np0[n] === 2 ? short(npin[np0[n] + 1]) : `${np0[n + 1] - np0[n] - 1}か所` }` })), real(n) ? `直線 ${q} ／ ${real(n)}` : `直線 ${q}タイル`, () => { st.net = st.net === n ? null : n; wires(); panel(); redraw(); }, st.net === n)))); return; }
  if (st.set && !st.live && routed() && st.ok) { const l = st.set.detours(d).filter((e) => st.ok[e.n]); if (l.length) { box.replaceChildren(el('b', { textContent: '遠回りが大きい配線' }), el('p', { className: 'note', textContent: `${st.set.head.ours ? 'この画面の配線器の' : 'Gowinの'}配線で、まっすぐ行くより8タイル以上長い行き先を持つ配線は${num(st.set.many)}本。上から${l.length}本です。押すと経路を描きます。` }), el('ul', { className: 'list' }, ...l.map((e) => item(el('span', {}, nm(st.nets?.[e.n].split('/').pop() ?? e.n), el('br'), el('small', { textContent: `${short(d.a.npin[d.a.np0[e.n]])} → ${short(e.i)}` })), `直線 ${e.straight} ／ 経路 ${e.way}`, () => { detour(e); }, st.net === e.n)))); return; } }
  box.replaceChildren(el('p', { className: 'note', textContent: '拡大すると、見えている部品どうしの配線がここに並びます。部品を押すと、その部品につながる配線だけを表示します。' }));
}
function pick(i, go) { st.pick = i; st.net = null; st.path = null; if (go && i != null) { const [x, y] = view.mid(i, cur()), z = Math.max(view.cam.z, 60); view.cam = { z, x: W / 2 - x * z, y: H / 2 - y * z }; } tab('cell'); wires(); panel(); paths(); redraw(); }
function paths() {
  const P = $('#tab-path'); if (!st.look) { P.replaceChildren(el('p', { className: 'note', textContent: st.live ? '最適化が終わると表示します。' : '計算中' })); return; }
  P.replaceChildren(el('p', { className: 'note', textContent: '時間の余裕が少ない順（出発する部品ごとに1本）。押すと図に描きます。赤は2 nsを超える配線です。' }), el('ul', { className: 'list' }, ...st.look.paths.flatMap((p) => { const on = st.path === p, w = p.hops.reduce((s, h) => s + h.wire, 0);
    const head = item(el('span', {}, nm(`${short(p.hops[0].cell)} → ${short(p.hops.at(-1).cell)}`), el('br'), el('small', { textContent: `${p.hops.length - 1}段・配線 ${num(w, 1)} ns` })), `余裕 ${num(p.slack, 2)} ns`, () => { st.path = on ? null : p; st.pick = st.net = null; if (st.path) { const q = p.hops.map((h) => view.mid(h.cell, cur())), x = q.map((v) => v[0]), y = q.map((v) => v[1]); view.fit(Math.min(...y) - 3, Math.min(...x) - 3, Math.max(...y) + 3, Math.max(...x) + 3); } wires(); paths(); panel(); redraw(); }, on);
    return on ? [head, ...p.hops.map((h) => item(el('span', {}, nm(short(h.cell)), el('br'), el('small', { textContent: `${d.head.types[d.a.typ[h.cell]]}・${place(h.cell)}` })), `配線 ${num(h.wire, 2)} ns`, () => pick(h.cell, true)))] : [head]; })));
}
function history() {
  pinRow();
  $('#tab-hist').replaceChildren(el('p', { className: 'note', textContent: '表示中の配置から次の最適化を始めます。このブラウザに保存されるので、開き直しても残ります。' }), ...st.history.map((h, k) => el('div', { className: `hist${k === st.shown ? ' on' : ''}` }, el('b', { textContent: h.name }), el('span', { className: 'note', textContent: `${h.guess ? '見積もりは表示したときに計算' : `見積もり ${num(h.m.mhz, 1)} MHz・配線 ${num(h.m.sum)}`}${h.real ? h.real.shared + h.real.open ? `・配線すると${num(h.real.shared + h.real.open)}本残る` : `・配線後 ${num(h.real.mhz, 1)} MHz` : ''}${exact(k) ? `・Gowin実測 ${num(exact(k).head.gowin.mhz, 1)} MHz` : ''}${h.pins?.length ? `・固定 ${num(h.pins.length)}個` : ''}${h.about ? `／${h.about}` : ''}` }),
    el('div', {}, k === st.shown ? null : el('button', { className: 'small', type: 'button', textContent: '表示する', disabled: !!st.run, onclick: () => show(k) }), h.fixed ? null : el('button', { className: 'small', type: 'button', textContent: 'CSTを書き出す', onclick: (e) => cst(h, e.target) }), h.fixed ? null : el('button', { className: 'small', type: 'button', textContent: '一覧から消す', disabled: !!st.run, onclick: () => { if (!confirm(`${h.name}を消します。元に戻せません。`)) return; st.history.splice(k, 1); save(); show(Math.min(st.shown >= k ? st.shown - 1 : st.shown, st.history.length - 1)); } })))));
}
async function cst(h, b) { b.disabled = true; b.textContent = '作成中'; try { const [t] = await Promise.all([fetch(base + 'x.cst').then((r) => { if (!r.ok) throw new Error('x.cstを読めません'); return r.text(); })]), names = (await d.text(base))[0], r = d.constraints(t, h.pos, names), full = st.ddr && h.shut?.length && st.ddr.rams.every((w) => h.shut.includes(w)); if (full) r.text = r.text.replace(/\n(GROUP|GRP_LOC)[^\n]*/g, '') + '\n' + await fetch(base + st.ddr.cells).then((q) => q.text()); const a = el('a', { href: URL.createObjectURL(new Blob([r.text], { type: 'text/plain' })), download: `${d.head.name}-${h.name.replace(/\D/g, '')}.cst` }); a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 60000); b.textContent = `書き出しました（${num(r.changed)}行を変更）`; } catch (e) { b.textContent = `失敗: ${e.message}`; } b.disabled = false; }
function tab(t) { for (const b of document.querySelectorAll('[data-tab]')) { const on = b.dataset.tab === t; b.setAttribute('aria-selected', on); $(`#tab-${b.dataset.tab}`).hidden = !on; } }

// ---- results stay in this browser
const store = () => new Promise((ok, no) => { const r = indexedDB.open('gpu-place', 1); r.onupgradeneeded = () => r.result.createObjectStore('runs'); r.onsuccess = () => ok(r.result); r.onerror = () => no(r.error); });
async function save() { try { const db = await store(); db.transaction('runs', 'readwrite').objectStore('runs').put(st.history.filter((h) => !h.fixed), `${d.head.name}:${d.N}${keep}`); } catch { $('#state').textContent += '（このブラウザには保存できませんでした）'; } }
async function restore() { try { const db = await store(), l = await new Promise((ok, no) => { const r = db.transaction('runs').objectStore('runs').get(`${d.head.name}:${d.N}${keep}`); r.onsuccess = () => ok(r.result); r.onerror = () => no(r.error); }); for (const h of l ?? []) if (h.pos?.length === d.N && (!d.check(h.pos).length || (d.mend(h.pos) && !d.check(h.pos).length))) st.history.push(h); } catch { /* nothing kept */ } }

// ---- asking for a run
function parts() { $('#parts').replaceChildren(...d.head.parts.map((t, k) => el('label', {}, el('input', { type: 'checkbox', checked: true, value: k, onchange: () => { const n = mask(); $('#partSum').textContent = n === 255 ? '対象：すべての回路' : `対象：${d.head.parts.filter((_, q) => n >> q & 1).join('、') || 'なし'}`; $('#go').disabled = !n; } }), el('i', { style: `background:${HUES[k]}` }), t))); }
const mask = () => [...document.querySelectorAll('#parts input')].reduce((s, e) => s | (e.checked ? 1 << e.value : 0), 0), val = (n) => document.querySelector(`input[name=${n}]:checked`).value;
function busy(on) { pinRow(); const b = $('#go'); b.textContent = on ? '止めて最良の配置を残す' : '最適化を始める'; b.classList.toggle('stop', on); b.disabled = false; $('#edit').disabled = $('#lay').disabled = on; $('#prog').hidden = !on; for (const e of document.querySelectorAll('.run input, .run select, #area, #areaOff')) e.disabled = on; if (on) $('#state').className = 'note'; }
$('#lay').onclick = () => { if (st.run) return; editing(false); st.run = { from: cur().slice(), f: 0 }; busy(true); history(); worker.postMessage({ type: 'wire', pos: cur(), seconds: 60, period, name: st.history[st.shown].name }); };
$('#loop').onchange = (e) => { if (e.target.checked && +$('#time').value < 60) $('#time').value = 60; }; $('#time').onchange = (e) => { if (+e.target.value < 60) $('#loop').checked = false; };
$('#go').onclick = () => {
  if (st.run) { worker.postMessage({ type: 'stop' }); $('#go').disabled = true; $('#state').textContent = '止めています'; return; }
  editing(false); const T0 = +val('heat'), o = { pins: [...(st.history[st.shown].pins ?? [])], shut: st.history[st.shown].shut, goal: val('goal'), T0, radius: T0 < 1 ? 5 : T0 < 3 ? 8 : 20, seconds: +$('#time').value, period, wires: $('#loop').checked, calm: $('#calm').checked, region: st.region ?? undefined, parts: mask(), T1: 0.05 }, from = cur().slice(); st.run = { o, from, f: 0 }; st.trace = []; st.pick = st.net = st.path = null; busy(true); history(); wires(); worker.postMessage({ type: 'run', pos: from, o });
};
$('#mode').onchange = (e) => { st.mode = e.target.value; st.off.clear(); heat(); if (!st.look && worker) ask(); paint(); };
$('#wires').onchange = () => { wires(); panel(); redraw(); }; $('#ddr').onchange = () => { fade(); redraw(); if ($('#ddr').checked) say(st.ddr && st.history[st.shown]?.shut?.length ? 'DDR3制御装置を固定する場所です。制御装置だけの小さい回路をGowinで配線した結果から取りました。書き出すCSTにも、この場所を書き足します。' : st.set ? `白が「${st.set.head.name}」のDDR3制御回路です。場所と配線の通り道だけで、名前や中身は出しません。` : '実際の経路のデータがまだありません。', !st.set && !st.ddr); }; $('#fit').onclick = () => { view.fit(); wires(); panel(); redraw(); }; $('#find').oninput = panel;
const hold = (on) => () => { if (st.run || !st.history.length || !!st.held === on) return; st.held = on; if (on) { st.live = d.pos0; } else st.live = null; view.place(cur(), 350); ways(); wires(); redraw(); }; { const b = $('#before'); b.onpointerdown = hold(true); b.onpointerup = b.onpointerleave = b.onblur = hold(false); b.onkeydown = (e) => { if (e.key === ' ' || e.key === 'Enter') { e.preventDefault(); hold(true)(); } }; b.onkeyup = hold(false); }
for (const b of document.querySelectorAll('[data-tab]')) b.onclick = () => { tab(b.dataset.tab); if (b.dataset.tab === 'path' && !st.look && !st.run) ask(); };
const areaMode = (on) => { st.area = on; $('#area').setAttribute('aria-pressed', on); $('#area').textContent = on ? '図の上でドラッグ' : st.region ? '範囲を選び直す' : '範囲を選ぶ'; $('#over').classList.toggle('area', on); $('#areaOff').hidden = !st.region; shutRow(); };
$('#area').onclick = () => areaMode(!st.area); $('#areaOff').onclick = () => { st.region = null; areaMode(false); redraw(); };

{ // the mouse and fingers
  const o = $('#over'), P = new Map(); let down = null, moved = false, late, pinch; const tile = (e) => { const r = o.getBoundingClientRect(); return [(e.clientX - r.left), (e.clientY - r.top)]; }, soon = () => { clearTimeout(late); late = setTimeout(() => { wires(); if (!st.live && st.pick == null) panel(); redraw(); }, 60); };
  const zoom = (x, y, k) => { const c = view.cam, z = Math.max(2, Math.min(260, c.z * k)); k = z / c.z; view.cam = { z, x: x - (x - c.x) * k, y: y - (y - c.y) * k }; soon(); redraw(); };
  o.addEventListener('wheel', (e) => { e.preventDefault(); const [x, y] = tile(e); zoom(x, y, Math.exp(-e.deltaY * (e.deltaMode ? 0.05 : 0.0016) * (e.ctrlKey ? 5 : 1))); }, { passive: false });
  o.onpointerdown = (e) => { if (!d) return; o.setPointerCapture(e.pointerId); P.set(e.pointerId, tile(e)); moved = false; down = { at: tile(e), cam: { ...view.cam } }; pinch = null; if (P.size > 1) st.drag = null; else grab(tile(e)); };
  o.onpointermove = (e) => {
    if (!d || !st.history.length) return; const q = tile(e); if (P.has(e.pointerId)) P.set(e.pointerId, q);
    if (P.size === 2) { const [a, b] = [...P.values()], l = Math.hypot(a[0] - b[0], a[1] - b[1]); if (pinch) zoom((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, l / pinch); pinch = l; moved = true; return; }
    if (st.drag) { const x = q[0] - down.at[0], y = q[1] - down.at[1]; if (Math.hypot(x, y) > 4) moved = true; if (moved) { $('#tip').hidden = true; o.classList.add('drag'); aim(q); } return; }
    if (down && P.size) { const dx = q[0] - down.at[0], dy = q[1] - down.at[1]; if (Math.hypot(dx, dy) > 4) moved = true; if (!moved) return; $('#tip').hidden = true;
      if (st.area) { const c = view.cam, f = (v, m, hi) => Math.max(0, Math.min(hi, Math.floor((v - m) / c.z))), x = [f(down.at[0], c.x, COLS - 1), f(q[0], c.x, COLS - 1)].sort((a, b) => a - b), y = [f(down.at[1], c.y, ROWS - 1), f(q[1], c.y, ROWS - 1)].sort((a, b) => a - b); st.region = [...y, ...x]; } else { o.classList.add('drag'); view.cam = { ...down.cam, x: down.cam.x + dx, y: down.cam.y + dy }; soon(); } redraw(); return; }
    const h = st.live && st.run ? null : under(...q), t = $('#tip'); if (!h) { t.hidden = true; return; } t.hidden = false; t.replaceChildren(...(h.i == null ? [`${h.y}行 ${h.x}列${view.cam.z < 14 ? '（拡大すると部品が見えます）' : ''}`] : [el('b', { textContent: st.names?.[h.i] ?? '…' }), el('br'), `${d.head.types[d.a.typ[h.i]]}・${d.head.parts[d.a.part[h.i]]}・${place(h.i)}`])); t.style.left = `${Math.min(q[0] + 14, W - t.offsetWidth - 8)}px`; t.style.top = `${Math.min(q[1] + 16, H - t.offsetHeight - 8)}px`;
  };
  const up = (e) => { P.delete(e.pointerId); o.classList.remove('drag'); if (st.drag) { const g = st.drag; st.drag = null; if (moved) { if (e.type === 'pointerup' && g.r) g.r.ok ? commit(g.r, g) : say(g.r.why, true); redraw(); P.size || (down = null); return; } } if (down && moved && st.area) areaMode(false); if (down && !moved && e.type === 'pointerup' && st.history.length && !st.run) { const h = under(...tile(e)); if (h?.i != null) pick(h.i); else if (st.pick != null || st.net != null || st.path) pick(null); } if (!P.size) down = null; };
  o.onpointerup = up; o.onpointercancel = up; o.onpointerleave = () => { $('#tip').hidden = true; };
  o.onkeydown = (e) => { const s = { ArrowLeft: [60, 0], ArrowRight: [-60, 0], ArrowUp: [0, 60], ArrowDown: [0, -60] }[e.key]; if (s) { view.cam.x += s[0]; view.cam.y += s[1]; } else if (e.key === '+' || e.key === ';') zoom(W / 2, H / 2, 1.3); else if (e.key === '-') zoom(W / 2, H / 2, 1 / 1.3); else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'z') back(e.shiftKey); else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'y') back(true); else if (e.key === 'Escape') { st.drag = null; areaMode(false); pick(null); } else return; e.preventDefault(); soon(); redraw(); };
}

// ---- the wires as Gowin routed them
const routed = () => ['route', 'all'].includes($('#wires').value), exact = (k) => { const h = st.history[k]; if (!h || !st.sets) return null; if (h.setFor !== h.pos || h.setOf !== st.sets.length) { h.setFor = h.pos; h.setOf = st.sets.length; h.set = st.sets.find((s) => !s.head.ours && s.moved(d, h.pos) === 0) ?? null; } return h.set; };
async function known() {                   // every build that Gowin has routed: its wires, and its placement in the list of results
  st.ddr = await fetch(base + 'ddr.json').then((r) => (r.ok ? r.json() : null)).catch(() => null);
  const l = await fetch(base + 'routes.json').then((r) => (r.ok ? r.json() : [])).catch(() => []); st.sets = [];
  for (const f of l) { try { const s = await loadRoutes(base + f.file); st.sets.push(s); if (!st.history.some((h) => s.moved(d, h.pos) === 0) && !d.check(s.pos).length) st.history.splice(st.history.filter((h) => h.fixed).length, 0, { name: s.head.name, pos: s.pos, m: st.history[0].m, fixed: true, guess: true }); } catch (e) { console.warn(e); } }
  for (const f of await fetch(base + 'places.json').then((r) => (r.ok ? r.json() : [])).catch(() => [])) { try {   // placements that came with the circuit, not routed yet: the places of all cells, 4 bytes each
    const p = new Uint32Array(await (await fetch(base + f.file)).arrayBuffer()); if (p.length !== d.N || (d.check(p).length && !(d.mend(p) && !d.check(p).length))) throw new Error(`${f.file}: この回路の配置ではありません`);
    if (!st.history.some((h) => h.fixed && h.name === f.name)) { st.history.splice(st.history.filter((h) => h.fixed).length, 0, { name: f.name, about: f.about, shut: f.shut, pos: p, m: st.history[0].m, fixed: true, guess: true }); if (f.show && st.history.every((h) => h.fixed)) { known.first = st.history.length - 1; } }
  } catch (e) { console.warn(e); } }
  if (known.first) { const k = known.first; known.first = 0; st.shown = -1; show(k); history(); return; }
  st.shown = Math.max(0, st.history.findIndex((h) => h.pos === view.to)); ways(); wires(); history(); numbers(); panel(); redraw();
}
function ways() {                          // which build's wires go with this placement, and which of them still hold
  st.set = null; st.ok = null; st.offFor = [...st.off].join(); if (!st.sets?.length || (st.live && !st.held)) { view.routes(null, null); return; }
  const p = cur(); let best = Infinity; for (const s of st.sets) { const m = s.moved(d, p); if (m < best) { best = m; st.set = s; } } st.movedCells = best; const ok = st.ok = st.set.fresh(d, p), { n0, seg } = st.set, c = new Uint8Array(seg.length), v = new Uint32Array(c.buffer), { np0, npin, part } = d.a, hue = HUES.map((h) => { const [r, g, b] = rgb(h); return (255 << 24 | b << 16 | g << 8 | r) >>> 0; });
  for (let n = 0; n < d.M; n++) if (ok[n]) { const k = part[npin[np0[n]]]; if (!(st.mode === 'part' && st.off.has(k))) v.fill(hue[k], n0[n], n0[n + 1]); }
  view.routes(seg, c); view.ddr(st.set.ddr); if (st.mode === 'real') heat();
}
function fade() { const z = view.cam.z, m = $('#wires').value, on = st.ok && routed() && (m === 'all' || z >= 24), alone = st.path || st.pick != null || st.net != null; view.dfade = $('#ddr').checked && st.set && !st.live ? Math.max(0.16, Math.min(0.75, z / 90)) : 0; view.fade = on ? (alone ? 0.12 : 1) * Math.max(0.1, Math.min(0.62, z / 130)) : 0; }
function wayNote() {
  const b = $('#way'), show = !st.live && routed() && st.sets && (view.cam.z >= 24 || $('#wires').value === 'all' || st.path || st.net != null || st.pick != null); b.hidden = !show; if (!show) return; const s = st.set;
  b.textContent = !s ? '実際の経路のデータがまだないので、直線で描いています' : !st.movedCells ? s.head.ours ? `この画面の配線器が引いた経路${s.head.real.shared + s.head.real.open ? `（${num(s.head.real.shared + s.head.real.open)}本は取り合いのまま）` : ''}` : `「${s.head.name}」をGowinが配線した経路（行き先の${num(100 * s.head.found / s.head.sinks, 1)}%を確認）` : st.movedCells > d.N / 4 ? 'この配置はまだ配線していないので、直線で描いています' : `経路は「${s.head.name}」のもの。動かした部品の配線${num(s.stale)}本は、配線し直すまで直線です`;
}
function heat() { if (st.mode === 'real' && st.set) view.heat(st.set.crowd(), st.set.head.tracks); }
function way(a, b) { if (!st.ok || !routed()) return null; const { np0, npin } = d.a; for (const n of new Set([...netsOf(a), ...big(a)])) if (st.ok[n] && npin[np0[n]] === a) for (let k = np0[n] + 1; k < np0[n + 1]; k++) if (npin[k] === b && st.set.length[k]) return st.set.branch(n, view.mid(a, cur()), view.mid(b, cur())); return null; }
function big(i) { st.bigOf ??= (() => { const m = new Map(), { np0, npin } = d.a; for (let n = 0; n < d.M; n++) if (np0[n + 1] - np0[n] > 64) m.has(npin[np0[n]]) ? m.get(npin[np0[n]]).push(n) : m.set(npin[np0[n]], [n]); return m; })(); return st.bigOf.get(i) ?? []; }
function detour(e) { st.net = st.net === e.n ? null : e.n; if (st.net !== null) { const { n0, seg } = st.set; let x0 = 1e9, x1 = 0, y0 = 1e9, y1 = 0; for (let k = 4 * n0[e.n]; k < 4 * n0[e.n + 1]; k += 2) { x0 = Math.min(x0, seg[k]); x1 = Math.max(x1, seg[k]); y0 = Math.min(y0, seg[k + 1]); y1 = Math.max(y1, seg[k + 1]); } view.fit(y0 / 256 - 3, x0 / 256 - 3, y1 / 256 + 3, x1 / 256 + 3, undefined, 26); } wires(); panel(); redraw(); }

// ---- by hand
let hintT; function say(t, bad) { const h = $('#hint'); h.hidden = false; h.textContent = t; h.className = `hint${bad ? ' bad' : ''}`; clearTimeout(hintT); hintT = setTimeout(() => { h.hidden = true; }, bad || t.length > 60 ? 8000 : 3500); }
const pins = () => st.history[st.shown]?.pins ?? [];
function shutRow() { const l = st.history[st.shown]?.shut ?? []; $('#clearRow').hidden = !st.region && !l.length; $('#clear').hidden = !st.region; $('#clearOff').hidden = !l.length; $('#ddrRow').hidden = !st.ddr || st.ddr.rams.every((w) => l.includes(w)); for (const b of [$('#clear'), $('#clearOff'), $('#ddrRoom')]) b.disabled = !!st.run; }
function pinRow() { const n = pins().length; $('#pinRow').hidden = !n; $('#pinCount').textContent = `固定中の部品 ${num(n)}個（白い点。最適化しても動きません）`; $('#unpin').disabled = !!st.run; }
$('#unpin').onclick = () => { if (st.run || !pins().length) return; const n = pins().length; hand(); const b = st.history[st.shown].pins; st.undo = [...(st.undo ?? []), { fwd: [], rev: [], pins: [b, []] }]; st.redo = []; put([], []); say(`${num(n)}個の固定を外しました。場所はそのままです。最適化を始めると、ほかの部品と同じように動きます。`); };
function buttons() { shutRow(); $('#undo').disabled = !st.undo?.length; $('#redo').disabled = !st.redo?.length; }
function editing(on) { st.edit = on; st.drag = null; $('#edit').setAttribute('aria-pressed', on); $('#editBar').hidden = !on; $('#over').classList.toggle('edit', on); if (on) areaMode(false); if (on) say(view.cam.z < 14 ? '拡大して、動かす部品をドラッグしてください。空いた所か、入れ替えられる部品の上で離します。' : '部品をドラッグしてください。何もない所のドラッグは図の移動です。'); redraw(); }
function hand() {                         // the placement that is changed by hand: a copy, so what it began with stays
  const h = st.history[st.shown]; if (h.hand) return h; const n = 1 + Math.max(0, ...st.history.map((e) => +(/^手動 (\d+)$/.exec(e.name)?.[1] ?? 0))); const c = { name: `手動 ${n}`, hand: true, pos: h.pos, m: h.m, pins: [...(h.pins ?? [])], shut: h.shut, about: `${h.name}から` }; st.history.push(c); st.shown = st.history.length - 1; st.undo = []; st.redo = []; return c;
}
function put(changes, p) { const h = st.history[st.shown]; h.pos = apply(h.pos, changes); h.pins = p; st.look = null; st.path = null; view.place(h.pos, 220); ways(); if (st.mode === 'move') paint(); numbers(); history(); ask(); wires(); panel(); buttons(); redraw(); }
function commit(r, g = {}) {
  const h = hand(), was = r.changes.map(([i]) => [i, h.pos[i]]), before = h.pins, p = new Set(before), v = delta(d, h.pos, r.changes); if ($('#autopin').checked && g.own) for (const i of g.own(r)) p.add(i);
  const step = { fwd: r.changes, rev: was, pins: [before, [...p]], region: g.region ? [st.region, g.region] : null, shut: [h.shut, g.shut ?? h.shut] }; h.shut = step.shut[1]; st.undo = [...(st.undo ?? []), step]; st.redo = []; if (g.region) st.region = g.region; put(r.changes, step.pins[1]);
  say(`動かしました。配線 ${v > 0 ? '+' : v < 0 ? '−' : '±'}${num(Math.abs(v))}タイル${r.left ? `。${num(r.left)}タイルは組や場所の都合で残しました` : ''}`);
}
function back(again) { if (st.run) return; const a = again ? st.redo : st.undo, s = a?.at(-1); if (!s) return; if (again) { st.redo = a.slice(0, -1); st.undo = [...st.undo, s]; } else { st.undo = a.slice(0, -1); st.redo = [...st.redo, s]; } if (s.region) st.region = s.region[again ? 1 : 0]; if (s.shut) st.history[st.shown].shut = s.shut[again ? 1 : 0]; put(again ? s.fwd : s.rev, s.pins[again ? 1 : 0]); }
const shared = (i) => { const p = cur()[i]; if (d.a.s[i] >= 8) return [i]; const o = occupied(), q = 4 * p; return o[q + 3] & F_ALONE ? [o[q], o[q + 1]].filter((x) => x >= 0) : inTile(p & ~7); }, inTile = (t) => { const o = occupied(), l = [], [b, n] = strip(o, t); for (let k = 0; k < n; k++) for (let z = 0; z < 3; z++) if (o[4 * (b + k) + z] >= 0) l.push(o[4 * (b + k) + z]); return l; };
const spot = ([mx, my]) => { const { cam } = view, tx = (mx - cam.x) / cam.z, ty = (my - cam.y) / cam.z, x = Math.floor(tx), y = Math.floor(ty), u = Math.max(0, Math.min(3, Math.floor((tx - x - 0.06) / 0.22))), v = Math.max(0, Math.min(3, Math.floor((ty - y - 0.06) / 0.22))); return { x, y, s: cam.z >= 14 ? v * 2 + (u >> 1) : null, tx }; };
function grab(q) {
  st.drag = null; if (!st.edit || st.area || st.run || st.live || !st.history.length) return; const unit = $('#unit').value, a = spot(q);
  if (unit === 'area') { const r = st.region; if (!r) { say('先に「範囲を選ぶ」で範囲を決めてください。', true); return; } if (a.y >= r[0] && a.y <= r[1] && a.x >= r[2] && a.x <= r[3]) st.drag = { unit, from: a, r: null, to: null }; return; }
  const h = under(...q); if (h?.i == null) return; const i = h.i; st.drag = { unit, i, from: a, own: () => unit === 'tile' && d.a.s[i] < 8 ? inTile(at(rowOf(cur()[i]), colOf(cur()[i]))) : shared(i) }; st.pick = i; st.net = null; st.path = null; tab('cell'); wires(); panel(); redraw();
}
function aim(q) {                         // where it would go, and what that would change
  const g = st.drag, a = spot(q), key = `${a.y},${a.x},${a.s}`; g.at = q; if (g.key === key) { redraw(); return; } g.key = key; g.to = a; const o = occupied(), p = cur();
  if (g.unit === 'area') { const dy = a.y - g.from.y, dx = a.x - g.from.x, r = st.region; g.r = shift(d, o, p, r, dy, dx); g.region = [r[0] + dy, r[1] + dy, r[2] + dx, r[3] + dx]; g.own = (r) => r.changes.map(([i]) => i).filter((i) => { const y = rowOf(cur()[i]), x = colOf(cur()[i]), b = g.home; return y >= b[0] && y <= b[1] && x >= b[2] && x <= b[3]; }); g.home = r; }
  else g.r = trade(d, o, p, g.i, d.a.s[g.i] >= 8 && d.a.kind[g.i] === DSP ? { ...a, s: a.tx - (3 * Math.floor((a.x - 2) / 3) + 2) < 1.5 ? 1 : 2 } : a, g.unit);
  g.v = g.r.ok ? delta(d, p, g.r.changes) : 0; redraw();
}
const box = (p, cnt, i) => cnt === 0 ? [colOf(p) + (p & 3 ? ((p & 3) === 2 ? 1.5 : 0) : 0), rowOf(p), p & 3 ? 1.5 : d.a.typ[i] === d.wide ? 6 : 3, 1] : cnt >= 8 ? [colOf(p), rowOf(p), cnt / 8, 1] : [colOf(p) + 0.06 + (p & 1) * 0.44, rowOf(p) + 0.06 + ((p & 7) >> 1) * 0.22, 0.43, 0.21];
function ghost(px) {
  const g = st.drag, z = view.cam.z, r = g.r, good = '#5fd6a5', bad = '#ff7b72', frame = ([x, y, w, h], c) => { const [a, b] = px([x, y]), W = Math.max(8, w * z), H = Math.max(8, h * z); ctx.strokeStyle = c; ctx.fillStyle = c + '40'; ctx.lineWidth = 2; ctx.fillRect(a, b, W, H); ctx.strokeRect(a, b, W, H); ctx.lineWidth = 1; };
  if (g.unit !== 'area' && d.a.s[g.i] >= 8) { ctx.lineWidth = 1; g.room ??= d.taken(cur(), [g.i]); for (const q of d.siteName.keys()) if (d.fits(g.i, q)) { const [x, y, w, h] = box(q, 0, g.i), [a, b] = px([x, y]); if (a > W || b > H || a + w * z < 0 || b + h * z < 0) continue; const o = !d.covers(g.i, q).some(([t, m]) => g.room.get(t) & m); ctx.fillStyle = o ? '#5fd6a533' : '#0000'; ctx.fillRect(a, b, w * z, h * z); ctx.strokeStyle = o ? '#5fd6a5' : '#5fd6a566'; ctx.strokeRect(a + 1, b + 1, w * z - 2, h * z - 2); } }
  if (g.unit === 'area') { const [a, b, c, e] = g.region; frame([c, a, e - c + 1, b - a + 1], r.ok ? good : bad); } else { if (r.ok) { frame(box(r.P, r.cnt, g.i), '#ffffff'); frame(box(r.Q, r.cnt, g.i), good); } else frame([g.to.x, g.to.y, 1, 1], bad); const [a, b] = px(view.mid(g.i, cur())); ctx.strokeStyle = r.ok ? good : bad; ctx.setLineDash([5, 4]); ctx.beginPath(); ctx.moveTo(a, b); ctx.lineTo(...g.at); ctx.stroke(); ctx.setLineDash([]); }
  const t = r.ok ? `配線 ${g.v > 0 ? '+' : g.v < 0 ? '−' : '±'}${num(Math.abs(g.v))}タイル${r.left ? `（${num(r.left)}タイルは残ります）` : ''}` : r.why; ctx.font = '600 12px "Yu Gothic UI", "Hiragino Sans", system-ui'; ctx.textBaseline = 'middle'; const w = ctx.measureText(t).width, x = Math.min(g.at[0] + 16, W - w - 20), y = Math.min(g.at[1] + 24, H - 20); ctx.fillStyle = '#f6f4ed'; ctx.fillRect(x - 7, y - 12, w + 14, 24); ctx.fillStyle = r.ok ? '#0b6b4f' : '#b42318'; ctx.fillText(t, x, y);
}
function pinned(px) { const l = pins(); if (!l.length || st.live) return; const z = view.cam.z, p = cur(); ctx.fillStyle = '#fff'; for (const i of l) { const [x, y] = px(view.mid(i, p)); if (x < 0 || y < 0 || x > W || y > H) continue; const r = Math.max(1.2, Math.min(4, z * 0.03)), e = z < 30 ? 0 : z * 0.08; ctx.beginPath(); ctx.arc(x + e, y - e * 0.8, r, 0, 7); ctx.fill(); } }
function acts(i) {
  if (d.a.kind[i] === FIXED) return null; const on = pins().includes(i), off = !!st.run || !!st.live, small = (t, f) => el('button', { className: 'small', type: 'button', textContent: t, disabled: off, onclick: f });
  const go = (r) => r.ok ? commit(r, { own: () => shared(i) }) : say(r.why, true), form = el('form', { onsubmit: (e) => { e.preventDefault(); const m = /^\s*R?(\d+)[\s,]*C?(\d+)(?:\[?(\d)\]?\[?([AB])\]?)?\s*$/i.exec(form.elements[0].value); if (!m) { say('「R63C92」か「R63C92[0][B]」の形で入れてください。', true); return; } go(trade(d, occupied(), cur(), i, { y: +m[1], x: +m[2], s: m[3] ? +m[3] * 2 + (m[4].toUpperCase() === 'B') : null }, $('#unit').value === 'tile' ? 'tile' : 'slot')); } }, el('input', { placeholder: `移動先 例: ${place(i)}`, disabled: off, ariaLabel: '移動先の場所' }), el('button', { className: 'small', textContent: '移動', disabled: off }));
  return el('div', { className: 'acts' }, small(on ? '固定を外す' : '固定する', () => { const g = shared(i); hand(); const h = st.history[st.shown], b = h.pins, p = new Set(b); for (const k of g) on ? p.delete(k) : p.add(k); st.undo = [...(st.undo ?? []), { fwd: [], rev: [], pins: [b, [...p]] }]; st.redo = []; put([], [...p]); }), small('つながる相手の近くへ', () => go(nearest(d, occupied(), cur(), i))), form);
}
$('#clear').onclick = () => {              // the parts out of the range, and nothing back in
  if (st.run || !st.region) return; const h = st.history[st.shown], rect = [Math.max(0, st.region[0]), Math.min(ROWS - 1, st.region[1]), Math.max(0, st.region[2]), Math.min(COLS - 1, st.region[3])], r = vacate(d, occupied(), cur(), rect, h.shut ?? []), n = r.changes.length;
  commit(r, { shut: [...(h.shut ?? []), rect] }); say(`${num(r.done)}タイルを空け、まわりの部品を順に外へずらしました（動いた部品 ${num(n)}個）${r.left ? `。組になっていて動かせない${num(r.left)}タイルは残っています` : ''}。続けて最適化すると、延びた配線が縮みます。`);
};
$('#ddrRoom').onclick = () => {            // the room that the controller needs: its range of tiles and its block RAMs (ddr.json, from a build of the controller alone)
  if (st.run || !st.ddr) return; const { area, rams } = st.ddr, h = st.history[st.shown]; let p = cur().slice(), n = 0, left = 0; const kept = [...(h.shut ?? []), ...rams], v = vacateSites(d, p, rams); p = apply(p, v.changes);
  for (const r of area) { d.reserve(kept, p); const q = vacate(d, d.occupancy(p), p, r, kept); p = apply(p, q.changes); kept.push(r); n += q.done; left += q.left; } occFor = null; const was = cur(), changes = []; for (let i = 0; i < d.N; i++) if (p[i] !== was[i]) changes.push([i, p[i]]);
  commit({ ok: true, changes }, { shut: kept }); say(`DDR3制御装置のために${num(n)}タイルとBSRAM ${num(rams.length)}か所を空けました（動いた部品 ${num(changes.length)}個）${left ? `。${num(left)}タイルは空きが足りず残っています` : ''}。押し出した分だけ遅くなっているので、このあと「大きく」「5分」で最適化してください。`, left > 0);
};
$('#clearOff').onclick = () => { if (!st.run) { commit({ ok: true, changes: [] }, { shut: [] }); say('空けた範囲を、また使えるようにしました。'); } };
$('#edit').onclick = () => { if (!st.run && st.history.length) editing(!st.edit); }; $('#undo').onclick = () => back(false); $('#redo').onclick = () => back(true);
$('#unit').onchange = () => { if ($('#unit').value === 'area' && !st.region) say('右の「範囲を選ぶ」で範囲を決めてから、その中をドラッグしてください。'); };
start().catch(fail);
globalThis.app = { st, get view() { return view; }, get d() { return d; }, show };
