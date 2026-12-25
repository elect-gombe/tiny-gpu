# fsadd.py BASE NETS [ROUTE..] : quick check of the adder inputs. Gowin's adder tables stay as they
# are and read ONE fixed input per pin, so a net list for the router must name that one
# (~/oss/fs/BASE.net, made by own1.sh),
# not a choice like B|D (the raw BASE.pickle.net). Counts open choices in NETS and, per route, adder
# pins reached on the input the table does not read. Exit code 1 if a route has any (without a
# route: if the net list leaves any open)
import sys, os

base, nets, *routes = sys.argv[1:]


def rows(f):
    return [l.split() for l in open(f).read().split('\n')[1:] if l.strip()]


W = 141
nm = open('rt/graph.bin.names').read().split()


def name(w):
    return f'R{w // W // 182 + 1}C{w // W % 182 + 1}_{nm[w % W]}'


raw, fix = (
    rows(os.path.expanduser(f'~/oss/rt/{base}.pickle.net')),
    rows(os.path.expanduser(f'~/oss/fs/{base}.net')),
)
other = {}
for a, b in zip(raw, fix):
    assert a[0] == b[0]
    for x, y in zip(a[2:], b[2:]):
        # a pin that must not be used -> the right one
        if x != y:
            assert '|' not in y
            for z in x.split('|'):
                if z != y:
                    other[int(z)] = int(y)
opened = [
    x for r in rows(nets) for x in r[2:] if '|' in x and any(int(z) in other for z in x.split('|'))
]
print(
    nets, 'adder inputs with a fixed place', len(other), '| left open for the router', len(opened)
)
bad = 0 if routes else len(opened)
for f in routes:
    hit = [d for l in open(f) for e in l.split()[2:] for d in [int(e.split('>')[1])] if d in other]
    print(
        f,
        'adder inputs on the pin the table does not read',
        len(hit),
        [(name(d), 'should be', name(other[d])) for d in hit[:2]],
    )
    bad += len(hit)
sys.exit(1 if bad else 0)
