"""Instruction scheduler for FPRF programs (compute kernels and shaders): reorders each basic
block, renames its registers and moves code across branches, before sbann.annotate.

schedule(words, entry=...) -> (words, order, entry): order[i] = the old index of new instruction
i (moved code can appear twice); entry: the pc later quads of a warp start at (raster ENTRY;
registers live there survive the end of the program).
> The words of a block become values (one definition, its uses); values live into or out of the
  block keep their register, the others get any register that is free at that point and not live
  across the block. A list scheduler follows a simple model of the core (one warp; latencies
  below) and picks the instruction that can issue first, then the one with the longest path.
> Memory: loads may pass loads; a store keeps its order with every access of the same region
  (0 and 1 count as one: they can overlap), so a shared-memory marker (word 25) stays last.
  TEX and EMIT keep their order among themselves.
> Costs cross the block boundaries: what is still in flight at the end of a block delays its
  users in the next one, and a value the next block needs early counts as urgent.
> Code motion: arithmetic at the top of a block may move to the end of all the blocks before it
  (over a branch, if the other way does not need the register), as long as the estimate drops:
  sum over blocks of frequency * (cycles + SCHED_SLOT * issue slots). A moved instruction that the
  branch then skips past costs its slots. Loads, stores, TEX and EMIT never move.
lat / env LFP, LINT, LMEM, LTEX: issue-to-use cycles, tuned per program by simulation; SCHED_HOIST:
instructions moved at most (0: none); SCHED_LOOP / SCHED_SKIP: how often a loop repeats / a forward
branch is taken; SCHED_TAIL: cycles of urgency that cross a boundary at most
(SCHED_CARRY=0: no costs cross); SCHED_SEARCH=n: a kernel's loop is searched further with n runs of a model of
the core (order_loop.py; programs with the line "; search": 3000), SCHED_SEED (another start of it: another order); SCHED_BIAS (cycles an old position is worth, in 1/16; shaders 24).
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
    if op == 0xC and (w >> 11) & (w >> 6) & 1:      # FMAC, FMACI: rs * C[k] + C[k - 1]
        return [(RD, INT if (w >> 5) & 1 else FLT, 1), (RS, FLT, 0)]
    if op == 0xC and (w >> 11) & (w >> 5) & 1:      # FMAI
        return [(RD, INT, 1), (RS, FLT, 0), (RT, FLT, 0)]
    if op in (0xA, 0xB, 0xC):
        return [(RD, FLT, 1), (RS, FLT, 0), (RT, FLT, 0)]
    if op == 0xD:
        return [(RS, FLT, 0), (RT, FLT, 0)]
    if op == 0xE:
        k = (w >> 10) & 3
        return [(RD, INT if k in (1, 2) else FLT, 1), (RS, INT if k == 0 else FLT, 0)]
    if op == 0 and (3 <= sub <= 8 or sub in (10, 11, 12)):
        return [(RD, INT, 1), (RS, INT, 0), (RT, INT, 0)]
    if op == 0 and sub == 9:
        return [(RD, f, 1), (RS, INT, 0)]
    if op == 0 and sub == 1:                         # TEX
        return [(RD, INT, 1), (RS, INT, 0), (RT, INT, 0)]
    if op == 0 and sub == 2:                         # EMIT, EMITR
        return [(RS, INT, 0), (RT, INT, 0)]
    if op in (1, 15) or (op == 0 and sub == 0):
        return []
    raise ValueError(f"sched: unknown instruction {w:08x}")


def regs(w):
    r, d = set(), set()
    for sh, fl, wr in fields(w):
        n = (w >> sh) & 31
        if fl == INT and n >= 29:
            continue
        (d if wr else r).add((fl, n))
    return r, d


def target(w):
    return ((w >> 12) & 3) << 8 | (w & 0xFF)


def is_emit(w):
    return w >> 28 == 0 and (w >> 8) & 15 == 2


def is_end(w):                                       # the warp ends: RET, EMITR
    return w >> 28 == 15 or (is_emit(w) and (w >> 12) & 1 == 1)


def is_term(w):
    return w >> 28 == 1 or is_end(w)


def _check(w):
    """the field table against sbann's reads / writes"""
    _, rd, wr = sbann._info(w, True)
    nm = lambda s: {(FLT if a == "f" else INT, n) for a, n in (x for x in s if x != "nzp")}
    r, d = regs(w)
    assert nm(rd) == r and nm(wr) == d, f"{w:08x}: {rd} {wr} / {r} {d}"


