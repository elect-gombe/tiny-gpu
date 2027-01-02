/* SPDX-License-Identifier: MIT */
/* NIR -> tiny-gpu's machine code. Scalar: every thread has 29 integer registers (R) and 32 of 18-bit floats (F); branches name the place where their threads meet again (BNZ / BZ .. JOIN).
 * What the hardware has no instruction for (roots, sine, 32-bit conversions, textures, blending) is made of others here. What an instruction waits for: common/tg_waits.h. */
#include <setjmp.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "nir.h"
#include "nir_builder.h"
#include "nir_range_analysis.h"
#include "nir_schedule.h"
#include "tg_nir.h"
#include "../common/tg_waits.h"

enum { ADD, SUB, AND, OR, XOR, SHL, SHR, MUL, MULHU, CEQ, CLT, CLTU, CMOV, MOV, FEQ, FLT, FLE, LD, ST, LDK, BNZ, BZ, JOIN, FSAT, NORMAL = 32, LABEL, BR };
enum { R, F, ANY };
#define FADD 0xA0001000u
#define FSUB 0xB0001000u
#define FMUL 0xC0001000u
#define FRCP 0xE0001C00u
#define FCVTU 0xE0001200u
#define FCVTS 0xE0001000u
#define FCVTI 0xE0001400u
#define FMULI 0xC0001020u
#define FMA 0xC0001800u
#define FMAC 0xC0001840u
#define FMAI 0xC0001820u
#define MIN16 0x0A00u
#define MAX16 0x0B00u
enum { MAXI = 6000, MAXV = 6000 };

struct ins { uint8_t kind, al; bool rw; int d, s, t, lab, join; uint64_t w; };   /* rw: d is read too; al: LD, ST: what is in s is a multiple of 8 bytes (2: and 4 more), so two of them may go together */
struct vreg { uint8_t file; bool many; int8_t fixed; int16_t color, pair; };      /* many: written in more than one place; pair: the value that comes from, or goes to, the other half of the same 8 bytes: best in the register beside it */
struct form { uint32_t w[8]; int n; };
struct loop { int brk, cont; bool goes_on, inv; int last; };
struct cc {
   nir_shader *s; nir_function_impl *f; const struct tg_key *k; jmp_buf out; char *why; size_t why_n;
   struct ins i[MAXI]; int n; struct vreg v[MAXV]; int nv, nlab;
   int *def, *at; uint8_t *file; int nd;                  /* at[def + component]: 2 * its register, + 1: a truth value, kept the other way round; -1: made where it is used (lazy()), or nobody's. And a def's file */
   int8_t *fuse; uint8_t *which;                          /* plan(): of a sum: the constant that one of its products has as a factor; 0: none; -1: a product that its sum makes. which: the product (bit 1), the factor in it (bit 0) */
   struct { uint32_t x; int v; uint8_t kind; } kc[96]; int nk;    /* what is in a register already: for the code that comes after, up to where the threads meet again. kind: HAVE_K .. */
   struct form slot[16]; int nslot, ubo_slot[4], room; uint32_t words[64]; int nwords; bool pixel_y;
   uint32_t in[72 * 4]; int nin, number; struct { int loc, comp, n, kind; } var[64]; int nvar; struct { int loc, comp; } far[64]; int nfar, far_at; bool any_far; int way; uint32_t outw[64 * 3]; int nout;
   int o[4], kill, w, vid, vrec, color; bool has_color, plain_out, uses_ubo_mem;
};
#define NO(...) do { snprintf(c->why, c->why_n, __VA_ARGS__); longjmp(c->out, 1); } while (0)

int tg_more;
#define FIELD(k) ((uint64_t)(k) << 32)                     /* of a pixel, to and from a float (tg_more & 1). 1, 2, 3: blue, green, red of 5, 6, 5 bits; to an integer 4, 5: byte 0, 1; from one 4 .. 7: byte 0 .. 3 */

/* ---- instructions */
static int reg(struct cc *c, int file) { if (c->nv == MAXV) NO("too many values"); c->v[c->nv] = (struct vreg){ file, false, -1, -1, -1 }; return c->nv++; }
static int fixed(struct cc *c, int file, int no) { int r = reg(c, file); c->v[r].fixed = no; return r; }
static struct ins *put(struct cc *c, int kind, uint64_t w, int d, int s, int t)
{
   if (c->n == MAXI) NO("too many instructions");
   c->i[c->n] = (struct ins){ .kind = kind, .d = d, .s = s, .t = t, .w = w, .lab = -1, .join = -1 };
   return &c->i[c->n++];
}
static uint64_t word(int op, bool im, uint32_t n) { return (uint64_t)n << 32 | 6u << 28 | (uint32_t)im << 12 | op << 7; }
static int op2(struct cc *c, int op, int d, int s, int t) { put(c, NORMAL, word(op, false, 0), d, s, t); return d; }
static int opi(struct cc *c, int op, int d, int s, uint32_t n) { put(c, NORMAL, word(op, true, n), d, s, -1); return d; }
static int fp(struct cc *c, uint64_t w, int d, int s, int t) { put(c, NORMAL, w, d, s, t); return d; }
static int fmak(struct cc *c, uint64_t w, int d, int s, int t, int k) { put(c, NORMAL, w | (k & 15) << 7 | (k >> 4 & 1) << 4 | (uint64_t)(k >> 5) << 37, d, s, t); return d; }
enum { SETF = 1, LERP8, PK565, UP565, SWAP = 64, BYTE = 4 };
static int px4(struct cc *c, int op, int more, int d, int s, int t) { put(c, NORMAL, 0xE0001400u | (uint64_t)(op << 3 | more) << 32 | (op == SETF ? 31u << 23 : 0), d, s, t); return d; }   /* a pixel's 4 bytes at once (tg_more & 2) */
static void cmov(struct cc *c, int d, int cond, int a) { put(c, NORMAL, word(CMOV, false, 0), d, cond, a)->rw = true; }
static void cmovi(struct cc *c, int d, int cond, uint32_t n) { put(c, NORMAL, word(CMOV, true, n), d, cond, -1)->rw = true; }
/* what is there already. HAVE_K + file: a number; HAVE_C + file: a constant c[x]; HAVE_AS: the register x in the other file; HAVE_IN: input x of a pixel; HAVE_VB: a vertex' place in a buffer; HAVE_FAR: the flat inputs' place; HAVE_STEP: 16 w */
enum { HAVE_K, HAVE_C = 2, HAVE_AS = 4, HAVE_IN, HAVE_VB, HAVE_FAR, HAVE_STEP };
static int have(const struct cc *c, int kind, uint32_t x) { for (int j = 0; j < c->nk; j++) if (c->kc[j].x == x && c->kc[j].kind == kind) return c->kc[j].v; return -1; }
static int keep(struct cc *c, int kind, uint32_t x, int v) { if (c->nk < 96) { c->kc[c->nk].x = x; c->kc[c->nk].kind = kind; c->kc[c->nk++].v = v; } return v; }
static int ldk(struct cc *c, int file, int k) { int r = have(c, HAVE_C + file, k); return r >= 0 ? r : keep(c, HAVE_C + file, k, opi(c, LDK, reg(c, file), -1, k)); }
static int K(struct cc *c, int file, uint32_t x) { int r = have(c, HAVE_K + file, x); return r >= 0 ? r : keep(c, HAVE_K + file, x, opi(c, MOV, reg(c, file), -1, x)); }
static int KF(struct cc *c, float f) { return K(c, F, fui(f)); }
static void label(struct cc *c, int l) { put(c, LABEL, 0, -1, -1, -1)->lab = l; }
static void branch(struct cc *c, int kind, int s, int l, int j) { struct ins *i = put(c, kind, 0, -1, s, -1); i->lab = l; i->join = j; }
static void join(struct cc *c, int l) { label(c, l); put(c, JOIN, word(JOIN, true, 0), -1, -1, -1); }

/* ---- c[16] ..: numbers that are the same for all threads, each a formula for the driver */
static int slot_of(struct cc *c, int n, const uint32_t *w)
{
   struct form f = { .n = n }; memcpy(f.w, w, 4 * n);
   for (int j = 0; j < c->nslot; j++) if (!memcmp(&c->slot[j], &f, sizeof f)) return 16 + j;
   if (c->nslot == 16) { if (getenv("TINYGPU_LIVE")) for (int j = 0; j < 16; j++) fprintf(stderr, "slot %d: %x %x %x %x %x, %d\n", j, c->slot[j].w[0], c->slot[j].w[1], c->slot[j].w[2], c->slot[j].w[3], c->slot[j].w[4], c->slot[j].n); NO("more than 16 constants"); }
   c->slot[c->nslot] = f; return 16 + c->nslot++;
}
#define slot(c, n, ...) slot_of(c, n, (const uint32_t[n]){ __VA_ARGS__ })       /* (not with ...: an uint64_t among the numbers, as nir_src_as_uint() gives, shifts the later ones on rv32) */
#define F_ADD 0x10u
#define F_AND 0x13u
#define F_SHL 0x16u
#define F_SHR 0x17u
#define F_ITOF 0x1eu
static int slot_half(struct cc *c, uint32_t byte) { return slot(c, 5, 1u, byte, 2u, 1u, F_SHR); }      /* an address, in 16-bit words */

/* ---- the numbers of a triangle: planes (value at the first corner, steps to the right and down for 1/16 pixel) */
static int enc(int n) { return n < 16 ? n : n + 16; }
static int numbers(struct cc *c, int n) { int r = c->number; if (r < 16 && r + n > 16) r = 16; if (r + n > 28) NO("too many inputs of a pixel shader"); c->number = r + n; return r; }
static int plane(struct cc *c, int n) { int t = fmak(c, FMAC, reg(c, F), fixed(c, F, 0), -1, enc(n + 1)); return fmak(c, FMA, reg(c, F), fixed(c, F, 1), t, enc(n + 2)); }

/* ---- values. An integer instruction takes its operands from either file, one of floats from F only */
static int as(struct cc *c, int r, int file)
{
   if (c->v[r].file == file || file == ANY) return r;
   int q = c->v[r].many ? -1 : have(c, HAVE_AS, r); if (q >= 0) return q;
   q = op2(c, MOV, reg(c, file), -1, r); return c->v[r].many ? q : keep(c, HAVE_AS, r, q);
}
static int lazy(struct cc *c, nir_instr *p, int comp, int file);
static uint32_t number(nir_def *d, int comp) { nir_const_value v = nir_def_as_load_const(d)->value[comp]; return d->bit_size == 1 ? v.b : d->bit_size == 16 ? v.u16 : v.u32; }
static int truth(struct cc *c, nir_def *d, int comp, bool *inv)       /* (1 bit: the register, and if it is the other way round) */
{
   *inv = false; if (nir_def_is_const(d)) return K(c, R, number(d, comp));
   int x = c->at[c->def[d->index] + comp]; if (x < 0) NO("a value of nobody");
   *inv = x & 1; return x >> 1;
}
static int val(struct cc *c, nir_def *d, int comp, int file)
{
   if (nir_def_is_const(d)) { uint32_t x = number(d, comp); return K(c, file == ANY ? R : file, file == F ? x & ~63u : x); }
   int x = c->at[c->def[d->index] + comp];
   if (x < 0) { x = lazy(c, nir_def_instr(d), comp, file == ANY ? c->file[d->index] : file); if (x < 0) NO("a value of nobody"); return as(c, x, file); }
   return x & 1 ? opi(c, XOR, reg(c, R), x >> 1, 1) : as(c, x >> 1, file);
}
#define AT(j) c->at[c->def[a->def.index] + (j)]
static int set(struct cc *c, nir_def *d, int j, int r) { c->at[c->def[d->index] + j] = 2 * r; return r; }
static int dst(struct cc *c, nir_def *d, int j) { return set(c, d, j, reg(c, c->file[d->index])); }
static bool dies(const struct cc *c, const nir_alu_src *s) { nir_def *d = s->src.ssa; return !nir_def_is_const(d) && list_is_singular(&d->uses) && c->at[c->def[d->index] + s->swizzle[0]] >= 0 && !c->v[c->at[c->def[d->index] + s->swizzle[0]] >> 1].many; }

/* which file: F if it is only used as a float */
static nir_alu_type want(const nir_src *s, const struct cc *c)
{
   nir_instr *i = nir_src_is_if(s) ? NULL : nir_src_use_instr((nir_src *)s);
   if (!i) return nir_type_int;
   if (i->type == nir_instr_type_alu) {
      nir_alu_instr *a = nir_instr_as_alu(i); int k = container_of(s, nir_alu_src, src) - a->src;
      if (a->op == nir_op_mov || nir_op_is_vec(a->op) || (a->op == nir_op_bcsel && k)) return c->file[a->def.index] == F ? nir_type_float : nir_type_int;
      return nir_alu_type_get_base_type(nir_op_infos[a->op].input_types[k]);
   }
   if (i->type == nir_instr_type_tex) return nir_type_float;
   if (i->type == nir_instr_type_intrinsic) {
      nir_intrinsic_instr *q = nir_instr_as_intrinsic(i);
      if (q->intrinsic == nir_intrinsic_store_output) return s == &q->src[0] && (nir_alu_type_get_base_type(nir_intrinsic_src_type(q)) == nir_type_float) ? nir_type_float : nir_type_int;
      if (q->intrinsic == nir_intrinsic_store_reg && s == &q->src[0]) return c->file[q->src[1].ssa->index] == F ? nir_type_float : nir_type_int;
      if (q->intrinsic == nir_intrinsic_load_reg || q->intrinsic == nir_intrinsic_store_reg) return nir_type_invalid;    /* (the register itself) */
      if (q->intrinsic == nir_intrinsic_load_interpolated_input && s == &q->src[0]) return nir_type_invalid;
      if (q->intrinsic == nir_intrinsic_ddx || q->intrinsic == nir_intrinsic_ddy) return nir_type_float;
   }
   return nir_type_int;
}
static bool copies(const nir_alu_instr *a) { return a->op == nir_op_mov || nir_op_is_vec(a->op) || a->op == nir_op_bcsel; }
static void files(struct cc *c)
{
   bool ch = true;
   memset(c->file, F, c->nd);
   nir_foreach_block(b, c->f) nir_foreach_instr(i, b) {
      nir_def *d = nir_instr_def(i);
      if (d && d->bit_size != 32) c->file[d->index] = R;
      if (d && i->type == nir_instr_type_intrinsic && nir_instr_as_intrinsic(i)->intrinsic == nir_intrinsic_decl_reg && nir_intrinsic_bit_size(nir_instr_as_intrinsic(i)) != 32) c->file[d->index] = R;
   }
   while (ch) {
      ch = false;
      nir_foreach_block_reverse(b, c->f) nir_foreach_instr_reverse(i, b) {
         nir_def *d = nir_instr_def(i); bool in = false;
         if (!d || c->file[d->index] == R) continue;
         if (i->type == nir_instr_type_alu) { nir_alu_instr *a = nir_instr_as_alu(i); if (!copies(a) && nir_alu_type_get_base_type(nir_op_infos[a->op].output_type) == nir_type_float) continue; }
         if (i->type == nir_instr_type_tex) continue;
         nir_foreach_use_including_if(u, d) {
            nir_alu_type t = want(u, c); in |= t != nir_type_float && t != nir_type_invalid;
            nir_instr *q = nir_src_is_if(u) ? NULL : nir_src_use_instr(u);
            if (q && q->type == nir_instr_type_intrinsic && nir_instr_as_intrinsic(q)->intrinsic == nir_intrinsic_load_reg) in |= c->file[nir_instr_def(q)->index] == R;
            in |= q && q->type == nir_instr_type_intrinsic && nir_instr_as_intrinsic(q)->intrinsic == nir_intrinsic_store_output && i->type == nir_instr_type_alu && !copies(nir_instr_as_alu(i));      /* (whole numbers go out with all their bits) */
         }
         if (in) c->file[d->index] = R, ch = true;
      }
   }
   nir_foreach_block(b, c->f) nir_foreach_instr(i, b) if (i->type == nir_instr_type_intrinsic && nir_instr_as_intrinsic(i)->intrinsic == nir_intrinsic_load_reg) c->file[nir_instr_def(i)->index] = c->file[nir_instr_as_intrinsic(i)->src[0].ssa->index];
}

