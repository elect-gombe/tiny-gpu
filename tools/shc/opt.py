"""What clang does not know about this core: rewrites of a function's IR before instructions are picked (shc.py). Integers only: nothing here changes how a float is rounded.
SHC_OPT: which of them (default all; 0: none), for comparisons and tests.

  slots   an address of the shared memory (region 2) counts modulo its 8192 words (dmem_sd.sv reads A[12:0] and the region): a mask that only cuts more off is not needed
  factor  a mask made of a sign (0 or -1), used to keep or drop values: the sign as a factor 0 or 1 needs no negation, and `mask & 1` is the factor itself
  sums    x + .. - c - (y + .. - c): the numbers cancel, if the other sum is worked out without its number first
  signs   two signs side by side in a word: from their 0 / 1 where those are there already, else with one number less
  count   a loop with a known number of turns ends at another value's last number: no counter beside it
  scale   a counter that is only read times 2^n is kept times 2^n"""
import os

from irread import Ins

ALL = ("slots", "factor", "sums", "signs", "count", "scale")
ACCESS = ("__tg_ld", "__tg_ldf", "__tg_st", "__tg_stf")
SLOTS = 13                                 # the shared memory's address bits: 256 slots of 32 words (128 are there, and one bit more to tell a slot from the one before it)
u16 = lambda x: x & 0xFFFF
s16 = lambda x: (x & 0x7FFF) - (x & 0x8000)
low = lambda x: x & -x


