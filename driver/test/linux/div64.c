/* SPDX-License-Identifier: MIT */
/* (libgcc's 64-bit divisions: Ubuntu's cross compiler has the library for 64-bit CPUs only) */
typedef unsigned long long U; typedef long long S;
static U dm(U a, U b, U *r) { U q = 0, m = 0; for (int k = 63; k >= 0; k--) { m = m << 1 | (a >> k & 1); if (m >= b) m -= b, q |= 1ull << k; } *r = m; return q; }
U __udivdi3(U a, U b) { U r; return dm(a, b, &r); }
U __umoddi3(U a, U b) { U r; dm(a, b, &r); return r; }
S __divdi3(S a, S b) { U r, q = dm(a < 0 ? -(U)a : a, b < 0 ? -(U)b : b, &r); return (a < 0) != (b < 0) ? -q : q; }
S __moddi3(S a, S b) { U r; dm(a < 0 ? -(U)a : a, b < 0 ? -(U)b : b, &r); return a < 0 ? -r : r; }
float __floatdisf(S a) { return (double)(int)(a >> 32) * 4294967296. + (double)(unsigned)a; }	/* (right to the last bit below 2^53) */
