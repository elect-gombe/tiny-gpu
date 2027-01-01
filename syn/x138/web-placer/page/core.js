// The circuit, its places, and everything that is counted exactly (on the CPU): rules, wiring, crowding, timing.
// A place is one number: row << 11 | column << 3 | slot.
export const BIG_NET = 64;
const AFTER = 1 << 30;
export const LUT = 0, FF = 1, ALU = 2, RAM = 3, BSRAM = 4, DSP = 5, MUX = 6, FIXED = 7;
export const ROWS = 111, COLS = 184, PLACES = ROWS * 2048;
export const at = (y, x, s = 0) => y << 11 | x << 3 | s;
export const rowOf = (p) => p >> 11, colOf = (p) => p >> 3 & 255, tileOf = (p) => p >> 3;
const LEAST = 0.05, BIG = BIG_NET;                    // nets with more cells are not counted as wiring (clocks, resets); their timing is
const TYPES = { u1: Uint8Array, i4: Int32Array, f4: Float32Array };
export const F_ALONE = 1, F_CLOSED = 4, F_DDR = 8, F_LEFT = 256, F_RIGHT = 512;   // of a place; the last two: a chain in this tile goes on in the next one
export const typeOf = (flags) => flags >> 4 & 15;  // of a tile that moves whole; 0: it stays

export async function load(base, light = false) {  // light: to look at, without the timing
  const get = async (f) => { const r = await fetch(base + f); if (!r.ok) throw new Error(`${f}: ${r.status}`); return r; };
  const raw = await (await get('design.bin')).arrayBuffer();
  if (new TextDecoder().decode(raw.slice(0, 4)) !== 'GPL1') throw new Error('design.bin の形式が違います');
  const n = new DataView(raw).getUint32(4, true), head = JSON.parse(new TextDecoder().decode(new Uint8Array(raw, 8, n)));
  const a = {};
  for (const [k, [t, off, len]] of Object.entries(head.arrays)) a[k] = new TYPES[t](raw, 8 + n + off, len);
  const d = new Design(head, a, light); d.base = base; return d;
}

