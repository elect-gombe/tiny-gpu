// Pushing aside. The cells of a late path go where the path wants them, together with what hangs on them (block RAMs, carry chains and all), and they go there
// although others are there already: for a while two cells may have one place, and registers with other clocks or enables one zone. Then the conflicts are
// resolved the way a router resolves crowded wires: everyone in a conflict looks for the place that is best for it, a place costs more the more want it, and
// more still the longer it has been fought over, until those who can go elsewhere easily have gone. A result with a conflict left, or one that does not pay, is taken back.
import { ROWS, COLS, DSP, F_ALONE, F_LEFT, F_RIGHT, typeOf, at, rowOf, colOf } from './core.js';
const NEAR = 8;                         // tiles that the swaps on the card mend afterwards: a pushed cell's timing is not blamed for them
const SIZES = [1, 6, 30, 120, 400, 900, 1800];
const ring = (() => { const l = []; for (let y = -20; y <= 20; y++) for (let x = -20; x <= 20; x++) l.push([y, x, Math.abs(y) + Math.abs(x)]); return l.sort((a, b) => a[2] - b[2]).filter((e) => e[2] <= 20); })();
const zoneOf = (p) => (p >> 3) * 4 + Math.min((p & 7) >> 1, 2);

export class Pusher {
  constructor(d) {
    this.d = d; this.net = new Int32Array(d.M); this.arc = new Int32Array(d.C); this.in = new Int32Array(d.N); this.n = 0; this.s = 0; this.failed = new Map(); this.luck = new Map(); this.deg = new Map(); this.hist = new Float32Array(ROWS * 2048);
    this.who = new Array(ROWS * 2048); this.whoFor = new Int32Array(ROWS * 2048); this.zones = new Array(ROWS * 1024); this.zoneFor = new Int32Array(ROWS * 1024); this.g = 0;
    this.sites = [...d.siteName.keys()]; this.tied = new Set(d.head.tied);
  }
  may(i) { const { d, o } = this, p = this.pos[i], [ya, yb, xa, xb] = o.region ?? [0, 110, 0, 255], y = rowOf(p), x = colOf(p); return !o.pinned.has(i) && (o.parts >> d.a.part[i] & 1) === 1 && y >= ya && y <= yb && x >= xa && x <= xb; }
  inside(y, x) { const [ya, yb, xa, xb] = this.o.region ?? [0, 110, 0, 255]; return y >= ya && y <= yb && x >= xa && x <= xb && y >= 0 && y < ROWS && x >= 0 && x < COLS; }
  to(i, p) { this.was.has(i) || this.was.set(i, this.pos[i]); this.pos[i] = p; }
  flags(p) { return this.tile.get(p >> 3)?.[p & 7] ?? this.occ[4 * p + 3]; }

