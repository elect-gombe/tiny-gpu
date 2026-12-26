#!/usr/bin/env python3
"""A motion for anim.c from the frames run_spvf.py wrote (NOSIM=1 OUT=DIR/m000, DIR/m001 ..: consecutive poses of pose.sh with COUNT):
  anim.py DIR COUNT OUT        -> OUT.h (frame.h for anim.c)
  anim.py DIR COUNT OUT LOAD ANIM   -> OUT.bin (the flash from byte 0x100000 on), OUT.hex (the same as words, for tb_host.v), OUT.ser (for the serial line, bootser.S), with the programs mk.sh made of load.c and anim.c (LOAD.hex.bin; LOAD of the serial line: LOAD_ser.hex.bin)
The first frame lies in the SDRAM as it is; a frame's record has the bursts that differ from the frame before (the first one's: from the last), so the motion goes round."""
import os, struct, sys
import numpy as np
RVP = int(os.environ.get('RVP', 0))                 # 1: the programs are one, for rv_pipe.sv: LOAD and LOAD_ser have anim.c in them, ANIM is not looked at
D, N, out = sys.argv[1], int(sys.argv[2]), sys.argv[3]; AREAS = [(0x6A000, 0xBF000), (0xE2000, 0x140000), (0x1DC000, 0x1F0000)]      # free words of the SDRAM (640 x 480 has frames up to 0x3C000 and from 0x1A0000 to 0x1DC000)
def rd(p):
    m = np.zeros(1 << 21, np.uint32); at = 0
    for x in open(p).read().split():
        if x[0] == "@": at = int(x[1:], 16)
        else: m[at] = int(x, 16); at += 1
    return m
FH, FW = np.load(f"{D}/m000/model.npz")["cb"].shape
if len(sys.argv) < 5:
    H = os.path.dirname(os.path.abspath(__file__)); h = {os.popen(f"python3 {H}/frame_h.py {D}/m{k:03d}/cmds.txt").read() for k in range(N)}; assert len(h) == 1, "the frames want different commands"
    open(out + ".h", "w").write(h.pop() + f"#define ANIM 0x{AREAS[0][0]:x}\n#define FRAMES {N}\n#define FH {FH}\n#define FW {FW}\n"); sys.exit()
def total(ws):
    c = np.cumsum(np.asarray(ws, np.uint64)); return int(c[-1]) & 0xFFFFFFFF, sum(int(x) for x in c % (1 << 32)) & 0xFFFFFFFF
f = [rd(f"{D}/m{k:03d}/frame.hex") for k in range(N)]; assert len({open(f"{D}/m{k:03d}/prog.hex").read() for k in range(N)}) == 1; m = f[0].copy(); own = m != 0
for a, b in AREAS: assert not any(x[a:b].any() for x in f), hex(a)
def record(k):
    d = np.unique(np.nonzero(f[k] != f[k - 1])[0] >> 3) * 8; px = np.load(f"{D}/m{k:03d}/model.npz")["cb"].ravel().astype(np.uint32); r = [*total(px[::2] | px[1::2] << 16), k, 0, 0, 0, 0, 0]
    late = (d >= UNIT) & (d < UNIT + 32768)               # (the shadow map lies in the raster unit's texture)
    for q in (d[~late], d[late]):
        for i in range(0, len(q) + 1, 8):
            g = [int(x) for x in q[i: i + 8]]; r += g + [1 << 31] * (8 - len(g)) + [int(x) for a in g for x in f[k][a: a + 8]]
    return r
UNIT = next(int(l.split()[1], 16) for l in open(f"{D}/m000/cmds.txt") if l.startswith("1a "))
recs = [record(k) for k in range(N)]; at = []; ar = 0; p = AREAS[0][0]
for r in recs:
    if p + len(r) > AREAS[ar][1]: ar += 1; p = AREAS[ar][0]
    at.append(p); p += len(r)
for k, r in enumerate(recs):
    nx = at[(k + 1) % N]; r = np.array(r, np.uint32)
    j = 8                                                 # (the ends of the lists: the second list's, the next record's place)
    for last in (False, True):
        while not len(e := np.nonzero(r[j: j + 8] >> 31)[0]): j += 72
        n = j + 8 + 8 * int(e[0]); r[j + e] = 1 << 31 | (nx if last else at[k] + n); j = n
    m[at[k]: at[k] + len(r)] = r; own[at[k]: at[k] + len(r)] = True
def words(p, n):
    b = open(p + ".hex.bin", "rb").read(); b += b"\0" * (-len(b) % 4); w = struct.unpack(f"<{len(b) // 4}I", b); assert len(w) <= n, (p, len(w)); return w
NP = 1024 if RVP else 448; prog, pser, play = words(sys.argv[4], NP), words(sys.argv[4] + "_ser", NP), () if RVP else words(sys.argv[5], 384); assert not own[0x69800: 0x69980].any(); m[0x69800: 0x69800 + len(play)] = play; own[0x69800: 0x69980] = not RVP
used = np.unique(np.nonzero(own)[0] >> 3); cut = np.split(used, np.nonzero(np.diff(used) > 1)[0] + 1); W = lambda *w: struct.pack(f">{len(w)}I", *(int(x) for x in w)); P = b"\xff\0"; fl = []; ser = [b"\xff" * 64 + b"\0"]; got = []
for i, c in enumerate(cut):
    a = int(c[0]) * 8; ws = m[a: a + 8 * len(c)]; got.append(ws); fl.append(W(len(c), a, *ws)); ser.append(W(len(c), a)); ser += [W(*ws[j: j + 8]) + P for j in range(0, len(ws), 8)] + [P]
    if i + 1 < len(cut) and (g := int(cut[i + 1][0] - c[-1]) - 1) <= 2048: h = W(1 << 31 | g, a + 8 * len(c)); fl.append(h); ser += [h, b"\xff" * (32 + g // 4) + b"\0"]
s = total(np.concatenate(got)); end = W(0, *s); head = W(0x52563230, len(prog), *prog); head += b"\xff" * ((8192 if RVP else 2048) - len(head)); img = head + b"".join(fl) + end
open(out + ".bin", "wb").write(img); open(out + ".hex", "w").write("\n".join(img[i: i + 4].hex() for i in range(0, len(img), 4)) + "\n")
ser = bytes(4) + W(0x253) + struct.pack(f"{'<' if RVP else '>'}{NP}I", *pser, *[0] * (NP - len(pser))) + b"".join(ser) + end; open(out + ".ser", "wb").write(ser)
print(f"{N} frames, {sum(map(len, recs)) // N} words each; flash {len(img)} bytes, serial line {len(ser)} bytes, {len(ser) / 11520:.0f} s")
