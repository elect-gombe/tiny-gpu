// The chip's own wires and switches, and a router on them: every net gets a real way, and no wire carries two nets (PathFinder: a wire that several
// want gets dearer, those nets go again). The work is done by several workers (route-worker.js) in shared memory.
// A wire is one number: tile * W + kind, counted at the tile whose switch drives it. Tiles here are 0-based and 182 wide, as in the chip database.
import { COLS, LUT, FF, ALU, RAM, MUX, DSP } from './core.js';

export class Chip {                        // data/chip/graph.bin : the switches by kind of tile, and where a long wire can be read
  static async load(base = 'data/chip/') {
    const [g, n] = await Promise.all([fetch(base + 'graph.bin'), fetch(base + 'graph.names')]); if (!g.ok || !n.ok) throw new Error('配線の表が見つかりません');
    return new Chip(await g.arrayBuffer(), (await n.text()).split(/\s+/).filter(Boolean));
  }
  constructor(raw, names) {
    const h = new Int32Array(raw, 0, 8); [this.H, this.C, this.W, this.ND, this.NS, this.NT, this.NA] = h; this.names = names; let o = 32; const take = (n) => { const v = new Int32Array(raw, o, n); o += 4 * n; return v; };
    const { H, C, W, NS, NT } = this, tt = take(H * C), ts = [], tl = []; for (let i = 0; i < NT; i++) { ts.push(take(NS + 1)); tl.push(take(ts[i][NS])); }
    this.tt = tt; this.ts = ts; this.tl = tl; this.as = take(H * C * W + 1); this.al = take(this.NA); this.wires = H * C * W; this.ix = new Map(names.slice(0, W).map((n, i) => [n, i]));
    const reach = (s) => /^[NSEW]\d\d\d$/.test(s) ? +s[1] : 0, one = (s) => /^(SN|EW)/.test(s);
    this.cost = new Float32Array(W); this.ns = new Float32Array(W); this.pin = new Uint8Array(W); this.kind = new Uint8Array(W);
    for (let w = 0; w < W; w++) { const s = names[w], k = reach(s); this.kind[w] = k || (one(s) ? 1 : 0); this.cost[w] = k === 1 ? 1 : k === 2 ? 1.25 : k === 8 ? 2.2 : s[0] === 'X' ? .9 : one(s) ? 1.1 : .4; if (w < this.ND && !k && s[0] !== 'X' && !one(s)) this.pin[w] = 1; }
    for (let w = 0; w < W; w++) { const s = names[w], k = reach(s), p = this.pin[w]; this.ns[w] = (/^[A-D]\d$/.test(s) ? { A: .42, B: .385, C: .36, D: .23 }[s[0]] : p ? .01 : k ? { 1: .137, 2: .203, 8: .293 }[k] : one(s) ? .14 : .136) / UNIT; }   // as in tools/routes.py: fitted to Gowin's own timing report
  }
}
export const UNIT = 0.145;

// data/NAME/pins.bin : for every net its cells, and how the pin follows from a cell's place; so the pins of any placement are made at once
export async function loadPins(base) { const r = await fetch(base + 'pins.bin'); if (!r.ok) return null; const b = await r.arrayBuffer(), [n, t] = new Int32Array(b, 0, 2); return { n, n0: new Int32Array(b, 16, n + 1), t: new Int32Array(b, 16 + 4 * (n + 1), 4 * t) }; }

