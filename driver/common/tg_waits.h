/* SPDX-License-Identifier: MIT */
#ifndef TG_WAITS_H
#define TG_WAITS_H
#include <stdbool.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
/* The wait fields of a program (sim/sbann.py). The core does not look which register is still to come from the floats' pipeline or from the memory, the program says it: bits 3:0 (a branch: 11:8)
 * 1:0 at most so many float instructions may still be on their way (3: any number), 4: loads may, 8: a texture may. 0 is always right and slow: what runs is then one instruction at a time.
 * Integer results of 1 cycle are the core's matter. At BNZ, BZ and JOIN it waits for everything itself */
#define TG_REG(f, n) (1ull << (32 * !!(f) + (n)))
struct tg_way { uint64_t f[4], m; bool on; };                  /* registers that float instructions write (the newest first; [3]: all before), and loads; on: is this place reached? */
static inline void tg_meet(struct tg_way *a, const struct tg_way *b) { if (!b->on) return; if (!a->on) { *a = *b; return; } for (int j = 0; j < 4; j++) a->f[j] |= b->f[j]; a->m |= b->m; }
static inline void tg_waits(uint32_t *prog, int n)
{
	enum { FP_, LOAD_, OTHER_, I_MOV = 13, I_CMOV = 12, I_LD = 17, I_ST, I_LDK, I_BNZ, I_BZ, I_JOIN, I_FSAT }; struct tg_way *in = calloc(n + 1, sizeof *in);      /* what comes to an instruction by a BR */
	for (bool ch = true; ch;) {
		struct tg_way a = { .on = true }; ch = false;
		for (int k = 0; k < n; k++) {
			uint32_t lo = prog[2 * k], hi = prog[2 * k + 1]; const int op = lo >> 28, o = lo >> 7 & 31, d = lo >> 23 & 31, s = lo >> 18 & 31, t = lo >> 13 & 31, sub = lo >> 8 & 15; uint64_t rd = 0, wr = 0; int kind = OTHER_;
			if (op == 1) lo &= ~0xF00u; else lo &= ~15u;
			tg_meet(&a, &in[k]); if (!a.on) a = (struct tg_way){ .on = true };
			if (op == 6) {
				const bool im = lo >> 12 & 1, two = (o == I_LD && lo >> 17 & 1) || (o == I_ST && lo >> 27 & 1); kind = o == I_LD ? LOAD_ : OTHER_;
				if (o != I_MOV && o != I_LDK && o != I_JOIN) rd |= TG_REG(lo >> 6 & 1, s);
				if (!im) rd |= TG_REG(lo >> 5 & 1, t) | (two ? TG_REG(lo >> 5 & 1, t + 1) : 0);
				if (o < I_ST || o == I_LDK || o == I_FSAT) wr |= TG_REG(lo >> 4 & 1, d) | (two ? TG_REG(lo >> 4 & 1, d + 1) : 0);
				if (o == I_CMOV) rd |= wr;
			} else if (op == 14 && sub == 4 && hi >> 3 & 7) {    /* a pixel's 4 bytes: integers. SETF: bit 31 stands for its number, LERP8 reads that */
				const int q = hi >> 3 & 7; kind = FP_; rd = TG_REG(0, s) | (q == 2 ? TG_REG(0, t) | 1ull << 31 : 0); wr = q == 1 ? 1ull << 31 : TG_REG(0, d);
			} else if (op == 14) {
				const int q = lo >> 10 & 3; kind = FP_; rd = TG_REG(q != 0, s); wr = TG_REG(q == 1 || q == 2 ? 0 : 1, d);
			} else if (op >= 10 && op <= 12) {
				const bool m = op == 12 && lo >> 11 & 1; kind = FP_; rd = TG_REG(1, s) | (m && lo >> 6 & 1 ? 0 : TG_REG(1, t)); wr = TG_REG(op == 12 && lo >> 5 & 1 ? 0 : 1, d);
			} else if (op == 0) {
				rd = TG_REG(0, s) | TG_REG((sub == 10 || sub == 11) && lo >> 5 & 1, t); if (sub != 2) wr = TG_REG(0, d);
			}
			const uint64_t fix = ~(op == 14 && sub == 4 && hi >> 3 & 7 ? 3ull << 29 : 7ull << 29); rd &= fix; wr &= fix;
			int w = 3; const uint64_t need = kind == FP_ ? rd : rd | wr; for (int j = 3; j >= 0; j--) if (a.f[j] & need) w = j < 2 ? j : 2;
			const bool ld = (rd | (kind == LOAD_ ? 0 : wr)) & a.m; for (int j = w; j < 4 && w < 3; j++) a.f[j] = 0;
			if (ld) a.m = 0;
			lo |= (w | (ld ? 0 : 4) | 8u) << (op == 1 ? 8 : 0); prog[2 * k] = lo;
			if (kind == FP_) a.f[3] |= a.f[2], a.f[2] = a.f[1], a.f[1] = a.f[0], a.f[0] = wr;
			if (kind == LOAD_) a.m |= wr;
			if (op == 6 && o >= I_BNZ && o <= I_JOIN) a = (struct tg_way){ .on = true };
			if (op == 1) { const int l = (lo >> 12 & 3) << 8 | (lo & 255); struct tg_way b = in[l]; tg_meet(&b, &a); if (memcmp(&b, &in[l], sizeof b)) in[l] = b, ch = true; }
			if (op == 15 || op == 1 || (op == 0 && sub == 2)) a.on = false;
		}
	}
	free(in);
}
#undef TG_REG
#endif