export class Design {
  constructor(head, a, light) {
    this.head = head; this.a = a; this.N = head.N; this.M = a.np0.length - 1;
    const N = this.N;
    this.pos0 = new Uint32Array(N);
    for (let i = 0; i < N; i++) this.pos0[i] = at(a.y[i], a.x[i], a.s[i] < 8 ? a.s[i] : 0);
    this.site = new Map(Object.entries(head.site).map(([i, w]) => [+i, w])); this.siteAt = new Map(); this.tied = new Set(head.tied);
    for (const [i, w] of this.site) { this.pos0[i] += a.kind[i] === DSP ? { A: 1, B: 2 }[w.slice(-2, -1)] ?? 0 : 0; this.siteAt.set(this.pos0[i], i); }
    // Every site of the block RAMs and the multipliers, with the name that Gowin's constraints use. A multiplier's site can also hold two small ones, [A] and [B];
    // a MULT27X36 takes its own site and the next one (Gowin refuses anything else there).
    this.siteName = new Map(); this.siteKind = new Map(); this.wide = head.types.indexOf('MULT27X36'); this.half = head.types.indexOf('MULT12X12');
    // Two halves of a DSP site must have the same clock, enable and reset. In the bits of a site: 1 and 2 are its halves, and for every two different sets of control wires there is one more bit
    // that both would need, so that they can't meet: of a half in A with set c the bits (c, x), of one in B the bits (x, c), for all other x.
    const small = []; a.typ.forEach((t, i) => { if (t === this.half) small.push(i); }); const sets = [...new Set(small.map((i) => a.ctl[i]))].filter((c) => c >= 0), K = Math.min(5, sets.length); this.bits = [new Map(), new Map()];
    for (const c of sets) { const k = Math.min(K - 1, sets.indexOf(c)); for (const b of [0, 1]) { let m = 1 << b; for (let x = 0; x < K; x++) if (x !== k) m |= 1 << 2 + (b ? x * K + k : k * K + x); this.bits[b].set(c, m); } }
    const add = (w, y, x) => { const m = w[0] === 'D', p = at(y, x), n = m ? w.replace(/\[[AB]\]$/, '') : w; for (const [q, t] of m ? [[0, ''], [1, '[A]'], [2, '[B]']] : [[0, '']]) { this.siteName.set(p + q, n + t); this.siteKind.set(p + q, m ? DSP : BSRAM); } };
    for (const [i, w] of this.site) add(w, a.y[i], a.x[i]); for (const e of head.free ?? []) add(...e);
    // occupants of a place: LUT / ALU / LUT RAM, register, multiplexer, flags
    this.occ0 = new Int32Array(PLACES * 4).fill(-1);
    for (let p = 0; p < PLACES; p++) this.occ0[4 * p + 3] = F_CLOSED;
    this.whole = new Uint8Array(PLACES >> 3); this.link = new Uint8Array(PLACES >> 3);
    for (let y = 0; y < ROWS; y++) for (let x = 0; x < COLS; x++) {
      const t = y * COLS + x; this.whole[at(y, x) >> 3] = a.whole[t] ? 1 : 0; if (a.link) this.link[at(y, x) >> 3] = a.link[t];
      for (let s = 0; s < 8; s++) {
        const q = t * 8 + s, p = at(y, x, s);
        for (let l = 0; l < 3; l++) this.occ0[4 * p + l] = a.slot[3 * q + l];
        this.occ0[4 * p + 3] = (a.alone[q] ? F_ALONE : 0) | (a.closed[q] ? F_CLOSED : 0) | (a.closed[q] === 2 ? F_DDR : 0);
      }
    }
    this.special = new Map();           // tiles that move whole and have something in them that does not move alone; one such cell stands for it (or one a few tiles along, if the chain only passes)
    for (let i = 0; i < N; i++) if (a.s[i] < 8) { const p = this.pos0[i]; if (this.whole[p >> 3] && !(this.occ0[4 * p + 3] & F_ALONE)) this.special.set(p >> 3, [i, 0]); }
    for (let t = 0; t < this.link.length; t++) if (this.link[t] && this.whole[t] && !this.special.has(t)) for (const [bit, step] of [[1, -1], [2, 1]]) {
      let u = t; while (this.link[u] & bit && !(this.special.get(u)?.[1] === 0)) u += step; const e = this.special.get(u); if (e?.[1] === 0) { this.special.set(t, [e[0], t - u]); break; }
    }
    this.movable = Uint32Array.from({ length: N }, (_, i) => i).filter((i) => a.s[i] < 8 && (this.whole[this.pos0[i] >> 3] || this.occ0[4 * this.pos0[i] + 3] & F_ALONE));
    // the nets of a cell (small ones only)
    const cn0 = new Uint32Array(N + 1), np0 = a.np0, np = a.npin;
    for (let n = 0; n < this.M; n++) if (np0[n + 1] - np0[n] <= BIG) for (let k = np0[n]; k < np0[n + 1]; k++) cn0[np[k] + 1]++;
    for (let i = 0; i < N; i++) cn0[i + 1] += cn0[i];
    const cn = new Uint32Array(cn0[N]), f = cn0.slice();
    for (let n = 0; n < this.M; n++) if (np0[n + 1] - np0[n] <= BIG) for (let k = np0[n]; k < np0[n + 1]; k++) cn[f[np[k]]++] = n;
    this.cn0 = cn0; this.cn = cn;
    this.q = new Float32Array(this.M);          // a net with many ends needs more wire than its box says
    for (let n = 0; n < this.M; n++) { const d = np0[n + 1] - np0[n]; this.q[n] = d > BIG ? 0 : d <= 3 ? 1 : 1 + 0.08 * (d - 3) ** 0.8; }
    if (light) return;
    // the timed connections of a cell whose delay depends on the way
    const C = this.C = a.ca.length, cc0 = new Uint32Array(N + 1);
    for (let j = 0; j < C; j++) if (a.cfix[j] < 0) { cc0[a.ca[j] + 1]++; cc0[a.cb[j] + 1]++; }
    for (let i = 0; i < N; i++) cc0[i + 1] += cc0[i];
    const cc = new Uint32Array(cc0[N]), g = cc0.slice();
    for (let j = 0; j < C; j++) if (a.cfix[j] < 0) { cc[g[a.ca[j]]++] = j; cc[g[a.cb[j]]++] = j; }
    this.cc0 = cc0; this.cc = cc;
    this.d0 = new Uint16Array(C); this.slope = new Float32Array(C);
    for (let j = 0; j < C; j++) {
      const p = this.pos0[a.ca[j]], r = this.pos0[a.cb[j]];
      this.d0[j] = Math.abs(rowOf(p) - rowOf(r)) + Math.abs(colOf(p) - colOf(r));
      this.slope[j] = a.cslow[j] + Math.max(0, a.cmore[j]) / 0.053 / Math.max(1, this.d0[j]);
    }
    // Nets with more than BIG cells are not in the wiring. Without a pull of their own their loads drift off a hundred tiles before the timing says so.
    this.least = new Float32Array(C);
    for (let j = 0; j < C; j++) { const n = a.cnet[j]; if (a.cfix[j] < 0 && n >= 0 && np0[n + 1] - np0[n] > BIG) this.least[j] = LEAST; }
    this.sta = new Timing(this); this.fitted = this.sta.fit(this.pos0, head.period, head.gowin.ends);
  }