/* x * k + y is one instruction if k is one of c[16] ..: a number of a buffer that is there anyway, or a number of the program where there is room. The product alone is not made then */
static bool in_slot(struct cc *c, nir_def *d)
{
   nir_intrinsic_instr *i = nir_def_is_intrinsic(d) ? nir_def_as_intrinsic(d) : NULL;
   return i && i->intrinsic == nir_intrinsic_load_ubo && !c->uses_ubo_mem && d->bit_size == 32 && nir_src_is_const(i->src[0]) && nir_src_is_const(i->src[1]) && nir_src_as_uint(i->src[0]) < 4;
}
static int ubo_const(struct cc *c, nir_def *d, int comp) { nir_intrinsic_instr *i = nir_def_as_intrinsic(d); return slot(c, 3, 4u, TG_C_UBO + 4 * nir_src_as_uint(i->src[0]), nir_src_as_uint(i->src[1]) + 4 * comp); }
static bool product(struct cc *c, nir_alu_instr *a, int j, nir_alu_instr **m)
{
   nir_def *d = a->src[j].src.ssa; if (!nir_def_is_alu(d) || !list_is_singular(&d->uses)) return false;
   *m = nir_def_as_alu(d); return (*m)->op == nir_op_fmul && d->bit_size == 32 && d->num_components == 1 && (*m)->instr.block == a->instr.block;
}
static bool of_reg(nir_def *d) { return nir_def_is_intrinsic(d) && nir_def_as_intrinsic(d)->intrinsic == nir_intrinsic_load_reg; }
static void plan(struct cc *c)
{
   struct { uint32_t x; int n, slot; } k[64]; int nk = 0;
   for (int turn = 0; turn < 3; turn++) {                 /* the buffers' numbers; then how often each other number would be one; then those */
      nir_foreach_block(b, c->f) nir_foreach_instr(i, b) {
         nir_alu_instr *a = i->type == nir_instr_type_alu ? nir_instr_as_alu(i) : NULL, *m; if (!a || a->op != nir_op_fadd || a->def.bit_size != 32 || a->def.num_components != 1 || c->fuse[a->def.index]) continue;
         for (int j = 0; j < 2 && !c->fuse[a->def.index]; j++) for (int q = 0; q < 2 && product(c, a, j, &m) && !c->fuse[m->def.index]; q++) {
            nir_def *f = m->src[q].src.ssa, *o = m->src[!q].src.ssa; int s = 0; if (of_reg(o) || nir_def_is_const(o)) continue;
            if (!turn && in_slot(c, f)) s = ubo_const(c, f, m->src[q].swizzle[0]);
            if (turn && nir_def_is_const(f)) {
               uint32_t x = number(f, m->src[q].swizzle[0]); int e = 0; while (e < nk && k[e].x != x) e++;
               if (turn == 1) { if (e == nk && nk < 64) k[nk].x = x, k[nk].n = k[nk].slot = 0, nk++; if (e < nk) k[e].n++; } else if (e < nk) s = k[e].slot;
            }
            if (s) { c->fuse[a->def.index] = s; c->fuse[m->def.index] = -1; c->which[a->def.index] = 2 * j + q; break; }
         }
      }
      if (turn == 1) for (; c->nslot < c->room;) { int e = -1; for (int j = 0; j < nk; j++) if (!k[j].slot && (e < 0 || k[j].n > k[e].n)) e = j; if (e < 0) break; k[e].slot = slot(c, 2, 2u, k[e].x); }
   }
}

/* ---- operations */
static int cmp(struct cc *c, int op, int a, int b) { return op2(c, op, reg(c, R), a, b); }
static void choose(struct cc *c, int d, int cond, int a, int b) { op2(c, MOV, d, -1, b); cmov(c, d, cond, a); }     /* d is a new one */
/* a comparison of floats (they have an order, NaN has its place in it): a number can only be the second one; then it may come out the other way round. flip & 1: that is wanted; & 2: not at all */
static int compare(struct cc *c, int op, const nir_alu_src *a, const nir_alu_src *b, int flip, bool *inv)
{
   *inv = false;
   if (flip & 2 && nir_def_is_const(a->src.ssa) && !nir_def_is_const(b->src.ssa)) { int y = val(c, b->src.ssa, b->swizzle[0], ANY); uint32_t n = number(a->src.ssa, a->swizzle[0]); return op2(c, op, reg(c, R), K(c, R, c->v[y].file == F ? n & ~63u : n), y); }
   if (nir_def_is_const(a->src.ssa) && !nir_def_is_const(b->src.ssa)) { const nir_alu_src *t = a; a = b; b = t; if (op != FEQ) op = op == FLT ? FLE : FLT, *inv = true; }
   int x = val(c, a->src.ssa, a->swizzle[0], ANY), d = reg(c, R);
   if (nir_def_is_const(b->src.ssa)) { uint32_t n = number(b->src.ssa, b->swizzle[0]); return opi(c, op, d, x, c->v[x].file == F ? n & ~63u : n); }
   int y = val(c, b->src.ssa, b->swizzle[0], ANY); if (c->v[x].file != c->v[y].file) x = as(c, x, F), y = as(c, y, F);
   if (flip & 1 && op != FEQ) { *inv = true; return op2(c, op == FLT ? FLE : FLT, d, y, x); }
   return op2(c, op, d, x, y);
}
/* the smaller, or the greater one: d = b; if (a is better) d = a. What nobody needs any more is b; a number is a */
static void least(struct cc *c, nir_alu_instr *q, bool max)
{
   const nir_alu_src *a = &q->src[0], *b = &q->src[1], *t; if (nir_def_is_const(b->src.ssa) || (dies(c, a) && !dies(c, b) && !nir_def_is_const(a->src.ssa))) t = a, a = b, b = t;
   int y = val(c, b->src.ssa, b->swizzle[0], ANY), x = -1, e, d;
   if (nir_def_is_const(a->src.ssa)) {
      uint32_t n = number(a->src.ssa, a->swizzle[0]); if (c->v[y].file == F) n &= ~63u;
      if (max) e = opi(c, FLT, reg(c, R), y, n); else e = op2(c, FLT, reg(c, R), K(c, R, n), y);
      d = dst(c, &q->def, 0); op2(c, MOV, d, -1, y); cmovi(c, d, e, n); return;
   }
   x = val(c, a->src.ssa, a->swizzle[0], ANY); if (c->v[x].file != c->v[y].file) x = as(c, x, F), y = as(c, y, F);
   e = max ? cmp(c, FLT, y, x) : cmp(c, FLT, x, y); d = dst(c, &q->def, 0); choose(c, d, e, x, y);
}
static void pick(struct cc *c, nir_alu_instr *q)
{
   bool inv; int e = truth(c, q->src[0].src.ssa, q->src[0].swizzle[0], &inv), d; const nir_alu_src *a = &q->src[1 + inv], *b = &q->src[2 - inv]; const bool ka = nir_def_is_const(a->src.ssa), kb = nir_def_is_const(b->src.ssa);
   int y = kb ? -1 : val(c, b->src.ssa, b->swizzle[0], ANY), x = ka ? -1 : val(c, a->src.ssa, a->swizzle[0], ANY);
   d = dst(c, &q->def, 0); if (kb) opi(c, MOV, d, -1, number(b->src.ssa, b->swizzle[0])); else op2(c, MOV, d, -1, y);
   if (ka) cmovi(c, d, e, number(a->src.ssa, a->swizzle[0])); else cmov(c, d, e, x);
}
static bool other_way(struct cc *c, nir_alu_instr *a)                  /* a comparison for one choice: should it be the other way round, as what may be written over is the first one? */
{
   nir_src *u = list_is_singular(&a->def.uses) ? list_first_entry(&a->def.uses, nir_src, use_link) : NULL; if (!u || nir_src_is_if(u) || nir_src_use_instr(u)->type != nir_instr_type_alu) return false;
   nir_alu_instr *q = nir_instr_as_alu(nir_src_use_instr(u)); if (q->op != nir_op_bcsel || u != &q->src[0].src) return false;
   const bool ka = nir_src_is_const(q->src[1].src), kb = nir_src_is_const(q->src[2].src); if (ka) return false;
   return kb || (!list_is_singular(&q->src[2].src.ssa->uses) && list_is_singular(&q->src[1].src.ssa->uses));
}
static int wanted(struct cc *c, nir_alu_instr *a)
{
   nir_foreach_use_including_if(u, &a->def) if (nir_src_is_if(u) || nir_src_use_instr(u)->type != nir_instr_type_alu || nir_instr_as_alu(nir_src_use_instr(u))->op != nir_op_b2f32) return other_way(c, a);
   return 2;
}

static void alu(struct cc *c, nir_alu_instr *a)
{
   const nir_op_info *q = &nir_op_infos[a->op]; int d, s[4] = { -1, -1, -1, -1 }; bool i0 = false, i1 = false;

   if (a->op == nir_op_mov || nir_op_is_vec(a->op)) {     /* (no copy, just another name) */
      for (unsigned j = 0; j < a->def.num_components; j++) {
         const nir_alu_src *p = &a->src[a->op == nir_op_mov ? 0 : j]; int e = p->swizzle[a->op == nir_op_mov ? j : 0], x = nir_src_is_const(p->src) ? -1 : c->at[c->def[p->src.ssa->index] + e];
         if (x >= 0 && !c->v[x >> 1].many) { c->at[c->def[a->def.index] + j] = x; continue; }
         x = val(c, p->src.ssa, e, c->file[a->def.index]); if (!c->v[x].many) set(c, &a->def, j, x); else op2(c, MOV, dst(c, &a->def, j), -1, x);
      }
      return;
   }
   if (a->def.num_components != 1 || a->def.bit_size == 64 || a->def.bit_size == 8) NO("%s with %u x %u bits", q->name, a->def.num_components, a->def.bit_size);
   if (c->fuse[a->def.index] < 0) return;
   switch (a->op) {
   case nir_op_flt: d = compare(c, FLT, &a->src[0], &a->src[1], wanted(c, a), &i0); AT(0) = 2 * d + i0; return;
   case nir_op_fge: d = compare(c, FLE, &a->src[1], &a->src[0], wanted(c, a), &i0); AT(0) = 2 * d + i0; return;
   case nir_op_feq: case nir_op_fneu: d = compare(c, FEQ, &a->src[0], &a->src[1], false, &i0); AT(0) = 2 * d + (a->op == nir_op_fneu); return;
   case nir_op_fmin: case nir_op_fmax: least(c, a, a->op == nir_op_fmax); return;
   case nir_op_bcsel: if (a->def.bit_size == 1) break; pick(c, a); return;
   case nir_op_inot: if (a->def.bit_size != 1) break; d = truth(c, a->src[0].src.ssa, a->src[0].swizzle[0], &i0); if (c->v[d].many) d = op2(c, MOV, reg(c, R), -1, d); AT(0) = 2 * d + !i0; return;
   case nir_op_iand: case nir_op_ior: case nir_op_ixor: case nir_op_ieq: case nir_op_ine: {
      if (nir_src_bit_size(a->src[0].src) != 1) break;
      int x = truth(c, a->src[0].src.ssa, a->src[0].swizzle[0], &i0), y = truth(c, a->src[1].src.ssa, a->src[1].swizzle[0], &i1); bool o = a->op == nir_op_ior; d = reg(c, R);
      if (a->op != nir_op_iand && !o) { op2(c, XOR, d, x, y); AT(0) = 2 * d + (i0 ^ i1 ^ (a->op == nir_op_ieq)); return; }
      i0 ^= o; i1 ^= o; if (i0 == i1) op2(c, i0 ? OR : AND, d, x, y); else op2(c, CLTU, d, i0 ? x : y, i0 ? y : x);      /* (not x, and y: x < y) */
      AT(0) = 2 * d + (o ^ (i0 && i1)); return; }
   case nir_op_b2i32: case nir_op_b2f32:
      d = truth(c, a->src[0].src.ssa, a->src[0].swizzle[0], &i0);
      if (a->op == nir_op_b2i32) { if (i0) opi(c, XOR, dst(c, &a->def, 0), d, 1); else if (c->v[d].many) op2(c, MOV, dst(c, &a->def, 0), -1, d); else set(c, &a->def, 0, d); }
      else if (i0) { int e = dst(c, &a->def, 0); opi(c, MOV, e, -1, 0x3F800000); cmovi(c, e, d, 0); } else fp(c, FCVTU, set(c, &a->def, 0, reg(c, F)), d, -1);
      return;
   case nir_op_ilt: case nir_op_ige: case nir_op_ult: case nir_op_uge: {       /* (n < x: not x < n + 1) */
      const nir_alu_src *x = &a->src[0], *y = &a->src[1]; int op = a->op == nir_op_ilt || a->op == nir_op_ige ? CLT : CLTU; bool inv = a->op == nir_op_ige || a->op == nir_op_uge; if (nir_src_bit_size(x->src) != 32) break;
      if (nir_src_is_const(x->src)) { uint32_t n = number(x->src.ssa, x->swizzle[0]); if (n == (op == CLT ? 0x7FFFFFFFu : ~0u)) break; d = opi(c, op, reg(c, R), val(c, y->src.ssa, y->swizzle[0], ANY), n + 1); inv = !inv; }
      else if (nir_src_is_const(y->src)) d = opi(c, op, reg(c, R), val(c, x->src.ssa, x->swizzle[0], ANY), number(y->src.ssa, y->swizzle[0]));
      else { int e = val(c, x->src.ssa, x->swizzle[0], ANY); d = cmp(c, op, e, val(c, y->src.ssa, y->swizzle[0], ANY)); }
      AT(0) = 2 * d + inv; return; }
   case nir_op_fadd: if (c->fuse[a->def.index] > 0) {
      int j = c->which[a->def.index] >> 1, k = c->which[a->def.index] & 1; nir_alu_instr *m = nir_def_as_alu(a->src[j].src.ssa); int x = val(c, m->src[!k].src.ssa, m->src[!k].swizzle[0], F), y = val(c, a->src[!j].src.ssa, a->src[!j].swizzle[0], F);
      fmak(c, FMA, dst(c, &a->def, 0), x, y, c->fuse[a->def.index]); return; }
      break;
   case nir_op_fmul: for (int j = 0; j < 2; j++) {
      nir_def *f = a->src[j].src.ssa, *o = a->src[!j].src.ssa; if (nir_def_is_const(f) && number(f, a->src[j].swizzle[0]) == 0x40000000) { int x = val(c, o, a->src[!j].swizzle[0], F); fp(c, FADD, dst(c, &a->def, 0), x, x); return; }
      if (in_slot(c, f) && list_is_singular(&f->uses) && have(c, HAVE_C + F, ubo_const(c, f, a->src[j].swizzle[0])) < 0) { int x = val(c, o, a->src[!j].swizzle[0], F); fmak(c, FMA, dst(c, &a->def, 0), x, K(c, F, 0), ubo_const(c, f, a->src[j].swizzle[0])); return; } }
      break;
   default: break;
   }

   for (int j = 0; j < q->num_inputs; j++) {
      bool f = nir_alu_type_get_base_type(q->input_types[j]) == nir_type_float;
      if (j == 1 && q->num_inputs == 2 && !f && nir_src_is_const(a->src[1].src) && a->op != nir_op_ilt && a->op != nir_op_ult && a->op != nir_op_ige && a->op != nir_op_uge && a->op != nir_op_imin && a->op != nir_op_imax && a->op != nir_op_umin && a->op != nir_op_umax) continue;       /* (part of the instruction) */
      s[j] = val(c, a->src[j].src.ssa, a->src[j].swizzle[0], a->op == nir_op_fneg || a->op == nir_op_fabs ? ANY : f ? F : a->op == nir_op_i2f32 || a->op == nir_op_u2f32 ? R : ANY);
   }
   nir_const_value *kv = q->num_inputs == 2 && s[1] < 0 ? &nir_src_as_load_const(a->src[1].src)->value[a->src[1].swizzle[0]] : NULL; unsigned kb = kv ? nir_src_bit_size(a->src[1].src) : 0; uint32_t k = !kv ? 0 : kb == 1 ? kv->b : kb == 16 ? kv->u16 : kv->u32; int t;
   d = dst(c, &a->def, 0);
#define I2(op) (s[1] < 0 ? opi(c, op, d, s[0], k) : op2(c, op, d, s[0], s[1]))
   switch (a->op) {
   case nir_op_fadd: fp(c, FADD, d, s[0], s[1]); break;
   case nir_op_fsub: fp(c, FSUB, d, s[0], s[1]); break;
   case nir_op_fmul: fp(c, FMUL, d, s[0], s[1]); break;
   case nir_op_fmad: case nir_op_ffma: case nir_op_ffma_weak: t = fp(c, FMUL, reg(c, F), s[0], s[1]); fp(c, FADD, d, t, s[2]); break;
   case nir_op_frcp: fp(c, FRCP, d, s[0], -1); break;      /* (the next six: tg_more & 32) */
   case nir_op_frsq: fp(c, FRCP | 1ull << 32, d, s[0], -1); break;
   case nir_op_fsqrt: fp(c, FRCP | 2ull << 32, d, s[0], -1); break;
   case nir_op_fexp2: fp(c, FRCP | 3ull << 32, d, s[0], -1); break;
   case nir_op_flog2: fp(c, FRCP | 4ull << 32, d, s[0], -1); break;
   case nir_op_fsin_normalized_2_pi: fp(c, FRCP | 5ull << 32, d, s[0], -1); break;
   case nir_op_fcos_normalized_2_pi: fp(c, FRCP | 6ull << 32, d, s[0], -1); break;
   case nir_op_fneg: opi(c, XOR, d, s[0], 0x80000000); break;
   case nir_op_fabs: opi(c, AND, d, s[0], 0x7FFFFFFF); break;
   case nir_op_fsat: if (tg_more & 1) { opi(c, FSAT, d, s[0], 0); break; } t = reg(c, F); choose(c, t, cmp(c, FLT, KF(c, 0), s[0]), s[0], KF(c, 0)); choose(c, d, cmp(c, FLT, t, KF(c, 1)), t, KF(c, 1)); break;
   case nir_op_bcsel: choose(c, d, s[0], s[1], s[2]); break;
   case nir_op_u2u32: case nir_op_u2u16: case nir_op_i2i16: opi(c, AND, d, s[0], nir_src_bit_size(a->src[0].src) == 1 ? 1 : 0xFFFF); break;
   case nir_op_i2i32: opi(c, SUB, d, opi(c, XOR, reg(c, R), s[0], 0x8000), 0x8000); break;
   case nir_op_f2i16: case nir_op_f2u16: fp(c, FCVTI, d, s[0], -1); break;
   case nir_op_i2f32: fp(c, FCVTS, d, s[0], -1); break;                        /* (from 16 bits: lower()) */
   case nir_op_u2f32: fp(c, FCVTU, d, s[0], -1); break;
   case nir_op_iadd: I2(ADD); break;
   case nir_op_isub: I2(SUB); break;
   case nir_op_imul: I2(MUL); break;
   case nir_op_iand: I2(AND); break;
   case nir_op_ior: I2(OR); break;
   case nir_op_ixor: I2(XOR); break;
   case nir_op_ishl: I2(SHL); break;
   case nir_op_ushr: I2(SHR); break;
   case nir_op_inot: opi(c, XOR, d, s[0], a->def.bit_size == 1 ? 1 : ~0u); break;
   case nir_op_ineg: op2(c, SUB, d, K(c, R, 0), s[0]); break;
   case nir_op_iabs: choose(c, d, opi(c, CLT, reg(c, R), s[0], 0), op2(c, SUB, reg(c, R), K(c, R, 0), s[0]), s[0]); break;
   case nir_op_ieq: I2(CEQ); break;
   case nir_op_ine: I2(CEQ); AT(0) = 2 * d + 1; break;
   case nir_op_ilt: op2(c, CLT, d, s[0], s[1]); break;
   case nir_op_ult: op2(c, CLTU, d, s[0], s[1]); break;
   case nir_op_ige: op2(c, CLT, d, s[0], s[1]); AT(0) = 2 * d + 1; break;
   case nir_op_uge: op2(c, CLTU, d, s[0], s[1]); AT(0) = 2 * d + 1; break;
   case nir_op_imin: choose(c, d, cmp(c, CLT, s[0], s[1]), s[0], s[1]); break;
   case nir_op_imax: choose(c, d, cmp(c, CLT, s[1], s[0]), s[0], s[1]); break;
   case nir_op_umin: choose(c, d, cmp(c, CLTU, s[0], s[1]), s[0], s[1]); break;
   case nir_op_umax: choose(c, d, cmp(c, CLTU, s[1], s[0]), s[0], s[1]); break;
   default: NO("operation %s", q->name);
   }
}

