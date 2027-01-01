// Moving by hand: what one move would change, and why it cannot be. Every move is a trade of places, so nothing is ever lost or on top of another.
import { ROWS, COLS, F_ALONE, F_DDR, F_LEFT, F_RIGHT, typeOf, at, rowOf, colOf } from './core.js';
const NO = (why) => ({ ok: false, why });

function shut(d, occ, b, cnt) {              // why these places cannot be used
  if (d.kept?.[b >> 3]) return '空けておくことにした範囲です'; const f = occ[4 * b + 3]; if (cnt >= 8) return typeOf(f) ? null : f & F_DDR ? 'DDR3の制御回路が使う場所です' : 'ここには置けません';
  for (let k = 0; k < cnt; k++) { const w = occ[4 * (b + k) + 3]; if (w & F_ALONE) continue; return w & F_DDR ? 'DDR3の制御回路が使う場所です' : [0, 1, 2].some((l) => occ[4 * (b + k) + l] >= 0) ? '桁上げの列やMUXなどの組が使う場所です' : 'ここには置けません'; } return null;
}
function zones(d, occ, P, Q) {            // clock, enable and reset are shared by slots 0-1, 2-3 and 4-7: would they still agree?
  const reg = (z) => occ[4 * (z === P ? Q : z === Q ? P : z) + 1];
  for (const p of [P, Q]) { const f = reg(p); if (f < 0) continue; const s = p & 7, a = s > 3 ? 4 : s & 6, n = s > 3 ? 4 : 2; for (let z = a; z < a + n; z++) { const g = reg((p & ~7) + z); if (g >= 0 && d.a.ctl[g] !== d.a.ctl[f]) return false; } } return true;
}
/** The whole tiles that go with the one at p: a carry chain or a wide multiplexer ties up to a dozen, side by side. [first place, places] */
export function strip(occ, p) { let P = p & ~7, n = 8; while (occ[4 * P + 3] & F_LEFT && P & 2047) P -= 8; while (occ[4 * (P + n - 8) + 3] & F_RIGHT && n < 1024) n += 8; return [P, n]; }
/** Whole tiles P..P+n to Q, what is there back to P; if the two overlap, what lies between goes to the other side. [from, to] of every tile, or why not. */
function plan(d, occ, P, Q, n) {
  if (P >> 11 !== (P + n - 8) >> 11 || Q >> 11 !== (Q + n - 8) >> 11 || Q < 0 || colOf(Q + n - 8) >= COLS) return { why: 'チップの外です' }; const m = [], over = Math.abs(P - Q) < n;
  const w = over ? Math.abs(P - Q) : n, B = over && Q > P ? P + n : Q, back = over && Q < P ? Q + n : P;                                   // the other side: w places from B, to back
  for (let k = 0; k < w; k += 8) { const why = shut(d, occ, B + k, 8); if (why) return { why }; } for (let k = 0; k < n; k += 8) { const why = shut(d, occ, P + k, 8); if (why) return { why }; }
  if (occ[4 * B + 3] & F_LEFT || occ[4 * (B + w - 8) + 3] & F_RIGHT || occ[4 * P + 3] & F_LEFT || occ[4 * (P + n - 8) + 3] & F_RIGHT) return { why: 'そこは別の桁上げ列の途中で、列が切れてしまいます' };
  for (let k = 0; k < n; k += 8) m.push([P + k, Q + k]); for (let k = 0; k < w; k += 8) m.push([B + k, back + k]);
  if (m.some(([a, b]) => typeOf(occ[4 * a + 3]) !== typeOf(occ[4 * b + 3]))) return { why: 'LUT RAMのタイルは、LUT RAMのタイルとだけ入れ替えられます' }; return { m };
}
function moved(occ, m, to, apply) {           // the cells of those tiles with their new places; apply: change occ too
  const old = apply ? m.map(([a]) => occ.slice(4 * a, 4 * a + 32)) : null; for (const [a, b] of m) for (let k = 0; k < 8; k++) for (let l = 0; l < 3; l++) { const i = occ[4 * (a + k) + l]; if (i >= 0) to.push([i, b + k]); }
  if (apply) m.forEach(([, b], k) => occ.set(old[k], 4 * b)); return to;
}
function swap(d, occ, P, Q, cnt) { const c = []; for (let k = 0; k < cnt; k++) for (let l = 0; l < 3; l++) { const a = occ[4 * (P + k) + l], b = occ[4 * (Q + k) + l]; if (a >= 0) c.push([a, Q + k]); if (b >= 0) c.push([b, P + k]); } return c; }

