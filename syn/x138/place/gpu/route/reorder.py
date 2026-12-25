# reorder.py MOVER.net ROUTE NEW.net OUT.route : the routing of the mover's net list in the order of
# the
# net list worked out again; says first how far the two lists differ
import sys

old, route, new, out = sys.argv[1:5]


def nets(f):
    return {
        int(l.split()[0]): set(l.split()[2:]) for l in open(f).read().split('\n')[1:] if l.strip()
    }


a, b = nets(old), nets(new)
differ = sum(a.get(k) != b.get(k) for k in set(a) | set(b))
print('nets of the mover', len(a), 'worked out again', len(b), 'different', differ)

lines = {int(l.split()[0]): l for l in open(route)}
with open(out, 'w') as f:
    for k in b:
        f.write(lines[k])