BRANCH = 6                                           # a branch's issue to the next instruction's


def _block(ws, live_in, live_out, P, arrive, tail):
    """-> (words, order, cycles, {live-out register: cycles still in flight}, {live-in register:
    longest path from its uses}) for one block; arrive / tail: the same from its neighbours"""
    n = len(ws)
    term = n > 0 and is_term(ws[-1])
    m = n - 1 if term else n                         # the terminator stays last
    kind = [sbann._info(w, True) for w in ws]
    # values: (def index or -1, (file, register))
    cur, uses, vals = {}, {}, []
    for r in sorted(live_in):
        cur[r] = len(vals); vals.append((-1, r))
    opnd = []                                        # per instruction: [(shift, value, writes?)]
    for i, w in enumerate(ws):
        o = []
        fs = [(sh, (fl, (w >> sh) & 31), wr) for sh, fl, wr in fields(w)]
        fs = [f for f in fs if not (f[1][0] == INT and f[1][1] >= 29)]
        for sh, r, wr in fs:
            if not wr:
                o.append((sh, cur[r], 0)); uses.setdefault(cur[r], set()).add(i)
        for sh, r, wr in fs:
            if wr:
                cur[r] = len(vals); vals.append((i, r)); o.append((sh, cur[r], 1))
        opnd.append(o)
    out_val = {v: r for r, v in cur.items() if r in live_out}
    through = {r for r in live_out if r not in cur}
    lat = lambda i: {"fp": P["LFP"], "mem": P["LMEM"], "tex": P["LTEX"]}.get(kind[i][0], P["LINT"])
    succ = [[] for _ in range(n)]; npred = [0] * n
    def dep(a, b, l):
        succ[a].append((b, l)); npred[b] += 1
    for i in range(n):
        for sh, v, wr in opnd[i]:
            if not wr and vals[v][0] >= 0:
                dep(vals[v][0], i, lat(vals[v][0]))
    last_nzp = last_tex = last_emit = None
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
        if kind[i][0] == "tex":                      # one TEX in flight a warp
            if last_tex is not None:
                dep(last_tex, i, P["LTEX"])
            last_tex = i
        if is_emit(w):
            if last_emit is not None:
                dep(last_emit, i, 1)
            last_emit = i
    path = [0] * n
    odef = {vals[v][0]: r for v, r in out_val.items() if vals[v][0] >= 0}
    for i in reversed(range(n)):
        path[i] = max([l + path[j] for j, l in succ[i]], default=0) + (2 if kind[i][0] == "fp" else 1)
        if i in odef and tail.get(odef[i], 0) > 0:
            path[i] = max(path[i], lat(i) + tail[odef[i]])
        if term and is_end(ws[-1]) and i < m:
            path[i] = max(path[i], lat(i))
    need = {}
    for v, (d, r) in enumerate(vals):
        if d < 0:
            need[r] = max([path[i] for i in uses.get(v, ())], default=0)
            if v in out_val:                         # passes through
                need[r] = max(need[r], tail.get(r, 0))
    left = {v: len(uses.get(v, ())) for v in range(len(vals))}
    seat, held = {}, {}                              # value -> register, register -> value
    for v, (d, r) in enumerate(vals):
        if d < 0:
            seat[v] = r
            if left[v] or v in out_val:
                held[r] = v
    for r in through:
        held[r] = None
    want = {r for v, r in out_val.items() if v not in seat}    # registers that must end with a value
    pool = {INT: [(INT, k) for k in range(29)], FLT: [(FLT, k) for k in range(32)]}
    ear = {}
    for i in range(n):
        ear[i] = max([arrive.get(vals[v][1], 0) for _, v, wr in opnd[i] if not wr and vals[v][0] < 0], default=0)
    ready = {i: ear[i] for i in range(m) if npred[i] == 0}
    t, fp_free, order, res, fin = 0, 0, [], [], {}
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
                    reg = min(c, key=lambda r: (r in want, r != vals[v][1], r[1]))
            s = max(t, r0, fp_free if kind[i][0] == "fp" else 0)
            tight = 0                                # few registers left: first what frees one
            if dv:
                nf = sum(1 for r in pool[vals[dv[0]][1][0]] if r not in held)
                tight = 1000 if nf <= P["RES"] and not freed else 0
            key = (s + tight + i * P["BIAS"] / 16.0, -path[i], i)
            if best is None or key < best[0]:
                best = (key, i, s, reg, closing, dv)
        if best is None:
            return None                              # out of registers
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
        fin[i] = s + lat(i)
        if dv:
            v = dv[0]; seat[v] = reg; want.discard(reg if v in out_val else None)
            w = (w & ~(31 << 23)) | (reg[1] << 23)
            if left[v] or v in out_val:
                held[reg] = v
        order.append(i); res.append(w)
        t = s + 1
        if kind[i][0] == "fp":
            fp_free = s + 2
        for j, l in succ[i]:
            npred[j] -= 1
            ear[j] = max(ear[j], s + l)
            if npred[j] == 0 and j < m:
                ready[j] = ear[j]
    if term:
        w = ws[-1]
        for sh, v, wr in opnd[-1]:
            w = (w & ~(31 << sh)) | (seat[v][1] << sh)
        s = max(t, ear[n - 1])
        if is_end(w):                                # waits for everything in flight
            s = max([s] + list(fin.values()) + [arrive.get(r, 0) for r in live_in])
        res.append(w); order.append(n - 1)
        t = s + (BRANCH if w >> 28 == 1 else 1)
    fly = {}
    for v, r in out_val.items():
        f = fin[vals[v][0]] if vals[v][0] >= 0 else arrive.get(r, 0)
        if f > t:
            fly[r] = f - t
    return res, order, t, fly, need


