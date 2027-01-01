// The swaps, on the graphics card (WebGPU). Each step draws many swaps at once, counts what each would change, and carries out those that are taken
// and share no tile and no net with another: so what was counted is what happens. Only the limits every WebGPU device has are used.
// A tile that moves whole takes along those that a carry chain or a wide multiplexer ties to it, up to WIDE side by side.
import { ROWS, PLACES } from './core.js';
const TILES = PLACES >> 3, CLAIM = 32, MAX = 16384, WIDE = 12;

const code = (o) => /* wgsl */`
struct U { seed: u32, step: u32, cnt: u32, n: u32,  T: f32, kt: f32, kc: f32, radius: i32,  y0: i32, y1: i32, x0: i32, x1: i32,  parts: u32, pull: f32, nm: u32, kh: f32 }
@group(0) @binding(0) var<uniform> u: U;
@group(0) @binding(1) var<storage, read> S: array<u32>;
@group(0) @binding(2) var<storage, read> F: array<f32>;
@group(0) @binding(3) var<storage, read> C: array<u32>;
@group(0) @binding(4) var<storage, read_write> pos: array<u32>;
@group(0) @binding(5) var<storage, read_write> occ: array<vec4<i32>>;
@group(0) @binding(6) var<storage, read_write> claim: array<atomic<u32>>;
@group(0) @binding(7) var<storage, read_write> prop: array<vec4<u32>>;
@group(0) @binding(8) var<storage, read_write> stat: array<atomic<u32>>;
const NP0 = ${o.np0}u; const NPIN = ${o.npin}u; const CN0 = ${o.cn0}u; const CN = ${o.cn}u; const CTL = ${o.ctl}u; const PART = ${o.part}u; const MOV = ${o.mov}u;
const PRICE = ${o.price}u; const PAIR = ${o.pair}u; const TILES = ${TILES}u; const WIDE = ${WIDE}u;
var<private> rs: u32;
var<private> P: u32;
var<private> Q: u32;
var<private> W: u32;                    // slots that change places: 1, 2, 4, or whole tiles, 8 each
fn rnd() -> u32 { rs = rs * 747796405u + 2891336453u; let w = ((rs >> ((rs >> 28u) + 4u)) ^ rs) * 277803737u; return (w >> 22u) ^ w; }
fn rf() -> f32 { return f32(rnd() >> 8u) / 16777216.; }
fn to(p: u32) -> u32 { if (p - P < W) { return Q + (p - P); } if (p - Q < W) { return P + (p - Q); } return p; }
fn moves(p: u32) -> bool { return p - P < W || p - Q < W; }
fn box(q: f32, y0: i32, y1: i32, x0: i32, x1: i32) -> f32 {
  let l = f32(y1 - y0 + x1 - x0); if (l == 0.) { return 0.; }
  let a = PRICE + u32(y0 * 257 + x0); let b = PRICE + u32(y0 * 257 + x1 + 1); let c = PRICE + u32((y1 + 1) * 257 + x0); let d = PRICE + u32((y1 + 1) * 257 + x1 + 1);
  let s = max(0., F[d] - F[b] - F[c] + F[a]);
  return q * (l + u.kc * (l + 1.) * s / f32((y1 - y0 + 1) * (x1 - x0 + 1)));
}
fn net(n: u32, me: u32) -> f32 {          // what the swap does to this net; 0 if a cell with a lower number that moves too has it
  let e = S[NP0 + n + 1u]; var a = vec4<i32>(999, -1, 999, -1); var b = a;
  for (var k = S[NP0 + n]; k < e; k++) {
    let c = S[NPIN + k]; let p = pos[c]; if (c < me && moves(p)) { return 0.; }
    let y = i32(p >> 11u); let x = i32((p >> 3u) & 255u); let r = to(p); let v = i32(r >> 11u); let w = i32((r >> 3u) & 255u);
    a = vec4(min(a.x, y), max(a.y, y), min(a.z, x), max(a.w, x)); b = vec4(min(b.x, v), max(b.y, v), min(b.z, w), max(b.w, w));
  }
  let q = F[n]; return box(q, b.x, b.y, b.z, b.w) - box(q, a.x, a.y, a.z, a.w);
}
fn dist(p: u32, r: u32) -> f32 { return f32(abs(i32(p >> 11u) - i32(r >> 11u)) + abs(i32((p >> 3u) & 255u) - i32((r >> 3u) & 255u))); }
fn wire(l: f32) -> f32 {
  return select(select(0.3 + 0.053 * l, 0.2 + 0.05 * l, l < 3.), 0.1, l == 0.);
}
fn cell(c: u32) -> f32 {
  var d = 0.; let e = S[CN0 + c + 1u];
  for (var k = S[CN0 + c]; k < e; k++) { d += net(S[CN + k], c); }
  let p = pos[c]; let r = to(p); let f = C[c + 1u]; var t = 0.; var h = 0.;
  for (var k = C[c]; k < f; k++) {
    let v = C[PAIR + 2u * k]; let o = v & 0xffffffu; let far = f32(v >> 24u); let s = pos[o]; if (o < c && moves(s)) { continue; }
    let a = dist(p, s); let b = dist(r, to(s)); t += bitcast<f32>(C[PAIR + 2u * k + 1u]) * (wire(b) - wire(a)); h += max(0., b - far) - max(0., a - far);
  }
  return d + u.kt * t + u.kh * h;
}
fn regAfter(z: u32) -> i32 { let r = to(z); return occ[r].y; }   // (a swap is its own way back)
fn zones(dst: u32) -> bool {
  for (var k = 0u; k < W; k++) {
    let f = regAfter(dst + k); if (f < 0) { continue; }
    let s = (dst + k) & 7u; let t = (dst + k) & ~7u; let a = select(s & 6u, 4u, s > 3u); let n = select(2u, 4u, s > 3u);
    for (var z = a; z < a + n; z++) { let g = regAfter(t + z); if (g >= 0 && S[CTL + u32(g)] != S[CTL + u32(f)]) { return false; } }
  }
  return true;
}
fn open(b: u32) -> bool {
  let y = i32(b >> 11u); let x = i32((b >> 3u) & 255u); if (y < u.y0 || y > u.y1 || x < u.x0 || x + i32(max(W, 8u) / 8u) - 1 > u.x1) { return false; }
  if (W >= 8u && ((occ[b].w & 256) != 0 || (occ[b + W - 8u].w & 512) != 0)) { return false; }   // no chain is cut
  for (var k = 0u; k < W; k++) {
    let o = occ[b + k]; if (W < 8u && (o.w & 1) == 0) { return false; } if (W >= 8u && ((o.w >> 4u) & 15) == 0) { return false; }
    for (var l = 0; l < 3; l++) { if (o[l] >= 0 && ((u.parts >> S[PART + u32(o[l])]) & 1u) == 0u) { return false; } }
  }
  return true;
}
@compute @workgroup_size(64) fn draw(@builtin(global_invocation_id) g: vec3<u32>) {
  let id = g.x; if (id >= u.n) { return; }
  prop[id] = vec4<u32>(0u); W = u.cnt; rs = u.seed ^ (id * 2654435769u); rnd(); rnd();
  let i = S[MOV + rnd() % u.nm]; let at = pos[i]; P = at & ~(W - 1u);
  if (W == 8u) {
    for (var k = 0u; k < WIDE && (occ[P].w & 256) != 0; k++) { P -= 8u; }
    for (var k = 1u; k < WIDE && (occ[P + W - 8u].w & 512) != 0; k++) { W += 8u; }
  }
  Q = P; if (!open(P)) { return; }
  var ok = false;
  for (var t = 0; t < 10 && !ok; t++) {
    var c = at; var r = u.radius;
    if (rf() < u.pull) { let a = S[CN0 + i]; let n = S[CN0 + i + 1u] - a; if (n > 0u) { let e = S[CN + a + rnd() % n]; let b = S[NP0 + e]; c = pos[S[NPIN + b + rnd() % (S[NP0 + e + 1u] - b)]]; r = min(r, 4); } }
    let y = i32(c >> 11u) + i32(rnd() % u32(2 * r + 1)) - r; let x = i32((c >> 3u) & 255u) + i32(rnd() % u32(2 * r + 1)) - r;
    if (y < 0 || y >= ${ROWS} || x < 0 || x > 255) { continue; }
    var s = select((rnd() & 7u) & ~(W - 1u), 0u, W >= 8u); if (W == 4u) { s = P & 4u; }
    Q = (u32(y) << 11u) | (u32(x) << 3u) | s; if (Q == P || (W > 8u && (P - Q < W || Q - P < W)) || !open(Q)) { continue; }
    if (W >= 8u) { ok = true; for (var k = 0u; k < W; k += 8u) { ok = ok && ((occ[P + k].w ^ occ[Q + k].w) & 240) == 0; } } else { ok = W == 4u || (zones(P) && zones(Q)); }
  }
  if (!ok) { return; }
  atomicAdd(&stat[0], 1u);
  var d = 0.;
  for (var k = 0u; k < 2u * W; k++) { let o = occ[select(P + k, Q + k - W, k >= W)]; for (var l = 0; l < 3; l++) { if (o[l] >= 0) { d += cell(u32(o[l])); } } }
  if (d > 0. && rf() >= exp(-d / u.T)) { return; }
  if (d == 0. && rf() > .3) { return; }
  atomicAdd(&stat[1], 1u); prop[id] = vec4<u32>(P, Q, W, bitcast<u32>(d));
  let key = (u.step << 14u) | (id ^ (u.seed & 16383u));
  for (var k = 0u; k < W; k += 8u) { atomicMax(&claim[(P + k) >> 3u], key); atomicMax(&claim[(Q + k) >> 3u], key); }
  for (var k = 0u; k < 2u * W; k++) { let o = occ[select(P + k, Q + k - W, k >= W)]; for (var l = 0; l < 3; l++) { if (o[l] >= 0) {
    let c = u32(o[l]); let e = S[CN0 + c + 1u]; for (var j = S[CN0 + c]; j < e; j++) { let n = S[CN + j]; if (S[NP0 + n + 1u] - S[NP0 + n] <= ${CLAIM}u) { atomicMax(&claim[TILES + n], key); } }
  } } }
}
@compute @workgroup_size(64) fn carry(@builtin(global_invocation_id) g: vec3<u32>) {
  let id = g.x; if (id >= u.n) { return; } let m = prop[id]; if (m.z == 0u) { return; }
  P = m.x; Q = m.y; W = m.z; let key = (u.step << 14u) | (id ^ (u.seed & 16383u));
  for (var k = 0u; k < W; k += 8u) { if (atomicLoad(&claim[(P + k) >> 3u]) != key || atomicLoad(&claim[(Q + k) >> 3u]) != key) { return; } }
  for (var k = 0u; k < 2u * W; k++) { let o = occ[select(P + k, Q + k - W, k >= W)]; for (var l = 0; l < 3; l++) { if (o[l] >= 0) {
    let c = u32(o[l]); let e = S[CN0 + c + 1u]; for (var j = S[CN0 + c]; j < e; j++) { let n = S[CN + j]; if (S[NP0 + n + 1u] - S[NP0 + n] <= ${CLAIM}u && atomicLoad(&claim[TILES + n]) != key) { return; } }
  } } }
  for (var k = 0u; k < W; k++) {
    let a = occ[P + k]; let b = occ[Q + k];
    occ[P + k] = vec4<i32>(b.xyz, select(b.w, a.w, W < 8u)); occ[Q + k] = vec4<i32>(a.xyz, select(a.w, b.w, W < 8u));   // the flags belong to the tile: they go along only if the whole of it moves
    for (var l = 0; l < 3; l++) { if (a[l] >= 0) { pos[u32(a[l])] = Q + k; } if (b[l] >= 0) { pos[u32(b[l])] = P + k; } }
  }
  atomicAdd(&stat[2], 1u); if (W > 8u) { atomicAdd(&stat[3], 1u); }
}`;