  siteOf(name) { this.byName ??= new Map([...this.siteName].map(([p, w]) => [w, p])); return this.byName.get(name); }
  fits(i, p) { if (this.shutSite?.has(p)) return false; const t = this.a.typ[i], k = this.a.kind[i]; return this.siteKind.get(p) === k && (k !== DSP || ((t === this.half) === (p & 3) > 0 && (t !== this.wide || this.siteKind.get(p + 24) === DSP))); }   // the kind and the shape; whether it is empty: taken()
  covers(i, p) { const t = p & ~3; return this.a.kind[i] !== DSP ? [[t, 3]] : this.a.typ[i] === this.wide ? [[t, 3], [t + 24, 3], [t + 48, AFTER]] : [[t, p & 3 ? this.bits[(p & 3) - 1].get(this.a.ctl[i]) ?? p & 3 : 3 | AFTER]]; }   // AFTER: a MULTADDALU12X12 on the site behind a MULT27X36 gave a constant on the board (f26, DSP_R19[39]; Gowin sets one bit more there and says nothing); the other whole-site kinds were never seen there, so they keep away too
  mend(pos) {                          // a placement from before the rule about two halves of a DSP: whoever does not go with its neighbour changes places with the nearest one that does. How many moved
    const l = [...this.site.keys()].filter((i) => this.a.typ[i] === this.half), hits = () => { const m = new Map(); let n = 0; for (const i of this.site.keys()) for (const [t, b] of this.covers(i, pos[i])) { if (m.get(t) & b) n++; m.set(t, m.get(t) | b); } return n; }, far = (p, q) => Math.abs(rowOf(p) - rowOf(q)) + Math.abs(colOf(p) - colOf(q));
    let bad = hits(), moved = 0; for (const i of l) {
      if (!bad) break; const p = pos[i], had = new Map(l.map((k) => [pos[k], k])), o = had.get(p ^ 3); if (o === undefined || this.a.ctl[o] === this.a.ctl[i]) continue;
      for (const q of [...this.siteName.keys()].filter((q) => q !== p && q !== (p ^ 3) && this.fits(i, q)).sort((a, b) => far(a, p) - far(b, p))) { const k = had.get(q); pos[i] = q; if (k !== undefined) pos[k] = p; const n = hits(); if (n < bad) { bad = n; moved += k === undefined ? 1 : 2; break; } pos[i] = p; if (k !== undefined) pos[k] = q; }
    } return moved;
  }
  taken(pos, but = []) { const m = new Map(); for (const i of this.site.keys()) if (!but.includes(i)) for (const [t, b] of this.covers(i, pos[i])) m.set(t, m.get(t) | b); return m; }

