// The optimiser, in a worker so that the page stays quick: rounds of swaps on the card; between two rounds the timing, the crowding and the block RAMs
// and multipliers here. Kept is the best placement seen, by the exact figures.
import { load, BSRAM, DSP, ROWS, rowOf, colOf } from './core.js';
import { Chip, Router, Ways, loadPins, pinsOf, endsOf, urgency, lines } from './wires.js';
import { Swapper } from './gpu.js';
import { Pusher } from './push.js';
let d, g, pos, stop = false, busy = false;
// What a tile takes before Gowin's router has to go around: the estimate against the wires of a build of Gowin's (3 x 3 tiles, correlation 0.96) is 1.15 times the wires
// really used, of 102; where it was over 100, nets of a few tiles took 3 ns more.
export const CALM = 85;
const tell = (type, o = {}, move = []) => postMessage({ type, ...o }, move);

export function measure(d, pos, period, room) {
  const w = d.wiring(pos), c = d.crowding(pos, room), t = d.sta.run(pos, period);
  return { wire: w.plain, sum: w.sum, over: c.over, tight: d.cap ? c.over / (d.over0 ??= Math.max(50, c.over)) : 0, hot: c.tiles, peak: c.max / c.room, worst: t.worst, late: t.late, total: t.total, mhz: t.mhz, price: c.price };
}

