// SPDX-License-Identifier: MIT
// see tg_model.h
#include <algorithm>
#include <atomic>
#include <cmath>
#include <condition_variable>
#include <cstdio>
#include <cstring>
#include <functional>
#include <map>
#include <memory>
#include <mutex>
#include <string>
#include <thread>
#include <vector>
#include "tg_model.h"

typedef uint32_t u32; typedef uint64_t u64; typedef int64_t i64;
#ifndef TGM_LANES		/* 16: the circuit with one core of 16 threads; the default is only faster on a PC. Programs have to be right with both */
#define TGM_LANES 32
#endif
enum { L = TGM_LANES, MAX = 1024, TW = 128, TH = 32, SLOTS = 8 };		// lanes of a warp; the biggest picture; a worker's piece of it; warps that the core holds
#define LANES for (int l = 0; l < L; l++)
#define ALL_ ((u32)((1ull << L) - 1))
template <class A, class B> static inline A as(B b) { A a; static_assert(sizeof a == sizeof b); memcpy(&a, &b, sizeof a); return a; }

// ---- the core's numbers
static inline u32 flush(u32 b) { return b & 0x7F800000 ? b : b & 0x80000000; }
static inline double num(u32 b) { return (double)as<float>(flush(b & 0xFFFFFFC0)); }
static inline u32 once(double x)						// to 18 bits, to the nearest, even at a tie; no subnormal numbers
{
	u64 b = as<u64>(x); b = (b + 0x3FFFFFFFFull + (b >> 35 & 1)) & ~0x7FFFFFFFFull;
	return flush(as<u32>((float)as<double>(b)));
}
static inline u32 cut(u32 b) { return b & 0xFFFFFFC0; }
static inline u32 to_i16(u32 b) { b = cut(b); float f = as<float>(b); f = f == f ? f : 0; f = f < 32767.f ? f : 32767.f; f = f > -32768.f ? f : -32768.f; return (u32)(int)f & 0xFFFF; }
static inline u32 to_field(u32 b, u32 k)				// FMAI, FMULI, FCVTI with a field: a pixel's bits there, cut to what fits
{
	static const struct { int top, at; } t[7] = { {}, { 31, 0 }, { 63, 5 }, { 31, 11 }, { 255, 0 }, { 255, 8 }, { 65535, 0 } };
	if (!k) return to_i16(b);
	float f = as<float>(cut(b)); f = f > 0 ? f : 0; return (u32)(f < (float)t[k].top ? (int)f : t[k].top) << t[k].at;
}
static inline u32 from_field(u32 v, u32 k) { return !k ? v & 0xFFFF : k == 1 ? v & 31 : k == 2 ? v >> 5 & 63 : k == 3 ? v >> 11 & 31 : v >> 8 * (k - 4) & 255; }
// a pixel of 4 bytes at once
static inline u32 lerp8(u32 a, u32 b, u32 f) { u32 r = 0; for (int k = 0; k < 32; k += 8) r |= (((a >> k & 255) * (256 - f) + (b >> k & 255) * f + 128) >> 8 & 255) << k; return r; }
static inline u32 swap_rb(u32 a) { return (a & 0xFF00FF00) | (a >> 16 & 255) | (a & 255) << 16; }
static inline u32 pk565(u32 a) { return ((a & 255) * 249 + 1014) >> 11 | ((a >> 8 & 255) * 253 + 505) >> 10 << 5 | ((a >> 16 & 255) * 249 + 1014) >> 11 << 11; }
static inline u32 up565(u32 a) { return ((a & 31) * 527 + 23) >> 6 | ((a >> 5 & 63) * 259 + 33) >> 6 << 8 | ((a >> 11 & 31) * 527 + 23) >> 6 << 16 | 0xFF000000; }
static inline int32_t order(u32 b) { int32_t m = b & 0x7FFFFFFF; return (int32_t)b < 0 ? -m : m; }
#include "sfu_model.h"
static int RCP[128];
static u32 frcp(u32 x)								// src/frcp.sv: a table and one step of Newton's
{
	i64 b = x, s = b & 0x80000000, e = b >> 23 & 255, f = b >> 6 & 0x1FFFF, m = 1 << 17 | f, r = RCP[f >> 10];
	i64 v = (r << 24) + r * (((i64)(1 << 27) - m * r) >> 3), g = (v >> 16) + (v >> 15 & 1), o = g >> 18; g >>= o; i64 q = 253 - e + o;
	if (e == 255 && f) return 0x7FC00000;
	return (u32)((e == 0 ? 0x7F800000 : e == 255 ? 0 : q <= 0 ? 0 : q >= 255 ? 0x7F800000 : (q << 23 | (g & 0x1FFFF) << 6)) | s);
}

// ---- programs
enum Op : uint8_t { ADD, SUB, AND, OR, XOR, SHL, SHR, MUL, MULHU, CEQ, CLT, CLTU, CMOV, MOV, FEQ, FLT_, FLE, LD, ST, LDK, BNZ, BZ, JOIN, FSAT,
	FADD, FSUB, FMUL, FRCP, FCVTU, FCVTS, FCVTI, FMULI, FMA, FMAC, FMAI, EMIT, TEX, TEXL, TEXLF, SHADE, SETF, LERP8, PK565, UP565, MIN16, MAX16, BR, EXIT, VOTE, BRALL, BAD };
