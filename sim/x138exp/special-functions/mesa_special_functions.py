# mesa_special_functions.py DRIVER : the driver's shader compiler and the GPU's model with FRCP:n. The environment's TINYGPU_SFU: 1 the functions, 2 FRCP beside its warp's other instructions (frcp_aside.py), 4 the order of the instructions (works on any circuit)
import os,sys,shutil
D=sys.argv[1]; p=D+'/mesa/tg_nir.c'; t=open(p).read()
def r(a,b,n=1):
    global t; assert t.count(a)==n,(t.count(a),a[:80]); t=t.replace(a,b)
r("static int fp(struct cc *c, uint64_t w, int d, int s, int t) {","static int tg_sfu(void) { static int on = -1; if (on < 0) { const char *e = getenv(\"TINYGPU_SFU\"); on = e ? atoi(e) : 0; } return on; }      /* a circuit with one unit for 1 / x, roots, powers of 2, sines: FRCP's bits 34:32 */\nstatic int fp(struct cc *c, uint64_t w, int d, int s, int t) {")
r("   case nir_op_frcp: fp(c, FRCP, d, s[0], -1); break;\n","   case nir_op_frcp: fp(c, FRCP, d, s[0], -1); break;\n"+''.join(f"   case nir_op_{o}: fp(c, FRCP | {n}ull << 32, d, s[0], -1); break;\n" for o,n in(('frsq',1),('fsqrt',2),('fexp2',3),('flog2',4),('fsin_normalized_2_pi',5),('fcos_normalized_2_pi',6))))
r("   case nir_op_fsqrt: case nir_op_frsq: case nir_op_fsign: case nir_op_ffloor: case nir_op_ftrunc: case nir_op_fround_even: case nir_op_fsin: case nir_op_fcos: case nir_op_fexp2: case nir_op_flog2: case nir_op_ishr:","   case nir_op_fsqrt: case nir_op_frsq: case nir_op_fexp2: case nir_op_flog2: return !(tg_sfu() & 1);\n   case nir_op_fsign: case nir_op_ffloor: case nir_op_ftrunc: case nir_op_fround_even: case nir_op_fsin: case nir_op_fcos: case nir_op_ishr:")
r("   case nir_op_fcos: x = nir_fadd_imm(b, x, 1.57079632679); FALLTHROUGH;\n   case nir_op_fsin: {\n","   case nir_op_fcos: if (tg_sfu() & 1) return nir_fcos_normalized_2_pi(b, nir_fmul_imm(b, x, 0.15915494309)); x = nir_fadd_imm(b, x, 1.57079632679); FALLTHROUGH;\n   case nir_op_fsin: {\n      if (tg_sfu() & 1) return nir_fsin_normalized_2_pi(b, nir_fmul_imm(b, x, 0.15915494309));\n")
open(p,'w').write(t)
p=D+'/model/tg_model.cpp'; t=open(p).read()
r("static int RCP[128];","#include \"sfu_model.h\"\nstatic int RCP[128];")
r("i.op == FCVTU || i.op == FCVTI ? n & 7 : 0;","i.op == FCVTU || i.op == FCVTI || i.op == FRCP ? n & 7 : 0;")
r("E(FRCP, frcp(FF(i.s)))","E(FRCP, i.l ? sfu(i.l, FF(i.s)) : frcp(FF(i.s)))")
open(p,'w').write(t); shutil.copy(os.path.join(os.path.dirname(os.path.abspath(__file__)),'sfu_model.h'),D+'/model/'); print('ok')
p=D+'/common/tg_waits.h'
t=open(p).read()
def r(a,b):
    global t; assert t.count(a)==1,(t.count(a),a[:90]); t=t.replace(a,b)
