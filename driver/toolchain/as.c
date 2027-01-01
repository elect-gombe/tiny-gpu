/* SPDX-License-Identifier: MIT */
/* as (found by gcc through -B): the assembler for a 32-bit RISC-V CPU without working atomic instructions. The compiler still thinks it has them; what it writes is changed here,
 * then the real assembler (NOA_AS, or AS_REAL at build time) gets it.
 *   amo*, lr/sc -> lui zero,0xa70c5 (does nothing: the mark), lw, .., sw. There is one CPU: only an interrupt between the lw and the sw can do harm. The kernel then puts the pc back to
 *   the mark (kernel.patch); up to the sw nothing that the piece reads has been changed. The programs are compiled with -ffixed-t6: t6 is ours.
 *   fence of memory only -> nothing (one CPU). Fences with i or o stay.
 * --noa=lrsc (gcc: -Wa,--noa=lrsc; or NOA_MODE=lrsc): lw, lr.w, .., sc.w, again if it failed. On this CPU lr/sc work when the line is in the data cache, so right after a load of the same word. No special kernel is needed, a piece takes
 * about 23 ns in place of 8.
 *   nds.* (gcc: -march=.._xandesperf5p0): the instructions of Andes' performance extension, which this CPU has and binutils 2.46 does not know, as numbers. Its branches on a constant or a bit become two
 * ordinary instructions with t6, which the real assembler can make longer.
 * The few forms that would need a second register get the opcode 0x6b, which the firmware does (as noatomic.py). NOA_LOG=FILE: counts are added there. */
#include <ctype.h>
#include <errno.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <sys/wait.h>
#include <unistd.h>
#define MARK "\tlui\tzero,0xa70c5\n"
static FILE *out; static long n_nds, n_seq, n_trap, n_fence, n_llsc, uniq; static int inlr, marked, lrsc; static long lr_line, line_no;

static int reg(const char *s)
{
	static const char *const n[] = { "zero", "ra", "sp", "gp", "tp", "t0", "t1", "t2", "s0", "s1", "a0", "a1", "a2", "a3", "a4", "a5", "a6", "a7", "s2", "s3", "s4", "s5", "s6", "s7", "s8", "s9", "s10", "s11", "t3", "t4", "t5", "t6" };
	int k; char *e;

	if (!strcmp(s, "fp")) return 8;
	for (k = 0; k < 32; k++) if (!strcmp(s, n[k])) return k;
	if (*s == 'x' && isdigit((unsigned char)s[1])) { k = strtol(s + 1, &e, 10); if (!*e && k < 32) return k; }
	return -1;
}
static void bad(const char *s, const char *why) { fprintf(stderr, "noa-as: line %ld: %s: %s\n", line_no, why, s); exit(1); }
/* "a5,a4,0(a3)" -> up to 3 operands, the last one an address without an offset */
static int ops(const char *p, char o[3][64])
{
	int n = 0, k = 0;

	for (;; p++) {
		if (*p == ',' || !*p) { o[n][k] = 0; n++; k = 0; if (!*p || n == 3) break; continue; }
		if (isspace((unsigned char)*p)) continue;
		if (k < 63) o[n][k++] = *p;
	}
	return n;
}
static int address(char *s, const char *all)
{
	char *a = strchr(s, '('), *b; int r;

	if (!a) bad(all, "no address");
	if (a != s && strncmp(s, "0(", 2)) bad(all, "an offset");
	b = strchr(a, ')'); if (!b) bad(all, "no address");
	*b = 0; r = reg(a + 1); if (r < 0) bad(all, "what register is this?");
	return r;
}
static void trap(int f5, int d, int s, int a) { fprintf(out, "\t.insn r 0x6b, 2, %d, x%d, x%d, x%d\n", f5 << 2, d, a, s); n_trap++; }

