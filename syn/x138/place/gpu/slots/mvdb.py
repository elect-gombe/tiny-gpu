# mvdb.py BASE.db MOVED OUT.db : the placement table with the moved cells at their new places; rules
# checked again from scratch by slotrule.py
import sys, struct

b = bytearray(open(sys.argv[1], 'rb').read())
n = struct.unpack_from('<I', b, 0)[0]
k = 0
for l in open(sys.argv[2]):
    i, y, x, s = map(int, l.split())
    o = 24 + 20 * i
    t, y0, x0, s0 = struct.unpack_from('<HHHH', b, o)
    k += (y, x, s) != (y0, x0, s0)
    struct.pack_into('<HHHH', b, o, t, y, x, s)
open(sys.argv[3], 'wb').write(b)
print('cells in the table', n, 'length fits', len(b) >= 24 + 20 * n, 'moved', k)