/** Trade cell i's places with those at row y, column x (slot s, or the best one if null). unit: 'slot' or 'tile'. */
export function trade(d, occ, pos, i, { y, x, s = null }, unit = 'slot') {
  const { a } = d, p = pos[i];
  if (a.s[i] >= 8) {
    if (!d.site.has(i)) return NO('入出力やPLLなど、場所が決まっている部品です'); if (d.tied.has(i)) return NO('縦につないだDSPなので動かせません');
    let to = null, some = false; for (const q of d.siteName.keys()) if (rowOf(q) === y && x >= colOf(q) && x <= colOf(q) + 2) { some = true; if (d.fits(i, q) && (to === null || (s !== null && (q & 7) === s))) to = q; }
    if (to === null) return NO(some ? 'この形の部品は、そこには置けません' : a.kind[i] === 4 ? 'BSRAMの行の上で離してください' : 'DSPの行の上で離してください'); if (to === p) return NO('同じ場所です');
    const hit = (m, j, q) => d.covers(j, q).some(([t, b]) => m.get(t) & b), o = [...d.site.keys()].find((k) => k !== i && pos[k] === to), free = d.taken(pos, o === undefined ? [i] : [i, o]);
    if (hit(free, i, to)) return NO(a.typ[i] === d.wide ? 'この乗算器は横に2つ分の場所を使います。右隣が空いていません' : 'そこは隣の大きな乗算器か、別の形の部品が使っています'); if (o === undefined) return { ok: true, changes: [[i, to]], P: p, Q: to, cnt: 0 };
    if (d.tied.has(o)) return NO('縦につないだDSPの場所です'); for (const [t, b] of d.covers(i, to)) free.set(t, free.get(t) | b); if (!d.fits(o, p) || hit(free, o, p)) return NO('入れ替える相手を元の場所に置けません'); return { ok: true, changes: [[i, to], [o, p]], P: p, Q: to, cnt: 0 };
  }
  if (y < 0 || x < 0 || y >= ROWS || x >= COLS) return NO('チップの外です');
  const all = unit === 'tile' || !(occ[4 * p + 3] & F_ALONE), [P, cnt] = all ? strip(occ, p) : [p, 1], own = shut(d, occ, P, cnt); if (own) return NO(own);
  if (all) { const Q = at(y, x) - ((p & ~7) - P); if (P === Q) return NO('同じ場所です'); const r = Q >> 11 === y && Q >= 0 ? plan(d, occ, P, Q, cnt) : { why: 'チップの外です' }; return r.why ? NO(r.why) : { ok: true, changes: moved(occ, r.m, []), P, Q, cnt }; }
  const go = (Q) => { if (P === Q) return NO('同じ場所です'); const w = shut(d, occ, Q, cnt); if (w) return NO(w); if (!zones(d, occ, P, Q)) return NO('同じ区画のFFとクロック・有効・リセットの信号が違います'); return { ok: true, changes: swap(d, occ, P, Q, cnt), P, Q, cnt }; };
  if (s !== null) return go(at(y, x, s));
  let best = NO('このタイルには置ける場所がありません'), least = Infinity;
  for (let k = 0; k < 8; k++) { const r = go(at(y, x, k)); if (!r.ok) continue; const v = delta(d, pos, r.changes) + (occ[4 * r.Q] >= 0 || occ[4 * r.Q + 1] >= 0 ? 0.5 : 0); if (v < least) { least = v; best = r; } } return best;
}

/** Move every tile of a range by dy rows and dx columns; what is there comes the other way. Tiles that cannot are left where they are. */
export function shift(d, occ, pos, [y0, y1, x0, x1], dy, dx) {
  if (!dy && !dx) return NO('同じ場所です'); const o = occ.slice(), to = new Map(); let left = 0, done = 0; const ys = [], xs = []; for (let y = y0; y <= y1; y++) ys.push(y); for (let x = x0; x <= x1; x++) xs.push(x); if (dy > 0) ys.reverse(); if (dx > 0) xs.reverse();
  const full = (b) => { for (let k = 0; k < 8; k++) for (let l = 0; l < 3; l++) if (o[4 * (b + k) + l] >= 0) return true; return false; };
  const gone = new Set();
  for (const y of ys) for (const x of xs) {
    const T = at(y, x); if (gone.has(T)) continue; const [S, n] = strip(o, T); if (n > 8) {                    // tied tiles: all of them or none
      for (let k = 0; k < n; k += 8) gone.add(S + k); const r = colOf(S) < x0 || colOf(S) + n / 8 - 1 > x1 || y + dy < 0 || y + dy >= ROWS || colOf(S) + dx < 0 ? { why: 1 } : plan(d, o, S, S + 2048 * dy + 8 * dx, n);
      if (r.why) left += n / 8; else { for (const [i, q] of moved(o, r.m, [], true)) to.set(i, q); done += n / 8; } continue;
    }
    const P = T, v = y + dy, u = x + dx, has = full(P); if (v < 0 || u < 0 || v >= ROWS || u >= COLS) { left += has; continue; } const Q = at(v, u); if (!has && !full(Q)) continue;
    const r = plan(d, o, P, Q, 8); if (r.why) { left += has; continue; }
    for (const [i, q] of moved(o, r.m, [], true)) to.set(i, q); done++;
  }
  const changes = [...to].filter(([i, q]) => pos[i] !== q); return changes.length ? { ok: true, changes, left, done } : NO('この向きに動かせるタイルがありません');
}

