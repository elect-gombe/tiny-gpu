// One of the router's workers. Everything that all of them see lies in shared memory; what a search needs of its own is here.
const node = typeof self === 'undefined' || typeof process !== 'undefined' && process.versions?.node, own = node ? (await import('node:worker_threads')).parentPort : self;
let port = own; const send = (m) => port.postMessage(m); let S = null, T = null;
const CG = 16;

function setup(m) {                        // the tables of the chip, once
  S = m; const { W, ND, NT, ts, tl, pin, wires } = m, H = m.H, C = m.C;
  // per kind of tile and source: the ordinary wires dv[a..b), the inputs of cells dv[b..c)
  S.da = []; S.dv = []; for (let k = 0; k < NT; k++) { const a = new Int32Array(3 * m.NS), v = []; for (let s = 0; s < m.NS; s++) { const l = tl[k].subarray(ts[k][s], ts[k][s + 1]); a[3 * s] = v.length; for (const d of l) if (!pin[d]) v.push(d); a[3 * s + 1] = v.length; for (const d of l) if (pin[d]) v.push(d); a[3 * s + 2] = v.length; } S.da.push(a); S.dv.push(Int16Array.from(v)); }
  T = { g: new Float32Array(wires), prev: new Int32Array(wires), st: new Uint32Array(wires), tr: new Uint32Array(wires), dn: new Float32Array(wires), stamp: 0, net: 0, fr: new Float32Array(H + 16), fc: new Float32Array(C + 16), hk: new Float32Array(1 << 16), hx: new Int32Array(1 << 16), hn: 0, pops: 0, tree: new Int32Array(1 << 16), chain: new Int32Array(4096), out: new Int32Array(1 << 16) };
}

function push(k, x) { let i = T.hn++; if (i === T.hk.length) { const a = new Float32Array(2 * i), b = new Int32Array(2 * i); a.set(T.hk); b.set(T.hx); T.hk = a; T.hx = b; } const K = T.hk, X = T.hx; while (i) { const p = (i - 1) >> 2; if (K[p] <= k) break; K[i] = K[p]; X[i] = X[p]; i = p; } K[i] = k; X[i] = x; }
function pop() { const K = T.hk, X = T.hx, r = X[0], n = --T.hn, lk = K[n], lx = X[n]; let i = 0; for (;;) { const c = 4 * i + 1; if (c >= n) break; let m = c; const e = c + 4 < n ? c + 4 : n; for (let j = c + 1; j < e; j++) if (K[j] < K[m]) m = j; if (K[m] >= lk) break; K[i] = K[m]; X[i] = X[m]; i = m; } K[i] = lk; X[i] = lx; return r; }

