"""Barrier fields for the core's SB=2 mode (core_pipe_wide.sv): the hardware keeps only a
count of the warp's FP instructions in flight, one pending load and one pending TEX; each
instruction says how long to wait for them. Integer results (WB 3 cycles after issue) are
checked by the hardware against the instructions in READ / EXEC / WB.

Field (4 bits; ins[19:16] for CONST, ins[11:8] for BR, ins[3:0] otherwise; all of them are
unused by the instruction itself, so an annotated program runs the same on SB=0 / SB=1):
  bits 1:0  issue only when at most n FP instructions of this warp are in flight (3: don't wait)
  bit 2     1: don't wait for a pending load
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


def _pair(r):
    return {r & ~1, r | 1}


def _info(w):
    """-> (kind, reads, writes): kind 'fp', 'mem', 'tex', 'int' or None; regs as sets ('nzp' too)"""
    op = w >> 28
    rd, rs, rt = (w >> 23) & 31, (w >> 18) & 31, (w >> 13) & 31
    f32 = (w >> 12) & 1
    reads, writes, kind = set(), set(), None
    if 0xA <= op <= 0xE:
        kind = "fp"
        if op == 0xE:
            k = (w >> 10) & 3
            reads |= _pair(rs) if (f32 and k != 0) else {rs}
            wide = (not f32) if k == 2 else (f32 if k in (0, 3) else False)
            writes |= _pair(rd) if wide else {rd}
        else:
            reads |= (_pair(rs) | _pair(rt)) if f32 else {rs, rt}
            if op == 0xD:
                writes.add("nzp")
            else:
                writes |= _pair(rd) if f32 else {rd}
    elif op == 0x7:
        kind, reads, writes = "mem", {rs}, {rd}
    elif op == 0x8:
        kind, reads = "st", {rs, rt}
    elif op == 0x0:
        sub = (w >> 8) & 15
        if sub == 1:
            kind, reads, writes = "tex", {rs, rt}, {rd}
        elif sub == 2:
            reads = {rs, rt}
        elif 3 <= sub <= 8:
            kind, reads, writes = "int", {rs, rt}, {rd}
        elif sub == 9:
            kind, reads, writes = "int", {rs}, {rd}
    elif op in (0x3, 0x4, 0x5, 0x6):
        kind, reads, writes = "int", {rs, rt}, {rd}
    elif op == 0x2:
        kind, reads, writes = "int", {rs, rt}, {"nzp"}
    elif op == 0x9:
        kind, writes = "int", {rd}
    elif op == 0x1:
        reads = {"nzp"}
    reads = {r for r in reads if r == "nzp" or r < 29}
    writes = {r for r in writes if r == "nzp" or r < 29}
    return kind, reads, writes


def annotate(words):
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
            kind, reads, writes = _info(w)
        else:
            kind, reads, writes = _info(w)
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
            mem = set(writes)
        elif kind == "tex":
            tex = set(writes)
    return out