struct Ins { Op op; uint8_t d, s, t; bool fd, fs, ft, im, two; u32 n; uint16_t l, j; };	// two: LD2, ST2
static Ins decode(u64 w)
{
	u32 lo = (u32)w, n = w >> 32, c = lo >> 28; Ins i = {}; i.d = lo >> 23 & 31; i.s = lo >> 18 & 31; i.t = lo >> 13 & 31; i.op = BAD; i.n = n;
	if (c == 1) { if ((lo >> 25 & 7) == 7 || (lo >> 25 & 7) == 1) i.op = (lo >> 25 & 7) == 7 ? BR : BRALL, i.l = (lo >> 12 & 3) << 8 | (lo & 255); return i; }
	lo &= ~15u;								// (the wait field)
	u32 k = lo & 0x1FF0;
	if (c == 15) i.op = EXIT;
	else if (c == 2 && i.t == 31) i.op = VOTE;
	else if (c == 0) {
		if ((k & ~16u) == 0x1200) i.op = EMIT, i.im = k >> 4 & 1;
		else i.op = k == 0x100 ? TEX : k == 0x1100 ? TEXL : k == 0x1140 ? TEXLF : k == 0xC00 ? SHADE : k == 0xA00 ? MIN16 : k == 0xB00 ? MAX16 : BAD;
	} else if (c == 12 && (lo & 0x1860) >= 0x1800) {
		i.op = (lo & 0x60) == 0 ? FMA : (lo & 0x60) == 0x40 ? FMAC : (lo & 0x60) == 0x20 ? FMAI : BAD; i.n = (lo >> 7 & 15) | (lo >> 4 & 1) << 4 | (n & 32); i.l = i.op == FMAI ? n & 7 : 0; i.fd = i.op != FMAI; i.fs = i.ft = true;
	} else if (c == 10 && k == 0x1000) i.op = FADD, i.fd = true;
	else if (c == 11 && k == 0x1000) i.op = FSUB, i.fd = true;
	else if (c == 12 && k == 0x1000) i.op = FMUL, i.fd = true;
	else if (c == 12 && k == 0x1020) i.op = FMULI, i.l = n & 7;
	else if (c == 14 && k == 0x1400 && n >> 3 & 7) i.op = (n >> 3 & 7) < 5 ? (Op)(SETF + (n >> 3 & 7) - 1) : BAD, i.l = i.op == SETF ? n & 7 : n >> 6 & 1;	// (R31 is named by SETF, nothing is written)
	else if (c == 14) i.op = k == 0x1C00 ? FRCP : k == 0x1200 ? FCVTU : k == 0x1000 ? FCVTS : k == 0x1400 ? FCVTI : BAD, i.fd = i.op != FCVTI, i.l = i.op == FCVTU || i.op == FCVTI || i.op == FRCP ? n & 7 : 0;
	else if (c == 6) {
		u32 o = lo >> 7 & 31; i.op = o <= FSAT ? (Op)o : BAD; i.im = lo >> 12 & 1; i.fs = lo >> 6 & 1; i.ft = lo >> 5 & 1; i.fd = lo >> 4 & 1; i.l = n & 1023; i.j = n >> 16 & 1023;
	}
	// TGM_HAS: which of the newer instructions the circuit has (1: FSAT and fields, 2: SETF .. UP565, 4: LD2, 8: ST2; 32: MULHU, which no circuit for the board has; not set: 15). One that it lacks is a mistake here, as it would be there
	static const int has = getenv("TGM_HAS") ? atoi(getenv("TGM_HAS")) : 15;
	if ((i.op == LD && i.im && lo >> 17 & 1) || (i.op == ST && lo >> 27 & 1)) { i.two = true; if (!(has & (i.op == LD ? 4 : 8)) || ((i.op == LD ? i.d : i.t) & 1)) i.op = BAD; }
	bool field = i.op == FSAT || (i.l && (i.op == FMAI || i.op == FMULI || i.op == FCVTI || i.op == FCVTU));
	if ((!(has & 1) && field) || (!(has & 2) && i.op >= SETF && i.op <= UP565) || (!(has & 32) && i.op == MULHU)) i.op = BAD;
	return i;
}
struct Prog { std::vector<Ins> i; };

struct Tri { u32 t[28]; int ox, oy, x0, x1, y0, y1; i64 e[3], a[3], b[3]; int zmin; };		// numbers, first corner, box, edges

struct tgm {
	u32 *m; u32 words; int ma; int nw; struct tgm_stats st = {}; std::string err; std::mutex em;
	u32 reg[32] = {}, uni[16] = {}, tab[64] = {}, cfk = 0, pbase = 0; bool done = false, tabbed = false; std::map<u32, std::unique_ptr<Prog>> progs;
	std::vector<uint16_t> zb = std::vector<uint16_t>(MAX * MAX), cb = std::vector<uint16_t>(MAX * MAX);
	// the chip's own memories (dmem_mb.sv): slots of 16 words, how each was finished (0: not yet, 16 | the lower bits of the store to half word 25); 1024 vertices of 8 half words
	enum { NSLOT = 2048 }; std::vector<u32> sm = std::vector<u32>(NSLOT * 16); std::vector<uint8_t> ends = std::vector<uint8_t>(NSLOT); std::vector<uint16_t> vm = std::vector<uint16_t>(8192, 0x5A5A);
	// workers
	std::vector<std::thread> th; std::mutex mx; std::condition_variable go, fin; std::function<void(int, int)> job; std::atomic<int> next{0}; int total = 0, left = 0; u64 turn = 0; bool quit = false;

