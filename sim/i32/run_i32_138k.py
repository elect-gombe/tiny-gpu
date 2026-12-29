#!/usr/bin/env python3
"""32-bit integers (core I32 = 1): random programs of every opcode 6 instruction, against a model of each thread. [T=4] [W=4] python3 sim/i32/run_i32.py [programs]"""
import struct, os, random, subprocess, sys
H = os.path.dirname(os.path.abspath(__file__)); R = os.path.dirname(os.path.dirname(H)); sys.path.insert(0, os.path.join(R, "sim"))
import asm, sbann
B = os.path.join(R, "syn", "build", "i32_" + os.environ.get("T", "4") + "_" + os.environ.get("RF", "1") + os.environ.get("TAG", "")); os.makedirs(B, exist_ok=True)
M = 0xFFFFFFFF; T, NB, NI, NF = int(os.environ.get("T", "4")), 12, 26, 24                     # threads, blocks, registers the random part uses: R2 .. R27, F0 .. F23
sg = lambda v: v - (1 << 32) if v >> 31 else v
def fl(v): return -(v & 0x7FFFFFFF) if v >> 31 else v                # the order of the floating point numbers (-0 = 0; NaN and subnormals are not special)
OP = {"IADD": lambda a, b: a + b, "ISUB": lambda a, b: a - b, "IAND": lambda a, b: a & b, "IOR": lambda a, b: a | b, "IXOR": lambda a, b: a ^ b,
      "ISHL": lambda a, b: a << (b & 31), "ISHR": lambda a, b: a >> (b & 31), "IMUL": lambda a, b: a * b, "IMULHU": lambda a, b: a * b >> 32,
      "IEQ": lambda a, b: a == b, "ILT": lambda a, b: sg(a) < sg(b), "ILTU": lambda a, b: a < b,
      "FEQ": lambda a, b: fl(a) == fl(b), "FLT": lambda a, b: fl(a) < fl(b), "FLE": lambda a, b: fl(a) <= fl(b)}
OLD = {"ADD": lambda a, b: a + b, "SUB": lambda a, b: a - b, "MUL": lambda a, b: a * b, "AND": lambda a, b: a & b, "OR": lambda a, b: a | b,
       "SHL": lambda a, b: a << (b & 15), "SHR": lambda a, b: a >> (b & 15), "MULHU": lambda a, b: a * b >> 16}      # on operands below 65536


def at(a): return (a >> 22 & 1) << 17 | (a & 0x3FFFF) >> 1       # the test memory's word (tb_i32.sv)


def fint(v): m = (v >> 6 & 0x1FFFF | 1 << 17) << 32 >> (127 + 17 + 32 - (v >> 23 & 255)) if v >> 23 & 255 else 0; return -m if v >> 31 else m
def fadd(a, b): return f18(fint(a) + fint(b))          # (integers only)


def f18(v):                                          # an integer as FP32-18, to nearest even
    if v == 0: return 0
    a, e = abs(v), abs(v).bit_length() - 1
    if e > 17:
        q, z = a >> e - 17, a & (1 << e - 17) - 1; h = 1 << e - 18
        q += z > h or (z == h and q & 1)
        if q >> 18: q >>= 1; e += 1
    else: q = a << 17 - e
    return (v < 0) << 31 | 127 + e << 23 | (q & 0x1FFFF) << 6


K = os.environ.get("LDC", "1") == "1"; KS = [k for k in range(1, 16) if (k * 0x9E3779B1 >> 23 & 255) not in (0, 255)]


