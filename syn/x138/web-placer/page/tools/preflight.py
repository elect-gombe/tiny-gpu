"""preflight.py NEW.vg WORKING.vg [NEW.cst WORKING.cst]: before a long Gowin run. The chip's hard blocks (CPU, PLLs, pins, serializers) of a new netlist against those of
one that runs on the board: inputs tied to 0 or 1 in one and driven in the other, different settings, missing blocks, pins. The encrypted controller is skipped, not opened."""
import re, sys
KINDS = ('AE350_SOC', 'PLL', 'PLLA', 'IBUF', 'OBUF', 'IOBUF', 'TBUF', 'ELVDS_OBUF', 'TLVDS_OBUF', 'OSER10', 'OSER8', 'pROM', 'CLKDIV', 'DHCE', 'DHCEN', 'DCS')
def blocks(f):
    s = open(f, errors='replace', newline='').read().replace('\r\n', '\n'); s = re.sub(r'(?s)`pragma protect begin_protected.*?`pragma protect end_protected', '', s); out = {}
    for m in re.finditer(r'(?ms)^module (\\\S+ |\w+).*?^endmodule', s):
        t = m[0]; mod = m[1].strip()
        if mod.startswith('ddr3') or 'gw3' in mod: continue
        for q in re.finditer(r'(?ms)^  (\w+) (\\\S+|\w+)\s*\((.*?)\)\s*;', t):
            if q[1] not in KINDS: continue
            ps = {}
            for p, v in re.findall(r'(?ms)\.(\w+)\((.*?)\)\s*(?:,|$)', q[3]):
                v = re.sub(r'\s', '', v); b = set(re.split('[,{}]', v)) - {''}
                ps[p] = 'open' if not b else 'fixed ' + '/'.join(sorted(b)) if b <= {'VCC', 'GND'} else 'driven'
            out[mod + ' ' + q[2]] = (q[1], ps, dict(re.findall(r'defparam %s\.(\w+)\s*=\s*([^;]+);' % re.escape(q[2]).rstrip(), t)))
    return out
a, b = blocks(sys.argv[1]), blocks(sys.argv[2]); bad = 0
print(len(a), 'hard blocks in the new one,', len(b), 'in the working one')
for n in sorted(set(a) | set(b)):
    if n not in a or n not in b: print('only in', 'the working one:' if n in b else 'the new one:', n); bad += n in b; continue
    for k, what in ((1, 'port'), (2, 'setting')):
        for p in sorted(set(a[n][k]) | set(b[n][k])):
            x, y = a[n][k].get(p, '-'), b[n][k].get(p, '-')
            if x != y and not p.startswith('INIT'): print('%s %s: %s  new %s  working %s' % (what, n, p, x, y)); bad += 1
        if k == 2 and a[n][0] == 'pROM': print('start program', n, 'equal' if a[n][2] == b[n][2] else 'different', '(%d rows)' % sum(p.startswith('INIT_RAM') for p in a[n][2]))
if len(sys.argv) > 4:
    c = [set(l.strip() for l in open(f, errors='replace') if l.startswith('IO_')) for f in sys.argv[3:5]]
    for l in sorted(c[0] ^ c[1]): print('pin only in', 'the new one:' if l in c[0] else 'the working one:', l); bad += 1
print('differences to look at:', bad)