	void fail(const char *f, u32 a, u32 b) { char s[200]; snprintf(s, sizeof s, f, a, b); std::lock_guard<std::mutex> g(em); if (err.empty()) err = s; }
	void work(int id) { for (int k; (k = next++) < total;) job(k, id); }
	void loop(int id)
	{
		u64 seen = 0;
		for (;;) {
			{ std::unique_lock<std::mutex> g(mx); go.wait(g, [&] { return quit || turn != seen; }); if (quit) return; seen = turn; }
			work(id);
			{ std::lock_guard<std::mutex> g(mx); if (!--left) fin.notify_one(); }
		}
	}
	void all(int n, std::function<void(int, int)> f)			// f(k, worker) for k = 0 .. n - 1
	{
		if (n <= 1 || nw == 1) { for (int k = 0; k < n; k++) f(k, 0); return; }
		{ std::lock_guard<std::mutex> g(mx); job = f; next = 0; total = n; left = nw - 1; turn++; }
		go.notify_all(); work(0); std::unique_lock<std::mutex> g(mx); fin.wait(g, [&] { return !left; });
	}
	const Prog *prog(u32 at)
	{
		auto &p = progs[at];
		if (!p) { p.reset(new Prog); p->i.resize(1024); for (u32 k = 0; k < 1024; k++) p->i[k] = decode((u64)m[(at + 2 * k + 1) % words] << 32 | m[(at + 2 * k) % words]); }
		return p.get();
	}
	void launch(u32 at); void pass(u32 tiles = 0xF0F0, bool keep = false, bool deep = false, bool out = true); void records(u32 to, u32 n);
};

// 16 in TGM_HAS: F registers keep all 32 bits (the circuit's FALL); the FP unit takes the lowest 6 for 0 all the same
static const bool keeps = getenv("TGM_HAS") && atoi(getenv("TGM_HAS")) & 16; static const u32 LOW = keeps ? ~0u : 0xFFFFFFC0;
struct alignas(64) Vec { u32 v[L]; };
struct Warp {
	tgm *g; const Prog *p; const u32 *uni, *rb; u32 slots = 0, step = 1;	/* of this launch; from one lane to the next */ alignas(64) Vec R[32], F[32], T[28]; Vec col, dep, f8 = {}; u32 am; bool out; u64 count = 0;

