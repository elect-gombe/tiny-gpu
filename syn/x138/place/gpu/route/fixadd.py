# fixadd.py NETS [ROUTE..] : adder inputs that the raw net list leaves open as B|D get D, the only
# one Gowin's adder tables read (1,414 of 1,414 in two of its files). With routes: only counts the
# pins on B, changes nothing
import sys, os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))) + '/lib')
from paths import GPU

W = 141
nm = open(GPU + '/rt/graph.bin.names').read().split()
f = sys.argv[1]
L = open(f).read().split('\n')
n = 0
wrong = set()
for i, l in enumerate(L[1:], 1):
    if '|' not in l:
        continue
    q = l.split(' ')
    for j, p in enumerate(q):
        a = p.split('|')
        if (
            len(a) == 2
            and sorted(nm[int(z) % W][0] for z in a) == ['B', 'D']
            and len({int(z) // W for z in a}) == 1
        ):
            d = [z for z in a if nm[int(z) % W][0] == 'D'][0]
            wrong.add(int([z for z in a if z != d][0]))
            q[j] = d
            n += 1
    L[i] = ' '.join(q)
if len(sys.argv) == 2:
    open(f + '.new', 'w').write('\n'.join(L))
    os.replace(f + '.new', f)
    print(f, 'adder inputs set to D', n)
for r in sys.argv[2:]:
    print(
        r,
        'open',
        n,
        'ended on B',
        sum(int(e.split('>')[1]) in wrong for l in open(r) for e in l.split()[2:]),
    )
