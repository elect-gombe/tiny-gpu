"""Instruction order for I32 programs (64-bit words, tools/spv of the vulkan-shader branch): every basic block by itself, before sbann.annotate.

schedule(words) -> words: a block's instructions in a new order and with new registers for the values that live only in it; the blocks keep their places and sizes,
so no branch changes. A list scheduler: of the instructions whose operands are there first, the one with the longest path behind it.
> The model: the warp issues every STEP cycles (the other warps have the cycles between), an FP result is there after LFP, an integer after LINT, a load's after LMEM.
> A thread that waits in another branch keeps its registers (a write touches only the lanes that run), so what is live on this way is all that counts.
> Memory: a store keeps its place among all accesses of its space (@g, @s, @p), but for those with the same base register and another offset. Loads pass loads.
> CMOV keeps the old value of its register: its result stays in the register of what it may keep.
env: SCHED32=0: leave the program as it is; S32_STEP, S32_LFP, S32_LINT, S32_LMEM, S32_LTEX."""
import os
import sbann

FIX = (29, 30, 31)


def fields(w):
    """-> [(shift, file, writes?)], is the old value of rd read too?"""
    op, k, F, I = w >> 28 & 15, w >> 7 & 31, 1, 0
    if op == 6:
        o = []
        if k not in (13, 19, 22):
            o.append((18, w >> 6 & 1, 0))
        if not w >> 12 & 1:
            o.append((13, w >> 5 & 1, 0))
        if k < 18 or k == 19:
            o.append((23, w >> 4 & 1, 1))
        return o, k == 12
    if op in (0xA, 0xB, 0xC):
        m = op == 0xC and w >> 11 & 1; o = [(18, F, 0)] + ([] if m and w >> 6 & 1 else [(13, F, 0)]); return o + [(23, I if op == 0xC and w >> 5 & 1 else F, 1)], False
    if op == 0xE:
        c = w >> 10 & 3; return [(18, I if c == 0 else F, 0), (23, I if c in (1, 2) else F, 1)], False
    if op == 0 and (w >> 8 & 15) in (1, 2, 10, 11, 12):     # TEX, EMIT, MIN, MAX, SHADE
        s = F if w & 0x1F40 == 0x1140 else I; return [(18, s, 0), (13, s, 0)] + [(23, I, 1)] * (w >> 8 & 15 != 2), False      # (TEX.LF: u, v are F registers)
    if op == 2:                                             # CMP: how all threads' numbers compare, for BR
        return [(18, I, 0), (13, I, 0)], False
    if op in (1, 15):
        return [], False
    raise ValueError(f"sched32: {w:x}")


def names(w):
    f, tied = fields(w); g = lambda wr: {(x, w >> sh & 31) for sh, x, y in f if y == wr and not (x == 0 and (w >> sh & 31) in FIX)}; r, d = g(0), g(1)
    _, a, b = sbann._info(w, True); q = lambda s: {(int(x[0] == "f"), x[1]) for x in s if x != "nzp"}; assert q(a) == r and q(b) == d, f"{w:x}"
    return r | d if tied else r, d


def ends(w):
    return w >> 28 & 15 in (1, 15) or w >> 28 & 15 == 6 and (w >> 7 & 31) in (20, 21, 22) or w >> 28 & 15 == 0 and w >> 8 & 15 == 2


def goes(w, pc):
    """where the program can go on after a last instruction"""
    op, k = w >> 28 & 15, w >> 7 & 31
    if op == 15 or op == 0 and w >> 8 & 15 == 2:
        return []
    if op == 1:
        return [(w >> 12 & 3) << 8 | w & 255] + [pc + 1] * (w >> 25 & 7 != 7)
    if op == 6 and k in (20, 21):
        return [w >> 32 & 1023, w >> 48 & 1023, pc + 1]
    return [pc + 1]


def mem(w):
    """a memory access: (is it a store, space, base register, offset)"""
    k = w >> 7 & 31
    if w >> 28 & 15 != 6 or k not in (17, 18):
        return None
    return k == 18, w >> (23 if k == 18 else 13) & 3, w >> 18 & 31, w >> 32


