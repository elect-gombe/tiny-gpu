// For the console: everything the page counts, counted again another way.
import * as core from './core.js';
import { Swapper } from './gpu.js';
export async function setup(base = 'data/okq/') { const d = await core.load(base), g = await Swapper.make(d); return { d, g, core }; }

// what the placement costs, by the exact formulas and not from the changes
export function cost(d, pos, o) {
  const { np0, npin } = d.a, W = 257, S = o.price; let sum = 0, t = 0, h = 0;
  for (let n = 0; n < d.M; n++) {
    const q = d.q[n]; if (!q) continue; let y0 = 999, y1 = 0, x0 = 999, x1 = 0;
    for (let k = np0[n]; k < np0[n + 1]; k++) { const p = pos[npin[k]], y = p >> 11, x = p >> 3 & 255; y0 = Math.min(y0, y); y1 = Math.max(y1, y); x0 = Math.min(x0, x); x1 = Math.max(x1, x); }
    const l = y1 - y0 + x1 - x0; if (!l) continue;
    const s = Math.max(0, S[(y1 + 1) * W + x1 + 1] - S[y0 * W + x1 + 1] - S[(y1 + 1) * W + x0] + S[y0 * W + x0]);
    sum += q * (l + o.kc * (l + 1) * s / ((y1 - y0 + 1) * (x1 - x0 + 1)));
  }
  for (let j = 0; j < d.C; j++) if (o.w[j] || o.far[j] < 255) { const p = pos[d.a.ca[j]], r = pos[d.a.cb[j]], l = Math.abs((p >> 11) - (r >> 11)) + Math.abs((p >> 3 & 255) - (r >> 3 & 255)); t += o.w[j] * d.slope[j] * (l === 0 ? .1 : l < 3 ? .2 + .05 * l : .3 + .053 * l); if (d.a.cfix[j] < 0) h += Math.max(0, l - o.far[j]); }
  return sum + o.kt * t + o.kh * h;
}

// one step of each kind: the changes the card counted for the swaps it carried out, and the same from the whole placement before and after
export async function exact(d, g) {
  const st = d.sta; st.run(d.pos0, 19.2); const w = st.weights(1, 2, 0).slice(), price = d.crowding(d.pos0).price, o = { price, w, kt: 6, kc: 1, kh: 5, far: st.limits(d.pos0, .25) }, out = []; g.pulls(w, o.far, true); g.prices(price);
  const occ = d.occupancy(d.pos0), c0 = cost(d, d.pos0, o);
  for (const cnt of [1, 2, 4, 8]) for (const T of [0.5, 8]) {
    g.place(d.pos0); const n = 4096; await g.run([cnt], { T, kt: 6, kc: 1, kh: 5, radius: 8, pull: 0.5, n: 16384 }); const r = await g.read();
    const b = g.dev.createBuffer({ size: 16 * n, usage: 9 }), e = g.dev.createCommandEncoder(); e.copyBufferToBuffer(g.b.prop, 0, b, 0, 16 * n);
    const more = g.dev.createBuffer({ size: 16 * 16384, usage: 9 }); e.copyBufferToBuffer(g.b.prop, 0, more, 0, 16 * 16384); g.dev.queue.submit([e.finish()]); await more.mapAsync(1);
    const p = new Uint32Array(more.getMappedRange().slice(0)), f = new Float32Array(p.buffer), num = cnt === 8 ? 4096 : cnt === 1 ? 16384 : 8192; let sum = 0, k0 = 0;
    for (let i = 0; i < num; i++) if (p[4 * i + 2]) {
      let ok = false; for (const [a, z] of [[p[4 * i], p[4 * i + 1]], [p[4 * i + 1], p[4 * i]]]) for (let k = 0; k < p[4 * i + 2]; k++) for (let l = 0; l < 3; l++) { const c = occ[4 * (a + k) + l]; if (c >= 0 && r.pos[c] === z + k) ok = true; }
      if (ok) { sum += f[4 * i + 3]; k0++; }
    }
    out.push({ cnt, T, drawn: r.drawn, taken: r.taken, done: r.done, chains: r.wide, seen: k0, card: +sum.toFixed(1), whole: +(cost(d, r.pos, o) - c0).toFixed(1), rules: d.check(r.pos).length });
  }
  return out;
}

export async function bench(o, every = 12) {   // one run, in short lines
  const log = []; let n = 0; const E = await import('./engine.js'), { d, g } = globalThis; globalThis.hard ??= new E.Hard(d); const room = d.crowding(d.pos0).room;
  const line = (m) => [Math.round(m.sum), m.over.toFixed(0), m.worst.toFixed(2), m.late, m.total.toFixed(0)].join(' ');
  const r = globalThis.last = await E.optimise(d, g, hard, d.pos0, { goal: 'timing', period: 19.2, seconds: 12, T0: 1, radius: 8, room, ...o }, (f, p, m, b, s) => { if (n++ % every === 0) log.push(`${f.toFixed(2)} ${line(m)} / ${s.swaps} t${s.turn} best ${line(b)}`); });
  return { o: JSON.stringify(o), log, best: line(r.m) + ' ' + r.m.mhz.toFixed(2), bad: r.bad, swaps: r.swaps, rounds: r.rounds };
}

