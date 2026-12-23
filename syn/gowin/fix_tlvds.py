"""Yosys puts an OBUF behind each TLVDS_OBUF output; Gowin's tool wants the pin directly. Edits the netlist in place."""
import re, sys
f = sys.argv[1]
t = open(f).read()
nets = set(re.findall(r'TLVDS_OBUF .*?\.O\((.*?)\),\s*\.OB\((.*?)\)\s*\);', t, re.S) and
           [n.strip() for p in re.findall(r'TLVDS_OBUF .*?\.O\((.*?)\),\s*\.OB\((.*?)\)\s*\);', t, re.S) for n in p])
def ob(m):
    i, o = m[1].strip(), m[2].strip()
    if i in nets:
        pin[i] = o
        return ''
    return m[0]
pin = {}
t = re.sub(r'  OBUF [^;]*?\(\s*\.I\(([^;]*?)\),\s*\.O\(([^;]*?)\)\s*\);\n', ob, t)
assert set(pin) == nets, (nets, pin)
def tl(m):
    s = m[0]
    for n, p in pin.items():
        s = s.replace('(' + n + ' )', '(' + p + ')').replace('(' + n + ')', '(' + p + ')')
    return s
t = re.sub(r'  TLVDS_OBUF .*?;', tl, t, flags=re.S)
open(f, 'w').write(t)
print('TLVDS pins', len(pin))