def block(ws, inn, out, P):
    n = len(ws); last = n - 1 if ends(ws[-1]) else n; lat = lambda w: {"fp": P["LFP"], "mem": P["LMEM"], "tex": P["LTEX"]}.get(sbann._info(w, True)[0], P["LINT"])
    val = {}; home = []; made = []; uses = []; rd = []; wr = []; tie = []      # a value: its register now, who makes it (-1: from before), who reads it
    def value(r, i):
        val[r] = len(home); home.append(r); made.append(i); uses.append(set()); return val[r]
    for r in sorted(inn):
        value(r, -1)
    for i, w in enumerate(ws):
        f, tied = fields(w); o = []; d = None
        for sh, x, y in f:
            r = (x, w >> sh & 31)
            if not y and not (x == 0 and r[1] in FIX):
                v = val.get(r); v = value(r, -1) if v is None else v; o.append((sh, v)); uses[v].add(i)
        t = None
        for sh, x, y in f:
            if y:
                r = (x, w >> sh & 31); t = val.get(r) if tied else None
                if t is not None:
                    uses[t].add(i)
                d = value(r, i)
        rd.append(o); wr.append(d); tie.append(t)
    keep = {val[r] for r in out if r in val}; succ = [{} for _ in ws]; npre = [0] * n
    def dep(a, b, l):
        if a != b and succ[a].get(b, -1) < l:
            npre[b] += b not in succ[a]; succ[a][b] = l
    for v, us in enumerate(uses):
        for u in us:
            if made[v] >= 0:
                dep(made[v], u, lat(ws[made[v]]))
    for i, w in enumerate(ws):                              # whoever still reads what a CMOV writes over comes first
        if tie[i] is not None:
            for u in uses[tie[i]]:
                dep(u, i, 1)
    ms = [(i, m, rd[i][0][1] if rd[i] and rd[i][0][0] == 18 else None) for i, w in enumerate(ws) for m in [mem(w)] if m]
    for j, (i, m, b) in enumerate(ms):
        for i0, m0, b0 in ms[:j]:
            # (the last store of a program stays the last: the shared memory takes it for the end of a record)
            if (m[0] or m0[0]) and m[1] == m0[1] and (not (b == b0 and m[3] != m0[3]) or m[0] and i == ms[-1][0] and ends(ws[-1]) and i == n - 2):
                dep(i0, i, 1)
    for i, w in enumerate(ws):                              # (BR looks at what the CMP before it left)
        if w >> 28 & 15 == 2 and last < n:
            dep(i, last, P["LVOTE"])
    path = [0] * n
    for i in reversed(range(n)):
        path[i] = max([P["STEP"]] + [l + path[j] for j, l in succ[i].items()])
        if wr[i] in keep:
            path[i] = max(path[i], lat(ws[i]))
    left = [len(u) for u in uses]; seat = {}; held = {}; early = [0] * n
    for v, r in enumerate(home):
        if made[v] < 0:
            seat[v] = r
            if left[v] or v in keep:
                held[r] = v
    for r in out - set(val):
        held[r] = -1
    must = {}                                               # a value that ends up in a CMOV chain has the register of the chain's end
    for v in reversed(range(len(home))):
        if v in keep:
            must[v] = home[v]
        i = made[v]
        if i >= 0 and tie[i] is not None and v in must:
            must[tie[i]] = must[v]
    t = 0; todo = {i for i in range(last) if npre[i] == 0}; res = []; got = 0
    while got < last:
        best = None
        for i in todo:
            gone = {seat[v] for v in {v for _, v in rd[i]} | ({tie[i]} if tie[i] is not None else set()) if left[v] == 1 and v not in keep}; d = wr[i]; reg = None
            if d is not None:
                if tie[i] is not None:
                    reg = seat[tie[i]]
                    if tie[i] in keep or d in must and must[d] != reg or held.get(reg) != tie[i]:
                        return None
                elif d in must:
                    reg = must[d]
                    if reg in held and reg not in gone:
                        continue
                else:
                    x = home[d][0]; soon = set(must.values()); c = [(x, k) for k in range(P["REGS"]) if not (x == 0 and k in FIX) and ((x, k) not in held or (x, k) in gone)]
                    if not c:
                        continue
                    reg = min(c, key=lambda r: (r in soon, r != home[d], r[1]))
            s = max(t, early[i]); free = sum((home[d][0], k) not in held for k in range(P["REGS"])) if d is not None else 99; key = (s + (1000 if free <= P["RES"] and not gone and tie[i] is None else 0), -path[i], i)
            if best is None or key < best[0]:
                best = key, i, s, reg, gone
        if best is None:
            return None
        _, i, s, reg, gone = best; todo.discard(i); w = ws[i]
        for sh, v in rd[i]:
            w = w & ~(31 << sh) | seat[v][1] << sh
        for v in {v for _, v in rd[i]} | ({tie[i]} if tie[i] is not None else set()):
            left[v] -= 1
        for r in gone:
            held.pop(r, None)
        if wr[i] is not None:
            w = w & ~(31 << 23) | reg[1] << 23; seat[wr[i]] = reg
            if left[wr[i]] or wr[i] in keep:
                held[reg] = wr[i]
        res.append(w); got += 1; t = s + P["STEP"]
        for j, l in succ[i].items():
            early[j] = max(early[j], s + l); npre[j] -= 1
            if npre[j] == 0 and j < last:
                todo.add(j)
    if last < n:
        w = ws[last]
        for sh, v in rd[last]:
            w = w & ~(31 << sh) | seat[v][1] << sh
        res.append(w)
    return res


def schedule(words, env=os.environ, **over):
    if env.get("SCHED32", "1") == "0":
        return list(words)
    P = {"STEP": 4, "LFP": 9, "LINT": 4, "LMEM": 40, "LTEX": 40, "LVOTE": 8, "REGS": 32, "RES": 1}; P.update({k: int(env["S32_" + k]) for k in P if "S32_" + k in env}); P.update(over); n = len(words)
    at = {0} | {i + 1 for i, w in enumerate(words) if ends(w)} | {t for i, w in enumerate(words) if ends(w) for t in goes(w, i)}; at = sorted(a for a in at if a < n); B = list(zip(at, at[1:] + [n])); no = {a: k for k, (a, _) in enumerate(B)}
    inn = [set() for _ in B]; out = [set() for _ in B]; ch = True
    while ch:
        ch = False
        for k in reversed(range(len(B))):
            a, b = B[k]; o = set().union(*(inn[no[t]] for t in (goes(words[b - 1], b - 1) if ends(words[b - 1]) else [b]) if t in no)); s = set(o)
            for w in reversed(words[a:b]):
                r, d = names(w); s = s - d | r
            if o != out[k] or s != inn[k]:
                out[k], inn[k], ch = o, s, True
    res = []
    for k, (a, b) in enumerate(B):
        for more in range(8):                               # (out of registers: keep more of them free)
            x = block(words[a:b], inn[k], out[k], {**P, "RES": P["RES"] + more})
            if x is not None:
                break
        res += x or words[a:b]
    assert len(res) == n; return res
