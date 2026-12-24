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
annotate(words) -> words with the fields set: the smallest wait that covers every source (and, for
a writer, every pending write of another kind to its register). At a branch target the
instructions in flight on every way into it count.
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
                reads |= {F(rs)} if op == 0xC and (w >> 11) & (w >> 6) & 1 else {F(rs), F(rt)}      # (FMAC: no rt)
            else:
                reads |= (P(rs) | P(rt)) if f32 else {I(rs), I(rt)}
            if op == 0xD:
                writes.add("nzp")
            else:
                writes |= {I(rd)} if op == 0xC and (w >> 11) & (w >> 5) & 1 else {F(rd)} if fr else (P(rd) if f32 else {I(rd)})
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
        elif 3 <= sub <= 8 or sub in (10, 11, 12):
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


def _join(a, b):
    """what may be in flight on either way into a branch target; a state: (register sets of the
    FP instructions, newest first: 3 of them and the union of the older ones; loads; TEX)"""
    if a is None or b is None:
        return b if a is None else a
    return tuple(x | y for x, y in zip(a[0], b[0])), a[1] | b[1], a[2] | b[2]


def annotate(words, fr=False):
    E = frozenset()
    empty = ((E, E, E, E), E, E)
    n = len(words)
    tgt = lambda w: ((w >> 12) & 3) << 8 | (w & 0xFF)
    into = {tgt(w): None for w in words if (w >> 28) == 0x1}
    while True:                                      # until the states at the targets are stable
        before = dict(into)
        out, st = [], empty
        for pc, w in enumerate(words):
            pos = _field_pos(w)
            w &= ~(0xF << pos)
            if pc in into:
                st = _join(st, into[pc])
            if st is None:                           # not reached from above (after RET, BRnzp)
                st = empty
            fp, mem, tex = st
            kind, reads, writes = _info(w, fr)
            # a write that would land before an older FP write waits too
            need = reads if kind == "fp" else reads | writes
            k = 3
            for i in range(4):
                if fp[i] & need:
                    k = min(i, 2)
                    break
            if k < 3:
                fp = fp[:k] + (E,) * (4 - k)
            mw = bool((reads | (writes if kind != "mem" else set())) & mem)
            tw = bool((reads | (writes if kind != "tex" else set())) & tex)
            mem = E if mw else mem
            tex = E if tw else tex
            out.append(w | ((k | (0 if mw else 4) | (0 if tw else 8)) << pos))
            if kind == "fp":
                fp = (frozenset(writes), fp[0], fp[1], fp[2] | fp[3])
            elif kind == "mem":
                mem = mem | writes            # loads of a warp overlap (core MPW): all pending ones count
            elif kind == "tex":
                tex = frozenset(writes)
            st = (fp, frozenset(mem), frozenset(tex))
            op = w >> 28
            if op == 0x1:
                into[tgt(w)] = _join(into[tgt(w)], st)
            if op == 0xF or (op == 0x1 and (w >> 25) & 7 == 7) or (op == 0 and (w >> 8) & 15 == 2 and (w >> 12) & 1):
                st = None
        if into == before:
            return _count8(out)


def _count8(words):
    """The core counts a warp's FP instructions in flight with 3 bits (core_pipe_wide.sv sb_fpc), but a multiply takes 8 cycles and FMAI 9, so 8 of them, issued one a
    cycle, count as 0 and the next instruction does not wait. Where an instruction with a wait can come right after 8, an earlier one waits until 2 are left"""
    mul = lambda w: w >> 28 == 0xC
    wait = lambda w: (w >> _field_pos(w)) & 3
    out = list(words); i = 0; most = []                      # most[i]: how many may be in flight when instruction i comes up
    while i < len(out):
        n = 0
        for j in range(i - 1, max(i - 10, -1), -1):
            if out[j] >> 28 in (1, 15) or out[j] >> 28 == 0 and (out[j] >> 8) & 15 == 2:      # (a branch, the end: more than 9 cycles, or everything is done)
                break
            n += mul(out[j])
            if wait(out[j]) < 3:
                n += wait(out[j]); break
        most[i:] = [n]
        if n > 7 and wait(out[i]) < 3 and out[i] >> 28 not in (0xA, 0xB, 0xE):      # (other FP instructions come 4 cycles after a multiply at the soonest: 6 at most)
            j = next(j for j in range(i - 1, -1, -1) if most[j] < 8)
            out[j] = out[j] & ~(3 << _field_pos(out[j])) | 2 << _field_pos(out[j])
            i = j
        i += 1
    return out


def for_env(words, env):
    """annotate when the build is SB=2 (FPRF=1: file-aware); otherwise unchanged"""
    if str(env.get("SB", "0")) == "2":
        return annotate(words, str(env.get("FPRF", "0")) == "1")
    return words