/* a word of a constant buffer: in c[16] .. if there is room (scan(); then lazy()), or from the memory */
static void ubo(struct cc *c, nir_intrinsic_instr *i)
{
   if (!nir_src_is_const(i->src[0]) || nir_src_as_uint(i->src[0]) > 3 || i->def.bit_size != 32) NO("a buffer of constants that is not known");
   if (in_slot(c, &i->def)) return;
   uint32_t b = nir_src_as_uint(i->src[0]), at = nir_src_is_const(i->src[1]) ? nir_src_as_uint(i->src[1]) : 0; int base = -1;
   int al = nir_src_is_const(i->src[1]) ? 1 : nir_intrinsic_align_mul(i) % 8 ? 0 : nir_intrinsic_align_offset(i) % 8 == 4 ? 2 : nir_intrinsic_align_offset(i) % 8 ? 0 : 1;

   for (int j = 0; j < i->def.num_components; j++) {
      if (!(nir_def_components_read(&i->def) >> j & 1)) continue;
      if (base < 0) { base = ldk(c, R, slot_half(c, TG_C_UBO + 4 * b)); if (!nir_src_is_const(i->src[1])) base = op2(c, ADD, reg(c, R), base, opi(c, AND, reg(c, R), opi(c, SHR, reg(c, R), val(c, i->src[1].ssa, 0, R), 1), 0x7FFF)); }   /* (a buffer has up to 64 KB. A number that is nonsense must not lead out of the memory: there the circuit may wait for ever) */
      put(c, NORMAL, word(LD, true, (at + 4 * j) / 2), dst(c, &i->def, j), base, -1)->al = al;
   }
}

/* an input of the pixel shader.
 * A triangle has room for 28 numbers. If the flat ones do not fit, they are in the memory (far): one number says where, and each is read where it is used */
static bool is_flat(struct cc *c, int loc, int comp, int kind) { return kind == 2 || (loc < 64 && c->k->flat[loc / 8] >> (4 * (loc % 8) + comp) & 1); }
static int far(struct cc *c, int loc, int comp)
{
   for (int j = 0; j < c->nfar; j++) if (c->far[j].loc == loc && c->far[j].comp == comp) return j;
   if (c->nfar == 48) NO("more than 48 flat inputs of a pixel shader");
   if (!c->nfar) { c->far_at = numbers(c, 1); uint32_t *q = c->in + 4 * c->nin++; q[0] = ~0u; q[1] = TG_C_FAR; q[2] = 3; q[3] = c->far_at; }
   uint32_t *q = c->in + 4 * c->nin++; q[0] = loc; q[1] = comp; q[2] = 4; q[3] = c->nfar; c->far[c->nfar].loc = loc; c->far[c->nfar].comp = comp; return c->nfar++;
}
static int far_base(struct cc *c) { int r = have(c, HAVE_FAR, 0); return r >= 0 ? r : keep(c, HAVE_FAR, 0, opi(c, LDK, reg(c, R), -1, enc(c->far_at))); }
static int varying(struct cc *c, int loc, int comp, int kind)          /* which one it is; the first time it gets its numbers */
{
   for (int j = 0; j < c->nvar; j++) if (c->var[j].loc == loc && c->var[j].comp == comp) return j;
   if (is_flat(c, loc, comp, kind)) kind = 2;
   if (c->nvar == 64) NO("too many inputs of a pixel shader");
   int n = numbers(c, kind == 2 ? 1 : 3); uint32_t *q = c->in + 4 * c->nin++; q[0] = loc; q[1] = comp; q[2] = kind; q[3] = n;
   c->var[c->nvar].loc = loc; c->var[c->nvar].comp = comp; c->var[c->nvar].n = n; c->var[c->nvar].kind = kind; return c->nvar++;
}
static int value(struct cc *c, int e, int file)          /* what it is here */
{
   if (c->var[e].kind == 2) return ldk(c, file, enc(c->var[e].n));
   int r = have(c, HAVE_IN, e); if (r >= 0) return r;
   r = plane(c, c->var[e].n); return keep(c, HAVE_IN, e, c->var[e].kind ? r : fp(c, FMUL, reg(c, F), r, c->w));
}
static int clamp16(struct cc *c, int x, int lo, int hi) { return fp(c, MIN16, reg(c, R), fp(c, MAX16, reg(c, R), x, lo), hi); }
/* a coordinate -> the texel(s): x0, x1 and how far between them, 0 .. 255 */
static void coord(struct cc *c, int u, int unit, int shift, int wrap, bool linear, int *x0, int *x1, int *fr)
{
   uint32_t b = TG_C_TEX + 16 * unit + 8; int nf = ldk(c, F, shift ? slot(c, 6, 1u, b, 2u, 16u, F_SHR, F_ITOF) : slot(c, 6, 1u, b, 2u, 65535u, F_AND, F_ITOF)), last = opi(c, SUB, reg(c, R), fp(c, FCVTI, reg(c, R), nf, -1), 1), zero = K(c, R, 0);

   if (wrap) {                                            /* the part behind the point; far away the number has none */
      int t = fp(c, FCVTS, reg(c, F), fp(c, FCVTI, reg(c, R), u, -1), -1), g = fp(c, FSUB, reg(c, F), u, t), h = reg(c, F); choose(c, h, cmp(c, FLT, g, KF(c, 0)), fp(c, FADD, reg(c, F), g, KF(c, 1)), g); u = h;
   }
   if (!linear) { *x0 = clamp16(c, fp(c, FMULI, reg(c, R), u, nf), zero, last); return; }
   int p = fp(c, FMUL, reg(c, F), u, nf), i, q;           /* in 1/256 of a texel, + 1 texel: never negative where it matters */
   p = fp(c, FADD, reg(c, F), p, KF(c, .5f)); i = fp(c, FCVTI, reg(c, R), p, -1); i = clamp16(c, i, zero, opi(c, ADD, reg(c, R), last, 1));
   q = fp(c, FSUB, reg(c, F), p, fp(c, FCVTS, reg(c, F), i, -1)); q = fp(c, FMULI, reg(c, R), q, KF(c, 256)); *fr = clamp16(c, q, zero, K(c, R, 255));
   *x0 = opi(c, SUB, reg(c, R), i, 1); *x1 = i;
   if (wrap) {
      int y = reg(c, R), z = reg(c, R); choose(c, y, opi(c, CEQ, reg(c, R), i, 0), last, *x0); choose(c, z, cmp(c, CLT, last, i), zero, i); *x0 = y; *x1 = z;
   } else { *x0 = fp(c, MAX16, reg(c, R), *x0, zero); *x1 = fp(c, MIN16, reg(c, R), i, last); }
}
static int lerp8(struct cc *c, int a, int b, int f, int g) { return op2(c, ADD, reg(c, R), op2(c, MUL, reg(c, R), a, g), op2(c, MUL, reg(c, R), b, f)); }
static void tex(struct cc *c, nir_tex_instr *t)
{
   int u = -1, v = -1, x0, x1 = 0, y0, y1 = 0, fx = 0, fy = 0; unsigned n = t->texture_index; uint32_t used = nir_def_components_read(&t->def);

   if (t->op != nir_texop_tex && t->op != nir_texop_txl && t->op != nir_texop_txb) NO("texture operation %d", t->op);
   if (t->sampler_dim != GLSL_SAMPLER_DIM_2D && t->sampler_dim != GLSL_SAMPLER_DIM_EXTERNAL) NO("a texture of another kind than 2D");
   if (t->is_array || t->is_shadow || n > 3 || t->sampler_index != n || t->def.bit_size != 32) NO("a texture array, shadow or more than 4 textures");
   for (unsigned j = 0; j < t->num_srcs; j++) {
      if (t->src[j].src_type == nir_tex_src_coord) u = val(c, t->src[j].src.ssa, 0, F), v = val(c, t->src[j].src.ssa, 1, F);
      else if (t->src[j].src_type != nir_tex_src_lod && t->src[j].src_type != nir_tex_src_bias) NO("texture source %d", t->src[j].src_type);
   }
   bool lin = c->k->samp[n].linear; coord(c, u, n, 0, c->k->samp[n].wrap_s, lin, &x0, &x1, &fx); coord(c, v, n, 1, c->k->samp[n].wrap_t, lin, &y0, &y1, &fy);
   uint32_t b = TG_C_TEX + 16 * n; int base = ldk(c, R, slot_half(c, b)), w2 = ldk(c, R, slot(c, 8, 1u, b + 8, 2u, 65535u, F_AND, 2u, 1u, F_SHL)), tx[4], px = -1;
   for (int j = 0; j < (lin ? 4 : 1); j++) {
      int a = op2(c, ADD, reg(c, R), op2(c, MUL, reg(c, R), j & 2 ? y1 : y0, w2), opi(c, SHL, reg(c, R), j & 1 ? x1 : x0, 1)); tx[j] = reg(c, R); put(c, NORMAL, word(LD, true, 0), tx[j], op2(c, ADD, reg(c, R), base, a), -1);
   }
   if (lin && (tg_more & 3) == 3) {
      px4(c, SETF, 0, -1, fx, -1); int a = px4(c, LERP8, 0, reg(c, R), tx[0], tx[1]), e = px4(c, LERP8, 0, reg(c, R), tx[2], tx[3]); px4(c, SETF, 0, -1, fy, -1); a = px4(c, LERP8, 0, reg(c, R), a, e);
      for (int j = 0; j < 4; j++) if (used >> j & 1) fp(c, FMUL, dst(c, &t->def, j), fp(c, FCVTU | FIELD(4 + j), reg(c, F), a, -1), KF(c, 1 / 255.f));
      return;
   }
   if (lin) {
      int gx = op2(c, SUB, reg(c, R), K(c, R, 256), fx), gy = op2(c, SUB, reg(c, R), K(c, R, 256), fy), h[2] = { -1, -1 }; const uint32_t M = 0x00FF00FF;
      for (int p = 0; p < 2; p++) {
         int q[4]; if (!(used & (p ? 10 : 5))) continue;
         for (int j = 0; j < 4; j++) q[j] = opi(c, AND, reg(c, R), p ? opi(c, SHR, reg(c, R), tx[j], 8) : tx[j], M);
         int a = opi(c, AND, reg(c, R), opi(c, SHR, reg(c, R), lerp8(c, q[0], q[1], fx, gx), 8), M), e = opi(c, AND, reg(c, R), opi(c, SHR, reg(c, R), lerp8(c, q[2], q[3], fx, gx), 8), M);
         h[p] = opi(c, AND, reg(c, R), opi(c, SHR, reg(c, R), opi(c, ADD, reg(c, R), lerp8(c, a, e, fy, gy), 0x00800080), 8), M);
      }
      for (int j = 0; j < 4; j++) if (used >> j & 1) fp(c, FMUL, dst(c, &t->def, j), tg_more & 1 ? fp(c, FCVTU | FIELD(4 + (j & 2)), reg(c, F), h[j & 1], -1) : fp(c, FCVTU, reg(c, F), j & 2 ? opi(c, SHR, reg(c, R), h[j & 1], 16) : h[j & 1], -1), KF(c, 1 / 255.f));
      return;
   }
   px = tx[0];
   for (int j = 0; j < 4; j++) if (used >> j & 1) fp(c, FMUL, dst(c, &t->def, j), tg_more & 1 ? fp(c, FCVTU | FIELD(4 + j), reg(c, F), px, -1) : fp(c, FCVTU, reg(c, F), opi(c, AND, reg(c, R), j ? opi(c, SHR, reg(c, R), px, 8 * j) : px, 255), -1), KF(c, 1 / 255.f));
}


static int in_kind(const nir_intrinsic_instr *i)
{
   int mode = i->intrinsic == nir_intrinsic_load_interpolated_input ? (int)nir_intrinsic_interp_mode(nir_def_as_intrinsic(i->src[0].ssa)) : INTERP_MODE_FLAT; return mode == INTERP_MODE_FLAT ? 2 : mode == INTERP_MODE_NOPERSPECTIVE ? 1 : 0;
}
static void inputs(struct cc *c)                           /* their places, in the order of their locations: the driver has one list for the opaque and the blended program of a shader, and those may come from different tries */
{
   uint8_t kind[256] = { 0 }; int flat = 0;
   nir_foreach_block(b, c->f) nir_foreach_instr(q, b) {
      if (q->type != nir_instr_type_intrinsic) continue;
      nir_intrinsic_instr *i = nir_instr_as_intrinsic(q); int o = i->intrinsic == nir_intrinsic_load_interpolated_input; if ((!o && i->intrinsic != nir_intrinsic_load_input) || !nir_src_is_const(i->src[o])) continue;
      int l = nir_intrinsic_io_semantics(i).location + nir_src_as_uint(i->src[o]); if (l > 63 || l == VARYING_SLOT_POS || l == VARYING_SLOT_FACE || l == VARYING_SLOT_PNTC) NO("input %d of a pixel shader", l);
      for (int j = 0, e = nir_intrinsic_component(i); j < i->def.num_components && e < 4; j++, e++) if (nir_def_components_read(&i->def) >> j & 1) kind[4 * l + e] = is_flat(c, l, e, in_kind(i)) ? 3 : 1 + in_kind(i);
   }
   for (int e = 0; e < 256; e++) { if (kind[e] && kind[e] < 3) varying(c, e / 4, e % 4, kind[e] - 1); flat += kind[e] == 3; }
   c->any_far = c->number + flat > 28;                     /* (then it is known if the flat ones fit) */
   for (int e = 0; e < 256; e++) if (kind[e] == 3) { if (c->any_far) far(c, e / 4, e % 4); else varying(c, e / 4, e % 4, 2); }
}