/** The same for block RAMs, by the names of their sites: each goes to the free one near by that costs the least wire. */
export function vacateSites(d, pos, names) {
  const p = pos.slice(), shut = new Set(names.map((w) => d.siteOf(w))), room = d.taken(pos), all = [...d.siteName.keys()].filter((q) => !shut.has(q) && !d.shutSite?.has(q)), changes = []; let left = 0;
  for (const i of d.site.keys()) {
    const P = p[i]; if (!shut.has(P)) continue; let best = null, least = Infinity;
    for (const q of all) if (d.fits(i, q) && !d.covers(i, q).some(([t, b]) => room.get(t) & b)) { const v = delta(d, p, [[i, q]]) + 0.2 * (Math.abs(rowOf(q) - rowOf(P)) + Math.abs(colOf(q) - colOf(P))); if (v < least) { least = v; best = q; } }
    if (best === null || d.tied.has(i)) { left++; continue; } for (const [t, b] of d.covers(i, best)) room.set(t, room.get(t) | b); p[i] = best; changes.push([i, best]);
  }
  return { ok: true, changes, left };
}

/** Take everything that can move out of a range, with as little upheaval as can be. The ranges in kept stay empty too. */
export function vacate(d, occ, pos, rect, kept = [], push = true) {
  const o = occ.slice(), p = pos.slice(), all = [...kept.filter((r) => typeof r !== 'string'), rect], inside = (y, x) => all.some((r) => y >= r[0] && y <= r[1] && x >= r[2] && x <= r[3]), empty = (b, n) => { for (let k = 0; k < n; k++) for (let l = 0; l < 3; l++) if (o[4 * (b + k) + l] >= 0) return false; return true; };
  const tiles = [], slots = [], outside = (f) => { for (let y = 0; y < ROWS; y++) for (let x = 0; x < COLS; x++) if (!inside(y, x)) f(at(y, x)); }; outside((b) => { if (o[4 * b + 3] >> 4 === 1 && empty(b, 8)) tiles.push(b); });     // (>> 4 === 1: an ordinary tile that is not tied to its neighbour)
  const go = (P, list, cnt) => {          // the least wire among the nearest that fit
    const y = rowOf(P), x = colOf(P), near = []; list.forEach((q, k) => { const l = Math.abs(rowOf(q) - y) + Math.abs(colOf(q) - x); if (near.length < 14 || l < near[near.length - 1][0]) { if (cnt === 1 && !zones(d, o, P, q)) return; near.push([l, q, k]); near.sort((a, b) => a[0] - b[0]); if (near.length > 14) near.pop(); } });
    let best = null, least = Infinity; for (const [, q, k] of near) { const c = swap(d, o, P, q, cnt), v = delta(d, p, c); if (v < least) { least = v; best = { q, k, c }; } } if (!best) return false;
    for (const [i, q] of best.c) p[i] = q; for (let k = 0; k < cnt; k++) for (let l = 0; l < 4; l++) { if (l === 3 && cnt === 1) continue; const a = 4 * (P + k) + l, b = 4 * (best.q + k) + l, t = o[a]; o[a] = o[b]; o[b] = t; } list[best.k] = list[list.length - 1]; list.pop(); return true;
  };
  // A tile goes out by a row of short steps: it takes the place of the first one outside, that one the next one's, and so on up to an empty tile.
  const chain = (P) => {
    const y = rowOf(P), x = colOf(P); let e = -1, far = Infinity; tiles.forEach((q, k) => { const l = Math.abs(rowOf(q) - y) + Math.abs(colOf(q) - x); if (l < far) { far = l; e = k; } }); if (e < 0) return false;
    const E = tiles[e], ey = rowOf(E), ex = colOf(E), way = [P], see = (v, u) => { const b = at(v, u); if (b !== P && b !== E && !inside(v, u) && o[4 * b + 3] >> 4 === 1) way.push(b); }, row = Math.random() < 0.5; let v = y, u = x;
    const across = () => { while (u !== ex) { u += Math.sign(ex - u); see(v, u); } }, along = () => { while (v !== ey) { v += Math.sign(ey - v); see(v, u); } }; if (row) { along(); across(); } else { across(); along(); } way.push(E);
    for (let k = way.length - 1; k > 0; k--) { const A = way[k - 1], B = way[k]; for (const [i, q] of swap(d, o, A, B, 8)) p[i] = q; for (let t = 0; t < 32; t++) { const w = o[4 * A + t]; o[4 * A + t] = o[4 * B + t]; o[4 * B + t] = w; } }
    tiles[e] = tiles[tiles.length - 1]; tiles.pop(); return true;
  };
  let left = 0, done = 0; const [y0, y1, x0, x1] = rect, each = (f) => { for (let y = y0; y <= y1; y++) for (let x = x0; x <= x1; x++) { const b = at(y, x); if (!empty(b, 8)) f(b); } };
  each((b) => {                           // tied tiles first: to the nearest empty stretch outside that is long enough
    const [S, n] = strip(o, b); if (n === 8) return; const free = new Set(tiles); let best = null, far = Infinity;
    for (const q of tiles) { const l = Math.abs(rowOf(q) - rowOf(S)) + Math.abs(colOf(q) - colOf(S)); if (l >= far) continue; let ok = true; for (let k = 8; k < n && ok; k += 8) ok = free.has(q + k); if (ok && !plan(d, o, S, q, n).why) { far = l; best = q; } }
    if (best === null) return; for (const [i, q] of moved(o, plan(d, o, S, best, n).m, [], true)) p[i] = q; done += n / 8; for (let k = 0; k < n; k += 8) tiles.splice(tiles.indexOf(best + k), 1);
  });
  each((b) => { if (o[4 * b + 3] >> 4 === 1 && tiles.length && (push ? chain(b) : go(b, tiles, 8))) done++; });       // whole tiles first
  outside((b) => { for (let s = 0; s < 8; s++) if (o[4 * (b + s) + 3] & F_ALONE && empty(b + s, 1)) slots.push(b + s); });   // then the rest, one place at a time, into what is empty now
  each((b) => { for (let s = 0; s < 8; s++) if (!empty(b + s, 1) && o[4 * (b + s) + 3] & F_ALONE) go(b + s, slots, 1); if (empty(b, 8)) done++; else left++; });
  const changes = []; for (let i = 0; i < d.N; i++) if (p[i] !== pos[i]) changes.push([i, p[i]]); return { ok: true, changes, left, done };
}

