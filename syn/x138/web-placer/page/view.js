// The chip, drawn with WebGL 2: every cell is one rectangle whose place is worked out on the card, so 129,000 of them can glide from one placement to the next.
import { ROWS, COLS, BSRAM, DSP, MUX, FF, RAM, FIXED, rowOf, colOf } from './core.js';

const CELL = `#version 300 es
layout(location=0) in vec2 q; layout(location=1) in uint a; layout(location=2) in uint b; layout(location=3) in uint k; layout(location=4) in vec4 c; layout(location=5) in uint wide;
uniform vec3 cam; uniform vec2 size; uniform float mixt; out vec4 col;
vec4 rect(uint p) {
  float y = float(p >> 11u), x = float((p >> 3u) & 255u); uint s = p & 7u; float gap = cam.z > 16. ? .03 : 0., m = cam.z > 16. ? .06 : 0.;
  if (k == ${BSRAM}u) return vec4(x + m, y + m, 3. - 2. * m, 1. - 2. * m);
  if (k == ${DSP}u) return s == 0u ? vec4(x + m, y + m, 3. + 3. * float(wide) - 2. * m, 1. - 2. * m) : vec4(x + (s == 2u ? 1.5 : 0.) + m, y + m, 1.5 - 2. * m, 1. - 2. * m);
  if (k == ${FIXED}u) return vec4(x + .2, y + .2, .6, .6);
  float u = (1. - 2. * m) / 4.; vec2 o = vec2(x + m, y + m);
  if (k == ${RAM}u) return vec4(o, 4. * u, 3. * u - gap);
  float cx = float(s & 1u) * 2. * u, cy = float(s >> 1u) * u;
  if (k == ${FF}u) return vec4(o + vec2(cx + u + gap * .5, cy), u - gap * 1.5, u - gap);
  if (k == ${MUX}u) return vec4(o + vec2(cx + u * .78, cy + u * .1), u * .3, u * .55);
  return vec4(o + vec2(cx, cy), u - gap * .5, u - gap);
}
void main() { vec4 r = mix(rect(a), rect(b), mixt); vec2 w = max(r.zw, vec2(1.1 / cam.z)); vec2 p = (r.xy + q * w) * cam.z + cam.xy; gl_Position = vec4(p / size * vec2(2, -2) + vec2(-1, 1), 0, 1); col = c; if (c.a == 0.) gl_Position = vec4(2, 2, 2, 1); }`;
const FLAT = `#version 300 es
precision mediump float; in vec4 col; out vec4 o; void main() { o = vec4(col.rgb * col.a, col.a); }`;
const GRID = `#version 300 es
layout(location=0) in vec2 q; uniform vec3 cam; uniform vec2 size; out vec2 t; void main() { t = q * vec2(${COLS}., ${ROWS}.); vec2 p = t * cam.z + cam.xy; gl_Position = vec4(p / size * vec2(2, -2) + vec2(-1, 1), 0, 1); }`;
const GRIDF = `#version 300 es
precision highp float; in vec2 t; uniform vec3 cam; uniform sampler2D heat; uniform float hot; out vec4 o;
void main() {
  vec2 i = floor(t), f = fract(t); vec3 c = vec3(.105, .128, .132); if (mod(i.y, 9.) == 1.) c = vec3(.085, .10, .104); if (i.x < 3. || i.x > 180. || i.y < 3. || i.y > 108.) c = vec3(.07, .083, .086);
  if (hot > .5) { float v = texelFetch(heat, ivec2(i), 0).r; vec3 a = vec3(.125, .145, .15), b = vec3(.09, .39, .75), d = vec3(.80, .89, .99); c = v < .5 ? mix(a, b, v * 2.) : mix(b, d, v * 2. - 1.); }
  float l = clamp((cam.z - 10.) / 14., 0., 1.) * .5; vec2 e = step(f, vec2(1. / cam.z)); c = mix(c, c * 1.7 + .03, max(e.x, e.y) * l); o = vec4(c, 1);
}`;
const LINE = `#version 300 es
layout(location=0) in vec2 q; layout(location=1) in vec4 p; layout(location=2) in vec4 c; layout(location=3) in float w; uniform vec3 cam; uniform vec2 size; uniform float unit, fade; out vec4 col;
void main() { vec2 a = p.xy * unit * cam.z + cam.xy, b = p.zw * unit * cam.z + cam.xy, d = b - a; float l = max(length(d), .001); d /= l; vec2 n = vec2(-d.y, d.x) * w * .5, r = mix(a - d * w * .3, b + d * w * .3, q.x) + n * (q.y * 2. - 1.); gl_Position = vec4(r / size * vec2(2, -2) + vec2(-1, 1), 0, 1); col = vec4(c.rgb, c.a * fade); if (c.a == 0.) gl_Position = vec4(2, 2, 2, 1); }`;