export async function worst(pos, count = 8) {  // the worst paths of a placement: ns (tiles before > tiles now, the cell, loads of its net, pull)
  const { d } = globalThis, nm = (await d.text('data/okq/'))[0], s = d.sta.run(pos, 19.2), seen = new Set(), o = [], w = d.sta.weights(4, 4, 0);
  const di = (q, a, b) => Math.abs((q[a] >> 11) - (q[b] >> 11)) + Math.abs((q[a] >> 3 & 255) - (q[b] >> 3 & 255));
  for (const e of s.ends) {
    const p = d.sta.path(e), k = p.hops[0].cell; if (seen.has(k)) continue; seen.add(k);
    o.push(p.slack.toFixed(1) + ' ' + nm[k].slice(-30) + ' => ' + p.hops.slice(1).map((h, i) => { const u = p.hops[i].cell; let n = -1, x = 0; for (let j = 0; j < d.C; j++) if (d.a.ca[j] === u && d.a.cb[j] === h.cell) { n = d.a.cnet[j]; x = Math.max(x, w[j] * d.slope[j]); }
      return h.wire < 1 ? h.wire.toFixed(1) : `${h.wire.toFixed(1)}(${di(d.pos0, u, h.cell)}>${di(pos, u, h.cell)} ${d.head.kinds[d.a.kind[h.cell]]}${d.movable.includes(h.cell) ? '' : '*'} ${n < 0 ? '?' : d.a.np0[n + 1] - d.a.np0[n]} w${x.toFixed(2)})`; }).join(' ')); if (o.length >= count) break;
  }
  return o;
}

// Moves by hand, drawn at random and carried out one after another: no rule may break, and the change told before must be the change after.
export async function byHand(count = 4000, ms = 20000) {
  const { d } = globalThis, e = await import('./edit.js'); let pos = d.pos0.slice(), occ = d.occupancy(pos), wrong = 0; const n = { ok: 0 }, end = performance.now() + ms, site = [...d.site.keys()], R = (k) => Math.random() * k | 0; const q = (p) => d.wiring(p).sum;
  for (let k = 0; k < count && performance.now() < end; k++) {
    const kind = k % 5, i = kind === 3 ? site[R(site.length)] : R(d.N), y = R(111), x = R(184); let r;
    if (kind === 4) { const a = R(90), b = R(150); r = e.shift(d, occ, pos, [a, a + R(20), b, b + R(30)], R(30) - 15, R(40) - 20); } else if (kind === 2) r = e.nearest(d, occ, pos, i, 2); else if (kind === 3) { const t = pos[site[R(site.length)]]; r = e.trade(d, occ, pos, i, { y: t >> 11, x: t >> 3 & 255 }); } else r = e.trade(d, occ, pos, i, { y, x, s: k % 2 ? R(8) : null }, kind ? 'tile' : 'slot');
    if (!r.ok) { n[r.why] = (n[r.why] ?? 0) + 1; continue; } n.ok++; n['kind' + kind] = (n['kind' + kind] ?? 0) + 1; const next = e.apply(pos, r.changes); if (n.ok % 20 === 0 && Math.abs(q(next) - q(pos) - e.delta(d, pos, r.changes)) > 0.1) wrong++; pos = next; occ = d.occupancy(pos);
  }
  return { n, wrong, rules: d.check(pos), pos };
}

// Two circuits under the same terms: the same length of time, the same seed, the same room in a tile. What comes back is counted anew from the whole placement.
export async function versus(name, { seconds = 60, seed = 1, room = null, T0 = 6, goal = 'timing', put = '', ...more } = {}) {
  let q = seed * 2654435761 >>> 0; Math.random = () => { q = q + 0x6d2b79f5 >>> 0; let t = Math.imul(q ^ q >>> 15, 1 | q); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; };
  const d = await core.load(`data/${name}/`), g = await Swapper.make(d), E = await import('./engine.js'), R = room ?? d.crowding(d.pos0).room; d.room = R;
  const sum = (p) => { const m = E.measure(d, p, d.head.period, R), { price, ...r } = m; return r; }, z = sum(d.pos0), trace = []; let last = 0, now = null;
  globalThis.vs = { name, trace, get now() { return now; } };
  const r = await E.optimise(d, g, new E.Hard(d), d.pos0, { goal, T0, radius: 20, seconds, period: d.head.period, room: R, parts: 255, pins: [], zero: z, ...more }, (f, p, m, b, s) => { now = [f, b.mhz, b.sum, s.swaps]; const t = performance.now(); if (t - last > 5000) { last = t; trace.push([+(f * seconds).toFixed(0), +b.mhz.toFixed(1), Math.round(b.sum), Math.round(b.over)]); } });
  vs.pos = r.pos; vs.d = d;
  const { np0, npin } = d.a, long = [0, 0, 0], len = [], gap = {}; let wire = 0, nets = 0;
  for (let n = 0; n < d.M; n++) { if (np0[n + 1] - np0[n] > 200) continue; let y0 = 999, y1 = 0, x0 = 999, x1 = 0; for (let k = np0[n]; k < np0[n + 1]; k++) { const p = r.pos[npin[k]], y = p >> 11, x = p >> 3 & 255; y0 = Math.min(y0, y); y1 = Math.max(y1, y); x0 = Math.min(x0, x); x1 = Math.max(x1, x); } const l = y1 - y0 + x1 - x0; wire += l; nets++; len.push(l); [40, 80, 120].forEach((t, k) => { long[k] += l >= t; }); }
  const st = d.sta.run(r.pos, d.head.period); for (const [s, j, c] of st.ends) { const k = `${c}${d.a.fast[d.a.cb[j]]}`; if (!(k in gap) || s < gap[k]) gap[k] = s; }
  const out = { name, seconds, seed, room: R, start: z, end: sum(r.pos), swaps: r.swaps, chains: r.wide, pushed: r.pushed, shoved: r.shoved, both: r.both, undone: r.undone, met: r.met, joined: r.joined, rounds: r.rounds, wire, nets, long, gap, bad: d.check(r.pos), trace };
  if (put) { const w = await fetch(`/results/${put}.place`, { method: 'PUT', headers: { 'X-Gpu-Place': '1' }, body: r.pos.slice() }); out.kept = w.ok || w.status; }
  return out;
}

