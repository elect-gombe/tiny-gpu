#!/usr/bin/env python3
"""gen.py SEED N: N random C functions of the kind that become instructions of Andes' extension (addresses, bit fields, signs, comparisons with constants, single bits). Compiled twice, once with
-DV=0 and once with -DV=1 and another -march; main.c (-DMAIN) calls both with the same numbers."""
import random, sys
r = random.Random(int(sys.argv[1])); n = int(sys.argv[2]); W = ['int8_t', 'uint8_t', 'int16_t', 'uint16_t', 'int32_t', 'uint32_t']
def e(d):
    if d == 0: return r.choice(['a', 'b', 'c', 'a', 'b', str(r.choice([0, 1, 7, 63, 100, 127, 128, 255, 4096, r.getrandbits(31)])) + 'u'])
    x = lambda: e(d - 1); s = r.randrange(32); k = r.randrange(12)
    if k == 0: return f'({x()} + {x()} * {r.choice([2, 4, 8])}u)'
    if k == 1: w = r.randrange(1, 33 - s); return f'(({x()} >> {s}) & {(1 << w) - 1 & 0xffffffff}u)'
    if k == 2: w = r.randrange(1, 33 - s); return f'(({x()} & {(1 << w) - 1 & 0xffffffff}u) << {s})'
    if k == 3: return f'(uint32_t)({r.choice(W)}){x()}'
    if k == 4: w = r.randrange(1, 33 - s); return f'(uint32_t)((int32_t)({x()} << {32 - w - s}) >> {32 - w})' if w + s < 33 else 'a'
    if k == 5: return f'((uint32_t)({r.choice(W[:4])}){x()} << {r.randrange(24)})'
    if k == 6: return f'({x()} {r.choice("+-^&|")} {x()})'
    if k == 7: return f'({x()} == {r.randrange(140)}u ? {x()} : {x()})'
    if k == 8: return f'({x()} >> {s} & 1 ? {x()} : {x()})'
    if k == 9: return f'(uint32_t)({r.choice(W[:4])})({x()} >> {s})'
    if k == 10: return f'(uint32_t)({r.choice(W[:4])})({x()} << {r.randrange(16)})'
    return f'((uint32_t *)t)[{x()} & 63]' if r.random() < .5 else f'(uint32_t)((int16_t *)t)[{x()} & 127]'
print('#include <stdint.h>\nextern uint32_t t[64];\n#define J(a, b) a##b\n#define K(a, b) J(a, b)\n#define F(x) K(x, V)\ntypedef uint32_t f(uint32_t, uint32_t, uint32_t);\n#ifndef MAIN')
for k in range(n):
    c = [f'b += {e(2)};' if r.random() < .5 else f'if (({r.choice("abc")} {r.choice([">> %d & 1" % r.randrange(32), "== %d" % r.randrange(1, 128), "!= %d" % r.randrange(1, 128)])})) {{ c ^= {e(2)}; t[{k % 64}] += a; }} else c += {r.randrange(99)};' for _ in range(2)]
    print(f'static uint32_t f{k}(uint32_t a, uint32_t b, uint32_t c) {{ for (int i = 0; i < 3; i++) {{ {" ".join(c)} a = {e(3)}; }} return a ^ b + c; }}')
print('f *const F(list)[] = {', ', '.join(f'f{k}' for k in range(n)), '};\n#else')
print('enum { N = %d };\n#include "nds.h"\n#endif' % n)
