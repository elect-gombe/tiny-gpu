/* SPDX-License-Identifier: MIT */
#ifndef TG_WAITS_H
#define TG_WAITS_H
#include <stdbool.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
/* The wait fields of a program (sim/sbann.py). The core does not look which register is still to come from the floats' pipeline or from the memory, the program says it: bits 3:0 (a branch: 11:8)
 * 1:0 at most so many float instructions may still be on their way (3: any number), 4: loads may, 8: a texture may. 0 is always right and slow: what runs is then one instruction at a time.
 * beside: in a circuit with the unit for functions (mark 29) an FRCP gets ins[35] and does not hold up what follows: bits 1:0 do not count it, bit 3 stands for it as for a texture (no shader from here uses the texture unit).
 * Integer results of 1 cycle are the core's matter. At BNZ, BZ and JOIN it waits for everything itself */
#define TG_REG(f, n) (1ull << (32 * !!(f) + (n)))
struct tg_way { uint64_t f[4], m, r; bool on; };                  /* registers that float instructions write (the newest first; [3]: all before), loads, and an FRCP beside the others; on: is this place reached? */
static inline void tg_meet(struct tg_way *a, const struct tg_way *b) { if (!b->on) return; if (!a->on) { *a = *b; return; } for (int j = 0; j < 4; j++) a->f[j] |= b->f[j]; a->m |= b->m; a->r |= b->r; }
/* The order of the instructions: between two places where branches go or come, the one whose operands are there first, and of those the one with the longest way to the end. After the registers are given; memory instructions keep their order.
 * The times are those of the circuit, a warp's turn comes about every 4th cycle, and one unit for 16 threads makes the reciprocals: the next one of a warp waits about 60 */
