#!/usr/bin/env python3
"""norw.py [-n] FILE ..: the last step for 32-bit RISC-V programs on a CPU without working atomic instructions: what could not be compiled again (libstdc++, libgcc) is changed in the file.
An atomic instruction becomes a jump to a piece of code elsewhere in the same file: mark, lw, .., sw, jump back (the pieces of as.c; the kernel puts an interrupted one back to its mark).
Room for the pieces: a new part at the end of the file, and - a jump reaches 1 MB - the place of the relocations (.rela.dyn, just before the code) or the names (.dynstr), which move into the new part. No register is taken: one that is
needed is saved on the stack. What can not be done gets the opcode 0x6b, which the firmware does. Fences of memory only become nops. After strip, not before."""
import struct, sys, os
NOP = 0x13; MARK = 0xa70c5037
R = lambda f7, b, a, f3, d: f7 << 25 | b << 20 | a << 15 | f3 << 12 | d << 7 | 0x33
I = lambda i, a, f3, d, op=0x13: (i & 0xfff) << 20 | a << 15 | f3 << 12 | d << 7 | op
lw = lambda d, a, i=0: I(i, a, 2, d, 3)
sw = lambda s, a, i=0: (i >> 5 & 0x7f) << 25 | s << 20 | a << 15 | 2 << 12 | (i & 31) << 7 | 0x23
def jal(o): assert -(1 << 20) <= o < 1 << 20 and not o & 1; return (o >> 20 & 1) << 31 | (o >> 1 & 0x3ff) << 21 | (o >> 11 & 1) << 20 | (o >> 12 & 0xff) << 12 | 0x6f
def br(w, o): return w & 0x01fff07f | (o >> 12 & 1) << 31 | (o >> 5 & 0x3f) << 25 | (o >> 1 & 15) << 8 | (o >> 11 & 1) << 7
def broff(w): o = (w >> 31) << 12 | (w >> 7 & 1) << 11 | (w >> 25 & 0x3f) << 5 | (w >> 8 & 15) << 1; return o - (o >> 12 << 13)
OP = {0: (0, 0), 4: (0, 4), 8: (0, 6), 12: (0, 7)}; SKIP = {16: 5, 20: 5, 24: 7, 28: 7}      # (bge, bgeu: is the old one to stay?)

def amo(w):
    """the piece for one amo, without the jump back"""
    f, d, a, s = w >> 27, w >> 7 & 31, w >> 15 & 31, w >> 20 & 31
    if d == 2 or (s == 2 and f != 1): return None
    if f == 1 and not d: return [sw(s, a)]
    if f == 1 and d not in (a, s): return [MARK, lw(d, a), sw(s, a)]
    if f in (0, 4) and d and d not in (a, s): return [MARK, lw(d, a), R(0, s, d, OP[f][1], d), sw(d, a), R(0x20 if not f else 0, s, d, OP[f][1], d)]
    free = [t for t in (31, 30, 29, 28, 7, 6) if t not in (d, a, s)]; t, u = free[:2]; at = 16 if a == 2 else 0
    pre = [I(-16, 2, 0, 2), sw(t, 2), sw(u, 2, 4)]; post = [lw(t, 2), lw(u, 2, 4), I(16, 2, 0, 2)]; old = d or u
    if d and d == a: pre.append(I(0, a, 0, u)); a2 = u; s2 = s
    elif d and d == s: pre.append(I(0, s, 0, u)); s2 = u; a2 = a
    else: a2, s2 = a, s
    if d and d == a == s: s2 = u
    if s == 2: return None
    body = [MARK, lw(old, a2, at)]
    if f == 1: body += [sw(s2, a2, at)]; return pre + body + post
    if f in OP: body += [R(0, s2, old, OP[f][1], t)]
    else:
        x, y = (s2, old) if f in (16, 24) else (old, s2)
        body += [I(0, old, 0, t), br(y << 20 | x << 15 | SKIP[f] << 12 | 0x63, 8), I(0, s2, 0, t)]
    return pre + body + [sw(t, a2, at)] + post

