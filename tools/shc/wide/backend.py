"""From selected instructions to assembly: constants, order, registers (shc.py)."""
import hashlib
import os
import struct
import subprocess

import asm
import sched
from irread import Err

I, F = "i", "f"
NREG = {I: 29, F: 32}


def isv(x):
    return not isinstance(x, tuple)


def fval(b):
    return struct.unpack(">f", struct.pack(">I", b))[0]


def fparts(b):
    """a number as a sum of CONST.F's: 16 bits each"""
    out, rest = [], b
    while True:
        out.append(rest >> 16)
        if not rest & 0xFFFF:
            return out
        rest = struct.unpack(">I", struct.pack(">f", fval(rest) - fval(rest & 0xFFFF0000)))[0]


# tools/shc/wide/order.cpp's classes
CLASS = {"CMP": 2, "BR": 3, "FADD.32": 4, "FSUB.32": 4, "FRCP.32": 4, "FCVT.32, 0": 4, "FCVT.32, 1": 5, "FCVT.32, 2": 6, "FMUL.32": 7, "FMA.32": 7, "FMAC.32": 7, "FMAI.32": 8, "FMACI.32": 8,
         "TEX": 9, "EMITR": 10, "EMITRZ": 10, "CONST.F": 1, "LDC.F": 1}
SEARCH = "; search"                        # one whose loop sim/sched.py searches an order for
IN_ORDER = "; in order"                    # a program with this line is not for sim/sched.py


def search(blocks, nodes, budget, seed=1, miss=(3, 55)):
    """the order of a pixel shader's instructions with the fewest cycles on the model of the core in order.cpp -> (cycles a 1000 quads before, after, per block: nodes).
    blocks: (parent, taken?, leaf or -1, weight); nodes: (class, class of its other form or -1, block, operands: nodes) -> also the nodes that take their other form"""
    here = os.path.dirname(os.path.abspath(__file__)); src = os.path.join(here, "order.cpp")
    exe = os.path.join(here, "..", "..", "..", "syn", "build", "shc", "order-" + hashlib.sha256(open(src, "rb").read()).hexdigest()[:16])
    if not os.path.exists(exe):
        os.makedirs(os.path.dirname(exe), exist_ok=True)
        subprocess.run([os.environ.get("CXX", "clang++"), "-O3", "-std=c++20", "-o", f"{exe}.{os.getpid()}", src], check=True); os.replace(f"{exe}.{os.getpid()}", exe)
    text = [f"{budget} {seed} {miss[0]} {miss[1]} {sum(b[2] >= 0 for b in blocks)} {len(blocks)} {len(nodes)}"]
    text += [f"{p} {int(t)} {l} {w}" for p, t, l, w in blocks] + [" ".join(map(str, (c, c2, b, len(a), *a))) for c, c2, b, a in nodes]
    r = subprocess.run([exe], input="\n".join(text) + "\n", capture_output=True, text=True, check=True).stdout.split("\n")
    a, b, _ = map(int, r[0].split())
    o = [[int(x) for x in l.split()] for l in r[1:2 + len(blocks)]]
    return a, b, o[:-1], o[-1]


