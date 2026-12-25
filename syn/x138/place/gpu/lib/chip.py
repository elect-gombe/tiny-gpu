"""Apicula's database of the chip, and the names of its wires."""

import collections
import re

from paths import OSS

from apycula import chipdb

DEVICE = 'GW5AST-138C'
db = chipdb.load_chipdb(f'{OSS}/py/apycula/{DEVICE}.msgpack.xz')
H, C = db.rows, db.cols
W = 141  # wires per tile in the router's graph


def group_of(s):
    """slots 0-1, 2-3 and 4-7 of a tile share clock, enable and set/reset"""
    return 0 if s < 2 else 1 if s < 4 else 2


def switch_bits(tile, dest, src):
    """the bits that are set when wire dest of a tile takes src, with the extra ones of the 'alone'
    table"""
    return tile.pips[dest][src] | set().union(
        *[b for sources, b in tile.alonenode.get(dest, []) if src not in sources], set()
    )


def all_switch_bits(tile, dest):
    """every bit that belongs to the switches of wire dest"""
    return set().union(*tile.pips[dest].values()) | set().union(
        *[b for _, b in tile.alonenode.get(dest, [])], set()
    )


class Wires:
    """names of the wires in the router's graph: nm = the names of one tile (GRAPH.names), W of them
    per tile"""

    def __init__(self, nm, W=W):
        self.nm, self.W = nm, W
        self._local = {}

    def g(self, r, c, w):
        """the wire's one name in the whole chip"""
        if re.match(r'(N1[12]|S1[12])1$', w):
            r += 1 if w[0] == 'N' else -1
            return (r, c, 'SN' + w[2] + '0') if 0 <= r < H else ('edge', r, c, w)
        if re.match(r'(E1[12]|W1[12])1$', w):
            c += 1 if w[0] == 'W' else -1
            return (r, c, 'EW' + w[2] + '0') if 0 <= c < C else ('edge', r, c, w)
        if re.match(r'[NESW][128]\d\d$', w):
            x = chipdb.wire2global(r + 1, c + 1, db, w)
            m = re.match(r'R(\d+)C(\d+)_(\w+)$', x)
            return int(m[1]) - 1, int(m[2]) - 1, m[3] + '0'
        return r, c, w

    def name(self, n):
        """row, column and name of node n"""
        t = n // self.W
        return t // C, t % C, self.nm[n % self.W]

    def local(self, r, c):
        """chip-wide wire -> its names in tile r, c"""
        if (r, c) not in self._local:
            d = collections.defaultdict(list)
            for w in {s for v in db[r, c].pips.values() for s in v}:
                d[self.g(r, c, w)].append(w)
            self._local[r, c] = d
        return self._local[r, c]
