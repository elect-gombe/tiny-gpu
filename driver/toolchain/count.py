"""count.py ROOT ..: counts in every 32-bit RISC-V ELF file: A instructions (0x2f), calls of the firmware (0x6b), pieces with a mark, memory fences"""
import os, struct, sys
import numpy as np
def scan(b):
    if b[:4] != b'\x7fELF' or b[4] != 1 or struct.unpack_from('<H', b, 18)[0] != 243: return None
    off, = struct.unpack_from('<I', b, 32); size, num, names = struct.unpack_from('<HHH', b, 46); c = [0, 0, 0]; code = 0
    for i in range(num):
        name, kind, flags, addr, at, n = struct.unpack_from('<6I', b, off + i * size)
        if kind != 1 or not flags & 4: continue
        code += n; h = np.frombuffer(b, '<u2', n // 2, at); p = 0; k = len(h)
        # only walk where a candidate is: find halfwords that could start one, then check by walking from the section's start once
        cand = ((h & 0x7f) == 0x2f) | ((h & 0x7f) == 0x6b) | (h == 0x5037)
        if not cand.any(): continue
        big = (h & 3) == 3; L = big.tolist(); start = bytearray(k)
        while p < k: start[p] = 1; p += 2 if L[p] else 1
        for q in np.nonzero(cand & (np.frombuffer(start, 'u1') == 1))[0]:
            if q + 1 >= k: continue
            w = int(h[q]) | int(h[q + 1]) << 16
            if w & 0x7f in (0x2f, 0x6b) and w >> 12 & 7 == 2 and w >> 27 in (0, 1, 2, 3, 4, 8, 12, 16, 20, 24, 28): c[w & 0x7f == 0x6b] += 1
            elif w == 0xa70c5037: c[2] += 1
    return c
for r in sys.argv[1:]:
    t = [0, 0, 0]; files = 0; bad = []
    for d, _, fs in ([(os.path.dirname(r), 0, [os.path.basename(r)])] if os.path.isfile(r) else os.walk(r)):
        for f in fs:
            f = os.path.join(d, f)
            if os.path.islink(f) or not os.path.isfile(f): continue
            with open(f, 'rb') as h: b = h.read(4); b = b + h.read() if b == b'\x7fELF' else b''
            c = scan(b) if b else None
            if c is None: continue
            files += 1; t = [x + y for x, y in zip(t, c)]
            if c[0] or c[1]: bad.append((c[0], c[1], f))
    print(f'{r}: {files} files, A {t[0]}, by the firmware {t[1]}, pieces {t[2]}'); [print('   A %d, firmware %d: %s' % x) for x in sorted(bad, reverse=True)[:12]]
