"""local20.py NETLIST.vg [N]: constraints that keep the N (200) nets with the most pins off the clock network, all but the clocks and the resets.
Gowin puts whatever has many pins on the clock lines that are free, an enable or a select as well, and such circuits failed on the board although the report shows no violation:
the way there and through them seems to take longer than it says (docs/standalone-20k.md)."""
import os, sys, io, contextlib
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'lib'))
from graph20 import load  # noqa: E402

with contextlib.redirect_stdout(io.StringIO()):
    g = load(sys.argv[1])
clocks = {n for i, d in g.ins.items() for p, n in d.items() if p in ('CLK', 'CLKA', 'CLKB', 'PCLK', 'FCLK', 'HCLKIN', 'CLKIN')}
resets = ('rs[2]', 'rg[2]', 'g_reset', 'VCC', 'GND')
nets = sorted((n for n in g.sinks if n in g.drv and n not in clocks and not n.replace('\\', '').strip().endswith(resets)), key=lambda n: -len(g.sinks[n]))
for n in nets[: int(sys.argv[2]) if len(sys.argv) > 2 else 200]:
    print('CLOCK_LOC "%s" LOCAL_CLOCK; // %d' % (n.replace('\\', '').replace(' ', '').lstrip('/'), len(g.sinks[n])))