class _Prog:
    """basic blocks: words, old indices, successors (taken, next)"""

    def __init__(self, words, entry):
        n = len(words)
        start = {0} | {target(w) for w in words if w >> 28 == 1} | {i + 1 for i, w in enumerate(words) if is_term(w)}
        start |= {entry} if entry else set()
        start = sorted(s for s in start if s < n)
        at = {a: k for k, a in enumerate(start)}
        self.ws, self.ix, self.br, self.nx = [], [], [], []
        for a, b in zip(start, start[1:] + [n]):
            w = words[b - 1]
            self.ws.append(list(words[a:b])); self.ix.append(list(range(a, b)))
            self.br.append(at[target(w)] if w >> 28 == 1 else None)
            always = w >> 28 == 1 and (w >> 25) & 7 == 7
            self.nx.append(None if is_end(w) or always or b == n else at[b])
        self.entry = at[entry] if entry else None

    def copy(self):
        q = _Prog.__new__(_Prog)
        q.ws, q.ix = [list(x) for x in self.ws], [list(x) for x in self.ix]
        q.br, q.nx, q.entry = self.br, self.nx, self.entry
        return q

    def succ(self, k):
        return [x for x in dict.fromkeys((self.br[k], self.nx[k])) if x is not None]

    def live(self):
        nb = len(self.ws)
        lin, lout = [set() for _ in range(nb)], [set() for _ in range(nb)]
        ch = True
        while ch:
            ch = False
            for k in reversed(range(nb)):
                o = set().union(*[lin[x] for x in self.succ(k)]) if self.succ(k) else set()
                if is_end(self.ws[k][-1]) and self.entry is not None:
                    o = set(lin[self.entry])         # the warp's next quad
                i = set(o)
                for w in reversed(self.ws[k]):
                    r, d = regs(w)
                    i = (i - d) | r
                if o != lout[k] or i != lin[k]:
                    lout[k], lin[k], ch = o, i, True
        return lin, lout

    def freq(self, P):
        f = [0.0] * len(self.ws); f[0] = 1.0
        for k in range(len(self.ws)):
            if self.br[k] is not None and self.br[k] <= k:       # a loop: its blocks repeat
                for b in range(self.br[k], k + 1):
                    f[b] *= P["LOOP"]
                out = f[k] / P["LOOP"]
                if self.nx[k] is not None:
                    f[self.nx[k]] += out
            else:
                p = P["SKIP"] if self.br[k] is not None and self.nx[k] is not None else 1.0
                if self.br[k] is not None:
                    f[self.br[k]] += f[k] * p
                if self.nx[k] is not None:
                    f[self.nx[k]] += f[k] * (1 - p if self.br[k] is not None else 1.0)
        return f

    def plan(self, P):
        """schedule every block -> (cost, [(words, order)]) or None"""
        nb = len(self.ws)
        lin, lout = self.live()
        arrive, tail = [{} for _ in range(nb)], [{} for _ in range(nb)]
        fr = self.freq(P)
        for rnd in range(3):                         # around the loops
            out = []
            for k in range(nb):
                b = _block(self.ws[k], lin[k], lout[k], P, arrive[k], tail[k])
                if b is None:
                    return None
                out.append(b)
            if rnd == 2 or not P["CARRY"]:
                break
            arrive, tail = [{} for _ in range(nb)], [{} for _ in range(nb)]
            for k in range(nb):
                for x in self.succ(k):
                    for r, c in out[k][3].items():
                        arrive[x][r] = max(arrive[x].get(r, 0), c)
                    gap = BRANCH if self.br[k] is not None else 1
                    for r, c in out[x][4].items():
                        # what the wait for the branch does not cover
                        tail[k][r] = max(tail[k].get(r, 0), min(c, P["TAIL"]) - gap)
        slots = [sum(2 if 0xA <= w >> 28 <= 0xE else 1 for w in ws) for ws in self.ws]
        cost = sum(f * (b[2] + P["SLOT"] * s) for f, b, s in zip(fr, out, slots))
        return cost, [(b[0], b[1]) for b in out]

    def fit(self, P):
        """plan; out of registers: keep more of them free, then stay closer to the order as written (P changes with it)"""
        r0, b0 = P["RES"], P["BIAS"]
        for bias in (b0, b0 + 4, b0 + 16, b0 + 64):
            for res in range(r0, 14, 1 if bias == b0 else 4):
                P["RES"], P["BIAS"] = res, bias
                b = self.plan(P)
                if b is not None:
                    return b
        return None

    def at_once(self, P):
        """plan's cost of the blocks before the entry"""
        lin, lout = self.live(); s = 0
        for k in range(self.entry):
            b = _block(self.ws[k], lin[k], lout[k], P, {}, {})
            s += (b[2] if b else 0) + P["SLOT"] * sum(2 if 0xA <= w >> 28 <= 0xE else 1 for w in self.ws[k])
        return s

    def moves(self):
        """programs with one more instruction moved up over a block boundary"""
        lin, _ = self.live()
        for k in range(1, len(self.ws)):
            pred = [p for p in range(len(self.ws)) if k in self.succ(p)]
            if k == self.entry or not pred:
                continue
            rd, wr = set(), set()                    # by the instructions that stay above
            for i, w in enumerate(self.ws[k]):
                r, d = regs(w)
                op, sub = w >> 28, (w >> 8) & 15
                pure = op in (3, 4, 5, 9, 0xA, 0xB, 0xC, 0xE) or (op == 0 and 3 <= sub <= 11)
                if pure and not (r & wr) and not (d & (rd | wr)) and \
                   not any(d & lin[o] for p in pred for o in self.succ(p) if o != k):
                    q = self.copy()
                    del q.ws[k][i]; ix = q.ix[k].pop(i)
                    for p in pred:
                        e = len(q.ws[p]) - (1 if is_term(q.ws[p][-1]) else 0) if q.ws[p] else 0
                        q.ws[p].insert(e, w); q.ix[p].insert(e, ix)
                    if all(q.ws):
                        yield q
                rd |= r; wr |= d

    def emit(self, blocks):
        out, order, pos = [], [], []
        for k, (ws, o) in enumerate(blocks):
            pos.append(len(out)); out += ws; order += [self.ix[k][x] for x in o]
        e = 0
        for k, (ws, _) in enumerate(blocks):
            e += len(ws)
            if self.br[k] is not None:
                a = pos[self.br[k]]
                out[e - 1] = (out[e - 1] & ~0x30FF) | (a & 0xFF) | ((a >> 8) << 12)
        return out, order, pos[self.entry] if self.entry is not None else 0


