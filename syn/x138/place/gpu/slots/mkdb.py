# mkdb.py PLACEMENT.cst.pl SLOTS BASE.pos OUT.db : our placement as a table in the form of Gowin's
# net.db (what the tools here read)
import sys, struct

P = [tuple(map(int, l.split())) for l in open(sys.argv[1])]
S = {int(q[0]): tuple(map(int, q[1:])) for q in (l.split() for l in open(sys.argv[2]))}
B = [tuple(map(int, l.split())) for l in open(sys.argv[3])]
assert len(P) == len(B)
o = bytearray(struct.pack('<I', len(B)) + b'\0' * 20)
seen = {}
for i, ((k, y, x), (t, by, bx, bs)) in enumerate(zip(P, B)):
    q = S[i] if i in S else (by, bx, bs) if k == 8 else (y, x, bs)
    assert i in S or k in (4, 5, 6, 8, 9), (i, k)
    if k in (4, 5, 6):
        assert seen.setdefault((q[0], q[1]), i) == i, ('two blocks at', q)
    o += struct.pack('<HHHHIII', t, *q, 0, 0, 0)
open(sys.argv[4], 'wb').write(o)