/* the same by lr/sc: I the operation (k as in amo), D may be zero, neither S nor A is D */
static void again(int k, const char *I, int d, int s, int a)
{
	int od = d ? d : 31, v = 31; long u = ++uniq;

	fprintf(out, ".Lnoa%ld:\n\tlw\tt6,0(x%d)\n\tlr.w\tx%d,(x%d)\n", u, a, od, a);
	if (k == 0) v = s;
	else if (k < 5) fprintf(out, "\t%s\tt6,x%d,x%d\n", I, od, s);
	else { if (d) fprintf(out, "\tmv\tt6,x%d\n", d); uniq++; fprintf(out, "\t%s\tx%d,t6,.Lnoa%ld\n\tmv\tt6,x%d\n.Lnoa%ld:\n", I, s, uniq, s, uniq); }
	fprintf(out, "\tsc.w\tt6,x%d,(x%d)\n\tbnez\tt6,.Lnoa%ld\n", v, a, u);
}
static void amo(const char *op, const char *args, const char *all)
{
	static const struct { const char *n; int f5; const char *i; } t[] = { { "swap", 1, 0 }, { "add", 0, "add" }, { "xor", 4, "xor" }, { "and", 12, "and" }, { "or", 8, "or" }, { "min", 16, "bge" }, { "max", 20, "ble" }, { "minu", 24, "bgeu" }, { "maxu", 28, "bleu" } };
	char o[3][64], name[16]; int k, d, s, a, l = strcspn(op, "."), od; const char *I;

	snprintf(name, sizeof name, "%.*s", l, op);
	for (k = 0; k < 9 && strcmp(name, t[k].n); k++) ;
	if (k == 9 || strncmp(op + l, ".w", 2)) bad(all, "not known");
	if (ops(args, o) != 3) bad(all, "operands");
	d = reg(o[0]); s = reg(o[1]); a = address(o[2], all); if (d < 0 || s < 0) bad(all, "what register is this?");
	if (d == 31 || s == 31 || a == 31 || (d == s && d == a && d)) { trap(t[k].f5, d, s, a); return; }
	I = t[k].i; n_seq++;
	if (lrsc) {
		int T = s != 30 && a != 30 ? 30 : s != 29 && a != 29 ? 29 : 28;

		if (!d || (d != s && d != a)) { again(k, I, d, s, a); return; }
		if (a == 2 || s == 2) { n_seq--; trap(t[k].f5, d, s, a); return; }
		fprintf(out, "\taddi\tsp,sp,-16\n\tsw\tx%d,0(sp)\n\tmv\tx%d,x%d\n", T, T, d);
		again(k, I, d, d == s ? T : s, d == a ? T : a);
		fprintf(out, "\tlw\tx%d,0(sp)\n\taddi\tsp,sp,16\n", T); return;
	}
	if (k == 0) {
		if (!d) { fprintf(out, "\tsw\tx%d,0(x%d)\n", s, a); return; }
		if (d == s) { fprintf(out, "\tmv\tt6,x%d\n" MARK "\tlw\tx%d,0(x%d)\n\tsw\tt6,0(x%d)\n", s, d, a, a); return; }
		if (d == a) { fprintf(out, "\tmv\tt6,x%d\n" MARK "\tlw\tx%d,0(t6)\n\tsw\tx%d,0(t6)\n", a, d, s); return; }
		fprintf(out, MARK "\tlw\tx%d,0(x%d)\n\tsw\tx%d,0(x%d)\n", d, a, s, a); return;
	}
	if (d && (d == s || d == a)) {
		if (k != 1 && k != 2) {			/* a second register is needed: one is saved on the stack (that store comes before the mark) */
			int T = s != 30 && a != 30 ? 30 : s != 29 && a != 29 ? 29 : 28, s2 = d == s ? T : s, a2 = d == a ? T : a;

			if (a == 2 || s == 2) { n_seq--; trap(t[k].f5, d, s, a); return; }
			fprintf(out, "\taddi\tsp,sp,-16\n\tsw\tx%d,0(sp)\n\tmv\tx%d,x%d\n" MARK "\tlw\tx%d,0(x%d)\n", T, T, d, d, a2);
			if (k < 5) fprintf(out, "\t%s\tt6,x%d,x%d\n", I, d, s2);
			else { uniq++; fprintf(out, "\tmv\tt6,x%d\n\t%s\tx%d,t6,.Lnoa%ld\n\tmv\tt6,x%d\n.Lnoa%ld:\n", d, I, s2, uniq, s2, uniq); }
			fprintf(out, "\tsw\tt6,0(x%d)\n\tlw\tx%d,0(sp)\n\taddi\tsp,sp,16\n", a2, T); return;
		}
		if (d == s) { fprintf(out, "\tmv\tt6,x%d\n" MARK "\tlw\tx%d,0(x%d)\n\t%s\tx%d,x%d,t6\n\tsw\tx%d,0(x%d)\n", s, d, a, I, d, d, d, a); s = 31; }
		else fprintf(out, "\tmv\tt6,x%d\n" MARK "\tlw\tx%d,0(t6)\n\t%s\tx%d,x%d,x%d\n\tsw\tx%d,0(t6)\n", a, d, I, d, d, s, d);
		fprintf(out, "\t%s\tx%d,x%d,x%d\n", k == 1 ? "sub" : "xor", d, d, s); return;	/* (the old value again, after the store) */
	}
	od = d ? d : 31;
	fprintf(out, MARK "\tlw\tx%d,0(x%d)\n", od, a);
	if (k < 5) fprintf(out, "\t%s\tt6,x%d,x%d\n", I, od, s);
	else { if (d) fprintf(out, "\tmv\tt6,x%d\n", d); uniq++; fprintf(out, "\t%s\tx%d,t6,.Lnoa%ld\n\tmv\tt6,x%d\n.Lnoa%ld:\n", I, s, uniq, s, uniq); }
	fprintf(out, "\tsw\tt6,0(x%d)\n", a);
}

