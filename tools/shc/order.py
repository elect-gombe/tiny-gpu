"""The order of a compiled program's instructions: each block's own, searched on a model of the core (order.cpp).
order(code, launch, pixel, allocate) -> the code in the new order with its registers. It works on core32.Alloc's result: a value is what shares a register there, copies that fell away are gone.
What may pass what: a value's writers and readers keep their order; memory: stores and other accesses of the same memory (@g, @s, @p) with the same base register and another offset are independent,
with another base register they are not; done() stays behind everything of @g and @s that is before it.
env: SHC_SEARCH: runs of the model a block (default 6000; 0: no search)"""
import hashlib
import os
import subprocess

from core32 import F, I, M, V

HERE = os.path.dirname(os.path.abspath(__file__)); BUILD = os.path.join(HERE, "..", "..", "syn", "build", "shc"); EVALS = int(os.environ.get("SHC_SEARCH", 6000)); SEED = int(os.environ.get("SHC_SEED", 1))
CLS = "INT FADD FCVTI FMUL FMAI FRCP TEX LDS LDP LDG STS STP STG END".split()
ENDS = ("BR", "BNZ", "BZ", "BRALL", "EXIT", "EMITR", "EMITRZ")


def classof(m):
    h = m.op.split(".")[0]
    if h in ("LD", "ST"):
        return h + {"g": "G", "s": "S", "d": "S", "p": "P"}[m.q[1]]
    return {"FADD": "FADD", "FSUB": "FADD", "FCVTS": "FADD", "FCVTU": "FADD", "FCVTI": "FCVTI", "FMUL": "FMUL", "FMA": "FMUL", "FMAC": "FMUL", "FMAI": "FMAI", "FMULI": "FMAI", "FRCP": "FRCP", "TEX": "TEX"}.get(h, "END" if m.op in ENDS else "INT")


def flat(a):
    """an Alloc's code with one register name for each value"""
    c = lambda v: (v.k, a.col[a.find(v)]); f = lambda x: a.find(x) if isinstance(x, V) else x; out = []
    for b, l in a.code:
        out.append((b, [M(m.op, f(m.d) if m.d else None, [f(x) for x in m.s], m.q, m.tied, m.to and list(m.to)) for m in l if not (m.op in ("MOV", "MOV.F") and isinstance(m.s[0], V) and m.s[0].k == m.d.k and c(m.s[0]) == c(m.d))]))
    return out


def graph(l, inn, out, loop):
    """-> (each instruction's operands' makers, what has to come before it, the values)"""
    n = len(l); ops = [set() for _ in l]; prec = [set() for _ in l]; wrote, read, at = {}, {}, {}
    last = {m.d: i for i, m in enumerate(l) if m.d}
    for i, m in enumerate(l):
        for v in dict.fromkeys(m.reads()):
            if v in wrote:
                ops[i].add(wrote[v])
            elif loop and v in last:
                ops[i].add(n + last[v])
            read.setdefault(v, set()).add(i); at.setdefault(v, set()).add(i)
        if m.d:
            prec[i] |= read.get(m.d, set()) | ({wrote[m.d]} if m.d in wrote else set()); wrote[m.d] = i; read[m.d] = set(); at.setdefault(m.d, set()).add(i)
        prec[i].discard(i)
    mem = [i for i, m in enumerate(l) if m.op.split(".")[0] in ("LD", "ST")]
    for k, j in enumerate(mem):
        b, (y, t) = l[j].s[0], l[j].q; sj = l[j].op[0] == "S"
        for i in mem[:k]:
            a, (x, s) = l[i].s[0], l[i].q; si = l[i].op[0] == "S"
            if "d" in (s, t):
                if s in "gsd" and t in "gsd":
                    prec[j].add(i)
            elif s == t and (si or sj) and not (a is b and x != y and not any(q.d is a for q in l[i:j])):
                prec[j].add(i)
    if l[-1].op in ENDS:
        prec[-1] |= set(range(n - 1))
    for v in inn | out:
        at.setdefault(v, set())
    return ops, prec, [(v, v in inn, v in out, sorted(s)) for v, s in at.items()]


def exe():
    src = os.path.join(HERE, "order.cpp"); e = os.path.join(BUILD, "order-" + hashlib.sha256(open(src, "rb").read()).hexdigest()[:16])
    if not os.path.exists(e):
        os.makedirs(BUILD, exist_ok=True); tmp = f"{e}.{os.getpid()}"; subprocess.run([os.environ.get("CXX", "clang++"), "-O3", "-std=c++20", "-pthread", "-o", tmp, src], check=True); os.replace(tmp, e)
    return e


def units(l):
    """[places in l]: two loads, or stores, that will be one instruction (core32.pairs) stay together"""
    import core32
    o = []; i = 0
    while i < len(l):
        a, b = l[i], l[i + 1] if i + 1 < len(l) else None
        two = b is not None and core32.PAIRS & {"LD": 1, "ST": 2}.get(a.op.split(".")[0], 0) and a.op == b.op and a.q[1:] == b.q[1:] == ("g",) and a.s[0] is b.s[0] and a.q[0] ^ b.q[0] == 2 and a.d is not a.s[0]
        o.append([i, i + 1] if two else [i]); i += len(o[-1])
    return o