  text(base) {                         // the names, only when something asks for them
    this.names ??= fetch(base + 'names.txt').then((r) => r.text()).then((t) => t.split('\n'));
    this.netNames ??= fetch(base + 'nets.txt').then((r) => r.text()).then((t) => t.split('\n'));
    return Promise.all([this.names, this.netNames]);
  }

  // What is to stay empty for the controller: ranges [row, row, column, column] and block RAMs by name. Every tile and every block there that is empty now is shut
  reserve(list, pos) {
    this.kept ??= new Uint8Array(PLACES >> 3); this.kept.fill(0); (this.shutSite ??= new Set()).clear(); if (!list?.length) return;
    const had = new Set(); for (const i of this.site.keys()) had.add(pos[i] & ~3); for (const w of list) if (typeof w === 'string') { const p = this.siteOf(w); if (p !== undefined && !had.has(p & ~3)) this.shutSite.add(p); } list = list.filter((r) => typeof r !== 'string');
    const full = new Uint8Array(PLACES >> 3); for (let i = 0; i < this.N; i++) if (this.a.s[i] < 8) full[pos[i] >> 3] = 1;
    for (const [y0, y1, x0, x1] of list) for (let y = y0; y <= y1; y++) for (let x = x0; x <= x1; x++) { const t = at(y, x) >> 3; if (!full[t]) this.kept[t] = 1; }
  }

  occupancy(pos) {                     // who is where, from the cells alone; a tile that moves whole takes the places it keeps shut with it
    const { a, occ0, whole } = this, occ = new Int32Array(PLACES * 4).fill(-1);
    for (let p = 0; p < PLACES; p++) occ[4 * p + 3] = whole[p >> 3] ? F_ALONE | whole[p >> 3] << 4 : occ0[4 * p + 3];
    for (const [t, [i, off]] of this.special) { const u = tileOf(pos[i]) + off; for (let s = 0; s < 8; s++) occ[4 * (u << 3 | s) + 3] = occ0[4 * (t << 3 | s) + 3] | whole[t] << 4 | this.link[t] << 8; }
    if (this.kept) for (let t = 0; t < this.kept.length; t++) if (this.kept[t]) for (let s = 0; s < 8; s++) occ[4 * (t << 3 | s) + 3] = F_CLOSED;
    for (let i = 0; i < this.N; i++) if (a.s[i] < 8) occ[4 * pos[i] + this.layer(i)] = i;
    return occ;
  }

  joined(i, pos) { const m = this.a.mate?.[i] ?? -1; return m >= 0 && pos[i] === pos[m]; }

  // Registers behind the sum of a carry cell go into that cell's place, if it is free and the zone has no other clock or enable: each leaves an empty place behind.
  join(pos, may = () => true) {
    const { a, N } = this, occ = this.occupancy(pos), done = []; if (!a.mate) return done; const zone = (p) => { const s = p & 7, f = (p & ~7) + (s > 3 ? 4 : s & 6), l = []; for (let q = f; q < f + (s > 3 ? 4 : 2); q++) if (occ[4 * q + 1] >= 0) l.push(a.ctl[occ[4 * q + 1]]); return l; };
    for (let i = 0; i < N; i++) {
      const m = a.mate[i]; if (m < 0) continue; const p = pos[i], q = pos[m]; if (p === q || !(occ[4 * p + 3] & F_ALONE) || occ[4 * p] >= 0 || occ[4 * q] !== m || occ[4 * q + 1] >= 0 || !may(i) || !may(m) || zone(q).some((c) => c !== a.ctl[i])) continue;
      occ[4 * p + 1] = -1; occ[4 * q + 1] = i; pos[i] = q; done.push(i);
    }
    return done;
  }

  layer(i) { const k = this.a.kind[i]; return k === FF ? 1 : k === MUX ? 2 : 0; }

