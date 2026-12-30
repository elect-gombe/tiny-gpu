"""Shorter forms of the core's instructions, for both front ends: what nobody reads of a number is not made right.

run(code, new, pins, address): code: blocks of core32.M, called by k138.fuse, changed in place; address: the bits of an address that the memory looks at. Known: the bits of a register that are 0 for sure. Demand: the bits that somebody reads.
> A step that only changes bits nobody reads goes (masks, signs brought down); 0 or x is a product; conditions are kept as their opposite where that saves turning them."""
import collections

from core32 import F, I, M, V

ALL, S31 = 0xFFFFFFFF, 0x80000000
u32 = lambda x: x & ALL
low = lambda n: (1 << n) - 1
num = lambda x: isinstance(x, tuple) and x[0] == "i"
ONE = ALL ^ 1
EITHER = {"ADD", "SUB", "AND", "OR", "XOR", "SHL", "SHR", "MUL", "CMP.eq", "CMP.lt", "CMP.ltu"}


def known_(m, K):
    """bits of m's result that are 0"""
    op, s = m.op, m.s; k = lambda x: ~x[1] & ALL if isinstance(x, tuple) and x[0] in "if" else K(x) if isinstance(x, V) else 0; top = lambda z: 32 - (~z & ALL).bit_length()
    if m.d.k == F:
        return 0x3F
    if op[:3] == "CMP":
        return ONE
    if op in ("MOV", "BITS"):
        return k(s[0])
    if op == "CMOV":
        return k(s[1])
    if op in ("FCVTI", "TEX", "FMAI", "FMULI", "TEX.L", "TEX.LF"):
        return 0xFFFF0000
    if op in ("MIN16", "MAX16"):
        return k(s[0]) & k(s[1]) & 0xFFFF0000
    if op == "SHADE":
        return k(s[0]) & 0xFFFF0000
    if op == "AND":
        return k(s[0]) | k(s[1])
    if op in ("OR", "XOR"):
        return k(s[0]) & k(s[1])
    if op == "SHL" and num(s[1]):
        n = s[1][1] & 31; return u32(k(s[0]) << n) | low(n)
    if op == "SHR" and num(s[1]):
        n = s[1][1] & 31; return k(s[0]) >> n | ALL ^ low(32 - n)
    if op == "SHR":
        t = top(k(s[0])); return ALL ^ low(32 - t)
    if op == "ADD":
        a, b = k(s[0]), k(s[1]); t = min(top(a), top(b)); z = a & b; z = (z ^ z + 1) >> 1 if z & 1 else 0; return (ALL ^ low(33 - t) if t else 0) | z
    if op == "MUL":
        a, b = k(s[0]), k(s[1]); f = lambda z: 32 if z == ALL else (~z & z + 1).bit_length() - 1; return ALL ^ low(min(32, 64 - top(a) - top(b))) | low(min(32, f(a) + f(b)))
    return 0


def knowns(code, pins):
    """register -> its bits that are 0, over all that is written to it"""
    defs = collections.defaultdict(list)
    for _, l in code:
        for m in l:
            if m.d is not None:
                defs[m.d].append(m)
    k = {v: ALL for v in defs}; k.update({v: 0x3F if v.k == F else 0xFFFFFF00 if n == 29 else 0xFFFFFFE0 if n == 31 else 0 for v, n in pins.items()}); todo = True
    while todo:                                             # (from "all 0" down: loops need that)
        todo = False
        for v, l in defs.items():
            if v in pins:
                continue
            x = k[v]
            for m in l:
                x &= known_(m, lambda y: k.get(y, 0))
            if x != k[v]:
                k[v] = x; todo = True
    return k, defs