	Vec C(u32 k) const { if (k < 16) return T[k]; if (k >= 32) return T[(k - 16) % 28]; Vec v; LANES v.v[l] = uni[k - 16]; return v; }
	bool where(u32 a, u32 &w) const						// an address in 16-bit words -> a word of the memory
	{
		u32 top = 2u << g->ma; a &= 2 * top - 1;
		if (a & top) w = (a & (top - 1)) >> 1; else if (a & 0x400000) w = (a & 0x3FFFFF) >> 1; else w = (rb ? rb[a >> 16 & 3] : 0) + ((a & 0xFFFF) >> 1);
		if (rb && !(a & (2 * top - 1) & (top | 0x400000)) && ((a >> 16 & 3) == 2 || (a >> 15 & 7) == 7)) return false;	// (the shared memory, and the y table's place in the vertex memory: not in this model)
		return !(a & 1) && w < g->words && (rb || a & (top | 0x400000));
	}
	// the address is one of the chip's own memories: it is done here
	bool shared(u32 a) const { return rb && !(a & (2u << g->ma | 0x400000)) && (a >> 16 & 3) == 2; }
	bool vertex(u32 a) const { return rb && !(a & (2u << g->ma | 0x400000)) && (a >> 15 & 7) == 1; }
	void pattern(const Vec &s, u32 n, u32 pc, bool w)			// four lanes go together: the same word, slots next to each other (or every other one)
	{
		for (int b = 0; b < L; b += 4) {
			u32 on = am >> b & 15, a0 = (s.v[b] + n) & 0xFFFF; if (!on) continue;
			for (int l = 0; l < 4; l++) if (on >> l & 1) {
				u32 a = (s.v[b + l] + n) & 0xFFFF, k = a >> 5;
				if (!(on & 1) || (a & 31) != (a0 & 31) || k != (a0 >> 5) + l * step) { g->fail("instruction %u: the lanes of the shared memory do not go together (%05x)", pc, a); return; }
				if (k >= slots) { g->fail("instruction %u: slot %u is not this launch's", pc, k); return; }
				if (g->ends[k]) { g->fail("instruction %u: slot %u is used after its last store", pc, k); return; }
				if (a & 1 && (!w || (a & 31) != 25 || k % step)) { g->fail("instruction %u: half word %u of a slot", pc, a & 31); return; }
			}
		}
	}
	void run(u32 mask)
	{
		struct Lv { bool cw; u32 am; int cj; u32 wm; int wp; } lv[16]; int n = 0, cj = -1; bool cw = false, all = false; u32 pc = 0; am = mask; out = false; Vec m{}; u32 have = ~am;

		for (u32 steps = 0;; steps++) {
			if (steps > 20000000 || pc >= 1024) { g->fail("a program does not end (instruction %u)", pc, 0); return; }
			const Ins &i = p->i[pc]; count++;
			if (have != am) { LANES m.v[l] = 0u - (am >> l & 1); have = am; }
			const Vec &s = i.fs ? F[i.s] : R[i.s]; Vec tn, r; const Vec *tp = i.ft ? &F[i.t] : &R[i.t]; bool c = true;	// c: into an F register the low bits get lost
			if (i.im && i.op <= FLE) { LANES tn.v[l] = i.n; tp = &tn; }
			const Vec &t = *tp; pc++;
#define E(o, x) case o: LANES r.v[l] = (x); break;
#define S s.v[l]
#define U t.v[l]
			switch (i.op) {
			E(ADD, S + U) E(SUB, S - U) E(AND, S & U) E(OR, S | U) E(XOR, S ^ U) E(SHL, S << (U & 31)) E(SHR, S >> (U & 31)) E(MUL, S * U) E(MULHU, (u32)((u64)S * U >> 32))
			E(CEQ, S == U) E(CLT, (int32_t)S < (int32_t)U) E(CLTU, S < U) E(FEQ, order(S) == order(U)) E(FLT_, order(S) < order(U)) E(FLE, order(S) <= order(U)) E(MOV, U)
			case CMOV: { Vec &d = i.fd ? F[i.d] : R[i.d]; u32 k = i.fd ? LOW : ~0u; LANES { u32 q = m.v[l] & (0u - (S & 1)); d.v[l] = (d.v[l] & ~q) | (U & k & q); } continue; }
			case LDK: r = C(i.im ? i.n : 0); break;
			case LD: LANES r.v[l] = 0;
				if (i.two) {					// both words of 8 bytes, the one at the address first
					Vec *d = i.fd ? F + i.d : R + i.d; u32 k = i.fd ? LOW : ~0u, at[L];
					for (u32 a = am; a; a &= a - 1) { int l = __builtin_ctz(a); if (shared(S + i.n) || vertex(S + i.n) || !where(S + i.n, at[l])) { g->fail("instruction %u: LD2 at %08x", pc - 1, S + i.n); return; } }
					for (u32 a = am; a; a &= a - 1) { int l = __builtin_ctz(a); d[0].v[l] = g->m[at[l]] & k; d[1].v[l] = g->m[at[l] ^ 1] & k; }
					continue;
				}
				if (int l0 = __builtin_ctz(am | 1u << (L - 1)); shared(s.v[l0] + i.n)) { pattern(s, i.n, pc - 1, false); for (u32 a = am; a; a &= a - 1) { int l = __builtin_ctz(a); if (shared(S + i.n)) r.v[l] = g->sm[(S + i.n) >> 1 & 32767]; else g->fail("instruction %u: a load of two memories (%08x)", pc - 1, S + i.n); } break; }
				for (u32 a = am; a; a &= a - 1) { int l = __builtin_ctz(a); u32 w; if (vertex(S + i.n)) r.v[l] = g->vm[(S + i.n) & 8191] | 0x5A5A0000; else if (where(S + i.n, w)) r.v[l] = g->m[w]; else g->fail("instruction %u reads at %08x", pc - 1, S + i.n); }
				break;
			case ST: if (i.two) {
					const Vec *v = i.ft ? F + i.t : R + i.t;
					for (u32 a = am; a; a &= a - 1) { int l = __builtin_ctz(a); u32 w; if (shared(S + i.n) || vertex(S + i.n) || !where(S + i.n, w)) { g->fail("instruction %u: ST2 at %08x", pc - 1, S + i.n); return; } g->m[w] = v[0].v[l]; g->m[w ^ 1] = v[1].v[l]; }
					continue;
				}
				if (int l0 = __builtin_ctz(am | 1u << (L - 1)); shared(s.v[l0] + i.n)) {
					pattern(s, i.n, pc - 1, true);
					for (u32 a = am; a; a &= a - 1) {
						int l = __builtin_ctz(a); u32 q = S + i.n, v = i.ft ? F[i.t].v[l] : R[i.t].v[l]; u32 &w = g->sm[q >> 1 & 32767];
						if (!shared(q)) { g->fail("instruction %u: a store to two memories (%08x)", pc - 1, q); break; }
						if (q & 1) w = (w & 0xFFFF0000) | v >> 16, g->ends[q >> 5 & 2047] = 16 | (v & 15); else w = v;		// (half word 25: nothing is stored there, the upper half goes to 24)
					}
					continue;
				}
				for (u32 a = am; a; a &= a - 1) { int l = __builtin_ctz(a); u32 w; if (vertex(S + i.n)) g->vm[(S + i.n) & 8191] = (uint16_t)(i.ft ? F[i.t].v[l] : R[i.t].v[l]); else if (where(S + i.n, w)) g->m[w] = i.ft ? F[i.t].v[l] : R[i.t].v[l]; else g->fail("instruction %u writes at %08x", pc - 1, S + i.n); }
				continue;
			case BNZ: case BZ: {
				u32 y = 0; LANES y |= (S & 1) << l; if (i.op == BZ) y = ~y;
				u32 a = am & y, b = am & ~y; int l = i.l, j = i.j; bool two = a && b, keep = l != j && (int)pc != j, more = two && (cj != j || (keep && cw)); int nx = pc;
				if (a && !(two && l == j)) pc = l;
				if (two) {
					if (more) { if (n == 16) { g->fail("more than 16 levels at instruction %u", nx - 1, 0); return; } lv[n++] = Lv{ cw, am, cj, 0, 0 }; }
					if (keep) { lv[n - 1].wm = b; lv[n - 1].wp = nx; }
					am = l == j ? b : a; cj = j; cw = keep || (cw && !more);
				}
				continue; }
			case JOIN:
				if (cj != (int)pc - 1) continue;
				if (cw) { am = lv[n - 1].wm; pc = lv[n - 1].wp; cw = false; }
				else { Lv q = lv[--n]; int at = pc - 1; cw = q.cw; am = q.am; cj = q.cj; pc = cj == at ? at : at + 1; }
				continue;
			case BR: pc = i.l; continue;
			case VOTE: { if (cj >= 0) g->fail("instruction %u: a vote while threads wait", pc - 1, 0); u32 y = 0; LANES y |= (R[i.s].v[l] >> 15 & 1) << l; all = !(am & ~y); continue; }
			case BRALL: if (all) pc = i.l; continue;
#define FF(z) F[z].v[l]
			E(FADD, once(num(FF(i.s)) + num(FF(i.t)))) E(FSUB, once(num(FF(i.s)) - num(FF(i.t)))) E(FMUL, once(num(FF(i.s)) * num(FF(i.t)))) E(FRCP, i.l ? sfu(i.l, FF(i.s)) : frcp(FF(i.s)))
			E(FCVTU, as<u32>((float)(int)from_field(R[i.s].v[l], i.l))) E(FCVTS, as<u32>((float)(int16_t)R[i.s].v[l])) E(FCVTI, to_field(FF(i.s), i.l)) E(FMULI, to_field(once(num(FF(i.s)) * num(FF(i.t))), i.l))
			E(FSAT, order(FF(i.s)) <= 0 || (FF(i.s) & 0x7FFFFFFF) > 0x7F800000 ? 0 : order(FF(i.s)) >= 0x3F800000 ? 0x3F800000 : FF(i.s))
			case FMA: { Vec k = C(i.n); LANES r.v[l] = once(num(once(num(FF(i.s)) * num(cut(k.v[l])))) + num(FF(i.t))); break; }
			case FMAI: { Vec k = C(i.n); LANES r.v[l] = to_field(once(num(once(num(FF(i.s)) * num(cut(k.v[l])))) + num(FF(i.t))), i.l); break; }
			case FMAC: { Vec k = C(i.n), q = C(i.n - 1); LANES r.v[l] = once(num(once(num(FF(i.s)) * num(cut(k.v[l])))) + num(cut(q.v[l]))); break; }
			case SETF: for (u32 a = am; a; a &= a - 1) { int l = __builtin_ctz(a); u32 v = R[i.s].v[l]; if (i.l & 4) v = v >> 8 * (i.l & 3) & 255, v += v >> 7; f8.v[l] = v & 511; if (f8.v[l] > 256) g->fail("instruction %u: SETF %u", pc - 1, f8.v[l]); } continue;
			E(LERP8, lerp8(R[i.s].v[l], i.l ? 0 : R[i.t].v[l], f8.v[l])) E(PK565, pk565(i.l ? swap_rb(R[i.s].v[l]) : R[i.s].v[l])) E(UP565, i.l ? swap_rb(up565(R[i.s].v[l])) : up565(R[i.s].v[l]))
			case EMIT: col = R[i.s]; LANES dep.v[l] = (R[i.t].v[l] ^ (i.im ? 0x8000 : 0)) & 0xFFFF; if (am != mask) g->fail("instruction %u: a pixel's end while others wait", pc - 1, 0); out = true; return;
			case EXIT: if (cj >= 0) g->fail("instruction %u: EXIT while threads wait", pc - 1, 0); return;
			E(SHADE, (R[i.t].v[l] & 0x8000 ? R[i.s].v[l] - (((R[i.s].v[l] & 0xFFFF) >> 2 & 0x39E7) + ((R[i.s].v[l] & 0xFFFF) >> 3 & 0x00E3)) : R[i.s].v[l]))
			case MIN16: case MAX16: LANES { u32 x = R[i.s].v[l], y = R[i.t].v[l]; bool q = (int16_t)x < (int16_t)y; r.v[l] = ((q == (i.op == MIN16) ? x : y) & 0xFFFF) | (x & y & 0xFFFF0000); } break;
			case TEX: case TEXL: case TEXLF: {
				u32 lw = g->reg[27] & 15, lh = g->reg[27] >> 4 & 15, mw = (1u << lw) - 1, mh = (1u << lh) - 1; const u32 *b = g->m + (g->reg[26] % g->words);
				auto fix = [](u32 b, u32 lg) { double z = num(b); if (!(std::abs(z) < 1e300)) z = 0; return (((u32)(i64)std::fmod(std::nearbyint(z * (16 << lg)), 16384.) - 8) & 16383) << 4; };	// (TEX.LF: 1.0 is the whole side)
				auto tx = [&](u32 x, u32 y) { x &= mw; y &= mh; u32 h = (((y >> 3) << (lw - 3)) + (x >> 3)) * 64 + (y & 7) * 8 + (x & 7); return b[h >> 1] >> (h & 1 ? 16 : 0) & 0xFFFF; };
				LANES {
					u32 u = i.op == TEXLF ? fix(FF(i.s), lw) : R[i.s].v[l] & 0xFFFF, v = i.op == TEXLF ? fix(FF(i.t), lh) : R[i.t].v[l] & 0xFFFF, x = u >> 8, y = v >> 8;
					if (i.op == TEX) { r.v[l] = tx(x, y); continue; }
					u32 fx = u >> 4 & 15, fy = v >> 4 & 15, q[4] = { tx(x, y), tx(x + 1, y), tx(x, y + 1), tx(x + 1, y + 1) }, k[4] = { (16 - fx) * (16 - fy), fx * (16 - fy), (16 - fx) * fy, fx * fy }, o = 0;
					for (auto [at, ones] : { std::pair<u32, u32>{ 11, 31 }, { 5, 63 }, { 0, 31 } }) { u32 a = 128; for (int j = 0; j < 4; j++) a += (q[j] >> at & ones) * k[j]; o |= (a >> 8) << at; }
					r.v[l] = o;
				}
				break; }
			default: g->fail("instruction %u is unknown: %08x", pc - 1, 0); return;
			}
			if (i.op == LDK && i.im && i.n >= 48) { g->fail("instruction %u: no constant %u", pc - 1, i.n); return; }
			if (i.fd) { Vec &d = F[i.d]; u32 k = c ? LOW : ~0u; LANES d.v[l] = (d.v[l] & ~m.v[l]) | (r.v[l] & k & m.v[l]); }
			else { Vec &d = R[i.d]; LANES d.v[l] = (d.v[l] & ~m.v[l]) | (r.v[l] & m.v[l]); }
#undef E
#undef S
#undef U
#undef FF
		}
	}
};

