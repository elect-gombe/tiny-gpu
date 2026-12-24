#!/usr/bin/env python3
"""Rewrites LUT1 .. LUT3 cells of a yosys JSON netlist as LUT4 with the unused inputs left open (the truth table repeated, so they
do not matter). nextpnr-himbaechel-gowin gives LUT1 .. LUT3 no timing arcs: paths through them were left out of its analysis (a
chain of 25 LUT2 "runs" at 1154 MHz, docs/speed.md 23). Usage: python3 syn/lut4ize.py in.json out.json"""
import json, sys
d = json.load(open(sys.argv[1])); n = 0
for m in d["modules"].values():
    for c in m["cells"].values():
        if c["type"] in ("LUT1", "LUT2", "LUT3"):
            k = int(c["type"][3]); w = 1 << k
            i = c["parameters"]["INIT"]
            i = format(i, f"0{w}b") if isinstance(i, int) else i[-w:].rjust(w, "0")
            c["parameters"]["INIT"] = i * (16 // w); c["type"] = "LUT4"; n += 1
json.dump(d, open(sys.argv[2], "w"))
print(f"lut4ize: {n} cells")
