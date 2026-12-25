# dbcmp.py A.db B.db NAMES : cells that lie elsewhere in two placement tables
import sys, struct, collections

A, B = (open(f, 'rb').read() for f in sys.argv[1:3])
nm = open(sys.argv[3]).read().split('\n')


def g(b, i):
    return struct.unpack_from('<HHHH', b, 24 + 20 * i)


n = struct.unpack_from('<I', A, 0)[0], struct.unpack_from('<I', B, 0)[0]
c = collections.Counter()
ex = []
for i in range(min(n)):
    a, b = g(A, i), g(B, i)
    c['same type' if a[0] == b[0] else 'other type'] += 1
    if a[1:3] != b[1:3]:
        c['other tile', a[0]] += 1
        ex.append((i, a, b, nm[i][-50:] if i < len(nm) else ''))
    elif a[3] != b[3]:
        c['other slot only', a[0]] += 1
        ex.append((i, a, b, nm[i][-50:] if i < len(nm) else ''))
print('cells', n, dict(c))
print(*ex[:12], sep='\n')