class Fn:
    def __init__(self, sel, M):
        self.s, self.M, self.pixel = sel, M, sel.pixel
        self.b = [(n, list(l)) for n, l in sel.blocks]
        self.ends()
        at = {n: k for k, (n, _) in enumerate(self.b)}
        self.succ = [[at[t] for i in l if i.op == "BR" for t in i.to] for _, l in self.b]
        self.loop = set(range(len(self.b))) if self.pixel else set()
        for k, ss in enumerate(self.succ):
            for t in ss:
                if t <= k:
                    self.loop |= set(range(t, k + 1))
        if self.pixel:                                      # block 0 comes once a warp, the rest once a quad
            self.b[0][1].insert(0, M("ARGS", None, []))
            self.b.insert(0, ("", []))
            self.succ = [[1]] + [[t + 1 for t in ss] for ss in self.succ]
            self.loop = {k + 1 for k in self.loop}
            for k, (_, l) in enumerate(self.b):
                if l and l[-1].op.startswith("EMIT"):
                    self.succ[k] = [1]

    def ends(self):
        """an EMITR ends its way: no jump to a common RET after it; blocks nothing goes to are left out"""
        at = dict(self.b)
        for _, l in self.b:
            if len(l) > 1 and l[-1].op == "BR" and l[-2].op.startswith("EMIT"):
                t = at[l[-1].to[0]]
                if all(i.op == "RET" for i in t):
                    l.pop()
        seen, todo = set(), [self.b[0][0]]
        while todo:
            n = todo.pop()
            if n not in seen:
                seen.add(n); todo += [t for i in at[n] if i.op == "BR" for t in i.to]
        self.b = [x for x in self.b if x[0] in seen]

    def sink(self):
        """what only one way of a branch needs goes there"""
        pred = [sum(k in s for s in self.succ) for k in range(len(self.b))]
        for k in range(len(self.b)):
            if len(self.succ[k]) != 2:
                continue
            l = self.b[k][1]
            for j in reversed(range(len(l))):
                i = l[j]
                if i.d is None or i.side() or i.op in ("MOV", "LDR", "LDR.F") or any(i.d is x for y in l for x in y.s) or any(y.d is i.d for y in l if y is not i):
                    continue
                lin = self.live()[0]; to = [t for t in self.succ[k] if i.d in lin[t]]
                if len(to) == 1 and pred[to[0]] == 1 and to[0] > k:
                    l.pop(j); self.b[to[0]][1].insert(0, i)

    def tree(self):
        """a pixel shader whose blocks are a tree -> (blocks, nodes) for search, with the instructions of the nodes; None if they are not"""
        nb = len(self.b); up = {t: (k, j) for k in range(1, nb) for j, t in enumerate(self.succ[k]) if t != 1}
        if not self.pixel or sum(t != 1 for k in range(1, nb) for t in self.succ[k]) != nb - 2 or any(i.op == "MOV" for _, l in self.b[1:] for i in l):
            return None
        blocks, nodes, ins, of = [], [], [], {}
        for k in range(1, nb):
            l = [i for i in self.b[k][1] if i.op != "ARGS"]; leaf = l[-1].op.startswith("EMIT")
            fall = self.fall(k)
            blocks.append((up[k][0] - 1 if k in up else -1, k in up and self.fall(up[k][0]) != k, sum(b[2] >= 0 for b in blocks) if leaf else -1, 1))
            for i in l:
                c = CLASS.get(i.op, CLASS.get(i.op + i.q, 0))
                a = [of[id(x)] for x in i.s if isv(x) and id(x) in of] + ([len(nodes) - 1] if i.op == "BR" else [])
                nodes.append((c, CLASS[i.two[0]] if i.two else -1, k - 1, list(dict.fromkeys(a)))); ins.append(i)
                if i.d is not None:
                    of[id(i.d)] = len(nodes) - 1
        return blocks, nodes, ins

    def fall(self, k):
        """the block that follows k in the program"""
        return k + 1

    def order(self, budget):
        """search's order -> (cycles a 1000 quads before, after)"""
        t = self.tree()
        if t is None:
            return None
        blocks, nodes, ins = t; a, b, o, two = search(blocks, nodes, budget)
        for k, i in enumerate(ins):
            i.was = k
        for x in two:
            i = ins[x]; i.op, i.s, i.q = i.two[0], [i.s[j] for j in i.two[1]], i.two[2]
        for k, l in enumerate(o):
            args = [i for i in self.b[k + 1][1] if i.op == "ARGS"]
            self.b[k + 1][1][:] = args + [ins[x] for x in l]
        return a, b

    def ones(self):
        """a kernel's sums and differences as x 1 + y and y (-1) + x where the frame's constants have 1 and -1: a sum may not come in the 3 cycles after any warp's multiply,
        so while the others multiply it waits; another multiply may (a shader's: order.cpp picks them one by one)"""
        for _, l in self.b:
            for i in l:
                if i.two:
                    i.op, i.s, i.q, i.two = i.two[0], [i.s[j] for j in i.two[1]], i.two[2], None

    def dce(self):
        while True:
            u = {id(x) for _, l in self.b for i in l for x in i.s if isv(x)}
            n = 0
            for _, l in self.b:
                k = [i for i in l if i.side() or id(i.d) in u]
                n += len(l) - len(k); l[:] = k
            if not n:
                return

    # ---- constants
    def constants(self, remat, first=None):
        """picks among equivalent forms the ones with constants that are there anyway; a register for each constant, set before the loop
        (the remat least used ones, those of the kind first before others: in every block that uses it)"""
        have, opt = {}, []
        for _, l in self.b:
            for i in l:
                if i.alts:
                    opt.append(i)
                elif i.op != "MOV":
                    for x in i.s:
                        if x[0] in "cfk" if isinstance(x, tuple) else False:
                            have[x] = 1
        while opt:
            n = {}
            for i in opt:
                for a in i.alts:
                    n[a[2]] = n.get(a[2], 0) + 1
            pick = next((a for i in opt for a in i.alts if a[2] in have), None)
            c = pick[2] if pick else max(n, key=lambda c: (n[c], -sum(a[2] == c for i in opt for a in i.alts[1:])))
            have[c] = 1; rest = []
            for i in opt:
                a = next((a for a in i.alts if a[2] == c), None)
                if a:
                    i.op, i.s = a[0], [a[1], a[2]]
                else:
                    rest.append(i)
            opt = rest
        use = {}
        for k, (_, l) in enumerate(self.b):
            for i in l:
                if i.op != "MOV":
                    for x in i.s:
                        if isinstance(x, tuple) and x[0] in "cfk":
                            use.setdefault(x, {}).setdefault(k, 0); use[x][k] += 1
        inl = sorted((x for x in use if any(k in self.loop for k in use[x])), key=lambda x: (first is not None and (I if x[0] == "c" else F) != first, sum(n for k, n in use[x].items() if k in self.loop), len(fparts(x[1])) if x[0] == "f" else 1))
        near = set(inl[:remat]); self.nconst = len(inl)
        first = min((k for k in self.loop), default=0)
        for x, ks in use.items():
            if x in near or not any(k in self.loop for k in ks) and len(ks) == 1:
                where = list(ks)
            else:
                where = [None]
            for w in where:
                v = self.s.new(I if x[0] == "c" else F)
                for k in ks if w is None else [w]:
                    for i in self.b[k][1]:
                        if i.op != "MOV":
                            i.s = [v if y == x and isinstance(y, tuple) else y for y in i.s]
                l = self.b[0 if w is None else w][1]
                e = next((j for j, i in enumerate(l) if v in [y for y in i.s if isv(y)]), None)
                if e is None:
                    e = len(l)
                    while e and l[e - 1].op in ("BR", "CMP"):
                        e -= 1
                l[e:e] = self.const(v, x)

    def const(self, v, x):
        M = self.M
        if x[0] == "c":
            return [M("CONST", v, [], f", #{x[1]}")]
        if x[0] == "k":
            t = self.s.new(I); return [M("CONST", t, [], ", #16"), M("LDC.F", v, [t], f", #{x[1] - 16}")]
        p = fparts(x[1]); o = [M("CONST.F", v, [], f", #{p[0]}")]
        for y in p[1:]:
            t = self.s.new(F); o += [M("CONST.F", t, [], f", #{y}"), M("FADD.32", v, [v, t])]
        return o

    def copies(self):
        """MOV of a number: CONST; a loop's next value is worked out after the last use of the old one, so both can share a register"""
        for _, l in self.b:
            j = 0
            while j < len(l):
                i = l[j]
                if i.op == "MOV" and isinstance(i.s[0], tuple) and i.s[0][0] in "cfk":
                    l[j:j + 1] = self.const(i.d, i.s[0])
                j += 1
            for i in [i for i in l if i.op == "MOV" and isv(i.s[0])]:
                p, v = i.d, i.s[0]
                j = next((j for j, x in enumerate(l) if x.d is v and not x.side() and x.op != "MOV"), None)
                if j is None or sum(x.d is v for x in l) != 1:
                    continue
                e = l.index(i)
                u = max((k for k in range(j + 1, e) if any(y is p for y in l[k].s)), default=None)
                if u is None or any(any(y is v for y in l[k].s) for k in range(j + 1, u + 1)) or l[j].op in ("LDR", "LDR.F", "TEX"):
                    continue
                l.insert(u, l.pop(j))

    # ---- order: few registers alive
    def squeeze(self):
        live = self.live()[1]
        for k, (_, l) in enumerate(self.b):
            n = len(l); tail = n
            while tail and l[tail - 1].op in ("BR", "CMP", "RET", "EMITR", "EMITRZ"):
                tail -= 1
            dep = [set() for _ in range(n)]
            df, us, st, ld, tx = {}, {}, {}, {}, None
            for j, i in enumerate(l):
                for x in i.s:
                    if isv(x):
                        if x in df:
                            dep[j].add(df[x])
                        us.setdefault(x, []).append(j)
                if i.d is not None:
                    dep[j] |= {u for u in us.get(i.d, []) if u != j}
                    if i.d in df:
                        dep[j].add(df[i.d])
                    df[i.d] = j; us[i.d] = []
                if i.op[:3] in ("LDR", "STR"):
                    r = i.region()
                    dep[j] |= set(st.get(r, [])[-1:]) if i.op[0] == "L" else set(st.get(r, [])[-1:]) | set(ld.get(r, []))
                    (ld if i.op[0] == "L" else st).setdefault(r, []).append(j)
                    if i.op[0] == "S":
                        ld[r] = []
                if i.op == "TEX":
                    dep[j] |= {tx} - {None}; tx = j
                if i.op == "ARGS":
                    for x in range(j + 1, n):
                        dep[x].add(j)
            left = {}
            for j in range(n):
                for x in {x for x in l[j].s if isv(x)}:
                    left[x] = left.get(x, 0) + 1
            done, out = set(), []
            while len(out) < tail:
                best = None
                for j in range(tail):
                    if j in done or not dep[j] <= done:
                        continue
                    i = l[j]
                    d = 1 if i.d is not None and not any(i.d is x for x in i.s) else 0
                    d -= sum(left[x] == 1 and x not in live[k] for x in {x for x in i.s if isv(x)})
                    if best is None or (d, j) < best:
                        best = (d, j)
                j = best[1]; done.add(j); out.append(l[j])
                for x in {x for x in l[j].s if isv(x)}:
                    left[x] -= 1
            l[:] = out + l[tail:]

    # ---- registers
    def live(self):
        nb = len(self.b); lin, lout = [set() for _ in range(nb)], [set() for _ in range(nb)]
        ch = True
        while ch:
            ch = False
            for k in reversed(range(nb)):
                o = set().union(*(lin[t] for t in self.succ[k])) if self.succ[k] else set()
                s = set(o)
                for i in reversed(self.b[k][1]):
                    self.back(i, s)
                if o != lout[k] or s != lin[k]:
                    lin[k], lout[k], ch = s, o, True
        return lin, lout

    def back(self, i, s):
        if i.op == "ARGS":
            s -= set(self.s.args)
        s.discard(i.d); s |= {x for x in i.s if isv(x)}

    def color(self):
        """registers for everything (copies joined where possible) -> {V: number} or None"""
        lin, lout = self.live()
        adj = {}
        def meet(a, b):
            if a is not b and a.k == b.k:
                adj.setdefault(a, set()).add(b); adj.setdefault(b, set()).add(a)
        for k, (_, l) in enumerate(self.b):
            s = set(lout[k])
            if self.pixel and k == 0:                       # the first quad's x, y are there before the part that runs once a warp
                s |= set(self.s.args)
                for d in self.s.args:
                    adj.setdefault(d, set())
            for i in reversed(l):
                for d in ([i.d] if i.d is not None else self.s.args if i.op == "ARGS" else []):
                    adj.setdefault(d, set())
                    for x in s | (set(self.s.args) if i.op == "ARGS" else set()):
                        if not (i.op == "MOV" and i.s[0] is x):
                            meet(d, x)
                self.back(i, s)
        rep = {v: v for v in adj}
        def find(v):
            while rep[v] is not v:
                v = rep[v]
            return v
        for _, l in self.b:
            for i in l:
                if i.op == "MOV" and isv(i.s[0]):
                    a, b = find(i.d), find(i.s[0])
                    if a is b or b in adj[a] or (a.fix is not None and b.fix is not None):
                        continue
                    if b.fix is not None:
                        a, b = b, a
                    if a.fix is not None and any(find(x).fix == a.fix for x in adj[b]):
                        continue
                    rep[b] = a
                    for x in adj.pop(b):
                        adj[x].discard(b); adj[x].add(a); adj[a].add(x)
        col = {v: v.fix for v in adj if v.fix is not None}
        g = {v: set(n) for v, n in adj.items() if v.fix is None}; stack = []
        deg = {v: len(n) for v, n in g.items()}
        while deg:
            v = next((v for v in deg if deg[v] < NREG[v.k]), None) or max(deg, key=deg.get)
            del deg[v]; stack.append(v)
            for x in g[v]:
                if x in deg:
                    deg[x] -= 1
        turn = {I: 0, F: 0}                                 # (a shader: every register in turn, so that no write has to wait for an older one)
        while stack:
            v = stack.pop(); used = {col[x] for x in adj[v] if x in col}; n = NREG[v.k]
            r = next((r for r in ((turn[v.k] + j) % n for j in range(n)) if r not in used), None)
            if r is None:
                return None
            col[v] = r
            if self.pixel:
                turn[v.k] = r + 1
        return {v: col[find(v)] for v in rep}

    # ---- output
    def text(self, col):
        def nm(x):
            if isv(x):
                return ("R" if x.k == I else "F") + str(col[x])
            return {29: "%blockIdx", 31: "%threadIdx"}[x[1]]
        out, note = [], os.environ.get("SHC_LINES") == "1"
        for k, (n, l) in enumerate(self.b):
            if k:
                out.append(f"    {'main' if self.pixel and k == 1 else f'L{k}'}:")
            e, at = len(out), None
            for i in l + [None]:
                if note and at:                              # SHC_LINES=1: "; @ line of the source, place before the search (a pixel shader's; in its part after main:)"
                    out[e:] = [f"{x}   ; @{at.line or ''},{'' if at.was is None else at.was}" for x in out[e:]]
                e, at = len(out), i
                if i is None:
                    break
                if i.op == "ARGS":
                    continue
                if i.op == "MOV":
                    d, s = nm(i.d), nm(i.s[0])
                    if d != s:
                        out += [f"        OR {d}, {s}, {s}"] if i.d.k == I else [f"        CONST.F {d}, #32768", f"        FADD.32 {d}, {s}, {d}"]
                elif i.op == "BR":
                    t, c = self.succ[k], {"ne": "BRnp", "eq": "BRz", "all": "BRp", "": "BR"}[i.q]
                    if len(t) == 2:
                        if c != "BRp" and (t[0] == k + 1 or t[1] <= k < t[0] != k + 1 != t[1]):      # (a loop's way back is the one branch it takes)
                            t, c = t[::-1], {"BRnp": "BRz", "BRz": "BRnp"}[c]
                        out.append(f"        {c} L{t[0]}"); t = t[1:]
                    if t[0] != k + 1:
                        out.append(f"        BR L{t[0]}")
                elif i.op in ("CMP", "RET", "STR", "STR.F", "EMITR", "EMITRZ"):
                    out.append(f"        {i.op} {', '.join(nm(x) for x in i.s)}{i.q}".rstrip())
                else:
                    out.append(f"        {i.op} {', '.join([nm(i.d)] + [nm(x) for x in i.s])}{i.q}")
        return "\n".join(out) + "\n"


