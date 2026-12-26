#!/usr/bin/env python3
"""patch_net.py NET.vg LOADER.hex OUT.vg: another loader (rv_min or rv_pipe) in the CPU's block RAM of a synthesised netlist. Placement and routing can then be done again with the same .cst; no synthesis"""
import re, sys
t = open(sys.argv[1]).read(); w = [int(x, 16) for x in open(sys.argv[2]).read().split()]; assert len(w) == 512
if (m := re.search(r"module \\?rv_ram\b.*?endmodule", t, re.S)):       # rv_pipe.sv: the loader is the last 32 words, 36 bits each (rtl_src.py), in INIT_RAM_3C .. 3F
    s = m[0]; v = sum((x >> 8 * i & 255) << 36 * k + 9 * i for k, x in enumerate(w[480:]) for i in range(4))
    for j in range(4):
        s, n = re.subn(r"(defparam \S+\.INIT_RAM_%02X=)288'h[0-9A-Fa-f]+;" % (0x3C + j), lambda q: q[1] + "288'h%072X;" % (v >> 288 * j & (1 << 288) - 1), s); assert n == 1
    open(sys.argv[3], "w").write(t[:m.start()] + s + t[m.end():]); sys.exit()
m = re.search(r"module \\?rv_min.*?endmodule", t, re.S); s = m[0]; c = set(re.findall(r"defparam (\S+)\.INIT_RAM_", s)); assert len(c) == 1; c = c.pop()
s = re.sub(r"defparam %s\.INIT_RAM_\w\w=.*?;\n" % re.escape(c), "", s); a = f"defparam {c}.BIT_WIDTH_0=32;\n"; assert a in s
s = s.replace(a, a + "".join(f"defparam {c}.INIT_RAM_{k:02X}=256'h{''.join(f'{x:08X}' for x in reversed(w[8 * k: 8 * k + 8]))};\n" for k in range(64) if any(w[8 * k: 8 * k + 8])))
open(sys.argv[3], "w").write(t[:m.start()] + s + t[m.end():])