  // ---- who is where while places are shared: a unit is what has one slot, a LUT, a register or both
  at(p) {
    if (this.whoFor[p] === this.g) return this.who[p]; const l = []; if (!this.tile.has(p >> 3) && this.occ[4 * p + 3] & F_ALONE) { const c = [0, 1, 2].map((k) => this.occ[4 * p + k]).filter((i) => i >= 0); if (c.length) l.push(this.unit(c, p)); } this.whoFor[p] = this.g; this.who[p] = l; return l;
  }
  unit(cells, p) { const f = cells.find((i) => this.d.a.kind[i] === 1); return { cells, p, ctl: f === undefined ? -1 : this.d.a.ctl[f], fixed: !cells.every((i) => this.may(i)) }; }
  zone(p) { const k = zoneOf(p); if (this.zoneFor[k] === this.g) return this.zones[k]; const m = new Map(); this.zoneFor[k] = this.g; this.zones[k] = m; const s = p & 7, a = (p & ~7) + (s > 3 ? 4 : s & 6), n = s > 3 ? 4 : 2; for (let z = a; z < a + n; z++) { for (const u of this.at(z)) if (u.ctl >= 0) m.set(u.ctl, (m.get(u.ctl) ?? 0) + 1); const f = this.solid(z); if (f >= 0) m.set(f, (m.get(f) ?? 0) + 1); } return m; }
  solid(p) { if (this.tile.has(p >> 3)) return this.set.get(p) ?? -1; const f = this.occ[4 * p + 1]; return f >= 0 && !(this.occ[4 * p + 3] & F_ALONE) ? this.d.a.ctl[f] : -1; }   // the control signals of a register that goes with its tile
  take(u) { const l = this.at(u.p); this.zone(u.p); l.splice(l.indexOf(u), 1); if (u.ctl >= 0) { const m = this.zone(u.p), n = m.get(u.ctl) - 1; n ? m.set(u.ctl, n) : m.delete(u.ctl); } this.touch(u.p); }
  put(u, p) { this.at(p); this.zone(p); u.p = p; this.at(p).push(u); if (u.ctl >= 0) { const m = this.zone(p); m.set(u.ctl, (m.get(u.ctl) ?? 0) + 1); } for (const i of u.cells) this.to(i, p); this.touch(p); }
  touch(p) { this.hot.add(p >> 3); }
  ties(me) {                               // what holds these cells: the boxes of their nets without them [rows, columns, factor], and the late paths [row, column, pull, how far is all right]
    const { d, pos, o, w } = this, { np0, npin, ca, cb } = d.a, B = [], A = [], c = ++this.s;
    for (const i of me) {
      for (let e = d.cn0[i]; e < d.cn0[i + 1]; e++) { const n = d.cn[e]; if (this.net[n] === c) continue; this.net[n] = c; let y0 = 999, y1 = -1, x0 = 999, x1 = -1; for (let q = np0[n]; q < np0[n + 1]; q++) { const j = npin[q]; if (me.includes(j)) continue; const p = pos[j], y = p >> 11, x = p >> 3 & 255; if (y < y0) y0 = y; if (y > y1) y1 = y; if (x < x0) x0 = x; if (x > x1) x1 = x; } if (y1 >= 0) B.push(y0, y1, x0, x1, d.q[n]); }
      for (let e = d.cc0[i]; e < d.cc0[i + 1]; e++) { const j = d.cc[e], k = ca[j] === i ? cb[j] : ca[j]; if (me.includes(k) || (!w[j] && o.far[j] === 255)) continue; const p = pos[k]; A.push(p >> 11, p >> 3 & 255, d.least[j] && w[j] <= d.least[j] ? 0 : o.kt * w[j] * d.slope[j] * 0.053, o.far[j] + 4); }
    }
    return [B, A];
  }
  price(B, A, Y, X, least) {               // what that place would cost (no more is counted once it is above least)
    let s = 0; for (let k = 0; k < B.length; k += 5) s += B[k + 4] * (Math.max(0, B[k] - Y, Y - B[k + 1]) + Math.max(0, B[k + 2] - X, X - B[k + 3]));
    for (let k = 0; k < A.length && s < least; k += 4) { const f = Math.abs(A[k] - Y) + Math.abs(A[k + 1] - X); s += A[k + 2] * f + (f > A[k + 3] ? this.o.kh * (f - A[k + 3]) : 0); } return s;
  }
  best(u, reach, pres) {                   // the place where this unit costs least, others and all
    const { hist } = this, [B, A] = this.ties(u.cells);
    const y = rowOf(u.p), x = colOf(u.p), left = this.left0, more = left.length ? 24 : 0; let least = Infinity, to = -1;
    for (let g = -more; g < ring.length; g++) {   // first some of the places that the pushed ones have left, however far, then what is near
      let Y, X; if (g < 0) { const p = left[Math.random() * left.length | 0]; if (this.at(p).length) continue; Y = rowOf(p); X = colOf(p); } else { const [v, z, l] = ring[g]; if (l > reach) break; Y = y + v; X = x + z; }
      if (!this.inside(Y, X)) continue; const t = at(Y, X), s = this.price(B, A, Y, X, least);
      if (s >= least) continue;
      for (let q = 0; q < 8; q++) {
        const p = t + q; if (!(this.flags(p) & F_ALONE)) continue; const l = this.at(p); let n = l.length; if (n && l.some((e) => e.fixed)) continue;
        if (u.ctl >= 0) { const m = this.zone(p); for (const [k, v] of m) if (k !== u.ctl) n += v; } const r = s + n * pres * (1 + hist[p]) + (n ? 0 : 0.01 * q); if (r < least) { least = r; to = p; }
      }
    }
    return to;
  }
  fights() {                               // everyone who shares a place, or a zone with other control signals
    const l = new Set(); for (const t of this.hot) { let any = false; for (let s = 0; s < 8; s++) { const p = t * 8 + s, a = this.at(p); if (a.length > 1) { any = true; for (const u of a) if (!u.fixed) l.add(u); this.hist[p] += 0.4; this.marked.push(p); } if (a.length && !(this.flags(p) & F_ALONE)) { any = true; for (const u of a) l.add(u); } if (s === 0 || s === 2 || s === 4) { const m = this.zone(p); if (m.size > 1) { any = true; for (let z = p, e = p + (s === 4 ? 4 : 2); z < e; z++) for (const u of this.at(z)) if (u.ctl >= 0 && !u.fixed) l.add(u); } } } if (!any) this.hot.delete(t); } return [...l];
  }
  resolve(stop) {
    let pres = 6, reach = 6, last = Infinity, slow = 0; this.turns = 0;
    for (let k = 0; k < 90; k++) {
      const l = this.fights(); this.left = l.length; if (!l.length) return true; if (performance.now() > stop) return false; if (l.length >= last * 0.97) { if (++slow > (l.length < 60 ? 45 : 14)) return false; } else slow = 0; last = Math.min(last, l.length); this.turns++;
      for (let i = l.length - 1; i > 0; i--) { const j = Math.random() * (i + 1) | 0; [l[i], l[j]] = [l[j], l[i]]; }
      for (const u of l) { this.take(u); const p = this.best(u, reach, pres); this.put(u, p < 0 ? u.p : p); } pres *= l.length < 60 ? 1.6 : 1.3; if (k % 3 === 2 && reach < 20) reach++;
    }
    return false;
  }

