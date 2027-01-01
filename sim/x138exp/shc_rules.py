#!/usr/bin/env python3
"""cc.py DIR: two rules for the shader compiler (k138.py, bits.py in DIR).
1. A 16-bit minimum or maximum that cannot be negative is whole as it is: its sign is not spread again (AND, XOR, SUB less).
2. bits taken into an F register only to be compared with a positive number: compared as integers (the core's comparison looks at sign and size only)."""
import sys
d = sys.argv[1]
def sub(f, a, b):
    t = open(f, newline='').read(); e = '\r\n' if '\r\n' in t else '\n'; a, b = (x.replace('\n', e) for x in (a, b)); assert t.count(a) == 1, (f, t.count(a), a); open(f, 'w', newline='').write(t.replace(a, b))
k = d + '/k138.py'
sub(k, "pos = all(r[0] >= 0 for r in short_[id(m)]); y =", "pos = (any if op == \"MAX\" else all)(r[0] >= 0 for r in short_[id(m)]); y =")      # (a MAX that is not negative: one of the two has no upper half, so the result has none)
b = d + '/bits.py'
sub(b, "            op, s, d = m.op, m.s, D[m.d] if m.d is not None and m.d.k == I else ALL\n", '''            if m.op in ("CMPF.lt", "CMPF.le") and isinstance(m.s[0], V) and not isinstance(m.s[1], V) and m.s[1][0] == "f" and 0 < m.s[1][1] < 0x7F800000:
                q = one(m.s[0]); n = m.s[1][1] & 0xFFFFFFC0             # (a float's lower 6 bits are not there; the core compares sign and size: as integers the same)
                if q and q.op == "BITS.F" and isinstance(q.s[0], V) and q.s[0].k == I and fixed(q.s[0]) and use[m.s[0]] == 1:
                    m.op, m.s, change = "CMP.lt", [q.s[0], ("i", n if m.op == "CMPF.lt" else n + 64)], True
            op, s, d = m.op, m.s, D[m.d] if m.d is not None and m.d.k == I else ALL
''')
# (the upper half of MIN16 / MAX16 is the AND of the two: one that is 0 there makes the other's unread)
sub(b, '''                elif op in ("MIN16", "MAX16"):
                    for x in s:
                        need(x, 0xFFFF | d)
''', '''                elif op in ("MIN16", "MAX16"):
                    need(s[0], 0xFFFF | d & may(s[1])); need(s[1], 0xFFFF | d & may(s[0]))
''')
# 3. a 16-bit number with its sign spread only to be compared with a number: both 16 bits further up
sub(b, '''                elif op == "CMP.eq" and n == 0 and K(x) == ONE:
''', '''                elif op == "CMP.lt" and -32768 <= (n ^ S31) - S31 < 32768 and q and use[x] == 1 and q.op == "SUB" and q.s[1] == ("i", 0x8000) and (w := one(q.s[0])) and w.op == "XOR" and w.s[1] == ("i", 0x8000) and use[q.s[0]] == 1 and fixed(w.s[0]) and not ~K(w.s[0]) & 0xFFFF0000:
                    w = w.s[0]; z = one(w); w = z.s[0] if z and z.op == "AND" and z.s[1] == ("i", 0xFFFF) and isinstance(z.s[0], V) and fixed(z.s[0]) else w
                    v = new(I); out.append(M("SHL", v, [w, ("i", 16)])); m.s, change = [v, ("i", u32(n << 16))], True
                elif op == "CMP.eq" and n == 0 and K(x) == ONE:
''')
