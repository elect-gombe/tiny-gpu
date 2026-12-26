"""areg.py IN.vg OUT.vg: the multipliers prod32[l] read the registers s2_rs[l] that are there already, not a copy of them in their inputs (AREG).
Only if each input bit has a register with the same D, clock and enable, without set or reset."""
import re, sys
t = open(sys.argv[1]).read(); ff = {}
for m in re.finditer(r"^\s*(DFF\w*) (\S+)\s*\((.*?)\);", t, re.M | re.S):
    p = {k: v.strip() for k, v in re.findall(r"\.(\w+)\((.*?)\)(?:,|\s*$)", m[3], re.S)}; ff.setdefault(p.get("D"), []).append((m[1], p, m[2]))
n = 0
for l in range(4):
    a = t.index(f"MULT36X36 \\prod32[{l}]_0_s "); b = t.index(");\ndefparam", a); s = t[a:b]; ck, ce = (re.search(rf"\.{x}\((.*?)\)", s)[1].strip() for x in ("CLK", "CE"))
    assert re.search(r"\.RESET\((.*?)\)", s)[1].strip() == "GND"
    m = re.search(r"\.A\(\{(.*?)\}\)", s, re.S); out = []
    for x in m[1].split(","):
        x = x.strip()
        if x == "GND": out.append(x); continue
        c = [(k, p, q) for k, p, q in ff.get(x, []) if k in ("DFFE", "DFF") and p["CLK"] == ck and p.get("CE", "VCC") == ce]; assert c, (l, x, ce, ff.get(x)); out.append(c[0][1]["Q"]); n += 1
    s2 = s[:m.start(1)] + ",".join(q + (" " if q.startswith("\\") and " " not in q else "") for q in out) + s[m.end(1):]; t = t[:a] + s2 + t[b:]
    d = f"defparam \\prod32[{l}]_0_s .AREG=1'b1;"; assert t.count(d) == 1; t = t.replace(d, d.replace("b1;", "b0;"))
open(sys.argv[2], "w").write(t); print(n, "inputs moved")