def loop(b, at, end):
    """a lr .. sc .. bnez loop at file place AT: the list of words with (branch, target) for those that leave it, and where it goes on"""
    w = lambda p: struct.unpack_from('<I', b, p)[0]
    d, a = w(at) >> 7 & 31, w(at) >> 15 & 31; p = at + 4
    if d == a or not d: return None
    while p < min(end - 8, at + 80):
        x = w(p)
        if x & 3 != 3 or x & 0x7f in (0x23, 0x6f, 0x67, 0x17, 0x73, 0x03, 0x27): return None
        if x & 0x7f == 0x2f:
            if x >> 27 != 3 or x >> 15 & 31 != a: return None
            r, n = x >> 7 & 31, w(p + 4)
            if n & 0x7f == 0x63 and n >> 12 & 7 == 1 and n >> 15 & 31 == r and not n >> 20 & 31 and r and p + 4 + broff(n) == at: break
            return None
        p += 4
    else: return None
    sc = p; out = []; place = {}; stubs = []
    for p in range(at, sc + 4, 4):
        place[p] = len(out); x = w(p)
        if p == at: out += [MARK, lw(d, a)]
        elif p == sc: out += [sw(x >> 20 & 31, a), I(0, 0, 0, x >> 7 & 31)]
        elif x & 0x7f == 0x63: out.append((x, p + broff(x)))
        else: out.append(x)
    place[sc + 8] = len(out); body = len(out) + 1                       # (then the jump back)
    for k, x in enumerate(out):
        if isinstance(x, tuple):
            t = x[1]
            if t in place:
                if place[t] <= k: return None
                out[k] = br(x[0], 4 * (place[t] - k))
            else: out[k] = br(x[0], 4 * (body + len(stubs) - k)); stubs.append(t)
    return out, sc + 8, stubs, sc

