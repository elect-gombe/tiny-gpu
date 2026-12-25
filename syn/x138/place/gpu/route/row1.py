# row1.py BLOCKFILE.. : all wires of row 1 are added to the wires our router leaves alone (Gowin's
# files never show their switches). node = ((row-1)*182 + col-1)*141 + wire
import sys

for f in sys.argv[1:]:
    a = set(map(int, open(f).read().split()))
    b = a | set(range(182 * 141))
    open(f, 'w').write('\n'.join(map(str, sorted(b))) + '\n')
    print(f, 'wires left alone', len(a), '->', len(b))