  wiring(pos) {                        // half the box around every small net, and in all with the factor for many ends
    const { np0, npin } = this.a; let plain = 0, sum = 0;
    for (let n = 0; n < this.M; n++) {
      const q = this.q[n]; if (!q) continue;
      let y0 = 999, y1 = 0, x0 = 999, x1 = 0;
      for (let k = np0[n]; k < np0[n + 1]; k++) { const p = pos[npin[k]], y = p >> 11, x = p >> 3 & 255; if (y < y0) y0 = y; if (y > y1) y1 = y; if (x < x0) x0 = x; if (x > x1) x1 = x; }
      const l = y1 - y0 + x1 - x0; plain += l; sum += q * l;
    }
    return { plain, sum };
  }

  // cap: what a tile is worth after trial routings, 1 or less where nets were left fighting for the same wires (engine.js). Only then does the density count; before any routing it is for the eye
  crowding(pos, room) {                // wire that a tile has to take, every net's spread over its box; room: what a tile takes without a penalty
    const { np0, npin } = this.a, W = 257, d = new Float32Array(W * (ROWS + 1));
    for (let n = 0; n < this.M; n++) {
      const q = this.q[n]; if (!q) continue;
      let y0 = 999, y1 = 0, x0 = 999, x1 = 0;
      for (let k = np0[n]; k < np0[n + 1]; k++) { const p = pos[npin[k]], y = p >> 11, x = p >> 3 & 255; if (y < y0) y0 = y; if (y > y1) y1 = y; if (x < x0) x0 = x; if (x > x1) x1 = x; }
      const h = y1 - y0 + 1, w = x1 - x0 + 1; if (h + w === 2) continue;
      const v = q * (h + w - 1) / (h * w);
      d[y0 * W + x0] += v; d[y0 * W + x1 + 1] -= v; d[(y1 + 1) * W + x0] -= v; d[(y1 + 1) * W + x1 + 1] += v;
    }
    const m = new Float32Array(ROWS * 256), { cap } = this;
    for (let y = 0; y < ROWS; y++) { let r = 0; for (let x = 0; x < 256; x++) { r += d[y * W + x]; m[y * 256 + x] = r + (y ? m[(y - 1) * 256 + x] : 0); } }
    if (!room) { const s = []; for (let y = 3; y < 109; y++) for (let x = 3; x < 181; x++) s.push(m[y * 256 + x]); s.sort((p, r) => p - r); room = s[s.length * 0.9 | 0]; }
    let over = 0, max = 0, tiles = 0;
    const S = new Float32Array((ROWS + 1) * 257);
    for (let y = 0; y < ROWS; y++) { let r = 0; for (let x = 0; x < 256; x++) { const v = cap ? m[y * 256 + x] / cap[y * 256 + x] : m[y * 256 + x], o = Math.max(0, v / room - 1); if (v > max) max = v; if (o > 0) { tiles++; over += o; } r += cap ? o : 0; S[(y + 1) * 257 + x + 1] = S[y * 257 + x + 1] + r; } }
    return { map: m, price: S, room, over, max, tiles };
  }