  strip(S, n, y, x) {                      // tied tiles, or one that moves whole: over whoever is there, but not over another of its kind
    const flag = (p) => this.flags(p); for (let k = 0; k < n; k += 8) if (typeOf(flag(S + k)) !== 1) return false;
    for (const [v, u, l] of ring) {
      if (l > 16) return false; if (!this.inside(y + v, x + u) || !this.inside(y + v, x + u + n / 8 - 1)) continue; const Q = at(y + v, x + u); if (Q === S) return true; if (Math.abs(Q - S) < n) continue; let ok = true;
      for (let k = 0; k < n && ok; k++) ok = (flag(Q + k) & (F_ALONE | F_LEFT | F_RIGHT)) === F_ALONE && typeOf(flag(Q + k)) === 1 && !this.at(Q + k).some((e) => e.fixed); if (!ok) continue;
      const own = [], a = [], b = [], ride = []; for (let k = 0; k < n; k++) {
        const f = flag(S + k); a.push(f); b.push(flag(Q + k)); if (f & F_ALONE) { for (const u of [...this.at(S + k)]) { this.take(u); ride.push([u, Q + k]); } } else { this.at(S + k); for (let l = 0; l < 3; l++) { const i = this.occ[4 * (S + k) + l]; if (i >= 0) own.push([i, Q + k]); } } this.at(Q + k);
      }
      for (let k = 0; k < n; k += 8) { this.tile.set(Q + k >> 3, a.slice(k, k + 8)); this.tile.set(S + k >> 3, b.slice(k, k + 8)); this.touch(Q + k); }
      for (const [i, p] of own) { this.to(i, p); if (this.d.a.kind[i] === 1) this.set.set(p, this.d.a.ctl[i]); }
      for (let k = 0; k < n; k++) { this.zoneFor[zoneOf(S + k)] = 0; this.zoneFor[zoneOf(Q + k)] = 0; } for (const [u, p] of ride) this.put(u, p); return true;
    }
    return false;
  }

  // Block RAMs and multipliers, the same way: each goes to the site next to where it should be, whoever is there; then those who share one bid for the sites, all of
  // the chip's, until every site has one again. [[cell, row, column]]; true if it came out even, else they are all back where they were.
  blocks(list, stop) {
    const { d, pos } = this, own = new Map(), hist = new Map(), before = new Map(), far = (p, y, x) => Math.abs(rowOf(p) - y) + Math.abs(colOf(p) - x), keys = (i, p) => d.covers(i, p).flatMap(([t, m]) => { const l = []; for (let b = 0; m >> b; b++) if (m >> b & 1) l.push(t * 8 + b); return l; });   // (a site's halves, and what two halves with different control wires would both need)
    const put = (i, p, on) => { for (const k of keys(i, p)) { let s = own.get(k); if (!s) own.set(k, s = new Set()); on ? s.add(i) : s.delete(i); } }, go = (i, p) => { if (!before.has(i)) before.set(i, pos[i]); put(i, pos[i], false); pos[i] = p; put(i, p, true); };
    for (const i of d.site.keys()) put(i, pos[i], true); const can = (i) => this.sites.filter((p) => d.fits(i, p) && this.inside(rowOf(p), colOf(p))), free = (i) => this.may(i) && !this.tied.has(i);
    for (const [i, y, x] of list) if (free(i)) { let to = pos[i], l = Infinity; for (const p of can(i)) { const f = far(p, y, x); if (f < l) { l = f; to = p; } } if (to !== pos[i]) go(i, to); }
    let pres = 20, even = false; for (let t = 0; t < 80 && performance.now() < stop; t++) {
      const l = new Set(); for (const [k, s] of own) if (s.size > 1) { hist.set(k, (hist.get(k) ?? 0) + 0.5); for (const i of s) if (free(i)) l.add(i); } if (!l.size) { even = ![...own.values()].some((s) => s.size > 1); break; }
      for (const i of [...l].sort(() => Math.random() - 0.5)) {
        const [B, A] = this.ties([i]), old = pos[i]; put(i, old, false); let least = Infinity, to = old;
        for (const p of can(i)) { let n = 0, stuck = false; for (const k of keys(i, p)) { const s = own.get(k); if (s) for (const j of s) { n += 1 + (hist.get(k) ?? 0); if (!free(j)) stuck = true; } } if (stuck) continue; const c = this.price(B, A, rowOf(p), colOf(p), least) + n * pres; if (c < least) { least = c; to = p; } }
        put(i, old, true); if (to !== old) go(i, to);
      } pres *= 1.35;
    }
    if (!even) { for (const [i, p] of before) pos[i] = p; return false; } for (const [i, p] of before) if (pos[i] !== p) { const q = pos[i]; pos[i] = p; this.to(i, q); } return true;
  }

