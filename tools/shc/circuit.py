#!/usr/bin/env python3
"""Compiled operations on the 138K core itself, simulated: the words of k138.py on sim/i32/tb_i32.sv, every word of the memory against sim32.py. [T=16 W=8] python3 tools/shc/circuit.py [seeds]
T138: the folder with that core (default ../tiny-gpu-138k); it is only read, a copy of its sources is built in tools/shc/build. What needs an instruction without a word yet is left out."""
import importlib.util
import os
import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor

import numpy as np

H = os.path.dirname(os.path.abspath(__file__)); T138 = os.environ.get("T138", os.path.join(H, "..", "..", "..", "tiny-gpu-138k")); T, W = int(os.environ.get("T", 4)), int(os.environ.get("W", 4)); B = os.path.join(H, "build", f"circuit{T}x{W}")
sys.path[:0] = [H, os.path.join(T138, "sim")]
spec = importlib.util.spec_from_file_location("spv_test", os.path.join(H, "test_spv.py")); test = importlib.util.module_from_spec(spec); spec.loader.exec_module(test)      # (Python has a module "test" too)
sys.path.insert(0, os.path.join(T138, "sim"))              # (again: that core's asm.py and sbann.py, not those of this repository's sim)
import asm
import k138
import sbann
import sim32
import spirv
import spv
import test_ops
U = np.uint32; NB = 12; N = T * NB                          # (threads and blocks of tb_i32.sv)
THEIRS = {"ADD": "IADD", "SUB": "ISUB", "AND": "IAND", "OR": "IOR", "XOR": "IXOR", "SHL": "ISHL", "SHR": "ISHR", "MUL": "IMUL", "MULHU": "IMULHU", "CMP.eq": "IEQ", "CMP.lt": "ILT", "CMP.ltu": "ILTU", "CMPF.eq": "FEQ", "CMPF.lt": "FLT",
          "CMPF.le": "FLE", "BITS": "MOV", "FADD": "FADD.32", "FSUB": "FSUB.32", "FMUL": "FMUL.32", "FRCP": "FRCP.32", "FCVTU": "FCVTU.32", "FMA": "FMA.32", "FMAC": "FMAC.32", "FMAI": "FMAI.32", "FMULI": "FMULI.32", "MIN16": "MIN", "MAX16": "MAX"}


def build():
    src = os.path.join(B, "src"); shutil.rmtree(B, ignore_errors=True); os.makedirs(src)
    for f in sorted(os.listdir(os.path.join(T138, "src"))):
        if f.endswith(".sv"):
            shutil.copy(os.path.join(T138, "src", f), src)
    b = open(os.path.join(T138, "sim", "i32", "tb_i32.sv")).read()      # (its constants c[16] ..: a file instead of a formula)
    b, n = re.subn(r"\{21'd0, (cra\[\w+\])\} \* 32'h9E3779B1", r"uni[{~\1[10], \1[3:0]}]", b); assert n == 1, "tb_i32.sv makes its constants in another way now"
    b, n = re.subn(r"assign zc\[q\] = cq;", "assign zc[q] = cq; reg [31:0] cq2; always @(posedge clk) cq2 <= uni[{~cra[q][10], cra[q][3:0] - 4'd1}]; assign zc2[q] = cq2;", b); assert n == 1; b, n = re.subn(r"\.c2_q\(zc\)", ".c2_q(zc2)", b); assert n == 1      # (the word before: raster_x.sv)
    b, n = re.subn(r"(wire \[10:0\] cra)", r"wire [31:0] zc2 [TG-1:0]; \1", b); assert n == 1; b, n = re.subn(r"(module tb_i32[^;]*;)", r'\1 reg [31:0] uni [0:31]; initial $readmemh("uni.hex", uni);', b); assert n == 1; b, n = re.subn(r"(localparam [^;]*), NB = 12", r'\1; int NB; initial if (!$value$plusargs("blocks=%d", NB)) NB = 12; localparam ZZ = 0', b); assert n == 1; open(B + "/tb_i32.sv", "w").write(b)
    r = subprocess.run(["verilator", "--binary", "-j", "3", "-O3", "-Wno-fatal", "-Wno-lint", "-Wno-style", "-DTINYGPU_STATS", "--top-module", "tb_i32", f"-GT={T}", f"-GW={W}", "--Mdir", B + "/obj", B + "/tb_i32.sv", *(os.path.join(src, f) for f in sorted(os.listdir(src)))],
                       capture_output=True, text=True)
    if r.returncode:
        sys.exit(r.stderr[-3000:])


