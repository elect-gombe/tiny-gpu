"""Groups the setup paths of Gowin's timing report (prj.tr) by start and end register. Usage: paths.py DIR [N]"""
import collections, re, sys
t = open(sys.argv[1] + '/prj/impl/pnr/prj.tr').read()
t = t[t.rindex('3.3.1 Setup Analysis Report'):]
t = t[:t.index('3.3.2 Hold Analysis Report')]
sh = lambda s: re.sub(r'sys\.|gpu_instance\.|cores\[0\]\.|wide\.core_instance\.|raster_instance\.', '', re.sub(r'(_(DFF|MUX2|LUT|ALU)\w*|\[\d+\]|_\d+)$', '', re.sub(r'_(DFF|LUT|ALU|MUX2)[A-Z0-9_]*.*$', '', s)))
g = collections.OrderedDict()
for p in re.split(r'\n\s*Path\d+\s*\n', t)[1:]:
    f = lambda k: re.search(k + r'\s*: (\S+)', p)[1]
    a = p[p.index('Data Arrival Path'):p.index('Data Required Path')]
    mult = [float(m[1]) for m in re.finditer(r'^\s*[\d.]+\s+([\d.]+)\s+tINS.*DSP_', a, re.M)]
    rt = re.search(r'Arrival Data Path Delay.*?route: ([\d.]+) ([\d.]+)%', p, re.S)
    k = (sh(f('From')), sh(f('To')), bool(mult))
    s = float(f('Slack'))
    e = g.setdefault(k, [s, 0, rt[2], mult, re.search(r'Logic Level: (\d+)', p)[1]])
    e[1] += 1
n = int(sys.argv[2]) if len(sys.argv) > 2 else 40
print('groups', len(g), 'paths', sum(e[1] for e in g.values()))
for k, e in list(g.items())[:n]:
    print('%7.3f x%-3d level %-2s route %4.0f%% %s -> %s %s' % (e[0], e[1], e[4], float(e[2]), k[0], k[1], 'MULT %s' % e[3] if e[3] else ''))
