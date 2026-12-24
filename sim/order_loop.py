"""The order of a kernel's loop, searched on a model of the core (order_loop.cpp) -> sched.py calls it for programs with the line "; search" (tools/shc) or with
SCHED_SEARCH=evaluations. What may pass what: values as in sched.py; memory: accesses of a region with the same base register and other offsets are independent, but
nothing passes a shared-memory marker (region 2, words 25 and 57), and the cached loads and stores keep their order."""
import hashlib
import os
import subprocess

import sbann

INT, FLT = 0, 1
CLS = dict(INT=0, INTF=1, CMP=2, BR=3, FADD=4, FCVT1=5, FCVT2=6, FMUL=7, FMAI=8, LD=9, LDF=10, ST=11)


def classof(w):
    op = w >> 28
    if op == 7: return CLS["LDF" if w >> 4 & 1 else "LD"]
    if op == 8: return CLS["ST"]
    if op == 9: return CLS["INTF" if w >> 22 & 1 else "INT"]
    if op == 2: return CLS["CMP"]
    if op == 1: return CLS["BR"]
    if op == 0xC: return CLS["FMAI" if w >> 11 & w >> 5 & 1 else "FMUL"]
    if op in (0xA, 0xB): return CLS["FADD"]
    if op == 0xE: return CLS[("FADD", "FCVT1", "FCVT2", "FADD")[w >> 10 & 3]]
    if op == 0 and w >> 8 & 15 == 9: return CLS["INTF" if w >> 12 & 1 else "INT"]
    return CLS["INT"]


def region(w):
    return max(w >> 11 & 3, 1)


def exe():
    here = os.path.dirname(os.path.abspath(__file__)); src = os.path.join(here, "order_loop.cpp")
    e = os.path.join(here, "..", "syn", "build", "shc", "order_loop-" + hashlib.sha256(open(src, "rb").read()).hexdigest()[:16])
    if not os.path.exists(e):
        os.makedirs(os.path.dirname(e), exist_ok=True); tmp = f"{e}.{os.getpid()}"
        subprocess.run([os.environ.get("CXX", "clang++"), "-O3", "-std=c++20", "-o", tmp, src], check=True); os.replace(tmp, e)
    return e


def graph(ws, live_in, live_out, fields):
    """-> (nodes: (class, time, group, miss %, miss cycles, file, constant, ops, prec), values: per word [(shift, value, writes?)], value -> (def, register), fixed values)"""
    n = len(ws); cur, vals, opnd = {}, [], []
    for r in sorted(live_in):
        cur[r] = len(vals); vals.append((-1, r))
    first = dict(cur); use = {}
    for i, w in enumerate(ws):
        o = []; fs = [(sh, (fl, w >> sh & 31), wr) for sh, fl, wr in fields(w) if not (fl == INT and (w >> sh & 31) >= 29)]
        for sh, r, wr in fs:
            if not wr:
                o.append((sh, cur[r], 0)); use.setdefault(cur[r], set()).add(i)
        for sh, r, wr in fs:
            if wr:
                cur[r] = len(vals); vals.append((i, r)); o.append((sh, cur[r], 1))
        opnd.append(o)
    fixed = {v for r, v in cur.items() if r in live_out} | set(first.values())          # these keep their registers for the whole loop
    prec = [set() for _ in range(n)]; ops = [set() for _ in range(n)]
    for i in range(n):
        for _, v, wr in opnd[i]:
            if not wr:
                d, r = vals[v]
                if d >= 0:
                    ops[i].add(d)
                elif vals[cur[r]][0] >= 0:
                    ops[i].add(n + vals[cur[r]][0])                                      # of the turn before
    hold = {r for r in first} | {vals[v][1] for v in fixed}
    for r in hold:                                                                       # a register's old value is read before the one for the next turn is written (values in between get registers of their own)
        if r in first and vals[cur[r]][0] >= 0 and cur[r] in fixed:
            prec[vals[cur[r]][0]] |= use.get(first[r], set()) - {vals[cur[r]][0]}
    mem = [i for i, w in enumerate(ws) if w >> 28 in (7, 8)]
    def at(i):
        w = ws[i]; b = next((v for sh, v, wr in opnd[i] if sh == 18 and not wr), -1); return b, w >> 5 & 63, 2 if w >> 4 & 1 else 1
    mark = lambda i: region(ws[i]) == 2 and at(i)[1] in (25, 57)
    for k, j in enumerate(mem):
        for i in mem[:k]:
            if region(ws[i]) == region(ws[j]) and 8 in (ws[i] >> 28, ws[j] >> 28):
                (b, x, l), (c, y, m) = at(i), at(j)
                if mark(i) or mark(j) or b != c or x < y + m and y < x + l:
                    prec[j].add(i)
    for i, j in zip(c := [i for i in mem if region(ws[i]) != 2], c[1:]):                  # the cache's lines are used one after another, as sched.py has them: the model does not
        prec[j].add(i)                                                                   # see a line that another one drives out
    if ws[-1] >> 28 == 1:
        prec[n - 1] |= set(range(n - 1)); ops[n - 1] |= {i for i, w in enumerate(ws) if w >> 28 == 2}
    nodes, groups, const = [], {}, {}; still = {v for r, v in first.items() if cur[r] == v}      # (values that stay as they are from turn to turn)
    for i, w in enumerate(ws):
        c = classof(w); t, g, p, m = 0, -1, 0, 0
        if c >= CLS["LD"]:
            t = 285; r = region(w); b = at(i)[0]                                         # (measured: tools/ktrace.py)
            if c == CLS["LDF"] and r == 1 and b not in still:                            # a matrix: two addresses among the 4 lanes now and then, a line's first load may miss
                t, p, m = 420, 45, 33; g = groups.setdefault((b, at(i)[1] >> 4), len(groups)) % 64
            elif c == CLS["ST"] and r == 1 and w >> 4 & 1:                               # a matrix, 4 addresses
                t, p, m = 900, 50, 100; g = groups.setdefault((b, at(i)[1] >> 4), len(groups)) % 64
            elif c == CLS["ST"] and r == 3:
                t = 860
            elif r == 3:
                p, m = 13, 45; g = groups.setdefault((3, at(i)[0]), len(groups)) % 64
        v = next((v for _, v, wr in opnd[i] if wr), None)
        nodes.append((c, t, g, p, m, -1 if v is None or v in fixed else vals[v][1][0],
                      const.setdefault(w & ~(31 << 23 | 15 << 16), len(const)) if w >> 28 == 9 and v not in fixed else -1, sorted(ops[i]), sorted(prec[i])))
    return nodes, opnd, vals, fixed


