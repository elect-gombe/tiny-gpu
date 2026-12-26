"""Reads Gowin's timing report (net.tr); used by report20.py and delays20.py."""

import re
from types import SimpleNamespace

SECTION = {'1': 'setup', '2': 'hold', '3': 'recovery', '4': 'removal'}


def read_report(path):
    """paths: (section, launch clock, latch clock, slack, from, to)
    wires: (from pin, its place, fan-out, to pin, its place, delay) of the set-up paths"""
    text = open(path, encoding='utf8', errors='replace').read()
    paths, wires = [], []
    section, now, prev, arriving = '', None, None, False
    for l in text.split('\n'):
        m = re.match(r'\s*3\.3\.(\d)', l)
        if m:
            section = SECTION.get(m[1], '')
            continue
        if re.match(r'\s*3\.[45]\b', l):
            section = ''
        if l.startswith('Slack   '):
            now, prev, arriving = {'slack': float(l.split(':')[1])}, None, True
            continue
        m = re.match(r'(From|To|Launch Clk|Latch Clk)\s*:\s*(.*)', l)
        if m and now is not None:
            now[m[1]] = m[2].strip()
            if m[1] == 'Latch Clk':
                clocks = (now['Launch Clk'], now['Latch Clk'])
                paths.append((section,) + clocks + (now['slack'], now['From'], now['To']))
            continue
        if l.startswith('Data Required Path'):
            arriving = False
        q = l.split()
        if now is None or not arriving or len(q) < 7:
            continue
        if q[2] == 'tC2Q' or (q[2] == 'tINS' and section == 'setup'):
            prev = (q[5], int(q[4]), q[6])
        elif q[2] == 'tNET' and prev and section == 'setup':
            if 'CLK' not in q[6].rsplit('/', 1)[1]:
                wires.append((prev[2], prev[0], prev[1], q[6], q[5], float(q[1])))
                prev = (q[5], 0, q[6].rsplit('/', 1)[1])
    return SimpleNamespace(text=text, paths=paths, wires=wires)