struct tg_dep { uint64_t rd, wr; int lat; bool mem, stop; };
static inline struct tg_dep tg_dep(const uint32_t *w)
{
	const uint32_t lo = w[0], hi = w[1]; const int op = lo >> 28, o = lo >> 7 & 31, d = lo >> 23 & 31, s = lo >> 18 & 31, t = lo >> 13 & 31, sub = lo >> 8 & 15; struct tg_dep r = { .lat = 1 };
	if (op == 6 && (o < 20 || o == 23)) {
		const bool im = lo >> 12 & 1, ld = o == 17, st = o == 18, two = (ld && lo >> 17 & 1) || (st && lo >> 27 & 1); r.mem = ld || st; r.lat = ld ? 14 : o == 19 ? 3 : 2;
		if (o != 13 && o != 19) r.rd |= TG_REG(lo >> 6 & 1, s);
		if (!im) r.rd |= TG_REG(lo >> 5 & 1, t) | (two ? TG_REG(lo >> 5 & 1, t + 1) : 0);
		if (!st) r.wr |= TG_REG(lo >> 4 & 1, d) | (two && ld ? TG_REG(lo >> 4 & 1, d + 1) : 0);
		if (o == 12) r.rd |= r.wr;
	} else if (op == 14 && sub == 4 && hi >> 3 & 7) {
		const int q = hi >> 3 & 7; r.rd = TG_REG(0, s) | (q == 2 ? TG_REG(0, t) | 1ull << 31 : 0); r.wr = q == 1 ? 1ull << 31 : TG_REG(0, d); r.lat = 9; if (q == 1) r.stop = true;
	} else if (op == 14) { const int q = lo >> 10 & 3; r.rd = TG_REG(q != 0, s); r.wr = TG_REG(q == 1 || q == 2 ? 0 : 1, d); r.lat = q == 3 ? 20 : 9; }
	else if (op >= 10 && op <= 12) { const bool m = op == 12 && lo >> 11 & 1; r.rd = TG_REG(1, s) | (m && lo >> 6 & 1 ? 0 : TG_REG(1, t)); r.wr = TG_REG(op == 12 && lo >> 5 & 1 ? 0 : 1, d); r.lat = op == 12 ? 11 : 9; }
	else if (op == 0 && (sub == 10 || sub == 11)) { r.rd = TG_REG(0, s) | TG_REG(lo >> 5 & 1, t); r.wr = TG_REG(0, d); r.lat = 2; }
	else r.stop = true;
	return r;
}
static inline void tg_order(uint32_t *prog, int n)
{
	enum { STEP = 4, GAP = 60 }; uint8_t *to = calloc(1025, 1); struct tg_dep *q = malloc(n * sizeof *q + 1); int *h = malloc(4 * n * sizeof *h + 1), *at = h + n, *before = at + n, *free_ = before + n; uint32_t *c = malloc(8 * n + 1);	/* before: how many must still go first; free_: those that may go now */
	for (int k = 0; k < n; k++) {
		const uint32_t lo = prog[2 * k], hi = prog[2 * k + 1]; const int op = lo >> 28, f = lo >> 7 & 31; q[k] = tg_dep(prog + 2 * k);
		if (op == 1) to[(lo >> 12 & 3) << 8 | (lo & 255)] = 1;
		if (op == 6 && f >= 20 && f <= 21) to[hi & 1023] = to[hi >> 16 & 1023] = 1;
	}
	for (int a = 0, b; a < n; a = b) {
		for (b = a; b < n && !q[b].stop && (b == a || !to[b]); b++) ;
		if (b == a) { b++; continue; }
#define TG_MUST(j, k) ((q[j].wr & (q[k].rd | q[k].wr)) | (q[j].rd & q[k].wr) | (uint64_t)(q[j].mem && q[k].mem))
		for (int j = b - 1; j >= a; j--) { int m = q[j].lat; for (int k = j + 1; k < b; k++) if (TG_MUST(j, k)) { const int l = h[k] + (q[j].wr & q[k].rd ? q[j].lat : 1); before[k]++; if (l > m) m = l; } h[j] = m; at[j] = 0; before[j] = 0; }
		int now = 0, nf = 0; for (int k = a; k < b; k++) if (!before[k]) free_[nf++] = k;
		for (int m = a; m < b; m++) {
			int i = 0, best; for (int j = 1; j < nf; j++) {
				const int k = free_[j], g = free_[i], x = at[k] > now ? at[k] : now, y = at[g] > now ? at[g] : now; if (x < y || (x == y && (h[k] > h[g] || (h[k] == h[g] && k < g)))) i = j;
			}
			best = free_[i]; free_[i] = free_[--nf]; if (at[best] > now) now = at[best];
			c[2 * m] = prog[2 * best]; c[2 * m + 1] = prog[2 * best + 1]; at[best] = -1;
			for (int k = best + 1; k < b; k++) if (at[k] >= 0 && TG_MUST(best, k)) { const int l = now + (q[best].wr & q[k].rd ? q[best].lat : 1); if (l > at[k]) at[k] = l; if (!--before[k]) free_[nf++] = k; }
			if (q[best].lat == 20) for (int k = a; k < b; k++) if (at[k] >= 0 && q[k].lat == 20 && at[k] < now + GAP) at[k] = now + GAP;
			now += STEP;
		}
#undef TG_MUST
		memcpy(prog + 2 * a, c + 2 * a, 8 * (b - a));
	}
	free(to); free(q); free(h); free(c);
}
static inline void tg_waits(uint32_t *prog, int n, bool aside)
{
	enum { FP_, LOAD_, OTHER_, I_MOV = 13, I_CMOV = 12, I_LD = 17, I_ST, I_LDK, I_BNZ, I_BZ, I_JOIN, I_FSAT }; struct tg_way *in = calloc(n + 1, sizeof *in);      /* what comes to an instruction by a BR */
	for (bool ch = true; ch;) {
		struct tg_way a = { .on = true }; ch = false;
		for (int k = 0; k < n; k++) {
			uint32_t lo = prog[2 * k], hi = prog[2 * k + 1]; const int op = lo >> 28, o = lo >> 7 & 31, d = lo >> 23 & 31, s = lo >> 18 & 31, t = lo >> 13 & 31, sub = lo >> 8 & 15; uint64_t rd = 0, wr = 0; int kind = OTHER_; bool beside = false;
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
				const int q = lo >> 10 & 3; kind = FP_; beside = q == 3 && aside; if (beside) prog[2 * k + 1] |= 8; rd = TG_REG(q != 0, s); wr = TG_REG(q == 1 || q == 2 ? 0 : 1, d);
			} else if (op >= 10 && op <= 12) {
				const bool m = op == 12 && lo >> 11 & 1; kind = FP_; rd = TG_REG(1, s) | (m && lo >> 6 & 1 ? 0 : TG_REG(1, t)); wr = TG_REG(op == 12 && lo >> 5 & 1 ? 0 : 1, d);
			} else if (op == 0) {
				rd = TG_REG(0, s) | TG_REG((sub == 10 || sub == 11) && lo >> 5 & 1, t); if (sub != 2) wr = TG_REG(0, d);
			}
			const uint64_t fix = ~(op == 14 && sub == 4 && hi >> 3 & 7 ? 3ull << 29 : 7ull << 29); rd &= fix; wr &= fix;
			int w = 3; const uint64_t need = kind == FP_ ? rd : rd | wr; for (int j = 3; j >= 0; j--) if (a.f[j] & need) w = j < 2 ? j : 2;
			const bool ld = (rd | (kind == LOAD_ ? 0 : wr)) & a.m; for (int j = w; j < 4 && w < 3; j++) a.f[j] = 0;
			const bool rc = (rd | wr) & a.r; if (ld) a.m = 0;
			if (rc) a.r = 0;
			lo |= (w | (ld ? 0 : 4) | (rc ? 0 : 8u)) << (op == 1 ? 8 : 0); prog[2 * k] = lo;
			if (beside) a.r |= wr;
			else if (kind == FP_) a.f[3] |= a.f[2], a.f[2] = a.f[1], a.f[1] = a.f[0], a.f[0] = wr;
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