export class Swapper {
  static async make(d) {
    const ad = await navigator.gpu?.requestAdapter({ powerPreference: 'high-performance' });
    if (!ad) throw new Error('このブラウザではWebGPUが使えません（Chrome / Edge、またはmacOS 26以降のSafariで開いてください）');
    const dev = await ad.requestDevice(), s = new Swapper(); s.dev = dev; s.d = d; s.name = [ad.info?.vendor, ad.info?.architecture].filter(Boolean).join(' ');
    dev.lost.then((i) => { s.lost = i.message || 'GPUの処理が止まりました'; });
    const { a, N, M } = d, parts = { np0: a.np0, npin: a.npin, cn0: d.cn0, cn: d.cn, ctl: a.ctl, part: a.part, mov: d.movable }, o = {}; let n = 0;
    for (const [k, v] of Object.entries(parts)) { o[k] = n; n += v.length; }
    const all = new Uint32Array(n); for (const [k, v] of Object.entries(parts)) all.set(v, o[k]);
    o.price = M; o.pair = N + 1; s.M = M;
    const B = GPUBufferUsage, buf = (size, usage) => dev.createBuffer({ size, usage: usage | B.COPY_DST });
    s.b = { S: buf(all.byteLength, B.STORAGE), F: buf(4 * (M + (ROWS + 1) * 257), B.STORAGE), C: buf(4 * (N + 1 + 4 * d.C), B.STORAGE), pos: buf(4 * N, B.STORAGE | B.COPY_SRC), occ: buf(16 * PLACES, B.STORAGE),
      claim: buf(4 * (TILES + M), B.STORAGE), prop: buf(16 * MAX, B.STORAGE | B.COPY_SRC), stat: buf(16, B.STORAGE | B.COPY_SRC) };
    s.U = buf(256 * 256, B.UNIFORM); s.out = dev.createBuffer({ size: 4 * N + 16, usage: B.MAP_READ | B.COPY_DST });
    dev.queue.writeBuffer(s.b.S, 0, all); dev.queue.writeBuffer(s.b.F, 0, d.q);
    const V = GPUShaderStage.COMPUTE, layout = dev.createBindGroupLayout({ entries: [{ binding: 0, visibility: V, buffer: { type: 'uniform', hasDynamicOffset: true, minBindingSize: 64 } },
      ...Object.keys(s.b).map((_, k) => ({ binding: k + 1, visibility: V, buffer: { type: k < 3 ? 'read-only-storage' : 'storage' } }))] });
    s.group = dev.createBindGroup({ layout, entries: [{ binding: 0, resource: { buffer: s.U, size: 64 } }, ...Object.values(s.b).map((buffer, k) => ({ binding: k + 1, resource: { buffer } }))] });
    const module = dev.createShaderModule({ code: code(o) }), info = await module.getCompilationInfo();
    const err = info.messages.filter((m) => m.type === 'error'); if (err.length) throw new Error('WGSL ' + err.map((m) => `${m.lineNum}: ${m.message}`).join('\n'));
    const pl = dev.createPipelineLayout({ bindGroupLayouts: [layout] });
    [s.draw, s.carry] = await Promise.all(['draw', 'carry'].map((entryPoint) => dev.createComputePipelineAsync({ layout: pl, compute: { module, entryPoint } })));
    s.step = 0; s.part = o.part; return s;
  }
  pins(list = []) { const p = Uint32Array.from(this.d.a.part); for (const i of list) p[i] = 31; this.dev.queue.writeBuffer(this.b.S, 4 * this.part, p); }  // (part 31 is never asked for)
  place(pos) { this.dev.queue.writeBuffer(this.b.pos, 0, pos); this.dev.queue.writeBuffer(this.b.occ, 0, this.d.occupancy(pos)); }
  prices(p) { this.dev.queue.writeBuffer(this.b.F, 4 * this.M, p); }
  pulls(w, far, both = false) {            // only the connections with a pull, by cell. The least pull of a net with many ends holds its loads, not the cell that
                                           // drives them: two thousand of them would nail it to the middle of the chip, however late its own path is (both: for the test of the counting)
    const { a, N, C, slope, least } = this.d, n0 = new Uint32Array(N + 1); let n = 0;
    for (let j = 0; j < C; j++) if (w[j] || far[j] < 255) { n0[a.ca[j] + 1]++; n0[a.cb[j] + 1]++; n++; }
    for (let i = 0; i < N; i++) n0[i + 1] += n0[i];
    const f = n0.slice(), u = new Uint32Array(4 * n), v = new Float32Array(u.buffer);
    for (let j = 0; j < C; j++) if (w[j] || far[j] < 255) { const p = a.ca[j], q = a.cb[j], l = far[j] << 24, x = w[j] * slope[j]; let k = 2 * f[p]++; u[k] = q | l; v[k + 1] = both || !least[j] || w[j] > least[j] ? x : 0; k = 2 * f[q]++; u[k] = p | l; v[k + 1] = x; }
    this.dev.queue.writeBuffer(this.b.C, 0, n0); if (n) this.dev.queue.writeBuffer(this.b.C, 4 * (N + 1), u);
    return n;
  }
  run(steps, o) {                        // steps: how many slots change places in each (1, 2, 4, 8)
    const { dev } = this, u = new ArrayBuffer(256 * steps.length), n = o.n ?? 8192;
    if (this.step + steps.length >= 1 << 18) { const e = dev.createCommandEncoder(); e.clearBuffer(this.b.claim); dev.queue.submit([e.finish()]); this.step = 0; }
    steps.forEach((cnt, k) => {
      const i = new Uint32Array(u, 256 * k, 16), f = new Float32Array(u, 256 * k, 16), s = new Int32Array(u, 256 * k, 16), num = Math.min(MAX, cnt === 8 ? n >> 2 : cnt === 1 ? n : n >> 1);
      i[0] = Math.random() * 2 ** 32; i[1] = ++this.step; i[2] = cnt; i[3] = num; f[4] = o.T; f[5] = o.kt; f[6] = o.kc; s[7] = o.radius; s.set(o.region ?? [0, 110, 0, 255], 8); i[12] = o.parts ?? 255; f[13] = o.pull; i[14] = this.d.movable.length;
      f[15] = o.kh;
    });
    dev.queue.writeBuffer(this.U, 0, u);
    const e = dev.createCommandEncoder(), p = e.beginComputePass();
    steps.forEach((_, k) => { const w = Math.ceil(new Uint32Array(u, 256 * k, 4)[3] / 64); p.setBindGroup(0, this.group, [256 * k]); p.setPipeline(this.draw); p.dispatchWorkgroups(w); p.setPipeline(this.carry); p.dispatchWorkgroups(w); });
    p.end(); dev.queue.submit([e.finish()]); return dev.queue.onSubmittedWorkDone();
  }
  async read() {
    if (this.lost) throw new Error(this.lost);
    const e = this.dev.createCommandEncoder(), n = 4 * this.d.N; e.copyBufferToBuffer(this.b.pos, 0, this.out, 0, n); e.copyBufferToBuffer(this.b.stat, 0, this.out, n, 16); e.clearBuffer(this.b.stat); this.dev.queue.submit([e.finish()]);
    await this.out.mapAsync(GPUMapMode.READ); const r = this.out.getMappedRange().slice(0); this.out.unmap();
    const s = new Uint32Array(r, n, 4); return { pos: new Uint32Array(r, 0, this.d.N), drawn: s[0], taken: s[1], done: s[2], wide: s[3] };
  }
}