def params(env, lat, bias):
    return {"LFP": int(env.get("LFP", lat[0])), "LINT": int(env.get("LINT", lat[1])), "LMEM": int(env.get("LMEM", lat[2])),
         "LTEX": int(env.get("LTEX", "20")), "BIAS": float(env.get("SCHED_BIAS", bias)), "RES": int(env.get("SCHED_RES", "2")),
         "HOIST": int(env.get("SCHED_HOIST", "12")), "SLOT": float(env.get("SCHED_SLOT", "1")), "TAIL": int(env.get("SCHED_TAIL", "20")),
         "LOOP": float(env.get("SCHED_LOOP", "4")), "CARRY": env.get("SCHED_CARRY", "1") == "1", "SKIP": float(env.get("SCHED_SKIP", "0.75"))}


def cost(words, env=os.environ, lat=(9, 4, 30), entry=0, bias=0):
    """schedule's estimate without code motion between blocks (None: out of registers), for tools/shc"""
    P = params(env, lat, bias); g = _Prog(words, entry)
    b = g.fit(P)
    if b is None:
        return None
    once = [w for ws in g.ws[: g.entry or 0] for w in ws]        # (what a shader does once a warp hardly counts)
    return b[0] - 0.95 * (g.at_once(P) if once else 0)


def schedule(words, env=os.environ, lat=(9, 4, 30), entry=0, bias=0, search=0):
    P = params(env, lat, bias)
    for w in words:
        _check(w)
    g = _Prog(words, entry)
    best = g.fit(P)
    if best is None:
        return list(words), list(range(len(words))), entry
    for _ in range(P["HOIST"]):
        c = [(b[0], n, q, b) for n, q in enumerate(g.moves()) for b in [q.plan(P)] if b is not None]
        if not c or min(c)[0] >= best[0] - 1e-6:
            break
        _, _, g, best = min(c, key=lambda x: x[:2])
    if search and not entry:
        import order_loop
        lin, lout = g.live(); bl = list(best[1])
        for k, (ws, o) in enumerate(bl):
            if g.br[k] == k:                         # a loop of one block
                try:
                    new, p, first, _, _ = order_loop.search(ws, lin[k], lout[k], fields, search, k and g.br[k - 1] is None and [q for q in range(len(bl)) if k in g.succ(q)] == [k - 1, k])
                except ValueError:                   # not a loop it knows, or no registers to spare: the order as it is
                    continue
                if first:                            # constants that left the loop
                    a, b = bl[k - 1]; n = len(g.ix[k - 1]); g.ix[k - 1] = g.ix[k - 1] + [g.ix[k][o[i]] for _, i in first]
                    bl[k - 1] = a + [w for w, _ in first], b + list(range(n, n + len(first)))
                bl[k] = new, [o[i] for i in p]
        return g.emit(bl)
    return g.emit(best[1])