export function pinsOf(d, pos, chip, tmpl) {   // -> src[net], s0[net..] sinks, t0[sink..] wires any one of which will do, tg; of[terminal] = sink or -1 (it needs no wire)
  const { C, W, ix } = chip, { kind } = d.a, F = ix.get('F0'), Q = ix.get('Q0'), OF = ix.get('OF0'), L = ['A0', 'B0', 'C0', 'D0'].map((s) => ix.get(s)), SEL = ix.get('SEL0'), CE = ix.get('CE0'), LSR = ix.get('LSR0');
  const at0 = new Map(), at2 = new Map(), ram = new Set(); for (let i = 0; i < d.N; i++) if (d.a.s[i] < 8) { const k = kind[i]; if (k === LUT || k === ALU || k === RAM) at0.set(pos[i], i); else if (k === MUX) at2.set(pos[i], i); if (k === RAM) ram.add(pos[i] >> 3); }
  const tile = (p) => ((p >> 11) - 1) * C + (p >> 3 & 255) - 1, grp = (s) => s < 2 ? 0 : s < 4 ? 1 : 2, half = (p) => (p & 3) === 2 ? 1 : 0;
  const { n, n0, t } = tmpl, src = new Int32Array(n), s0 = new Int32Array(n + 1), of = new Int32Array(n0[n]).fill(-1), t0 = [0], tg = []; let shut = 0;
  const wire = (k, a, b, p) => { const u = tile(p), s = p & 7, o = u * W; switch (k) { case 0: return o + F + s; case 1: return o + Q + s; case 2: return o + OF + s; case 3: return o + SEL + s; case 4: return o + CE + grp(s); case 5: return o + LSR + grp(s); case 7: return o + (a & 15) * W + (a >> 4);
    case 8: { const v = half(p) ? b : a; return o + (v & 15) * W + (v >> 4); } case 10: return s < 5 ? o + F + s + 1 : o + W + F; case 11: return s ? o + L[1] + s - 1 : o - W + L[1] + 5; case 12: return s ? o + L[3] + s - 1 : o - W + L[3] + 5; case 13: return o + F + a; } };
  const seen = new Map();
  for (let i = 0; i < n; i++) {
    const h = 4 * n0[i], di = t[h], dk = t[h + 1], from = src[i] = wire(dk, t[h + 2], t[h + 3], pos[di]); seen.clear();
    for (let e = n0[i] + 1; e < n0[i + 1]; e++) {
      const c = t[4 * e], k = t[4 * e + 1], a = t[4 * e + 2], p = pos[c], s = p & 7, o = tile(p) * W; let m = 0, one = -1;
      if (k === 6) m = a; else if (k === 9) {                       // a register is fed by the cell in its place, or past it
        const x = at0.get(p), y = at2.get(p), own = x !== undefined || y !== undefined; if (dk === 10 && o + F + s === from) continue; if (dk !== 10 && (x === di || y === di)) continue;
        if (dk === 13 && pos[di] >> 3 === p >> 3 && t[h + 2] === s) continue; const inRam = s < 6 && ram.has(p >> 3); if (own && y !== undefined) { shut++; continue; } m = (own || inRam ? 0 : 15) | (y !== undefined ? 0 : 16);
      } else one = wire(k, a, t[4 * e + 3], p);
      const key = one >= 0 ? one * 64 : (o + s) * 64 + m + 32; let q = seen.get(key);
      if (q === undefined) { q = t0.length - 1; seen.set(key, q); if (one >= 0) tg.push(one); else for (let b = 0; b < 5; b++) if (m >> b & 1) tg.push(o + (b < 4 ? L[b] : SEL) + s); t0.push(tg.length); }
      of[e] = q;
    } s0[i + 1] = t0.length - 1;
  }
  return { n, src, s0, t0: Int32Array.from(t0), tg: Int32Array.from(tg), of, shut };
}

const shared = (A, n) => { const v = new A(new SharedArrayBuffer(Math.max(8, n * A.BYTES_PER_ELEMENT))); return v; }, copy = (v) => { const r = shared(v.constructor, v.length); r.set(v); return r; };
const hilbert = (r, c) => { let x = c, y = r, d = 0; for (let s = 128; s > 0; s >>= 1) { const a = x & s ? 1 : 0, b = y & s ? 1 : 0; d += s * s * (3 * a ^ b); if (!b) { if (a) { x = 255 - x; y = 255 - y; } [x, y] = [y, x]; } } return d; };