def theirs(l):
    """a line in the way sim/asm.py writes it"""
    op, _, r = l.strip().partition(" "); a = [x.strip() for x in r.split(",")]; b = op if op in THEIRS else op.replace(".F", "")
    if b in ("LD", "ST"):
        q = a[0 if b == "ST" else 1][1:-1].split(" + "); n = q[1] if len(q) > 1 else "#0"; return f"ST {q[0]}, {a[1]}, {n}" if b == "ST" else f"LD {a[0]}, {q[0]}, {n}"
    if op in ("FCVTS", "FCVTI"):
        return f"FCVT.32 {a[0]}, {a[1]}, {int(op == 'FCVTI')}"
    return f"{THEIRS.get(b, b)} " + ", ".join(f"#{k138._imm(x)}" if x[0] == "#" else x for x in a)


def words(text):
    """-> the program for the circuit (every word like asm.py's), or the operation that has no word yet"""
    w = k138.words(text); no = next((l.split()[0] for l, x in w if x is None and not l.endswith(":")), None)
    if no:
        return no
    a = asm.assemble("\n".join(l if l.endswith(":") or l.split()[0] in ("BNZ", "BZ", "BR", "JOIN", "EMITR") else "RET" if l.strip() == "EXIT" else theirs(l) for l, _ in w)); w = [x for x in w if x[1] is not None]; assert len(a) == len(w)
    for (l, x), y in zip(w, a):
        l = l.strip(); kind = 3 << (23 if l[:2] == "ST" else 13) if re.match(r"(ST|LD)[ .]", l) else 0; assert y == x & ~kind, (l, hex(y), hex(x))      # (asm.py does not write the kind of memory)
    return sbann.annotate([x for _, x in w], True)


def both(sh, ws, mem, const, n, sr, tri=()):
    """runs the program on the circuit and on sim32.py -> None or where the memory differs; mem: 2^18 words, what sim32.py leaves there; the upper half is a part of the whole memory (addresses with bit 22: byte FAR on)"""
    m = sim32.Machine(sh.text, mem[:131072], const, tri, frame=sh.info["frame"], fp18=True, k138=sh.info); m.far = mem[131072:]; m.launch(n, sr); mem[32768: 65536] = m.r1; at = tempfile.mkdtemp(dir=B)
    for f, k, w in (("prog", 16, ws), ("mem", 8, mem), ("uni", 8, [*m.uni, *m.tri[:16]])):
        open(f"{at}/{f}.hex", "w").write("".join(f"{x:0{k}x}\n" for x in w))
    o = subprocess.run([B + "/obj/Vtb_i32", f"+blocks={n // T}"], cwd=at, capture_output=True, text=True).stdout; got = np.array([int(x, 16) for x in open(at + "/out.hex").read().split() if x[0] not in "/@"], U)
    REAL(m, n, sr, warp=T); mem[32768: 65536] = m.r1; own = 32768 + m.own if sh.info["frame"] else 65536; got[own: 65536] = mem[own: 65536]; bad = np.nonzero(got != mem)[0]; shutil.rmtree(at)      # (which warp gets which place is the circuit's affair)
    return None if re.search(r"I32 +done cycles", o) and "ERROR" not in o and not len(bad) else f"{o.strip()[:90]!r}: " + "; ".join(f"word {b:x}: {got[b]:08x}, model {mem[b]:08x}" for b in bad[:3]) + f" ({len(bad)} words)"


REAL = sim32.Machine.run; FAR = 4 * sim32.FAR


def pixels(sh, mem, sr):
    """tb_i32.sv has no rasterizer: where the pixels are comes from the memory (byte 0x10000), colour and depth go there (0x14000) -> a shader that does so"""
    n = len(sr["dx"]); mem[0x4000: 0x4000 + 2 * n: 2] = sr["dx"].astype(np.float32).view(U); mem[0x4001: 0x4001 + 2 * n: 2] = sr["dy"].astype(np.float32).view(U)
    at = lambda r, a: [f"    MUL {r}, R29, #{T}", f"    ADD {r}, {r}, R31", f"    SHL {r}, {r}, #2", f"    ADD {r}, {r}, #{a}"]; out = [*at("R4", 0x8000), "    LD.F F0, [R4], @g", "    LD.F F1, [R4 + #2], @g"]
    for l in sh.text.split("\n"):
        if l.split()[:1] == ["EMITR"]:
            c, z = l.replace(",", "").split()[1:]; r = next(f"R{k}" for k in range(3) if f"R{k}" not in (c, z)); out += [*at(r, 0xA000), f"    ST [{r}], {c}, @g", f"    ST [{r} + #2], {z}, @g", "    EXIT"]
        else:
            out.append(l)
    return spv.Shader("\n".join(out), sh.info, sh.data, sh.cpp, sh.ir)


