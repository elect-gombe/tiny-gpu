"""Instruction scheduler for compute kernels (FPRF programs): reorders each basic block and
renames its registers, before sbann.annotate.

schedule(words) -> (words, order): order[i] = the old index of new instruction i. Block
boundaries (branches and their targets) stay where they are. The words of a block become
values (one definition, its uses); values live into or out of the block keep their register,
the others get any register that is free at that point and not live across the block.
A list scheduler follows a simple model of the core (one warp; latencies below) and picks the
instruction that can issue first, then the one with the longest path to the end of the block.
> Memory: loads may pass loads; a store keeps its order with every access of the same region
  (0 and 1 count as one: they can overlap), so a shared-memory marker (word 31) stays last.
> Only LDR / STR / ALU / CONST / LDC / FP: a block with TEX / EMIT is left alone.
lat / env LFP, LINT, LMEM: issue-to-use cycles, tuned per kernel by simulation; SCHED_BIAS (cycles an old position is worth, in 1/16).
"""
import os
import sbann

INT, FLT = 0, 1


def fields(w):
    """[(shift, file, writes?)] of the register fields the instruction uses"""
    op, sub, f = w >> 28, (w >> 8) & 15, (w >> 12) & 1
    RD, RS, RT = 23, 18, 13
    if op in (3, 4, 5, 6):
        return [(RD, INT, 1), (RS, INT, 0), (RT, INT, 0)]
    if op == 2:
        return [(RS, INT, 0), (RT, INT, 0)]
    if op == 7:
        return [(RD, (w >> 4) & 1, 1), (RS, INT, 0)]
    if op == 8:
        return [(RS, INT, 0), (RT, (w >> 4) & 1, 0)]
    if op == 9:
        return [(RD, (w >> 22) & 1, 1)]
    if op in (0xA, 0xB, 0xC):
        return [(RD, FLT, 1), (RS, FLT, 0), (RT, FLT, 0)]
    if op == 0xD:
        return [(RS, FLT, 0), (RT, FLT, 0)]
    if op == 0xE:
        k = (w >> 10) & 3
        return [(RD, INT if k in (1, 2) else FLT, 1), (RS, INT if k == 0 else FLT, 0)]
    if op == 0 and 3 <= sub <= 8:
        return [(RD, INT, 1), (RS, INT, 0), (RT, INT, 0)]
    if op == 0 and sub == 9:
        return [(RD, f, 1), (RS, INT, 0)]
    if op in (1, 15) or (op == 0 and sub == 0):
        return []
    return None                                      # TEX, EMIT: not handled


def regs(w):
    r, d = set(), set()
    for sh, fl, wr in fields(w) or []:
        n = (w >> sh) & 31
        if fl == INT and n >= 29:
            continue
        (d if wr else r).add((fl, n))
    return r, d


def target(w):
    return ((w >> 12) & 3) << 8 | (w & 0xFF)


def _check(w):
    """the field table against sbann's reads / writes"""
    if fields(w) is None:
        return
    _, rd, wr = sbann._info(w, True)
    nm = lambda s: {(FLT if a == "f" else INT, n) for a, n in (x for x in s if x != "nzp")}
    r, d = regs(w)
    assert nm(rd) == r and nm(wr) == d, f"{w:08x}: {rd} {wr} / {r} {d}"


