"""The switches that are set in a bitstream, and the wires they join (Apicula's wire model)."""

import collections
import functools
import re
import time
from types import SimpleNamespace

t0 = time.time()

from chip import DEVICE, db

from apycula import chipdb
from apycula import gowin_unpack as gu
from apycula.bslib import read_bitstream

gu._device = DEVICE
PINW = re.compile(r'([ABCD]\d|CE\d|CLK\d|LSR\d|SEL\d)$')  # input pins of the logic cells


@functools.cache
def other_names():
    """wires with several names: name -> the one that stands for all of them"""
    alias = {}
    for nd in db.nodes.values():
        root = None
        for r, c, w in sorted(nd[1], key=lambda e: len(e[2])):
            g = f'R{r + 1}C{c + 1}_{w}'
            if root is None:
                root = g
            else:
                alias[g] = root
    for r in range(db.rows):
        for c in range(db.cols):
            for i in (1, 2):
                for rr, cc, w, n in (
                    (r, c + 1, f'N1{i}1', 'SN'),
                    (r + 2, c + 1, f'S1{i}1', 'SN'),
                    (r + 1, c, f'W1{i}1', 'EW'),
                    (r + 1, c + 2, f'E1{i}1', 'EW'),
                ):
                    alias[chipdb.wire2global(rr, cc, db, w)] = f'R{r + 1}C{c + 1}_{n}{i}0'
    return alias


def glob(r, c, w):
    """the one name of wire w of tile r, c in the whole chip"""
    alias = other_names()
    g = chipdb.wire2global(r + 1, c + 1, db, w)
    k = 0
    while g in alias and k < 9:
        g = alias[g]
        k += 1
    return g


def read_switches(path, empty_tiles=False):
    """bm: tile -> its bits; drv: wire -> (row, column, source, local name of the wire);
    pins: (row, column, pin, wire) of every input pin of a logic cell with a switch.

    empty_tiles: take the tiles without a bit too; they have default connections"""
    bitmap, *_ = read_bitstream(path)
    bm = chipdb.tile_bitmap(db, bitmap, True) if empty_tiles else chipdb.tile_bitmap(db, bitmap)
    print('bitstream read, tiles with bits', len(bm), '%.0f s' % (time.time() - t0))
    drv = {}
    pins = []
    multi = npips = 0
    err = collections.Counter()
    for (r, c), t in bm.items():
        try:
            bels, pips, cpips = gu.parse_tile_(db, r, c, t, bm)
        except Exception as e:
            err[type(e).__name__ + ' ' + str(e)[:60] + ' type ' + str(db[r, c].ttyp)] += 1
            continue
        for p in (pips, cpips):
            for d, s in p.items():
                if s in ('VCC', 'VSS') and p is pips and d not in db[r, c].pips:
                    continue
                npips += 1
                g = glob(r, c, d)
                if g in drv and drv[g][:2] != (r, c):
                    multi += 1
                drv[g] = (r, c, s, d)
                if PINW.match(d):
                    pins.append((r, c, d, g))
    print(
        'switches set',
        npips,
        'wires driven twice',
        multi,
        'tiles not read',
        dict(err.most_common(5)),
    )
    return SimpleNamespace(bm=bm, drv=drv, pins=pins)


def source(drv, d):
    """what drives wire d: a wire, VCC or VSS"""
    a, b, s, _ = drv[d]
    return s if s in ('VCC', 'VSS') else glob(a, b, s)


def follow_inputs(sw):
    """follow every used cell input back to its driver and print where the paths end. Every path
    must end at a block output (or VCC/VSS/clock); a path that breaks off = a hole in the data."""
    drv = sw.drv
    end = collections.Counter()
    hops = collections.Counter()
    show = []
    for r, c, d, g in sw.pins:
        seen = 0
        cur = g
        while cur in drv and seen < 400:
            seen += 1
            cur = source(drv, cur)
            if cur in ('VCC', 'VSS'):
                break
        w = cur.split('_')[-1]
        if w in ('VCC', 'VSS'):
            kind = 'const'
        elif re.match(r'(F|Q|OF)\d$', w):
            kind = 'block output'
        elif re.match(r'(GB|GT|GBO|SPINE|PCLK|LB|LBO|LT)', w):
            kind = 'clock tree'
        else:
            kind = 'other ' + re.sub(r'\d+', '#', w)
        end[kind] += 1
        hops[seen] += 1
        if kind.startswith('other') and len(show) < 12:
            show.append((r + 1, c + 1, d, '->', cur, seen))
    print('cell inputs', len(sw.pins))
    print('paths end at', end.most_common())
    print('switches in a path', sorted(hops.items()))
    print(*show, sep='\n')
    print('%.0f s' % (time.time() - t0))