void tgm::launch(u32 at)
{
	u64 ran[SLOTS] = {}, wn = 0;

	for (;;) {
		if (at + 24 > words) { fail("a launch's descriptor at word %x", at, 0); return; }
		const u32 *d = m + at;
		if (d[0] & 4) {							// a pass
			if (at + 32 > words) { fail("a pass's words at %x", at, 0); return; }
			static const uint8_t to[8] = { 0, 0x1a, 0x1b, 0x17, 2, 0x1c, 0x1d, 0x1f }; const int more = d[0] >> 8 & 15; u32 id[16]; bool end = d[0] & 1;
			if (at + 32 * (more + 1) > words) { fail("a group's words at %x", at, 0); return; }
			for (int g = 0; g <= more; g++, at += 32) {			// a group: the colours and depths stay, the memory gets them at its end (so a program that reads the picture finds the old one)
				d = m + at;
				for (int j = 0; j < 8; j++) if (!g || (j < 3 || j > 5)) reg[to[j]] = d[8 + j];
				id[g] = d[6] << 4 | (d[7] >> 20 & 15); for (int j = 0; j < g; j++) if ((id[j] >> 4 == id[g] >> 4) != ((id[j] & 15) == (id[g] & 15))) fail("a group: the programs' numbers do not fit (pass %u)", g, 0);
				memcpy(uni, d + 16, sizeof uni); pbase = d[6] % words; reg[24] = 0; reg[1] = (d[1] & 0xFFFF0000) | 0x10; pass(more ? d[7] & 0xFFFF : 0xF0F0, g, g && !(d[7] >> 16 & 1), g == more);
			}
			if (end) break;
			continue;
		}
		u32 n = d[1] & 0x3FF, ent = d[1] >> 16 & 0x1FFF, half = d[1] >> 31, pairs = ent && d[4]; u32 rb[4] = { d[2], d[3], d[4], d[5] }, un[16] = {}, w = (n + L - 1) / L; const Prog *p = prog(d[6] % words);
		if (ent) {							// its list comes into the shared memory
			u32 step = half ? 2 : 1, from = d[3] + 8, len = ent / step * 8;
			if (d[1] >> 29 & 3 || (pairs && !half) || (half && !pairs) || ent != (pairs ? 2 * n : n) || ent > NSLOT || ent % 8) { fail("a launch's list: %x, records at %x (not in this model)", d[1], d[4]); return; }
			from &= (1u << ma) - 1; if (from & 31 || from + len > words) { fail("a list at word %x", from, 0); return; }
			std::fill_n(sm.begin(), 16 * ent, 0xDEADBEEF); std::fill_n(ends.begin(), ent, 0);
			for (u32 k = 0; k < ent; k += step) memcpy(&sm[16 * k], m + from + 8 * (k / step), 32);
		}
		if (d[0] & 2) memcpy(un, d + 8, sizeof un);
		all(w, [&](int k, int id) {
			static thread_local std::unique_ptr<Warp> own; if (!own) own.reset(new Warp()); Warp &x = *own; x.g = this; x.p = p; x.uni = un; x.rb = rb; x.count = 0; x.slots = ent; x.step = pairs ? 2 : 1;
			LANES x.R[29].v[l] = k, x.R[30].v[l] = L | (u32)(id * L) << 16, x.R[31].v[l] = l;
			u32 left_ = n - k * L; x.run(left_ >= L ? ALL_ : (1u << left_) - 1); ran[id] += x.count;
		});
		wn += w; st.launches++;
		if (pairs) records(d[4], n);
		else for (u32 k = 0; k < ent; k++) if ((ends[k] & 3) != 2) { fail("slot %u is not given back (%x): the GPU hangs", k, ends[k]); break; }
		if (d[0] & 1) break;
		at += d[0] & 2 ? 24 : 8;
	}
	st.warps += wn; for (u64 r : ran) st.instructions += r;
	done = true;
}

