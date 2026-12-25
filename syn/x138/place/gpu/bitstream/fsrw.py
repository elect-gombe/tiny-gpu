# fsrw.py : a Gowin GW5AST-138C bitstream file as tiles, and back again. Every line that is not a
# configuration frame is kept as it is.
import sys, os, time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))) + '/lib')
import numpy as np
from apycula.crc16 import make_crc16_arc

CALC = make_crc16_arc()
PAD = 3


class Fs:
    def __init__(s, fn):
        s.lines = open(fn, newline='').read().split('\n')
        s.eol = '\r' if s.lines[0].endswith('\r') else ''
        s.lines = [l.rstrip('\r') for l in s.lines]
        i = next(k for k, l in enumerate(s.lines) if not l.startswith('//'))
        s.h0 = i
        while not (len(s.lines[i]) == 32 and int(s.lines[i][:8], 2) == 0x3B):
            i += 1
        s.n = int(s.lines[i][16:], 2)
        s.first = i + 1
        F = s.lines[s.first : s.first + s.n]
        assert len({len(l) for l in F}) == 1
        # frames x bits, with padding and tail
        s.M = np.frombuffer(''.join(F).encode(), dtype=np.uint8).reshape(s.n, -1) - 48
        s.idc = next(l for l in s.lines[s.h0 : i] if len(l) == 64 and l[:8] == '00000110')

    # rows x columns, as the chip data base counts them
    def grid(s):
        return s.M[:, PAD:-64][:, ::-1].T.copy()

    def put(s, g):
        s.M = s.M.copy()
        s.M[:, PAD:-64] = g.T[:, ::-1]

    def crc(s):
        """the check sum of every frame, worked out anew"""
        crcdat = bytearray()
        by = np.packbits(s.M, axis=1)
        pre = 1
        for l in s.lines[s.h0 : s.first]:
            b = bytes(int(l[k : k + 8], 2) for k in range(0, len(l), 8))
            if not pre and b[0] != 0xD2:
                crcdat.extend(b)  # everything after the word A5C3
            if b == b'\xa5\xc3':
                pre = 0
        out = []
        for f in by:
            crcdat.extend(f[:-8].tobytes())
            c = CALC(crcdat)
            out.append(c)
            crcdat = bytearray(b'\xff' * 6)
        return out

    def summ(s):
        b = np.packbits(s.M[:, :-64], axis=1).astype(np.int64)
        return int(b[:, 0::2].sum() * 256 + b[:, 1::2].sum()) & 0xFFFF

    def write(s, fn, note=()):
        c = np.array(s.crc())
        tail = np.unpackbits(np.stack([c & 255, c >> 8], 1).astype(np.uint8), axis=1)
        s.M = s.M.copy()
        s.M[:, -64:-48] = tail
        L = list(s.lines)
        buf = (s.M + 48).astype(np.uint8)
        L[s.first : s.first + s.n] = [r.tobytes().decode() for r in buf]
        old = s.old
        new = s.summ()
        for k, l in enumerate(L):
            if l.startswith('//CheckSum:'):
                L[k] = '//CheckSum: 0x%04X' % new
            elif l.startswith('//UserCode:') and int(l.split('0x')[1], 16) == old:
                L[k] = '//UserCode: 0x%08X' % new
            elif (
                len(l) == 64 and k >= s.first + s.n and l[:8] == '00001010' and int(l[8:], 2) == old
            ):
                L[k] = l[:48] + format(new, '016b')
        L[s.h0 : s.h0] = ['//' + n for n in note]
        open(fn, 'w', newline='').write((s.eol + '\n').join(L))
        return new

    @property
    def old(s):
        return int(next(l for l in s.lines if l.startswith('//CheckSum:')).split('0x')[1], 16)


if __name__ == '__main__':
    t = time.time()
    from chip import chipdb, db

    f = Fs(sys.argv[1])
    tail = np.packbits(f.M[:, -64:-48], axis=1)
    have = tail[:, 0].astype(int) + tail[:, 1].astype(int) * 256
    c = np.array(f.crc())
    print(
        'frames',
        f.n,
        'bits a frame',
        f.M.shape[1],
        '| frame check sums that agree',
        int((c == have).sum()),
        '| check sum of all: file %04X, ours %04X' % (f.old, f.summ()),
    )
    print(
        'lines after the frames',
        [
            (len(l), '%x' % int(l[:8], 2))
            for l in f.lines[f.first + f.n :]
            if l and not l.startswith('//')
        ][:8],
        'line ends',
        repr(f.eol),
        'footer',
        [hex(int(l, 2)) for l in f.lines[f.first + f.n :] if 0 < len(l) <= 64][-8:],
    )
    g = f.grid()
    T = chipdb.tile_bitmap(db, g.tolist())
    B = chipdb.fuse_bitmap(db, T)
    B = np.array(B, dtype=np.uint8)
    print(
        'grid',
        g.shape,
        B.shape,
        'tiles with bits',
        len(T),
        'bits that differ after tiles and back',
        int((B != g).sum()),
        'set',
        int(g.sum()),
    )
    f.put(B)
    f.write(sys.argv[2])
    print(
        'files equal:',
        open(sys.argv[1], 'rb').read() == open(sys.argv[2], 'rb').read(),
        '%.0f s' % (time.time() - t),
    )