// block RAMs and multipliers change places with others of their type, one after the other
export class Hard {
  constructor(d) {
    this.d = d; const by = new Map(), tied = new Set(d.head.tied);
    for (const i of d.site.keys()) if (!tied.has(i)) { const k = d.a.typ[i] * 4 + (d.a.kind[i] === DSP ? d.pos0[i] & 3 ? 1 : 0 : 0); by.has(k) ? by.get(k).push(i) : by.set(k, [i]); }
    this.lists = [...by.values()].filter((l) => l.length > 1); this.all = this.lists.flatMap((l) => l.map((i) => [i, l])); this.open = [...d.siteName.keys()]; this.mark = new Int32Array(d.M); this.stamp = 0;
  }
  local(pos, i, k, w, o) {
    const { d, mark, stamp } = this, { np0, npin, ca, cb } = d.a, S = o.price; let sum = 0, t = 0, h = 0;
    for (let e = d.cn0[i]; e < d.cn0[i + 1]; e++) {
      const n = d.cn[e]; if (mark[n] === stamp) continue; mark[n] = stamp; let y0 = 999, y1 = 0, x0 = 999, x1 = 0;
      for (let q = np0[n]; q < np0[n + 1]; q++) { const p = pos[npin[q]], y = p >> 11, x = p >> 3 & 255; if (y < y0) y0 = y; if (y > y1) y1 = y; if (x < x0) x0 = x; if (x > x1) x1 = x; }
      const l = y1 - y0 + x1 - x0; if (!l) continue;
      sum += d.q[n] * (l + o.kc * (l + 1) * Math.max(0, S[(y1 + 1) * 257 + x1 + 1] - S[y0 * 257 + x1 + 1] - S[(y1 + 1) * 257 + x0] + S[y0 * 257 + x0]) / ((y1 - y0 + 1) * (x1 - x0 + 1)));
    }
    for (let e = d.cc0[i]; e < d.cc0[i + 1]; e++) { const j = d.cc[e]; if (!w[j] && o.far[j] === 255 || ca[j] === k || cb[j] === k) continue; const p = pos[ca[j]], r = pos[cb[j]], l = Math.abs((p >> 11) - (r >> 11)) + Math.abs((p >> 3 & 255) - (r >> 3 & 255)); t += w[j] * d.slope[j] * (l === 0 ? 0.1 : l < 3 ? 0.2 + 0.05 * l : 0.3 + 0.053 * l); h += Math.max(0, l - o.far[j]); }
    return sum + o.kt * t + o.kh * h;
  }
  run(pos, w, o, ms) {
    const { all, d } = this, end = performance.now() + ms, moved = new Set(), [ya, yb, xa, xb] = o.region ?? [0, 110, 0, 255]; let tried = 0;
    const may = (i) => !o.pinned.has(i) && o.parts >> d.a.part[i] & 1 && rowOf(pos[i]) >= ya && rowOf(pos[i]) <= yb && colOf(pos[i]) >= xa && colOf(pos[i]) <= xb;
    if (!all.length) return { moved, tried };
    const used = d.taken(pos), take = (i, p, on) => { for (const [t, m] of d.covers(i, p)) used.set(t, on ? used.get(t) | m : used.get(t) & ~m); };
    while (performance.now() < end) for (let q = 0; q < 32; q++) {
      if (this.open.length && Math.random() < 0.15) {   // or to a site that nobody uses
        const [i] = all[Math.random() * all.length | 0], to = this.open[Math.random() * this.open.length | 0], p = pos[i]; if (!may(i) || rowOf(to) < ya || rowOf(to) > yb || colOf(to) < xa || colOf(to) > xb || !d.fits(i, to)) continue;
        take(i, p, false); if (d.covers(i, to).some(([t, m]) => used.get(t) & m)) { take(i, p, true); continue; } take(i, to, true);
        this.stamp++; tried++; const a = this.local(pos, i, -1, w, o); pos[i] = to; this.stamp++; const b = this.local(pos, i, -1, w, o); if (b > a && Math.random() >= Math.exp((a - b) / (3 * o.T))) { pos[i] = p; take(i, to, false); take(i, p, true); } else moved.add(i); continue;
      }
      const [i, l] = all[Math.random() * all.length | 0], k = l[Math.random() * l.length | 0]; if (i === k || pos[i] === pos[k] || !may(i) || !may(k)) continue;
      if (!d.fits(i, pos[k]) || !d.fits(k, pos[i])) continue;
      if (Math.random() < 0.7 && Math.abs(rowOf(pos[i]) - rowOf(pos[k])) + Math.abs(colOf(pos[i]) - colOf(pos[k])) > 4 * o.radius + 20) continue;
      const p = pos[i], q = pos[k], half = d.a.typ[i] === d.half; if (half) { take(i, p, false); take(k, q, false); take(i, q, true); if (d.covers(k, p).some(([t, m]) => used.get(t) & m) || d.covers(i, q).some(([t, m]) => { take(i, q, false); const n = used.get(t) & m; take(i, q, true); return n; })) { take(i, q, false); take(i, p, true); take(k, q, true); continue; } take(k, p, true); }
      this.stamp++; tried++; const a = this.local(pos, i, k, w, o) + this.local(pos, k, i, w, o); pos[i] = q; pos[k] = p;
      this.stamp++; const b = this.local(pos, i, k, w, o) + this.local(pos, k, i, w, o);
      if (b > a && Math.random() >= Math.exp((a - b) / (3 * o.T))) { pos[k] = q; pos[i] = p; if (half) { take(i, q, false); take(k, p, false); take(i, p, true); take(k, q, true); } } else { moved.add(i); moved.add(k); }
    }
    return { moved, tried };
  }
}

const GOAL = {                          // pull of the late paths (and far: what it grows to when the best so far is 1 ns late or more; a placement that is nearly there is only torn by that), pull out of the crowded places, and what counts as better (less is better)
  timing: { kt: 40, kc: 2, kh: 20, part: 0.1, room: 0, goal: 3, span: 1.6, share: 0.2, far: { kt: 160, share: 0, tail: 1 }, score: (m, z) => -1.0 * m.worst - m.total / 150 + 6 * m.sum / z.sum + m.tight },
  wire: { kt: 4, kc: 0.7, kh: 20, part: 0.12, room: 0, score: (m, z) => 20 * m.sum / z.sum + 1.5 * Math.max(0, z.worst - m.worst) + m.tight },
};
const PATTERN = [1, 1, 8, 1, 2, 1, 8, 1, 1, 4, 1, 8, 1, 2, 1, 1];