export function delta(d, pos, changes) {  // half the box around every net concerned: after, less before
  const { np0, npin } = d.a, to = new Map(changes), nets = new Set(); for (const [i] of changes) for (let e = d.cn0[i]; e < d.cn0[i + 1]; e++) nets.add(d.cn[e]); let sum = 0;
  for (const n of nets) for (const k of [0, 1]) { let y0 = 999, y1 = 0, x0 = 999, x1 = 0; for (let e = np0[n]; e < np0[n + 1]; e++) { const i = npin[e], p = k && to.has(i) ? to.get(i) : pos[i], y = p >> 11, x = p >> 3 & 255; if (y < y0) y0 = y; if (y > y1) y1 = y; if (x < x0) x0 = x; if (x > x1) x1 = x; } sum += (k ? 1 : -1) * d.q[n] * (y1 - y0 + x1 - x0); }
  return sum;
}

export function nearest(d, occ, pos, i, reach = 7) {   // the place with the least wiring around the middle of what the cell is wired to
  const { np0, npin } = d.a, ys = [], xs = []; for (let e = d.cn0[i]; e < d.cn0[i + 1]; e++) { const n = d.cn[e]; for (let k = np0[n]; k < np0[n + 1]; k++) if (npin[k] !== i) { ys.push(rowOf(pos[npin[k]])); xs.push(colOf(pos[npin[k]])); } }
  if (!ys.length) return NO('つながる相手がありません'); const mid = (v) => v.sort((a, b) => a - b)[v.length >> 1], my = mid(ys), mx = mid(xs); let best = NO('今の場所より配線が短くなる所は、近くにありません'), least = -0.5;
  const see = (y, x) => { const r = trade(d, occ, pos, i, { y, x }); if (!r.ok) return; const v = delta(d, pos, r.changes); if (v < least) { least = v; best = r; } };
  if (d.site.has(i)) { for (const q of d.siteName.keys()) if (d.fits(i, q)) see(rowOf(q), colOf(q)); return best; }
  for (const [cy, cx] of [[my, mx], [rowOf(pos[i]), colOf(pos[i])]]) for (let y = Math.max(0, cy - reach); y <= Math.min(ROWS - 1, cy + reach); y++) for (let x = Math.max(0, cx - reach); x <= Math.min(COLS - 1, cx + reach); x++) see(y, x);
  return best;
}
export const apply = (pos, changes) => { const n = pos.slice(); for (const [i, q] of changes) n[i] = q; return n; };
