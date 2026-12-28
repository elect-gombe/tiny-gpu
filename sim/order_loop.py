"""The order of a kernel's loop, searched on a model of the core (order_loop.cpp) -> sched.py calls it for programs with the line "; search" (tools/shc) or with
SCHED_SEARCH=evaluations. What may pass what: values as in sched.py; memory: accesses of a region with the same base register and other offsets are independent, but
nothing passes a shared-memory marker (region 2, words 25 and 57). A loop with a cached address the model
does not know (graph's kind) stays as it is.
A loop whose question is in tools/shc/wide/orders.txt gets the order kept there: the fastest in the circuit of several the search found (tools/shc/wide/pick.py)."""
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


KEPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools", "shc", "wide", "orders.txt")
SEED = int(os.environ.get("SCHED_SEED", "0"))              # an order from another start of the search, whatever orders.txt has (tools/shc/wide/pick.py)
STRICT = int(os.environ.get("SMH", "1") == "0")            # for a core without SMH (before 2ac27e7), which stops when a warp gets 128 slots ahead in the shared memory
NOTE = None                                                # a list: gets [question, order, what goes before the loop] of every loop


class Unsafe(Exception):
    """every order found could stop the GPU: better no program than that one"""


def key(text):
    return hashlib.sha256((text + STRICT * "strict").encode()).hexdigest()[:24]


def kept(key, file={}):
    """the order of tools/shc/wide/orders.txt for a question, a line each: "key : the order : what goes before the loop" """
    if KEPT not in file:
        file[KEPT] = {}
        if os.path.exists(KEPT):
            for l in open(KEPT):
                if l.strip() and l[0] != "#":
                    k, a, b = l.split(":"); file[KEPT][k.strip()] = [int(x) for x in a.split()], {int(x) for x in b.split()}
    return file[KEPT].get(key)


def exe():
    here = os.path.dirname(os.path.abspath(__file__)); src = os.path.join(here, "order_loop.cpp")
    e = os.path.join(here, "..", "syn", "build", "shc", "order_loop-" + hashlib.sha256(open(src, "rb").read()).hexdigest()[:16])
    if not os.path.exists(e):
        os.makedirs(os.path.dirname(e), exist_ok=True); tmp = f"{e}.{os.getpid()}"
        subprocess.run([os.environ.get("CXX", "clang++"), "-O3", "-std=c++20", "-pthread", "-o", tmp, src], check=True); os.replace(tmp, e)
    return e


def graph(ws, live_in, live_out, fields):
    """-> (nodes: (class, memory, base, offset, file, constant, ops, prec), values: per word [(shift, value, writes?)], value -> (def, register), fixed values)"""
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
    def kind(i):
        """what a memory op goes to (order_loop.cpp): 1 the shared memory, 2 the vertex memory, entry by entry, 3 any vertex, 4 a matrix, 5 a table, 6 a matrix written (region 3); 0: something else"""
        w = ws[i]; b = at(i)[0]; r = region(w); d = vals[b][0] if b >= 0 else -1; loaded = d >= 0 and ws[d] >> 28 == 7      # (loaded: its address comes from the memory)
        if r == 2: return 1
        if r == 3: return (6 if w >> 4 & 1 else 5) if w >> 28 == 8 else 0
        return (4 if w >> 28 == 7 else 0) if w >> 4 & 1 and loaded else 3 if loaded else 2 if w >> 28 == 8 else 0
    mark = lambda i: region(ws[i]) == 2 and at(i)[1] in (25, 57)
    for k, j in enumerate(mem):
        for i in mem[:k]:
            if region(ws[i]) == region(ws[j]) and 8 in (ws[i] >> 28, ws[j] >> 28):
                (b, x, l), (c, y, m) = at(i), at(j)
                if mark(i) or mark(j) or b != c or x < y + m and y < x + l:
                    prec[j].add(i)
    if any(kind(i) == 0 for i in mem):
        raise ValueError("an address the model does not know: which cache lines are used, and what they drive out")
    if ws[-1] >> 28 == 1:
        prec[n - 1] |= set(range(n - 1)); ops[n - 1] |= {i for i, w in enumerate(ws) if w >> 28 == 2}
    nodes, const, bases = [], {}, {}
    for i, w in enumerate(ws):
        c = classof(w); m = kind(i) if c >= CLS["LD"] else 0; b, off = (at(i)[0], at(i)[1]) if m else (-1, 0)
        v = next((v for _, v, wr in opnd[i] if wr), None)
        nodes.append((c, m, bases.setdefault(b, len(bases)), off, -1 if v is None or v in fixed else vals[v][1][0],
                      const.setdefault(w & ~(31 << 23 | 15 << 16), len(const)) if w >> 28 == 9 and v not in fixed else -1, sorted(ops[i]), sorted(prec[i])))
    return nodes, opnd, vals, fixed


def search(ws, live_in, live_out, fields, evals, out=True, known=True):
    """evals: 0: only the cycles of the order as it is; out: constants may go before the loop; known: with orders.txt and SCHED_SEED -> (words, order, what goes before the loop: [(word, index)], cycles a turn of the 4 warps before, after)"""
    nodes, opnd, vals, fixed = graph(ws, live_in, live_out, fields)
    taken = {vals[v][1] for v in fixed} | set(live_in) | set(live_out); pool = [[(f, k) for k in range((29, 32)[f]) if (f, k) not in taken] for f in (INT, FLT)]
    if not out:
        nodes = [(*x[:5], -1, *x[6:]) for x in nodes]
    text = f"{len(ws)} {len(pool[0]) if evals else 999} {len(pool[1]) if evals else 999}\n" + "\n".join(" ".join(map(str, (*x[:6], len(x[6]), *x[6], len(x[7]), *x[7]))) for x in nodes) + "\n"
    r = kept(key(text)) if evals and known and not SEED else None; a = b = 0
    if r:
        order, gone = r
    else:
        ask = f"{evals} {SEED or 1 if known else 1} {STRICT} {text}"
        e = exe(); c = os.path.join(os.path.dirname(e), hashlib.sha256((os.path.basename(e) + ask).encode()).hexdigest()[:24] + ".order")      # (the same question: the same answer)
        if not os.path.exists(c):
            r = subprocess.run([e], input=ask, capture_output=True, text=True)
            if r.returncode:
                raise (Unsafe if r.returncode == 2 else ValueError)(r.stderr)
            tmp = f"{c}.{os.getpid()}"; open(tmp, "w").write(r.stdout); os.replace(tmp, c)
        l = open(c).read().split("\n"); a, b, _ = map(int, l[0].split()); order = [int(x) for x in l[1].split()]; gone = {int(x) for x in l[2].split()}
    if NOTE is not None and evals and known:
        NOTE.append([text, order, sorted(gone)])
    order = [i for i in order if i not in gone]
    if not evals:
        return list(ws), list(range(len(ws))), [], a / 100, a / 100
    own, before = {}, []                                                                 # constants that leave the loop: a register each
    for i in sorted(gone):
        v = next(v for _, v, wr in opnd[i] if wr); f = vals[v][1][0]
        if nodes[i][5] not in own:
            own[nodes[i][5]] = pool[f].pop(); before.append((ws[i] & ~(31 << 23) | own[nodes[i][5]][1] << 23, i))
        vals[v] = -1, own[nodes[i][5]]; fixed.add(v)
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
