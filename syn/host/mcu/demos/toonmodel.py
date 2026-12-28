"""toon.cpp's frame on the computer: the C code's memory (toon.cpp compiled with -DHOST), the launches in sim32.py with the chip's vertex and shared memory as plain memory, then the pixels. demo.py uses it"""
import os, subprocess
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); U = np.uint32
LIST, YTAB, RECS, TEX, CLEAR = 0x92000, 0x88000, 0xF8000, 0x80000, 0xBDD8; LLIST, LYTAB, MAP = 0x93000, 0x1D0000, 0x178000      # (toon.cpp)


def launches(ram, nl, text, at=LIST, names=("toon_vs", "toon_setup")):
    """what the compute shaders leave in the SDRAM; the DMA's work is done here"""
    import sim32
    space = sim32.Warp.space; sim32.Warp.space = lambda self, s, w, k: (self.m.far, w - 0x200000) if w >= 0x200000 else (self.m.mem, 0x6000 | w & 0x7FF if 0x4000 <= w < 0x8000 else w); keep = sim32.FAR; sim32.FAR = 0x200000
    vs, ss = (sim32.parse(text(p + ".s")) for p in names); mem = np.zeros(0x20000, U); S = 0x10000; first = ram[at + 6]      # (slots of their own for all threads of a launch; a list starts with vertices)
    for l in range(nl):
        d = ram[at + 24 * l:][:24]; n = int(d[1]) & 0x3FF; setup = d[6] != first; m = sim32.Machine(ss if setup else vs, mem, fp18=True, k138=dict(local=None, shared=0, slots=[("num", v) for v in d[8:24]])); m.far = ram
        if setup and d[1] >> 30 & 1: mem[S + (np.arange(n)[:, None] * 32 + np.arange(8)).ravel()] = ram[d[3] + 8:][:8 * n].copy()      # (SREC = 2)
        elif setup: mem[S + (np.arange(n)[:, None] * 32 + np.r_[0:8, 16:24]).ravel()] = ram[d[3] + 8:][:16 * n].copy()
        else: mem[S + (np.arange(n)[:, None] * 16 + np.arange(8)).ravel()] = ram[d[3] + 8:][:8 * n]
        m.run(n, {}, warp=n)
        if setup: r = mem[S:][:32 * n].reshape(n, 32); on = r[:, 12] >> 16 & 1 == 1; to = int(d[4]); ram[to: to + 32 * n].reshape(n, 32)[on] = r[on]
    sim32.Warp.space, sim32.FAR = space, keep


def draw(ram, text, ps, records, ytab, n, clear, size=(640, 480), atlas=None, ink=(0, 0), short8=False):
    """n records on a cleared picture -> colours, where two triangles are equally deep, and three counts: records, triangles with pixels, quads"""
    import run_spv as R
    from run_spv import S
    on = np.nonzero(ram[ytab: ytab + n] != 0x80007FFF)[0]; S.W, S.H = size; R.W, R.H = size; s16 = lambda v: (int(v) + 0x8000 & 0xFFFF) - 0x8000; draws = []
    for j in on:
        r = ram[records + 32 * j:][:32].copy(); kind = int(ram[ytab + j]) & 3; f = lambda *x: np.array(x, np.float32).view(U)       # (SREC = 1, src/band_ctl.sv: what shorter records do not have)
        if kind == 3 and short8: o = r.copy(); up = lambda w: [w & 0xFFFF0000 | 0x8000, w << 16 & 0xFFFFFFFF | 0x8000]; r[:3] = r[9:12] = o[8]; r[1:3] = up(int(o[9])); r[10:12] = up(int(o[10])); r[3] = o[11]      # (SREC = 2: 8 words)
        if kind == 3: o = r.copy(); r[3:12] = r[17:30] = 0; r[[3, 6, 20, 23]] = f(*ink, *ink); r[[9, 26]] = f(1, 1); r[17:20] = o[9:12]; r[13:17] = o[[3, 14, 15, 13]]
        elif kind: r[24:26] = r[9:11]; r[[9, 26]] = f(1, 1) if kind == 1 else f(-1, -1); r[[10, 11, 27, 29]] = 0
        v = [(s16(r[13 + i] & 0xFFFF), s16(r[13 + i] >> 16)) for i in range(4)]
        for k, c in enumerate(((0, 1, 2), (0, 2, 3))):
            p = [v[i] for i in c]; area = (p[1][0] - p[0][0]) * (p[2][1] - p[0][1]) - (p[1][1] - p[0][1]) * (p[2][0] - p[0][0]); b = area and S.draw_box([x for x, _ in p], [q for _, q in p], area < 0)
            if b: tri = np.zeros(28, U); tri[:12] = r[:12] if k == 0 else np.append(r[17:28], r[29]); draws.append(dict(b, org=p[0], tri=tri))
    class Sh: info = dict(frame=0, slots=[], shared=0, local=None)
    Sh.text = text(ps + ".s", "EXIT\n"); R.RR.rgb565 = lambda *a: clear
    _, cb, tie, _, quads, _ = R.paint(Sh, draws, np.zeros(1024, U), np.zeros(1, U), np.zeros((256, 256), U) if atlas is None else atlas); return cb.astype(np.uint16), tie, (len(on), len(draws), quads)