def finish(Select, M, fn, args, blocks, lat=None, info=None, slots=None):
    lat = lat or ((9, 4, 30) if fn.startswith("px_") else (6, 4, 20)); bias = 24 if fn.startswith("px_") else 0
    sec = float(os.environ.get("SHC_SEARCH", "8"))
    if fn.startswith("px_") and sec >= 0:
        f = Fn(Select(fn, args, blocks, slots), M)
        f.dce(); f.sink(); f.constants(0); f.copies(); c = f.order(sec); col = f.color() if c else None
        if col:
            t = f.text(col)
            if info is not None:
                facts(info, fn, t, slots, cycles=[round(x / 1000, 1) for x in c])
            return IN_ORDER + "\n" + t
    best, tried, full, seen, all_ = None, 0, None, set(), []
    for squeeze, first in ((0, F), (0, I), (1, F), (1, I)):
        left = 3                                            # how many variants more once there is one that fits
        for remat in range(40):
            f = Fn(Select(fn, args, blocks, slots), M)
            if not f.pixel:
                f.ones()
            f.dce(); f.constants(remat, first); f.copies()
            if remat > f.nconst:
                break
            if squeeze:
                f.squeeze()
            col = f.color(); tried += 1
            if col is None:
                continue
            t = f.text(col)
            if t in seen:
                continue
            seen.add(t)
            w, lb = asm.assemble(t, want_labels=True)
            c = sched.cost(w, os.environ, lat, lb.get("main", 0), bias)
            if c is None:
                full = full or t; continue
            all_.append((c, len(all_), t, remat, squeeze))
            if best is None or c < best[0]:
                best = (c, t, remat, squeeze)
            left -= 1
            if not left:
                break
    if best and not fn.startswith("px_") and len(all_) > 1 and os.environ.get("SHC_PICK", "1") == "1":      # the best few once more, on the model of the core
        m = [(sched.turns(asm.assemble(x[2]), os.environ, lat, 400), x) for x in sorted(all_)[:4]]
        if all(a is not None for a, _ in m):
            _, x = min(m); best = (x[0], *x[2:])
    if best is None:
        if full:
            best = (0, full, -1, -1)
        else:
            raise Err(f"{fn}: too many values alive at once for {NREG[I]} integer and {NREG[F]} FP registers")
    if info is not None:
        facts(info, fn, best[1], slots, estimate=round(best[0]), remat=best[2], squeeze=best[3], variants=tried)
    return best[1] if fn.startswith("px_") else SEARCH + "\n" + best[1]


def facts(info, fn, text, slots, **more):
    ins = [x.strip() for x in text.split("\n") if x.strip()]
    k = ins.index("main:") + 1 if "main:" in ins else 0
    info.update(name=fn[3:], instructions=sum(x[-1] != ":" for x in ins), **more)
    if k:
        info["a quad"] = sum(x[-1] != ":" for x in ins[k:])
    if slots.at:
        info["frame"] = {k: b for b, k in sorted(slots.at.items(), key=lambda x: x[1])}