  check(pos) {                         // every rule, from the cells alone; what is wrong, in words
    const { a, occ0, pos0, whole } = this, bad = [], seen = new Int32Array(PLACES * 3).fill(-1), zone = new Map(), occ = this.occupancy(pos), hard = new Map();
    const say = (t, ...i) => { if (bad.length < 20) bad.push(`${t}: ${i.join(', ')}`); };
    for (let i = 0; i < this.N; i++) {
      const p = pos[i], o = pos0[i];
      if (a.s[i] >= 8) {
        if (!this.site.has(i)) { if (p !== o) say('固定の部品が動いた', i); continue; }
        for (const [t, m] of this.covers(i, p)) { if (hard.get(t) & m) say(hard.get(t) & m & 3 ? '同じブロックに2つ' : hard.get(t) & m & AFTER ? '大きな乗算器のすぐ右には置けない種類のDSP' : 'DSPの半分どうしで制御信号が違う', i); hard.set(t, hard.get(t) | m); }
        if (!this.fits(i, p)) say(this.shutSite?.has(p) ? '空けておくBSRAMに入った' : '種類の違うブロック', i);
        continue;
      }
      const l = this.layer(i), k = 3 * p + l, f = occ0[4 * p + 3], single = occ0[4 * o + 3] & F_ALONE, moved = tileOf(p) !== tileOf(o);
      if (this.kept?.[p >> 3]) say('空けておく範囲に入った', i);
      if (seen[k] >= 0) say('同じ場所に2つ', i, seen[k]); seen[k] = i;
      const mate = this.joined(i, pos);  // (a register that has moved in with its carry cell goes with that one's tile)
      if (moved && !mate && !whole[tileOf(p)] && !(f & F_ALONE)) say('使えない場所', i);
      if (single && !mate && !(occ[4 * p + 3] & F_ALONE)) say('他の組が使う場所', i);
      if (!single && (p & 7) !== (o & 7)) say('組の形が変わった', i);
      if (!single && moved && whole[tileOf(p)] !== whole[tileOf(o)]) say('種類の違うタイル', i);
      if (l === 1) { const z = (p >> 3) * 4 + Math.min((p & 7) >> 1, 2), c = zone.get(z); if (c !== undefined && c !== a.ctl[i]) say('制御信号が混在', i); zone.set(z, a.ctl[i]); }
    }
    for (let p = 0; p < PLACES; p++) {  // what shared a slot still does, and nobody else came in
      const l = occ0[4 * p], f = occ0[4 * p + 1]; if (l >= 0 && f >= 0 && pos[l] !== pos[f]) say('LUTとFFが離れた', l, f);
      const l1 = occ[4 * p], f1 = occ[4 * p + 1]; if (l1 >= 0 && f1 >= 0 && pos0[l1] !== pos0[f1] && !this.joined(f1, pos)) say('別のLUTとFFが同居', l1, f1);
    }
    const first = new Map();            // chains and trees: the same shape as before
    for (let i = 0; i < this.N; i++) {
      const g = a.group[i]; if (g < 0 || a.s[i] >= 8 || a.kind[i] === FF || occ0[4 * pos0[i] + 3] & F_ALONE) continue;
      const f = first.get(g); if (f === undefined) first.set(g, i); else if (pos[i] - pos[f] !== pos0[i] - pos0[f]) say('組がばらけた', i, f);
    }
    return bad;
  }

  constraints(text, pos, names) {      // x.cst with the new places; every other line as it was
    const index = new Map(names.map((n, i) => [n, i])), { a } = this, done = new Set(); let changed = 0;
    const place = (p) => `R${rowOf(p)}C${colOf(p)}`, slot = (p) => `[${(p & 7) >> 1}][${'AB'[p & 1]}]`;
    const out = text.split('\n').map((l) => {
      const m = /^(INS_LOC "([^"]+)" )([^;\s]+)(;.*)$/s.exec(l); if (!m) return l;
      const i = index.get(m[2]); if (i === undefined) return l; done.add(i);
      const w = this.site.has(i) ? this.siteName.get(pos[i]) : a.s[i] < 8 ? place(pos[i]) + (m[3].includes('[') ? slot(pos[i]) : '') : m[3];
      if (w !== m[3]) changed++; return m[1] + w + m[4];
    });
    let added = 0;                      // LUTs that had no line of their own: with one, nothing new can be put on them
    for (let i = 0; i < this.N; i++) if (a.kind[i] === LUT && !done.has(i)) { out.push(`INS_LOC "${names[i]}" ${place(pos[i])}${slot(pos[i])};`); added++; }
    return { text: out.join('\n') + (added ? '\n' : ''), changed, added };
  }
}

export class Timing {                  // every path of the two clocks, all at once
  constructor(d) {
    this.d = d; const { a, N } = d, A = this.A = d.head.arcs;
    this.in0 = new Int32Array(N).fill(-1); this.in1 = new Int32Array(N);
    for (let j = 0; j < A; j++) { const b = a.cb[j]; if (this.in0[b] < 0) this.in0[b] = j; this.in1[b] = j + 1; }
    this.w = new Float32Array(d.C); this.slack = new Float32Array(d.C); this.weight = new Float32Array(d.C); this.limit = new Uint8Array(d.C).fill(255);
    this.arr = [new Float32Array(N), new Float32Array(N)]; this.req = [new Float32Array(N), new Float32Array(N)]; this.from = [new Int32Array(N), new Int32Array(N)];
    this.cell = new Float32Array(N);
  }