def model(out, frame, text):
    """-> the picture, where two triangles are equally deep; with SHADOW=1 the map of depths is drawn first: OUT/map.npy"""
    subprocess.run(["c++", "-std=gnu++20", "-O2", "-w", "-DHOST", "-I", out, "-o", f"{out}/toon_host", f"{HERE}/toon.cpp"], check=True)
    nl, nq, nrec, wx, wy, lines, _ = map(int, subprocess.run([f"{out}/toon_host", str(frame), f"{out}/model.blob", f"{out}/mem.bin"], capture_output=True, text=True, check=True).stdout.split()); ram = np.fromfile(f"{out}/mem.bin", U)
    h = {l.split()[1]: l.split()[2] for l in open(f"{out}/toon_data.h")}; shadow = "LNQUAD" in h; dance = "_dance" * ("NBONE" in h); srec = {"0": "", "1": "_srec", "2": "_srec2"}[h.get("SREC", "0")]
    if shadow:
        n = int(h["LNQUAD"]); launches(ram, int(h["LNLAUNCH"]), text, LLIST, ("toon_light_vs" + dance, "toon_light_setup" + srec)); m, _, c = draw(ram, text, "toon_light_ps", RECS, LYTAB, n, 0x7FFF, (128, 64), short8=srec == "_srec2"); np.save(f"{out}/map.npy", m)
        ram[MAP: MAP + 64 * 512].reshape(64, 512)[:, :64] = m[:, ::2].astype(U) | m[:, 1::2].astype(U) << 16; print(f"map: {n} pairs, {c[0]} records, {c[1]} triangles with texels, {c[2]} quads")
    launches(ram, nl, text, LIST, ("toon_vs_dance" if dance else "toon_vs_shadow" if shadow else "toon_vs", "toon_setup" + srec)); t = ram[TEX: TEX + 32768].reshape(32, 32, 8, 4).transpose(0, 2, 1, 3).reshape(256, 128); atlas = np.stack([t & 0xFFFF, t >> 16], -1).reshape(256, 256)
    cb, tie, c = draw(ram, text, "toon_ps", RECS, YTAB, nrec, CLEAR, atlas=atlas, ink=(int(h["INK_U"]), int(h["INK_V"])), short8=srec == "_srec2")
    put = lambda a, e: np.pad(a[: 480 - wy, : 640 - wx], ((wy, 0), (wx, 0)), constant_values=e); cb, tie = put(cb, CLEAR), put(tie, False)      # (the part of the screen that is drawn)
    print(f"frame {frame}: {nq} pairs, {c[0]} records, {c[1]} triangles with pixels, {c[2]} quads, {(cb != CLEAR).sum()} pixels drawn, {tie.sum()} where two are equally deep")
    return cb, tie
