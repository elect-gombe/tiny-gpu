"""Tiny assembler for the wide tiny-gpu ISA (32-bit instructions, 32 registers).

Encoding: op[31:28] rd[27:23] rs[22:18] rt[17:13]; CONST imm16[15:0];
BRnzp nzp[27:25] (n=bit 27, z=bit 26, p=bit 25) target: bits 7:0 in [7:0], bits 9:8 in [13:12] (10-bit PC).
CMP rs, rt: n: thread 0's rs != rt, z: equal, p: != and rs < 0 in all threads (so BRnp is BRn after a CMP; CMP rs, %threadIdx; BRp skip: none of the warp needs it).
R29 = %blockIdx, R30 = %blockDim, R31 = %threadIdx.
LDR / STR: optional #k (address offset 0..63, ins[10:5]) and @r (data region, ins[12:11]).
Opcode 0 group (sub-op ins[11:8]): TEX rd, rs, rt (1; TEX.L: ins[12], bilinear, 138K), EMIT rs, rt (2),
AND / OR / SHL / SHR rd, rs, rt (3..6), CSCALE rd, rs, rt (7), MULHU rd, rs, rt (8), MIN / MAX rd, rs, rt (10, 11; signed), SHADE rd, rs, rt (12: rt < 0: the colour rs darker);
FP: FADD / FSUB / FMUL rd, rs, rt, FCMP rs, rt, FCVT rd, rs, kind (0 int16 -> float,
1 float -> int16, 2 -> the other format), FRCP rd, rs; add .32 for FP32-18 (register pairs).
EMITR rs, rt = EMIT that also ends the warp.
Usage: python3 sim/asm.py in.s out.hex
A word a line. A program with 64-bit instructions (I32, or REGS=64): two words a instruction, the low one first.
"""
import os, re, sys

OPS = {"NOP": 0, "BR": 1, "CMP": 2, "ADD": 3, "SUB": 4, "MUL": 5, "DIV": 6,
       "LDR": 7, "STR": 8, "CONST": 9, "RET": 15}
GROUP0 = {"TEX": 1, "TEX.L": 1, "TEX.LF": 1, "EMIT": 2, "EMITR": 2, "EMITRZ": 2, "AND": 3, "OR": 4, "SHL": 5, "SHR": 6, "CSCALE": 7, "MULHU": 8, "LDC": 9, "MIN": 10, "MAX": 11, "SHADE": 12}
# FMAC.32 fd, fs, #k = fs * C[k] + C[k - 1]; FMAI.32 rd, fs, ft, #k = FMA with an int16 result in an integer register; EMITRZ = EMITR with the depth's top bit inverted (int16 -> 0 .. 65535)
FPOPS = {"FADD": 0xA, "FSUB": 0xB, "FMUL": 0xC, "FCMP": 0xD, "FCVT": 0xE, "FCVTU": 0xE, "FRCP": 0xE, "FMA": 0xC, "FMAC": 0xC, "FMAI": 0xC, "FMULI": 0xC}
# 32-bit integers (core I32, 64-bit instructions): opcode 6, what in bits 11:7, an immediate #n in bits 63:32 instead of rt; F0.. as an operand or
# result: the FP file. CMOV rd, rs, rt: only in the threads where bit 0 of rs is 1. MOV rd, rt. LD rd, rs, #n / ST rs, rt, #n: 32 bits at rs + n, in 16-bit words (even)
I32 = {"IADD": 0, "ISUB": 1, "IAND": 2, "IOR": 3, "IXOR": 4, "ISHL": 5, "ISHR": 6, "IMUL": 7, "IMULHU": 8, "IEQ": 9, "ILT": 10, "ILTU": 11, "CMOV": 12, "MOV": 13,
       "FEQ": 14, "FLT": 15, "FLE": 16, "LD": 17, "ST": 18, "LDK": 19, "BNZ": 20, "BZ": 21, "JOIN": 22, "FSAT": 23}      # LDK rd, #k: constant k, 0 .. 15 the triangle's, 16 .. 31 the frame's
# BNZ / BZ rs, L, J: the threads whose rs has bit 0 set / clear go to L, the others on; they meet at J, where a JOIN stands (every way must come there)
SPECIAL = {"%blockidx": 29, "%blockdim": 30, "%threadidx": 31}