def demand(code, k, address):
    """register -> the bits that are read; address: those of an address that the memory looks at"""
    D = collections.defaultdict(int); may = lambda x: x[1] if isinstance(x, tuple) else ~k.get(x, 0) & ALL; todo = True
    def need(x, b):
        nonlocal todo
        if isinstance(x, V) and b & ~D[x]:
            D[x] |= b; todo = True
    while todo:
        todo = False
        for _, l in reversed(code):
            for m in reversed(l):
                op, s = m.op, m.s; d = D[m.d] if m.d is not None else 0; h = op.split(".")[0]
                if m.d is not None and not d and not m.effect():
                    continue
                if m.d is not None and m.d.k == F:
                    d = ALL
                up = low(d.bit_length())
                if op in ("ADD", "SUB", "MUL"):
                    need(s[0], up); need(s[1], up)
                elif op == "AND":
                    need(s[0], d & may(s[1])); need(s[1], d & may(s[0]))
                elif op == "OR" and num(s[1]):
                    need(s[0], d & ~s[1][1])
                elif op in ("OR", "XOR", "MOV", "BITS"):
                    for x in s:
                        need(x, d)
                elif op == "SHL" and num(s[1]):
                    need(s[0], d >> (s[1][1] & 31))
                elif op == "SHR" and num(s[1]):
                    need(s[0], u32(d << (s[1][1] & 31)))
                elif op in ("SHL", "SHR"):
                    need(s[0], ALL); need(s[1], 31)
                elif h == "CMOV":
                    need(s[0], 1); need(s[1], d)
                elif op in ("BNZ", "BZ"):
                    need(s[0], 1)
                elif op == "BRALL":
                    need(s[0], 0x8000)
                elif op in ("FCVTU", "FCVTS", "TEX", "EMITR", "EMITRZ"):
                    for x in s:
                        need(x, 0xFFFF)
                elif op == "SHADE":
                    need(s[0], d | 0xFFFF); need(s[1], 0x8000)
                elif op in ("MIN16", "MAX16"):
                    for x in s:
                        need(x, 0xFFFF | d)
                elif h in ("LD", "ST"):
                    need(s[0], address)
                    for x in s[1:]:
                        need(x, ALL)
                else:
                    for x in s:
                        need(x, ALL)
    return D