def program(rnd, cut=0):
    val = lambda: rnd.choice((rnd.getrandbits(32), rnd.getrandbits(32), rnd.getrandbits(rnd.randrange(1, 33)), rnd.choice((0, 1, 2, 31, 32, 0x7FFFFFFF, 0x80000000, M, 0xFFFF, 0x10000))))
    def fval():
        s = rnd.getrandbits(1) << 31
        return rnd.choice((s, s | 0x3F800000, s | rnd.randrange(1, 255) << 23 | rnd.getrandbits(17) << 6, s | rnd.randrange(125, 130) << 23 | rnd.getrandbits(2) << 21))
    mem = [0] * 262144
    n = NB * T
    for t in range(n):
        for k in range(32): mem[t * 64 + k] = val()
        for k in range(32): mem[t * 64 + 32 + k] = fval()
    P = [f"IMUL R1, %blockIdx, #{T}", "IADD R1, R1, %threadIdx", "ISHL R1, R1, #7"]          # 64 words a thread, in 16-bit words
    P += [f"LD R{k}, R1, #{2 * k}" for k in range(2, 2 + NI)] + [f"LD F{k}, R1, #{64 + 2 * k}" for k in range(NF)] + ["IOR R28, R1, #65536", f"IADD F24, R1, #{0x680000}", f"IADD F25, R1, #{0x690000}", "MOV F30, #0"]
    # memory of a thread's own: by R30's upper half (the warp's place), at 0x3000 words; what it finds there of another thread shows in R27
    P += ["ISHR R27, %blockDim, #16", "IADD R27, %threadIdx, R27", "ISHL R27, R27, #1", "IOR R27, R27, #196608", "ST R27, R1", "NOP", "NOP", "LD R27, R27, #0", "ISUB R27, R27, R1", "IEQ R26, %blockDim, #0"]
    r = lambda: f"R{rnd.randrange(2, 2 + NI)}"
    f = lambda: f"F{rnd.randrange(NF)}"
    # an address of a thread's 8 words, in one of the memories: the base and the sum's other bits by different ways
    def mp():
        b, o = rnd.choice((("R28", 0), ("R28", rnd.randrange(16) << 18), ("R28", 0x680000 - 65536), ("R28", 0x690000 - 65536), ("F24", 0), ("F24", 65536), ("F25", 0), ("F25", -65536), ("F25", 65536 - 0x690000)))
        return b, f"#{o + (rnd.getrandbits(9) << 23) + 2 * rnd.randrange(8) & M}"
    for _ in range(rnd.randrange(350, 550)):
        x = rnd.random()
        if x < .5:
            o = rnd.choice(("IADD", "ISUB", "IAND", "IOR", "IXOR", "ISHL", "ISHR", "IMUL", *([] if os.environ.get("LEAN") == "1" else ["IMULHU"]), "IEQ", "ILT", "ILTU"))
            P.append(f"{o} {r()}, {rnd.choice((r(), r(), r(), '%threadIdx', f()))}, {rnd.choice((r(), r(), '#' + str(val()), '%blockIdx', f()))}")
        elif x < .6:
            P.append(f"{rnd.choice(('FEQ', 'FLT', 'FLE'))} {r()}, {f()}, {rnd.choice((f(), f(), '#' + str(fval())))}")
        elif x < .7:
            P.append(f"CMOV {rnd.choice((r(), r(), f()))}, {r()}, {rnd.choice((r(), f(), '#' + str(val())))}")
        elif x < .78:
            P.append(f"MOV {rnd.choice((r(), f()))}, {rnd.choice((r(), f(), '#' + str(val())))}")
        elif x < .79 and K:                                        # a constant by a register's address, and FMAs (0 * constant + a small integer) that want the constants' port about then
            a, c, d = r(), rnd.randrange(NF), rnd.randrange(NF)
            fma = lambda: P.extend((f"FCVTU.32 F{d}, %threadIdx", f"FMA.32 F{d}, F30, F{d}, #{rnd.choice(KS)}")) if rnd.random() < .6 else None
            fma(); P.append(f"IMUL {a}, %blockIdx, #{rnd.randrange(60)}"); fma()
            P.append(f"LDC {r()}, {a}, #{rnd.randrange(32)}" if rnd.random() < .6 else f"LDC.F F{c}, {a}, #{rnd.randrange(16)}"); fma()
        elif x < .80:
            P.append(f"LDK {rnd.choice((r(), f()))}, #{rnd.randrange(16, 32)}")
        elif x < .83:                                              # a whole 32-bit integer to floating point, signed or not
            a, b, c, d = r(), r(), *rnd.sample(range(NF), 2)
            P += [f"ISHR {b}, {a}, #16", f"FCVTU.32 F{c}, {a}", f"{rnd.choice(('FCVTU.32 F%d, %s', 'FCVT.32 F%d, %s, 0')) % (d, b)}", f"MOV F31, #{0x47800000}", f"FMUL.32 F{d}, F{d}, F31", f"FADD.32 F{d}, F{d}, F{c}"]
        elif x < .845:                                             # and back, with loads that come when the results do
            a, b, c = r(), r(), rnd.randrange(NF)
            if rnd.random() < .7: m, o = mp(); P.append(f"LD {rnd.choice((r(), f()))}, {m}, {o}")
            P += [f"IAND {a}, {a}, #32767", f"FCVTU.32 F{c}, {a}"]
            if rnd.random() < .7: m, o = mp(); P.append(f"LD {rnd.choice((r(), r()))}, {m}, {o}")
            P.append(f"FCVT.32 {b}, F{c}, 1")
        elif x < .86:
            b, o = mp(); P.append(f"ST {b}, {rnd.choice((r(), f()))}, {o}")
        elif x < .90:
            b, o = mp(); P.append(f"LD {rnd.choice((r(), f()))}, {b}, {o}")
        else:                                                      # the 16-bit instructions, on operands made small
            a, b, c, d = r(), r(), r(), r()
            P += [f"IAND {a}, {a}, #65535", f"ISHR {b}, {b}, #{rnd.randrange(16, 30)}", f"{rnd.choice(list(OLD))} {c}, {a}, {b}", f"ISHR {d}, {c}, #{rnd.randrange(3)}"]
    if cut: P = P[:cut]
    P += [f"ST R28, R{k}, #{2 * k}" for k in range(2, 2 + NI)] + [f"ST R28, F{k}, #{64 + 2 * k}" for k in range(NF)] + ["RET"]
    # the model
    exp = list(mem)
    for t in range(n):
        S0 = set()
        S = {"%blockIdx": t // T, "%blockDim": T, "%threadIdx": t % T}
        get = lambda s: int(s[1:]) & M if s[0] == "#" else S.get(s, 0)
        def put(d, v): S[d] = v & (0xFFFFFFC0 if d[0] == "F" else M)
        for line in P[:-1]:
            o, a = (line + " ").split(" ", 1); a = a.strip().split(", ")
            if a[0] == "R27" and "R27" not in S0 and o != "NOP":
                if o == "ISUB": S0.add("R27"); S["R27"] = 0
                continue
            if o == "NOP" or line.startswith("ST R27, R1"): continue
            if o == "FCVTU.32": put(a[0], f18(get(a[1]) & 0xFFFF))
            elif o == "FCVT.32" and a[2] == "1": put(a[0], int(struct.unpack("f", struct.pack("I", get(a[1])))[0]) & 0xFFFF)
            elif o == "FCVT.32": put(a[0], f18(((get(a[1]) & 0xFFFF) ^ 0x8000) - 0x8000))
            elif o == "FMUL.32": put(a[0], get(a[0]) + (16 << 23) if get(a[0]) & 0x7F800000 else get(a[0]))
            elif o == "FADD.32": put(a[0], fadd(get(a[1]), get(a[2])))
            elif o == "LD": put(a[0], exp[at(get(a[1]) + get(a[2]))])
            elif o == "ST": exp[at(get(a[0]) + get(a[2]))] = get(a[1])
            elif o == "LDC": put(a[0], ((get(a[1]) + (get(a[2]) >> 1) & 1023) * 0x9E3779B1 & M) >> 16 * (get(a[2]) & 1) & 0xFFFF)
            elif o == "LDC.F": put(a[0], (get(a[1]) + get(a[2]) & 1023) * 0x9E3779B1)
            elif o == "FMA.32": put(a[0], get(a[2]))
            elif o == "LDK": put(a[0], (1024 + get(a[1]) - 16) * 0x9E3779B1)
            elif o == "MOV": put(a[0], get(a[1]))
            elif o == "CMOV":
                if get(a[1]) & 1: put(a[0], get(a[2]))
            elif o in OP: put(a[0], int(OP[o](get(a[1]), get(a[2]))))
            else: put(a[0], OLD[o](get(a[1]), get(a[2])) & 0xFFFF)
    return P, mem, exp


def ways(rnd, lim=150):
    """threads that go different ways: ifs, loops, leaving a loop from the middle, each thread by its own values"""
    mem = [0] * 262144
    n = NB * T
    for t in range(n):
        for k in range(64): mem[t * 64 + k] = rnd.choice((rnd.getrandbits(32), rnd.getrandbits(3)))
    P = [f"IMUL R1, %blockIdx, #{T}", "IADD R1, R1, %threadIdx", "ISHL R1, R1, #7", "IOR R28, R1, #65536"] + [f"LD R{k}, R1, #{2 * k}" for k in range(2, 12)] + [f"LD F{k}, R1, #{64 + 2 * k}" for k in range(4)]
    lab = [0]
    def new(): lab[0] += 1; return f"L{lab[0]}"
    r = lambda: f"R{rnd.randrange(2, 12)}"
    f = lambda: f"F{rnd.randrange(4)}"
    def some():
        for _ in range(rnd.randrange(1, 4)):
            P.append(rnd.choice((lambda: f"{rnd.choice(('IADD', 'ISUB', 'IXOR', 'IMUL'))} {r()}, {r()}, {r()}", lambda: f"IADD {r()}, {r()}, #{rnd.getrandbits(8)}", lambda: f"LD {rnd.choice((r(), f()))}, R1, #{2 * rnd.randrange(64)}",
                                 lambda: f"ST R28, {rnd.choice((r(), f()))}, #{2 * rnd.randrange(16)}", lambda: f"FCVTU.32 {f()}, {r()}", lambda: f"ILTU {r()}, {r()}, {r()}"))())
    def cond(c):                                             # a thread's own bit, or the same for the whole warp
        P.append(rnd.choice((f"ISHR {c}, {r()}, #{rnd.randrange(3)}", f"ISHR {c}, {r()}, #{rnd.randrange(3)}", f"ISHR {c}, %blockIdx, #{rnd.randrange(2)}")))
    def part(d, out):                                        # out: where a loop round this is left to
        for _ in range(rnd.randrange(1, 3)):
            some(); x = rnd.random(); c = f"R{12 + d}"
            if d == 5 or len(P) > 420: continue
            b = rnd.choice(("BNZ", "BZ"))
            if x < .3:                                       # if
                j = new(); cond(c); P.append(f"{b} {c}, {j}, {j}"); part(d + 1, None); P.extend((f"{j}:", "JOIN"))
            elif x < .6:                                     # if .. else, the other half first or last
                j, l = new(), new(); cond(c); P.append(f"{b} {c}, {l}, {j}"); part(d + 1, None); P.extend((f"BR {j}", f"{l}:")); part(d + 1, None); P.extend((f"{j}:", "JOIN"))
            elif x < .9:                                     # a loop: 0 .. 3 turns a thread
                j, l, m = new(), new(), new(); i = f"R{18 + d}"
                P.extend((f"IAND {i}, {r()}, #3", f"{l}:", f"IEQ {c}, {i}, #0", f"BNZ {c}, {j}, {j}", f"ISUB {i}, {i}, #1")); part(d + 1, None)
                if rnd.random() < .6:                        # left from the middle, with something done on the way out
                    cond(c); P.append(f"BZ {c}, {m}, {j}"); some(); P.extend((f"BR {j}", f"{m}:")); some()
                P.extend((f"BR {l}", f"{j}:", "JOIN"))
    while len(P) < lim: part(0, None)
    P += [f"ST R28, R{k}, #{64 + 2 * k}" for k in range(2, 24)] + [f"ST R28, F{k}, #{120 + 2 * k}" for k in range(4)] + ["RET"]
    P[14:14] = [f"MOV R{k}, #0" for k in range(12, 24)]
    L, C = {}, []
    for x in P:
        if x.endswith(":"): L[x[:-1]] = len(C)
        else: C.append(x.replace(",", "").split(" "))
    exp = list(mem)
    for t in range(n):
        S, pc = {"%blockIdx": t // T, "%threadIdx": t % T}, 0
        get = lambda s: int(s[1:]) & M if s[0] == "#" else S.get(s, 0)
        def put(d, v): S[d] = v & (0xFFFFFFC0 if d[0] == "F" else M)
        while C[pc][0] != "RET":
            o, *a = C[pc]; pc += 1
            if o == "BR": pc = L[a[0]]
            elif o in ("BNZ", "BZ"):
                if get(a[0]) & 1 == (o == "BNZ"): pc = L[a[1]]
            elif o == "JOIN": pass
            elif o == "LD": put(a[0], exp[at(get(a[1]) + get(a[2]))])
            elif o == "ST": exp[at(get(a[0]) + get(a[2]))] = get(a[1])
            elif o == "MOV": put(a[0], get(a[1]))
            elif o == "FCVTU.32": put(a[0], f18(get(a[1]) & 0xFFFF))
            else: put(a[0], int(OP[o](get(a[1]), get(a[2]))))
    return P, mem, exp


def main():
    src = [os.path.join(R, "src", x) for x in sorted(os.listdir(os.path.join(R, "src"))) if x.endswith(".sv")]
    r = subprocess.run(["verilator", "--binary", "-j", "4", "-O3", "-Wno-fatal", "-Wno-lint", "-Wno-style", "-DTG_BIG", "-DTINYGPU_STATS", "--top-module", "tb_i32", f"-GT={T}", f"-GW={os.environ.get('W', '4')}", f"-GRF={os.environ.get('RF', '1')}", f"-GDUAL={os.environ.get('DUAL', '0')}", f"-GLEAN={os.environ.get('LEAN', '0')}", "--Mdir", B + "/obj", os.path.join(H, "tb_i32.sv"), *src], capture_output=True, text=True)
    if r.returncode: sys.exit(r.stderr[-3000:])
    bad = 0
    for i in range(int(sys.argv[1]) if len(sys.argv) > 1 else 10):
        P, mem, exp = (ways if i % 2 else program)(random.Random(i))
        ws = sbann.annotate(asm.assemble("\n".join(P)), True)
        assert len(ws) <= 1024, len(ws)
        open(B + "/prog.hex", "w").write("".join(f"{w:016x}\n" for w in ws)); open(B + "/mem.hex", "w").write("".join(f"{w:08x}\n" for w in mem))
        o = subprocess.run([B + "/obj/Vtb_i32"], cwd=B, capture_output=True, text=True).stdout
        got = [int(x, 16) for x in open(B + "/out.hex").read().split() if x[0] not in "/@"]
        d = [k for k in [*range(0x18000), *range(0x20000, 0x40000)] if got[k] != exp[k]]                  # (between: the threads' own)
        say = [x for x in o.splitlines() if "I32" in x or "ERROR" in x][:3]
        print(f"program {i}: {len(ws)} instructions, {say}, {'ok' if not d else f'{len(d)} words differ: ' + ' '.join(f'{k:x}:{got[k]:08x}/{exp[k]:08x}' for k in d[:6])}")
        bad += bool(d) or "done" not in o or "ERROR" in o
    print("PASS" if not bad else f"FAIL {bad}"); sys.exit(bad != 0)


if __name__ == "__main__":
    main()