  cost(cells, near = NEAR) {               // wiring, crowding and the pull of the late paths, of everything that these cells touch
    const { d, pos, o, w } = this, { np0, npin, ca, cb } = d.a, S = o.price, c = ++this.s; let sum = 0, t = 0, h = 0;
    for (const i of cells) {
      for (let e = d.cn0[i]; e < d.cn0[i + 1]; e++) {
        const n = d.cn[e]; if (this.net[n] === c) continue; this.net[n] = c; let y0 = 999, y1 = 0, x0 = 999, x1 = 0; for (let q = np0[n]; q < np0[n + 1]; q++) { const p = pos[npin[q]], y = p >> 11, x = p >> 3 & 255; if (y < y0) y0 = y; if (y > y1) y1 = y; if (x < x0) x0 = x; if (x > x1) x1 = x; }
        const l = y1 - y0 + x1 - x0; if (l) sum += d.q[n] * (l + o.kc * (l + 1) * Math.max(0, S[(y1 + 1) * 257 + x1 + 1] - S[y0 * 257 + x1 + 1] - S[(y1 + 1) * 257 + x0] + S[y0 * 257 + x0]) / ((y1 - y0 + 1) * (x1 - x0 + 1)));
      }
      for (let e = d.cc0[i]; e < d.cc0[i + 1]; e++) { const j = d.cc[e]; if (this.arc[j] === c || (!w[j] && o.far[j] === 255)) continue; this.arc[j] = c; const held = d.least[j] && w[j] <= d.least[j];   // (a load of a net with very many: only what makes its own path late counts)
        const p = pos[ca[j]], r = pos[cb[j]], l = Math.abs((p >> 11) - (r >> 11)) + Math.abs((p >> 3 & 255) - (r >> 3 & 255)); if (!held) t += w[j] * d.slope[j] * 0.053 * Math.max(near, l); h += Math.max(0, l - Math.max(near, o.far[j] + near)); }
    }
    return sum + o.kt * t + o.kh * h;
  }
  // The seed and what it pulls along. Nets are drawn by chance, those near by and strongly tied to what is there already far more often, and a net that is drawn
  // brings all of its cells: no wire of it is left stretched. Another draw gives another group, and only what pays is kept.
  group(seed, size) {
    const { d, pos, w } = this, { np0, npin, ca, cb, kind } = d.a, c = ++this.n, list = [], gain = new Map(), nets = new Set(), y0 = rowOf(pos[seed[0]]), x0 = colOf(pos[seed[0]]), ok = (j) => this.may(j) && kind[j] !== 7 && !this.tied.has(j), wide = Math.max(30, Math.min(90, 2.5 * Math.sqrt(size))), far = (j) => Math.abs(rowOf(pos[j]) - y0) + Math.abs(colOf(pos[j]) - x0);
    const deg = (i) => { let v = this.deg.get(i); if (v) return v; v = 0; for (let e = d.cn0[i]; e < d.cn0[i + 1]; e++) { const n = d.cn[e]; if (np0[n + 1] - np0[n] <= 40) v++; } this.deg.set(i, v = v || 1); return v; };
    const add = (i) => {
      this.in[i] = c; list.push(i); gain.delete(i);
      for (let e = d.cn0[i]; e < d.cn0[i + 1]; e++) { const n = d.cn[e], k = np0[n + 1] - np0[n]; if (k > 40) continue; nets.add(n); for (let q = np0[n]; q < np0[n + 1]; q++) { const j = npin[q]; if (this.in[j] !== c) gain.set(j, (gain.get(j) ?? 0) + 1 / (k - 1)); } }
      for (let e = d.cc0[i]; e < d.cc0[i + 1]; e++) { const j = d.cc[e], k = ca[j] === i ? cb[j] : ca[j]; if (this.in[k] !== c && w[j] && !(d.least[j] && w[j] <= d.least[j]) && gain.has(k)) gain.set(k, gain.get(k) + Math.min(1, w[j] / 4) * deg(k) / 2); }   // a late path holds together
    };
    for (const i of seed) if (this.in[i] !== c) add(i);
    while (list.length < size) {
      const l = []; for (const n of nets) {
        let g = 0, m = 0, r = 0, no = false; for (let q = np0[n]; q < np0[n + 1]; q++) { const j = npin[q]; if (this.in[j] === c) continue; if (!ok(j)) { no = true; continue; } const f = far(j); if (f > wide) { no = true; continue; } m++; r += f; g += (gain.get(j) ?? 0) / deg(j); }
        if (!m) { nets.delete(n); continue; } const v = Math.min(1, g / m) * Math.exp(-1.5 * r / m / wide) * (no ? 0.3 : 1); if (v > 0.01) l.push([Math.log(Math.random()) / (v * v), n]);   // (drawn without putting back, by v squared)
      }
      if (!l.length) break; l.sort((a, b) => b[0] - a[0]); const most = Math.max(1, list.length >> 3); let got = 0;
      for (const [, n] of l) { for (let q = np0[n]; q < np0[n + 1]; q++) { const j = npin[q]; if (this.in[j] !== c && ok(j) && far(j) <= wide) { add(j); got++; } } nets.delete(n); if (got >= most || list.length >= size) break; }
    }
    return list;
  }
  // Where would these cells be if only their wires and late paths counted, with all others held where they are? Everyone pulls at once, as springs do, so a flock
  // that was left behind on the wrong side comes over as a whole; one by one its own fellows would hold each of them back. Gives [[cell], rows, columns] for each.
  gather(list, rounds = 7) {
    const { d, pos, o, w } = this, { np0, npin, ca, cb } = d.a, m = list.length, ix = new Map(list.map((i, k) => [i, k])), A = [], B = [], C = [], K = [], L = [], done = new Set(), arcs = new Set();
    const add = (i, j, c, kind, far) => { const a = ix.get(i), b = ix.get(j); if (a === undefined) { if (b !== undefined) add(j, i, c, kind, far); return; } A.push(a); B.push(b === undefined ? -1 - j : b); C.push(c); K.push(kind); L.push(far); };
    for (const i of list) {
      for (let e = d.cn0[i]; e < d.cn0[i + 1]; e++) { const n = d.cn[e], q0 = np0[n], q1 = np0[n + 1], k = q1 - q0; if (k > 40 || done.has(n)) continue; done.add(n); const c = d.q[n] / (k - 1); for (let q = q0; q < q1; q++) for (let v = q + 1; v < q1; v++) if (npin[q] !== npin[v]) add(npin[q], npin[v], c, 0, 0); }
      for (let e = d.cc0[i]; e < d.cc0[i + 1]; e++) { const j = d.cc[e]; if (arcs.has(j) || ca[j] === cb[j] || (!w[j] && o.far[j] === 255) || (d.least[j] && w[j] <= d.least[j])) continue; arcs.add(j); if (w[j]) add(ca[j], cb[j], o.kt * w[j] * d.slope[j] * 0.053, 1, NEAR); if (o.far[j] < 255) add(ca[j], cb[j], o.kh, 1, o.far[j] + NEAR); }
    }
    const E = A.length, Y = Float64Array.from(list, (i) => rowOf(pos[i])), X = Float64Array.from(list, (i) => colOf(pos[i])), W = new Float64Array(E), D = new Float64Array(m), fy = (b) => rowOf(pos[-1 - b]), fx = (b) => colOf(pos[-1 - b]);
    const solve = (V, f) => {              // conjugate gradients
      const R = new Float64Array(m), Z = new Float64Array(m), Q = new Float64Array(m), H = new Float64Array(m), mul = (v, out) => { for (let k = 0; k < m; k++) out[k] = D[k] * v[k]; for (let e = 0; e < E; e++) if (B[e] >= 0) { out[A[e]] -= W[e] * v[B[e]]; out[B[e]] -= W[e] * v[A[e]]; } };
      mul(V, H); for (let k = 0; k < m; k++) R[k] = -H[k]; for (let e = 0; e < E; e++) if (B[e] < 0) R[A[e]] += W[e] * f(B[e]); for (let k = 0; k < m; k++) R[k] += 1e-3 * V[k];
      let rz = 0; for (let k = 0; k < m; k++) { Z[k] = R[k] / D[k]; Q[k] = Z[k]; rz += R[k] * Z[k]; }
      for (let t = 0; t < 80 && rz > 1e-3; t++) { mul(Q, H); let qh = 0; for (let k = 0; k < m; k++) qh += Q[k] * H[k]; const a = rz / qh; let z2 = 0; for (let k = 0; k < m; k++) { V[k] += a * Q[k]; R[k] -= a * H[k]; Z[k] = R[k] / D[k]; z2 += R[k] * Z[k]; } const b = z2 / rz; rz = z2; for (let k = 0; k < m; k++) Q[k] = Z[k] + b * Q[k]; }
    };
    for (let t = 0; t < rounds; t++) {     // first all as springs, then each by its length: that makes the sum of lengths least
      D.fill(1e-3); for (let e = 0; e < E; e++) { const a = A[e], b = B[e], l = Math.abs(Y[a] - (b < 0 ? fy(b) : Y[b])) + Math.abs(X[a] - (b < 0 ? fx(b) : X[b])); W[e] = (t === 0 && K[e] === 0 ? C[e] / 20 : K[e] && l <= L[e] ? 0.02 * C[e] / Math.max(1, L[e]) : C[e] / Math.max(2, l)); D[a] += W[e]; if (b >= 0) D[b] += W[e]; }
      solve(Y, fy); solve(X, fx);
    }
    return list.map((i, k) => [[i], Math.round(Math.max(1, Math.min(109, Y[k])) - rowOf(pos[i])), Math.round(Math.max(1, Math.min(181, X[k])) - colOf(pos[i]))]);
  }
  aim(list) {                              // where its wires to the outside want it: the weighted middle, and where it is now
    const { d, pos, o, w } = this, { np0, npin, ca, cb } = d.a, c = this.n, Y = new Float64Array(256), X = new Float64Array(256), ys = [], xs = []; let all = 0; const put = (p, v) => { Y[rowOf(p)] += v; X[colOf(p)] += v; all += v; };
    for (const i of list) {
      ys.push(rowOf(pos[i])); xs.push(colOf(pos[i])); for (let e = d.cn0[i]; e < d.cn0[i + 1]; e++) { const n = d.cn[e], k = np0[n + 1] - np0[n]; for (let q = np0[n]; q < np0[n + 1]; q++) if (this.in[npin[q]] !== c) put(pos[npin[q]], d.q[n] / (k - 1)); }
      for (let e = d.cc0[i]; e < d.cc0[i + 1]; e++) { const j = d.cc[e]; if (!w[j] || (d.least[j] && w[j] <= d.least[j])) continue; const k = ca[j] === i ? cb[j] : ca[j]; if (this.in[k] !== c) put(pos[k], o.kt * w[j] * d.slope[j] * 0.053); }
    }
    const mid = (A) => { let s = 0; for (let k = 0; k < 256; k++) { s += A[k]; if (2 * s >= all) return k; } return 0; }; ys.sort((a, b) => a - b); xs.sort((a, b) => a - b); return all ? [mid(Y) - ys[ys.length >> 1], mid(X) - xs[xs.length >> 1]] : [0, 0];
  }
  move(parts, stop) {                      // every group [cells, rows, columns] by its own amount, on top of whoever is there, and then the conflicts away; what it is worth (less is better), or null
    const { d, pos, occ } = this; this.was = new Map(); this.g++; this.set = new Map(); this.tile = new Map(); this.hot = new Set(); this.marked = []; const slots = new Map(), strips = new Map(), hard = []; let lost = 0;
    for (const [list, dy, dx] of parts) for (const i of list) { const p = pos[i]; if (d.a.s[i] >= 8) { if (d.site.has(i)) hard.push([i, dy, dx]); continue; } if (occ[4 * p + 3] & F_ALONE) { if (!slots.has(p)) slots.set(p, [dy, dx]); continue; } let S = p & ~7, n = 8; while (occ[4 * S + 3] & F_LEFT) S -= 8; while (occ[4 * (S + n - 8) + 3] & F_RIGHT) n += 8; if (!strips.has(S)) strips.set(S, [n, dy, dx]); }
    if (hard.length && !this.blocks(hard.map(([i, dy, dx]) => [i, rowOf(pos[i]) + dy, colOf(pos[i]) + dx]), stop)) lost += hard.length;
    const free = (p, n) => { for (let k = 0; k < n; k++) for (let l = 0; l < 3; l++) { const i = occ[4 * (p + k) + l]; if (i >= 0 && !this.may(i)) return false; } return true; };
    const units = [], from = new Map(); for (const [p, by] of slots) for (const u of this.at(p)) if (!u.fixed) { units.push(u); from.set(u, [p, ...by]); }
    for (const u of units) this.take(u); this.left0 = units.length > 60 ? units.map((u) => from.get(u)[0]) : [];
    for (const [S, [n, dy, dx]] of [...strips].sort((a, b) => b[1][0] - a[1][0])) if (!free(S, n) || !this.strip(S, n, rowOf(S) + dy, colOf(S) + dx)) lost++;
    for (const u of units) { const [p, dy, dx] = from.get(u), y = rowOf(p) + dy, x = colOf(p) + dx; let to = -1; for (const [v, z, l] of ring) { if (l > 12) break; if (!this.inside(y + v, x + z)) continue; const t = at(y + v, x + z); for (let k = 0; k < 8 && to < 0; k++) { const r = t + (k + (p & 7) & 7); if (this.flags(r) & F_ALONE && !this.at(r).some((e) => e.fixed)) to = r; } if (to >= 0) break; } this.put(u, to < 0 ? p : to); }
    const ok = this.resolve(stop); for (const p of this.marked) this.hist[p] = 0; if (!ok) return null;
    const cells = [...this.was.keys()].filter((i) => pos[i] !== this.was.get(i)); if (!cells.length) return null; const now = cells.map((i) => pos[i]), b = this.cost(cells); for (const i of cells) pos[i] = this.was.get(i); const a = this.cost(cells); cells.forEach((i, k) => { pos[i] = now[k]; }); return { v: b - a, cells, lost };
  }
  cancel() { for (const [i, p] of this.was) this.pos[i] = p; }
  guess(parts) {                           // what it would be worth if nobody were there: a quick look at many
    const { pos } = this, by = new Map(); for (const [l, dy, dx] of parts) for (const i of l) if (!by.has(i)) by.set(i, [dy, dx]); const all = [...by.keys()], old = all.map((i) => pos[i]), a = this.cost(all);
    all.forEach((i, k) => { const [dy, dx] = by.get(i); pos[i] = at(Math.max(1, Math.min(109, rowOf(old[k]) + dy)), Math.max(1, Math.min(181, colOf(old[k]) + dx))); }); const b = this.cost(all); all.forEach((i, k) => { pos[i] = old[k]; }); return b - a + 8 * all.length;
  }