void tgm::records(u32 to, u32 n)						// what a launch of pairs has left goes out, four at a time with as many words as the longest of them has
{
	if ((u64)to + 32ull * n > words || to & 7) { fail("records at word %x", to, 0); return; }
	for (u32 k = 0; k < n; k += 4) {
		bool all8 = true, all24 = true;
		for (u32 j = k; j < k + 4 && j < n; j++) {
			u32 f = ends[2 * j], kind = f >> 2 & 3;
			if (!(f & 3)) { fail("the record of pair %u is not finished: the GPU hangs", j, 0); return; }
			if (f & 1 && (sm[32 * j + 12] >> 18 & 3) != kind && !(sm[32 * j + 12] >> 16 == 0xDEAD)) fail("pair %u: its last store says another kind than its word 12 (%x)", j, sm[32 * j + 12]);
			all8 &= kind > 1; all24 &= kind > 0;
		}
		for (u32 j = k; j < k + 4 && j < n; j++) if (ends[2 * j] & 1) memcpy(m + to + 32 * j + (all8 ? 8 : 0), &sm[32 * j + (all8 ? 8 : 0)], all8 ? 32 : all24 ? 96 : 128);
	}
}

// tiles: what it may reach; keep: the colours of the pass before it stay; deep: its depths too; out: into the memory (the last one of a group)
void tgm::pass(u32 tiles, bool keep, bool deep, bool out)
{
	bool big = reg[0] >> 5 & 1; u32 n = reg[1] >> 16 >> big, rec = reg[29], yt = reg[31], fb = reg[28]; const Prog *p = prog(pbase); std::vector<Tri> tri; 
	const int W = (reg[2] & 15) * 64 + 64, H = (reg[2] >> 4 & 15) * 64 + (reg[2] >> 8 & 63) + 1, NX = (W + TW - 1) / TW, NY = (H + TH - 1) / TH; std::vector<std::vector<int>> bin(NX * NY);

	if ((u64)fb + 512 * H > words || (u64)rec + (u64)n * (32 << big) > words || (u64)yt + (n << big) > words) { fail("a pass outside the memory (frame %x, records %x)", fb, rec); return; }
	for (u32 k = 0; k < n; k++) {
		const u32 *r = m + rec + k * (32 << big); u32 yw = m[yt + (k << big)], kind = yw & 3, lng[32];
		if (yw == 0x80007FFF) continue;
		if (kind && !big) {						// a short record -> the long one
			const u32 *t = tab + 16 * kind;
			if (!tabbed) { fail("a short record, but no table", 0, 0); return; }
			if ((r[12] >> 18 & 3) != kind) { fail("pair %u: the y table and the record do not say the same kind (%x)", k, r[12]); continue; }
			memset(lng, 0, sizeof lng); lng[12] = r[12];
			if (kind == 1) { memcpy(lng, r, 36); memcpy(lng + 13, r + 13, 44); lng[24] = r[9]; lng[25] = r[10]; for (int j = 9; j < 12; j++) lng[j] = lng[j == 11 ? 29 : 17 + j] = t[j]; }
			else {
				lng[0] = lng[17] = r[8]; lng[1] = (r[9] & 0xFFFF0000) | 0x8000; lng[2] = r[9] << 16 | 0x8000; lng[18] = (r[10] & 0xFFFF0000) | 0x8000; lng[19] = r[10] << 16 | 0x8000;
				lng[13] = r[11]; lng[14] = r[14]; lng[15] = r[15]; lng[16] = r[13]; for (int j = 3; j < 12; j++) lng[j] = lng[j == 11 ? 29 : 17 + j] = t[j];
			}
			r = lng;
		}
		for (int t = 0; t < 2; t++) {
			int v[3] = { 0, t + 1, t + 2 }; if (t && r[16] == r[13]) break;
			if (r[12] >> (31 - t) & 1) std::swap(v[1], v[2]);
			int x[3], y[3]; Tri q; memset(&q, 0, sizeof q);
			for (int j = 0; j < 3; j++) x[j] = (int16_t)r[13 + v[j]], y[j] = (int16_t)(r[13 + v[j]] >> 16);
			q.y0 = std::max(0, (std::min({ y[0], y[1], y[2] }) + 7) >> 4); q.y1 = std::min(H - 1, (std::max({ y[0], y[1], y[2] }) - 8) >> 4);
			q.x0 = std::max(0, (std::min({ x[0], x[1], x[2] }) + 7) >> 4); q.x1 = std::min(W - 1, (std::max({ x[0], x[1], x[2] }) - 8) >> 4);
			if (q.y0 > q.y1 || q.x0 > q.x1) continue;
			q.x0 &= ~1; q.y0 &= ~1; q.ox = x[0]; q.oy = y[0]; q.zmin = (int16_t)r[12] + 32768;
			for (int i = 0; i < 3; i++) {
				int j = (i + 1) % 3; i64 A = y[i] - y[j], B = x[j] - x[i]; bool tl = A > 0 || (A == 0 && B > 0);
				q.a[i] = A * 16; q.b[i] = B * 16; q.e[i] = A * (8 - x[i]) + B * (8 - y[i]) - !tl;			// (at the pixel 0, 0)
			}
			for (int j = 0; j < (big ? 28 : 12); j++) q.t[j] = r[j > 11 ? 20 + 16 * t + j : !t ? j : j == 11 ? 29 : 17 + j];
			for (int b = q.y0 / TH; b <= q.y1 / TH; b++) for (int a = q.x0 / TW; a <= q.x1 / TW; a++) bin[b * NX + a].push_back(tri.size());
			tri.push_back(q);
		}
	}
	u32 used = 0; bool ends = false;						// the numbers of a triangle that the program looks at
	for (const Ins &i : p->i) {
		auto k = [&](u32 c) { if (c < 16) used |= 1u << c; else if (c >= 32 && c < 44) used |= 1u << (c - 16); };
		if (i.op == LDK || (i.op >= FMA && i.op <= FMAI)) { k(i.n); if (i.op == FMAC) k(i.n - 1); }
		if (i.op == BAD && ends) break;
		ends |= i.op == EMIT;
	}
	std::atomic<u64> ran{0}, wn{0}, px{0}; if (!deep) std::fill_n(zb.begin(), W * H, 0xFFFF);
	if (!keep && reg[2] >> 18 & 1) for (int y = 0; y < H; y++) for (int a = 0; a < W; a++) cb[y * W + a] = m[fb + 512 * y + a / 2] >> 16 * (a & 1); else if (!keep) std::fill_n(cb.begin(), W * H, (uint16_t)reg[23]);
	all(NX * NY, [&](int k, int id) {
		static thread_local std::unique_ptr<Warp> own; if (!own) own.reset(new Warp()); Warp &x = *own; struct Quad { int x, y; u32 on, t; } q[L / 4]; int nq = 0; u64 cn = 0, cw = 0, cp = 0; int X0 = k % NX * TW, Y0 = k / NX * TH; if (bin[k].empty()) return;
		if (u32 a = X0 / 64, b = Y0 / 64; a + TW / 64 - 1 < (tiles & 15) || a > (tiles >> 4 & 15) || b < (tiles >> 8 & 15) || b > tiles >> 12) return;
		x.g = this; x.p = p; x.uni = uni; x.rb = 0; LANES x.R[29].v[l] = 0, x.R[30].v[l] = L | (u32)(id * L) << 16, x.R[31].v[l] = l, x.R[1].v[l] = 0;
		auto send = [&]() {
			if (!nq) return;
			for (int a = 0; a < L / 4; a++) {
				const Quad &z = q[a < nq ? a : 0]; const Tri &t = tri[z.t];
				for (int b = 0; b < 4; b++) { int l = 4 * a + b, u = z.x + (b & 1), v = z.y + (b >> 1); x.R[2].v[l] = u; x.R[3].v[l] = v; x.F[0].v[l] = cut(as<u32>((float)(16 * u + 8 - t.ox))); x.F[1].v[l] = cut(as<u32>((float)(16 * v + 8 - t.oy))); }
				for (u32 c = used; c; c &= c - 1) { int j = __builtin_ctz(c); for (int b = 0; b < 4; b++) x.T[j].v[4 * a + b] = t.t[j]; }
			}
			x.count = 0; x.run(nq == L / 4 ? ALL_ : (1u << 4 * nq) - 1); cn += x.count; cw++;
			if (!x.out) fail("a pixel program ends without a colour", 0, 0);
			for (int a = 0; a < nq && x.out; a++) for (int b = 0; b < 4; b++) if (q[a].on >> b & 1) {
				int l = 4 * a + b, at = (q[a].y + (b >> 1)) * W + q[a].x + (b & 1); u32 z = x.dep.v[l]; cp++;
				if (z != 0xFFFF && z < zb[at]) zb[at] = z, cb[at] = x.col.v[l];
			}
			nq = 0;
		};
		for (int j : bin[k]) {
			const Tri &t = tri[j]; int x0 = std::max(t.x0, X0), x1 = std::min(t.x1, X0 + TW - 1), y0 = std::max(t.y0, Y0), y1 = std::min(t.y1, Y0 + TH - 1);
			for (int y = y0; y <= y1; y += 2) {
				i64 e[3]; for (int i = 0; i < 3; i++) e[i] = t.e[i] + t.a[i] * x0 + t.b[i] * y;
				for (int u = x0; u <= x1; u += 2) {
					u32 on = 0;
					for (int b = 0; b < 4; b++) { i64 s = 0; for (int i = 0; i < 3; i++) s |= e[i] + (b & 1 ? t.a[i] : 0) + (b & 2 ? t.b[i] : 0); if (s >= 0) { int at = (y + (b >> 1)) * W + u + (b & 1); on |= (u32)(zb[at] > t.zmin) << b; } }
					for (int i = 0; i < 3; i++) e[i] += 2 * t.a[i];
					if (!on) continue;
					q[nq++] = Quad{ u, y, on, (u32)j }; if (nq == L / 4) send();
				}
			}
		}
		send(); ran += cn; wn += cw; px += cp;
	});
	if (out) all(NY, [&](int k, int) { for (int y = k * TH; y < std::min(H, (k + 1) * TH); y++) for (int a = 0; a < W / 2; a++) m[fb + 512 * y + a] = cb[y * W + 2 * a] | (u32)cb[y * W + 2 * a + 1] << 16; });
	st.instructions += ran; st.warps += wn; st.pixels += px; st.passes++;
}