export class Router {
  static able() { return typeof SharedArrayBuffer !== 'undefined'; }
  constructor(chip, count, make = () => new Worker(new URL('./route-worker.js', import.meta.url), { type: 'module' })) { this.chip = chip; this.count = count; this.make = make; }
  ask(k, m) { const w = this.team[k]; return new Promise((ok, no) => { w.reply = ok; w.fail = no; w.postMessage(m); }); }
  async start() {
    const c = this.chip, { H, C, W, ND, NS, NT } = c, wires = c.wires; this.team = []; const up = [];
    for (let k = 0; k < this.count; k++) { const w = this.make(); this.team.push(w); up.push(new Promise((ok, no) => { w.reply = ok; w.fail = no; })); const got = (e) => w.reply?.(e?.data ?? e), bad = (e) => w.fail?.(new Error('配線の計算が止まりました: ' + (e?.message ?? ''))); if (w.on) { w.on('message', got); w.on('error', bad); } else { w.onmessage = got; w.onerror = bad; } }
    // the places where a wire of each kind can be read, seen from its own tile; wires at the edge of the chip differ
    const off = new Int16Array(13 * W), odd = shared(Uint8Array, wires), list = (x, o) => { const u = x / W | 0; o.length = 0; if (c.as[x] === c.as[x + 1]) { o.push(0, 0); return; } for (let i = c.as[x]; i < c.as[x + 1]; i++) { const v = c.al[i] / NS | 0, a = (v / C | 0) - (u / C | 0), b = v % C - u % C; let z = false; for (let j = 0; j < o.length; j += 2) z ||= o[j] === a && o[j + 1] === b; if (!z) o.push(a, b); } };
    const mid = ((H >> 1) - 3) * C + (C >> 1) - 7, o = [], key = (l) => { const s = []; for (let j = 0; j < l.length; j += 2) s.push(l[j] * 1000 + l[j + 1]); return s.sort((a, b) => a - b).join(); }, usual = [];
    for (let w = 0; w < W; w++) { list(mid * W + w, o); if (o.length > 12) o.length = 0; off[13 * w] = o.length / 2; off.set(o, 13 * w + 1); usual.push(key(o)); }
    for (let x = 0; x < wires; x++) { if (c.as[x] === c.as[x + 1]) { odd[x] = usual[x % W] !== '0' ? 1 : 0; continue; } list(x, o); odd[x] = key(o) !== usual[x % W] ? 1 : 0; }
    // the least that n rows or n columns can cost, by urgency
    const mr = new Set(), mc = new Set(); for (let x = 0; x < wires; x++) { const w = x % W, u = x / W | 0; if (w >= ND || c.pin[w]) continue; for (let i = c.as[x]; i < c.as[x + 1]; i++) { const v = c.al[i] / NS | 0, a = Math.abs((v / C | 0) - (u / C | 0)), b = Math.abs(v % C - u % C); if (a) mr.add(w * 256 + a); if (b) mc.add(w * 256 + b); } }
    const least = (set, L, r) => { const F = new Float64Array(L + 16).fill(1e9), m = [...set].map((v) => [r * c.ns[v >> 8] + (1 - r) * c.cost[v >> 8], v & 255]); F[0] = 0; for (let ch = true; ch;) { ch = false; for (let d = 1; d < F.length; d++) for (const [k, s] of m) { const v = k + F[Math.abs(d - s)]; if (v < F[d] - 1e-6) { F[d] = v; ch = true; } } } return Float32Array.from(F); };
    const FR = [], FC = []; for (let k = 0; k <= 16; k++) { FR.push(least(mr, H, k / 16)); FC.push(least(mc, C, k / 16)); }
    this.FR = FR; this.FC = FC; await Promise.all(up); const setup = { H, C, W, ND, NS, NT, wires, tt: copy(c.tt), ts: c.ts, tl: c.tl, as: copy(c.as), al: copy(c.al), pin: c.pin, cost: c.cost, ns: c.ns, from: Float32Array.from({ length: W }, (_, w) => (/^F/.test(c.names[w]) ? .1 : /^Q/.test(c.names[w]) ? .03 : 0) / UNIT), off, odd, FR, FC };
    await Promise.all(this.team.map((_, k) => this.ask(k, { setup }))); this.occ = shared(Int16Array, wires); this.hist = shared(Float32Array, wires); this.pool = shared(Int32Array, 48e6); return this;
  }
  ideal(rows, cols) { return this.FR[16][rows] + this.FC[16][cols] + 2.3; }     // the fastest that any way so far apart can be (with the pin D of a LUT)
  stop() { for (const w of this.team ?? []) w.terminate(); this.team = null; }