export async function optimise(d, g, hard, from, o, say = () => {}, halt = () => false) {
  const goal = { ...GOAL[o.goal] }, period = o.period, pos = from.slice(); let z = measure(d, pos, period, o.room), m = z, best = pos.slice(), bestM = z, bestJ = goal.score(z, o.zero ?? z);
  // A placement that is (nearly) fast enough: what matters is that no path gets longer than it can bear. With the full pull on the late ones, all the others would grow at their cost (52 MHz became 44).
  if (o.goal === 'timing' && z.worst > -0.5) { goal.kh *= 8; goal.far = null; } Object.assign(goal, o.tune);
  if (o.calm) { if (!o.tune?.kc) goal.kc = 4; const f = goal.score; goal.score = (m, z) => f(m, z) + (o.tune?.tw ?? 5) * m.tight; bestJ = goal.score(z, o.zero ?? z); }
  // Registers move in with the carry cell that feeds them, and as many places become empty: room for all the rest. What comes out still has to beat the placement as it was.
  const may = (i) => !(o.pins ?? []).includes(i) && ((o.parts ?? 255) >> d.a.part[i] & 1) === 1 && (!o.region || (rowOf(pos[i]) >= o.region[0] && rowOf(pos[i]) <= o.region[1] && colOf(pos[i]) >= o.region[2] && colOf(pos[i]) <= o.region[3]));
  const joined = o.join === 0 ? 0 : d.join(pos, may).length; if (joined) m = measure(d, pos, period, o.room);
  const zero = o.zero ?? z, base = { kt: goal.kt, kc: goal.kc, kh: goal.kh, parts: o.parts ?? 255, region: o.region, pinned: new Set(o.pins) }; g.pins(o.pins);
  const pull = (keep) => {
    const f = goal.far ? Math.min(1, Math.max(0, -bestM.worst)) : 0, mix = (k, v) => v + f * ((goal.far?.[k] ?? v) - v); base.kt = mix('kt', goal.kt);
    return d.sta.weights(goal.goal ?? 4, goal.span ?? 4, keep, { ...goal, share: mix('share', goal.share ?? 0.5), tail: mix('tail', goal.tail ?? 0) });
  };
  let w = pull(0), far = d.sta.limits(pos, goal.part, goal.room); g.place(pos); g.prices(m.price); g.pulls(w, far); say(0, pos, m, bestM, {});
  // Warm and cool again and again, always from the best so far: hot for long, and the slow paths creep up and freeze there. Less heat after a turn that gained nothing.
  // A raw start (4 ns late or more) is cooled down once, or twice if there is time, and from hotter: it has far to go.
  const raw = z.worst < -4 && o.T0 >= 1, t0 = performance.now(), total = o.seconds * 1000, turns = Math.max(1, Math.round(total / (o.turn ?? (raw ? Math.max(90000, total / 2) : 14000)))), T1 = o.T1 ?? 0.05, slice = o.slice ?? Math.max(120, Math.min(400, total / 80)), pattern = o.pattern ?? PATTERN;
  let T0 = raw ? Math.max(6, o.T0) : o.T0, R0 = raw ? Math.max(20, o.radius) : o.radius, batch = 8, k = 0, swaps = 0, wide = 0, pushed = 0, shoved = 0, both = 0, undone = 0, blocksMoved = 0, met = 0, next = 0.12, spent = 0, wait = 0, rounds = 0, turn = 0, gain = false;
  const pusher = o.push === 0 || o.goal !== 'timing' ? null : new Pusher(d);
  const keep = () => { const j = goal.score(m, zero); if (j < bestJ - 1e-6) { bestJ = j; best = pos.slice(); bestM = m; gain = true; } };
  // First only what makes it better, without any heat: a few parts that lie far from their own (moved by hand and let go again, for one) go home, and that is kept
  // even if nothing better than the whole of it is found once it has been warm.
  const mild = o.mild ?? (o.calm ? {} : { kt: 1, kc: 0.1 }); const cold = raw || o.cold === 0 ? 0 : /* (with the crowding held down it counts here too, in the moves and in what is kept: without that this stretch filled the middle again in every further run) */ Math.min(5000, 0.2 * total);
  while (!halt() && performance.now() - t0 < cold) {
    const a = performance.now(); while (performance.now() - a < 300) await g.run(Array.from({ length: batch }, () => pattern[k++ % pattern.length]), { ...base, ...mild, T: 0.01, radius: 12, pull: 0.5, n: 12288 });
    const r = await g.read(), n = bestJ; pos.set(r.pos); swaps += r.done; const h = hard.run(pos, w, { ...base, ...mild, T: 0.01, radius: 12, price: m.price, far }, 25); for (const i of h.moved) g.dev.queue.writeBuffer(g.b.pos, 4 * i, pos, i, 1);
    m = measure(d, pos, period, o.room); if (!o.calm && m.sum <= bestM.sum && m.worst >= bestM.worst - 1e-6 && m.total >= bestM.total - 1e-6) { bestJ = goal.score(m, zero); best = pos.slice(); bestM = m; } else keep(); w = pull(0.6); far = d.sta.limits(pos, goal.part, goal.room); g.prices(m.price); g.pulls(w, far); rounds++; if (o.log) o.log.push(['cold', r.done, +m.mhz.toFixed(1), Math.round(m.sum), +goal.score(m, zero).toFixed(3), +bestJ.toFixed(3)]);
    say((performance.now() - t0) / total, pos, m, bestM, { T: 0.01, radius: 12, swaps, wide, pushed, shoved, blocks: h.moved.size, rounds, turn, turns }); if (Math.abs(n - bestJ) < 1e-4 && rounds > 5) break;
  }
  if (cold) { pos.set(best); m = measure(d, pos, period, o.room); w = pull(0); far = d.sta.limits(pos, goal.part, goal.room); g.place(pos); g.prices(m.price); g.pulls(w, far); gain = false; }
  while (!halt()) {
    const f = Math.min(1, (performance.now() - t0) / total); if (f >= 1 || (pusher && f > 0.6 && bestM.worst < -0.2)) break;
    const part = pusher && bestM.worst < -0.2 ? 0.6 : 1, u = Math.min(1, f / part), now = Math.min(turns - 1, Math.floor(u * turns)), g0 = Math.min(1, u * turns - now);
    if (now !== turn) { turn = now; T0 = Math.max(0.15, T0 * (gain ? 0.9 : 0.6)); R0 = Math.max(3, R0 * (gain ? 0.95 : 0.8)); gain = false; pos.set(best); g.place(pos); m = measure(d, pos, period, o.room); w = pull(0); far = d.sta.limits(pos, goal.part, goal.room); g.prices(m.price); g.pulls(w, far); }
    const T = T0 * (T1 / T0) ** g0, radius = Math.max(2, Math.round(R0 * (2 / R0) ** g0)), a = performance.now();
    while (performance.now() - a < slice) {
      const steps = Array.from({ length: batch }, () => pattern[k++ % pattern.length]), b = performance.now();
      await g.run(steps, { ...base, T, radius, pull: 0.5, n: 12288 }); const ms = performance.now() - b;
      batch = Math.max(4, Math.min(128, Math.round(batch * Math.min(2, 50 / ms))));
    }
    const r = await g.read(); pos.set(r.pos); swaps += r.done; wide += r.wide; rounds++;
    m = measure(d, pos, period, o.room); keep(); w = pull(0.6); let moved = false;
    // The latest paths are pushed into shape here, over whoever is in the way; at most a quarter of the time goes to that.
    if (pusher && f > 0.02 && --wait < 0 && spent < 0.25 * (performance.now() - t0)) {
      const b = performance.now(), old = pos.slice(), r = pusher.run(pos, w, { ...base, kh: 8 * base.kh, price: m.price, far: d.sta.limits(pos, 0.5) }, d.sta.ends, o.pushMs ?? 700, 0); moved = r.done > 0;
      // (the swaps mend what was shoved a few tiles; only what is far worse at once is taken back here)
      if (moved) { const q = measure(d, pos, period, o.room); if (goal.score(q, zero) > goal.score(m, zero) + 4) { pos.set(old); d.sta.run(pos, period); moved = false; undone++; } else { m = q; keep(); w = pull(0.6); pushed += r.done; shoved += r.cells; both += r.both; } }
      if (!moved) wait = 2; spent += performance.now() - b;
    }
    // While it is still warm: who was left behind on the wrong side is brought over, flock and all.
    if (pusher && raw && f > next && f < 0.42) {
      next = f + 0.03; const u = pusher.reunite(pos, w, { ...base, kh: 8 * base.kh, price: m.price, far: d.sta.limits(pos, 0.5) }, d.sta.ends, 2500); if (o.log) o.log.push(['meet', +f.toFixed(2), +T.toFixed(2), +m.mhz.toFixed(1), u ? [u.group, u.cells, u.long, +u.slack.toFixed(1)].join('/') : 'no']);
      if (u) { met++; moved = true; m = measure(d, pos, period, o.room); w = pull(0.3); }
    }
    far = d.sta.limits(pos, goal.part, goal.room);
    const h = hard.run(pos, w, { ...base, T, radius, price: m.price, far }, 25); if (moved) g.place(pos); else if (h.moved.size) for (const i of h.moved) g.dev.queue.writeBuffer(g.b.pos, 4 * i, pos, i, 1);
    g.prices(m.price); const pairs = g.pulls(w, far);
    say(f, pos, m, bestM, { T, radius, swaps, wide, pushed, shoved, blocks: h.moved.size, pairs, rounds, turn, turns });
  }
  m = measure(d, pos, period, o.room); keep();
  // Still late: push, let the swaps mend it for a moment, count every path anew, and go on from there only if it is better. So nothing goes to and fro.
  const main = (performance.now() - t0) / total;
  while (pusher && !halt() && (performance.now() - t0) < total) {
    pos.set(best); m = measure(d, pos, period, o.room); w = pull(0); const r = pusher.run(pos, w, { ...base, loan: true, kh: 8 * base.kh, price: m.price, far: d.sta.limits(pos, 0.5) }, d.sta.ends, o.pushMs ?? 1500, 0), was = bestJ;
    let price = m.price; for (const [T, radius] of r.loan ? [[1.2, 12], [0.7, 8], [0.4, 5], [0.2, 3], [0.06, 2]] : [[r.done ? 0.5 : 0.9, 5], [0.25, 3], [0.06, 2]]) {
      if (r.done || T < 0.9) { const q = measure(d, pos, period, o.room); w = pull(0.6); price = q.price; } far = d.sta.limits(pos, goal.part, goal.room); const h = hard.run(pos, w, { ...base, T, radius, price, far }, 15); g.place(pos); g.prices(price); g.pulls(w, far);
      const a = performance.now(); while (performance.now() - a < (r.loan ? 260 : 130)) await g.run(Array.from({ length: batch }, () => pattern[k++ % pattern.length]), { ...base, T, radius, pull: 0.5, n: 12288 }); const q = await g.read(); pos.set(q.pos); swaps += q.done; wide += q.wide; blocksMoved += h.moved.size;
    }
    m = measure(d, pos, period, o.room); keep(); rounds++; if (bestJ < was) { pushed += r.done; shoved += r.cells; both += r.both; } else undone += r.done;
    if (o.log) o.log.push([Math.round((performance.now() - t0) / 100) / 10, +bestM.mhz.toFixed(1), Math.round(bestM.total), r.tried, r.done, bestJ < was ? 1 : 0, r.loan ? 'loan' : '']);
    say(Math.min(1, (performance.now() - t0) / total), pos, m, bestM, { T: 0.3, radius: 4, swaps, wide, pushed, shoved, blocks: 0, rounds, turn, turns });
  }
  const bad = d.check(best); return { pos: best, m: bestM, bad, swaps, wide, pushed, shoved, both, undone, met, joined, rounds, seconds: (performance.now() - t0) / 1000 };
}

