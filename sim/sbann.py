"""Barrier fields for the core's SB=2 mode (core_pipe_wide.sv): the hardware keeps only a
count of the warp's FP instructions and loads in flight and one pending TEX; each
instruction says how long to wait for them. Integer results (WB 3 cycles after issue) are
checked by the hardware against the instructions in READ / EXEC / WB.

Field (4 bits; ins[19:16] for CONST, ins[11:8] for BR, ins[3:0] otherwise; all of them are
unused by the instruction itself, so an annotated program runs the same on SB=0 / SB=1):
  bits 1:0  issue only when at most n FP instructions of this warp are in flight (3: don't wait)
  bit 2     1: don't wait for the pending loads (0: until none is)
  bit 3     1: don't wait for a pending TEX
0 everywhere is the safe default (wait for everything). FP instructions complete in order
(FMA=0), so "at most n in flight" means every FP instruction but the n most recent is done.
annotate(words) -> words with the fields set: per straight-line run, the smallest wait that
covers every source (and, for a writer, every pending write of another kind to its register).
Branch targets start from "unknown" (wait for everything).
"""

NOWAIT = 0b1111


def _field_pos(w):
    op = w >> 28
    if op == 0x9:
        return 16
    if op == 0x1:
        return 8
    return 0


def _info(w, fr=False):
    """-> (kind, reads, writes): kind 'fp', 'mem', 'st', 'tex', 'int' or None; registers as
    ('i', n) / ('f', n) (fr: FPRF, FP registers in a file of their own) and 'nzp'"""
    op = w >> 28
    rd, rs, rt = (w >> 23) & 31, (w >> 18) & 31, (w >> 13) & 31
    f32 = (w >> 12) & 1
    I = lambda n: ("i", n)
    F = lambda n: ("f", n)
    P = lambda n: {I(n & ~1), I(n | 1)}          # FP32-18 register pair (fr = False)
    reads, writes, kind = set(), set(), None
    if 0xA <= op <= 0xE:
        kind = "fp"
        if op == 0xE:
            k = (w >> 10) & 3
            if fr:
                reads.add(I(rs) if k == 0 else F(rs))
                writes.add(I(rd) if k in (1, 2) else F(rd))     # kind 2: the high half, to an integer register
            else:
                reads |= P(rs) if (f32 and k != 0) else {I(rs)}
                wide = (not f32) if k == 2 else (f32 if k in (0, 3) else False)
                writes |= P(rd) if wide else {I(rd)}
        else:
            if fr:
                reads |= {F(rs), F(rt)}
            else:
                reads |= (P(rs) | P(rt)) if f32 else {I(rs), I(rt)}
            if op == 0xD:
                writes.add("nzp")
            else:
                writes |= {F(rd)} if fr else (P(rd) if f32 else {I(rd)})
    elif op == 0x7:
        kind, reads, writes = "mem", {I(rs)}, {F(rd) if (fr and (w >> 4) & 1) else I(rd)}
    elif op == 0x8:
        kind, reads = "st", {I(rs), F(rt) if (fr and (w >> 4) & 1) else I(rt)}
    elif op == 0x0:
        sub = (w >> 8) & 15
        if sub == 1:
            kind, reads, writes = "tex", {I(rs), I(rt)}, {I(rd)}
        elif sub == 2:
            reads = {I(rs), I(rt)}
        elif 3 <= sub <= 8:
            kind, reads, writes = "int", {I(rs), I(rt)}, {I(rd)}
        elif sub == 9:
            kind, reads, writes = "int", {I(rs)}, {F(rd) if (fr and f32) else I(rd)}
    elif op in (0x3, 0x4, 0x5, 0x6):
        kind, reads, writes = "int", {I(rs), I(rt)}, {I(rd)}
    elif op == 0x2:
        kind, reads, writes = "int", {I(rs), I(rt)}, {"nzp"}
    elif op == 0x9:
        kind, writes = "int", {F(rd) if (fr and (w >> 22) & 1) else I(rd)}
    elif op == 0x1:
        reads = {"nzp"}
    ok = lambda r: r == "nzp" or r[0] == "f" or r[1] < 29
    return kind, {r for r in reads if ok(r)}, {r for r in writes if ok(r)}


def annotate(words, fr=False):
    targets = {w & 0xFF for w in words if (w >> 28) == 0x1}
    out = []
    fp = []                 # register sets written by the FP instructions in flight, oldest first
    mem, tex = set(), set()
    for pc, w in enumerate(words):
        pos = _field_pos(w)
        w &= ~(0xF << pos)
        if pc in targets:   # unknown: wait for everything (field 0)
            out.append(w)
            fp, mem, tex = [], set(), set()
            kind, reads, writes = _info(w, fr)
        else:
            kind, reads, writes = _info(w, fr)
            need = set(reads)
            if kind != "fp":
                need_fp = need | writes          # a write that would land before an older FP write
            else:
                need_fp = need
            n = 3
            for i in range(len(fp)):
                if fp[i] & need_fp:
                    n = min(n, len(fp) - 1 - i)
            n = min(n, 3)
            if n < 3:
                n = min(n, 2)
                fp = fp[len(fp) - n:] if n else []
            mw = bool((need | (writes if kind != "mem" else set())) & mem)
            tw = bool((need | (writes if kind != "tex" else set())) & tex)
            if mw:
                mem = set()
            if tw:
                tex = set()
            field = n | ((0 if mw else 1) << 2) | ((0 if tw else 1) << 3)
            out.append(w | (field << pos))
        if kind == "fp":
            fp.append(writes)
        elif kind == "mem":
            mem |= writes            # loads of a warp overlap (core MPW): all pending ones count
        elif kind == "tex":
            tex = set(writes)
    return out


def for_env(words, env):
    """annotate when the build is SB=2 (FPRF=1: file-aware); otherwise unchanged"""
    if str(env.get("SB", "0")) == "2":
        return annotate(words, str(env.get("FPRF", "0")) == "1")
    return words