  delay(j, pos, trust = 1) {           // ns of a wire: by its length as Gowin's router gave it on average; where it was measured, what it took more shrinks with the way
    const { a } = this.d, f = a.cfix[j]; if (f >= 0) return f;
    const p = pos[a.ca[j]], r = pos[a.cb[j]], l = Math.abs((p >> 11) - (r >> 11)) + Math.abs((p >> 3 & 255) - (r >> 3 & 255));
    let t = l === 0 ? (f < -2.5 ? 0.02 : 0.1) : l < 3 ? 0.2 + 0.05 * l : (0.3 + 0.053 * l) * a.cslow[j];
    if (trust && a.cmore[j]) { const d0 = this.d.d0[j]; t += a.cmore[j] * (d0 ? Math.min(1, l / d0) : l ? 1 : 1); }
    return Math.max(t, 0);
  }

  run(pos, period, trust = 1) {
    const { d, A, w, arr, req, from, slack, in0, in1 } = this, { a, N } = d, C = d.C, order = a.order, INF = 1e9, half = period / 2;
    for (let j = 0; j < C; j++) w[j] = this.delay(j, pos, trust);
    for (const c of [0, 1]) { arr[c].fill(-INF); req[c].fill(INF); from[c].fill(-1); }
    for (const i of order) {
      if (a.launch[i] > -90) { arr[a.fast[i]][i] = a.launch[i]; continue; }
      const e = in1[i]; if (in0[i] < 0) continue;
      let v0 = -INF, v1 = -INF, f0 = -1, f1 = -1;
      for (let j = in0[i]; j < e; j++) { const s = a.ca[j], t = w[j] + a.ct[j], u0 = arr[0][s] + t, u1 = arr[1][s] + t; if (u0 > v0) { v0 = u0; f0 = j; } if (u1 > v1) { v1 = u1; f1 = j; } }
      arr[0][i] = v0; arr[1][i] = v1; from[0][i] = f0; from[1][i] = f1;
    }
    let worst = INF, late = 0, total = 0; const ends = [];
    for (let j = A; j < C; j++) {
      const s = a.ca[j], b = a.cb[j]; let m = INF;
      for (const c of [0, 1]) if (arr[c][s] > -INF / 2) {
        const q = (c || a.fast[b] ? half : period) - a.ct[j] - w[j], k = q - arr[c][s];
        if (q < req[c][s]) req[c][s] = q;
        if (k < m) m = k;
        if (k < 1.5) ends.push([k, j, c]);
      }
      slack[j] = m; if (m < worst) worst = m; if (m < 0) { late++; total += m; }
    }
    for (let k = order.length - 1; k >= 0; k--) {
      const i = order[k]; if (a.launch[i] > -90 || in0[i] < 0) continue;
      const r0 = req[0][i], r1 = req[1][i];
      for (let j = in0[i]; j < in1[i]; j++) {
        const s = a.ca[j], t = w[j] + a.ct[j], q0 = r0 - t, q1 = r1 - t;
        if (q0 < req[0][s]) req[0][s] = q0; if (q1 < req[1][s]) req[1][s] = q1;
        slack[j] = Math.min(q0 - arr[0][s], q1 - arr[1][s]);
      }
    }
    const cell = this.cell.fill(INF);
    for (let j = 0; j < C; j++) { const s = slack[j]; if (s < cell[a.ca[j]]) cell[a.ca[j]] = s; if (s < cell[a.cb[j]]) cell[a.cb[j]] = s; }
    ends.sort((p, q) => p[0] - q[0]); this.ends = ends;
    return { worst, late, total, mhz: 1000 / (period - worst), ends };
  }

