# tm9.py FILE.tr OUT.pickle : the paths of Gowin's timing report as lists; prints the cell delays it
# uses
import sys, re, collections, pickle

P = []
cur = None
sec = None
kind = None
rep = None
for l in open(sys.argv[1], encoding='utf8', errors='replace'):
    if l.startswith('3.3.'):
        sec = l.strip()
    if l.startswith('Slack    '):
        cur = dict(slack=float(l.split(':')[1]), arr=[], req=[], sec=sec)
        P.append(cur)
        kind = None
        continue
    if l.startswith('Data Arrival Path'):
        kind = 'arr'
        continue
    if l.startswith('Data Required Path'):
        kind = 'req'
        continue
    if l.startswith('Path Statistics'):
        kind = None
    m = re.match(r'(Launch|Latch) Clk\s*:\s*(\S+):', l)
    if m and cur:
        cur[m[1]] = m[2]
    if cur and kind:
        m = re.match(
            r'\s+(-?[\d.]+)\s+(-?[\d.]+)\s+(t\w+)\s+([RF]{2})?\s*(\d+)?\s+(\S+)?\s+(\S+)\s*$', l
        )
        if m:
            cur[kind].append((float(m[1]), float(m[2]), m[3], m[4], int(m[5] or 0), m[6], m[7]))
print(
    'paths',
    len(P),
    collections.Counter((p['sec'][:26], p.get('Launch'), p.get('Latch')) for p in P),
)
pickle.dump(P, open(sys.argv[2], 'wb'))
print(P[0]['arr'][:4], P[0]['req'])
S = collections.Counter()
for p in P:
    if 'Setup' in p['sec']:
        for q in p['req']:
            if q[2] in ('tSu', 'tUnc'):
                S[
                    q[2],
                    q[1],
                    re.sub(r'.*/', '', p['arr'][-1][6]).split('[')[0],
                    p['arr'][-1][3],
                    (p['arr'][-1][5] or '')[:3],
                ] += 1
print('setup', S.most_common(30))
