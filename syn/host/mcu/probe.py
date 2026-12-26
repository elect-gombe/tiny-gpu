#!/usr/bin/env python3
"""probe.py PORT MEM.hex [-DNODRAW ..]: runs probe.c on the board (the data is there: standalone.c with -DSERIAL -DMON) and compares what the GPU wrote with the simulation's SDRAM
(tb.DUMP): sums of 64 words first, then the words of up to MAX blocks that differ. INC=folder of frame.h; REG="name:address:words .."; TIMES=n; SHOW=lines"""
import os, select, struct, subprocess, sys, termios, time
H = os.path.dirname(os.path.abspath(__file__)); port, memf, defs = sys.argv[1], sys.argv[2], sys.argv[3:]; env = os.environ.get
REG = [(n, int(a, 0), int(c, 0)) for n, a, c in (x.split(":") for x in env("REG", "matrices:0x1552c8:11904 ytable:0xe0000:5312 records:0x40000:169984 picture:0:61440").split())]
M = [None if "x" in x else int(x, 16) for x in open(memf).read().split() if x[0] not in "/@"]
f = os.open(port, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK); a = termios.tcgetattr(f)
a[0] = a[1] = a[3] = 0; a[2] = termios.CS8 | termios.CREAD | termios.CLOCAL; a[4] = a[5] = termios.B115200; termios.tcsetattr(f, termios.TCSANOW, a)
def run(regions, n, *more):
    out = env("TMPDIR", "/tmp") + "/probe.hex"; z = ",".join(f"{a},{c}" for nm, a, c in REG if nm != "picture") or "0,0"
    subprocess.run([H + "/mk.sh", H + "/probe.c", out, "-I", os.environ["INC"], "-DZERO=" + z, "-DREGIONS=" + ",".join(f"{a},{c}" for a, c in regions), *more], check=True, stdout=subprocess.DEVNULL)
    b = open(out + ".bin", "rb").read(); b += b"\0" * (-len(b) % 4); w = list(struct.unpack(f"<{len(b) // 4}I", b)); assert len(w) <= 448
    termios.tcflush(f, termios.TCIOFLUSH); d = bytes(4) + struct.pack(">I", 0x253) + struct.pack(">448I", *w, *[0] * (448 - len(w))); b = b""; t = time.time()
    while time.time() < t + 6 + n / 11000:
        r, x, _ = select.select([f], [f] if d else [], [], .2)
        if r: b += os.read(f, 65536)
        if x: d = d[os.write(f, d):]
        i = b.find(b"dat:")
        if i >= 0 and len(b) >= i + 4 + n + 3: break
    if i < 0 or b[i + 4 + n: i + 7 + n] != b"end": sys.exit(f"not whole: {len(b)} bytes of {n}, start at {i}")
    return struct.unpack(f"<{n // 4}I", b[i + 4: i + 4 + n])
def total(w):
    s = t = 0
    for v in w: s = s + v & 0xFFFFFFFF; t = t + s & 0xFFFFFFFF
    return s ^ (t << 7 & 0xFFFFFFFF | t >> 25)
want = {n: [total(M[e: e + 64]) for e in range(a, a + c, 64)] for n, a, c in REG if n != "picture"}
SAVE = []; P = [[M[e + i] for i in range(64)] for e in range(0, 61440, 64)]; row = lambda k: k % 4 < 2          # (a row has 160 words of 256: blocks 0, 1 of 4 and half of 2)
for turn in range(int(env("TIMES", "1"))):
    s = run([(a, c) for _, a, c in REG], 4 * sum(c // 64 for _, _, c in REG), "-DFRAMES=" + env("FRAMES", "1"), *defs); k = 0; dump = []
    for name, a, c in REG:
        n = c // 64; q = s[k: k + n]; k += n
        bad = [i for i in range(n) if (row(i) and q[i] != total(P[i]) if name == "picture" else q[i] != want[name][i])]
        print(f"turn {turn} {name}: {len(bad)} of {n if name != 'picture' else n // 2} blocks differ", " ".join(f"{a + 64 * i:x}" for i in bad[:10]), flush=True)
        if name != "picture": dump += [(a + 64 * i, 64) for i in bad]
    dump = dump[:int(env("MAX", "40"))]
    if dump:
        s = run(dump, 260 * len(dump), "-DDUMP", "-DFRAMES=0"); left = int(env("SHOW", "40"))
        for j, (a, _) in enumerate(dump):
            w = s[65 * j: 65 * j + 64]; SAVE.append((turn, a, list(w))); assert total(w) == s[65 * j + 64]
            for i, (v, r) in enumerate(zip(w, M[a: a + 64])):
                if v != r and left: left -= 1; print(f"    {a + i:06x}: {v:08x} is, {r:08x} expected, xor {v ^ r:08x}")
if env("SAVE"): import json; json.dump(SAVE, open(env("SAVE"), "w"))