/* what lies in the constants or, as a flat input, in the numbers of the triangle, is read where it is used; one in the memory too, where registers are few */
static int lazy(struct cc *c, nir_instr *p, int comp, int file)
{
   nir_intrinsic_instr *i = p->type == nir_instr_type_intrinsic ? nir_instr_as_intrinsic(p) : NULL; if (!i || i->def.bit_size != 32) return -1;
   if (in_slot(c, &i->def)) return ldk(c, file, ubo_const(c, &i->def, comp));
   int o = i->intrinsic == nir_intrinsic_load_interpolated_input; if (c->s->info.stage == MESA_SHADER_VERTEX || (!o && i->intrinsic != nir_intrinsic_load_input) || !nir_src_is_const(i->src[o])) return -1;
   int l = nir_intrinsic_io_semantics(i).location + nir_src_as_uint(i->src[o]), q = nir_intrinsic_component(i) + comp; if (!is_flat(c, l, q, in_kind(i))) return -1;
   if (!c->any_far) return value(c, varying(c, l, q, in_kind(i)), file);
   int d = far(c, l, q), at = far_base(c); o = reg(c, file); put(c, NORMAL, word(LD, true, 2 * d), o, at, -1)->al = 1; return o;
}
#define AT1(d) c->at[c->def[(d)->index]]
static void intrinsic(struct cc *c, nir_intrinsic_instr *i)
{
   bool vs = c->s->info.stage == MESA_SHADER_VERTEX;

   switch (i->intrinsic) {
   case nir_intrinsic_decl_reg: if (nir_intrinsic_num_array_elems(i) || nir_intrinsic_num_components(i) != 1) NO("an array of registers"); c->v[dst(c, &i->def, 0)].many = true; break;
   case nir_intrinsic_load_reg: AT1(&i->def) = AT1(i->src[0].ssa); break;      /* (nir_trivialize_registers(): nothing is written there before the last one has read it) */
   case nir_intrinsic_store_reg: { int r = AT1(i->src[1].ssa) >> 1; if (nir_src_is_const(i->src[0])) { opi(c, MOV, r, -1, number(i->src[0].ssa, 0)); break; } op2(c, MOV, r, -1, val(c, i->src[0].ssa, 0, ANY)); break; }
   case nir_intrinsic_load_ubo: ubo(c, i); break;
   case nir_intrinsic_load_barycentric_pixel: case nir_intrinsic_load_barycentric_centroid: case nir_intrinsic_load_barycentric_sample: break;
   case nir_intrinsic_load_interpolated_input: case nir_intrinsic_load_input: {
      int o = i->intrinsic == nir_intrinsic_load_interpolated_input; nir_io_semantics m = nir_intrinsic_io_semantics(i); int q = nir_intrinsic_component(i); if (!nir_src_is_const(i->src[o])) NO("an input with an unknown number");
      int l = m.location + nir_src_as_uint(i->src[o]); uint32_t used = nir_def_components_read(&i->def);

      if (!vs) {
         for (int j = 0; j < i->def.num_components; j++) if (used >> j & 1) {
            if (!is_flat(c, l, q + j, in_kind(i))) set(c, &i->def, j, value(c, varying(c, l, q + j, in_kind(i)), F));
            else if (c->any_far) { int e = far(c, l, q + j), at = far_base(c); put(c, NORMAL, word(LD, true, 2 * e), dst(c, &i->def, j), at, -1)->al = 1; }      /* (else: lazy()) */
         }
         break;
      }
      int at = nir_intrinsic_base(i) + nir_src_as_uint(i->src[o]), a = -1, t = -1, kind; if (at > 15) NO("more than 16 attributes"); kind = c->k->attr[at].kind;
      if (kind) {
         const uint32_t key = (uint32_t)c->k->attr[at].stride << 8 | c->k->attr[at].vb; a = have(c, HAVE_VB, key);
         if (a < 0) a = keep(c, HAVE_VB, key, op2(c, ADD, reg(c, R), opi(c, MUL, reg(c, R), c->vid, c->k->attr[at].stride / 2), opi(c, LDK, reg(c, R), -1, slot_half(c, TG_C_VBO + 4 * c->k->attr[at].vb))));
      }
      if (kind == 5) put(c, NORMAL, word(LD, true, c->k->attr[at].at / 2), t = reg(c, R), a, -1);
      for (int j = 0; j < i->def.num_components; j++) {
         int e = q + j; if (!(used >> j & 1)) continue;
         if (kind == 5) { int x = fp(c, FMUL, reg(c, F), tg_more & 1 ? fp(c, FCVTU | FIELD(4 + e), reg(c, F), t, -1) : fp(c, FCVTU, reg(c, F), opi(c, AND, reg(c, R), opi(c, SHR, reg(c, R), t, 8 * e), 255), -1), KF(c, 1 / 255.f)); set(c, &i->def, j, x); }
         else if (e < kind) put(c, NORMAL, word(LD, true, (c->k->attr[at].at + 4 * e) / 2), dst(c, &i->def, j), a, -1)->al = c->k->attr[at].stride % 8 == 0;
         else set(c, &i->def, j, K(c, c->file[i->def.index], e == 3 ? 0x3F800000 : 0));
      }
      break; }
   case nir_intrinsic_load_frag_coord: {
      uint32_t used = nir_def_components_read(&i->def); const bool below = !c->s->info.fs.origin_upper_left;      /* (c[0], 4, 8: where this part of the picture begins, and its rows from below: tg_pipe.c) */
      for (int j = 0; j < 2; j++) if (used >> j & 1) {
         int x = fp(c, FCVTU, reg(c, F), fixed(c, R, 2 + j), -1), at = ldk(c, F, slot(c, 2, 1u, j && below ? 8u : 4u * j)); x = j && below ? fp(c, FSUB, reg(c, F), at, x) : fp(c, FADD, reg(c, F), x, at); c->pixel_y |= j;
         set(c, &i->def, j, c->s->info.fs.pixel_center_integer ? fp(c, FADD, reg(c, F), x, KF(c, -.5f)) : x);
      }
      if (used & 4) set(c, &i->def, 2, fp(c, FMUL, reg(c, F), fp(c, FADD, reg(c, F), plane(c, 0), KF(c, 32768)), KF(c, 1 / 65535.f)));
      if (used & 8) set(c, &i->def, 3, plane(c, 3));
      break; }
   case nir_intrinsic_store_output: {
      nir_io_semantics m = nir_intrinsic_io_semantics(i); int q = nir_intrinsic_component(i); if (!nir_src_is_const(i->src[1])) NO("an output with an unknown number"); int l = m.location + nir_src_as_uint(i->src[1]);

      if (!vs && l != FRAG_RESULT_COLOR && l != FRAG_RESULT_DATA0) NO("output %d of a pixel shader", l);
      if (!vs && m.dual_source_blend_index) NO("two colours a pixel");
      for (unsigned j = 0; j < nir_src_num_components(i->src[0]); j++) {
         if (!(nir_intrinsic_write_mask(i) >> j & 1)) continue;
         if (!vs) { int x = val(c, i->src[0].ssa, j, F); c->has_color = true; if (!c->plain_out) op2(c, MOV, c->o[q + j], -1, x); else c->o[q + j] = c->v[x].many ? op2(c, MOV, reg(c, F), -1, x) : x; continue; }
         int o = -1; uint32_t id = l == VARYING_SLOT_POS ? 0x100 : l; if (l == VARYING_SLOT_CLIP_DIST0 || l == VARYING_SLOT_CLIP_DIST1) NO("clip distances");
         for (int e = 0; e < c->nout; e++) if (c->outw[3 * e] == id && c->outw[3 * e + 1] == q + j) o = e;
         if (o < 0) { if (c->nout == 64) NO("more than 64 numbers a vertex"); o = c->nout++; c->outw[3 * o] = id; c->outw[3 * o + 1] = q + j; c->outw[3 * o + 2] = o; }
         bool even = nir_src_is_const(i->src[0]) && !(nir_src_comp_as_uint(i->src[0], j) & 63); int x = val(c, i->src[0].ssa, j, !nir_src_is_const(i->src[0]) ? ANY : even && tg_more & 8 ? F : R);      /* (a number like 1.0 with the floats: it may go together with one of them) */ put(c, NORMAL, word(ST, false, 2 * o), -1, c->vrec, x)->al = 1;
      }
      break; }
   case nir_intrinsic_ddx: case nir_intrinsic_ddy: {       /* of an input: derivatives() leaves only those. Its plane's step, and what the division by w does to it */
      bool y = i->intrinsic == nir_intrinsic_ddy;
      for (int j = 0; j < i->def.num_components; j++) {
         nir_scalar x = nir_scalar_chase_movs(nir_get_scalar(i->src[0].ssa, j)); nir_intrinsic_instr *p = nir_scalar_is_intrinsic(x) ? nir_def_as_intrinsic(x.def) : NULL;
         if (!p || p->intrinsic != nir_intrinsic_load_interpolated_input || !nir_src_is_const(p->src[1])) NO("the steps from pixel to pixel of a value that is no sum or product of inputs");
         int l = nir_intrinsic_io_semantics(p).location + nir_src_as_uint(p->src[1]), q = nir_intrinsic_component(p) + x.comp; if (is_flat(c, l, q, in_kind(p))) { set(c, &i->def, j, K(c, F, 0)); continue; }
         int e = varying(c, l, q, in_kind(p)), s = ldk(c, F, enc(c->var[e].n + 1 + y));
         int w = KF(c, 16);                                 /* (steps for 1/16 pixel) */
         if (!c->var[e].kind) { int o = w; w = have(c, HAVE_STEP, 0); if (w < 0) w = keep(c, HAVE_STEP, 0, fp(c, FMUL, reg(c, F), c->w, o)); s = fp(c, FSUB, reg(c, F), s, fp(c, FMUL, reg(c, F), value(c, e, F), ldk(c, F, enc(4 + y)))); }
         fp(c, FMUL, dst(c, &i->def, j), s, w);
      }
      break; }
   case nir_intrinsic_demote: case nir_intrinsic_terminate: opi(c, MOV, c->kill, -1, 1); break;
   case nir_intrinsic_demote_if: case nir_intrinsic_terminate_if: op2(c, OR, c->kill, c->kill, val(c, i->src[0].ssa, 0, R)); break;
   case nir_intrinsic_load_vertex_id: case nir_intrinsic_load_vertex_id_zero_base: case nir_intrinsic_load_instance_id: case nir_intrinsic_load_base_instance:
      if (c->k->ids) {
         int e = i->intrinsic == nir_intrinsic_load_vertex_id ? 0 : i->intrinsic == nir_intrinsic_load_instance_id ? 1 : i->intrinsic == nir_intrinsic_load_base_instance ? 2 : 3, a = op2(c, ADD, reg(c, R), opi(c, MUL, reg(c, R), c->vid, c->k->ids_stride / 2), ldk(c, R, slot_half(c, TG_C_VBO + 4 * (c->k->ids - 1))));
         put(c, NORMAL, word(LD, true, 2 * (c->k->ids_at + e)), dst(c, &i->def, 0), a, -1); break;
      }
      if (i->intrinsic == nir_intrinsic_load_instance_id || i->intrinsic == nir_intrinsic_load_base_instance) { opi(c, MOV, dst(c, &i->def, 0), -1, 0); break; }
      op2(c, MOV, dst(c, &i->def, 0), -1, c->vid); break;
   default: NO("%s", nir_intrinsic_infos[i->intrinsic].name);
   }
}

/* ---- branches. A break or continue sets a mark; what follows the "if" that it is in is skipped where a mark is set */
static bool jumps(struct exec_list *l)
{
   foreach_list_typed(nir_cf_node, n, node, l) {
      if (n->type == nir_cf_node_block && nir_block_ends_in_jump(nir_cf_node_as_block(n))) return true;
      if (n->type == nir_cf_node_if && (jumps(&nir_cf_node_as_if(n)->then_list) || jumps(&nir_cf_node_as_if(n)->else_list))) return true;
   }
   return false;
}
static bool goes_on(struct exec_list *l)                   /* (is there a continue?) */
{
   foreach_list_typed(nir_cf_node, n, node, l) {
      if (n->type == nir_cf_node_block && nir_block_ends_in_jump(nir_cf_node_as_block(n)) && nir_instr_as_jump(nir_block_last_instr(nir_cf_node_as_block(n)))->type == nir_jump_continue) return true;
      if (n->type == nir_cf_node_if && (goes_on(&nir_cf_node_as_if(n)->then_list) || goes_on(&nir_cf_node_as_if(n)->else_list))) return true;
   }
   return false;
}
static bool empty(struct exec_list *l) { foreach_list_typed(nir_cf_node, n, node, l) if (n->type != nir_cf_node_block || !exec_list_is_empty(&nir_cf_node_as_block(n)->instr_list)) return false; return true; }
static bool empty_from(nir_cf_node *r) { return r->type == nir_cf_node_block && exec_list_is_empty(&nir_cf_node_as_block(r)->instr_list) && !nir_cf_node_next(r); }
static bool only_break(struct exec_list *l)
{
   nir_cf_node *n = exec_node_data(nir_cf_node, exec_list_get_head(l), node); if (n->type != nir_cf_node_block || nir_cf_node_next(n)) return false;
   nir_block *b = nir_cf_node_as_block(n); return nir_block_ends_in_jump(b) && nir_block_first_instr(b) == nir_block_last_instr(b) && nir_instr_as_jump(nir_block_last_instr(b))->type == nir_jump_break;
}
static bool last(nir_cf_node *n)                           /* an "if" at the end of a loop, which has no jump before */
{
   if (n->parent->type != nir_cf_node_loop || !empty_from(nir_cf_node_next(n))) return false;
   for (nir_cf_node *p = nir_cf_node_prev(n); p; p = nir_cf_node_prev(p)) if (p->type == nir_cf_node_if && (jumps(&nir_cf_node_as_if(p)->then_list) || jumps(&nir_cf_node_as_if(p)->else_list))) return false;
   return true;
}
static void block(struct cc *c, nir_block *b, struct loop *lp)
{
   nir_foreach_instr(i, b) switch (i->type) {
   case nir_instr_type_alu: alu(c, nir_instr_as_alu(i)); break;
   case nir_instr_type_load_const: break;                 /* where it is used */
   case nir_instr_type_undef: { nir_def *u = nir_instr_def(i); for (int j = 0; j < u->num_components; j++) opi(c, MOV, dst(c, u, j), -1, 0); break; }
   case nir_instr_type_tex: tex(c, nir_instr_as_tex(i)); break;
   case nir_instr_type_intrinsic: intrinsic(c, nir_instr_as_intrinsic(i)); break;
   case nir_instr_type_jump: { nir_jump_type t = nir_instr_as_jump(i)->type; if (!lp || (t != nir_jump_break && t != nir_jump_continue)) NO("a jump"); opi(c, MOV, t == nir_jump_break ? lp->brk : lp->cont, -1, 1); break; }
   default: NO("instruction type %d", i->type);
   }
}
static void list(struct cc *c, nir_cf_node *n, struct loop *lp)
{
   for (; n; n = nir_cf_node_next(n)) {
      if (n->type == nir_cf_node_block) { block(c, nir_cf_node_as_block(n), lp); continue; }
      int nk = c->nk;                                     /* (what is made in there is there only for the threads that were) */
#define BACK() do { c->nk = MIN2(c->nk, nk); } while (0)
      if (n->type == nir_cf_node_loop) {
         nir_loop *l = nir_cf_node_as_loop(n); struct loop q = { reg(c, R), reg(c, R), goes_on(&l->body), false, -1 }; int top = c->nlab++, end = c->nlab++; if (nir_loop_has_continue_construct(l)) NO("a loop with a part for continue");
         c->v[q.brk].many = c->v[q.cont].many = true;
         opi(c, MOV, q.brk, -1, 0); label(c, top); if (q.goes_on) opi(c, MOV, q.cont, -1, 0); list(c, &nir_loop_first_block(l)->cf_node, &q); branch(c, q.inv ? BNZ : BZ, q.last >= 0 ? q.last : q.brk, top, end); join(c, end); BACK(); continue;
      }
      nir_if *f = nir_cf_node_as_if(n); bool inv; int cond = truth(c, f->condition.ssa, 0, &inv), j; nk = c->nk;
      if (lp && ((only_break(&f->then_list) && empty(&f->else_list)) || (only_break(&f->else_list) && empty(&f->then_list)))) {      /* the condition is the mark */
         inv ^= !only_break(&f->then_list); if (last(n)) { lp->last = cond; lp->inv = inv; return; }      /* (and nothing else is) */
         if (inv) opi(c, XOR, lp->brk, cond, 1); else op2(c, MOV, lp->brk, -1, cond);
      } else {
         j = c->nlab++;
         if (empty(&f->else_list)) { branch(c, inv ? BNZ : BZ, cond, j, j); list(c, &nir_if_first_then_block(f)->cf_node, lp); }
         else if (empty(&f->then_list)) { branch(c, inv ? BZ : BNZ, cond, j, j); list(c, &nir_if_first_else_block(f)->cf_node, lp); }
         else { int l = c->nlab++; branch(c, inv ? BZ : BNZ, cond, l, j); list(c, &nir_if_first_else_block(f)->cf_node, lp); BACK(); put(c, BR, 0, -1, -1, -1)->lab = j; label(c, l); list(c, &nir_if_first_then_block(f)->cf_node, lp); }
         join(c, j); BACK();
      }
      if (lp && (jumps(&f->then_list) || jumps(&f->else_list))) {
         nir_cf_node *r = nir_cf_node_next(n); if (empty_from(r)) return;      /* (nothing comes) */
         int m = lp->goes_on ? op2(c, OR, reg(c, R), lp->brk, lp->cont) : lp->brk, e = c->nlab++; branch(c, BNZ, m, e, e); list(c, r, lp); join(c, e); BACK(); return;
      }
   }
}

/* ---- the end of a pixel: blended, packed to 16 bits. Only a pixel that lets something through reads the picture: one that covers all goes on without, one that adds nothing is thrown away.
 * And the polygon that puts back what was there (tg_draw.c, passes(): its first blend number is -1) jumps over the whole shader, to `rest` */