// ---- real wires: the placement is routed on the chip's own wires, and what that says goes back into the timing and into the price of the crowded places
// the router's workers are started by the page; this worker talks to each of them through a channel
const helpers = []; function helper() { const { port1, port2 } = new MessageChannel(); port1.terminate = () => port1.close(); helpers.push(port1); tell('helper', { port: port2 }, [port2]); return port1; }
export async function wire(d, pos, { seconds = 40, period, onTurn, stopped, threads, base, make, rounds = 3, lim } = {}) {
  make ??= typeof document === 'undefined' && typeof Worker !== 'undefined' && typeof DedicatedWorkerGlobalScope !== 'undefined' ? helper : undefined; const w = d.wires ??= { chip: await Chip.load(new URL('data/chip/', import.meta.url).href), tmpl: await loadPins(base ?? d.base) }; if (!w.tmpl) throw new Error('この回路には配線用の表（pins.bin）がありません'); if (!Router.able()) throw new Error('配線には serve.py を新しくして開き直してください');
  w.ends ??= endsOf(d, w.tmpl); w.router ??= await new Router(w.chip, threads ?? Math.max(2, Math.min(12, (globalThis.navigator?.hardwareConcurrency ?? 8) - 4)), make).start(); w.shut ??= await fetch((base ?? d.base) + 'shut.bin').then(async (r) => r.ok ? new Int32Array(await r.arrayBuffer()) : null).catch(() => null);
  const P = pinsOf(d, pos, w.chip, w.tmpl), take = (took, got) => { plainRule(d); const y = Ways.ours(d, pos, P, w.ends, { took, got }); y.give(d); return { ...d.sta.run(pos, period), ways: y }; };
  learnt(d, pos); d.sta.run(pos, period);
  const r = await w.router.run(P, urgency(d, P, w.ends, 12), { seconds, shut: w.shut, onTurn, stopped, rounds, lim, retime: (took, got) => ({ mhz: take(took, got).mhz, urgent: urgency(d, P, w.ends, 12) }) });
  const t = take(r.took, r.got); (d.learnt ??= []).push(t.ways); if (d.learnt.length > 8) d.learnt.shift(); let open = 0; for (const g of r.got) open += g < 0; const shared = r.done ? 0 : r.last.over;
  return { r, P, mhz: t.mhz, worst: t.worst, late: t.late, shared, open, used: r.last.used, seconds: r.last.s, fought: left(w, r) };
}
// The timing's rule for wires that were never laid, and what the nearest routed placement has taught: for one that has little in common with any of them the plain rule holds
/* nets with very many loads take longer than their distance says (Gowin, f8: 1.7 ns on average for 100 to 400 loads, next to nothing below): o.wide = [from, to, ns] */
/* what single wires really took more than the rule says, from a routed placement of the same circuit: o.more = [[wire, ns, its length then], ..]; it shrinks when the wire gets shorter */
function moreWires(d, list) { if (d.moreDone) return; d.moreDone = true; plainRule(d); const [more, d0, slope] = d.plainRule; for (const [j, ns, l] of list) { more[j] = ns; d0[j] = l; slope[j] = d.a.cslow[j] + Math.min(3, Math.max(0, ns) / 0.053 / Math.max(1, l)); } }
function wideNets(d, [from, to, ns]) { if (d.wideDone) return; d.wideDone = true; plainRule(d); const { cnet, np0, cfix } = d.a, more = d.plainRule[0]; let k = 0; for (let j = 0; j < cnet.length; j++) { const n = cnet[j]; if (n < 0 || cfix[j] >= 0 || more[j]) continue; const f = np0[n + 1] - np0[n] - 1; if (f > from && f <= to) { more[j] = ns; k++; } } d.wideCount = k; }
function plainRule(d) { const { a } = d, k = d.plainRule ??= [a.cmore.slice(), d.d0.slice(), d.slope.slice()]; a.cmore.set(k[0]); d.d0.set(k[1]); d.slope.set(k[2]); }
export function learnt(d, pos) { plainRule(d); let best = null, least = d.N / 4; for (const w of d.learnt ?? []) { let m = 0; for (let i = 0; i < pos.length; i++) if (pos[i] !== w.pos[i]) m++; if (m <= least) { least = m; best = w; } } best?.give(d); return best && !least; }
const told = (w) => ({ mhz: w.mhz, worst: w.worst, late: w.late, shared: w.shared, open: w.open, used: w.used, seconds: w.seconds });
function shape(d, pos, w, name) { const l = lines(d, pos, d.wires.chip, d.wires.tmpl, w.P, w.r, name); return { head: { ...l.head, real: told(w) }, a: l.a }; }
// Place and route in turns. What counts is what the router got: first that every net has wires of its own, then the speed.
const same = (a, b) => { for (let i = 0; i < a.length; i++) if (a[i] !== b[i]) return false; return true; };
async function together(d, g, hard, from, o, tell_, halt) {
  const T = o.seconds, last = Math.min(60, .3 * T), route = Math.min(20, .15 * T), rounds = Math.max(1, Math.round((T - last) / 55)), place = Math.max(8, (T - last) / rounds - route), bad = (w) => { const b = w.shared + w.open; return b <= 20 ? b / 1e3 : b; }, better = (p, q) => bad(p) !== bad(q) && Math.max(bad(p), bad(q)) > 1 ? bad(p) < bad(q) : p.mhz > q.mhz;
  const laps = [], began = performance.now(); let pos = from.slice(), best = null, first = null, sum = null; d.cap = null; const z = new Float32Array(ROWS * 256); const lay = async (k, long) => { const w = await wire(d, pos, { seconds: long ? last : route, rounds: long ? 3 : 0, period: o.period, stopped: halt, onTurn: (l) => tell_('routing', { k, rounds, ...l, f: (Math.min(k, rounds) * (route + place) + Math.min(long ? last : route, l.s)) / T }) }); first ??= w; laps.push({ shared: w.shared + w.open, mhz: w.mhz, used: w.used, seconds: w.seconds }); if (!best || better(w, best.w)) best = { pos: pos.slice(), w }; return w; };
  let w = await lay(0);
  for (let k = 1; k <= rounds && !halt(); k++) {
    for (let i = 0; i < z.length; i++) z[i] += w.fought[i]; d.cap = z.map((v) => 1 - Math.min(.5, .25 * v)); d.over0 = undefined; if (best.w !== w) pos = best.pos.slice(); learnt(d, pos);   // (from the best so far, now with all the tight places known)
    const zero = measure(d, pos, o.period, o.room);
    const r = await optimise(d, g, hard, pos, { ...o, seconds: place, zero, T0: Math.min(o.T0, k === 1 ? o.T0 : .6) }, (f, p, m, b, s) => o.show((k * route + (k - 1 + f) * place) / T, p, m, b, s), halt); sum = sum ? { ...r, swaps: sum.swaps + r.swaps } : r; if (r.bad.length) break; pos = r.pos; if (k < rounds) w = await lay(k);
  }
  if (!halt() || !best) { await lay(rounds, true); if (best.pos !== undefined && best.w.shared && !same(best.pos, pos) && !halt()) { pos = best.pos.slice(); await lay(rounds, true); } }
  d.cap = null; learnt(d, best.pos); return { ...sum, pos: best.pos, m: measure(d, best.pos, o.period, o.room), bad: d.check(best.pos), w: best.w, laps, seconds: (performance.now() - began) / 1000, first: told(first), rounds: sum?.rounds ?? 0, swaps: sum?.swaps ?? 0 };
}
function left(w, r) {                    // on each tile the wires that more than one net still wanted at the end, evened out over the tiles around
  const { W, C } = w.chip, seen = new Map(), m = new Float32Array(ROWS * 256); for (let i = 1; i < r.edges.length; i += 2) seen.set(r.edges[i], (seen.get(r.edges[i]) ?? 0) + 1);
  for (const [x, k] of seen) if (k > 1) { const u = x / W | 0; m[((u / C | 0) + 1) * 256 + u % C + 1] += k - 1; }
  for (const x of r.early) { const u = x / W | 0; m[((u / C | 0) + 1) * 256 + u % C + 1] += .4; }
  let o = m; for (const n of [4, 3]) for (const step of [256, 1]) { const q = new Float32Array(o.length); for (let i = 0; i < o.length; i++) { let t = 0; for (let k = -n; k <= n; k++) t += o[i + k * step] ?? 0; q[i] = t / (2 * n + 1); } o = q; } return o;
}