class Opt:
    def __init__(self, blocks, which):
        self.blocks, self.n, self.which = blocks, 0, which
        self.index()

    def index(self):
        self.ir = {i.name: i for b in self.blocks for i in b.ins if i.name}
        self.users = {}
        for b in self.blocks:
            for i in b.ins:
                for a in i.a:
                    if isinstance(a, str):
                        self.users.setdefault(a, []).append(i)

    def d(self, a, *ops):
        """the instruction that makes the value a, if it is one of ops"""
        i = self.ir.get(a) if isinstance(a, str) else None
        return i if i is not None and (not ops or i.op in ops) else None

    def num(self, i, k=1):
        return i is not None and isinstance(i.a[k], int)

    def new(self, before, op, a, x=None, ty="i16"):
        """a new instruction right before another one -> its name"""
        self.n += 1; i = Ins(op, ty, a, x, f"shc.{self.n}"); i.blk, i.line = before.blk, before.line
        l = before.blk.ins; l.insert(next(k for k, j in enumerate(l) if j is before), i)
        self.ir[i.name] = i
        for v in a:
            if isinstance(v, str):
                self.users.setdefault(v, []).append(i)
        return i.name

    def put(self, i, op, a, x=None):
        """instruction i becomes another one with the same value"""
        i.op, i.a, i.x = op, a, x; self.index()

    def dead(self):
        while True:
            self.index(); n = 0
            for b in self.blocks:
                k = [i for i in b.ins if not i.name or i.name in self.users or i.op == "call" and i.x in ("__tg_st", "__tg_stf", "__tg_emit")]
                n += len(b.ins) - len(k); b.ins[:] = k
            if not n:
                return

    def run(self):
        for n in ALL:
            if n in self.which:
                getattr(self, n)(); self.dead()
        return self.blocks

    # ---- what is known of values
    def zeros(self, a):
        """how many low bits of a value are 0 for sure"""
        if isinstance(a, int):
            return 16 if not u16(a) else low(u16(a)).bit_length() - 1
        i = self.d(a)
        if i is None:
            return 0
        if i.op == "shl" and self.num(i):
            return min(16, self.zeros(i.a[0]) + i.a[1])
        if i.op == "mul":
            return min(16, self.zeros(i.a[0]) + self.zeros(i.a[1]))
        if i.op == "and":
            return max(self.zeros(i.a[0]), self.zeros(i.a[1]))
        if i.op in ("add", "sub", "or"):
            return min(self.zeros(i.a[0]), self.zeros(i.a[1]))
        return 0

    def base(self, a):
        """an address -> (value, number)"""
        c = 0
        while True:
            i = self.d(a, "add", "or")
            if not self.num(i) or i.op == "or" and u16(i.a[1]) >> self.zeros(i.a[0]):
                return a, c
            c += i.a[1]; a = i.a[0]

    # ---- slots
    def slots(self):
        for b in self.blocks:
            for i in list(b.ins):
                if i.op == "call" and i.x in ACCESS and i.a[0] == 2:
                    v, c = self.base(i.a[1]); m = self.d(v, "and"); full = (1 << SLOTS) - 1
                    if self.num(m) and (u16(m.a[1]) | (1 << self.zeros(m.a[0])) - 1) & full == full:
                        i.a[1] = self.new(i, "add", [m.a[0], u16(c)]) if u16(c) else m.a[0]
        self.index()

    # ---- factor
    def bit(self, a):
        """a mask 0 or -1 made of a value's sign -> how its factor 0 or 1 is made: (value, turned round?), or None"""
        i = self.d(a, "ashr", "add", "sub")
        if i is None:
            return None
        if i.op == "ashr":
            return (i.a[0], False) if i.a[1] == 15 else None
        j = self.d(i.a[1] if i.op == "sub" else i.a[0], "lshr")
        if j is None or j.a[1] != 15 or not (i.op == "sub" and i.a[0] == 0 or i.op == "add" and self.num(i) and u16(i.a[1]) == 0xFFFF):
            return None
        return j.a[0], i.op == "add"

    def factor(self):
        masks = {}                                          # masks and what is made of them by and / or
        for b in self.blocks:
            for i in b.ins:
                if i.name and (self.bit(i.name) or i.op in ("or", "and") and all(x in masks for x in i.a)):
                    masks[i.name] = i
        while True:                                         # every use: value & mask, or another mask
            out = [m for m in masks if not all(u.name in masks and (u.op in ("or", "and")) or u.op == "and" and u.a.count(m) == 1 for u in self.users.get(m, []))
                   or not self.bit(m) and not all(x in masks for x in masks[m].a)]
            if not out:
                break
            for m in out:
                del masks[m]
        uses = [u for m in masks for u in self.users.get(m, []) if u.name not in masks]
        f, have = {}, {}
        for m, i in list(masks.items()):
            s = self.bit(m)
            if s:
                h = have.get((s[0], id(i.blk))) or next((j.name for j in i.blk.ins if j.op == "lshr" and j.a == [s[0], 15] and i.blk.ins.index(j) < i.blk.ins.index(i)), None) or self.new(i, "lshr", [s[0], 15])
                have[s[0], id(i.blk)] = h
                f[m] = self.new(i, "sub", [1, h]) if s[1] else h
            else:
                f[m] = self.new(i, i.op, [f[x] for x in i.a])
        for u in uses:
            m = next(x for x in u.a if x in masks); y = u.a[1 - u.a.index(m)]
            if y == 1:                                      # mask & 1
                for w in self.users.get(u.name, []):
                    w.a = [f[m] if x == u.name else x for x in w.a]
            else:
                u.op, u.a = "mul", [f[m], y] if isinstance(y, int) else [y, f[m]]
        self.index()

    # ---- sums
    def terms(self, a, top=True):
        """a sum -> ([(sign, value)], number); a value something else reads too stays whole"""
        i = self.d(a, "add", "sub")
        if isinstance(a, int):
            return [], a
        if i is None or not top and len(self.users.get(a, [])) != 1:
            return [(1, a)], 0
        (t, c), (t2, c2) = self.terms(i.a[0], False), self.terms(i.a[1], False); s = -1 if i.op == "sub" else 1
        return t + [(s * k, v) for k, v in t2], c + s * c2

    def sums(self):
        inner = lambda i: len(self.users.get(i.name, [])) == 1 and self.users[i.name][0].op in ("add", "sub")
        for b in self.blocks:
            roots = [i for i in b.ins if i.op in ("add", "sub") and i.ty == "i16" and not inner(i)]
            form = {i.name: self.terms(i.name) for i in roots}; bare = {}
            for i in b.ins[:]:
                if i.name not in form or self.ir.get(i.name) is not i:
                    continue
                t, c = form[i.name]
                k = next((k for k, (s, v) in enumerate(t) if v in form and v != i.name and u16(c) and u16(form[v][1]) and u16(c + s * form[v][1]) == 0 and len(form[v][0]) > 1
                          and all(s2 == 1 for s2, _ in form[v][0])), None)
                if k is None or len(t) < 2 or all(s == -1 for s, _ in t):
                    continue
                v = t[k][1]
                if v not in bare:                           # the other sum: its number comes last
                    j = self.ir[v]; x = form[v][0]; n = x[0][1]
                    for _, y in x[1:]:
                        n = self.new(j, "add", [n, y])
                    bare[v] = n; j.op, j.a = "add", [n, u16(form[v][1])]
                t = [*t[:k], (t[k][0], bare[v]), *t[k + 1:]]; t.sort(key=lambda x: -x[0]); n = t[0][1]
                for s, y in t[1:-1]:
                    n = self.new(i, "add" if s > 0 else "sub", [n, y])
                i.op, i.a = "add" if t[-1][0] > 0 else "sub", [n, t[-1][1]]
        self.index()

    # ---- signs
    def sign_at(self, a):
        """a term that holds a value's sign as one bit -> (value, place) or None"""
        i = self.d(a, "and")
        if not self.num(i) or u16(i.a[1]) not in [1 << k for k in range(16)]:
            return None
        p = u16(i.a[1]).bit_length() - 1; j = self.d(i.a[0], "lshr")
        if p == 15:
            return i.a[0], 15
        return (j.a[0], p) if self.num(j) and p == 15 - j.a[1] else None

    def signs(self):
        for b in self.blocks:
            for i in b.ins[:]:
                if i.op not in ("or", "add") or i.ty != "i16":
                    continue
                s = [self.sign_at(a) for a in i.a]
                if None in s or any(len(self.users[a]) != 1 for a in i.a) or abs(s[0][1] - s[1][1]) != 1:
                    continue
                s.sort(key=lambda x: -x[1]); at = b.ins.index(i)
                f = [next((j.name for j in b.ins[:at] if j.op == "lshr" and j.a == [v, 15]), None) for v, _ in s]
                if None in f:                               # (x & 0x8000 for both, then the shift)
                    j = self.ir[next(a for a in i.a if self.sign_at(a)[1] == s[1][1])]
                    if s[0][1] == 15:
                        self.put(j, "lshr", [self.new(j, "and", [s[1][0], 0x8000]), 15 - s[1][1]])
                else:
                    self.put(i, "shl", [self.new(i, "add", [self.new(i, "shl", [f[0], 1]), f[1]]), s[1][1]])

    # ---- loops of one block
    def loops(self):
        for k, b in enumerate(self.blocks):
            t = b.ins[-1]
            if t.op != "br" or b.name not in t.x or not t.a:
                continue
            pred = [p for p in self.blocks if p is not b and p.ins[-1].op == "br" and b.name in p.ins[-1].x]
            if len(pred) == 1:
                yield b, pred[0]

    def steps(self, b, pre):
        """values with a fixed step a turn: [(phi, first, step, the next one's instruction)]"""
        for p in b.ins:
            if p.op != "phi" or p.ty != "i16" or len(p.a) != 2:
                continue
            a = dict(zip(p.x, p.a)); n = self.d(a[b.name], "add")
            if n is not None and n.blk is b and p.name in n.a:
                s = n.a[1 - n.a.index(p.name)]; j = self.d(s)
                if s != p.name and (j is None or j.blk is not b):
                    yield p, a[pre.name], s, n

    def end(self, b):
        """the loop's condition: (comparison, value, what it is compared with), with the __tg_same calls between -> or None"""
        c = self.d(b.ins[-1].a[0], "icmp")
        if c is None or c.x not in ("eq", "ne") or len(self.users[c.name]) != 1:
            return None
        v = [self.d(a, "call") for a in c.a]; same = [x is not None and x.x == "__tg_same" for x in v]
        return c, *(x.a[0] if s else a for x, s, a in zip(v, same, c.a))

    def count(self):
        for b, pre in self.loops():
            e = self.end(b)
            if e is None or not isinstance(e[2], int):
                continue
            all_ = list(self.steps(b, pre)); me = next((x for x in all_ if x[3].name == e[1]), None)
            if me is None or not isinstance(me[1], int) or not isinstance(me[2], int) or any(u is not me[3] for u in self.users[me[0].name]) or any(u is not me[0] and u is not e[0] for u in self.users[e[1]]):
                continue
            x, n = u16(me[1] + me[2]), 1; stop = lambda x: (x == u16(e[2])) == (b.ins[-1].x[0 if e[0].x == "eq" else 1] != b.name)
            while not stop(x) and n < 0x10000:
                x, n = u16(x + me[2]), n + 1
            for p, first, s, nx in all_:                    # another one that is nowhere the same before the last turn
                if p is me[0] or not isinstance(s, int) or not u16(s) or n > 0x10000 // low(u16(s)) or (e[0].x == "eq") == (b.ins[-1].x[0] == b.name):
                    continue
                last = self.new(pre.ins[-1], "add", [first, u16(n * s)]) if isinstance(first, str) else u16(first + n * s)
                e[0].a = [self.new(e[0], "call", [x], "__tg_same") for x in (nx.name, last)]; self.index()
                b.ins.remove(me[0]); b.ins.remove(me[3])
                break

    def scale(self):
        for b, pre in self.loops():
            e = self.end(b)
            for p, first, s, nx in list(self.steps(b, pre)):
                us = [u for u in self.users[p.name] if u is not nx]
                if not us or any(u.op != "shl" or not self.num(u) or u.a[0] != p.name for u in us):
                    continue
                n = min(u.a[1] for u in us); same = [u for u in self.users[nx.name] if u is not p]
                if not 0 < n < 16 or e is None or e[1] != nx.name or any(u is not e[0] and not (u.op == "call" and u.x == "__tg_same" and self.users[u.name] == [e[0]]) for u in same):
                    continue
                j = self.d(e[2])
                if j is not None and j.blk is b:
                    continue
                # 2^n x = 2^n end sooner than x = end? Not in a loop that walks through the shared memory: a run of a kernel has at most 8191 slots of 32 words (dmem_sd.sv), so
                # with 2^m words a step of x they are less than 2^(18 - m) apart
                walk = [u.a[1] for u in us if u.a[1] >= 5 and any(w.op == "call" and w.x in ("__tg_ld", "__tg_ldf") and w.a[0] == 2 and self.base(w.a[1])[0] == u.name for w in self.reads(u.name))]
                if not walk or 18 - max(walk) + n > 16:
                    continue
                at = pre.ins[-1]; shl = lambda v: u16(v << n) if isinstance(v, int) else self.new(at, "shl", [v, n])
                p.a = [shl(a) if a == first else a for a in p.a]
                nx.a = [p.name if a == p.name else shl(a) for a in nx.a]; last = shl(e[2])
                e[0].a = [self.new(e[0], "call", [x], "__tg_same") for x in (nx.name, last)]
                for u in us:
                    if u.a[1] == n:
                        for w in [w for q in self.blocks for w in q.ins if u.name in w.a]:
                            w.a = [p.name if a == u.name else a for a in w.a]
                    else:
                        u.a = [p.name, u.a[1] - n]
                self.index(); break

    def reads(self, a):
        """everything that reads a value, through sums with numbers too"""
        for u in self.users.get(a, []):
            yield u
            if u.op in ("add", "or") and self.num(u):
                yield from self.reads(u.name)


def run(blocks):
    w = os.environ.get("SHC_OPT", "1")
    return blocks if w == "0" else Opt(blocks, ALL if w == "1" else w.split(",")).run()
