"""The worst slack of every pair of clocks and kind of check in Gowin's timing report. Usage: slacks.py DIR"""
import re, sys
t = open(sys.argv[1] + '/prj/impl/pnr/prj.tr').read()
t = t[t.index('3.3.1 Setup Analysis Report', t.index('3. Timing Details')):]
w = {}
for sec in re.split(r'\n(?=Report Command:)', t):
    m = re.match(r'Report Command:report_timing -(\w+)', sec)
    if not m: continue
    for p in re.split(r'\n\s*Path\d+\s*\n', sec)[1:]:
        g = lambda k: (re.search(k + r'\s*: (\S+)', p) or [0, '?'])[1]
        k = (m[1], g('Launch Clk'), g('Latch Clk')); s = float(g('Slack'))
        if k not in w or s < w[k][0]: w[k] = (s, g('From  '), g('To  '))
for k, v in sorted(w.items()): print('%8.3f %-9s %-13s -> %-13s %s -> %s' % (v[0], *k, v[1][-60:], v[2][-60:]))
