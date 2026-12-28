"""score20.py CHECK..: placements by the least slack left, as mac20.sh ranks them, best first. CHECK:
what finish20.ps1 printed. Off the slack: 1.2 ns from clk_ser to clk_gpu, 0.3 ns (HALF=1) or 1 ns the
other way, as the routing does worse there."""

import os
import re
import sys

half = os.environ.get('HALF') == '1'
rows = []
for f in sys.argv[1:]:
    raw = open(f, 'rb').read()
    text = raw.decode('utf-16' if raw[:2] == b'\xff\xfe' else 'utf-8', 'replace')
    a, b, c = (
        float(re.search(p + r'->' + q + r' ends +\d+ worst (-?[\d.]+)', text)[1])
        for p, q in (('gpu', 'gpu'), ('gpu', 'ser'), ('ser', 'gpu'))
    )
    name = os.path.basename(f)[: -len('.check')]
    rows.append((min(a, b - (0.3 if half else 1), c - 1.2), name, a, b, c))
for r in sorted(rows, reverse=True):
    print(
        '%.3f %s clk_gpu %.3f ns (%.1f MHz), to clk_ser %.3f ns, from it %.3f ns'
        % (r[0], r[1], r[2], 1000 / (15.873 - r[2]), r[3], r[4])
    )
