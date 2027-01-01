#!/usr/bin/env python3
"""test_model.py MODEL.so [PROGRAMS] [SEED]: random programs (every instruction with a word but the textures; branches inside branches, loops) in tg_model.cpp and in tools/shc/sim32.py: all registers of all threads are compared."""
import ctypes, os, random, sys
import numpy as np
H = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [os.path.join(H, "../../tools/shc")]
import k138, sim32
os.environ.setdefault("TGM_HAS", "47")                 # (MULHU too)
U = np.uint32; g = ctypes.CDLL(os.path.abspath(sys.argv[1])); N = int(sys.argv[2]) if len(sys.argv) > 2 else 200; rnd = random.Random(int(sys.argv[3]) if len(sys.argv) > 3 else 1)
g.tgm_new.restype = ctypes.c_void_p; g.tgm_error.restype = ctypes.c_char_p
for f in ("tgm_wr", "tgm_error"): getattr(g, f).argtypes = [ctypes.c_void_p] + [ctypes.c_uint32] * (2 if f == "tgm_wr" else 0)
g.tgm_new.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int]
mem = np.zeros(1 << 21, U); m = g.tgm_new(mem.ctypes.data, 8 << 20, 4); THREADS = 96
PROG, DESC, DATA, REGION = 0x1000, 0x800, 0x100000, 0x20000; sim32.FAR = 0x200000              # (words; sim32's far memory begins at the bit that marks it)
INT = "ADD SUB AND OR XOR SHL SHR MUL MULHU CMP.eq CMP.lt CMP.ltu".split(); R = lambda: f"R{rnd.randrange(8)}"; F = lambda: f"F{rnd.randrange(8)}"
special = [0, 0x80000000, 0x3F800000, 0xBF800000, 0x7F800000, 0xFF800000, 0x00800000, 0x7F7FFFC0, 0x47000000, 0xC7000000, 0x477FFF00, 0x00000040, 0x3F800040]
fnum = lambda: rnd.choice(special) if rnd.random() < .3 else (rnd.getrandbits(1) << 31 | rnd.randrange(100, 150) << 23 | rnd.getrandbits(23)) & 0xFFFFFFC0
bad_nan = lambda x: (x & 0x7FFFFFFF) > 0x7F800000


def one():
    k = rnd.randrange(16); i = lambda: rnd.choice([R(), f"#{rnd.choice([rnd.getrandbits(32), rnd.randrange(64), 0xFFFF, 0x8000]) - (1 << 31) if rnd.random() < .5 else rnd.randrange(40)}"])
    if k < 6: return f"{rnd.choice(INT)} {R()}, {R()}, {i()}"
    if k == 6: return f"MOV {R()}, {i()}" if rnd.random() < .5 else f"BITS {R()}, {F()}" if rnd.random() < .5 else f"MOV.F {F()}, #0x{fnum():08x}f"
    if k == 7: return f"CMOV {R()}, {R()}, {i()}" if rnd.random() < .5 else f"CMOV.F {F()}, {R()}, {F()}"
    if k == 8: return f"CMPF.{rnd.choice(['eq', 'lt', 'le'])} {R()}, {F()}, {F()}"
    if k == 9: return rnd.choice([f"FCVTU {F()}, {R()}", f"FCVTS {F()}, {R()}", f"FCVTI {R()}, {F()}", f"FRCP {F()}, {F()}", f"FMULI {R()}, {F()}, {F()}"])
    if k == 10: return rnd.choice([f"FMA {F()}, {F()}, {F()}, #{rnd.randrange(16, 32)}", f"FMAI {R()}, {F()}, {F()}, #{rnd.randrange(16, 32)}", f"FMAC {F()}, {F()}, #{rnd.randrange(17, 32)}"])
    if k == 11: return rnd.choice([f"LDK {R()}, #{rnd.randrange(16, 32)}", f"MIN16 {R()}, {R()}, {R()}", f"MAX16 {R()}, {R()}, {R()}", f"SHADE {R()}, {R()}, {R()}"])
    if k == 12: return f"LD{rnd.choice([' ' + R(), '.F ' + F()])}, [R20 + #{2 * rnd.randrange(16)}], @g"
    return f"{rnd.choice(['FADD', 'FSUB', 'FMUL'])} {F()}, {F()}, {F()}"