function route(n, R) {                     // takes the net up and lays it again, sink after sink, each by the cheapest way from what is laid already
  const { W, C, H, ND, as, al, NS, tt, pin, cost, ns, odd, off, da, dv, FR, FC } = S, { occ, hist, src, s0, t0, tg, cr, box, eo, en, got, grow, pool, ctl } = R, { g, prev, st, tr, dn, fr, fc } = T;
  { const o = eo[n], k = en[n]; for (let i = 0; i < k; i++) Atomics.sub(occ, pool[o + 2 * i + 1], 1); en[n] = 0; }
  const from = src[n], me = ++T.net, gr = grow[n], pr = gr > 2 ? Math.min(R.pres, 3) : R.pres, M = 6 + gr * 6 + 3 * Math.min(20, R.wide[n]), r0 = Math.max(0, box[4 * n] - M), r1 = Math.min(H - 1, box[4 * n + 1] + M), c0 = Math.max(0, box[4 * n + 2] - M), c1 = Math.min(C - 1, box[4 * n + 3] + M), lim = R.lim << Math.min(gr, 3);
  let nt = 1, ne = 0, all = true; T.tree[0] = from; tr[from] = me; dn[from] = S.from[from % W];
  for (let q = s0[n]; q < s0[n + 1]; q++) {
    const si = R.sorted[q], ta = t0[si], tb = t0[si + 1], tile = Math.floor(tg[ta] / W), tR = tile / C | 0, tC = tile % C, c = gr > 3 ? 0 : gr > 1 ? cr[si] * .5 : cr[si], cq = 1 - c; got[si] = -1; const shove = R.push[si], pq = shove ? .05 : pr, hq = shove ? .05 : 1;
    let pinc = 1e9; for (let z = ta; z < tb; z++) { const w = tg[z] % W; pinc = Math.min(pinc, c * ns[w] + cq * cost[w]); }
    { const x = Math.min(c, 1) * CG, a = Math.min(CG - 1, x | 0), b = x - a, p = FR[a], u = FR[a + 1], p2 = FC[a], u2 = FC[a + 1]; for (let i = 0; i < H; i++) fr[i] = (1 - b) * p[i] + b * u[i]; for (let i = 0; i < C; i++) fc[i] = (1 - b) * p2[i] + b * u2[i]; }
    const left = (y, w, ur, uc) => {       // no way on from there can cost less than this
      if (w < ND && pin[w]) return 0; let b = 1e9;
      if (odd[y]) { if (as[y] === as[y + 1]) b = fr[Math.abs(ur - tR)] + fc[Math.abs(uc - tC)]; else for (let i = as[y]; i < as[y + 1]; i++) { const v = al[i] / NS | 0, k = fr[Math.abs((v / C | 0) - tR)] + fc[Math.abs(v % C - tC)]; if (k < b) b = k; } }
      else for (let i = 13 * w, e = i + 2 * off[i], j = i + 1; j < e; j += 2) { const a = Math.abs(ur + off[j] - tR), z = Math.abs(uc + off[j + 1] - tC); if (a < H && z < C) { const k = fr[a] + fc[z]; if (k < b) b = k; } }
      return b + pinc;
    };
    for (let go = 0; go < 2; go++) {
      T.hn = 0; const s2 = T.stamp += 2; let near = false; const seed = (x) => { const a = c * dn[x], u = x / W | 0; st[x] = s2; g[x] = a; prev[x] = -1; push(a + left(x, x % W, u / C | 0, u % C), x); };
      if (!go && nt > 40 && c < .2) for (let r = 6; r <= 24 && !near; r *= 2) for (let i = 0; i < nt; i++) { const x = T.tree[i], u = x / W | 0; if (Math.abs((u / C | 0) - tR) <= r && Math.abs(u % C - tC) <= r) { if (st[x] !== s2) seed(x); near = true; } }
      if (!near) for (let i = 0; i < nt; i++) seed(T.tree[i]);
      let hit = -1, cnt = 0;
      while (T.hn) {
        const x = pop(); if (st[x] & 1) continue; st[x] |= 1; cnt++; const w = x % W; if (w < ND && pin[w]) { hit = x; break; } const g0 = g[x], a = as[x], b = as[x + 1];
        for (let i = a, e = b > a ? b : a + 1; i < e; i++) {
          let u, s; if (b > a) { const v = al[i]; u = v / NS | 0; s = v - u * NS; } else { u = (x - w) / W; s = w; }
          const ur = u / C | 0, uc = u - ur * C; if (ur < r0 || ur > r1 || uc < c0 || uc > c1) continue; const k = tt[u], D = da[k], v = dv[k], o0 = u * W, s3 = 3 * s, put = u === tile ? D[s3 + 2] : D[s3 + 1], mid = D[s3 + 1];
          for (let z = D[s3]; z < put; z++) {
            const d = v[z], y = o0 + d; if (z >= mid) { let ok = false; for (let j = ta; j < tb; j++) if (tg[j] === y) ok = true; if (!ok) continue; }
            const bs = st[y]; if (bs === s2 + 1 || tr[y] === me) continue; const h = hist[y] * hq + (R.shut[y] ? 6 : 0), g2 = g0 + c * ns[d] + cq * (cost[d] + h) * (1 + pq * occ[y]);   // (shoving: straight through, whoever is there has to go)
            if (bs === s2 && g[y] <= g2) continue; st[y] = s2; g[y] = g2; prev[y] = x; push(g2 + left(y, d, ur, uc), y);
          }
        }
        if (cnt > lim) break;
      }
      T.pops += cnt; if (hit < 0) { if (!go && near) continue; all = false; break; }
      got[si] = hit; let k = 0, x = hit; for (; prev[x] >= 0; x = prev[x]) T.chain[k++] = x;
      while (k--) {
        const y = T.chain[k]; dn[y] = dn[x] + ns[y % W]; tr[y] = me; if (2 * ne + 2 > T.out.length) { const z = new Int32Array(2 * T.out.length); z.set(T.out); T.out = z; } T.out[2 * ne] = x; T.out[2 * ne++ + 1] = y;
        if (!pin[y % W]) { if (nt === T.tree.length) { const z = new Int32Array(2 * nt); z.set(T.tree); T.tree = z; } T.tree[nt++] = y; } Atomics.add(occ, y, 1); x = y;
      }
      R.took[si] = dn[hit]; break;
    }
  }
  if (!all && gr < 8) grow[n]++;
  const o = Atomics.add(ctl, 1, 2 * ne); if (o + 2 * ne > pool.length) { Atomics.store(ctl, 2, 1); return; } pool.set(T.out.subarray(0, 2 * ne), o); eo[n] = o; en[n] = ne;
}

