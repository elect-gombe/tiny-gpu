"""Tiny assembler for the wide tiny-gpu ISA (32-bit instructions, 32 registers).

Encoding: op[31:28] rd[27:23] rs[22:18] rt[17:13]; CONST imm16[15:0];
BRnzp nzp[27:25] (n=bit 27, z=bit 26, p=bit 25) target: bits 7:0 in [7:0], bits 9:8 in [13:12] (10-bit PC).
CMP rs, rt: n: thread 0's rs != rt, z: equal, p: != and rs < 0 in all threads (so BRnp is BRn after a CMP; CMP rs, %threadIdx; BRp skip: none of the warp needs it).
R29 = %blockIdx, R30 = %blockDim, R31 = %threadIdx.
LDR / STR: optional #k (address offset 0..63, ins[10:5]) and @r (data region, ins[12:11]).
Opcode 0 group (sub-op ins[11:8]): TEX rd, rs, rt (1), EMIT rs, rt (2),
AND / OR / SHL / SHR rd, rs, rt (3..6), CSCALE rd, rs, rt (7), MULHU rd, rs, rt (8), MIN / MAX rd, rs, rt (10, 11; signed), SHADE rd, rs, rt (12: rt < 0: the colour rs darker);
FP: FADD / FSUB / FMUL rd, rs, rt, FCMP rs, rt, FCVT rd, rs, kind (0 int16 -> float,
1 float -> int16, 2 -> the other format), FRCP rd, rs; add .32 for FP32-18 (register pairs).
EMITR rs, rt = EMIT that also ends the warp.
Usage: python3 sim/asm.py in.s out.hex
"""
import re, sys

OPS = {"NOP": 0, "BR": 1, "CMP": 2, "ADD": 3, "SUB": 4, "MUL": 5, "DIV": 6,
       "LDR": 7, "STR": 8, "CONST": 9, "RET": 15}
GROUP0 = {"TEX": 1, "EMIT": 2, "EMITR": 2, "EMITRZ": 2, "AND": 3, "OR": 4, "SHL": 5, "SHR": 6, "CSCALE": 7, "MULHU": 8, "LDC": 9, "MIN": 10, "MAX": 11, "SHADE": 12}
# FMAC.32 fd, fs, #k = fs * C[k] + C[k - 1]; FMAI.32 rd, fs, ft, #k = FMA with an int16 result in an integer register, FMACI.32 rd, fs, #k = FMAC with one; EMITRZ = EMITR with the depth's top bit inverted (int16 -> 0 .. 65535)
FPOPS = {"FADD": 0xA, "FSUB": 0xB, "FMUL": 0xC, "FCMP": 0xD, "FCVT": 0xE, "FRCP": 0xE, "FMA": 0xC, "FMAC": 0xC, "FMAI": 0xC, "FMACI": 0xC}
SPECIAL = {"%blockidx": 29, "%blockdim": 30, "%threadidx": 31}

def reg(t):
    t = t.strip().lower()
    if t in SPECIAL:
        return SPECIAL[t]
    m = re.fullmatch(r"[rf](\d+)", t)          # F0..F31: the FP file (FPRF), same field
    if not m or int(m.group(1)) > 31:
        raise ValueError(f"bad register {t}")
    return int(m.group(1))

def kf(s, b):
    """a constant's number 0 .. 31: bits 10:7 and 4"""
    k = int(s, b)
    assert 0 <= k < 32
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
        if m in FPOPS:
            op = FPOPS[m] << 28
            if m == "FCMP":
                word = op | (reg(args[0]) << 18) | (reg(args[1]) << 13)
            elif m == "FCVT":
                word = op | (reg(args[0]) << 23) | (reg(args[1]) << 18) | (int(args[2], 0) << 10)
            elif m == "FMAI":
                word = op | (reg(args[0]) << 23) | (reg(args[1]) << 18) | (reg(args[2]) << 13) | (1 << 11) | kf(args[3].lstrip("#"), 0) | (1 << 5)
            elif m == "FMA":   # rd = rs * C[k] + rt, C: the warp's triangle constant words
                word = op | (reg(args[0]) << 23) | (reg(args[1]) << 18) | (reg(args[2]) << 13) | (1 << 11) | kf(args[3].lstrip("#"), 0)
            elif m in ("FMAC", "FMACI"):  # rd = rs * C[k] + C[k - 1]
                word = op | (reg(args[0]) << 23) | (reg(args[1]) << 18) | (1 << 11) | kf(args[2].lstrip("#"), 0) | (1 << 6) | ((m == "FMACI") << 5)
            elif m == "FRCP":
                word = op | (reg(args[0]) << 23) | (reg(args[1]) << 18) | (3 << 10)
            else:
                word = op | (reg(args[0]) << 23) | (reg(args[1]) << 18) | (reg(args[2]) << 13)
            out.append(word | (f32 << 12))
            continue
        if m.startswith("BR"):
            flags = m[2:] or "NZP"
            nzp = (4 if "N" in flags else 0) | (2 if "Z" in flags else 0) | (1 if "P" in flags else 0)
            word = (OPS["BR"] << 28) | (nzp << 25) | (labels[args[0]] & 0xFF) | ((labels[args[0]] >> 8 & 3) << 12)
        elif m in ("ADD", "SUB", "MUL", "DIV"):
            word = (OPS[m] << 28) | (reg(args[0]) << 23) | (reg(args[1]) << 18) | (reg(args[2]) << 13)
        elif m == "CMP":
            word = (OPS[m] << 28) | (reg(args[0]) << 18) | (reg(args[1]) << 13)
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
                word = (OPS[m] << 28) | (reg(args[0]) << 23) | (reg(args[1]) << 18)
            else:
                word = (OPS[m] << 28) | (reg(args[0]) << 18) | (reg(args[1]) << 13)
            word |= (r_ << 11) | (k << 5) | (ff << 4)
        elif m == "CONST":
            word = (OPS[m] << 28) | (reg(args[0]) << 23) | (int(args[1].lstrip("#"), 0) & 0xFFFF) | (ff << 22)
        elif m in GROUP0:
            if m == "LDC":     # LDC rd, rs, #k: 16-bit constant word k after rs's 32-bit word address
                k = int(args[2].lstrip("#"), 0)
                if ff:         # LDC.F fd, rs, #k: the 32-bit constant word k
                    k = 2 * k
                word = (reg(args[0]) << 23) | (reg(args[1]) << 18) | ((k & 31) << 13) | (GROUP0[m] << 8) | (ff << 12)
            elif m in ("EMIT", "EMITR", "EMITRZ"):
                word = (reg(args[0]) << 18) | (reg(args[1]) << 13) | (GROUP0[m] << 8) | ((m != "EMIT") << 12) | ((m == "EMITRZ") << 4)
            else:
                word = (reg(args[0]) << 23) | (reg(args[1]) << 18) | (reg(args[2]) << 13) | (GROUP0[m] << 8)
        elif m in ("RET", "NOP"):
            word = OPS[m] << 28
        else:
            raise ValueError(f"unknown instruction {line}")
        out.append(word)
    return (out, labels) if want_labels else out

if __name__ == "__main__":
    words = assemble(open(sys.argv[1]).read())
    open(sys.argv[2], "w").write("".join(f"{w:08x}\n" for w in words))
