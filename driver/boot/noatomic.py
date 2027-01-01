#!/usr/bin/env python3
"""noatomic.py [-n] FILE ..: make 32-bit RISC-V programs run on a CPU without working atomic instructions (the AE350 of the GW5AST-138: an amo on a line that is not
in the cache stops it, lr/sc never succeed). Every amo*.w, lr.w, sc.w gets the unused major opcode 0x6b instead of 0x2f, all other bits stay; the firmware (fw.c) does them.
A fence for memory only becomes a nop: there is one CPU, and this one empties its whole data cache at each fence. Fences with i/o bits stay. -n: only count.
Works on programs, libraries, kernel modules, vmlinux (and the vDSO inside it): the sections with code are walked instruction by instruction."""
import struct, sys, os
AMO = {0, 1, 2, 3, 4, 8, 12, 16, 20, 24, 28}
def walk(b, at, end, st):
    while at + 2 <= end:
        h = b[at] | b[at + 1] << 8
        if h & 3 != 3: at += 2; continue
        if at + 4 > end: break
        w = struct.unpack_from('<I', b, at)[0]; op = w & 0x7f
        if op == 0x2f and w >> 12 & 7 == 2 and w >> 27 in AMO: struct.pack_into('<I', b, at, w & ~0x7f | 0x6b); st[0] += 1
        elif op == 0x2f: st[2] += 1
        elif op == 0x0f and w >> 12 & 7 == 0 and not w & 0xcc00000: struct.pack_into('<I', b, at, 0x13); st[1] += 1
        elif op == 0x0f and w == 0x8330000f: struct.pack_into('<I', b, at, 0x13); st[1] += 1
        at += 4
def elf(b, base, st):
    if b[base:base + 4] != b'\x7fELF' or b[base + 4] != 1 or struct.unpack_from('<H', b, base + 18)[0] != 243: return False
    off, = struct.unpack_from('<I', b, base + 32); size, num, names = struct.unpack_from('<HHH', b, base + 46)
    for i in range(num):
        name, kind, flags, addr, at, n = struct.unpack_from('<6I', b, base + off + i * size)
        if kind == 1 and flags & 4: walk(b, base + at, base + at + n, st)
        elif kind == 1 and flags & 2:           # an ELF file inside the data of another (the kernel's vDSO)
            p = bytes(b[base + at:base + at + n]); k = p.find(b'\x7fELF\x01\x01\x01')
            while k >= 0:
                try: elf(b, base + at + k, st)
                except struct.error: pass
                k = p.find(b'\x7fELF\x01\x01\x01', k + 4)
    return num > 0
dry = '-n' in sys.argv; tot = [0, 0, 0]; files = 0
for f in sys.argv[1:]:
    if f == '-n' or os.path.islink(f) or not os.path.isfile(f): continue
    with open(f, 'rb') as h:
        if h.read(4) != b'\x7fELF': continue
        b = bytearray(b'\x7fELF' + h.read())
    st = [0, 0, 0]
    if not elf(b, 0, st): print('no sections:', f, file=sys.stderr); continue
    files += 1; tot = [x + y for x, y in zip(tot, st)]
    if (st[0] or st[1]) and not dry:
        m = os.stat(f).st_mode; os.chmod(f, m | 0o200)
        with open(f, 'r+b') as h: h.write(b)
        os.chmod(f, m)
print(files, 'files:', tot[0], 'atomic,', tot[1], 'fences,', tot[2], 'not understood')
