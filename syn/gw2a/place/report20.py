"""report20.py RUNDIR..: what Gowin made of a placement: cells it refused, violated end points, the
clocks, the worst path of every pair of clocks and the pulse width. RUNDIR holds run.log and prj/."""

import collections
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'lib'))
from report20 import read_report  # noqa: E402

for run in sys.argv[1:]:
    log = open(run + '/run.log', errors='replace').read()
    print('==', run, log.count("can't be placed"), 'cells refused')
    report = run + '/prj/impl/pnr/net.tr'
    if not os.path.exists(report):
        print('   not routed:', *log.strip().split('\n')[-1:])
        continue
    r = read_report(report)
    for k, n in re.findall(r'<Numbers of (Setup|Hold) Violated Endpoints>:(\d+)', r.text):
        print('   violated,', k.lower() + ':', n)
    for c, f in re.findall(r'(clk_\w+)\s+[\d.]+\(MHz\)\s+([\d.]+)\(MHz\)', r.text):
        print('   %-8s %8s MHz' % (c, f))
    worst = collections.defaultdict(list)
    for p in r.paths:
        worst[p[:3]].append(p[3:])
    for (s, a, b), v in sorted(worst.items()):
        v.sort()
        print(
            '   %-8s %-11s -> %-11s worst %7.3f, below zero %d of the %d listed'
            % (s, a, b, v[0][0], sum(q[0] < 0 for q in v), len(v))
        )
    i = r.text.find('3.2 Minimum Pulse', 9000)
    m = re.search(r'^\s*1\s+(-?[\d.]+)\s+([\d.]+)\s+([\d.]+)', r.text[i:], re.M) if i > 0 else None
    print('   pulse width:', 'slack %s, %s of %s ns needed' % m.groups() if m else 'not in it')