const plain = ({ price, ...m }) => m;
if (typeof document === 'undefined') onmessage = async ({ data }) => {
  try {
    if (data.type === 'load') {
      d = await load(data.base); g = await Swapper.make(d); pos = d.pos0.slice(); const c = d.crowding(pos); d.room = c.room;
      tell('ready', { gpu: g.name, m: plain(measure(d, pos, data.period, d.room)), room: d.room, movable: d.movable.length });
    } else if (data.type === 'stop') stop = true; else if (data.type === 'lost') { for (const p of helpers) p.onerror?.({ message: data.text }); }
    else if (data.type === 'wire' && !busy) {   // only the wires, for the placement as it is
      busy = true; stop = false; const w = await wire(d, data.pos, { seconds: data.seconds, period: data.period, stopped: () => stop, onTurn: (l) => tell('routing', { k: 0, rounds: 0, ...l, f: Math.min(1, l.s / data.seconds) }) }), r = shape(d, data.pos, w, data.name); busy = false; tell('wired', r);
    } else if (data.type === 'look') {      // what the page wants to know about one placement: time to spare of every cell, crowding, the slowest paths
      if (!busy) { d.reserve(data.shut, data.pos); learnt(d, data.pos); } const m = measure(d, data.pos, data.period, d.room), r = d.sta.run(data.pos, data.period), paths = [], seen = new Set();
      for (const e of r.ends) { const p = d.sta.path(e), k = p.hops[0].cell; if (seen.has(k)) continue; seen.add(k); paths.push(p); if (paths.length >= (data.paths ?? 40)) break; }
      const slack = d.sta.cell.slice(), map = d.crowding(data.pos, d.room).map; tell('look', { id: data.id, m: plain(m), bad: data.check ? d.check(data.pos) : [], slack, map, room: d.room, paths }, [slack.buffer, map.buffer]);
    }
    else if (data.type === 'run' && !busy) {
      busy = true; stop = false; d.reserve(data.o.shut, data.pos); if (data.o.more) moreWires(d, data.o.more); if (data.o.wide) wideNets(d, data.o.wide); learnt(d, data.pos); const calm = data.o.calm && !data.o.wires, room = calm ? data.o.calmRoom ?? CALM : d.room; if (calm) { d.cap = new Float32Array(ROWS * 256).fill(1); if (d.kept) for (let t = 0; t < d.cap.length; t++) if (d.kept[t]) d.cap[t] = 0.3;   /* what is kept empty is full of somebody else's wires: ours go around */ if (data.o.hot) for (let t = 0; t < d.cap.length; t++) d.cap[t] *= data.o.hot[t];   /* and where a routed placement was full (one number for each tile, row * 256 + column) */ d.over0 = undefined; measure(d, data.pos, data.o.period, room); }
      const zero = measure(d, d.pos0, data.o.period, room); let last = 0;
      const show = (f, p, m, b, s) => {
        const now = performance.now(), show = now - last > 180; if (show) last = now; const q = show ? p.slice() : null; tell('round', { f, pos: q, m: plain(m), best: plain(b), s }, q ? [q.buffer] : []);
      }, r = data.o.wires ? await together(d, g, new Hard(d), data.pos, { ...data.o, room: d.room, show }, tell, () => stop) : await optimise(d, g, new Hard(d), data.pos, { ...data.o, room, zero }, show, () => stop);
      if (calm) { d.cap = null; r.m = measure(d, r.pos, data.o.period, d.room); Object.assign(zero, measure(d, d.pos0, data.o.period, d.room)); }
      if (r.w) { r.wires = shape(d, r.pos, r.w, ''); delete r.w; }
      busy = false; tell('done', { ...r, m: plain(r.m), zero: plain(zero), stopped: stop }, [r.pos.buffer]);
    }
  } catch (e) { busy = false; tell('error', { text: String(e.message ?? e) }); }
};
