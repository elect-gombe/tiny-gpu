# trsum.py DIR.. : one block per Gowin run: frequencies, violated endpoints, worst path of every
# kind of check
import sys, re, collections

for d in sys.argv[1:]:
    try:
        t = open(f'gw/{d}/prj/impl/pnr/net.tr', encoding='utf8', errors='replace').read()
    except OSError:
        print(d, 'no report')
        continue
    print(
        '==',
        d,
        '|',
        ' '.join(re.findall(r'<(Numbers of (?:Setup|Hold) Violated Endpoints>:\d+)', t)),
        '|',
        re.findall(r'clk_(?:gpu|rf)\s+\d+\.000\(MHz\)\s+[\d.]+\(MHz\)', t),
    )
    W = collections.defaultdict(list)
    sec = ''
    for l in t.split('\n'):
        if re.match(r'3\.[37]\.\d', l) and 'Analysis Report' in l:
            sec = l.split(' ', 1)[1].split(' Analysis')[0]
            continue
        if l.startswith('Slack    '):
            s = float(l.split(':')[1])
            fr = to = la = lt = ''
        m = re.match(r'(From|To|Launch Clk|Latch Clk)\s*:\s*(.*)', l)
        if m:
            if m[1] == 'From':
                fr = m[2]
            elif m[1] == 'To':
                to = m[2]
            elif m[1] == 'Launch Clk':
                la = m[2].split(':')[0]
            else:
                W[sec, la, m[2].split(':')[0]].append((s, fr, to))
    for k, v in W.items():
        v.sort()
        print(
            '  %-8s %s->%s: paths listed %d, below zero %d, worst %.3f | %s -> %s'
            % (
                k
                + (len(v), sum(q[0] < 0 for q in v))
                + v[0][:1]
                + tuple(q.split('.', 2)[-1][-70:] for q in v[0][1:])
            )
        )
    m = re.search(r'3\.2 Minimum Pulse Width Table(.*?)3\.3', t, re.S)
    if m:
        r = [x for x in re.findall(r'^\s+\d+\s+(-?[\d.]+)\s+(.*)$', m[1], re.M)]
        print('  pulse width smallest', r[0][0] if r else '-', r[0][1][:120] if r else '')