/* an instruction of Andes' performance extension */
static long number(const char *s, const char *all) { char *e; long v = strtol(s, &e, 0); if (e == s || *e) bad(all, "not a number"); return v; }
static void nds(const char *op, const char *args, const char *all)
{
	static const struct { const char *n; int f7; } r[] = { { "lea.h", 5 }, { "lea.w", 6 }, { "lea.d", 7 }, { "ffb", 0x10 }, { "ffzmism", 0x11 }, { "ffmism", 0x12 }, { "flmism", 0x13 } };
	char o[4][128] = { "" }; int n = 0, k = 0, a, b, c; const char *p = args;

	for (;; p++) {
		if (*p == ',' || !*p) { o[n][k] = 0; n++; k = 0; if (!*p || n == 4) break; continue; }
		if (!isspace((unsigned char)*p) && k < 127) o[n][k++] = *p;
	}
	if (*p) bad(all, "operands");
	n_nds++; a = reg(o[0]);
	for (k = 0; k < 7; k++) if (!strcmp(op, r[k].n)) {
		b = reg(o[1]); c = reg(o[2]); if (n != 3 || a < 0 || b < 0 || c < 0) bad(all, "operands");
		fprintf(out, "\t.insn r 0x5b, 0, %d, x%d, x%d, x%d\n", r[k].f7, a, b, c); return;
	}
	if (!strcmp(op, "bfoz") || !strcmp(op, "bfos")) {
		long m, l; int i;

		b = reg(o[1]); if (n != 4 || a < 0 || b < 0) bad(all, "operands");
		m = number(o[2], all); l = number(o[3], all); if (m < 0 || m > 31 || l < 0 || l > 31) bad(all, "bits");
		i = m << 6 | l; fprintf(out, "\t.insn i 0x5b, %d, x%d, x%d, %d\n", op[3] == 'z' ? 2 : 3, a, b, i > 2047 ? i - 4096 : i); return;
	}
	if (!strcmp(op, "beqc") || !strcmp(op, "bnec") || !strcmp(op, "bbc") || !strcmp(op, "bbs")) {
		long v = n == 3 ? number(o[1], all) : -1; int e = op[1] == 'e', bit = op[1] == 'b';

		if (n != 3 || a < 0 || v < 0 || v > (bit ? 31 : 127)) bad(all, "operands");
		if (isdigit((unsigned char)*o[2])) bad(all, "the long form, which gcc 16 writes wrongly: make the function smaller");
		if (bit) { if (v < 31) { fprintf(out, "\tslli\tt6,x%d,%ld\n", a, 31 - v); a = 31; } fprintf(out, "\t%s\tx%d,%s\n", op[2] == 'c' ? "bgez" : "bltz", a, o[2]); return; }
		if (v) fprintf(out, "\tli\tt6,%ld\n", v);
		fprintf(out, "\t%s\tx%d,x%d,%s\n", e ? "beq" : "bne", a, v ? 31 : 0, o[2]); return;
	}
	bad(all, "an Andes instruction that is not known here");
}

