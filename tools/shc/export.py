#!/usr/bin/env python3
"""The toon pixel shader for a simulation with the rasterizer: python3 tools/shc/export.py FOLDER [BASE] -> toon.hex, toon.s, info.json, samples.json, README.md (BASE: the program's first word)"""
import collections
import json
import os
import random
import struct
import sys

import numpy as np

import circuit
import k138
import sim32
import spv

test = circuit.test
README = """# toon for the rasterizer's simulation ({n} instructions; the first word goes to {base}: branches are absolute, `export.py FOLDER BASE` for another place)

- `toon.hex`: a word a line, with the wait numbers (sim/sbann.py). `toon.s`: the same as text. `info.json`, `samples.json`.
- const[b]: the 32-bit word at byte b of the constant memory. Here: 0 .. 31 tint[2] (rgba, floats), 32 limit; 192 / 208: the byte address of the colour texture / the shadow map, 200 / 216: width | height << 16. Anywhere in the 8 MB: 0x800000 + the byte address.

## Registers at the start

- F0, F1: the place that the planes are made for: value = n[k] + n[k + 1] * F0 + n[k + 2] * F1. In the samples any unit; with 1/16 pixel the setup's slopes are per 1/16 pixel.
- R30 = 16 | (the warp's place * 16) << 16, R31 = the thread (bit 0: right, bit 1: lower pixel of the 2 x 2). R2, R3 (x, y) and R29 are not read. All others: anything.
- Memory of its own: 4 bytes a thread, from the address in c[] ("private", in 16-bit words): 4 * 16 * warps bytes.

## c[16] on, for a launch

| c | what | in the samples |
|---|---|---|
{slots}

Operations: `sim32.tree`. UTOF: an integer as a float.

## The numbers of a triangle

t[0] .. t[10] = the first 11; t[11] = the address, in 16-bit words, of all of them in memory, from number 0 on. Planes: constant, per F0, per F1.

| number | what |
|---|---|
{tri}
| | the setup looks up: |
{der}

in0 = uv, in1 = light, in2 = id, in3 = the place in the shadow map (x, y in 0 .. 1, z = the depth to compare: lit where z <= the map).

## Depth and colour

- The plane of numbers 0 .. 2 gives depth * 65535 - 32768 (depth in 0 .. 1, 0: near), linear on the screen. The shader gives EMITRZ trunc(that), its top bit inverted (cut toward 0, stops at 0 and 65535); a discarded pixel 65535. The colour is rgb565.

## Samples

6 triangles, 64 pixels each, in the order of the threads (16 a warp). Colour and depth are what sim32.py gives, the core's 18-bit numbers included: equal bit for bit if the inputs are. tools/shc/test_spv.py compares the same run with a reference of its own.
"""


def show(x):
    s = {"ADD": "+", "SUB": "-", "MUL": "*", "AND": "&", "OR": "|", "SHL": "<<", "SHR": ">>"}
    return f"const[{x[1]}]" if x[0] == "c" else f"n[{x[1]}]" if x[0] == "t" else str(x[1]) if x[0] == "i" else f"{struct.unpack('<f', struct.pack('<I', x[1]))[0]!r} (float)" if x[0] in "f" or x[0] == "num" else f"({show(x[2])} {s[x[1]]} {show(x[3])})" if x[0] == "expr" and x[1] in s else f"{x[1]}({', '.join(map(show, x[2:]))})" if x[0] == "expr" else x[0]