def question(l, inn, out, loop, kind, cap, evals):
    """order.cpp's input"""
    ops, prec, vals = graph(l, inn, out, loop); us = units(l); n = len(l); no = {i: u for u, x in enumerate(us) for i in x}; t = lambda s, me: {no[i] if i < n else len(us) + i - n for i in s} - {me}
    ops, prec, vals = [t(set().union(*(ops[i] for i in x)), u) for u, x in enumerate(us)], [t(set().union(*(prec[i] for i in x)), u) for u, x in enumerate(us)], [(v, a, b, sorted({no[i] for i in s})) for v, a, b, s in vals]; l = [l[x[0]] for x in us]
    num = lambda s: " ".join(map(str, (len(s), *sorted(s)))); vals = [x for x in vals if x[0] not in cap["free"]]
    c = [CLS.index(classof(m)) for m in l]
    return f"{evals} {SEED} {kind} {len(l)} {len(vals)} {cap[I]} {cap[F]}\n" + "".join(f"{k} {num(o)} {num(p)}\n" for k, o, p in zip(c, ops, prec)) + "".join(f"{int(v.k == F)} {int(a)} {int(b)} {num(s)}\n" for v, a, b, s in vals)


def search(l, inn, out, loop, kind, cap, evals, note=None):
    if len(l) < 4 or evals <= 0:
        return l
    ask = question(l, inn, out, loop, kind, cap, evals); e = exe(); f = os.path.join(BUILD, hashlib.sha256((e[-16:] + os.environ.get("ORDER_MEM", "") + ask).encode()).hexdigest()[:24] + ".order32")      # (the same question: the same answer)
    if not os.path.exists(f):
        r = subprocess.run([e], input=ask, capture_output=True, text=True)
        if r.returncode:
            raise RuntimeError(r.stderr)
        open(f"{f}.{os.getpid()}", "w").write(r.stdout); os.replace(f"{f}.{os.getpid()}", f)
    a, b = open(f).read().split("\n")[:2]
    if note is not None:
        note.append((len(l), *(int(x) / 100 for x in a.split())))
    us = units(l); return [l[i] for u in b.split() for i in us[int(u)]]