/* one statement, without its label; is it one of ours? */
static int statement(const char *s, const char *all)
{
	char o[3][64]; int k, d, v, a; const char *p; char w[32];

	while (isspace((unsigned char)*s)) s++;
	k = strcspn(s, " \t"); if (k > 30) return 0;
	memcpy(w, s, k); w[k] = 0; p = s + k;
	if (!strncmp(w, "nds.", 4)) { nds(w + 4, p, all); return 1; }
	if (!strncmp(w, "amo", 3)) {
		if (strchr(p, '\\')) bad(all, "inside a macro");
		amo(w + 3, p, all); return 1;
	}
	if (!strncmp(w, "lr.w", 4)) {
		if (strchr(p, '\\')) bad(all, "inside a macro");
		if (ops(p, o) != 2) bad(all, "operands");
		d = reg(o[0]); a = address(o[1], all); if (d < 0 || d == a || !d) bad(all, "a load-reserved that can not be repeated");
		if (lrsc) { fprintf(out, "\tlw\tx%d,0(x%d)\n\tlr.w\tx%d,(x%d)\n", d, a, d, a); inlr = 1; lr_line = line_no; return 1; }
		fprintf(out, "%s\tlw\tx%d,0(x%d)\n", marked ? "" : MARK, d, a); marked = 0; inlr = 1; lr_line = line_no; return 1;
	}
	if (!strncmp(w, "sc.w", 4)) {
		if (strchr(p, '\\')) bad(all, "inside a macro");
		if (ops(p, o) != 3) bad(all, "operands");
		d = reg(o[0]); v = reg(o[1]); a = address(o[2], all); if (d < 0 || v < 0) bad(all, "what register is this?");
		if (d && (!inlr || line_no - lr_line > 24)) bad(all, "a store-conditional without its load");
		if (lrsc) { fprintf(out, "\tsc.w\tx%d,x%d,(x%d)\n", d, v, a); inlr = 0; n_llsc++; return 1; }
		fprintf(out, "\tsw\tx%d,0(x%d)\n", v, a); if (d) fprintf(out, "\tli\tx%d,0\n", d);
		inlr = 0; n_llsc++; return 1;
	}
	if (!strcmp(w, "fence.tso") || !strcmp(w, "pause")) { n_fence++; return 1; }
	if (!strcmp(w, ".4byte") && !strcasecmp(p + strspn(p, " \t"), "0x100000f")) { n_fence++; return 1; }
	if (!strcmp(w, "fence")) {
		if (ops(p, o) >= 2 && !strpbrk(o[0], "io") && !strpbrk(o[1], "io")) { n_fence++; return 1; }
		if (!o[0][0]) return 0;		/* (a bare fence: all of them, with i and o) */
	}
	return 0;
}
static int ours(const char *l) { return strstr(l, "amo") || strstr(l, "nds.") || strstr(l, "lr.w") || strstr(l, "sc.w") || strstr(l, "fence") || strstr(l, "pause") || strstr(l, "0x100000"); }