  /** A late path that goes a long way and back: those at both ends of it, scattered fellows and all, are gathered where their pulls balance. The swaps have to mend the rest. */
  reunite(pos, w, o, ends, ms, below = -1, far = 40) {
    this.pos = pos; this.w = w; this.o = o; this.occ = this.d.occupancy(pos); const stop = performance.now() + ms;
    for (const e of ends.slice(0, 40)) {
      if (e[0] >= below) break; const path = this.d.sta.path(e).hops.map((h) => h.cell).filter((i) => this.may(i) && !this.tied.has(i) && this.d.a.kind[i] !== 7); let k = 0, long = 0;
      for (let q = 1; q < path.length; q++) { const p = pos[path[q - 1]], r = pos[path[q]], l = Math.abs(rowOf(p) - rowOf(r)) + Math.abs(colOf(p) - colOf(r)); if (l > long) { long = l; k = q; } } if (long < far) continue;
      const n = [1200, 2000, 3000][Math.random() * 3 | 0], list = [...new Set([...this.group(path.slice(0, k), n / 2), ...this.group(path.slice(k), n)])], r = this.move(this.gather(list), stop); if (!r) { this.cancel(); return null; }
      return { cells: r.cells.length, group: list.length, long, slack: e[0] };
    }
    return null;
  }