def one(job):
    """-> [(name, what differs or which operation has no word, instructions)]"""
    k, seed = job; import random
    if isinstance(k, str):                                  # a test of test_spv.py: each of its runs that fills whole warps goes to the circuit too
        res = []; made = []; comp = spv.compile
        def compiled(*a, **b):
            made.append(comp(*a, **{**b, "tri": 12})); return made[-1]      # (tb_i32.sv has 12 numbers a triangle)
        def run(m, n, sr, warp=4):
            sh = made[-1]; sh.info.setdefault("words", 0); ws = words(sh.text)
            REAL(m, n, sr, warp) if n % T else None
            if n % T and k in ("triangle", "skin", "skinned"):         # (more vertices, so that the warps are full: what they read is the same for both)
                n = -(-n // T) * T; sr = {a: b[0] + np.arange(n) * (b[1] - b[0]) if np.ndim(b) else b for a, b in sr.items()}; mem = np.zeros(262144, U); mem[: len(m.mem)] = m.mem; res.append((k, both(sh, ws, mem, m.const, n, sr), len(ws))); return m.emitted
            if k == "toon":
                mem = np.zeros(262144, U); mem[: len(m.mem)] = m.mem; mem[131072: 131072 + len(m.mem)] = m.mem; const = m.const.copy()
                for d in sh.info["descriptors"].values():   # (the textures: far away)
                    const[d // 4] += U(FAR)
                p = pixels(sh, mem, {a: b.astype(np.float32) for a, b in sr.items()}); ws = words(p.text)
                res.append((k, ws, 0) if isinstance(ws, str) else (k, both(p, ws, mem, const, n, sr, m.tri), len(ws))); return REAL(m, n, sr, warp)
            if isinstance(ws, str) or n % T or len(m.mem) > 32768:
                res.append((k, ws if isinstance(ws, str) else "warps that are not full", 0))
                if n % T:
                    return m.emitted
            else:
                mem = np.zeros(262144, U); mem[: len(m.mem)] = m.mem; res.append((k, both(sh, ws, mem, m.const, n, sr), len(ws)))
            return REAL(m, n, sr, warp)
        spv.compile, sim32.Machine.run = compiled, run
        try:
            test.WARP[0] = T; _, bad = getattr(test, k)(random.Random(seed), T, None, True)
        finally:
            spv.compile, sim32.Machine.run = comp, REAL
        return res + [(k, str(x), 1) for x in bad[:1]]
    name, t, body, f, kind, tol = test_ops.OPS[k]; mem = np.zeros(262144, U); mem[: 4 * N] = np.array(test_ops.inputs(kind, N, random.Random(seed)), U).ravel()
    sh = spv.compile(spirv.assemble(test_ops.source(test_ops.OPS[k])), target="138k", threads=T); d = sh.info["descriptors"]; const = np.zeros(1024, U)
    const[d[0, 0] // 4: d[0, 0] // 4 + 2] = 0, 16 * N; const[d[0, 1] // 4: d[0, 1] // 4 + 2] = FAR + 16 * N, 4 * N; ws = words(sh.text)
    return [(name, ws, 0) if isinstance(ws, str) else (name, both(sh, ws, mem, const, N, dict(wgx=np.arange(N), wgy=0, wgz=0, lidx=0)), len(ws))]


def main():
    seeds = int(sys.argv[1]) if len(sys.argv) > 1 else 1; count = int(os.environ.get("PROGRAMS", 60))
    if not os.environ.get("KEEP"):
        build()
    jobs = [(k, s) for k in range(len(test_ops.OPS)) for s in range(seeds)] + [(k, s) for k in ("collatz", "blur", "layout", "triangle", "skin", "skinned", "toon") for s in range(seeds)] + [("randoms", s) for s in range(count)]
    with ProcessPoolExecutor(int(os.environ.get("JOBS", 3))) as p:
        r = [x for l in p.map(one, jobs, chunksize=4) for x in l]
    out = sorted({(a, w) for a, w, n in r if n == 0}); bad = [(a, w) for a, w, n in r if n and w]; ran = {a for a, _, n in r if n}; names = {o[0] for o in test_ops.OPS}
    for a, w in bad[:12]:
        print("BAD", a, w)
    print(f"left out: {out}"); print(f"{'FAIL' if bad else 'PASS'}: {T} threads x {W} warps: {len(ran & names)} operations, whole: {sorted(ran - names)}, {sum(n > 0 for *_, n in r)} runs on the circuit, mismatches={len(bad)}"); sys.exit(bool(bad))


if __name__ == "__main__":
    main()
