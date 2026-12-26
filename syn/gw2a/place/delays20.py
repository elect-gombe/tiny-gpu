"""delays20.py OUT REPORT.tr..: the wire delay by distance (111 x 184 floats: rows, columns) from
routed placements, out of Gowin's timing reports. TAU: the quantile to fit, 0.5 = the middle; more
counts on detours. Needs numpy (looked for in ~/oss/py too)."""

import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'lib'))
sys.path.append(os.path.expanduser('~/oss/py'))
import numpy as np  # noqa: E402
from graph20 import bram_columns  # noqa: E402
from report20 import read_report  # noqa: E402

KNOTS = [0, 1, 2, 4, 8, 16]
TAU = float(os.environ.get('TAU', '.5'))


def place(s):
    m = re.match(r'R(\d+)C(\d+)(?:\[|$)', s)
    if m:
        return int(m[1]), int(m[2])
    m = re.match(r'BSRAM_R(\d+)\[(\d+)\]', s)
    return (int(m[1]), bram_columns(int(m[1]))[int(m[2])]) if m else None


def terms(ay, ax):
    slopes = [np.maximum(v - k, 0) for v in (ay, ax) for k in KNOTS]
    return np.stack([np.ones_like(ay)] + slopes + [(ay > 0) * (ax > 0) * 1.0], 1)


rows = []
for f in sys.argv[2:]:
    unique = {(w[0], w[1], w[3]): w for w in read_report(f).wires}
    for a, pa, _, b, pb, d in unique.values():
        p, q = place(pa), place(pb)
        if not p or not q:
            continue  # a multiplier: its pins are far apart
        dy, dx = abs(p[0] - q[0]), abs(p[1] - q[1])
        block = pa[0] == 'B' or pb[0] == 'B'
        carry = b.rsplit('/', 1)[1] == 'CIN' or a.rsplit('/', 1)[1] in ('COUT', 'O')
        if block or not carry and dy + dx:
            rows.append((dy, dx, d))
ay, ax, d = (np.array(z, float) for z in zip(*rows))
X = terms(ay, ax)
w = np.ones(len(d))
scale = 1 / (0.2 + 0.03 * (ay + ax))
for _ in range(80):
    Y = X * (w * scale)[:, None]
    th = np.linalg.solve(X.T @ Y + 1e-2 * np.eye(X.shape[1]), Y.T @ d)
    r = d - X @ th
    w = np.where(r > 0, TAU, 1 - TAU) / np.maximum(abs(r), 0.01)
Y, Z = np.mgrid[0:111, 0:184].astype(float)
T = terms(np.minimum(Y, 56).ravel(), np.minimum(Z, 56).ravel()) @ th
T = np.maximum(T.reshape(111, 184), 0.15)
T[0, 0] = 0.004
T = np.maximum.accumulate(np.maximum.accumulate(T, 0), 1)
T.astype('f').tofile(sys.argv[1])
print('connections', len(d), 'off by, mean %.3f median |%.3f|' % (r.mean(), np.median(abs(r))))
for y in (0, 1, 2, 4, 8, 16, 32, 48):
    print('rows %2d:' % y, *('%.2f' % T[y, x] for x in (0, 1, 2, 3, 4, 6, 8, 12, 16, 24, 32, 48)))