static void lines(FILE *in)
{
	char *l = 0; size_t cap = 0; ssize_t n;

	while ((n = getline(&l, &cap, in)) > 0) {
		char *s, *e, *c; int q = 0;

		line_no++;
		if (!ours(l) || strstr(l, ".string") || strstr(l, ".ascii") || strchr(l, '"')) { fwrite(l, 1, n, out); continue; }
		if (l[n - 1] == '\n') l[n - 1] = 0;
		if ((c = strchr(l, '#'))) *c = 0;
		for (s = l; s && !q; s = e) {			/* statements with ; between, each may have labels */
			char *b = s;

			e = strchr(s, ';'); if (e) *e++ = 0;
			for (;;) {
				while (isspace((unsigned char)*b)) b++;
				c = b; while (isalnum((unsigned char)*c) || *c == '_' || *c == '.' || *c == '$') c++;
				if (*c == ':' && c != b) { const char *z = c + 1; while (isspace((unsigned char)*z)) z++; if (!lrsc && !strncmp(z, "lr.w", 4)) { fputs(MARK, out); marked = 1; } fprintf(out, "%.*s\n", (int)(c + 1 - b), b); b = c + 1; continue; }
				break;
			}
			if (*b && !statement(b, l)) fprintf(out, "\t%s\n", b);
		}
	}
	free(l);
}

int main(int argc, char **argv)
{
	const char *as = getenv("NOA_AS"), *log = getenv("NOA_LOG"), *file = 0; char **v = calloc(argc + 2, sizeof *v); int n = 0, k, p[2], st; pid_t pid; FILE *in = stdin;
	static const char *const two[] = { "-o", "-I", "-MD", "--MD", "-defsym", "--defsym", "-D", "-G", "-march", "-mabi", "--debug-prefix-map", 0 };

#ifdef AS_REAL
	if (!as) as = AS_REAL;
#endif
	if (!as) { fprintf(stderr, "noa-as: NOA_AS?\n"); return 1; }
	v[n++] = (char *)as;
	lrsc = getenv("NOA_MODE") && !strcmp(getenv("NOA_MODE"), "lrsc");
	for (k = 1; k < argc; k++) {
		int t = 0;

		if (!strncmp(argv[k], "--noa=", 6)) {
			lrsc = !strcmp(argv[k] + 6, "lrsc"); if (!lrsc && strcmp(argv[k] + 6, "mark")) { fprintf(stderr, "noa-as: %s?\n", argv[k]); return 1; }
			continue;
		}

		if (!strcmp(argv[k], "--version") || !strcmp(argv[k], "-v") || !strcmp(argv[k], "--help") || argv[k][0] == '@') { argv[0] = (char *)as; execv(as, argv); return 127; }
		if (argv[k][0] != '-') { if (file) { fprintf(stderr, "noa-as: two files\n"); return 1; } file = argv[k]; continue; }
		if (!strcmp(argv[k], "-") || !strcmp(argv[k], "--")) continue;
		v[n++] = argv[k];
		for (; two[t]; t++) if (!strcmp(argv[k], two[t]) && k + 1 < argc) { v[n++] = argv[++k]; break; }
	}
	if (file && !(in = fopen(file, "r"))) { perror(file); return 1; }
	if (pipe(p)) { perror("pipe"); return 1; }
	pid = fork();
	if (!pid) { dup2(p[0], 0); close(p[0]); close(p[1]); execv(as, v); perror(as); _exit(127); }
	close(p[0]); signal(SIGPIPE, SIG_IGN); out = fdopen(p[1], "w"); setvbuf(out, 0, _IOFBF, 1 << 16); lines(in); fclose(out);
	while (waitpid(pid, &st, 0) < 0 && errno == EINTR) ;
	if (log && (n_seq || n_trap || n_llsc)) { FILE *f = fopen(log, "a"); if (f) { fprintf(f, "%ld %ld %ld %ld %s\n", n_seq, n_llsc, n_trap, n_fence, file ? file : "-"); fclose(f); } }
	return WIFEXITED(st) ? WEXITSTATUS(st) : 1;
}
