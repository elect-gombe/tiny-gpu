"""LETTERS.pickle (written by letters.py): the cells, their places, and which physical input (A, B,
C, D or SEL) every logic pin sits on."""

import pickle

from netlist import verilog_int


class Letters:
    def __init__(self, path):
        L = pickle.load(open(path, 'rb'))
        self.cells, self.pos, self.pin, self.drvr = L['cells'], L['pos'], L['pin'], L['drvr']
        self.LET = L['LET']  # (cell, pin) -> letter or wire
        self.PADP = L['PADP']  # (cell, pin) -> letters that may hold a pin fed by a pad or the PLL
        self.KON = L['KON']  # (cell, pin) -> constant
        self.INVP = L['INVP']  # pins read inverted
        self.PF = L['PF']  # parameters of every cell

    def table(self, i):
        """the 16 bits of the table of LUT i, for the inputs its pins sit on; None: a pin without a
        letter"""
        t = self.cells[i][1]
        k = int(t[3])
        ini = verilog_int(self.PF[i].get('INIT', "2'h1" if t == 'LUT1' else '0'))
        r = 0
        w = []
        for z in range(k):
            p = (i, f'I{z}')
            if p in self.LET:
                w.append(('ABCD'.index(self.LET[p][0]), p in self.INVP))
            elif p in self.PADP and len(self.PADP[p]) == 1:
                w.append(('ABCD'.index(self.PADP[p][0][0]), p in self.INVP))
            elif p in self.KON:
                w.append((None, self.KON[p]))
            else:
                return None
        for a in range(16):
            x = sum((((a >> l & 1) ^ v) if l is not None else v) << z for z, (l, v) in enumerate(w))
            r |= (ini >> x & 1) << a
        return r