export class View {
  constructor(canvas, d) {
    this.canvas = canvas; this.d = d; const g = this.g = canvas.getContext('webgl2', { antialias: true, premultipliedAlpha: true }); if (!g) throw new Error('WebGL 2が使えません');
    const prog = (v, f) => { const p = g.createProgram(); for (const [t, s] of [[g.VERTEX_SHADER, v], [g.FRAGMENT_SHADER, f]]) { const h = g.createShader(t); g.shaderSource(h, s); g.compileShader(h); if (!g.getShaderParameter(h, g.COMPILE_STATUS)) throw new Error(g.getShaderInfoLog(h)); g.attachShader(p, h); } g.linkProgram(p); return { p, u: new Proxy({}, { get: (_, n) => g.getUniformLocation(p, n) }) }; };
    this.pc = prog(CELL, FLAT); this.pg = prog(GRID, GRIDF); this.pl = prog(LINE, FLAT);
    const buf = (data, usage = g.DYNAMIC_DRAW) => { const b = g.createBuffer(); g.bindBuffer(g.ARRAY_BUFFER, b); g.bufferData(g.ARRAY_BUFFER, data, usage); return b; };
    const quad = buf(new Float32Array([0, 0, 1, 0, 0, 1, 1, 1]), g.STATIC_DRAW), N = d.N;
    this.b0 = buf(d.pos0); this.b1 = buf(d.pos0); this.kind = buf(Uint8Array.from(d.a.kind), g.STATIC_DRAW); this.wide = buf(Uint8Array.from(d.a.typ, (t) => +(t === d.wide)), g.STATIC_DRAW); this.col = buf(new Uint8Array(4 * N)); this.lb = buf(new Float32Array(4)); this.lc = buf(new Uint8Array(4)); this.lw = buf(new Float32Array(1));
    const vao = (f) => { const v = g.createVertexArray(); g.bindVertexArray(v); g.bindBuffer(g.ARRAY_BUFFER, quad); g.enableVertexAttribArray(0); g.vertexAttribPointer(0, 2, g.FLOAT, false, 0, 0); f(); g.bindVertexArray(null); return v; };
    const at = (i, b, set) => { g.bindBuffer(g.ARRAY_BUFFER, b); g.enableVertexAttribArray(i); set(i); g.vertexAttribDivisor(i, 1); };
    this.vc = vao(() => { at(1, this.b0, (i) => g.vertexAttribIPointer(i, 1, g.UNSIGNED_INT, 0, 0)); at(2, this.b1, (i) => g.vertexAttribIPointer(i, 1, g.UNSIGNED_INT, 0, 0)); at(3, this.kind, (i) => g.vertexAttribIPointer(i, 1, g.UNSIGNED_BYTE, 0, 0)); at(4, this.col, (i) => g.vertexAttribPointer(i, 4, g.UNSIGNED_BYTE, true, 0, 0)); at(5, this.wide, (i) => g.vertexAttribIPointer(i, 1, g.UNSIGNED_BYTE, 0, 0)); });
    this.vl = vao(() => { at(1, this.lb, (i) => g.vertexAttribPointer(i, 4, g.FLOAT, false, 0, 0)); at(2, this.lc, (i) => g.vertexAttribPointer(i, 4, g.UNSIGNED_BYTE, true, 0, 0)); at(3, this.lw, (i) => g.vertexAttribPointer(i, 1, g.FLOAT, false, 0, 0)); });
    this.rb = buf(new Uint16Array(4), g.STATIC_DRAW); this.rc = buf(new Uint8Array(4)); this.ways = 0; this.fade = 0; this.db = buf(new Uint16Array(4), g.STATIC_DRAW); this.dn = 0; this.dfade = 0;
    this.vd = vao(() => { at(1, this.db, (i) => g.vertexAttribPointer(i, 4, g.UNSIGNED_SHORT, false, 0, 0)); });
    this.vr = vao(() => { at(1, this.rb, (i) => g.vertexAttribPointer(i, 4, g.UNSIGNED_SHORT, false, 0, 0)); at(2, this.rc, (i) => g.vertexAttribPointer(i, 4, g.UNSIGNED_BYTE, true, 0, 0)); });
    this.vg = vao(() => {}); this.tex = g.createTexture(); this.heat(new Float32Array(ROWS * 256), 1); this.hot = false; this.lines = 0; this.from = d.pos0; this.to = d.pos0; this.t0 = -1e9; this.ms = 1; this.cam = { x: 0, y: 0, z: 5 };
  }
  size() { const c = this.canvas, r = devicePixelRatio || 1, w = Math.max(1, Math.round(c.clientWidth * r)), h = Math.max(1, Math.round(c.clientHeight * r)); if (c.width !== w || c.height !== h) { c.width = w; c.height = h; return true; } return false; }
  fit(y0 = 0, x0 = 0, y1 = ROWS, x1 = COLS, pad = [56, 16, 76, 16], max = 90) { const W = this.canvas.clientWidth, H = this.canvas.clientHeight, w = W - pad[1] - pad[3], h = H - pad[0] - pad[2], z = Math.min(max, w / (x1 - x0), h / (y1 - y0)); this.cam = { z, x: pad[3] + (w - (x1 - x0) * z) / 2 - x0 * z, y: pad[0] + (h - (y1 - y0) * z) / 2 - y0 * z }; }
  put(b, data) { const g = this.g; g.bindBuffer(g.ARRAY_BUFFER, b); g.bufferData(g.ARRAY_BUFFER, data, g.DYNAMIC_DRAW); }
  place(pos, ms = 0) { this.put(this.b0, this.to); this.put(this.b1, pos); this.from = this.to; this.to = pos; this.t0 = performance.now(); this.ms = ms; }
  colour(u8) { this.put(this.col, u8); }
  heat(map, top) { const g = this.g, u = new Uint8Array(COLS * ROWS); for (let y = 0; y < ROWS; y++) for (let x = 0; x < COLS; x++) u[y * COLS + x] = Math.min(255, 255 * map[y * 256 + x] / top); g.bindTexture(g.TEXTURE_2D, this.tex); g.pixelStorei(g.UNPACK_ALIGNMENT, 1); g.texImage2D(g.TEXTURE_2D, 0, g.R8, COLS, ROWS, 0, g.RED, g.UNSIGNED_BYTE, u); g.texParameteri(g.TEXTURE_2D, g.TEXTURE_MIN_FILTER, g.NEAREST); g.texParameteri(g.TEXTURE_2D, g.TEXTURE_MAG_FILTER, g.NEAREST); }
  wire(list, below) { this.below = below; const n = list.length, p = new Float32Array(4 * n), c = new Uint8Array(4 * n), w = new Float32Array(n), r = devicePixelRatio || 1; list.forEach((l, i) => { p.set(l.p, 4 * i); c.set(l.c, 4 * i); w[i] = l.w * r; }); this.put(this.lb, p); this.put(this.lc, c); this.put(this.lw, w); this.lines = n; }
  routes(seg, colour) { if (seg && this.seg !== seg) { this.put(this.rb, seg); this.seg = seg; } if (colour) this.put(this.rc, colour); this.ways = colour ? colour.length / 4 : 0; }   // the routed wires: one colour a line, 0 for not shown
  ddr(seg) { if (this.dseg !== seg) { this.put(this.db, seg); this.dseg = seg; } this.dn = seg.length / 4; }   // the controller's wires, all in one colour
  mid(i, pos = this.to) {                 // the middle of a cell's rectangle, in tiles (as in the shader)
    const p = pos[i], k = this.d.a.kind[i], y = rowOf(p), x = colOf(p), s = p & 7; if (k === BSRAM) return [x + 1.5, y + 0.5]; if (k === DSP) return [x + (s === 1 ? 0.75 : s === 2 ? 2.25 : this.d.a.typ[i] === this.d.wide ? 3 : 1.5), y + 0.5]; if (k === FIXED) return [x + 0.5, y + 0.5];
    const u = 0.22, ox = x + 0.06, oy = y + 0.06; if (k === RAM) return [ox + 2 * u, oy + 1.5 * u]; const cx = (s & 1) * 2 * u, cy = (s >> 1) * u; return [ox + cx + (k === FF ? 1.5 : k === MUX ? 0.93 : 0.5) * u, oy + cy + 0.45 * u];
  }
  draw() {
    const { g } = this, r = devicePixelRatio || 1, cam = [this.cam.x * r, this.cam.y * r, this.cam.z * r]; g.viewport(0, 0, this.canvas.width, this.canvas.height); g.clearColor(0.078, 0.098, 0.102, 1); g.clear(g.COLOR_BUFFER_BIT); g.enable(g.BLEND); g.blendFunc(g.ONE, g.ONE_MINUS_SRC_ALPHA);
    const use = (p) => { g.useProgram(p.p); g.uniform3fv(p.u.cam, cam); g.uniform2f(p.u.size, this.canvas.width, this.canvas.height); };
    use(this.pg); g.uniform1f(this.pg.u.hot, this.hot ? 1 : 0); g.bindTexture(g.TEXTURE_2D, this.tex); g.bindVertexArray(this.vg); g.drawArrays(g.TRIANGLE_STRIP, 0, 4);
    const wires = () => { if (this.lines) { use(this.pl); g.uniform1f(this.pl.u.unit, 1); g.uniform1f(this.pl.u.fade, 1); g.bindVertexArray(this.vl); g.drawArraysInstanced(g.TRIANGLE_STRIP, 0, 4, this.lines); } }; if (this.below) wires();
    const t = Math.min(1, (performance.now() - this.t0) / Math.max(1, this.ms)); if (!this.hot || this.cam.z > 14) { use(this.pc); g.uniform1f(this.pc.u.mixt, t); g.bindVertexArray(this.vc); g.drawArraysInstanced(g.TRIANGLE_STRIP, 0, 4, this.d.N); }
    if (this.ways && this.fade > 0) { use(this.pl); g.uniform1f(this.pl.u.unit, 1 / 256); g.uniform1f(this.pl.u.fade, this.fade); g.bindVertexArray(this.vr); g.vertexAttrib1f(3, Math.max(1, Math.min(2.2, this.cam.z / 110)) * r); g.drawArraysInstanced(g.TRIANGLE_STRIP, 0, 4, this.ways); }
    if (this.dn && this.dfade > 0) { use(this.pl); g.uniform1f(this.pl.u.unit, 1 / 256); g.uniform1f(this.pl.u.fade, this.dfade); g.bindVertexArray(this.vd); g.vertexAttrib4f(2, 1, 1, 1, 1); g.vertexAttrib1f(3, Math.max(1, Math.min(2.2, this.cam.z / 110)) * r); g.drawArraysInstanced(g.TRIANGLE_STRIP, 0, 4, this.dn); }
    if (!this.below) wires(); g.bindVertexArray(null); return t < 1;
  }
}