def turns(words, env=os.environ, lat=(9, 4, 30), search=0):
    """cycles of a turn of the 4 warps in the program's loops of one block, by order_loop's model after a search of so many runs (None: no such loop)"""
    import order_loop
    g = _Prog(schedule(words, env, lat)[0], 0); lin, lout = g.live(); s = None
    for k, ws in enumerate(g.ws):
        if g.br[k] == k:
            try:
                s = (s or 0) + order_loop.search(ws, lin[k], lout[k], fields, search, known=False)[4]
            except ValueError:
                return None
            except order_loop.Unsafe:
                return 1e9
    return s


def for_env(words, src, env, lat=(9, 4, 30), entry=0, bias=0):
    """(words, src, entry) scheduled (SCHED=0: not) on an FPRF build; src: the same lines in the
    new order (registers as written before renaming, for the trace)"""
    if env.get("SCHED", "1") != "1" or env.get("FPRF") != "1" or src.startswith("; in order"):         # (tools/shc found an order itself)
        return words, src, entry
    if bias:                                         # a shader next to a kernel: SH_LFP, SH_SCHED_BIAS, ...
        env = {k[3:]: v for k, v in env.items() if k.startswith("SH_")}
    new, order, entry = schedule(words, env, lat, entry, bias, int(env.get("SCHED_SEARCH", "3000" if "; search" in src else "0")))
    lines = [l.split(";")[0].strip() for l in src.splitlines()]
    ins = [l for l in lines if l and not l.endswith(":")]
    return new, "\n".join(ins[i] for i in order) + "\n", entry