let R = null;
async function on(m) {
  if (m.setup) { setup(m.setup); send({ ready: 1 }); } else if (m.nets) { R = m.nets; if (T.stamp > 3e9 || T.net > 3e9) { T.st.fill(0); T.tr.fill(0); T.stamp = T.net = 0; } send({ ready: 1 }); }
  else if (m.turn) {                       // its own part first, then what is left of the others'
    const { use, me, pres } = m.turn, { part, todo, ctl } = R; R.pres = pres; T.pops = 0; const p0 = performance.now();
    if (me < use) { for (;;) { const i = Atomics.add(part, 3 * use, 1); if (i >= part[3 * use + 1]) break; route(todo[i], R); } for (let q = 0; q < use; q++) { const p = (me + q) % use; for (;;) { const i = Atomics.add(part, 3 * p, 1); if (i >= part[3 * p + 1] || ctl[2]) break; route(todo[i], R); } } }
    send({ done: 1, pops: T.pops, ms: performance.now() - p0 });
  } else if (m.count) {                    // what is shared, and dearer for that
    const { from, to, n0, n1, it, few } = m.count, { occ, hist, got, s0, en, eo, pool } = R, { W, cost } = S; let over = 0, used = 0, bad = 0; const f = few ? 1.5 : .35 * (1 + Math.min(3, Math.max(0, it - 10) * .3)), again = [];
    for (let x = from; x < to; x++) { const o = occ[x]; if (o) { used++; if (o > 1) { over++; hist[x] += f * cost[x % W] * (o - 1); } } }
    for (let n = n0; n < n1; n++) { let b = false; for (let s = s0[n]; s < s0[n + 1]; s++) if (got[R.sorted[s]] < 0) { bad++; b = true; } if (!b) for (let i = 0, o = eo[n]; i < en[n]; i++) if (occ[pool[o + 2 * i + 1]] > 1) { b = true; break; } if (b) again.push(n); }
    send({ over, used, bad, again });
  }
}
if (node) port.on('message', on); else self.onmessage = (e) => { if (e.data.port) { port = e.data.port; port.onmessage = (q) => on(q.data); send({ up: 1 }); } else on(e.data); };   // port: work for another worker, which cannot start one itself in every browser
send({ up: 1 });