def main():
    at, base = sys.argv[1], int(sys.argv[2], 0) if len(sys.argv) > 2 else 0; os.makedirs(at, exist_ok=True); made, runs = [], []; comp, run = spv.compile, sim32.Machine.run
    def compiled(*a, **b):
        made.append(comp(*a, **{**b, "tri": 12})); return made[-1]      # (the core as it is: 12 numbers a triangle)
    def ran(m, n, sr, warp=4):
        r = run(m, n, sr, 16); runs.append((m, n, sr, r)); return r
    spv.compile, sim32.Machine.run = compiled, ran
    test.WARP[0] = 16; _, bad = test.toon(random.Random(1), 16, None, True); spv.compile, sim32.Machine.run = comp, run; assert not bad, bad[:3]      # (test_spv.py's own reference agrees, but for what is too close to a limit to say)
    s = made[-1]; i = s.info; circuit.words(s.text); w = [x for _, x in k138.words(s.text, base) if x is not None]; asm = circuit.sbann.annotate(list(w), True); assert len(asm) == len(w)
    h = lambda l: [f"{int(x):08x}" for x in l]; fl = lambda l: [float(x) for x in l]; n = i["numbers"]
    open(f"{at}/toon.hex", "w").write("".join(f"{x:016x}\n" for x in asm)); open(f"{at}/toon.s", "w").write(s.text)
    names = ["depth", "1/w"] + [f"in{v['location']}.{v['component']}" + "/w" * (v["kind"] == "perspective") for v in i["varyings"]]; first = [0, 3] + [v["tri"] for v in i["varyings"]]; kind = ["plane", "plane"] + ["word" if v["kind"] == "flat" else "plane" for v in i["varyings"]]
    json.dump({"instructions": i["instructions"], "base": base, "threads": 16, "frame_bytes_per_thread": i["frame"], "slots": [dict(c=16 + k, what=x) for k, x in enumerate(i["slots"])], "tri": [dict(first=a, name=b, kind=c) for a, b, c in zip(first, names, kind)], "derived": [dict(number=k, byte_of_constant_memory=e) for k, e in i["derived"]],
               "scaled": [dict(first=k, factor=struct.unpack("<f", struct.pack("<I", f))[0], summand=struct.unpack("<f", struct.pack("<I", x))[0]) for k, f, x in i.get("scaled", ())], "numbers": n, "tri_pointer": i["tri_pointer"], "descriptors": {f"{a},{b}": d for (a, b), d in i["descriptors"].items()}, "push_constants_at_byte": 0, "textures": {"1,0": "rgba8, linear, repeat: rows of 32-bit words, nothing after it needed", "1,1": "r32f, linear, clamp: rows of 32-bit words, a row and a texel after it are read (any value)"}}, open(f"{at}/info.json", "w"), indent=1)
    m = runs[0][0]; out = []
    for m, k, sr, r in runs:
        T = m.mem[128 + 1024:]; out.append({"numbers": h(T[:n]), "pixels": [dict(x=int(sr["px"][j]), y=int(sr["py"][j]), f0=float(sr["dx"][j]), f1=float(sr["dy"][j]), written=r[j] is not None, color=None if r[j] is None else f"{r[j][0]:04x}", depth=65535 if r[j] is None else round(r[j][1] * 65535)) for j in range(k)]})
    json.dump({"constant_memory": h(m.const[:64]), "memory": {"color_texture": {"byte": 0, "width": 16, "height": 8, "words": h(m.mem[:128])}, "shadow_map": {"byte": 512, "width": 32, "height": 32, "words": h(m.mem[128:1152])}},
               "c_16_on": [dict(c=16 + j, value=None if x[0] == "private" else f"{int(m.uni[j]):08x}", what=x) for j, x in enumerate(i["slots"])], "triangles": out}, open(f"{at}/samples.json", "w"), indent=1)
    # the exported files alone give the samples again
    x = [int(l, 16) for l in open(f"{at}/toon.hex")]; assert len(x) == len(w) and all(y & ~(15 << circuit.sbann._field_pos(z)) == z for y, z in zip(x, w)); back = k138.through_words(s.text)[0]; q = json.load(open(f"{at}/samples.json")); H = lambda l: np.array([int(y, 16) for y in l], np.uint32); g = q["memory"]; store = np.concatenate([H(g["color_texture"]["words"]), H(g["shadow_map"]["words"])])
    for t in q["triangles"]:
        T = np.concatenate([H(t["numbers"]), np.zeros(256 - n, np.uint32)]); D = T.copy(); D[11] = 2 * len(store); D[12:16] = 0x7FC00000; P = t["pixels"]; v = lambda k, f: np.array([p[k] for p in P], f)
        z = sim32.Machine(back, np.concatenate([store, T]), H(q["constant_memory"]), D, frame=i["frame"], k138=i, fp18=True); z = z.run(len(P), dict(dx=v("f0", np.float32), dy=v("f1", np.float32), px=v("x", np.int64), py=v("y", np.int64)), 16)
        assert [(None, 65535) if e is None else (f"{e[0]:04x}", round(e[1] * 65535)) for e in z] == [(p["color"], p["depth"]) for p in P]
    open(f"{at}/README.md", "w").write(README.format(n=i["instructions"], base=base, slots="\n".join(f"| {16 + k} | {show(x)} | {'' if x[0] == 'private' else f'{int(m.uni[k]):08x}'} |" for k, x in enumerate(i["slots"])), tri="\n".join(f"| {a}{'' if c == 'word' else f' .. {a + 2}'} | {b} |" for a, b, c in zip(first, names, kind)), der="\n".join(f"| {k} | const[{show(e)}] |" for k, e in i["derived"])))
    c = collections.Counter("pixel written" if p["written"] else "discarded" for t in out for p in t["pixels"]); print(at, i["instructions"], "instructions,", n, "numbers a triangle,", dict(c))


if __name__ == "__main__":
    main()
