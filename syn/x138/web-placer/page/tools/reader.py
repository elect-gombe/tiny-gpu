"""the netlist and its places: used by build.py. The reader of the netlist is the placement tools' own (export.py), so that nothing is told twice."""
import collections, os, re, struct, sys


def netlist(tools, vg):
    src = open(os.path.join(tools, 'export.py')).read()
    argv, sys.argv, g = sys.argv, ['export.py', vg, '-', ''], {}
    exec(src[: src.index('\npos=[None]*len(cells)')], g)
    sys.argv = argv
    return g['cells'], g['nets'], g['OUTP']


def table(db):
    """Gowin's table of places: kind, row, column, slot of every cell, its own and the controller's too"""
    b = open(db, 'rb').read()
    m = struct.unpack('<I', b[:4])[0]
    return [struct.unpack('<HHHH', b[4 + 20 * i: 12 + 20 * i]) for i in range(1, m + 1) if 24 + 20 * i <= len(b)]