def step(code, new, pins, address, late):
    """one round -> did anything change? late: a mask may go because the bits are 0 already (before that it may be what makes them unread)"""
    k, defs = knowns(code, pins); D = demand(code, k, address); K = lambda x: ~x[1] & ALL if isinstance(x, tuple) else k.get(x, 0); change = False
    one = lambda x: defs[x][0] if isinstance(x, V) and x not in pins and len(defs.get(x, ())) == 1 and not defs[x][0].tied else None
    chosen = {l[j].d for _, l in code for j in range(len(l) - 1) if l[j].op in ("MOV", "MOV.F") and l[j + 1].op.split(".")[0] == "CMOV" and l[j + 1].d is l[j].d and len(defs[l[j].d]) == 2}      # (c ? a : b in one place: as good as written once)
    fixed = lambda x: not isinstance(x, V) or x in pins or one(x) is not None or x in chosen
    use = collections.Counter(x for _, l in code for m in l for x in m.reads())
    def turned(x):
        """x = not y -> y"""
        m = one(x); return m.s[0] if m and m.op == "XOR" and m.s[1] == ("i", 1) and (K(m.s[0]) == ONE or D[x] == 1) and fixed(m.s[0]) else None
    for _, l in code:
        out = []; skip = False
        for j, m in enumerate(l):
            if skip:
                skip = False; continue
            if m.op in EITHER:                              # (they read both kinds of registers)
                for i, x in enumerate(m.s):
                    q = one(x)
                    if q and q.op == "BITS" and isinstance(q.s[0], V) and fixed(q.s[0]):
                        m.s[i] = q.s[0]; change = True
            op, s, d = m.op, m.s, D[m.d] if m.d is not None and m.d.k == I else ALL
            def copy(x):
                nonlocal change
                m.op, m.s, change = "MOV" if not isinstance(x, V) or x.k == m.d.k else "BITS", [x], True
            if m.d is not None and m.d.k == I and len(s) == 2 and num(s[1]):
                n = s[1][1]; x = s[0]; q = one(x)
                if op == "AND" and not d & ~n & (~K(x) if late else ALL) or op in ("OR", "XOR") and not d & n or op in ("ADD", "SUB") and not d & ~low((n & -n).bit_length() - 1 if n else 32) or op in ("SHL", "SHR") and not n & 31:
                    copy(x)
                elif op in ("ADD", "SUB") and q and q.op == "XOR" and num(q.s[1]) and n and not n & n - 1 and op == "SUB" and q.s[1][1] == n and fixed(q.s[0]) and not ~K(q.s[0]) & ALL & ~(n - 1):
                    copy(q.s[0])                            # (a sign that is 0)
                elif op in ("ADD", "SUB") and n and not n & n - 1 and not d & ~low(n.bit_length()):
                    m.op, change = "XOR", True              # (the highest bit that is read: no carry matters)
                elif op in ("ADD", "SUB") and q and q.op == "XOR" and num(q.s[1]) and q.s[1][1] and not q.s[1][1] & q.s[1][1] - 1 and fixed(q.s[0]) and not d & ~low(q.s[1][1].bit_length()) and use[x] == 1:
                    m.op, m.s, change = "ADD", [q.s[0], ("i", u32((n if op == "ADD" else -n) + q.s[1][1]))], True      # (turned at the highest bit that is read: added there)
                elif op == "XOR" and q and q.op == "XOR" and num(q.s[1]) and fixed(q.s[0]):
                    copy(q.s[0]) if q.s[1][1] == n else m.s.__setitem__(slice(None), [q.s[0], ("i", n ^ q.s[1][1])]); change = True
                elif op == "SHR" and q and q.op == "SHL" and q.s[1] == s[1] and fixed(q.s[0]) and use[x] == 1:
                    m.op, m.s, change = "AND", [q.s[0], ("i", ALL >> (n & 31))], True
                elif op == "XOR" and n == 1 and turned(x) is not None:
                    copy(turned(x))
                elif op == "CMP.eq" and n == 0 and K(x) == ONE:
                    m.op, m.s, change = "XOR", [x, ("i", 1)], True
                elif op == "CMP.eq" and n == 0 and d == 1 and q and q.op == "AND" and num(q.s[1]) and q.s[1][1] and not q.s[1][1] & q.s[1][1] - 1 and fixed(q.s[0]):
                    v = new(I); out.append(M("SHR", v, [q.s[0], ("i", q.s[1][1].bit_length() - 1)])); m.op, m.s, change = "XOR", [v, ("i", 1)], True
                elif op == "CMP.eq" and n == 1 and K(x) == ONE:
                    copy(x)
                elif op == "SHR" and q and q.op == "SHL" and num(q.s[1]) and fixed(q.s[0]) and use[x] == 1 and not d & ~(ALL >> (n & 31)) and q.s[1][1] & 31 == n & 31 and not d & u32(low(n & 31) << 32 - (n & 31)) & ~K(q.s[0]):
                    copy(q.s[0])
                elif op == "AND" and q and q.op == "AND" and num(q.s[1]) and fixed(q.s[0]):
                    m.s, change = [q.s[0], ("i", n & q.s[1][1])], True
            elif op == "ST" and one(s[1]) and one(s[1]).op == "BITS" and fixed(one(s[1]).s[0]):
                m.op, m.s, change = "ST.F", [s[0], one(s[1]).s[0]], True
            elif op in ("AND", "OR") and m.d.k == I and all(turned(x) is not None for x in s) and all(use[x] == 1 for x in s):
                v = new(I); out.append(M("OR" if op == "AND" else "AND", v, [turned(x) for x in s])); m.op, m.s, change = "XOR", [v, ("i", 1)], True
            elif op in ("BNZ", "BZ") and turned(s[0]) is not None:
                m.op, m.s, change = "BZ" if op == "BNZ" else "BNZ", [turned(s[0])], True
            elif op in ("MOV", "MOV.F") and len(defs[m.d]) == 2 and j + 1 < len(l) and l[j + 1].op.split(".")[0] == "CMOV" and l[j + 1].d is m.d and m.d not in l[j + 1].s:
                q = l[j + 1]; c, x = q.s; y = s[0]; t = turned(c); zero = lambda v: isinstance(v, tuple) and v[0] in "if" and v[1] == 0
                if t is not None:
                    c, x, y = t, y, x; change = True; m.s = [y]; q.s = [c, x]
                if op == "MOV" and zero(y) and K(c) == ONE and not zero(x) and (isinstance(x, V) and x.k == I or num(x)):
                    a = ("MOV", [c]) if x == ("i", 1) else ("SHL", [c, ("i", x[1].bit_length() - 1)]) if num(x) and not x[1] & x[1] - 1 else ("MUL", [c, x]); m.op, m.s = a; m.tied = False; change = skip = True
            out.append(m)
        l[:] = out
    while True:                                             # what nobody reads any more
        used = {x for _, l in code for m in l for x in m.s if isinstance(x, V)} | set(pins); n = 0
        for _, l in code:
            q = [m for m in l if m.effect() or m.d in used]; n += len(l) - len(q); l[:] = q
        if not n:
            return change
        change = True


def run(code, new, pins, address=ALL):
    n = 0
    for late in (False, True):
        while step(code, new, pins, address, late) and n < 90:
            n += 1
    return n