  /** Push the latest paths into shape. o: price, kt, kc, kh, far, pinned, parts, region; ends: of the timing, the latest first. Changes pos. */
  run(pos, w, o, ends, ms, below = 0) {
    this.pos = pos; this.w = w; this.o = o; this.occ = this.d.occupancy(pos); const stop = performance.now() + ms, seen = new Set(), out = { tried: 0, stuck: 0, both: 0, done: 0, loan: false, cells: 0, gain: 0, list: [] };
    for (const e of ends) {
      if (e[0] >= below || performance.now() > stop) break; const path = this.d.sta.path(e).hops.map((h) => h.cell).filter((i) => this.may(i) && !this.tied.has(i) && this.d.a.kind[i] !== 7), key = path[0]; if (!path.length || seen.has(key)) continue; seen.add(key); if ((this.failed.get(key) ?? 0) > 0) { this.failed.set(key, this.failed.get(key) - 1); continue; }
      const part = [[path[0]]]; for (let k = 1; k < path.length; k++) { const p = pos[path[k - 1]], r = pos[path[k]]; if (Math.abs(rowOf(p) - rowOf(r)) + Math.abs(colOf(p) - colOf(r)) > 12) part.push([]); part[part.length - 1].push(path[k]); } if (part.length < 2) { this.failed.set(key, 6); continue; }
      // How much goes: big groups only where it is very late, and seldom those of a size that could not be fitted in lately. How far: all the way, or to where the
      // two sides pull alike, which the cost of both sides tells. Two groups that pull at each other may also both give way.
      const plans = [], most = e[0] < -3 ? 1800 : e[0] < -1 ? 400 : 120, sizes = SIZES.filter((n) => n <= most && Math.random() < Math.max(0.15, this.luck.get(n) ?? 1)), yx = (i) => [rowOf(pos[i]), colOf(pos[i])], some = (n) => Math.round(n * (0.6 + Math.random()));
      const best = (size, make) => { let b = null; for (const f of [1, 0.75, 0.5, 0.25]) for (const parts of make(f)) { const p = parts.map(([l, y, x]) => [l, Math.round(y), Math.round(x)]); if (p.every(([, y, x]) => Math.abs(y) + Math.abs(x) < 3)) continue; const v = this.guess(p); if (!b || v < b.v) b = { parts: p, v, size }; } if (b) plans.push(b); };
      for (const seed of part) for (const size of sizes) {
        if (size > 1 && size < seed.length) continue; const list = this.group(seed, size > 1 ? some(size) : 1); if (list.length < size / 3) continue; const [y, x] = yx(seed[0]), aims = [this.aim(list), ...part.filter((s) => s !== seed).map((s) => { const [v, u] = yx(s[0]); return [v - y, u - x]; })];
        best(size, (f) => aims.map(([dy, dx]) => [[list, f * dy, f * dx]]));
      }
      const jumps = part.slice(1).map((b, k) => { const a = part[k], [y, x] = yx(a[a.length - 1]), [v, u] = yx(b[0]); return { a, b, dy: v - y, dx: u - x }; }).sort((p, q) => Math.abs(q.dy) + Math.abs(q.dx) - Math.abs(p.dy) - Math.abs(p.dx)).slice(0, 2);
      for (const { a, b, dy, dx } of jumps) for (const size of sizes) if (size > 1) { const A = this.group(a, some(size)), has = new Set(A), B = this.group(b, some(size)).filter((i) => !has.has(i)); if (B.length) best(size, (f) => [0.3, 0.5, 0.7].map((g) => [[A, f * g * dy, f * g * dx], [B, f * (g - 1) * dy, f * (g - 1) * dx]])); }
      plans.sort((a, b) => a.v - b.v); let won = false;
      for (const p of plans.slice(0, 5)) {
        if (p.v > -20 || won || performance.now() > stop) break; const r = this.move(p.parts, Math.min(stop, performance.now() + ms * 0.7)), n = p.parts.reduce((s, q) => s + q[0].length, 0); out.tried++; if (!r) out.stuck++; const loan = r && o.loan && !out.loan && r.v >= -20 && n > 60 && r.v < -0.7 * p.v; this.luck.set(p.size, 0.8 * (this.luck.get(p.size) ?? 1) + (r && (r.v < -20 || loan) ? 0.2 : 0));
        // (a big group may cost at first, once in a run: the swaps mend those who were shoved, and then all is counted anew)
        if (r && (r.v < -20 || loan)) { won = true; out.loan ||= loan; out.done++; out.both += p.parts.length > 1; out.cells += r.cells.length; out.gain += r.v; if (out.list.length < 12) out.list.push([+e[0].toFixed(2), n, ...p.parts.map((q) => `${q[1]},${q[2]}`), r.cells.length, r.lost, Math.round(p.v), Math.round(r.v), this.turns]); this.occ = this.d.occupancy(pos); } else { if (out.list.length < 12) out.list.push(['x', n, ...p.parts.map((q) => `${q[1]},${q[2]}`), Math.round(p.v), r ? Math.round(r.v) : `left ${this.left}/${this.turns}`]); this.cancel(); }
      }
      if (!won) this.failed.set(key, 1);   // (another draw may fit)
    }
    return out;
  }
}