static int sat(struct cc *c, int x) { if (tg_more & 1) return opi(c, FSAT, reg(c, F), x, 0); int t = reg(c, F), d = reg(c, F); choose(c, t, cmp(c, FLT, KF(c, 0), x), x, KF(c, 0)); choose(c, d, cmp(c, FLT, t, KF(c, 1)), t, KF(c, 1)); return d; }
static int there(struct cc *c)                             /* the picture's 16 bits here, and something above them */
{
   int a = op2(c, ADD, reg(c, R), opi(c, SHL, reg(c, R), fixed(c, R, 3), 10), opi(c, LDK, reg(c, R), -1, slot_half(c, TG_C_DEST))), o = reg(c, R); c->pixel_y = true; a = op2(c, ADD, reg(c, R), a, opi(c, AND, reg(c, R), fixed(c, R, 2), ~1u));
   put(c, NORMAL, word(LD, true, 0), o, a, -1); return op2(c, SHR, reg(c, R), o, opi(c, SHL, reg(c, R), fixed(c, R, 2), 4));      /* (a shift looks at 5 bits) */
}
static void finish(struct cc *c, int z, int rest, int end)
{
   const struct tg_key *k = c->k; bool blend = k->blend; int n = k->half ? 2 : 3, x[3], q, both = -1, bn = 6; const float eps = 1 / 512.f;
   static const float top5[3] = { 31, 63, 31 }, top8[2] = { 255, 255 }; static const int sh5[3] = { 11, 5, 0 }, sh8[2] = { 0, 8 }; const float *top = k->half ? top8 : top5; const int *sh = k->half ? sh8 : sh5;

   if (!c->has_color) NO("a pixel shader without a colour");
   for (int j = 0; j < 4; j++) if (c->o[j] < 0) c->o[j] = KF(c, j == 3);
   for (int j = 0; j < n; j++) { int ch = k->half ? k->ch[j] : j; x[j] = ch > 3 ? -1 : blend ? op2(c, MOV, reg(c, F), -1, c->o[ch]) : c->o[ch]; }
   if (blend) {
      int al = sat(c, c->o[3]), sf[3], df[3], s0 = -1, d0 = -1, sum = -1, all = -1, any = -1, on = c->nlab++;
      for (int j = 0; j < n; j++) {
         if (x[j] < 0) continue;
         if (k->alpha && k->half && k->ch[j] == 3) {
            static const float FG[4][2] = { { 0, 0 }, { 1, 0 }, { 0, 1 }, { 1, -1 } }; const float *f = FG[k->asrc & 3], *g = FG[k->adst & 3];
            sf[j] = fp(c, FADD, reg(c, F), fp(c, FMUL, reg(c, F), al, KF(c, f[1])), KF(c, f[0])); df[j] = fp(c, FADD, reg(c, F), fp(c, FMUL, reg(c, F), al, KF(c, g[1])), KF(c, g[0]));
         } else {                                         /* f + g * alpha: the four numbers from bn on, the driver sets them */
            if (s0 < 0) s0 = fmak(c, FMAC, reg(c, F), al, -1, bn + 1), d0 = fmak(c, FMAC, reg(c, F), al, -1, bn + 3);
            sf[j] = s0; df[j] = d0;
         }
      }
      int raw[3]; for (int j = 0; j < n; j++) if (x[j] >= 0) {                  /* any, all: the other way round */
         raw[j] = c->o[k->half ? k->ch[j] : j]; x[j] = fp(c, FMUL, reg(c, F), raw[j], sf[j]); sum = sum < 0 ? x[j] : fp(c, FADD, reg(c, F), sum, x[j]); if (j && x[j - 1] >= 0 && df[j] == df[j - 1]) continue;
         int g = opi(c, FLE, reg(c, R), df[j], fui(eps) & ~63u), h = opi(c, FLE, reg(c, R), df[j], fui(1 - eps) & ~63u); any = any < 0 ? g : op2(c, AND, reg(c, R), any, g); all = all < 0 ? h : op2(c, OR, reg(c, R), all, h);
      }
      if (any >= 0) {
         for (int j = 0; j < n; j++) if (x[j] < 0) { all = -1; break; }     /* (a byte that is always 1 is written) */
         if (!k->keep && all >= 0) { int y = op2(c, CLTU, reg(c, R), all, opi(c, FLT, reg(c, R), sum, fui(eps) & ~63u)); c->kill = c->kill < 0 ? y : op2(c, OR, reg(c, R), c->kill, y); }
         if (c->kill >= 0) any = op2(c, OR, reg(c, R), any, c->kill);
         int part[3] = { -1, -1, -1 }; for (int j = 0; j < n; j++) if (x[j] >= 0) { int y = reg(c, F); c->v[y].many = true; x[j] = op2(c, MOV, y, -1, x[j]); }
         const int nk = c->nk; branch(c, BNZ, any, on, on);
         int old = there(c); for (int j = 0; j < n; j++) if (x[j] >= 0) {
            int e = tg_more & 1 ? fp(c, FCVTU | FIELD(k->half ? 4 + j : 3 - j), reg(c, F), old, -1) : fp(c, FCVTU, reg(c, F), opi(c, AND, reg(c, R), sh[j] ? opi(c, SHR, reg(c, R), old, sh[j]) : old, (uint32_t)top[j]), -1);
            for (int i = 0; i < j; i++) if (x[i] >= 0 && df[i] == df[j] && top[i] == top[j]) part[j] = part[i];
            if (part[j] < 0) part[j] = fp(c, FMUL, reg(c, F), df[j], KF(c, 1 / top[j]));
            fp(c, FADD, x[j], fp(c, FMUL, reg(c, F), sat(c, raw[j]), sf[j]), fp(c, FMUL, reg(c, F), e, part[j]));
         }
         join(c, on); c->nk = MIN2(c->nk, nk);
      }
   }
   for (int j = 0; j < n; j++) {
      if (x[j] >= 0 && tg_more & 1) {
         const uint64_t f = FIELD(k->half ? 4 + j : 3 - j); bool room = c->nslot < 15;       /* (as a constant if there is room for it) */
         q = room ? fmak(c, FMAI | f, reg(c, R), x[j], KF(c, .5f), slot(c, 2, 2u, fui(top[j]))) : fp(c, FMULI | f, reg(c, R), fp(c, FADD, reg(c, F), x[j], KF(c, .5f / top[j])), KF(c, top[j])); both = j ? op2(c, OR, reg(c, R), both, q) : q; continue;
      }
      q = x[j] < 0 ? K(c, R, (int)top[j]) : clamp16(c, fp(c, FMULI, reg(c, R), fp(c, FADD, reg(c, F), x[j], KF(c, .5f / top[j])), KF(c, top[j])), K(c, R, 0), K(c, R, (int)top[j]));
      if (sh[j]) q = opi(c, SHL, reg(c, R), q, sh[j]);
      both = j ? op2(c, OR, reg(c, R), both, q) : q;
   }
   int dep = z; if (c->kill >= 0) { dep = op2(c, MOV, reg(c, R), -1, z); cmovi(c, dep, c->kill, 0x7FFF); }
   if (blend) {
      int rgb = reg(c, R), d = reg(c, R); c->v[rgb].many = c->v[d].many = true; op2(c, MOV, rgb, -1, both); op2(c, MOV, d, -1, dep);
      put(c, BR, 0, -1, -1, -1)->lab = end; c->nk = 0; label(c, rest); op2(c, MOV, rgb, -1, there(c)); op2(c, MOV, d, -1, z); join(c, end); both = rgb; dep = d;
   }
   put(c, NORMAL, 0x1210, -1, both, dep);
}

/* ---- two words with one instruction (tg_more & 4: LD2, & 8: ST2): the other half of the same 8 bytes comes next to the first, where nothing is in the way. Then fuse() makes one of the two if they
 * got registers 2 n and 2 n + 1, in either order. A shader reads nothing that a shader wrote: loads and stores pass each other */
static bool is_mem(const struct ins *i, int op) { return i->kind == NORMAL && i->al && (i->w >> 28 & 15) == 6 && (i->w >> 7 & 31) == (unsigned)op; }
static uint32_t half_of(const struct ins *i) { return (uint32_t)(i->w >> 32) + (i->al == 2 ? 2 : 0); }
static bool other_half(const struct ins *a, const struct ins *b) { return a->s == b->s && a->al == b->al && (half_of(a) ^ half_of(b)) == 2; }
static bool uses(const struct ins *i, int v) { return i->s == v || i->t == v || i->d == v; }
static void pairs(struct cc *c)
{
   for (int op = LD; op <= ST; op++) for (int k = 0; k < c->n && tg_more >> (op == ST ? 3 : 2) & 1; k++) {
      struct ins a = c->i[k]; if (!is_mem(&a, op)) continue;
      for (int j = k + 1; j < c->n; j++) {
         struct ins b = c->i[j]; if (b.kind != NORMAL || b.d == a.s || (b.w >> 28 == 6 && (b.w >> 7 & 31) == JOIN)) break;
         int va = op == LD ? a.d : a.t, vb = op == LD ? b.d : b.t; bool way = true;
         if (is_mem(&b, op) && other_half(&a, &b) && va != vb && c->v[va].file == c->v[vb].file && a.d != a.s) {
            for (int q = k + 1; q < j && way; q++) way = op == LD ? !uses(&c->i[q], vb) : c->i[q].d != va;
            if (way && op == LD) { memmove(c->i + k + 2, c->i + k + 1, sizeof a * (j - k - 1)); c->i[k + 1] = b; c->v[va].pair = vb; c->v[vb].pair = va; k++; }
            if (way && op == ST && j == k + 1) { if (c->v[va].pair < 0 && c->v[vb].pair < 0) c->v[va].pair = vb, c->v[vb].pair = va; k++; }
            else if (way && op == ST) { memmove(c->i + k, c->i + k + 1, sizeof a * (j - k - 1)); c->i[j - 1] = a; k--; }      /* (another one has come to this place; these two are met again) */
            break;
         }
         if (op == ST && b.kind == NORMAL && b.d == a.t) break;
         if (op == ST && (b.w & 0xF0000F80) == (a.w & 0xF0000F80) && b.s == a.s && b.w >> 32 == a.w >> 32) break;      /* (written twice) */
      }
   }
}
static void fuse(struct cc *c)
{
   int m = 0;
   for (int k = 0; k < c->n; k++) {
      struct ins a = c->i[k], *b = &c->i[k + 1]; c->i[m++] = a; if (k + 1 == c->n) break;
      for (int op = LD; op <= ST; op++) {
         if (!is_mem(&a, op) || !is_mem(b, op) || !(tg_more >> (op == ST ? 3 : 2) & 1)) continue;
         int va = op == LD ? a.d : a.t, vb = op == LD ? b->d : b->t;
         if (c->v[a.s].color != c->v[b->s].color || a.al != b->al || (half_of(&a) ^ half_of(b)) != 2 || c->v[va].file != c->v[vb].file || (c->v[va].color ^ c->v[vb].color) != 1 || (op == LD && c->v[va].file == R && c->v[va].color == c->v[a.s].color)) continue;
         c->i[m - 1] = c->v[va].color & 1 ? *b : a; c->i[m - 1].w |= op == LD ? 1u << 17 : 1u << 27; k++; break;
      }
   }
   if (getenv("TINYGPU_LIVE")) {
      int n[4] = { 0 }, al = 0; for (int k = 0; k < m; k++) { const struct ins *i = &c->i[k]; if (i->kind != NORMAL || (i->w >> 28 & 15) != 6) continue; int o = i->w >> 7 & 31; if (o == LD) n[i->w >> 17 & 1]++; if (o == ST) n[2 + (i->w >> 27 & 1)]++; al += (o == LD || o == ST) && i->al && !(i->w >> (o == LD ? 17 : 27) & 1); }
      fprintf(stderr, "pairs: LD %d, LD2 %d, ST %d, ST2 %d; %d alone at 8 bytes\n", n[0], n[1], n[2], n[3], al);
   }
   c->n = m;
}

/* ---- registers. The values in the order of their first instruction, each gets a register that none of those alive there has: where every value has one place that makes it, and the program only ifs and loops,
 * that needs no more than are ever alive at once. No table of who is in whose way for that: only who was alive where something is written, in one pass from the end */
static bool special(const struct cc *c, int v) { return v < 0 || (c->v[v].file == R && c->v[v].fixed >= 29); }
static bool pure(const struct ins *i) { return i->kind == NORMAL && i->d >= 0; }
static bool is_mov(const struct ins *i) { return i->kind == NORMAL && i->w >> 28 == 6 && (i->w >> 7 & 31) == MOV && !(i->w >> 12 & 1); }
static bool is_number(const struct ins *i) { return i->kind == NORMAL && i->w >> 28 == 6 && i->w >> 12 & 1 && ((i->w >> 7 & 31) == MOV || (i->w >> 7 & 31) == LDK); }
#define FP(i) ((i)->kind == NORMAL && ((i)->w >> 28 & 15) != 6)
struct ra { struct { int16_t from, to, next[3]; } *b; int nb, ng, gw, nl[2], top[2]; int16_t *g, *gv, *pos, *l[2]; uint32_t *in; void *mem; };     /* blocks; g, gv: the values that live past a block, and their bits at each block's start; pos, l: those alive here, of each file */
static void alive(struct ra *a, const struct cc *c, int v) { if (!special(c, v) && a->pos[v] < 0) { const int f = c->v[v].file; a->pos[v] = a->nl[f]; a->l[f][a->nl[f]++] = v; } }
static void over(struct ra *a, const struct cc *c, int v) { if (v >= 0 && a->pos[v] >= 0) { const int f = c->v[v].file, w = a->l[f][--a->nl[f]]; a->l[f][a->pos[v]] = w; a->pos[w] = a->pos[v]; a->pos[v] = -1; } }
static void at_end(struct ra *a, const struct cc *c, int b)     /* who is alive at the end of block b */
{
   for (int f = 0; f < 2; f++) { for (int j = 0; j < a->nl[f]; j++) a->pos[a->l[f][j]] = -1; a->nl[f] = 0; }
   for (int j = 0; j < 3; j++) if (a->b[b].next[j] >= 0) { const uint32_t *q = a->in + (size_t)a->b[b].next[j] * a->gw; for (int w = 0; w < a->gw; w++) for (uint32_t x = q[w]; x; x &= x - 1) alive(a, c, a->gv[32 * w + ffs(x) - 1]); }
}
static void before(struct ra *a, const struct cc *c, const struct ins *i) { if (!i->rw) over(a, c, i->d); else alive(a, c, i->d); alive(a, c, i->s); alive(a, c, i->t); }
static void unused(struct cc *c)                           /* what nobody reads goes; and a fixed register is one value */
{
   int one[2][32]; int16_t *n = calloc(c->nv, 2); memset(one, -1, sizeof one);
   for (int k = 0; k < c->nv; k++) if (c->v[k].fixed >= 0) { int *o = &one[c->v[k].file][c->v[k].fixed]; if (*o < 0) *o = k; c->v[k].color = c->v[k].fixed; }
#define SAME(x) do { if ((x) >= 0) { if (c->v[x].fixed >= 0) x = one[c->v[x].file][c->v[x].fixed]; n[x]++; } } while (0)
   for (int k = 0; k < c->n; k++) { SAME(c->i[k].s); SAME(c->i[k].t); }
   int m = c->n; for (int k = c->n; k-- > 0;) {
      struct ins *i = &c->i[k]; if (pure(i) && !n[i->d]) { if (i->s >= 0) n[i->s]--; if (i->t >= 0) n[i->t]--; continue; }
      if (--m != k) c->i[m] = *i;
   }
   c->n -= m; if (m) memmove(c->i, c->i + m, sizeof *c->i * c->n); free(n);
}
static void liveness(struct cc *c, struct ra *a)
{
   const int n = c->n, nv = c->nv; int nb = 1; for (int k = 0; k < n; k++) nb += c->i[k].kind == LABEL || c->i[k].kind == BR || c->i[k].kind == BNZ || c->i[k].kind == BZ;
   int16_t *lab, *made; a->mem = malloc(sizeof *a->b * nb + 2 * (c->nlab + 6 * (size_t)nv)); a->b = a->mem; lab = (int16_t *)(a->b + nb); made = lab + c->nlab; a->g = made + nv; a->gv = a->g + nv; a->pos = a->gv + nv; a->l[0] = a->pos + nv; a->l[1] = a->l[0] + nv;
   memset(made, -1, 2 * 2 * nv); memset(a->pos, -1, 2 * nv); a->nl[0] = a->nl[1] = a->ng = 0; nb = 0; a->b[0].from = 0;
   for (int k = 0; k < n; k++) {                          /* the blocks; and what one of them reads that it did not make */
      const struct ins *i = &c->i[k]; if (i->kind == LABEL && i->lab < 0) continue; if (i->kind == LABEL) { if (k > a->b[nb].from) a->b[nb].to = k, a->b[++nb].from = k; lab[i->lab] = nb; continue; }
#define READ(x) do { if (!special(c, x) && made[x] != nb && a->g[x] < 0) { a->g[x] = a->ng; a->gv[a->ng++] = x; } } while (0)
      READ(i->s); READ(i->t); if (i->rw) READ(i->d); else if (i->d >= 0) made[i->d] = nb;
      if (i->kind == BR || i->kind == BNZ || i->kind == BZ) a->b[nb].to = k + 1, a->b[++nb].from = k + 1;
   }
   if (a->b[nb].from < n) a->b[nb].to = n, nb++;
   a->nb = nb; const int gw = a->gw = (a->ng + 31) / 32; uint32_t *gen = calloc(4 * (size_t)nb * gw + 1, 4), *kill = gen + (size_t)nb * gw, *some = kill + 2 * (size_t)nb * gw; a->in = kill + (size_t)nb * gw;      /* some: it may have been made on the way to here: what was not is not alive, though a later place reads it (a variable that one of the ways leaves as it was) */
   for (int j = 0; j < a->ng; j++) if (c->v[a->gv[j]].fixed >= 0) some[j >> 5] |= 1u << (j & 31);
   for (int b = 0; b < nb; b++) {
      uint32_t *G = gen + (size_t)b * gw, *L = kill + (size_t)b * gw; const struct ins *e = &c->i[a->b[b].to - 1];
      a->b[b].next[0] = e->kind == BR || b + 1 == nb ? -1 : b + 1; a->b[b].next[1] = e->kind == BR || e->kind == BNZ || e->kind == BZ ? lab[e->lab] : -1; a->b[b].next[2] = e->join >= 0 ? lab[e->join] : -1;
      for (int k = a->b[b].from; k < a->b[b].to; k++) {
         const struct ins *i = &c->i[k]; int q;
#define GEN(x) do { if ((x) >= 0 && (q = a->g[x]) >= 0 && !(L[q >> 5] >> (q & 31) & 1)) G[q >> 5] |= 1u << (q & 31); } while (0)
         GEN(i->s); GEN(i->t); if (i->rw) GEN(i->d); else if (i->d >= 0 && (q = a->g[i->d]) >= 0) L[q >> 5] |= 1u << (q & 31);
      }
   }
   for (bool ch = true; ch;) { ch = false; for (int b = 0; b < nb; b++) for (int j = 0; j < 3; j++) if (a->b[b].next[j] >= 0) {
      uint32_t *o = some + (size_t)a->b[b].next[j] * gw; for (int w = 0; w < gw; w++) { const uint32_t x = o[w] | some[(size_t)b * gw + w] | kill[(size_t)b * gw + w]; if (x != o[w]) o[w] = x, ch = true; }
   } }
   for (bool ch = true; ch;) { ch = false; for (int b = nb; b-- > 0;) {
      uint32_t *I = a->in + (size_t)b * gw; const uint32_t *G = gen + (size_t)b * gw, *L = kill + (size_t)b * gw;
      for (int w = 0; w < gw; w++) { uint32_t x = 0; for (int j = 0; j < 3; j++) if (a->b[b].next[j] >= 0) x |= a->in[(size_t)a->b[b].next[j] * gw + w]; x = ((x & ~L[w]) | G[w]) & some[(size_t)b * gw + w]; if (x != I[w]) I[w] = x, ch = true; }
   } }
   a->top[0] = a->top[1] = 0; for (int b = nb; b-- > 0;) { at_end(a, c, b); for (int k = a->b[b].to; k-- > a->b[b].from;) { before(a, c, &c->i[k]); for (int f = 0; f < 2; f++) if (a->nl[f] > a->top[f]) a->top[f] = a->nl[f]; } }
   if (getenv("TINYGPU_LIVE")) fprintf(stderr, "try %d: %d of %d, %d blocks, %d values, %d past a block; alive: R %d, F %d\n", c->way, c->n, MAXI, nb, nv, a->ng, a->top[R], a->top[F]);
}
static void done(struct ra *a) { free(a->in - 2 * (size_t)a->nb * a->gw); free(a->mem); }