  // retime(took, got): what the ways take now -> { urgent, mhz }; asked for between the turns, and when no wire is shared: then the urgent nets go again, and the fastest of all is kept
  // P: from pinsOf; urgent[sink] 0..1: pays for its delay, the others for the room they take. shut: wires that are not ours (the controller's)
  async run(P, urgent, { seconds = 60, turns = 500, shut = null, onTurn, stopped, retime = null, rounds = 6, top = 20, lim = 400000, shoves = 60 } = {}) {
    const { W, C, wires } = this.chip, { n } = P, sinks = P.t0.length - 1, use0 = this.count, { occ, hist, pool } = this; occ.fill(0); hist.fill(0); const kept = shared(Uint8Array, wires); if (shut) for (const x of shut) { kept[x] = 1; occ[x] = 1; }   // (a net of ours on a wire of the controller's counts as a conflict, and it is ours that has to go)
    const push = shared(Uint8Array, sinks), hold = new Float32Array(n), cr = shared(Float32Array, sinks), sorted = shared(Int32Array, sinks), box = shared(Int16Array, 4 * n), key = new Int32Array(n), span = new Int32Array(n), rc = (x) => { const u = x / W | 0; return [u / C | 0, u % C]; };
    const order = (i, urgent) => { const [sr, sc] = rc(P.src[i]), l = [], k = P.s0[i + 1] - P.s0[i], low = k > 30 ? .3 : k > 8 ? .175 : .05; for (let s = P.s0[i]; s < P.s0[i + 1]; s++) { const [r, c] = rc(P.tg[P.t0[s]]), u = urgent ? urgent[s] : 0; l.push([-(u * 5 | 0), Math.abs(r - sr) + Math.abs(c - sc), s]); cr[s] = Math.max(low, u); } l.sort((x, y) => x[0] - y[0] || x[1] - y[1] || x[2] - y[2]); for (let j = 0; j < k; j++) sorted[P.s0[i] + j] = l[j][2]; };
    for (let i = 0; i < n; i++) {
      const [sr, sc] = rc(P.src[i]); let a = sr, b = sr, e = sc, f = sc;
      for (let s = P.s0[i]; s < P.s0[i + 1]; s++) { const [r, c] = rc(P.tg[P.t0[s]]); if (r < a) a = r; if (r > b) b = r; if (c < e) e = c; if (c > f) f = c; }
      order(i, urgent); box.set([a, b, e, f], 4 * i); key[i] = hilbert(a + b >> 1, e + f >> 1); span[i] = b - a + f - e;
    }
    const R = { occ, hist, pool, sorted, cr, box, src: copy(P.src), s0: copy(P.s0), t0: copy(P.t0), tg: copy(P.tg), eo: shared(Int32Array, n), en: shared(Int32Array, n), got: shared(Int32Array, sinks).fill(-1), took: shared(Float32Array, sinks), grow: shared(Uint8Array, n), wide: shared(Uint8Array, n), shut: kept, push, part: shared(Int32Array, 3 * use0 + 3), todo: shared(Int32Array, n), ctl: shared(Int32Array, 4), pres: .6, lim };
    await Promise.all(this.team.map((_, k) => this.ask(k, { nets: R }))); this.R = R; let todo = Array.from({ length: n }, (_, i) => i).filter((i) => P.s0[i + 1] > P.s0[i]); const all = todo.length, t0 = performance.now(), log = [], stuck = new Uint8Array(n), wt = (i) => (4 + span[i]) * (P.s0[i + 1] - P.s0[i]); let pres = .6, last = null, calm = 0, best = null, round = 0, since = 0; const early = []; let least = null, most = 0;
    for (let it = 1; it <= turns; it++) {
      const long = it === 1 ? todo.filter((i) => span[i] > 40).sort((a, b) => span[b] - span[a]) : [], rest = (it === 1 ? todo.filter((i) => span[i] <= 40) : todo).sort((a, b) => key[a] - key[b] || a - b), use = Math.max(1, Math.min(use0, Math.floor(todo.length / 12)));
      R.todo.set(long); R.todo.set(rest, long.length); let sum = 0; for (const i of rest) sum += wt(i); { let z = 0, k = 0; R.part.fill(0); R.part[0] = long.length; for (let j = 0; j < rest.length; j++) { while (k < use - 1 && z >= sum * (k + 1) / use) { R.part[3 * k + 1] = long.length + j; R.part[3 * ++k] = long.length + j; } z += wt(rest[j]); } R.part[3 * k + 1] = todo.length; for (let q = k + 1; q < use; q++) R.part[3 * q] = R.part[3 * q + 1] = todo.length; } R.part[3 * use] = 0; R.part[3 * use + 1] = long.length;
      const d = await Promise.all(this.team.map((_, me) => this.ask(me, { turn: { use, me, pres } }))); if (R.ctl[2]) throw new Error('配線の記録が入りきりません');
      const c = await Promise.all(this.team.map((_, k) => this.ask(k, { count: { from: Math.floor(wires * k / use0), to: Math.floor(wires * (k + 1) / use0), n0: Math.floor(n * k / use0), n1: Math.floor(n * (k + 1) / use0), it: since + 1, few: it > 8 && todo.length < 60 } })));
      const add = (f) => c.reduce((t, v) => t + v[f], 0), did = todo.length; todo = c.flatMap((v) => v.again); last = { turn: it, did, over: add('over'), bad: add('bad'), again: todo.length, used: add('used'), all, s: (performance.now() - t0) / 1000, steps: d.reduce((t, v) => t + v.pops, 0) }; log.push(last);       if (last.over && last.over < 60 && last.over < (least?.over ?? 1e9)) least = { over: last.over, used: last.used, took: R.took.slice(), got: R.got.slice(), ...this.keep(R, n) }; since++; const free = !todo.length; let q = null;
      if (retime && (free || since < 12 && since % 3 === 0 && !round)) { q = await retime(R.took, R.got); last.mhz = q.mhz; most = Math.max(most, q.mhz); if (free && !(best && (best.mhz > q.mhz + .02 || best.mhz > q.mhz - .02 && best.used <= last.used))) best = { mhz: q.mhz, used: last.used, took: R.took.slice(), got: R.got.slice(), ...this.keep(R, n) }; for (let i = 0; i < n; i++) if (free || P.s0[i + 1] - P.s0[i] < 2000) order(i, q.urgent); }
      if (it <= 8) { early.length = 0; for (let x = 0; x < wires; x++) if (occ[x] > 1) early.push(x); }   // where it is tight, seen while nets still have a choice
      onTurn?.(last); if (stopped?.() || last.s > seconds || free && (!retime || round >= rounds || best.mhz > most - .05)) break;
      if (free) { round++; since = 0; pres = 8; stuck.fill(0); push.fill(0); hold.fill(0); const far = []; for (let x = 0; x < wires; x++) if (hist[x]) hist[x] *= .3;
        // the urgent ends whose way is longer than it has to be go straight through, the worst of them only: every one of them drives others onto longer ways
        for (let i = 0; i < n; i++) for (let s = P.s0[i]; s < P.s0[i + 1]; s++) if (q.urgent[s] > .5) { const [r, c] = rc(P.src[i]), [y, x] = rc(P.tg[P.t0[s]]), v = R.took[s] - this.ideal(Math.abs(r - y), Math.abs(c - x)); if (v > 1.5) far.push([v * q.urgent[s] ** 4, s, i]); }
        far.sort((a, b) => b[0] - a[0]); const go = new Set(); for (const [, s, i] of far.slice(0, shoves)) { push[s] = 1; go.add(i); hold[i] = Math.max(hold[i], 1 + q.urgent[s]); R.grow[i] = 0; } todo.push(...go); log.at(-1).shoved = Math.min(shoves, far.length);  if (!todo.length) break; for (let i = 0; i < n; i++) if (R.grow[i] > 2) R.grow[i] = 2; continue; }
      push.fill(0); if (since > 6) for (const i of todo) if (R.wide[i] < 200) R.wide[i]++;   // who keeps losing looks further afield
      calm = !last.over && last.bad === log.at(-2)?.bad ? calm + 1 : 0; if (calm > 5) break;
      if (todo.length < 60) { const hot = new Set(); for (const i of todo) if (++stuck[i] >= 14) for (let q = 0, o = R.eo[i]; q < R.en[i]; q++) { const x = pool[o + 2 * q + 1]; if (occ[x] > 1) { const u = x / W | 0; hot.add(u); } }
        if (hot.size) { const had = new Set(todo); for (let i = 0; i < n; i++) if (!had.has(i) && R.en[i] && P.s0[i + 1] - P.s0[i] < 200) for (let q = 0, o = R.eo[i]; q < R.en[i]; q++) if (hot.has(pool[o + 2 * q + 1] / W | 0)) { todo.push(i); break; } stuck.fill(0); } }
      // of the nets that share a wire the most urgent one stays, the others look for another way; now and then all of them go, for one that finds none
      if (round || it >= 5) { const top = new Map(), hot = new Map(); for (const i of todo) { let u = hold[i]; for (let s = P.s0[i]; s < P.s0[i + 1]; s++) if (cr[s] > u) u = cr[s]; hot.set(i, u); for (let q = 0, o = R.eo[i]; q < R.en[i]; q++) { const x = pool[o + 2 * q + 1]; if (occ[x] > 1 && !(top.get(x)?.[0] >= u)) top.set(x, kept[x] ? [Infinity, -1] : [u, i]); } }
        const go = todo.filter((i) => { let lost = false, any = false; for (let q = 0, o = R.eo[i]; q < R.en[i]; q++) { const w = top.get(pool[o + 2 * q + 1]); if (w) { any = true; if (w[1] !== i) lost = true; } } return lost || !any || since % 3 === 0 && hot.get(i) < .6; }); if (go.length) todo = go; }
      if (R.ctl[1] > 3e7) { let w = 0; const e = Array.from({ length: n }, (_, i) => i).filter((i) => R.en[i]).sort((a, b) => R.eo[a] - R.eo[b]); for (const i of e) { pool.copyWithin(w, R.eo[i], R.eo[i] + 2 * R.en[i]); R.eo[i] = w; w += 2 * R.en[i]; } R.ctl[1] = w; }
      pres = Math.min(pres * 1.45, top);
    }
    return best ? { last, log, early, round, ...best, done: true } : least && last.over > least.over ? { last: { ...last, over: least.over, used: least.used }, log, early, ...least, done: false } : { last, log, early, took: R.took, got: R.got, ...this.keep(R, n), done: last.again === 0 };
  }
  keep(R, n) { let m = 0; for (let i = 0; i < n; i++) m += 2 * R.en[i]; const e0 = new Int32Array(n + 1), e = new Int32Array(m); m = 0; for (let i = 0; i < n; i++) { e.set(this.pool.subarray(R.eo[i], R.eo[i] + 2 * R.en[i]), m); m += 2 * R.en[i]; e0[i + 1] = m; } return { e0, edges: e }; }   // edges: from, to, from, to ... of each net
}

