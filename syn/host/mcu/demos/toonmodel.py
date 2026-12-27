"""toon.c's frame on the computer: the C code's memory (toon.c compiled with -DHOST), the launches in sim32.py with the chip's vertex and shared memory as plain memory, then the pixels. demo.py uses it"""
import os, subprocess
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); U = np.uint32
LIST, YTAB, RECS, TEX, CLEAR = 0x92000, 0x88000, 0xF8000, 0x80000, 0xBDD8      # (toon.c)


def launches(ram, nl, text):
    """what the compute shaders leave in the SDRAM; the DMA's work is done here"""
    import sim32
    space = sim32.Warp.space; sim32.Warp.space = lambda self, s, w, k: (self.m.far, w - 0x200000) if w >= 0x200000 else (self.m.mem, 0x6000 | w & 0x7FF if 0x4000 <= w < 0x8000 else w); keep = sim32.FAR; sim32.FAR = 0x200000
    vs, ss = (sim32.parse(text(p + ".s").replace(f", #{n}\n", ", #1023\n")) for p, n in (("toon_vs", 255), ("toon_setup", 127))); mem = np.zeros(0x20000, U); S = 0x10000      # (slots of their own for all threads of a launch)
    for l in range(nl):
        d = ram[LIST + 24 * l:][:24]; n = int(d[1]) & 0x3FF; setup = d[6] == 0x91000; m = sim32.Machine(ss if setup else vs, mem, fp18=True, k138=dict(local=None, shared=0, slots=[("num", v) for v in d[8:24]])); m.far = ram
        if setup: mem[S + (np.arange(n)[:, None] * 32 + np.r_[0:8, 16:24]).ravel()] = ram[d[3] + 8:][:16 * n].copy()
        else: mem[S + (np.arange(n)[:, None] * 16 + np.arange(8)).ravel()] = ram[d[3] + 8:][:8 * n]
        m.run(n, {}, warp=n)
        if setup: r = mem[S:][:32 * n].reshape(n, 32); on = r[:, 12] >> 16 & 1 == 1; at = int(d[4]); ram[at: at + 32 * n].reshape(n, 32)[on] = r[on]
    sim32.Warp.space, sim32.FAR = space, keep


def model(out, frame, text):
    """-> the picture, where two triangles are equally deep"""
    subprocess.run(["cc", "-O2", "-w", "-DHOST", "-I", out, "-o", f"{out}/toon_host", f"{HERE}/toon.c"], check=True)
    nl, nq, nrec, wx, wy, lines, _ = map(int, subprocess.run([f"{out}/toon_host", str(frame), f"{out}/model.blob", f"{out}/mem.bin"], capture_output=True, text=True, check=True).stdout.split()); ram = np.fromfile(f"{out}/mem.bin", U)
    launches(ram, nl, text); y = ram[YTAB: YTAB + nrec]; on = np.nonzero(y != 0x80007FFF)[0]
    import run_spv as R
    from run_spv import S
    S.W, S.H = 640, 480; R.W, R.H = 640, 480; t = ram[TEX: TEX + 32768].reshape(32, 32, 8, 4).transpose(0, 2, 1, 3).reshape(256, 128); atlas = np.stack([t & 0xFFFF, t >> 16], -1).reshape(256, 256)
    s16 = lambda v: (int(v) + 0x8000 & 0xFFFF) - 0x8000; draws = []
    for j in on:
        r = ram[RECS + 32 * j:][:32]; v = [(s16(r[13 + i] & 0xFFFF), s16(r[13 + i] >> 16)) for i in range(4)]
        for k, c in enumerate(((0, 1, 2), (0, 2, 3))):
            p = [v[i] for i in c]; area = (p[1][0] - p[0][0]) * (p[2][1] - p[0][1]) - (p[1][1] - p[0][1]) * (p[2][0] - p[0][0]); b = area and S.draw_box([x for x, _ in p], [q for _, q in p], area < 0)
            if b: tri = np.zeros(28, U); tri[:12] = r[:12] if k == 0 else np.append(r[17:28], r[29]); draws.append(dict(b, org=p[0], tri=tri))
    class Sh: info = dict(frame=0, slots=[], shared=0, local=None)
    Sh.text = text("toon_ps.s", "EXIT\n"); R.RR.rgb565 = lambda *a: CLEAR
    _, cb, tie, _, quads, _ = R.paint(Sh, draws, np.zeros(1024, U), np.zeros(1, U), atlas)
    put = lambda a, e: np.pad(a[: 480 - wy, : 640 - wx], ((wy, 0), (wx, 0)), constant_values=e); cb, tie = put(cb, CLEAR), put(tie, False)      # (the part of the screen that is drawn)
    print(f"frame {frame}: {nq} pairs, {len(on)} records, {len(draws)} triangles with pixels, {quads} quads, {(cb != CLEAR).sum()} pixels drawn, {tie.sum()} where two are equally deep")
    return cb.astype(np.uint16), tie