static bool colour(struct cc *c, struct ra *a)
{
   const int n = c->n; struct seg { int from; int16_t n, next; } *s = malloc(sizeof *s * (n + 1)); int16_t *first = malloc(2 * 2 * c->nv), *mate = first + c->nv, *e = NULL; int ne = 0, me = 0, k; uint32_t held[2] = { 0, 0 }, used; bool ok = true;
   struct { int16_t v, next; } *more = NULL; int nm = 0, mm = 0; int16_t *late = malloc(2 * c->nv); memset(first, -1, 2 * 2 * c->nv); memset(late, -1, 2 * c->nv);
   for (k = 0; k < c->nv; k++) c->v[k].color = c->v[k].fixed;
   for (int b = a->nb; b-- > 0;) {                        /* who is alive where something is written */
      at_end(a, c, b);
      for (k = a->b[b].to; k-- > a->b[b].from;) {
         struct ins *i = &c->i[k]; const int d = i->d; s[k].n = 0; if (pure(i) && a->pos[d] < 0) { i->kind = LABEL; i->lab = -1; i->d = i->s = i->t = -1; i->rw = false; continue; }      /* (nobody reads it after all) */
         if (is_mov(i) && c->v[d].file == c->v[i->t].file) { mate[d] = i->t; if (mate[i->t] < 0 || c->v[d].many) mate[i->t] = d; }
         if (d >= 0) {
            const int f = c->v[d].file, no = is_mov(i) ? i->t : -1; if (ne + a->nl[f] > me) e = realloc(e, 2 * (me = 2 * me + 4096));
            s[k].from = ne; for (int j = 0; j < a->nl[f]; j++) { const int o = a->l[f][j]; if (o != d && o != no) e[ne++] = o; }
            s[k].n = ne - s[k].from; s[k].next = first[d]; first[d] = k;
         }
         before(a, c, i);
      }
   }
   for (k = 0; k < n && ok; k++) {
      const struct ins *i = &c->i[k]; const int d = i->d; if (d < 0 || c->v[d].color >= 0) continue;
      const int f = c->v[d].file; used = f == R ? 7u << 29 : 0;
      for (int q = first[d]; q >= 0; q = s[q].next) for (int j = 0; j < s[q].n; j++) {
         const int o = e[s[q].from + j]; if (c->v[o].color >= 0) { used |= 1u << c->v[o].color; continue; }
         if (nm == mm) more = realloc(more, sizeof *more * (mm = 2 * mm + 256)); more[nm].v = d; more[nm].next = late[o]; late[o] = nm++;
      }
      for (int q = late[d]; q >= 0; q = more[q].next) used |= 1u << c->v[more[q].v].color;
      const int p = c->v[d].pair, m = mate[d] >= 0 ? c->v[mate[d]].color : -1; uint32_t x = ~used, two = x & ((x >> 1 & 0x55555555u) | (x << 1 & 0xAAAAAAAAu)), y; int r = -1;
      if (p >= 0 && c->v[p].color >= 0) { if (c->v[p].fixed < 0) held[f] &= ~(1u << (c->v[p].color ^ 1)); if (x >> (c->v[p].color ^ 1) & 1) r = c->v[p].color ^ 1; }
      if (r < 0 && m >= 0 && x >> m & 1) r = m;
      if (r < 0 && p >= 0 && c->v[p].color < 0 && (y = two & ~held[f] & ~(held[f] >> 1 & 0x55555555u) & ~(held[f] << 1 & 0xAAAAAAAAu))) r = ffs(y) - 1;
      if (r < 0 && (y = x & ~held[f] & ~two)) r = ffs(y) - 1;            /* (one whose neighbour is taken: the others stay for pairs) */
      if (r < 0 && (y = x & ~held[f])) r = ffs(y) - 1;
      if (r < 0 && x) r = ffs(x) - 1;
      if (r < 0) { ok = false; a->top[R] += 30 * (f == R); break; }
      c->v[d].color = r; if (p >= 0 && c->v[p].color < 0) held[f] |= 1u << (r ^ 1);
   }
   free(s); free(first); free(e); free(more); free(late); return ok;
}
/* More floats than registers are alive: what can be made or read again is, at each place that needs it, and others get a place among the integers, where mostly few are used (a move for each instruction that needs them as floats) */
static bool spill(struct cc *c, struct ra *a, int room)
{
   const int nv = c->nv, n = c->n; struct { int cost, gain; int16_t def, lo, hi, t, last; uint8_t again; bool out; } *q = calloc(nv, sizeof *q); bool any = false; int16_t *r = malloc(2 * (n + 1));     /* again: what one more of it costs; lo .. hi: where it is alive; r: integers alive */
   for (int k = 0; k < nv; k++) q[k].lo = n, q[k].hi = -1, q[k].t = -1;
   for (int k = 0; k < n; k++) {
      const struct ins *i = &c->i[k]; if (i->d < 0 || i->kind != NORMAL || c->v[i->d].many || i->rw) continue;
      q[i->d].def = k; q[i->d].again = is_number(i) ? 2 : is_mem(i, LD) && !c->v[i->s].many && !special(c, i->s) ? 7 : 0;
   }
   for (int b = a->nb; b-- > 0;) {
      at_end(a, c, b);
      for (int k = a->b[b].to; k-- > a->b[b].from;) {
         const struct ins *i = &c->i[k]; const int fp = FP(i) ? 2 : 0; before(a, c, i); r[k] = a->nl[R]; if (i->d >= 0) q[i->d].cost += fp; if (i->s >= 0) q[i->s].cost += q[i->s].again ? q[i->s].again : fp; if (i->t >= 0 && i->t != i->s) q[i->t].cost += q[i->t].again ? q[i->t].again : fp;
         for (int j = 0; j < a->nl[F]; j++) { const int v = a->l[F][j]; q[v].gain += a->nl[F] > room; if (k < q[v].lo) q[v].lo = k; if (k > q[v].hi) q[v].hi = k; }
      }
   }
   for (int b = a->nb; b-- > 0;) {
      at_end(a, c, b);
      for (int k = a->b[b].to; k-- > a->b[b].from;) for (before(a, c, &c->i[k]); a->nl[F] > room;) {
         int u = 0, best = -1; for (int j = 0; j < a->nl[F]; j++) { const int v = a->l[F][j]; if (q[v].out) continue; u++; if (c->v[v].fixed < 0 && q[v].gain > 0 && q[v].hi - q[v].lo > 2 && (best < 0 || (int64_t)q[v].cost * q[best].gain < (int64_t)q[best].cost * q[v].gain)) best = v; }
         if (u <= room || best < 0) break;
         bool fits = true; for (int j = q[best].lo; j <= q[best].hi; j++) fits &= r[j] < 28;
         if (fits && q[best].again != 2) { q[best].again = 0; for (int j = q[best].lo; j <= q[best].hi; j++) r[j]++; } else if (!q[best].again) { q[best].gain = 0; continue; }
         q[best].out = any = true;
      }
   }
   if (any) {
      struct ins *o = malloc(sizeof *o * MAXI); int no = 0, from = 0;
      for (int k = 0; k < n; k++) {
         struct ins i = c->i[k]; const int d = i.d; if (no + 4 > MAXI || c->nv + 3 > MAXV) { no = -1; break; }
         if (i.kind != NORMAL) from = no + 1;
         if (d >= 0 && d < nv && q[d].out && q[d].again) { if (c->v[d].pair >= 0) c->v[c->v[d].pair].pair = -1; continue; }
#define GET(x) do { const int v = x; if (v >= 0 && v < nv && q[v].out && (q[v].again || FP(&i))) { \
            if (q[v].t < 0 || q[v].last < from || no - q[v].last > 5) { const int t = reg(c, F); if (q[v].again) o[no] = c->i[q[v].def], o[no].d = t; else o[no] = (struct ins){ .kind = NORMAL, .d = t, .s = -1, .t = v, .w = word(MOV, false, 0), .lab = -1, .join = -1 }; q[v].t = t; q[v].last = no++; } \
            if (i.s == v) i.s = q[v].t; if (i.t == v) i.t = q[v].t; } } while (0)
         GET(i.s); GET(i.t); if (d >= 0 && d < nv) q[d].t = -1;
         if (FP(&i) && d >= 0 && d < nv && q[d].out) { i.d = reg(c, F); o[no++] = i; o[no++] = (struct ins){ .kind = NORMAL, .d = d, .s = -1, .t = i.d, .w = word(MOV, false, 0), .lab = -1, .join = -1 }; continue; }
         o[no++] = i;
      }
      if (no > 0) { memcpy(c->i, o, sizeof *o * no); c->n = no; for (int k = 0; k < nv; k++) if (q[k].out) c->v[k].file = R; }
      free(o); if (no < 0) any = false;
   }
   free(q); free(r); return any;
}
static void registers(struct cc *c)
{
   unused(c);
   for (int turn = 0, room = 32;; turn++) {
      struct ra a = { 0 }; liveness(c, &a); bool ok = a.top[F] <= 32 && a.top[R] <= 29 && colour(c, &a), more = false;
      if (!ok && turn < 8 && a.top[R] <= 29) { room = MIN2(room, a.top[F]) - (a.top[F] <= room); more = spill(c, &a, room); }
      done(&a); if (ok) break; if (!more) NO("not enough registers");
   }
   int m = 0; for (int k = 0; k < c->n; k++) {            /* (moves to where it is) */
      const struct ins *i = &c->i[k]; if ((i->kind == LABEL && i->lab < 0) || (is_mov(i) && c->v[i->d].file == c->v[i->t].file && c->v[i->d].color == c->v[i->t].color)) continue;
      c->i[m++] = *i;
   }
   c->n = m;
}