def search(ws, live_in, live_out, fields, evals, out=True, seed=1):
    """evals: 0: only the cycles of the order as it is; out: constants may go before the loop -> (words, order, what goes before the loop: [(word, index)], cycles a turn of the 4 warps before, after)"""
    nodes, opnd, vals, fixed = graph(ws, live_in, live_out, fields)
    taken = {vals[v][1] for v in fixed} | set(live_in) | set(live_out); pool = [[(f, k) for k in range((29, 32)[f]) if (f, k) not in taken] for f in (INT, FLT)]
    if not out:
        nodes = [(*x[:6], -1, *x[7:]) for x in nodes]
    text = f"{evals} {seed} {len(ws)} {len(pool[0]) if evals else 999} {len(pool[1]) if evals else 999}\n" + "\n".join(" ".join(map(str, (*x[:7], len(x[7]), *x[7], len(x[8]), *x[8]))) for x in nodes) + "\n"
    e = exe(); c = os.path.join(os.path.dirname(e), hashlib.sha256((os.path.basename(e) + text).encode()).hexdigest()[:24] + ".order")      # (the same question: the same answer)
    if not os.path.exists(c):
        r = subprocess.run([e], input=text, capture_output=True, text=True)
        if r.returncode:
            raise ValueError(r.stderr)
        tmp = f"{c}.{os.getpid()}"; open(tmp, "w").write(r.stdout); os.replace(tmp, c)
    l = open(c).read().split("\n"); a, b, _ = map(int, l[0].split()); order = [int(x) for x in l[1].split()]; gone = {int(x) for x in l[2].split()}; order = [i for i in order if i not in gone]
    if not evals or 400 * len(ws) < a / 3:                                               # (it only waits for the memory: another order gains nothing, and the model does not see all it may lose)
        return list(ws), list(range(len(ws))), [], a / 100, a / 100
    own, before = {}, []                                                                 # constants that leave the loop: a register each
    for i in sorted(gone):
        v = next(v for _, v, wr in opnd[i] if wr); f = vals[v][1][0]
        if nodes[i][6] not in own:
            own[nodes[i][6]] = pool[f].pop(); before.append((ws[i] & ~(31 << 23) | own[nodes[i][6]][1] << 23, i))
        vals[v] = -1, own[nodes[i][6]]; fixed.add(v)
    # registers: the one that has been free for longest
    end = {}
    for k, i in enumerate(order):
        for _, v, wr in opnd[i]:
            end[v] = k
    free = [list(p) for p in pool]; seat = {v: vals[v][1] for v in fixed}; out = []
    for k, i in enumerate(order):
        w = ws[i]
        for sh, v, wr in opnd[i]:
            if not wr:
                w = w & ~(31 << sh) | seat[v][1] << sh
        for v in {v for _, v, wr in opnd[i] if not wr}:
            if v not in fixed and end[v] == k:
                free[seat[v][0]].append(seat[v])
        for sh, v, wr in opnd[i]:
            if wr:
                if v not in fixed:
                    seat[v] = free[vals[v][1][0]].pop(0)
                    if end[v] == k:
                        free[seat[v][0]].append(seat[v])
                w = w & ~(31 << sh) | seat[v][1] << sh
        out.append(w)
    return out, order, before, a / 100, b / 100
