// The wires that Gowin's router really used for one placement (tools/routes.py read them out of its bitstream). A net is only as good as its
// cells' places: when one of them has moved since, its way is not known until Gowin routes again.
import { ROWS, COLS, rowOf, colOf } from './core.js';
const TYPES = { u1: Uint8Array, u2: Uint16Array, i4: Int32Array };

export async function loadRoutes(url) {
  const r = await fetch(url); if (!r.ok) throw new Error(`${url}: ${r.status}`); const raw = await r.arrayBuffer(); if (new TextDecoder().decode(raw.slice(0, 4)) !== 'GPR1') throw new Error(`${url} の形式が違います`);
  const n = new DataView(raw).getUint32(4, true), head = JSON.parse(new TextDecoder().decode(new Uint8Array(raw, 8, n))), a = {}; for (const [k, [t, off, len]] of Object.entries(head.arrays)) a[k] = new TYPES[t](raw, 8 + n + off, len); return new Routes(head, a);
}

export class Routes {
  constructor(head, a) { this.head = head; Object.assign(this, a); this.pos = Uint32Array.from(a.pos); }
  moved(d, pos) { let m = 0; for (let i = 0; i < d.N; i++) if (d.a.s[i] < 8 || d.site.has(i)) m += pos[i] !== this.pos[i]; return m; }
  fresh(d, pos) {                         // the nets whose way is known and still right
    const { np0, npin } = d.a, ok = new Uint8Array(d.M); let stale = 0; for (let n = 0; n < d.M; n++) { if (!this.state[n]) continue; let k = np0[n], e = np0[n + 1]; while (k < e && (pos[npin[k]] === this.pos[npin[k]] || d.a.kind[npin[k]] === 7)) k++; if (k === e) ok[n] = 1; else stale++; } this.stale = stale; return ok;
  }
  size(n) { let l = 0; for (let k = 4 * this.n0[n]; k < 4 * this.n0[n + 1]; k += 4) l += Math.abs(this.seg[k] - this.seg[k + 2]) + Math.abs(this.seg[k + 1] - this.seg[k + 3]); return l / 256; }
  lines(n, c, w, out) { for (let k = 4 * this.n0[n]; k < 4 * this.n0[n + 1]; k += 4) out.push({ p: [this.seg[k] / 256, this.seg[k + 1] / 256, this.seg[k + 2] / 256, this.seg[k + 3] / 256], c, w }); }
  way(d, n, i) { const { np0, npin } = d.a; for (let k = np0[n] + 1; k < np0[n + 1]; k++) if (npin[k] === i) { const v = this.length[k]; return v && v < 65535 ? v - 1 : null; } return null; }  // tiles to that load
  detours(d, count = 60) {                // the loads whose way is longest beside the direct one
    if (this.far) return this.far; const { np0, npin } = d.a, l = []; let least = 8; for (let n = 0; n < d.M; n++) { let top = null; const s = this.pos[npin[np0[n]]]; for (let k = np0[n] + 1; k < np0[n + 1]; k++) { const v = this.length[k]; if (!v || v === 65535) continue; const p = this.pos[npin[k]], q = Math.abs(rowOf(p) - rowOf(s)) + Math.abs(colOf(p) - colOf(s)), o = v - 1 - q; if (o >= least && (!top || o > top.over)) top = { n, i: npin[k], over: o, way: v - 1, straight: q }; } if (top) l.push(top); }
    l.sort((a, b) => b.over - a.over); this.many = l.length; return this.far = l.slice(0, count);
  }
  crowd() { const m = new Float32Array(ROWS * 256); for (let y = 0; y < ROWS; y++) for (let x = 0; x < COLS; x++) m[y * 256 + x] = Math.max(this.useV[y * COLS + x], this.useH[y * COLS + x]); return m; }

  branch(n, from, to) {                   // the part of a net between two points (in tiles), along its own lines
    const a = 4 * this.n0[n], b = 4 * this.n0[n + 1], S = this.seg, pts = [], id = new Map(), at = (x, y) => { const k = x * 65536 + y; if (!id.has(k)) { id.set(k, pts.length); pts.push([x, y]); } return id.get(k); };
    if (b - a > 40000) return null; for (let k = a; k < b; k += 4) { at(S[k], S[k + 1]); at(S[k + 2], S[k + 3]); }
    const next = pts.map(() => []), link = (cross) => { for (let k = a; k < b; k += 4) { const v = S[k] === S[k + 2], x0 = Math.min(S[k], S[k + 2]), x1 = Math.max(S[k], S[k + 2]), y0 = Math.min(S[k + 1], S[k + 3]), y1 = Math.max(S[k + 1], S[k + 3]); if (cross) for (let q = k + 4; q < b; q += 4) if ((S[q] === S[q + 2]) !== v) { const x = v ? x0 : S[q], y = v ? S[q + 1] : y0; if (x >= x0 && x <= x1 && y >= y0 && y <= y1 && x >= Math.min(S[q], S[q + 2]) && x <= Math.max(S[q], S[q + 2]) && y >= Math.min(S[q + 1], S[q + 3]) && y <= Math.max(S[q + 1], S[q + 3])) { const t = at(x, y); next[t] ??= []; } }
      const on = []; for (let t = 0; t < pts.length; t++) { const [x, y] = pts[t]; if (x >= x0 - 1 && x <= x1 + 1 && y >= y0 - 1 && y <= y1 + 1) on.push(t); } on.sort((p, q) => v ? pts[p][1] - pts[q][1] : pts[p][0] - pts[q][0]); for (let t = 1; t < on.length; t++) { next[on[t]].push(on[t - 1]); next[on[t - 1]].push(on[t]); } } };
    const near = ([x, y]) => { let m = Infinity, r = -1; pts.forEach((p, t) => { const v = Math.hypot(p[0] / 256 - x, p[1] / 256 - y); if (v < m) { m = v; r = t; } }); return m < 3 ? r : -1; };
    for (const cross of [false, true]) {
      link(cross); const s = near(from), e = near(to); if (s < 0 || e < 0) return null; const best = new Float64Array(pts.length).fill(Infinity), prev = new Int32Array(pts.length).fill(-1), open = new Set([s]); best[s] = 0;
      while (open.size) { let c = -1; for (const t of open) if (c < 0 || best[t] < best[c]) c = t; open.delete(c); if (c === e) break; for (const t of next[c]) { const v = best[c] + Math.abs(pts[c][0] - pts[t][0]) + Math.abs(pts[c][1] - pts[t][1]) + 1; if (v < best[t]) { best[t] = v; prev[t] = c; open.add(t); } } }
      if (best[e] < Infinity) { const out = []; for (let t = e; prev[t] >= 0; t = prev[t]) out.push([...pts[prev[t]], ...pts[t]].map((v) => v / 256)); return out.reverse(); }
    } return null;
  }
}