/* ---- what the hardware has no instruction for, in NIR */
static nir_def *whole(nir_builder *b, nir_def *x) { return nir_i2f32(b, nir_f2i16(b, x)); }        /* towards 0; right for less than 32768 */
/* 1 / sqrt(x), or sqrt(x): a guess from the exponent, and one step with a second-order polynomial (its square has the factor 1, by the choice of the guess): wrong by 4e-5 of it at most */
static nir_def *rsq(nir_builder *b, nir_def *x, bool root)
{
   nir_def *y = nir_isub(b, nir_imm_int(b, 0x5f120800), nir_ushr_imm(b, x, 1)), *r = nir_fmul(b, x, y), *t = nir_fmul(b, r, y);
   return nir_fmul(b, root ? r : y, nir_fadd_imm(b, nir_fmul(b, nir_fadd_imm(b, t, -2.2540708), t), 2.2830416));
}
static nir_def *flr(nir_builder *b, nir_def *x) { nir_def *t = whole(b, x); t = nir_fsub(b, t, nir_b2f32(b, nir_flt(b, x, t))); return nir_bcsel(b, nir_flt_imm(b, nir_fabs(b, x), 32000), t, x); }
static bool lower_filter(const nir_instr *i, const void *data)
{
   (void)data; if (i->type != nir_instr_type_alu) return false;
   nir_alu_instr *a = nir_instr_as_alu((nir_instr *)i);
   switch (a->op) {
   case nir_op_fsqrt: case nir_op_frsq: case nir_op_fexp2: case nir_op_flog2: return !(tg_more & 32);
   case nir_op_fsign: case nir_op_ffloor: case nir_op_ftrunc: case nir_op_fround_even: case nir_op_fsin: case nir_op_fcos: case nir_op_ishr: case nir_op_imul_high: case nir_op_umul_high: return true;
   case nir_op_i2f32: case nir_op_u2f32: return a->src[0].src.ssa->bit_size == 32;
   case nir_op_f2i32: case nir_op_f2u32: return true;
   case nir_op_fneg: { const nir_def *d = a->src[0].src.ssa; return nir_def_is_alu(d) && nir_def_as_alu(d)->op == nir_op_fsub && list_is_singular(&d->uses); }
   default: return false;
   }
}
/* what is known of an operand: 1: never below 0; 2: never above 1 */
static void known(nir_shader *s)
{
   nir_function_impl *f = nir_shader_get_entrypoint(s); nir_fp_analysis_state st = nir_create_fp_analysis_state(f);
   nir_foreach_block(b, f) nir_foreach_instr(i, b) {
      i->pass_flags = 0; if (i->type != nir_instr_type_alu) continue;
      nir_alu_instr *a = nir_instr_as_alu(i); if (a->op != nir_op_fsqrt && a->op != nir_op_flog2 && a->op != nir_op_fexp2) continue;
      const fp_class_mask m = nir_analyze_fp_class(&st, a->src[0].src.ssa); i->pass_flags = (m & FP_CLASS_ANY_NEG ? 0 : 1) | (m & (FP_CLASS_GT_POS_ONE | FP_CLASS_POS_INF) ? 0 : 2);
   }
   nir_free_fp_analysis_state(&st);
}
static bool only_power(nir_def *d)                         /* a logarithm for pow(): 0 may come out as -127 */
{
   nir_foreach_use_including_if(u, d) {
      nir_instr *i = nir_src_is_if(u) ? NULL : nir_src_use_instr(u); if (!i || i->type != nir_instr_type_alu || nir_instr_as_alu(i)->op != nir_op_fmul) return false;
      nir_foreach_use_including_if(v, &nir_instr_as_alu(i)->def) if (nir_src_is_if(v) || nir_src_use_instr(v)->type != nir_instr_type_alu || nir_instr_as_alu(nir_src_use_instr(v))->op != nir_op_fexp2) return false;
   }
   return true;
}
static nir_def *lower(nir_builder *b, nir_instr *i, void *data)
{
   nir_alu_instr *a = nir_instr_as_alu(i); nir_def *x = nir_ssa_for_alu_src(b, a, 0), *t, *y; (void)data;
   switch (a->op) {
   case nir_op_frsq: return rsq(b, x, false);
   case nir_op_fsqrt: y = rsq(b, x, true); return i->pass_flags & 1 ? y : nir_bcsel(b, nir_flt(b, nir_imm_float(b, 0), x), y, nir_imm_float(b, 0));
   case nir_op_fneg: { nir_alu_instr *q = nir_def_as_alu(a->src[0].src.ssa); return nir_fsub(b, nir_ssa_for_alu_src(b, q, 1), nir_ssa_for_alu_src(b, q, 0)); }
   case nir_op_ffloor: return flr(b, x);
   case nir_op_fsign: return nir_bcsel(b, nir_feq_imm(b, x, 0), nir_imm_float(b, 0), nir_ior_imm(b, nir_iand_imm(b, x, 0x80000000), 0x3f800000));
   case nir_op_ftrunc: return nir_bcsel(b, nir_flt_imm(b, nir_fabs(b, x), 32000), whole(b, x), x);
   case nir_op_fround_even: t = flr(b, nir_fadd_imm(b, x, .5)); y = nir_iand_imm(b, nir_u2u32(b, nir_f2i16(b, t)), 1); return nir_bcsel(b, nir_iand(b, nir_feq_imm(b, nir_fsub(b, t, x), .5), nir_ine_imm(b, y, 0)), nir_fadd_imm(b, t, -1), t);
   case nir_op_fcos: if (!(tg_more & 32)) x = nir_fadd_imm(b, x, 1.57079632679); FALLTHROUGH;
   case nir_op_fsin: {
      if (tg_more & 32) { t = nir_fmul_imm(b, x, 0.15915494309); t = nir_fsub(b, t, whole(b, t)); return a->op == nir_op_fsin ? nir_fsin_normalized_2_pi(b, t) : nir_fcos_normalized_2_pi(b, t); }      /* (the unit takes turns, but fewer than 2048) */
      t = nir_fmul_imm(b, x, 0.15915494309); t = nir_fsub(b, t, flr(b, nir_fadd_imm(b, t, .5)));                  /* -.5 .. .5 of a turn, folded to a quarter */
      nir_def *n = nir_flt_imm(b, t, 0), *u = nir_fabs(b, t); u = nir_bcsel(b, nir_flt(b, nir_imm_float(b, .25), u), nir_fsub_imm(b, .5, u), u); u = nir_fmul_imm(b, u, 6.28318530718); nir_def *q = nir_fmul(b, u, u);
      y = nir_fadd_imm(b, nir_fmul_imm(b, q, 2.7557319e-6), -1.98412698e-4); y = nir_fadd_imm(b, nir_fmul(b, y, q), 8.3333333e-3); y = nir_fadd_imm(b, nir_fmul(b, y, q), -1.66666667e-1); y = nir_fadd_imm(b, nir_fmul(b, y, q), 1); y = nir_fmul(b, y, u);
      return nir_bcsel(b, n, nir_fneg(b, y), y); }
   case nir_op_fexp2: {
      x = nir_fmax(b, x, nir_imm_float(b, -126)); if (!(i->pass_flags & 2)) x = nir_fmin(b, x, nir_imm_float(b, 127.99)); t = nir_i2i32(b, nir_f2i16(b, nir_fadd_imm(b, x, 127))); t = nir_iadd_imm(b, t, -127); nir_def *f = nir_fsub(b, x, nir_i2f32(b, nir_i2i16(b, t)));
      y = nir_imm_float(b, 1.35341679e-2f); static const float k[] = { 5.20114606e-2f, 2.41442757e-1f, 6.93003834e-1f, 1.00000259f }; for (int j = 0; j < 4; j++) y = nir_fadd_imm(b, nir_fmul(b, y, f), k[j]);
      return nir_iadd(b, y, nir_ishl_imm(b, t, 23)); }
   case nir_op_flog2: {                                   /* x = m * 2^e, m between sqrt(1 / 2) and sqrt(2); the series of (m - 1) / (m + 1), wrong by 6e-6 */
      nir_def *q = nir_iadd_imm(b, x, 0x4afb0d), *e = nir_iadd_imm(b, nir_ushr_imm(b, q, 23), -127), *m = nir_iadd_imm(b, nir_iand_imm(b, q, 0x7fffff), 0x3f3504f3);
      nir_def *s = nir_fmul(b, nir_fadd_imm(b, m, -1), nir_frcp(b, nir_fadd_imm(b, m, 1))); y = nir_fadd_imm(b, nir_fmul_imm(b, nir_fmul(b, s, s), .983534546), 2.88522857);
      y = nir_fadd(b, nir_fmul(b, y, s), nir_i2f32(b, nir_i2i16(b, e))); return i->pass_flags & 1 && only_power(&a->def) ? y : nir_bcsel(b, nir_flt(b, nir_imm_float(b, 0), x), y, nir_imm_float(b, -INFINITY)); }
   case nir_op_ishr: { nir_def *n = nir_ssa_for_alu_src(b, a, 1); t = nir_imm_int(b, 0x80000000); return nir_isub(b, nir_ushr(b, nir_ixor(b, x, t), n), nir_ushr(b, t, n)); }
   case nir_op_umul_high: {                               /* (the circuits have no MULHU: core_pipe_wide.sv, DSP1. Divisions and remainders by a number are made of it) */
      nir_def *z = nir_ssa_for_alu_src(b, a, 1), *xl = nir_iand_imm(b, x, 0xffff), *xh = nir_ushr_imm(b, x, 16), *zl = nir_iand_imm(b, z, 0xffff), *zh = nir_ushr_imm(b, z, 16);
      t = nir_iadd(b, nir_imul(b, xh, zl), nir_ushr_imm(b, nir_imul(b, xl, zl), 16)); y = nir_iadd(b, nir_imul(b, xl, zh), nir_iand_imm(b, t, 0xffff)); return nir_iadd(b, nir_iadd(b, nir_imul(b, xh, zh), nir_ushr_imm(b, t, 16)), nir_ushr_imm(b, y, 16)); }
   case nir_op_imul_high: { nir_def *z = nir_ssa_for_alu_src(b, a, 1); t = nir_umul_high(b, x, z); t = nir_isub(b, t, nir_imul(b, nir_ushr_imm(b, x, 31), z)); return nir_isub(b, t, nir_imul(b, nir_ushr_imm(b, z, 31), x)); }
   case nir_op_i2f32: case nir_op_u2f32: t = nir_ushr_imm(b, x, 16); t = a->op == nir_op_i2f32 ? nir_i2f32(b, nir_u2u16(b, t)) : nir_u2f32(b, nir_u2u16(b, t)); return nir_fadd(b, nir_fmul_imm(b, t, 65536), nir_u2f32(b, nir_u2u16(b, x)));
   default: {                                             /* f2i32, f2u32: the digits, shifted to their place */
      nir_def *e = nir_iadd_imm(b, nir_iand_imm(b, nir_ushr_imm(b, x, 23), 255), -150), *m = nir_ior_imm(b, nir_iand_imm(b, x, 0x7fffff), 0x800000), *r = nir_ineg(b, e);
      y = nir_bcsel(b, nir_ilt_imm(b, e, 0), nir_bcsel(b, nir_ilt_imm(b, r, 24), nir_ushr(b, m, r), nir_imm_int(b, 0)), nir_ishl(b, m, e));
      return a->op == nir_op_f2u32 ? nir_bcsel(b, nir_ilt_imm(b, x, 0), nir_imm_int(b, 0), y) : nir_bcsel(b, nir_ilt_imm(b, x, 0), nir_ineg(b, y), y); }
   }
}

/* dFdx, dFdy, fwidth: threads do not see each other's values, so the formula is differentiated until only the inputs' own steps are left (codegen: nir_intrinsic_ddx) */
static nir_def *step(nir_builder *b, nir_scalar x, bool down, int deep)
{
   x = nir_scalar_chase_movs(x); nir_def *zero = nir_imm_float(b, 0), *d[4] = { NULL }, *s[4] = { NULL }, *t;
   if (deep > 24 || x.def->bit_size != 32) return NULL;
   if (nir_scalar_is_const(x)) return zero;
   if (nir_scalar_is_intrinsic(x)) {
      nir_intrinsic_instr *i = nir_def_as_intrinsic(x.def);
      switch (i->intrinsic) {
      case nir_intrinsic_load_ubo: case nir_intrinsic_load_input: return zero;
      case nir_intrinsic_load_frag_coord: return x.comp > 1 ? NULL : nir_imm_float(b, x.comp != down ? 0 : down && !b->shader->info.fs.origin_upper_left ? -1 : 1);
      case nir_intrinsic_load_interpolated_input: t = nir_mov_scalar(b, x); return down ? nir_ddy(b, t) : nir_ddx(b, t);
      default: return NULL;
      }
   }
   if (!nir_scalar_is_alu(x)) return NULL;
   nir_op op = nir_scalar_alu_op(x); int n = nir_op_infos[op].num_inputs; t = nir_mov_scalar(b, x);
   switch (op) {
   case nir_op_ffloor: case nir_op_fceil: case nir_op_ftrunc: case nir_op_fround_even: case nir_op_fsign: case nir_op_i2f32: case nir_op_u2f32: case nir_op_b2f32: return zero;
   case nir_op_fadd: case nir_op_fsub: case nir_op_fmul: case nir_op_fmad: case nir_op_ffma: case nir_op_ffma_weak: case nir_op_fneg: case nir_op_fabs: case nir_op_frcp: case nir_op_fsqrt: case nir_op_frsq: case nir_op_fmin: case nir_op_fmax: case nir_op_fsat: case nir_op_bcsel: break;
   default: return NULL;
   }
   for (int j = 0; j < n; j++) {
      nir_scalar q = nir_scalar_chase_alu_src(x, j); s[j] = nir_mov_scalar(b, q); if (op == nir_op_bcsel && !j) continue;
      if (!(d[j] = step(b, q, down, deep + 1))) return NULL;
   }
   switch (op) {
   case nir_op_fadd: return nir_fadd(b, d[0], d[1]);
   case nir_op_fsub: return nir_fsub(b, d[0], d[1]);
   case nir_op_fmul: return nir_fadd(b, nir_fmul(b, d[0], s[1]), nir_fmul(b, s[0], d[1]));
   case nir_op_fneg: return nir_fneg(b, d[0]);
   case nir_op_fabs: return nir_bcsel(b, nir_flt(b, s[0], zero), nir_fneg(b, d[0]), d[0]);
   case nir_op_frcp: return nir_fneg(b, nir_fmul(b, d[0], nir_fmul(b, t, t)));
   case nir_op_fsqrt: return nir_fmul(b, nir_fmul_imm(b, d[0], .5), nir_frcp(b, t));
   case nir_op_frsq: return nir_fmul(b, nir_fmul_imm(b, d[0], -.5), nir_fmul(b, t, nir_fmul(b, t, t)));
   case nir_op_fmin: return nir_bcsel(b, nir_flt(b, s[0], s[1]), d[0], d[1]);
   case nir_op_fmax: return nir_bcsel(b, nir_flt(b, s[1], s[0]), d[0], d[1]);
   case nir_op_fsat: return nir_bcsel(b, nir_iand(b, nir_flt(b, zero, s[0]), nir_flt(b, s[0], nir_imm_float(b, 1))), d[0], zero);
   case nir_op_bcsel: return nir_bcsel(b, s[0], d[1], d[2]);
   default: return nir_fadd(b, nir_fadd(b, nir_fmul(b, d[0], s[1]), nir_fmul(b, s[0], d[1])), d[2]);
   }
}
static bool derivatives(nir_builder *b, nir_intrinsic_instr *i, void *data)
{
   bool x = i->intrinsic == nir_intrinsic_ddx || i->intrinsic == nir_intrinsic_ddx_fine || i->intrinsic == nir_intrinsic_ddx_coarse, y = i->intrinsic == nir_intrinsic_ddy || i->intrinsic == nir_intrinsic_ddy_fine || i->intrinsic == nir_intrinsic_ddy_coarse; nir_def *d[4]; (void)data;
   if (!x && !y) return false;
   b->cursor = nir_before_instr(&i->instr);
   for (int j = 0; j < i->def.num_components; j++) if (!(d[j] = step(b, nir_get_scalar(i->src[0].ssa, j), y, 0))) return false;
   nir_def_replace(&i->def, nir_vec(b, d, i->def.num_components)); return true;
}

/* A vertex shader writes all its numbers at its end, and so all are kept until there: write each as soon as it is known */
static void soon(nir_shader *s)
{
   nir_function_impl *f = nir_shader_get_entrypoint(s); uint8_t n[256][4] = { { 0 } }; nir_intrinsic_instr *w[256]; int nw = 0; nir_builder b = nir_builder_create(f);
   nir_foreach_block(q, f) nir_foreach_instr(i, q) {
      if (i->type != nir_instr_type_intrinsic) continue;
      nir_intrinsic_instr *o = nir_instr_as_intrinsic(i); if (o->intrinsic == nir_intrinsic_load_output) return; if (o->intrinsic != nir_intrinsic_store_output) continue;
      unsigned l = nir_src_is_const(o->src[1]) ? nir_intrinsic_io_semantics(o).location + nir_src_as_uint(o->src[1]) : 256; if (l > 255 || nw == 256 || nir_src_num_components(o->src[0]) != 1 || n[l][nir_intrinsic_component(o) & 3]++) return;
      w[nw++] = o;
   }
   for (int k = 0; k < nw; k++) {
      nir_instr *p = nir_def_instr(w[k]->src[0].ssa); if (p->type == nir_instr_type_load_const || p->block->cf_node.parent->type != nir_cf_node_function || w[k]->instr.block->cf_node.parent->type != nir_cf_node_function) continue;
      b.cursor = nir_after_instr_and_phis(p); nir_def *z = nir_imm_int(&b, nir_src_as_uint(w[k]->src[1])); nir_src_rewrite(&w[k]->src[1], z); nir_instr_move(nir_after_instr(nir_def_instr(z)), &w[k]->instr);
   }
   nir_progress(true, f, nir_metadata_control_flow);
}

static const nir_shader_compiler_options opts = {
   .lower_fdiv = true, .lower_flrp32 = true, .lower_flrp16 = true, .lower_fpow = true, .lower_fmod = true, .lower_ffract = true, .lower_fceil = true, .lower_isign = true, .lower_fdph = true, .lower_bitfield_extract = true, .lower_bitfield_insert = true,
   .lower_pack_unorm_4x8 = true, .lower_pack_unorm_2x16 = true, .lower_unpack_unorm_4x8 = true, .lower_unpack_unorm_2x16 = true, .lower_pack_snorm_4x8 = true, .lower_unpack_snorm_4x8 = true, .lower_extract_byte = true, .lower_extract_word = true, .lower_insert_byte = true, .lower_insert_word = true,
   .lower_uadd_sat = true, .lower_uadd_carry = true, .lower_usub_borrow = true, .has_fsub = true, .has_isub = true, .lower_to_scalar = true, .lower_uniforms_to_ubo = true, .float_mul_add32 = nir_float_muladd_support_has_fmad | nir_float_muladd_support_has_ffma | nir_float_muladd_support_prefers_split,
};
static int type_size(const struct glsl_type *t, bool bindless) { (void)bindless; return glsl_count_attribute_slots(t, false); }
static unsigned type_size_u(const struct glsl_type *t, bool bindless) { return type_size(t, bindless); }
void tg_handed_on(const struct nir_shader *nir, uint8_t to[256])
{
   nir_shader *s = nir_shader_clone(NULL, nir); memset(to, 0, 256);
   NIR_PASS(_, s, nir_lower_io, nir_var_shader_in | nir_var_shader_out, type_size_u, nir_lower_io_use_interpolated_input_intrinsics); NIR_PASS(_, s, nir_lower_vars_to_ssa); NIR_PASS(_, s, nir_opt_copy_prop); NIR_PASS(_, s, nir_opt_dce);
   bool twice[256] = { false };
   nir_foreach_block(b, nir_shader_get_entrypoint(s)) nir_foreach_instr(q, b) {
      if (q->type != nir_instr_type_intrinsic) continue;
      nir_intrinsic_instr *i = nir_instr_as_intrinsic(q); if (i->intrinsic != nir_intrinsic_store_output) continue;
      if (!nir_src_is_const(i->src[1])) { memset(to, 0, 256); break; }
      for (unsigned j = 0, l = nir_intrinsic_io_semantics(i).location + nir_src_as_uint(i->src[1]); j < nir_src_num_components(i->src[0]) && l < 64; j++) {
         if (!(nir_intrinsic_write_mask(i) >> j & 1)) continue;
         unsigned at = 4 * l + nir_intrinsic_component(i) + j; nir_scalar x = nir_scalar_chase_movs(nir_get_scalar(i->src[0].ssa, j)); uint8_t v = 0;
         if (nir_scalar_is_const(x)) v = 255;
         else if (nir_scalar_is_intrinsic(x)) {
            nir_intrinsic_instr *p = nir_def_as_intrinsic(x.def);
            if (p->intrinsic == nir_intrinsic_load_input && nir_src_is_const(p->src[0])) { unsigned a = nir_intrinsic_base(p) + nir_src_as_uint(p->src[0]); if (a < 16) v = 1 + 4 * a + nir_intrinsic_component(p) + x.comp; }
            else if (p->intrinsic == nir_intrinsic_load_ubo && nir_src_is_const(p->src[0]) && nir_src_is_const(p->src[1])) v = 255;
         }
         to[at] = twice[at] ? 0 : v; twice[at] = true;
      }
   }
   ralloc_free(s);
}

/* (loops are not unrolled: GTK's programs are a quarter to a third shorter so, and run 1 .. 3 % more instructions) */
static void better(nir_shader *s, bool algebra)
{
   bool ch; const nir_opt_peephole_select_options sel = { .limit = 2, .expensive_alu_ok = true }; struct set *no = _mesa_pointer_set_create(NULL);      /* (what has changed nothing since the last change is not tried again) */
#define DO(pass, ...) NIR_LOOP_PASS(ch, no, s, pass, ##__VA_ARGS__)
   do {
      ch = false;
      DO(nir_opt_copy_prop); DO(nir_opt_dce); DO(nir_opt_dead_cf); DO(nir_opt_cse); DO(nir_opt_constant_folding);
      if (algebra) { DO(nir_opt_peephole_select, &sel); DO(nir_lower_alu_to_scalar, NULL, NULL); DO(nir_lower_all_phis_to_scalar); NIR_LOOP_PASS_NOT_IDEMPOTENT(ch, no, s, nir_opt_algebraic); NIR_LOOP_PASS_NOT_IDEMPOTENT(ch, no, s, nir_opt_if, 0); DO(nir_opt_undef); }
   } while (ch);
   _mesa_set_destroy(no, NULL);
}

