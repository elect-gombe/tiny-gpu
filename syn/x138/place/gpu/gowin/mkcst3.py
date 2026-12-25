# mkcst3.py NAME DIR.. (Ubuntu-24.04): constraint file for Gowin from w3d/NAME.cst: without the
# cells Gowin makes itself (upper halves of 32-bit RAMs, inverters)
import sys, os, re, collections, shutil

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))) + '/lib')
from netlist import instances

mods = instances('gw/f4/net.vg')
inv = set()


def w2(m, path):
    for ty, n in mods[m]:
        if ty in mods:
            w2(ty, path + '/' + n)
        elif ty == 'INV':
            inv.add((path + '/' + n).replace('\\', '').strip('/'))


w2('top_x138', '')
drop = collections.Counter()
out = []
sl = []
for l in open(f'w3d/{sys.argv[1]}.cst'):
    m = re.match(r'INS_LOC "([^"]+)"', l)
    if m and 'gowin_add_SDPB' in m[1]:
        drop['split RAM'] += 1
        continue
    if m and m[1] in inv:
        drop['inverter'] += 1
        continue
    out.append(l)
for l in open(f'w3d/{sys.argv[1]}.cst.slots'):
    if 'gowin_add_SDPB' in l or any(z.strip('"') in inv for z in l.split()):
        drop['slots'] += 1
        continue
    sl.append(l)
for d in sys.argv[2:]:
    os.makedirs(d, exist_ok=True)
    open(d + '/x.cst', 'w').writelines(out)
    open(d + '/x.cst.slots', 'w').writelines(sl)
    for n in ('net.vg', 'x138.sdc'):
        shutil.copy('gw/f4/' + n, d)
print('inverters in the netlist', len(inv), 'left out', dict(drop), 'lines', len(out))