  fit(pos, period, told) {             // The model errs to the slow side. Gowin named the slowest paths of this very placement; whatever it did not name is faster than those.
    const { a } = this.d, by = new Map(), last = told.reduce((m, e) => Math.max(m, e[2]), -99); if (told.length < 100) return null;
    for (const [, b, s] of told) by.set(b, Math.min(by.get(b) ?? 99, s));
    const before = this.run(pos, period).worst; let r;
    for (let k = 0; k < 40; k++) {
      r = this.run(pos, period); let n = 0;
      for (const [slack, j, c] of r.ends) {
        const b = a.cb[j]; if (c || a.fast[b]) continue; const miss = (by.get(b) ?? last) - slack; if (miss < 0.02) continue; n++;
        const way = [j]; let s = a.ca[j]; while (this.from[c][s] >= 0) { way.push(this.from[c][s]); s = a.ca[this.from[c][s]]; }
        let long = 0; for (const e of way) if (a.cfix[e] < 0) long += Math.max(0, this.w[e] - 0.1);
        if (long > 0) for (const e of way) if (a.cfix[e] < 0 && this.w[e] > 0.1) { const v = Math.min(0.5, 0.5 * miss / long) * (this.w[e] - 0.1), now = this.delay(e, pos); if (now > this.w[e] - v) a.cmore[e] -= now - (this.w[e] - v); }
      }
      if (!n) break;
    }
    return { before, after: this.run(pos, period).worst, last };
  }

  weights(goal, span, keep, o = {}) {  // the pull of a connection: 1 at `span` ns below the goal, nothing above it, and with `tail` ever more for every ns that a path is late; part of the pull before stays, or paths take turns
    const { weight, slack } = this, { cfix, cnet } = this.d.a, { least, M } = this.d, { power = 2, cap = 6, share = 0.5, tail = 0 } = o, raw = this.raw ??= new Float32Array(weight.length), sum = new Float32Array(M);
    if (!keep) raw.fill(0);
    for (let j = 0; j < raw.length; j++) {
      if (cfix[j] >= 0) continue;
      const n = Math.min(6, Math.max(0, (goal - slack[j]) / span) ** power) * (tail && slack[j] < 0 ? 1 + tail * Math.min(20, -slack[j]) : 1); raw[j] = Math.max(n, raw[j] * keep + n * (1 - keep)); if (cnet[j] >= 0) sum[cnet[j]] += raw[j];
    }
    // a cell with hundreds of late loads would be torn from the cells before it: the loads of a net share a pull that grows slower than their number
    for (let j = 0; j < raw.length; j++) {
      if (cfix[j] >= 0) { weight[j] = 0; continue; }
      const t = cnet[j] >= 0 ? sum[cnet[j]] : 0, v = t > cap ? raw[j] * (cap / t) ** share : raw[j]; weight[j] = v < least[j] ? least[j] : v < 0.01 ? 0 : v;
    }
    return weight;
  }

  limits(pos, part, least = 0) {                  // how far apart a connection's ends may get until the timing is counted again: as they are, and a part of what the path has to spare
    const { limit, slack } = this, { a, slope } = this.d;
    for (let j = 0; j < limit.length; j++) {
      if (a.cfix[j] >= 0) continue; const p = pos[a.ca[j]], r = pos[a.cb[j]], l = Math.abs((p >> 11) - (r >> 11)) + Math.abs((p >> 3 & 255) - (r >> 3 & 255));
      limit[j] = Math.min(255, l + Math.max(least, part * slack[j] / (0.053 * slope[j])));
    }
    return limit;
  }

  path(end) {                          // from the register that starts it to the one that ends it
    const { a } = this.d, [slack, j, c] = end, hops = []; let s = a.ca[j];
    hops.push({ cell: a.cb[j], wire: this.w[j], add: a.ct[j] });
    while (true) { const f = this.from[c][s]; if (f < 0) { hops.push({ cell: s, wire: 0, add: a.launch[s] }); break; } hops.push({ cell: s, wire: this.w[f], add: a.ct[f] }); s = a.ca[f]; }
    return { slack, clock: c, hops: hops.reverse() };
  }
}
