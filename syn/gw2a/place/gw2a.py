"""gw2a.py SOURCES OUT: the GPU placer of x138 (gmsa.cs, gmods.cs, gstaeng.cs) for the GW2AR-18.
Every change is one replacement; one that does not fit its number of times stops the build."""

import os
import sys

PERIOD = 15.873  # ns, clk_gpu; the register file's clock is twice as fast
TICKS = round(PERIOD * 2**20)

CLB = 'y >= 3 && y <= 108 && y % 9 != 1 && x >= 3 && x <= 180'
CLB20 = 'y >= 2 && y <= 54 && y % 9 != 1 && x >= 2 && x <= 55'

EDITS = {
    'gmsa.cs': [
        (CLB, CLB20),
        # eight LUT slots, but only six registers a tile
        ('float over(float o) {', 'float over(float o, float cap) {'),
        ('float e = max(o - 4.5f, 0.0f), z = max(o - 7.0f, 0.0f);',
         'float e = max(o - cap + SOFT, 0.0f), z = max(o - cap, 0.0f);'),
        ('return e * e * 2 + z * z * 30 + o * o * 0.03f;',
         'return e * e * 1.5f + z * z * 30 + o * o * 0.02f;'),
        ('d += over((l + gtl[u]) * 0.25f) - over(l * 0.25f);',
         'd += over((l + gtl[u]) * 0.25f, 8.0f) - over(l * 0.25f, 8.0f);'),
        ('d += over((f + gtf[u]) * 0.25f) - over(f * 0.25f);',
         'd += over((f + gtf[u]) * 0.25f, 6.0f) - over(f * 0.25f, 6.0f);'),
        ('+ " -DNF="',
         '+ " -DSOFT=" + (Environment.GetEnvironmentVariable("SOFT") ?? "1.5") + "f"\n'
         '                + " -DNF="'),
        # three control sets a tile
        ('return max(0, s - min(b, 2) - 2);', 'return max(0, s - 3);'),
        # LUT RAMs only in two rows of nine
        ('global const float *mf) {', 'global const float *mf, I ram) {'),
        ('if (!clb(y, x) || !clb(y, x + w) || (y == oy && x == ox)) {',
         'if (!clb(y, x) || !clb(y, x + w) || (y == oy && x == ox)\n'
         '            || (ram[g] && y % 9 != 5 && y % 9 != 6)) {'),
        ('            Ck(clSetKernelArg(prop, 47, (IntPtr)8, ref b_), "mf");',
         '            Ck(clSetKernelArg(prop, 47, (IntPtr)8, ref b_), "mf");\n'
         '            Buf("ram", -1);\n'
         '            b_ = B["ram"];\n'
         '            Ck(clSetKernelArg(prop, 48, (IntPtr)8, ref b_), "ram");'),
        # block RAMs, multipliers (a site is half a block)
        ('''        if (y == 28 || y == 82)
            return s >= 3 && s <= 56 && !(s >= 28 && s <= 31);
        if (y == 46 || y == 64)
            return s >= 2 && s <= 57;
        if (y == 100)
            return s >= 1 && s <= 58;
''', '''        if (y == 28)
            return s >= 0 && s <= 15 && s != 8 && s != 9;
        if (y == 10 || y == 46)
            return s >= 1 && s <= 16;
'''),
        ('''        if (y == 55 && (s == 29 || s == 30))
            return false;
        if (y == 19 || y == 37)
            return s >= 3 && s <= 56;
        if (y == 55 || y == 73 || y == 91)
            return s >= 1 && s <= 58;
        return false;
''', '''        return (y == 19 || y == 37) && s >= 1 && s <= 17 && s % 3 != 0;
'''),
        # delays and clocks
        ('LD = { .26f, .457f, .511f, .521f };', 'LD = { .371f, .458f, .545f, .555f };'),
        ('a == 0 ? 20f : 10f - RM', 'a == 0 ? %.3ff : %.4ff - RM' % (PERIOD, PERIOD / 2)),
        ('a == 0 ? 19.965f - XM', 'a == 0 ? %.3ff - XM' % PERIOD),
        (': 19.965f;', ': %.3ff;' % PERIOD),
    ],
    'gmods.cs': [(CLB, CLB20)],
    'gstaeng.cs': [
        ('REL = { 20971520, 20934820, 20934820, 10485760 };',
         'REL = { %d, %d, %d, %d };' % (TICKS, TICKS, TICKS, TICKS // 2)),
    ],
}  # fmt: skip

src, out = sys.argv[1:3]
os.makedirs(out, exist_ok=True)
for name, edits in EDITS.items():
    text = open(os.path.join(src, name), encoding='utf-8', newline='').read().replace('\r\n', '\n')
    for old, new in edits:
        if text.count(old) != 1:
            sys.exit('%s: found %d times and not once: %s' % (name, text.count(old), old[:90]))
        text = text.replace(old, new)
    open(os.path.join(out, name), 'w', encoding='utf-8', newline='\n').write(text)
print('sources for the GW2AR-18 written to', out)