lab = [0]
def block(depth, n):
    o = []
    for _ in range(n):
        k = rnd.random(); lab[0] += 1; a = lab[0]
        if depth and k < .08: o += [f"AND R9, {R()}, #1", f"BNZ R9, L{a}, J{a}", *block(depth - 1, n // 2), f"BR J{a}" if rnd.random() < 0 else "", f"J{a}:"] if False else [f"AND R9, {R()}, #1", f"{rnd.choice(['BNZ', 'BZ'])} R9, J{a}, J{a}", *block(depth - 1, n // 2), f"J{a}:", "JOIN"]
        elif depth == 2 and k < .12: o += [f"AND R10, {R()}, #3", f"T{a}:", *block(1, 3), "SUB R10, R10, #1", "CMP.lt R11, R10, #0", f"BZ R11, T{a}, X{a}", f"X{a}:", "JOIN"]
        elif depth and k < .16: o += [f"AND R9, {R()}, #1", f"BNZ R9, L{a}, J{a}", *block(depth - 1, n // 2), f"BR J{a}", f"L{a}:", *block(depth - 1, n // 2), f"J{a}:", "JOIN"]
        else: o.append(one())
    return o


bad = runs = ins = 0
for p in range(N):
    text = ["MUL R21, R29, #32", "ADD R21, R21, R31", "SHL R20, R21, #5", "ADD R20, R20, #%d" % (0x400000 + 2 * DATA), *(f"LD {x}{j}, [R20 + #{2 * (j + 8 * (x == 'F'))}], @g".replace("LD F", "LD.F F") for x in "RF" for j in range(8))]
    text += block(2, 14) + [*(f"ST{'.F' if x == 'F' else ''} [R20 + #{0x8000 + 2 * (j + 8 * (x == 'F'))}], {x}{j}, @g" for x in "RF" for j in range(8)), "EXIT"]; text = "\n".join(text) + "\n"
    if sum(not l.endswith(":") for l in text.split("\n")) > 1000: continue
    w = [x for l, x in k138.words(text) if not l.endswith(":")]; assert None not in w, [l for l, x in k138.words(text) if x is None and not l.endswith(":")]
    mem[:] = 0; mem[PROG: PROG + 2 * len(w)] = [y for x in w for y in (x & 0xFFFFFFFF, x >> 32)]; c = [fnum() if rnd.random() < .7 else rnd.getrandbits(32) for _ in range(16)]; c = [x if not bad_nan(x) else 0 for x in c]
    mem[DATA: DATA + 16 * THREADS] = [fnum() if j & 8 or rnd.random() < .2 else rnd.getrandbits(32) if rnd.random() < .5 else rnd.randrange(64) for _ in range(THREADS) for j in range(16)]
    n = rnd.choice([THREADS, THREADS - 7, 5]); mem[DESC: DESC + 24] = [3, n, *[REGION] * 4, PROG, 0, *c]; far = mem.copy()
    s = sim32.Machine(text, np.zeros(1 << 17, U), fp18=True, k138=dict(local=None, shared=0, slots=[("num", x) for x in c])); s.far = far; sim32.FAR = 0x200000; s.run(n, {}, warp=32)
    g.tgm_wr(m, 39, DESC); e = g.tgm_error(m); a, b = (q[DATA + 0x4000: DATA + 0x4000 + 16 * THREADS].reshape(-1, 16) for q in (mem, far)); runs += 1; ins += s.steps
    d = (a != b) & ~(np.vectorize(bad_nan)(a) & np.vectorize(bad_nan)(b))
    if d.any() or e or (mem[: DATA] != far[: DATA]).any():
        bad += 1
        if bad < 4: t, j = np.argwhere(d)[0] if d.any() else (0, 0); print(f"program {p}: {d.sum()} registers differ, first thread {t} {'RF'[j // 8]}{j % 8}: {a[t, j]:08x}, sim32 {b[t, j]:08x}; {e}"); open(f"/tmp/bad{bad}.s", "w").write(text)
print(f"{runs} random programs, {ins} instructions of a warp: {bad} differ"); sys.exit(bad > 0)
