"""late.py net.tr: the worst set-up slacks of Gowin's report by pair of clocks (launch, latch), from the path lists and the exceptions."""
import re, sys
t = open(sys.argv[1]).read(); w = {}
for b in t.split('Path Summary')[1:]:
    b = b[:1500]; g = lambda k: (re.search(k + r' *: *(\S+)', b) or [0, '?'])[1]
    if 'Hold Relationship' in b or g('Slack') == '?': continue
    w.setdefault((g('Launch Clk'), g('Latch Clk')), []).append((float(g('Slack')), g('From').split('/')[-1][-40:], '/'.join(g('To').split('/')[-2:])[-50:]))
for k, v in w.items(): print(k, len(v), sorted(set(v))[:3])