def _block(ws, live_in, live_out, P):
    n = len(ws)
    if n < 3 or any(fields(w) is None for w in ws):
        return list(ws), list(range(n))
    term = (ws[-1] >> 28) in (1, 15)
    m = n - 1 if term else n                         # the terminator stays last
    kind = [sbann._info(w, True) for w in ws]
    # values: (def index or -1, file, register)
    cur, val_of, uses, vals = {}, [], {}, []
    for r in live_in:
        cur[r] = len(vals); vals.append((-1, r))
    opnd = []                                        # per instruction: [(shift, value, writes?)]
    for i, w in enumerate(ws):
        o = []
        fs = fields(w)
        for sh, fl, wr in fs:
            r = (fl, (w >> sh) & 31)
            if not wr and not (fl == INT and r[1] >= 29):
                if r not in cur:
                    cur[r] = len(vals); vals.append((-1, r))      # read before written: garbage, keep it
                o.append((sh, cur[r], 0)); uses.setdefault(cur[r], set()).add(i)
        for sh, fl, wr in fs:
            r = (fl, (w >> sh) & 31)
            if wr and not (fl == INT and r[1] >= 29):
                cur[r] = len(vals); vals.append((i, r)); o.append((sh, cur[r], 1))
        opnd.append(o)
    out_val = {v: r for r, v in cur.items() if r in live_out}
    through = {r for r in live_out if r not in cur}             # untouched here
    # dependences (issue-to-issue latency)
    lat = lambda i: {"fp": P["LFP"], "mem": P["LMEM"]}.get(kind[i][0], P["LINT"])
    succ = [[] for _ in range(n)]; npred = [0] * n
    def dep(a, b, l):
        succ[a].append((b, l)); npred[b] += 1
    for i in range(n):
        for sh, v, wr in opnd[i]:
            if not wr and vals[v][0] >= 0:
                dep(vals[v][0], i, lat(vals[v][0]))
    last_nzp = None; nzp_reads = []
    rg = lambda w: max(((w >> 11) & 3), 1)
    for i, w in enumerate(ws):
        op = w >> 28
        if op in (7, 8):
            for j in range(i):
                if (ws[j] >> 28) in (7, 8) and rg(ws[j]) == rg(w) and 8 in (op, ws[j] >> 28):
                    dep(j, i, 1)
        if op == 1 and last_nzp is not None:
            dep(last_nzp, i, lat(last_nzp))
        if "nzp" in kind[i][2]:
            if last_nzp is not None:
                dep(last_nzp, i, 1)
            last_nzp = i
    path = [0] * n
    for i in reversed(range(n)):
        path[i] = max([l + path[j] for j, l in succ[i]], default=0) + (2 if kind[i][0] == "fp" else 1)
    left = {v: len(uses.get(v, ())) for v in range(len(vals))}
    seat = {}                                        # value -> register
    held = {}                                        # register -> value
    for v, (d, r) in enumerate(vals):
        if d < 0:
            seat[v] = r; held[r] = v
    for r in through:
        held[r] = None
    for v in list(seat):
        if left[v] == 0 and v not in out_val:
            held.pop(seat[v], None)
    want = {r: v for v, r in out_val.items() if v not in seat}  # registers that must end with a value
    pool = {INT: [(INT, k) for k in range(29)], FLT: [(FLT, k) for k in range(32)]}
    ready = {i: 0 for i in range(m) if npred[i] == 0}
    t, fp_free, order, res, ear = 0, 0, [], [], {}
    while len(order) < m:
        best = None
        for i, r0 in ready.items():
            dv = [v for _, v, wr in opnd[i] if wr]
            closing = {v for _, v, wr in opnd[i] if not wr and left[v] == 1 and v not in out_val}
            freed = {seat[v] for v in closing}
            reg = None
            if dv:
                v = dv[0]; f = vals[v][1][0]
                if v in out_val:
                    reg = out_val[v]
                    if reg in held and reg not in freed:
                        continue
                else:
                    c = [r for r in pool[f] if r not in held or r in freed]
                    if not c:
                        continue
                    c.sort(key=lambda r: (r in want, r != vals[v][1], r[1]))
                    reg = c[0]
            s = max(t, r0, fp_free if kind[i][0] == "fp" else 0)
            # few registers left: prefer what frees one
            tight = 0
            if dv:
                nf = sum(1 for r in pool[vals[dv[0]][1][0]] if r not in held)
                tight = 1000 if nf <= P["RES"] and not freed else 0
            key = (s + tight + i * P["BIAS"] / 16.0, -path[i], i)
            if best is None or key < best[0]:
                best = (key, i, s, reg, closing, dv)
        if best is None:
            return list(ws), list(range(n))          # out of registers: leave the block
        _, i, s, reg, closing, dv = best
        del ready[i]
        w = ws[i]
        for sh, v, wr in opnd[i]:
            if not wr:
                w = (w & ~(31 << sh)) | (seat[v][1] << sh)
        for v in {v for _, v, wr in opnd[i] if not wr}:
            left[v] -= 1
        for v in closing:
            held.pop(seat[v], None)
        if dv:
            v = dv[0]; seat[v] = reg; want.pop(reg, None) if v in out_val else None
            w = (w & ~(31 << 23)) | (reg[1] << 23)
            if left[v] or v in out_val:
                held[reg] = v
        order.append(i); res.append(w)
        t = s + 1
        if kind[i][0] == "fp":
            fp_free = s + 2
        for j, l in succ[i]:
            npred[j] -= 1
            ear[j] = max(ear.get(j, 0), s + l)
            if npred[j] == 0 and j < m:
                ready[j] = ear[j]
    if term:
        w = ws[-1]
        res.append(w); order.append(n - 1)
    return res, order


def schedule(words, env=os.environ, lat=(9, 4, 30)):
    P = {"LFP": int(env.get("LFP", lat[0])), "LINT": int(env.get("LINT", lat[1])), "LMEM": int(env.get("LMEM", lat[2])),
         "BIAS": float(env.get("SCHED_BIAS", "0")), "RES": int(env.get("SCHED_RES", "2"))}
    n = len(words)
    for w in words:
        _check(w)
    start = {0} | {target(w) for w in words if w >> 28 == 1} | {i + 1 for i, w in enumerate(words) if w >> 28 in (1, 15)}
    start = sorted(s for s in start if s < n)
    blk = [(a, b) for a, b in zip(start, start[1:] + [n])]
    # liveness
    at = {a: k for k, (a, b) in enumerate(blk)}
    lin = [set() for _ in blk]; lout = [set() for _ in blk]
    ch = True
    while ch:
        ch = False
        for k in reversed(range(len(blk))):
            a, b = blk[k]
            last = words[b - 1]
            o = set()
            if last >> 28 == 1:
                o |= lin[at[target(last)]]
            if last >> 28 != 15 and k + 1 < len(blk):
                o |= lin[k + 1]
            i = set(o)
            for w in reversed(words[a:b]):
                r, d = regs(w)
                i = (i - d) | r
            if o != lout[k] or i != lin[k]:
                lout[k], lin[k], ch = o, i, True
    out, order = [], []
    for k, (a, b) in enumerate(blk):
        r, o = _block(words[a:b], lin[k], lout[k], P)
        out += r; order += [a + x for x in o]
    assert sorted(order) == list(range(n))
    return out, order


def for_env(words, src, env, lat=(9, 4, 30)):
    """(words, src) scheduled (SCHED=0: not) on an FPRF build; src: the same lines in the new order
    (registers as written before renaming, for the trace)"""
    if env.get("SCHED", "1") != "1" or env.get("FPRF") != "1":
        return words, src
    new, order = schedule(words, env, lat)
    lines = [l.split(";")[0].strip() for l in src.splitlines()]
    ins = [l for l in lines if l and not l.endswith(":")]
    return new, "\n".join(ins[i] for i in order) + "\n"