extern "C" struct tgm *tgm_new(u32 *mem, u32 bytes, int workers)
{
	tgm *g = new tgm; g->m = mem; g->words = bytes / 4; g->ma = 0; while (1u << g->ma < g->words) g->ma++;
	int c = std::thread::hardware_concurrency(); g->nw = std::clamp(workers ? workers : c / 2, 1, (int)SLOTS); for (int i = 0; i < 128; i++) RCP[i] = (int)(1024 / (1 + (i + .5) / 128) + .5);
	for (int k = 1; k < g->nw; k++) g->th.emplace_back([g, k] { g->loop(k); });
	return g;
}
extern "C" void tgm_free(struct tgm *g) { { std::lock_guard<std::mutex> l(g->mx); g->quit = true; } g->go.notify_all(); for (auto &t : g->th) t.join(); delete g; }
extern "C" const struct tgm_stats *tgm_stats(struct tgm *g) { return &g->st; }
extern "C" const char *tgm_error(struct tgm *g) { static thread_local std::string s; if (g->err.empty()) return 0; s = g->err; g->err.clear(); return s.c_str(); }
extern "C" u32 tgm_rd(struct tgm *g) { return (g->done ? 0x20 : 0) | 1 << 20; }	// (bits 23:20: lists may have passes)
extern "C" void tgm_wr(struct tgm *g, u32 w, u32 v)
{
	if (w == 32) { g->progs.clear(); if (v & 1) g->done = false; }
	else if (w == 38) g->pbase = v % g->words;
	else if (w == 39) { g->progs.clear(); g->done = false; g->launch(v % g->words); }
	else if (w < 32) {
		if (w == 0) g->cfk = 0;
		if (w == 12) { u32 k = g->cfk++ & 63; if (k < 16) g->uni[k] = v; else g->tab[k] = v, g->tabbed = true; }
		if (w == 1) { if (v & 0x10) g->reg[1] = v; if (v & 8) g->pass(); }
		else g->reg[w] = v;
	}
}