def order(a, launch, pixel, alloc, nreg, evals=None, note=None):
    """a: core32.Alloc; alloc(code) -> an Alloc for the code in its new order, or None if registers do not suffice"""
    evals = EVALS if evals is None else evals; code = flat(a); a.code = code; out = a.live(); total = sum(len(l) for _, l in code)
    inn = {}
    for b, l in code:
        s = set(out[b])
        for m in reversed(l):
            s -= {m.d} if m.d else set(); s |= set(m.reads())
        inn[b] = s
    free = {v for v, c in launch.pins.items() if v.k == I and c >= 29}
    mem = [m for _, l in code for m in l if m.op.split(".")[0] in ("LD", "ST") and m.q[1] in "sd"]; at = [m.q[0] for m in mem] or [0]
    kind = int(pixel) + 2 * (len(code) == 1 and any(m.op[:2] == "LD" for m in mem)) + 4 * (max(at) - (min(at) & ~31) >= 32)       # (order.cpp's kinds)
    for less in range(6):                                   # (the interval model says that they fit; the colouring may still fail over several blocks)
        cap = {I: nreg[I] - less, F: nreg[F] - less, "free": free}; res = []
        for b, l in code:
            res.append((b, search([M(m.op, m.d, m.s, m.q, m.tied, m.to) for m in l], inn[b], out[b], b in (l[-1].to or ()), kind, cap, min(evals, evals * 4 * len(l) // total + 200), note if not less else None)))
        r = alloc([(b, [M(m.op, m.d, m.s, m.q, m.tied, m.to and list(m.to)) for m in l]) for b, l in res])
        if r is not None:
            return r
    return alloc(code)


def assembly(text, nreg, evals=None, note=None, pixel=False):
    """an assembly program from elsewhere (by hand, or tools/shc's) -> the same instructions in the order that the search finds, as text"""
    import re
    import core32
    line = re.compile(r"[RF]\d+$"); lines = [x.split(";") for x in text.split("\n")]; blocks = [["entry", []]]; used = {}; n = 0
    for x, *c in lines:
        x = x.strip()
        if not x:
            continue
        if x.endswith(":"):
            blocks.append([x[:-1], []]); continue
        op, _, r = x.partition(" "); a = [y.strip() for y in r.split(",")] if r else []; blocks[-1][1].append((op, a, any("last" == y.strip() for y in c)))
        if op in ("BNZ", "BZ", "BR", "BRALL", "EXIT", "EMITR", "EMITRZ"):
            n += 1; blocks.append([f"next{n}", []])
    if not blocks[-1][1]:
        blocks.pop()
    names = [b for b, _ in blocks]; alias = {}
    for k, (b, l) in enumerate(blocks):                     # (an empty block: the one after it)
        alias[b] = next(c for c, m in blocks[k:] if m)
    blocks = [[b, l] for b, l in blocks if l]; names = [b for b, _ in blocks]; code = []; reg = {}
    def r(x):
        return reg.setdefault(x, V(x[0], len(reg)))
    def o(x, op):
        if line.match(x):
            return r(x)
        import k138
        f = x.endswith("f") or "." in x; return ("f" if f else "i", k138._imm(x) if f or not re.fullmatch(r"#-?\d+", x) else int(x[1:]) & 0xFFFFFFFF)
    for k, (b, l) in enumerate(blocks):
        out = []; nxt = names[k + 1] if k + 1 < len(blocks) else None
        for op, a, last in l:
            h = op.split(".")[0]
            if op == "JOIN":
                continue
            if op in ("BNZ", "BZ"):
                out.append(M(op, None, [r(a[0])], to=[alias[a[1]], nxt]))
            elif op == "BR":
                out.append(M(op, to=[alias[a[0]]]))
            elif op == "EXIT":
                out.append(M(op))
            elif h in ("LD", "ST"):
                ad = a[h == "LD"][1:-1].split(" + "); off = int(ad[1][1:]) if len(ad) > 1 else 0; v = r(a[0] if h == "LD" else a[1]); q = (off, "d" if last else a[-1][1]); f = h + ".F" * (v.k == F)
                out.append(M(f, v, [r(ad[0])], q) if h == "LD" else M(f, None, [r(ad[0]), v], q))
            elif op in ("FMA", "FMAC", "FMAI"):
                out.append(M(op, r(a[0]), [r(y) for y in a[1:-1]], int(a[-1][1:])))
            elif op in ("EMITR", "EMITRZ"):
                out.append(M(op, None, [r(y) for y in a]))
            else:
                d = r(a[0]); f = ".F" * (d.k == F and h in ("MOV", "CMOV")); s = [o(y, op) for y in a[1:]]
                if f and not isinstance(s[-1], V):
                    s[-1] = ("f", s[-1][1])
                out.append(M(h + f if f else op, d, s, tied=h == "CMOV"))
        if not out or out[-1].op not in ENDS:
            out.append(M("BR", to=[nxt]))
        code.append((b, out))
    # a register's separate lives: the writes that one read can see belong together
    writes = [(b, i, m.d) for b, l in code for i, m in enumerate(l) if m.d]; pre = {}; gen = {}
    for b, l in code:
        g = {}
        for i, m in enumerate(l):
            if m.d:
                g[m.d] = {(b, i)}
        gen[b] = g; pre[b] = {}
    first = names[0]; pre[first] = {v: {("in", v)} for v in reg.values()}; change = True
    while change:
        change = False
        for b, l in code:
            end = {v: gen[b].get(v, pre[b].get(v, set())) for v in reg.values()}
            for t in l[-1].to or ():
                for v, s in end.items():
                    if not s <= pre[t].get(v, set()):
                        pre[t][v] = pre[t].get(v, set()) | s; change = True
    up = {}
    def find(x):
        while x in up:
            x = up[x]
        return x
    def join(s):
        s = [find(x) for x in s]
        for x in s[1:]:
            if find(x) != find(s[0]):
                up[find(x)] = find(s[0])
        return s[0] if s else None
    seen = []
    for b, l in code:
        now = {v: set(s) for v, s in pre[b].items()}
        for i, m in enumerate(l):
            seen.append((m, [(j, frozenset(now.get(x, ()) or {("in", x)})) for j, x in enumerate(m.s) if isinstance(x, V)], frozenset(now.get(m.d, ()) or {("in", m.d)}) | {(b, i)} if m.tied else {(b, i)} if m.d else None))
            if m.d:
                now[m.d] = {(b, i)}
    for m, s, d in seen:
        for _, x in s:
            join(sorted(x, key=repr))
        if d:
            join(sorted(d, key=repr))
    val = {}; pins = {}
    def value(x, old):
        x = find(x)
        if x not in val:
            val[x] = V(old.k, 1000 + len(val))
        return val[x]
    for m, s, d in seen:
        for j, x in s:
            old = m.s[j]; m.s[j] = value(next(iter(x)), old)
        if d:
            m.d = value(next(iter(d)), m.d)
    back = {v: k for k, v in reg.items()}
    for x, v in val.items():
        for y in [("in", w) for w in back]:
            if find(y) == x:
                pins[v] = int(back[y[1]][1:])
    launch = core32_launch(pins)
    def alloc(c):
        for eager in (False, True):
            try:
                return core32.Alloc(c, nreg, 0, 5000, launch, eager)
            except core32.Err:
                pass
    a = alloc(code); assert a, "not enough registers"
    return order(a, launch, pixel, alloc, nreg, evals, note).text()


def core32_launch(pins):
    import cpp as shc
    l = shc.Launch(); l.pins = pins; return l