/* the constants with a fixed place: do they fit into c[16] .. next to what else goes there? */
static void scan(struct cc *c)
{
   int tex = 0, vb = 0; bool dyn = false; uint32_t at[17]; int n = 0;
   nir_foreach_block(b, c->f) nir_foreach_instr(i, b) {
      if (i->type == nir_instr_type_tex) tex |= 1 << nir_instr_as_tex(i)->texture_index;
      if (i->type != nir_instr_type_intrinsic) continue;
      nir_intrinsic_instr *q = nir_instr_as_intrinsic(i);
      if (c->k->ids && (q->intrinsic == nir_intrinsic_load_vertex_id || q->intrinsic == nir_intrinsic_load_vertex_id_zero_base || q->intrinsic == nir_intrinsic_load_instance_id || q->intrinsic == nir_intrinsic_load_base_instance)) vb |= 1 << (c->k->ids - 1);
      if (q->intrinsic == nir_intrinsic_load_input && c->s->info.stage == MESA_SHADER_VERTEX) { int a = nir_intrinsic_base(q); if (a < 16) vb |= 1 << c->k->attr[a].vb; }
      if (q->intrinsic != nir_intrinsic_load_ubo || !nir_src_is_const(q->src[0])) continue;
      if (!nir_src_is_const(q->src[1])) { dyn = true; continue; }
      for (int j = 0; j < q->def.num_components; j++) if (nir_def_components_read(&q->def) >> j & 1) { uint32_t x = nir_src_as_uint(q->src[0]) << 24 | (nir_src_as_uint(q->src[1]) + 4 * j); int e = 0; while (e < n && at[e] != x) e++; if (e == n && n < 17) at[n++] = x; }
   }
   const bool vs = c->s->info.stage == MESA_SHADER_VERTEX; const int other = vs ? 2 + util_bitcount(vb) : 4 * util_bitcount(tex) + c->k->blend + dyn; c->uses_ubo_mem = n + other > 16;
   c->room = 16 - other - (c->uses_ubo_mem ? 4 : n) - 2 * !vs;      /* (finish() takes two) */
}

/* each part of the colour is written once, and for all pixels */
static bool plain(nir_function_impl *f)
{
   uint32_t seen = 0; nir_foreach_block(b, f) nir_foreach_instr(i, b) {
      nir_intrinsic_instr *o = i->type == nir_instr_type_intrinsic ? nir_instr_as_intrinsic(i) : NULL; if (!o || o->intrinsic != nir_intrinsic_store_output) continue;
      uint32_t m = nir_intrinsic_write_mask(o) << nir_intrinsic_component(o); if (seen & m || b->cf_node.parent->type != nir_cf_node_function) return false; seen |= m;
   }
   return true;
}

/* A register written at one place only is the value written there, for all that come behind it: no copy, and what can be read again (a flat input) needs no register */
static void once(nir_shader *s)
{
   nir_function_impl *f = nir_shader_get_entrypoint(s); nir_metadata_require(f, nir_metadata_dominance); nir_index_instrs(f);
   nir_foreach_instr_safe(i, nir_start_block(f)) {
      if (i->type != nir_instr_type_intrinsic || nir_instr_as_intrinsic(i)->intrinsic != nir_intrinsic_decl_reg) continue;
      nir_intrinsic_instr *r = nir_instr_as_intrinsic(i), *st = NULL; bool ok = true;
      nir_foreach_reg_store(u, r) { ok &= !st; st = nir_instr_as_intrinsic(nir_src_use_instr(u)); }
      if (!ok || !st || of_reg(st->src[0].ssa)) continue;
      nir_foreach_reg_load(u, r) { nir_instr *l = nir_src_use_instr(u); ok &= l->index > st->instr.index && nir_block_dominates(st->instr.block, l->block); }
      if (!ok) continue;
      nir_foreach_reg_load_safe(u, r) { nir_instr *l = nir_src_use_instr(u); nir_def_rewrite_uses(nir_instr_def(l), st->src[0].ssa); nir_instr_remove(l); }
      nir_instr_remove(&st->instr); nir_instr_remove(i);
   }
}
/* gl_FragCoord is an input for softpipe; here it is a number that the circuit has */
static bool place(nir_builder *b, nir_intrinsic_instr *i, void *data)
{
   (void)data; if ((i->intrinsic != nir_intrinsic_load_input && i->intrinsic != nir_intrinsic_load_interpolated_input) || nir_intrinsic_io_semantics(i).location != VARYING_SLOT_POS) return false;
   b->cursor = nir_before_instr(&i->instr); nir_def_replace(&i->def, nir_channels(b, nir_load_frag_coord(b), nir_component_mask(i->def.num_components) << nir_intrinsic_component(i))); return true;
}
#define PLACE(s) do { if ((s)->info.stage == MESA_SHADER_FRAGMENT) NIR_PASS(_, s, nir_shader_intrinsics_pass, place, nir_metadata_control_flow, NULL); } while (0)
static uint32_t *compile(const nir_shader *nir, const struct tg_key *key, int way, size_t *bytes, char *why, size_t why_n, int *instructions)
{
   struct cc *c = calloc(1, sizeof *c); nir_shader *s = nir_shader_clone(NULL, nir); uint32_t *volatile out = NULL; bool vs = s->info.stage == MESA_SHADER_VERTEX; static const nir_lower_tex_options tl = { .lower_txp = ~0u, .lower_rect = true };

   c->s = s; c->k = key; c->way = way; c->why = why; c->why_n = why_n; s->options = &opts; if (why_n) *why = 0;
   if (setjmp(c->out)) goto end;
   NIR_PASS(_, s, nir_lower_io, nir_var_shader_in | nir_var_shader_out, type_size_u, nir_lower_io_use_interpolated_input_intrinsics); PLACE(s); NIR_PASS(_, s, nir_lower_tex, &tl); NIR_PASS(_, s, nir_lower_vars_to_ssa);
   NIR_PASS(_, s, nir_lower_indirect_derefs_to_if_else_trees, nir_var_function_temp, UINT32_MAX); NIR_PASS(_, s, nir_lower_vars_to_ssa); s->info.flrp_lowered = false; NIR_PASS(_, s, nir_lower_flrp, 16 | 32, false); better(s, true);
   { int most = tg_more & 16 ? 1024 : 512; *instructions = 0; nir_foreach_block(b, nir_shader_get_entrypoint(s)) nir_foreach_instr(i, b) *instructions += i->type == nir_instr_type_alu && !copies(nir_instr_as_alu(i)); if (*instructions * 5 / 4 > most) NO("%d instructions or more", *instructions * 5 / 4); }      /* (it was at least 3/2 in all shaders seen) */
  
   { bool ch = false; NIR_PASS(ch, s, nir_opt_idiv_const, 8); if (!vs) NIR_PASS(ch, s, nir_shader_intrinsics_pass, derivatives, nir_metadata_control_flow, NULL); if (ch) better(s, true); }
   { bool ch = true; while (ch) { ch = false; NIR_PASS(ch, s, nir_opt_algebraic_late); if (ch) { NIR_PASS(_, s, nir_opt_copy_prop); NIR_PASS(_, s, nir_opt_dce); NIR_PASS(_, s, nir_opt_cse); } } }
   NIR_PASS(_, s, nir_lower_alu_to_scalar, NULL, NULL); known(s); NIR_PASS(_, s, nir_shader_lower_instructions, lower_filter, lower, NULL); better(s, false);
   if (vs) { NIR_PASS(_, s, nir_lower_io_to_scalar, nir_var_shader_out, NULL, NULL); better(s, false); soon(s); }
   if (!way) NIR_PASS(_, s, nir_opt_licm, NULL);           /* (what is the same each time round is made before the loop, and needs a register in it) */
   { const nir_move_options mv = nir_move_const_undef | nir_move_load_input | nir_move_load_ubo | nir_move_copies | nir_move_comparisons; NIR_PASS(_, s, nir_opt_sink, mv); NIR_PASS(_, s, nir_opt_move, mv); }
   nir_shader_gather_info(s, nir_shader_get_entrypoint(s)); NIR_PASS(_, s, nir_convert_from_ssa, true, false); once(s); NIR_PASS(_, s, nir_opt_dce);
   if (way > 1) { const nir_schedule_options so = { .threshold = 20, .fallback = way == 3 }; NIR_PASS(_, s, nir_schedule, &so); }
   NIR_PASS(_, s, nir_trivialize_registers); c->f = nir_shader_get_entrypoint(s); nir_index_ssa_defs(c->f); c->nd = c->f->ssa_alloc; c->def = malloc(sizeof(int) * (c->nd + 1)); c->file = calloc(c->nd + 1, 3); c->fuse = (int8_t *)c->file + c->nd + 1; c->which = (uint8_t *)c->fuse + c->nd + 1;
   { int n = 0; nir_foreach_block(b, c->f) nir_foreach_instr(i, b) { nir_def *d = nir_instr_def(i); if (d) c->def[d->index] = n, n += d->num_components; } c->at = malloc(sizeof(int) * (n + 1)); memset(c->at, -1, sizeof(int) * (n + 1)); }
   if (getenv("TINYGPU_NIR")) nir_print_shader(s, stderr);
   files(c); scan(c); plan(c);

   if (vs) {                                              /* the vertex' number (a warp is 32 threads or 16, R30 says it), the place of its record */
      int lanes = opi(c, AND, reg(c, R), fixed(c, R, 30), 0xffff), id = op2(c, ADD, reg(c, R), op2(c, MUL, reg(c, R), fixed(c, R, 29), lanes), fixed(c, R, 31)), base = ldk(c, R, slot(c, 5, 5u, 2u, 2u, 1u, F_SHR)), first = ldk(c, R, slot(c, 2, 5u, 0u));
      c->vid = op2(c, ADD, reg(c, R), id, first); c->vrec = op2(c, ADD, reg(c, R), base, opi(c, MUL, reg(c, R), id, 0)); c->nout = 4; for (uint32_t j = 0; j < 4; j++) { uint32_t o[3] = { 0x100, j, j }; memcpy(c->outw + 3 * j, o, sizeof o); }
      int at = c->n - 2; while (!((c->i[at].w >> 7 & 31) == MUL && c->i[at].w >> 28 == 6)) at--;           /* (its size is known at the end) */
      c->nk = 0; list(c, &nir_start_block(c->f)->cf_node, NULL); const int rec = tg_more & 12 ? (c->nout + 1) & ~1 : c->nout; c->i[at].w = word(MUL, true, 2 * rec); c->number = rec;      /* (whole 8 bytes) */ put(c, NORMAL, 0xF0000000u, -1, -1, -1);
   } else {
      c->number = key->blend ? 10 : 7; c->kill = -1; int rest = c->nlab++, end = c->nlab++, z = fmak(c, FMAC, reg(c, F), fixed(c, F, 0), -1, 1); z = fmak(c, FMAI, reg(c, R), fixed(c, F, 1), z, 2);
      if (key->blend) branch(c, BNZ, opi(c, FLT, reg(c, R), opi(c, LDK, reg(c, R), -1, 6), 0), rest, end);
      c->plain_out = plain(c->f); for (int j = 0; j < 4; j++) { c->o[j] = -1; if (!c->plain_out) { c->v[c->o[j] = reg(c, F)].many = true; opi(c, MOV, c->o[j], -1, j == 3 ? 0x3F800000 : 0); } }
      if (s->info.fs.uses_discard) { c->v[c->kill = reg(c, R)].many = true; opi(c, MOV, c->kill, -1, 0); }
      c->w = fp(c, FRCP, reg(c, F), plane(c, 3), -1); inputs(c);
      list(c, &nir_start_block(c->f)->cf_node, NULL); c->nk = 0; finish(c, z, rest, end);
   }
   if (tg_more & 12) pairs(c);
   registers(c);
   if (tg_more & 12) fuse(c);
   int *lab = malloc(sizeof(int) * (c->nlab + 1)), n = 0; for (int k = 0; k < c->n; k++) if (c->i[k].kind == LABEL) lab[c->i[k].lab] = n; else n++;
   if (getenv("TINYGPU_LIVE")) fprintf(stderr, "try %d: %d instr\n", way, n);
   *instructions = n; if (n > (tg_more & 16 ? 1024 : 512)) { free(lab); NO("%d instructions", n); }
   uint32_t form[256], sl[16], nf = 0, scaled[4] = { 0, 0x477FFF00, 0, 0 }, desc[16], nd = 0; if (!vs) { scaled[2] = nf; form[nf++] = 2; form[nf++] = 0xC7000000; form[nf++] = 0x100; }
   for (int j = 0; j < c->nslot; j++) { sl[j] = nf; for (int q = 0; q < c->slot[j].n; q++) form[nf++] = c->slot[j].w[q]; form[nf++] = 0x100; }
   for (uint32_t j = 0; j < 4 && !vs; j++) desc[nd++] = 1 << 16 | j, desc[nd++] = TG_C_TEX + 16 * j;
   if (!vs && key->blend) for (uint32_t j = 0; j < 4; j++) { uint32_t *q = c->in + 4 * c->nin++; q[0] = ~0u; q[1] = TG_C_BLEND + 4 * j; q[2] = 3; q[3] = 6 + j; }
   uint32_t cnt[9] = { 2 * n, 0, 4 * c->nin, vs ? 3 * c->nout : 0, c->nslot, 0, vs ? 0 : 4, nd, nf }, tot = 15; for (int j = 0; j < 9; j++) tot += cnt[j];
   /* threads see each other only through the memory, and no pixel shader from here stores anything (derivatives() needs no neighbour). If one ever does: its pass asks for whole squares (TINYGPU_PASS_NEIGHBOURS) */
   bool looks = false; for (int k = 0; k < c->n && !vs; k++) looks |= c->i[k].kind == NORMAL && (c->i[k].w >> 28 & 15) == 6 && (c->i[k].w >> 7 & 31) == ST;
   out = malloc(4 * tot); uint32_t *q = out, h[6] = { 0x48534754, 1, (vs ? 0 : 1) | (uint32_t)c->pixel_y << 8 | (uint32_t)looks << 9, vs ? 4 * c->number : 0, 0, vs ? 0 : c->number }; memcpy(q, h, 24); memcpy(q + 6, cnt, 36); q += 15;
   for (int k = 0, pc = 0; k < c->n; k++) {
      struct ins *i = &c->i[k]; uint64_t w = i->w; if (i->kind == LABEL) continue;
#define NO_OF(x) ((x) < 0 ? 0u : (uint32_t)c->v[x].color)
      if (i->kind == BR) w = 0x1E000000u | (uint32_t)(lab[i->lab] >> 8) << 12 | (lab[i->lab] & 255);
      else if (i->kind == BNZ || i->kind == BZ) { uint32_t l = lab[i->lab], j = lab[i->join]; w = (uint64_t)(l | (uint32_t)(l == j) << 10 | j << 16 | (uint32_t)(pc + 1 == (int)j) << 26) << 32 | 6u << 28 | NO_OF(i->s) << 18 | 1u << 12 | (uint32_t)i->kind << 7; }
      else {
         w |= NO_OF(i->d) << 23 | NO_OF(i->s) << 18 | NO_OF(i->t) << 13;
         if ((w >> 28 & 15) == 6) { if (i->d >= 0) w |= c->v[i->d].file << 4; if (i->s >= 0) w |= c->v[i->s].file << 6; if (i->t >= 0) w |= c->v[i->t].file << 5; }
      }
      *q++ = (uint32_t)w; *q++ = w >> 32; pc++;
   }
   if (!getenv("TINYGPU_NO_ORDER")) tg_order(q - 2 * n, n);
   if (!getenv("TINYGPU_WAIT_ALL")) tg_waits(q - 2 * n, n, tg_more & 32);
   memcpy(q, c->in, 16 * c->nin); q += 4 * c->nin; if (vs) { memcpy(q, c->outw, 12 * c->nout); q += 3 * c->nout; } memcpy(q, sl, 4 * c->nslot); q += c->nslot; if (!vs) { memcpy(q, scaled, 16); q += 4; } memcpy(q, desc, 4 * nd); q += nd; memcpy(q, form, 4 * nf);
   *bytes = 4 * tot; free(lab);
end:
   free(c->def); free(c->file); free(c->at); free(c); ralloc_free(s); return out;
}
uint32_t *tg_compile(const nir_shader *nir, const struct tg_key *key, size_t *bytes, char *why, size_t why_n, int *instructions)
{
   uint32_t *q = NULL; int n = 0;                          /* as it is written, but for the loops; as it is written; in an order that looks at the registers; in one that needs as few as it can */
   for (int k = 0; k < 4 && !q; k++) {
      q = compile(nir, key, k, bytes, why, why_n, &n); if (!q && (!why_n || (!strstr(why, "registers") && !(strstr(why, "instructions") && n < (tg_more & 16 ? 1080 : 540))))) break;      /* (the others are not so much shorter) */
   }
   if (q && instructions) *instructions = n;
   return q;
}

/* the shader with its inputs and outputs as numbers and without what is not needed, for the CPU to read (tg_pipe.c: flat()); ralloc_free() it */
nir_shader *tg_plain(const nir_shader *nir)
{
   nir_shader *s = nir_shader_clone(NULL, nir); s->options = &opts;
   NIR_PASS(_, s, nir_lower_io, nir_var_shader_in | nir_var_shader_out, type_size_u, nir_lower_io_use_interpolated_input_intrinsics); PLACE(s); NIR_PASS(_, s, nir_lower_vars_to_ssa); better(s, true); NIR_PASS(_, s, nir_lower_alu_to_scalar, NULL, NULL); better(s, false);
   nir_index_ssa_defs(nir_shader_get_entrypoint(s)); return s;
}