// ---- between the ways and the timing
const span2 = (p, r) => Math.abs((p >> 11) - (r >> 11)) + Math.abs((p >> 3 & 255) - (r >> 3 & 255));
export function endsOf(d, tmpl) {           // the timed connection of every terminal, by who drives and who is driven
  const by = new Map(), { n, n0, t } = tmpl, { ca, cb, cfix } = d.a; for (let i = 0; i < n; i++) for (let e = n0[i] + 1; e < n0[i + 1]; e++) { const k = t[4 * n0[i]] * 262144 + t[4 * e], l = by.get(k); if (l) l.push(e); else by.set(k, [e]); }
  const first = new Int32Array(d.C + 1), list = []; for (let j = 0; j < d.C; j++) { if (cfix[j] < 0) for (const e of by.get(ca[j] * 262144 + cb[j]) ?? []) list.push(e); first[j + 1] = list.length; } return { first, list: Int32Array.from(list) };
}
export function urgency(d, P, ends, room = 10) {   // from the slack that the timing just found: 0.95 for the latest, nothing for who has `room` ns more to spare
  const u = new Float32Array(P.t0.length - 1), { slack } = d.sta; let least = 1e9; for (const s of slack) if (s < least) least = s; for (let j = 0; j < d.C; j++) { const v = Math.max(0, Math.min(1, 1 - (slack[j] - least) / room)); if (v > 0) for (let q = ends.first[j]; q < ends.first[j + 1]; q++) { const s = P.of[ends.list[q]]; if (s >= 0 && u[s] < .95 * v * v) u[s] = .95 * v * v; } } return u;
}
export class Ways {                          // what every connection's way takes, in ns. The timing counts 0.5 ns for each LUT; from the pin where the wire arrives it is 0.26 to 0.52
  constructor(d, pos) { this.pos = pos.slice(); this.ns = new Float32Array(d.C).fill(-1); this.known = 0; }
  rule(d, j) { const { a } = d, l = span2(this.pos[a.ca[j]], this.pos[a.cb[j]]); return [l, l === 0 ? (a.cfix[j] < -2.5 ? .02 : .1) : l < 3 ? .2 + .05 * l : (.3 + .053 * l) * a.cslow[j]]; }
  set(d, j, v) { this.ns[j] = Math.max(0, d.a.kind[d.a.cb[j]] === LUT ? v - .5 : v); this.known++; }
  static ours(d, pos, P, ends, r) {        // by our own router
    const w = new Ways(d, pos); for (let j = 0; j < d.C; j++) { if (d.a.cfix[j] >= 0) continue; let v = -1; for (let q = ends.first[j]; q < ends.first[j + 1]; q++) { const s = P.of[ends.list[q]]; if (s >= 0 && r.got[s] >= 0) v = Math.max(v, r.took[s] * UNIT); } if (v >= 0) w.set(d, j, v); } return w;
  }
  static gowin(d, R) {                      // by Gowin's, read back from its bitstream
    const w = new Ways(d, R.pos), { np0, npin, cnet, cb, cfix } = d.a, at = new Map(); if (!R.took) return w; for (let n = 0; n < d.M; n++) for (let k = np0[n] + 1; k < np0[n + 1]; k++) if (R.took[k]) at.set(n * 262144 + npin[k], R.took[k] / 1000);
    for (let j = 0; j < d.C; j++) if (cfix[j] < 0) { const v = at.get(cnet[j] * 262144 + cb[j]); if (v !== undefined) w.set(d, j, v); } return w;
  }
  // into the timing: at these places a connection takes what its way took; when it gets shorter, what it took more than the rule shrinks with it
  give(d, share = 1) { const { a, d0, slope } = d; for (let j = 0; j < d.C; j++) if (this.ns[j] >= 0) { const [l, r] = this.rule(d, j); a.cmore[j] += share * (this.ns[j] - r - a.cmore[j]); d0[j] = l; slope[j] = a.cslow[j] + Math.max(0, a.cmore[j]) / .053 / Math.max(1, l); } }
}