def do(b, name, dry):
    st = dict(piece=0, loop=0, firmware=0, fence=0)
    if b[4] != 1 or struct.unpack_from('<H', b, 18)[0] != 243: return st, b
    pho, sho = struct.unpack_from('<II', b, 28); phn, = struct.unpack_from('<H', b, 44); shs, shn, shx = struct.unpack_from('<HHH', b, 46)
    ph = [list(struct.unpack_from('<8I', b, pho + 32 * k)) for k in range(phn)]; sh = [list(struct.unpack_from('<10I', b, sho + shs * k)) for k in range(shn)]
    if not sh: print(name, 'has no sections', file=sys.stderr); return st, b
    sn = lambda s: bytes(b[sh[shx][4] + s[0]:b.index(0, sh[shx][4] + s[0])]).decode(); sites = []
    for s in sh:
        if s[1] != 1 or not s[2] & 4: continue
        p, end = s[4], s[4] + s[5]
        while p + 4 <= end:
            w, = struct.unpack_from('<I', b, p)
            if w & 3 != 3: p += 2; continue
            if w & 0x7f == 0x0f and w >> 12 & 7 == 0 and (not w & 0xcc00000 or w == 0x8330000f): st['fence'] += 1; struct.pack_into('<I', b, p, NOP)
            elif w & 0x7f == 0x2f and w >> 12 & 7 == 2: sites.append((p, s[3] - s[4], end))
            p += 4
    if not sites: return st, b
    loads = [p for p in ph if p[0] == 1]; spare = [k for k, p in enumerate(ph) if p[0] == 0x70000003] or [k for k, p in enumerate(ph) if p[0] == 4]
    last = max(p[2] + p[5] for p in loads); base = (last + 0xfff & ~0xfff) + (len(b) + 15 & ~15 & 0xfff); foff = len(b) + 15 & ~15; new = bytearray(); pools = []
    X = [p for p in loads if p[6] & 1]; ds = [s for n in ('.rela.dyn', '.dynstr') for s in sh if sn(s) == n and s[5] >= 1024 and any(p[2] <= s[3] and s[3] + s[5] <= p[2] + p[4] for p in X)][:1]
    if spare:
        if ds: pools.append([ds[0][3] + 3 & ~3, ds[0][3] + ds[0][5], None])
        pools.append([base, 1 << 32, new])
    code = {}; done = set(); used = False
    for p, dv, end in sites:
        if p in done: continue
        w, = struct.unpack_from('<I', b, p); f = w >> 27; words = None; at = p + dv; stubs = []; back = at + 4; sc = 0
        if f == 2:
            r = loop(b, p, end)
            if r: words, back, stubs, sc = r; back += dv
        elif f != 3: words = amo(w)
        n = 4 * ((len(words) if words else 0) + 1 + len(stubs))
        for q in pools if words else []:
            if q[0] + n <= q[1] and abs(q[0] - at) + n < 0xffff0 and all(abs(q[0] - t - dv) + n < 0xffff0 for t in stubs): break
        else:
            st['firmware'] += 1; struct.pack_into('<I', b, p, w & ~0x7f | 0x6b); continue
        z = q[0]; words = words + [jal(back - z - 4 * len(words))]
        for t in stubs: words.append(jal(t + dv - z - 4 * len(words)))
        c = struct.pack('<%dI' % len(words), *words); q[0] += n
        if q[2] is None: k = z - ds[0][3] + ds[0][4]; code[k] = c; used = True
        else: q[2] += c
        struct.pack_into('<I', b, p, jal(z - at)); st['loop' if sc else 'piece'] += 1
        if sc: struct.pack_into('<I', b, sc, NOP); done.add(sc)
    if not (st['piece'] or st['loop']): return st, b
    if used: new += bytes(-len(new) % 4); there = len(new); size = ds[0][5]
    if used and ds[0][1] == 4:                                          # (DT_RELASZ often covers .rela.plt too, which follows)
        for s in ph:
            if s[0] == 2: size = max([size] + [struct.unpack_from('<I', b, k + 4)[0] for k in range(s[1], s[1] + s[4], 8) if struct.unpack_from('<I', b, k)[0] == 8])
    if used: new += b[ds[0][4]:ds[0][4] + size]
    for k, c in code.items(): b[k:k + len(c)] = c
    b += bytes(foff - len(b)); b += new
    if used:                                                            # that table has moved
        for s in ph:
            if s[0] == 2:
                for k in range(s[1], s[1] + s[4], 8):
                    if struct.unpack_from('<I', b, k)[0] == (7 if ds[0][1] == 4 else 5): struct.pack_into('<I', b, k + 4, base + there)
        k = sho + shs * sh.index(ds[0]); struct.pack_into('<II', b, k + 12, base + there, foff + there)
    ph.pop(spare[0]); k = max(i for i, p in enumerate(ph) if p[0] == 1) + 1; ph.insert(k, [1, foff, base, base, len(new), len(new), 5, 0x1000])
    for k, p in enumerate(ph): struct.pack_into('<8I', b, pho + 32 * k, *p)
    return st, b

if __name__ == '__main__':
    dry = '-n' in sys.argv; tot = {}; files = 0
    for f in sys.argv[1:]:
        if f == '-n' or os.path.islink(f) or not os.path.isfile(f): continue
        with open(f, 'rb') as h:
            if h.read(4) != b'\x7fELF': continue
            b = bytearray(b'\x7fELF' + h.read())
        st, b = do(b, f, dry); files += 1
        for k, v in st.items(): tot[k] = tot.get(k, 0) + v
        if st['piece'] or st['loop'] or st['firmware']: print(f, st)
        if not dry and any(st.values()):
            m = os.stat(f).st_mode; t = f + '.norw'
            with open(t, 'wb') as h: h.write(b)
            os.chmod(t, m); os.rename(t, f)
    print(files, 'files', tot)