def reg(t):
    t = t.strip().lower()
    if t in SPECIAL:
        return SPECIAL[t]
    m = re.fullmatch(r"[rf](\d+)", t)          # F0..F31: the FP file (FPRF), same field
    if not m or int(m.group(1)) >= REGS or (t[0] == 'r' and 29 <= int(m.group(1)) <= 31 and REGS > 32):
        raise ValueError(f"bad register {t}")
    return int(m.group(1))

REGS = int(os.environ.get("REGS", "32"))     # 64: 64-bit instructions
HI = {23: 32, 18: 33, 13: 34}


def R(t, sh):
    n = reg(t)
    return (n & 31) << sh | (n >> 5) << HI[sh]


def K(s):
    k = int(s.lstrip("#"), 0)
    assert 0 <= k < 32, s                    # a constant's number: bits 10:7 and 4
    return (k & 15) << 7 | (k >> 4) << 4


def assemble(src, want_labels=False):
    lines, labels = [], {}
    for raw in src.splitlines():
        line = raw.split(";")[0].strip()
        if not line:
            continue
        if line.endswith(":"):
            labels[line[:-1].strip()] = len(lines)
            continue
        lines.append(line)
    out = []
    for line in lines:
        mnem, _, rest = line.partition(" ")
        args = [a.strip() for a in rest.split(",")] if rest.strip() else []
        m = mnem.upper()
        f32 = ff = 0
        if m.endswith(".32"):
            m, f32 = m[:-3], 1
        if m.endswith(".F"):        # FPRF: LDR.F / STR.F (two words, F data register), LDC.F, CONST.F
            m, ff = m[:-2], 1
        if m in I32:
            k, d, a, b, n = I32[m], None, None, None, None
            if m == "JOIN":
                out.append(6 << 28 | k << 7 | 1 << 12); continue
            if m in ("BNZ", "BZ"):
                l, j = labels[args[1]], labels[args[2]]
                out.append(6 << 28 | k << 7 | 1 << 12 | R(a := args[0], 18) | (l | (l == j) << 10 | j << 16 | (len(out) + 1 == j) << 26) << 32); continue
            if m in ("MOV", "LDK"):
                d, b = args
            elif m == "LD":
                d, a, b = args[0], args[1], args[2] if len(args) > 2 else "#0"
            elif m == "ST":
                a, b, n = args[0], args[1], args[2] if len(args) > 2 else "#0"
            else:
                d, a, b = args
            isf = lambda t: t is not None and t.lower().startswith("f")
            word = 6 << 28 | k << 7 | isf(d) << 4 | isf(a) << 6 | isf(b) << 5
            if d is not None:
                word |= R(d, 23)
            if a is not None:
                word |= R(a, 18)
            if b.startswith("#"):
                n = b; word |= 1 << 12
            else:
                word |= R(b, 13)
            if n is not None:
                word |= (int(n[1:], 0) & 0xFFFFFFFF) << 32
            out.append(word)
            continue
        fk = 0                                       # FMAI.32:2 (FMULI, FCVT .., 1, FCVTU): the field
        M0 = m
        if ":" in m: m, fk = m.split(":"); fk = int(fk); m, f32 = (m[:-3], 1) if m.endswith(".32") else (m, f32)
        if m in ("SETF", "LERP8", "PK565", "UP565", "MOD565", "HADD565"):   # SETF rs | SETF:k rs (byte k); LERP8 rd, ra, rb | #0; PK565 / UP565[:1] rd, rs (1: red and blue change places): 138K, core_pipe_wide.sv PXU
            mo = ("SETF", "LERP8", "PK565", "UP565", "MOD565", "HADD565").index(m) + 1; hi = mo << 3; d = "R31" if mo == 1 else args[0]; a = args[0] if mo == 1 else args[1]
            if mo == 1: hi |= (4 | fk) if ":" in M0 else 0
            elif mo == 2: hi |= (args[2] == "#0") << 6
            else: hi |= fk << 6
            out.append(FPOPS["FCVT"] << 28 | R(d, 23) | R(a, 18) | (R(args[2], 13) if mo in (2, 5, 6) and args[2] != "#0" else 0) | 1 << 12 | 1 << 10 | hi << 32); continue
        if m in FPOPS:
            op = FPOPS[m] << 28
            if m == "FCMP":
                word = op | R(args[0], 18) | R(args[1], 13)
            elif m == "FCVTU":                       # FCVTU.32 fd, rs: rs's low 16 bits, unsigned (core I32)
                word = op | R(args[0], 23) | R(args[1], 18) | (1 << 9)
            elif m == "FCVT":
                word = op | R(args[0], 23) | R(args[1], 18) | (int(args[2], 0) << 10)
            elif m == "FMULI":                       # FMULI.32 rd, fs, ft: rd (integer) = int(fs * ft), as FMAI
                word = op | R(args[0], 23) | R(args[1], 18) | R(args[2], 13) | (1 << 5)
            elif m == "FMAI":
                word = op | R(args[0], 23) | R(args[1], 18) | R(args[2], 13) | (1 << 11) | K(args[3]) | (1 << 5)
            elif m == "FMA":   # rd = rs * C[k] + rt, C: the warp's triangle constant words
                word = op | R(args[0], 23) | R(args[1], 18) | R(args[2], 13) | (1 << 11) | K(args[3])
            elif m == "FMAC":  # rd = rs * C[k] + C[k - 1]
                word = op | R(args[0], 23) | R(args[1], 18) | (1 << 11) | K(args[2]) | (1 << 6)
            elif m == "FRCP":
                word = op | R(args[0], 23) | R(args[1], 18) | (3 << 10)
            else:
                word = op | R(args[0], 23) | R(args[1], 18) | R(args[2], 13)
            out.append(word | (f32 << 12) | fk << 32)
            continue
        if m.startswith("BR"):
            flags = m[2:] or "NZP"
            nzp = (4 if "N" in flags else 0) | (2 if "Z" in flags else 0) | (1 if "P" in flags else 0)
            word = (OPS["BR"] << 28) | (nzp << 25) | (labels[args[0]] & 0xFF) | ((labels[args[0]] >> 8 & 3) << 12)
        elif m in ("ADD", "SUB", "MUL", "DIV"):
            word = (OPS[m] << 28) | R(args[0], 23) | R(args[1], 18) | R(args[2], 13)
        elif m == "CMP":
            word = (OPS[m] << 28) | R(args[0], 18) | R(args[1], 13)
        elif m in ("LDR", "STR"):
            # LDR rd, rs[, #k][, @r] / STR rs, rt[, #k][, @r]: address rs + k (k 0..63) in data
            # region r (0..3), for the 18-bit data address of band_host_system (dmem_sd.sv)
            k = r_ = 0
            for x in args[2:]:
                if x.startswith("#"):
                    k = int(x[1:], 0); assert 0 <= k < 64, line
                elif x.startswith("@"):
                    r_ = int(x[1:], 0); assert 0 <= r_ < 4, line
                else:
                    raise ValueError(f"bad operand {x} in {line}")
            if m == "LDR":
                word = (OPS[m] << 28) | R(args[0], 23) | R(args[1], 18)
            else:
                word = (OPS[m] << 28) | R(args[0], 18) | R(args[1], 13)
            word |= (r_ << 11) | (k << 5) | (ff << 4)
        elif m == "CONST":
            word = (OPS[m] << 28) | R(args[0], 23) | (int(args[1].lstrip("#"), 0) & 0xFFFF) | (ff << 22)
        elif m in GROUP0:
            if m == "LDC":     # LDC rd, rs, #k: 16-bit constant word k after rs's 32-bit word address
                k = int(args[2].lstrip("#"), 0)
                if ff:         # LDC.F fd, rs, #k: the 32-bit constant word k
                    k = 2 * k
                word = R(args[0], 23) | R(args[1], 18) | ((k & 31) << 13) | (GROUP0[m] << 8) | (ff << 12)
            elif m in ("EMIT", "EMITR", "EMITRZ"):
                word = R(args[0], 18) | R(args[1], 13) | (GROUP0[m] << 8) | ((m != "EMIT") << 12) | ((m == "EMITRZ") << 4)
            else:
                word = R(args[0], 23) | R(args[1], 18) | R(args[2], 13) | (GROUP0[m] << 8) | ((m in ("TEX.L", "TEX.LF")) << 12) | ((m == "TEX.LF") << 6)
        elif m in ("RET", "NOP"):
            word = OPS[m] << 28
        else:
            raise ValueError(f"unknown instruction {line}")
        out.append(word)
    return (out, labels) if want_labels else out

if __name__ == "__main__":
    src = open(sys.argv[1]).read(); words = assemble(src)
    if REGS > 32 or any(l.split(";")[0].split()[0].upper() in I32 for l in src.splitlines() if l.split(";")[0].strip()):
        words = [x for w in words for x in (w & 0xFFFFFFFF, w >> 32)]
    open(sys.argv[2], "w").write("".join(f"{w:08x}\n" for w in words))
