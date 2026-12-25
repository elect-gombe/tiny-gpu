# fsnets.py MOVER.net AGAIN.net ROUTE : the net list of the router's mover against the one worked
# out
# again from the placement, and whether the route goes in the order of the first
import sys


def nets(f):
    return [l.split() for l in open(f).read().split('\n')[1:] if l.strip()]


def covers(x, y):
    """every sink of x is one of y, with the same choices or fewer"""
    return len(x) == len(y) and all(
        any(set(p.split('|')) <= set(q.split('|')) for q in y) for p in x
    )


order = [int(f[0]) for f in nets(sys.argv[1])]
a, b = [{int(f[0]): f[2:] for f in nets(p)} for p in sys.argv[1:3]]
bad = [k for k in set(a) | set(b) if k not in a or k not in b or not covers(a[k], b[k])]
print(
    *('nets of the mover', len(a), 'worked out again from the placement', len(b)),
    *('that do not fit', len(bad), [(k, a.get(k), b.get(k)) for k in bad[:2]]),
)
r = [int(l.split()[0]) for l in open(sys.argv[3])]
print('route: nets', len(r), 'in the order of the net list', r == order)