r(" * Integer results"," * With TINYGPU_SFU & 2 an FRCP gets ins[35] (sim/x138exp/special-functions/frcp_aside.py): bits 1:0 do not count it, bit 3 stands for it as for a texture (no shader from here uses the texture unit).\n * Integer results")
r("uint64_t f[4], m; bool on;","uint64_t f[4], m, r; bool on;"); r("a->m |= b->m; }","a->m |= b->m; a->r |= b->r; }")
r("struct tg_way *in = calloc","const char *aside_s = getenv(\"TINYGPU_SFU\"); const bool aside = aside_s && atoi(aside_s) & 2; struct tg_way *in = calloc")
r("int kind = OTHER_;","int kind = OTHER_; bool beside = false;")
r("kind = FP_; rd = TG_REG(q != 0, s);","kind = FP_; beside = q == 3 && aside; if (beside) prog[2 * k + 1] |= 8; rd = TG_REG(q != 0, s);")
r("if (ld) a.m = 0;","const bool rc = (rd | wr) & a.r; if (ld) a.m = 0;\n\t\t\tif (rc) a.r = 0;")
r("(ld ? 0 : 4) | 8u)","(ld ? 0 : 4) | (rc ? 0 : 8u))")
r("if (kind == FP_) a.f[3]","if (beside) a.r |= wr;\n\t\t\telse if (kind == FP_) a.f[3]")
open(p,'w').write(t)
t=open(p).read()
a="static inline void tg_waits(uint32_t *prog, int n)\n{\n"; assert t.count(a)==1
t=t.replace(a,r'''/* The order of the instructions: between two places where branches go or come, the one whose operands are there first, the longest way to the end before others. After the registers are given; memory instructions keep their order */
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
	const char *e = getenv("TINYGPU_STEP"); const int step = e ? atoi(e) : 4; e = getenv("TINYGPU_GAP"); const int gap = e ? atoi(e) : 60; uint8_t *to = calloc(n + 2, 1); struct tg_dep *q = malloc(n * sizeof *q + 1); int *h = malloc(3 * n * sizeof *h + 1), *at = h + n, *o = at + n; uint32_t *c = malloc(8 * n + 1);
	for (int k = 0; k < n; k++) {
		const uint32_t lo = prog[2 * k], hi = prog[2 * k + 1]; const int op = lo >> 28, f = lo >> 7 & 31; q[k] = tg_dep(prog + 2 * k);
		if (op == 1) to[(lo >> 12 & 3) << 8 | (lo & 255)] = 1;
		if (op == 6 && f >= 20 && f <= 21) to[hi & 1023] = to[hi >> 16 & 1023] = 1;
	}
	for (int a = 0, b; a < n; a = b) {
		for (b = a; b < n && !q[b].stop && (b == a || !to[b]); b++) ;
		if (b == a) { b++; continue; }
#define TG_MUST(j, k) ((q[j].wr & (q[k].rd | q[k].wr)) | (q[j].rd & q[k].wr) | (uint64_t)(q[j].mem && q[k].mem))
		for (int j = b - 1; j >= a; j--) { h[j] = q[j].lat; at[j] = 0; for (int k = j + 1; k < b; k++) if (TG_MUST(j, k)) { const int l = q[j].wr & q[k].rd ? q[j].lat : 1; if (h[k] + l > h[j]) h[j] = h[k] + l; } }
		int now = 0; for (int m = a; m < b; m++) {
			int best = -1; for (int k = a; k < b; k++) {
				if (at[k] < 0) continue;
				bool ok = true; for (int j = a; j < k && ok; j++) ok = at[j] < 0 || !TG_MUST(j, k);
				if (!ok) continue;
				if (best < 0) { best = k; continue; }
				const int x = at[k] > now ? at[k] : now, y = at[best] > now ? at[best] : now; if (x < y || (x == y && h[k] > h[best])) best = k;
			}
			if (at[best] > now) now = at[best];
			o[m] = best; at[best] = -1; for (int k = best + 1; k < b; k++) if (at[k] >= 0 && TG_MUST(best, k)) { const int l = now + (q[best].wr & q[k].rd ? q[best].lat : 1); if (l > at[k]) at[k] = l; }
			if (q[best].lat == 20) for (int k = a; k < b; k++) if (at[k] >= 0 && q[k].lat == 20 && at[k] < now + gap) at[k] = now + gap;
			now += step;
		}
#undef TG_MUST
		for (int m = a; m < b; m++) c[2 * m] = prog[2 * o[m]], c[2 * m + 1] = prog[2 * o[m] + 1];
		memcpy(prog + 2 * a, c + 2 * a, 8 * (b - a));
	}
	free(to); free(q); free(h); free(c);
}
static inline void tg_waits(uint32_t *prog, int n)
{
	{ const char *e = getenv("TINYGPU_SFU"); if (e && atoi(e) & 4) tg_order(prog, n); }
''')
open(p,'w').write(t)