// ---- the ways as lines for the page, in the same form as Gowin's (tools/routes.py): of every net of the circuit its lines, the tiles and the time to each load
const ROWS_ = 111, TRACK = new Map(); { for (const [d, one, two] of [['V', 'SN', 'NS'], ['H', 'EW', 'EW']]) { let k = 0; for (const w of ['10', '20']) TRACK.set(one + w, [d, k++, 1]); for (const b of two) for (const w of ['10', '13']) TRACK.set(b + w, [d, k++, 1]); for (const b of two) for (let w = 0; w < 8; w++) { TRACK.set(`${b}2${w}`, [d, k, 2]); k += 2; } for (const b of two) for (let w = 0; w < 4; w++) { TRACK.set(`${b}8${w}`, [d, k, 8]); k += 8; } TRACK.size && (TRACK.all = k); } }
export function lines(d, pos, chip, tmpl, P, r, name) {
  const { np0, npin } = d.a, { W, C, names } = chip, M = d.M, length = new Uint16Array(npin.length), took = new Uint16Array(npin.length), state = new Uint8Array(M), use = [new Uint16Array(ROWS_ * COLS), new Uint16Array(ROWS_ * COLS)], part = new Array(M), by = new Map(), kind = names.slice(0, W).map((s) => TRACK.get(/^[NSEW]\d\d\d$/.test(s) ? s.slice(0, 3) : s));
  for (let n = 0; n < M; n++) { const i = npin[np0[n]], l = by.get(i); if (l) l.push(n); else by.set(i, [n]); }
  let found = 0, sinks = 0, last = -1; const dist = new Map(), late = new Map();
  for (let i = 0; i < P.n; i++) {
    const h = tmpl.n0[i], drv = tmpl.t[4 * h], loads = new Map(); for (let e = h + 1; e < tmpl.n0[i + 1]; e++) if (P.of[e] >= 0) { const c = tmpl.t[4 * e], l = loads.get(c); if (l) l.push(P.of[e]); else loads.set(c, [P.of[e]]); } if (!loads.size) continue;
    let n = -1, most = 0; for (const q of by.get(drv) ?? []) { let k = 0; if (by.get(drv).length === 1) k = 1; else for (let z = np0[q] + 1; z < np0[q + 1]; z++) if (loads.has(npin[z])) k++; if (k > most && !part[q]) { most = k; n = q; } } if (n < 0) continue;
    dist.clear(); dist.set(P.src[i], 0); const E = r.edges.subarray(r.e0[i], r.e0[i + 1]); for (let q = 0; q < E.length; q += 2) { const a = E[q] / W | 0, b = E[q + 1] / W | 0; dist.set(E[q + 1], dist.get(E[q]) + Math.abs((a / C | 0) - (b / C | 0)) + Math.abs(a % C - b % C)); }
    let miss = 0; for (let z = np0[n] + 1; z < np0[n + 1]; z++) { const l = loads.get(npin[z]); if (!l) continue; let far = -1, t = 0; for (const s of l) { sinks++; if (r.got[s] < 0) { miss++; continue; } found++; far = Math.max(far, dist.get(r.got[s]) ?? 0); t = Math.max(t, r.took[s] * UNIT); } if (far >= 0) { length[z] = far + 1; took[z] = Math.min(65535, 1 + 1000 * t | 0); } }
    state[n] = E.length ? miss ? 2 : 1 : 0; part[n] = draw(E);
  }
  function draw(E) {
    const seg = [], line = new Map(), pt = new Map(), add = (x0, y0, x1, y1) => { if (Math.abs(x0 - x1) + Math.abs(y0 - y1) > .002) seg.push(x0 * 256 + .5 | 0, y0 * 256 + .5 | 0, x1 * 256 + .5 | 0, y1 * 256 + .5 | 0); }, grow = (q, z) => { if (z < q[2]) q[2] = z; if (z > q[3]) q[3] = z; };
    const shape = (x) => { if (line.has(x) || pt.has(x)) return; const w = x % W, u = (x - w) / W, y = u / C | 0, c = u % C, t = kind[w]; if (t) { const a = t[0] === 'V' ? y + 1 : c + 1; line.set(x, [t[0], (t[0] === 'V' ? c : y) + 1.03 + .94 * (t[1] + a % t[2] + .5) / TRACK.all, 99999, -1]); } else pt.set(x, names[w][0] === 'X' ? null : pinAt(y, c, names[w])); };
    for (let q = 0; q < E.length; q += 2) {
      const a = E[q], b = E[q + 1], u = b / W | 0, y = u / C | 0, c = u % C; shape(a); shape(b); const A = line.get(a), B = line.get(b); if (!A && !pt.get(a)) pt.set(a, [c + 1.5, y + 1.5]);
      if (A && B) { if (A[0] !== B[0]) { grow(A, B[1]); grow(B, A[1]); } else { const z = (A[0] === 'V' ? y : c) + 1.5 + (A[1] % 1 - .5) * .5; grow(A, z); grow(B, z); A[0] === 'V' ? add(A[1], z, B[1], z) : add(z, A[1], z, B[1]); } }
      else if (A || B) { const L = A ?? B, o = A ? b : a; if (!pt.get(o)) pt.set(o, L[0] === 'V' ? [L[1], y + 1.5] : [c + 1.5, L[1]]); const [px, py] = pt.get(o); if (L[0] === 'V') { grow(L, py); add(px, py, L[1], py); } else { grow(L, px); add(px, py, px, L[1]); } }
      else { if (!pt.get(b)) pt.set(b, pt.get(a)); const [x0, y0] = pt.get(a), [x1, y1] = pt.get(b); add(x0, y0, x1, y0); add(x1, y0, x1, y1); }
    }
    for (const [t, z, a0, a1] of line.values()) if (a1 >= a0) { t === 'V' ? add(z, a0, z, a1) : add(a0, z, a1, z); for (let k = a0 | 0; k <= (a1 | 0); k++) use[t === 'V' ? 0 : 1][t === 'V' ? k * COLS + (z | 0) : (z | 0) * COLS + k]++; } return seg;
  }
  const n0 = new Int32Array(M + 1); let t = 0; for (let n = 0; n < M; n++) { t += (part[n]?.length ?? 0) / 4; n0[n + 1] = t; } const seg = new Uint16Array(4 * t); for (let n = 0; n < M; n++) if (part[n]) seg.set(part[n], 4 * n0[n]);
  return { head: { name, tracks: TRACK.all, found, sinks, ours: true }, a: { n0, seg, pos: Int32Array.from(pos), state, length, took, useV: Uint8Array.from(use[0], (v) => Math.min(255, v)), useH: Uint8Array.from(use[1], (v) => Math.min(255, v)), ddr: new Uint16Array(0), ddrTiles: new Uint8Array(ROWS_ * COLS) } };
}
function pinAt(r, c, w) { const m = /^([A-Z]+)(\d)/.exec(w), u = .22; if (!m) return [c + 1.5, r + 1.5]; const t = m[1]; let s = +m[2]; const ox = c + 1.06, oy = r + 1.06; if (t === 'CLK' || t === 'CE' || t === 'LSR') { s = Math.min(2 * s, 7); return [ox + (s & 1) * .44 + .25 + { CLK: .03, CE: .09, LSR: .15 }[t], oy + (s >> 1) * u + .17]; } const x = ox + (s & 1) * .44, y = oy + (s >> 1) * u, k = 'ABCD'.indexOf(t); if (t.length === 1 && k >= 0) return [x + .03, y + .035 + .045 * k]; const o = { F: [.19, .08], Q: [.4, .08], DI: [.25, .08], OF: [.22, .13], SEL: [.18, .15] }[t]; return o ? [x + o[0], y + o[1]] : [c + 1.5, r + 1.5]; }
