"""gw5a.py SOURCES OUT [SHR]: the GPU placer (gmsa.cs, gmods.cs, gstaeng.cs) for a circuit of the 138K
with more than 65,535 groups, whose register files are read half a cycle later, beside the DDR3
controller (columns 3 .. SHR-1 shared with it). A replacement that does not fit stops the build."""

import os
import sys

src, out = sys.argv[1:3]
SHR = sys.argv[3] if len(sys.argv) > 3 else '3'
EDITS = {
    'gmsa.cs': [
        # the number of a group in 17 bits; whose edge of a net it is, by the lower 16
        ('int i = e & 65535, g = i < NG', 'int i = e & 131071, g = i < NG'),
        ('x = (z & 255) + (int)(e >> 16);', 'x = (z & 255) + (int)(e >> 17);'),
        ('int z_ = gp[e_ & 65535];', 'int z_ = gp[e_ & 131071];'),
        ('x = (z_ & 255) + (int)(e_ >> 16);', 'x = (z_ & 255) + (int)(e_ >> 17);'),
        ('int y0 = (q.z & 65535) == (uint)g ?', 'uint go = (uint)g & 65535;\n        int y0 = (q.z & 65535) == go ?'),
        ('y1 = (q.z >> 16) == (uint)g ?', 'y1 = (q.z >> 16) == go ?'),
        ('x0 = (q.w & 65535) == (uint)g ?', 'x0 = (q.w & 65535) == go ?'),
        ('x1 = (q.w >> 16) == (uint)g ?', 'x1 = (q.w >> 16) == go ?'),
        ('if (ng + NHC_ >= 65535)', 'if (ng + NHC_ >= 131071)'),
        ('too many groups for 16 bits', 'too many groups for 17 bits'),
        ('cg_[i] | cd_[i] << 16;', 'cg_[i] | cd_[i] << 17;'),
        # the columns shared with the controller: three of eight slots taken, nothing wide
        ('    lo[t] = 0;\n    fo[t] = 0;',
         '    lo[t] = fo[t] = t % WD >= 3 && t % WD < ' + SHR + ' ? 12 : 0;'),
        ('global const float *mf) {', 'global const float *mf, I big) {'),
        ('if (!clb(y, x) || !clb(y, x + w) || (y == oy && x == ox)) {',
         'if (!clb(y, x) || !clb(y, x + w) || (y == oy && x == ox) || (big[g] && x < ' + SHR + ')) {'),
        ('            Ck(clSetKernelArg(prop, 47, (IntPtr)8, ref b_), "mf");',
         '            Ck(clSetKernelArg(prop, 47, (IntPtr)8, ref b_), "mf");\n'
         '            Buf("big", -1);\n            b_ = B["big"];\n'
         '            Ck(clSetKernelArg(prop, 48, (IntPtr)8, ref b_), "big");'),
        # all sites of the chip, as Gowin takes them (anneal.cpp)
        ('return s >= 3 && s <= 56 && !(s >= 28 && s <= 31);', 'return s >= 2 && s <= 57 && !(s >= 28 && s <= 31);'),
        ('return s >= 2 && s <= 57;\n        if (y == 100)\n            return s >= 1 && s <= 58;',
         'return s >= 1 && s <= 58;\n        if (y == 10 || y == 100)\n            return s >= 1 && s <= 59;'),
        ('        if (y == 19 || y == 37)\n            return s >= 3 && s <= 56;\n        if (y == 55 || y == 73 || y == 91)\n            return s >= 1 && s <= 58;',
         '        if (y == 19 || y == 37 || y == 55 || y == 73 || y == 91)\n            return s >= 0 && s <= 59;'),
        (': a == 0 ? 19.965f - XM\n            : 19.965f;', ': a == 0 ? 10f - XM\n            : 10f;'),
    ],
    'gmods.cs': [],
    'gstaeng.cs': [
        # .. and what a connection weighs grows with it
        ('float cut, int ng) {', 'float cut, int ng, I clr) {'),
        ('        tw[p] = w;', '        tw[p] = w * (1 + 0.1f * (clr[c] >> 4));'),
        ('"tn1", "tg", "tdd", "tw");', '"tn1", "tg", "tdd", "tw");\n'
         '        var many = B["clr"];\n'
         '        CL.Ck(CL.clSetKernelArg(kWl, 12, (IntPtr)8, ref many), "clr");'),
        # nets with many ends: tenths of a wire's delay more, above the lowest four bits of clr
        ('w[c] = dt[abs(py[a] - py[i]) * 184 + min(183, (int)abs(px[a] - px[i]))] + ta[c];\n    cl[c] = clr[c];',
         'int t = dt[abs(py[a] - py[i]) * 184 + min(183, (int)abs(px[a] - px[i]))];\n    w[c] = t + t / 10 * (clr[c] >> 4) + ta[c];\n    cl[c] = clr[c] & 15;'),
        # one path that cannot be mended must not take the weight from all the others
        ('st[3])) / 1048576.0f;\n    if (rate > 0) {', 'st[3])) / 1048576.0f;\n    ws = max(ws, -2.5f);\n    if (rate > 0) {'),
        ('REL = { 20971520, 20934820, 20934820, 10485760 };', 'REL = { 20971520, 10485760, 10485760, 10485760 };'),
    ],
}  # fmt: skip
os.makedirs(out, exist_ok=True)
for name, edits in EDITS.items():
    text = open(os.path.join(src, name), encoding='utf-8', newline='').read().replace('\r\n', '\n')
    for old, new in edits:
        if text.count(old) != 1:
            sys.exit('%s: found %d times and not once: %s' % (name, text.count(old), old[:90]))
        text = text.replace(old, new)
    open(os.path.join(out, name), 'w', encoding='utf-8', newline='\n').write(text)
print('sources written to', out)
