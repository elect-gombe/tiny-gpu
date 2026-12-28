// sim32.py's execution of a program: warps of threads with 32-bit registers, their branches, the memories. sim32.py sets up a run and calls sim_run; registers and memory are its arrays.
// All registers are kept as their 32 bits; a floating point operation reads them as floats. Built with -ffp-contract=off: every operation rounds by itself.
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <sstream>
#include <string>
#include <vector>

typedef uint32_t U;
typedef int32_t S;
using std::string;
using std::vector;

struct Run {                                        // (sim32.py's Run: the same fields)
    const char* code;                               // an instruction a line: op, then its operands
    int n, warp, k138, fp18, flat;
    U *R, *F, *priv; int nr, nf, np;                // [register][thread]
    U *mem, *far, *r1, *shared; int64_t nmem, nfar, nr1, nshared; int64_t FAR;
    const U *cst, *tri, *uni;
    const U* unit; int unit_h, unit_w;
    U (*texel)(int, int, int);
    const double* sr; const char* names;            // [name][thread]
    int64_t steps, ran, limit; int depth;
    uint8_t* emitted; U* colour; double* z; uint8_t* alive;
    int64_t lo, hi, base, mask;                     // flat: words lo .. hi - 1 are mem[base | w & mask]
    int error; char message[200];                   // 1: AssertionError, 2: RuntimeError, 3: ValueError, 4: IndexError, 5: KeyError
};

struct Fail { int kind; string what; };
static void need(bool x, const char* what, int kind = 1) { if (!x) throw Fail{kind, what}; }

enum Op { ADD, SUB, MUL, MULHU, AND, OR, MULHS, XOR, SHL, SHR, SAR, MIN, MAX, MINU, MAXU, MOV, CEQ, CNE, CLT, CLE, CLTU, CLEU,       // whole numbers
          FADD, FSUB, FMUL, FMIN, FMAX, FABS, FNEG, FRCP, MOVF,                                                                       // FPU
          FEQ, FNE, FLT, FLE, FNLT, FNLE, CMOV, FMA, FMAC, FMAI, ITOF, UTOF, FTOI, FTOU, FLOOR, BITS, BITSF,
          BNZ, BZ, JOIN, VOTE, BRALL, BR, EXIT, BARRIER, EMITR, EMITRZ, KILL, EMIT, ST, ATOM, CAS,
          LDK, FCVTU, FCVTS, FCVTI, FMULI, SRI, SRF, LD, LDC, TEXL, TEX, MIN16, MAX16, SHADE, TEXEL, QUAD, BAD };

static const char* NAMES[] = {"ADD", "SUB", "MUL", "MULHU", "AND", "OR", "MULHS", "XOR", "SHL", "SHR", "SAR", "MIN", "MAX", "MINU", "MAXU", "MOV", "CMP.eq", "CMP.ne", "CMP.lt", "CMP.le", "CMP.ltu", "CMP.leu",
                              "FADD", "FSUB", "FMUL", "FMIN", "FMAX", "FABS", "FNEG", "FRCP", "MOV.F"};

struct Arg { char k = 0; int64_t a = 0, b = 0; string s; };
struct Ins { Op op; string name; vector<Arg> a; };

static Op opcode(const string& op) {
    for (int i = 0; i <= MOVF; i++) if (op == NAMES[i]) return Op(i);
    string h = op.substr(0, op.find('.'));
    if (h == "CMPF") { string c = op.substr(5); const char* C[] = {"eq", "ne", "lt", "le", "nlt", "nle"}; for (int i = 0; i < 6; i++) if (c == C[i]) return Op(FEQ + i); return BAD; }
    if (op == "LDK") return LDK;
    if (op == "FCVTU") return FCVTU;
    if (op == "FCVTS") return FCVTS;
    if (op == "FCVTI") return FCVTI;
    if (op == "FMULI") return FMULI;
    if (op == "TEX.L") return TEXL;
    if (op == "BITS.F") return BITSF;
    if (h == "SR") return op == "SR.F" ? SRF : SRI;
    const char* H[] = {"CMOV", "FMA", "FMAC", "FMAI", "ITOF", "UTOF", "FTOI", "FTOU", "FLOOR", "BITS", "BNZ", "BZ", "JOIN", "VOTE", "BRALL", "BR", "EXIT", "BARRIER", "EMITR", "EMITRZ", "KILL", "EMIT", "ST", "ATOM", "CAS", "LD", "LDC", "TEX", "MIN16", "MAX16", "SHADE", "TEXEL", "QUAD"};
    const Op O[] = {CMOV, FMA, FMAC, FMAI, ITOF, UTOF, FTOI, FTOU, FLOOR, BITS, BNZ, BZ, JOIN, VOTE, BRALL, BR, EXIT, BARRIER, EMITR, EMITRZ, KILL, EMIT, ST, ATOM, CAS, LD, LDC, TEX, MIN16, MAX16, SHADE, TEXEL, QUAD};
    for (int i = 0; i < int(sizeof O / sizeof *O); i++) if (h == H[i]) return O[i];
    return BAD;
}

static float F_(U x) { float f; memcpy(&f, &x, 4); return f; }
static U B_(float f) { U x; memcpy(&x, &f, 4); return x; }
static U cut(U x) { return x & 0xFFFFFFC0u; }
static U f18(U b) { return (b + 31 + ((b >> 6) & 1)) & 0xFFFFFFC0u; }
static U flush(U b) { return b & 0x7F800000u ? b : b & 0x80000000u; }
static U once(double x) {                           // an exact result rounded once to 18 bits, to the nearest, even at a tie
    if (std::isfinite(x)) { int e; double m = std::frexp(x, &e); x = std::ldexp(std::nearbyint(m * 262144.), e - 18); }
    return B_(float(x));
}
static U frcp(U b) {                                // the 138K core's FRCP, bit by bit (src/frcp.sv)
    static const struct Table { int64_t t[128]; Table() { for (int i = 0; i < 128; i++) t[i] = llrint(std::nearbyint(1024 / (1 + (i + .5) / 128))); } } RCP;
    int64_t s = b & 0x80000000u, e = b >> 23 & 255, f = b >> 6 & 0x1FFFF, m = 1 << 17 | f, r = RCP.t[f >> 10];
    int64_t v = (r << 24) + r * (((int64_t(1) << 27) - m * r) >> 3), g = (v >> 16) + (v >> 15 & 1), o = g >> 18; g >>= o; int64_t q = 253 - e + o;
    int64_t y = q <= 0 ? 0 : q >= 255 ? 0x7F800000 : q << 23 | (g & 0x1FFFF) << 6;
    y = (e == 0 ? 0x7F800000 : e == 255 ? 0 : y) | s;
    return U(e == 255 && f != 0 ? 0x7FC00000 : y);
}
static int64_t order(U b) { int64_t m = b & 0x7FFFFFFF; return b >> 31 ? -m : m; }
static U ftoi(float x, double lo, double hi) {
    double y = std::trunc(double(x));
    if (std::isnan(y)) y = 0; else if (std::isinf(y)) y = y > 0 ? hi : lo;
    y = y < lo ? lo : y > hi ? hi : y;
    return U(int64_t(y));
}
static U to16(float x) { S v = S(ftoi(x, -2147483648., 2147483647.)); return U(v < -32768 ? -32768 : v > 32767 ? 32767 : v) & 0xFFFF; }

typedef vector<uint8_t> Mask;
static bool any(const Mask& m) { for (auto x : m) if (x) return true; return false; }
static bool all(const Mask& m) { for (auto x : m) if (!x) return false; return true; }
struct Entry { int pc, meet; Mask on; };            // meet < 0: they never meet
struct Level { bool cw; Mask am; int cj; Mask who; int where; };

struct Warp {
    Run& r; const vector<Ins>& code; const vector<int>& srs;
    int lo, n, cj = -1; bool wait = false, cw = false, vote = false;
    vector<Entry> stack; vector<Level> lv; Mask helper;
    Warp(Run& r, const vector<Ins>& code, const vector<int>& srs, int lo, int hi) : r(r), code(code), srs(srs), lo(lo), n(hi - lo), helper(hi - lo, 0) { stack.push_back({0, -1, Mask(n, 1)}); }

    U& R(int64_t i, int k) { need(i >= 0 && i < r.nr, "no such register", 4); return r.R[i * r.n + lo + k]; }
    U& F(int64_t i, int k) { need(i >= 0 && i < r.nf, "no such register", 4); return r.F[i * r.n + lo + k]; }
    U get(const Arg& x, int k) {
        switch (x.k) {
        case 'R': return R(x.a, k);
        case 'F': return F(x.a, k);
        case 'i': case 'n': return U(x.a);
        case 'c': need(x.a >= 0 && x.a / 4 < 1024, "constant memory: outside", 4); return r.cst[x.a / 4];
        case 't': need(x.a >= 0 && x.a < 256, "tri: outside", 4); return r.tri[x.a];
        }
        throw Fail{3, "an operand that is no number"};
    }
    bool truth(U x) const { return (r.k138 ? x & 1 : x) != 0; }
    U number(int64_t k) const { need(k >= 0 && k < 272, "no such constant", 4); return k < 16 ? r.tri[k] : k < 32 ? r.uni[k - 16] : r.tri[k - 16]; }
    U addr(const Arg& x, int k) {
        U q = (x.a >= 0 ? R(x.a, k) : 0) + U(x.b);
        return r.k138 ? (q & 0x400000 ? q & 0x7FFFFF : q & 0x3FFFF) << 1 : q;
    }
    U& space(const string& s, int64_t w, int k) {
        if (r.flat) {
            if (w >= r.FAR) { need(w - r.FAR < r.nfar, "an address outside the memory", 4); return r.far[w - r.FAR]; }
            if (w >= r.lo && w < r.hi) w = r.base | (w & r.mask);
            need(w < r.nmem, "an address outside the memory", 4); return r.mem[w];
        }
        if (r.k138 && w >= 0x200000) { need(w >= r.FAR && w - r.FAR < r.nfar, "an address outside the memory"); return r.far[w - r.FAR]; }
        if (r.k138 && w >= 32768) { need(w - 32768 < r.nr1, "an address outside the memory", 4); return r.r1[w - 32768]; }
        if (s == "g" || r.k138) { need(w < r.nmem, "an address outside the memory", 4); return r.mem[w]; }
        if (s == "s") { need(w < r.nshared, "an address outside the shared memory", 4); return r.shared[w]; }
        need(w < r.np, "an address outside the thread's memory", 4); return r.priv[w * r.n + lo + k];
    }

    void branch(Op h, const Ins& q, int pc) {       // BNZ, BZ and JOIN of the 138K core as its circuit does them: am runs up to cj, cw: others wait to do so
        Entry& top = stack.back();
        if (h == JOIN) {
            if (cj != pc) return;
            need(!lv.empty(), "JOIN without a level", 4);
            if (cw) { top.on = lv.back().who; top.pc = lv.back().where; cw = false; }
            else { cw = lv.back().cw; top.on = lv.back().am; cj = lv.back().cj; lv.pop_back(); top.pc = cj == pc ? pc : pc + 1; }
            return;
        }
        Mask am = top.on, t(n), e(n);
        for (int k = 0; k < n; k++) { bool y = ((R(q.a[0].a, k) & 1) != 0) == (h == BNZ); t[k] = am[k] && y; e[k] = am[k] && !y; }
        int l = int(q.a[1].a), j = int(q.a[2].a); bool two = any(t) && any(e), keep = l != j && pc + 1 != j, more = two && (cj != j || (keep && cw));
        if (any(t) && !(two && l == j)) top.pc = l;
        if (two) {
            if (more) { lv.push_back({cw, am, cj, Mask(), -1}); need(lv.size() <= 16, "more than 16 levels"); if (int(lv.size()) > r.depth) r.depth = int(lv.size()); }
            if (keep) { need(!lv.empty(), "no level to wait in", 4); lv.back().who = e; lv.back().where = pc + 1; }
            top.on = l == j ? e : t; cj = j; cw = keep || (cw && !more);
        }
    }

    void step() {
        Entry& top = stack.back(); int pc = top.pc;
        if (pc == top.meet || !any(top.on)) { stack.pop_back(); return; }
        Mask on = top.on;
        r.steps++; for (auto x : on) r.ran += x; if (int(stack.size()) > r.depth) r.depth = int(stack.size());
        if (r.steps > r.limit) throw Fail{2, "does not end"};
        need(pc >= 0 && pc < int(code.size()), "ran past the program's end", 4);
        const Ins& q = code[pc]; const vector<Arg>& a = q.a; top.pc = pc + 1; Op h = q.op;
        if (r.k138 && (h == BNZ || h == BZ || h == JOIN)) return branch(h, q, pc);
        switch (h) {
        case BNZ: case BZ: {
            Mask t(n), e(n);
            for (int k = 0; k < n; k++) { bool y = truth(R(a[0].a, k)) == (h == BNZ); t[k] = on[k] && y; e[k] = on[k] && !y; }
            int l = int(a[1].a), j = int(a[2].a);
            if (!any(e)) top.pc = l;
            else if (any(t)) {
                bool same = top.meet == j;
                if (same) stack.pop_back(); else top.pc = j >= 0 ? j : int(code.size());
                if (j < 0 && !same) stack.pop_back();
                stack.push_back({pc + 1, j, e}); stack.push_back({l, j, t});
            }
            return;
        }
        case VOTE:
            need(all(on), "a vote while threads are elsewhere"); vote = true;
            for (int k = 0; k < n; k++) vote = vote && (R(a[0].a, k) & 0x8000);
            return;
        case BRALL: if (vote) top.pc = int(a[0].a); return;
        case BR: top.pc = int(a[0].a); return;
        case EXIT:
            need(cj < 0, "EXIT while threads wait");
            for (auto& s : stack) for (int k = 0; k < n; k++) if (on[k]) s.on[k] = 0;
            return;
        case BARRIER: {
            Mask alive(n, 0);
            for (auto& s : stack) for (int k = 0; k < n; k++) alive[k] |= s.on[k];
            need(alive == on, "a barrier that not all threads reach"); wait = true; return;
        }
        case EMITR: case EMITRZ: {
            bool before = false; for (int k = 0; k < n; k++) before |= r.emitted[lo + k];
            need(cj < 0 && !before, "EMITR while threads wait, or twice"); top.on.assign(n, 0);
            for (int k = 0; k < n; k++) {
                U z = (R(a[1].a, k) ^ (h == EMITRZ ? 0x8000 : 0)) & 0xFFFF;
                r.emitted[lo + k] = z != 0xFFFF;
                if (z != 0xFFFF) { r.colour[lo + k] = R(a[0].a, k) & 0xFFFF; r.z[lo + k] = z / 65535.; r.alive[lo + k] = 1; }
            }
            return;
        }
        case KILL: for (int k = 0; k < n; k++) helper[k] |= on[k]; return;
        case EMIT:
            for (int k = 0; k < n; k++) if (on[k]) {
                r.emitted[lo + k] = 1; r.colour[lo + k] = get(a[0], k);
                r.z[lo + k] = a[1].k == 'F' ? double(F_(get(a[1], k))) : double(get(a[1], k)); r.alive[lo + k] = !helper[k];
            }
            return;
        case ST: case ATOM: case CAS: return memory(q, on);
        default: break;
        }
        need(!a.empty(), "an instruction without operands", 3);
        const Arg& d = a[0];
        static thread_local vector<U> v; v.assign(n, 0);
        switch (h) {
        case LDK: { U x = number(a[1].a); for (int k = 0; k < n; k++) v[k] = x; break; }
        case FCVTU: case FCVTS: for (int k = 0; k < n; k++) { U x = R(a[1].a, k) & 0xFFFF; v[k] = B_(h == FCVTU ? float(x) : float(S(x << 16) >> 16)); } break;
        case FCVTI: for (int k = 0; k < n; k++) v[k] = to16(F_(F(a[1].a, k))); break;
        case FMULI: for (int k = 0; k < n; k++) {
                U x = F(a[1].a, k), y = F(a[2].a, k);
                v[k] = to16(r.fp18 ? F_(flush(once(double(F_(flush(x))) * double(F_(flush(y)))))) : F_(x) * F_(y));
            } break;
        case SRI: case SRF: {
            int i = a[1].k == 's' ? int(a[1].a) : -1;
            for (int k = 0; k < n; k++) {
                double x;
                if (a[1].s == "helper") x = helper[k]; else { need(i >= 0, a[1].s.c_str(), 5); x = r.sr[size_t(i) * r.n + lo + k]; }
                v[k] = h == SRF ? B_(float(x)) : U(int64_t(x));
            }
            break;
        }
        case LD: {
            for (int k = 0; k < n; k++) if (on[k]) need(!(addr(a[1], k) & 3), "an address that is no word's");
            for (int k = 0; k < n; k++) if (on[k]) v[k] = space(a[2].s, addr(a[1], k) >> 2, k);
            break;
        }
        case LDC: for (int k = 0; k < n; k++) v[k] = r.cst[(addr(a[1], k) >> 2) % 1024]; break;
        case TEXL: {
            need(r.unit, "no texture", 3); int H = r.unit_h, W = r.unit_w;
            for (int k = 0; k < n; k++) {
                int u = R(a[1].a, k) & 0xFFFF, w = R(a[2].a, k) & 0xFFFF, x = u >> 8, y = w >> 8, fx = u >> 4 & 15, fy = w >> 4 & 15;
                U c[4]; int g[4], m = 0;
                for (int j = 0; j < 2; j++) for (int i = 0; i < 2; i++, m++) { c[m] = r.unit[size_t((y + j) % H) * W + (x + i) % W]; g[m] = (i ? fx : 16 - fx) * (j ? fy : 16 - fy); }
                U out = 0; const int shift[] = {11, 5, 0}; const U mask[] = {31, 63, 31};
                for (int i = 0; i < 3; i++) { U s = 0; for (int j = 0; j < 4; j++) s += ((c[j] >> shift[i]) & mask[i]) * g[j]; out += ((s + 128) >> 8) << shift[i]; }
                v[k] = out;
            }
            break;
        }
        case TEX:
            need(r.unit, "no texture", 3);
            for (int k = 0; k < n; k++) { size_t i = size_t(R(a[2].a, k) >> 8 & 255) << 8 | (R(a[1].a, k) >> 8 & 255); need(i < size_t(r.unit_h) * r.unit_w, "outside the texture", 4); v[k] = r.unit[i]; }
            break;
        case MIN16: case MAX16: for (int k = 0; k < n; k++) {
                U x = R(a[1].a, k), y = R(a[2].a, k); int16_t s = int16_t(x), t = int16_t(y);
                v[k] = uint16_t(h == MIN16 ? (s < t ? s : t) : (s > t ? s : t)) | (x & y & 0xFFFF0000u);
            } break;
        case SHADE: for (int k = 0; k < n; k++) { U x = R(a[1].a, k), c = x & 0xFFFF; v[k] = R(a[2].a, k) & 0x8000 ? x - (((c >> 2) & 0x39E7) + ((c >> 3) & 0x00E3)) : x; } break;
        case TEXEL:
            need(r.texel, "no texel()", 3);
            for (int k = 0; k < n; k++) v[k] = on[k] ? r.texel(S(get(a[1], k)), S(get(a[2], k)), int(a[3].a)) : 0;
            break;
        case QUAD: {
            const string& w = a[2].s;
            for (int k = 0; k < n; k++) { int j = w == "left" ? k & ~1 : w == "right" ? k | 1 : w == "upper" ? k & ~2 : k | 2; need(j < n, "a quad that is not full", 4); v[k] = get(a[1], j); }
            break;
        }
        default: {
            const Arg* s[5] = {}; int ns = 0;
            for (size_t i = 1; i < a.size(); i++) if (a[i].k != 's') { need(ns < 5, "too many operands", 3); s[ns++] = &a[i]; }
            auto in = [&](int i, int k) { need(i < ns, "an operand is missing", 3); return get(*s[i], k); };
            bool fpu = r.k138 && r.fp18;
            if (h == CMOV) { for (int k = 0; k < n; k++) { on[k] = on[k] && truth(in(0, k)); v[k] = in(1, k); } break; }
            for (int k = 0; k < n; k++) {
                U x = ns > 0 ? in(0, k) : 0, y = ns > 1 ? in(1, k) : 0; U& o = v[k];
                switch (h) {
                case ADD: o = x + y; break;
                case SUB: o = x - y; break;
                case MUL: o = x * y; break;
                case MULHU: o = U(uint64_t(x) * y >> 32); break;
                case AND: o = x & y; break;
                case OR: o = x | y; break;
                case MULHS: o = U(int64_t(S(x)) * S(y) >> 32); break;
                case XOR: o = x ^ y; break;
                case SHL: o = x << (y & 31); break;
                case SHR: o = x >> (y & 31); break;
                case SAR: o = U(S(x) >> (y & 31)); break;
                case MIN: o = S(x) < S(y) ? x : y; break;
                case MAX: o = S(x) > S(y) ? x : y; break;
                case MINU: o = x < y ? x : y; break;
                case MAXU: o = x > y ? x : y; break;
                case MOV: case MOVF: case BITS: case BITSF: o = x; break;
                case CEQ: o = x == y; break;
                case CNE: o = x != y; break;
                case CLT: o = S(x) < S(y); break;
                case CLE: o = S(x) <= S(y); break;
                case CLTU: o = x < y; break;
                case CLEU: o = x <= y; break;
                case FADD: o = fpu ? flush(once(double(F_(flush(x))) + double(F_(flush(y))))) : B_(F_(x) + F_(y)); break;
                case FSUB: o = fpu ? flush(once(double(F_(flush(x))) - double(F_(flush(y))))) : B_(F_(x) - F_(y)); break;
                case FMUL: o = fpu ? flush(once(double(F_(flush(x))) * double(F_(flush(y))))) : B_(F_(x) * F_(y)); break;
                case FMIN: o = fpu ? flush(once(std::fmin(double(F_(flush(x))), double(F_(flush(y)))))) : B_(std::fmin(F_(x), F_(y))); break;
                case FMAX: o = fpu ? flush(once(std::fmax(double(F_(flush(x))), double(F_(flush(y)))))) : B_(std::fmax(F_(x), F_(y))); break;
                case FABS: o = fpu ? flush(once(std::fabs(double(F_(flush(x)))))) : x & 0x7FFFFFFF; break;
                case FNEG: o = fpu ? flush(once(-double(F_(flush(x))))) : x ^ 0x80000000u; break;
                case FRCP: o = fpu ? frcp(x) : B_(1.f / F_(x)); break;
                case FEQ: case FNE: case FLT: case FLE: case FNLT: case FNLE: {
                    bool lt, le, eq;
                    if (r.k138) { int64_t p = order(x), t = order(y); lt = p < t; le = p <= t; eq = p == t; }
                    else { float p = F_(x), t = F_(y); lt = p < t; le = p <= t; eq = p == t; }
                    o = h == FEQ ? eq : h == FNE ? !eq : h == FLT ? lt : h == FLE ? le : h == FNLT ? !lt : !le; break;
                }
                case FMA: case FMAC: case FMAI:
                    if (r.k138) {                   // rs * C[k] + rt, or + C[k - 1]
                        need(!a.empty(), "no operands", 3); int64_t c = a.back().a; if (h == FMAC) need(c % 16, "FMAC without a number before C[k]");
                        U p = F(a[1].a, k), m = cut(number(c)), t = h == FMAC ? cut(number(c - 1)) : F(a[2].a, k);
                        U prod = r.fp18 ? flush(once(double(F_(flush(p))) * double(F_(flush(m))))) : B_(F_(p) * F_(m));
                        U sum = r.fp18 ? flush(once(double(F_(flush(prod))) + double(F_(flush(t))))) : B_(F_(prod) + F_(t));
                        o = h == FMAI ? to16(F_(sum)) : sum; break;
                    }
                    need(h == FMA, q.name.c_str(), 3);
                    { U p = B_(F_(x) * F_(y)); if (r.fp18) p = f18(p); o = B_(F_(p) + F_(in(2, k))); }
                    break;
                case ITOF: o = B_(float(S(x))); break;
                case UTOF: o = B_(float(x)); break;
                case FTOI: o = ftoi(F_(x), -2147483648., 2147483647.); break;
                case FTOU: o = ftoi(F_(x), 0, 4294967295.); break;
                case FLOOR: o = ftoi(std::floor(F_(x)), -2147483648., 2147483647.); break;
                default: throw Fail{3, q.name};
                }
            }
        }
        }
        if (d.k == 'F') {
            bool keeps = r.k138 && r.fp18 && (h <= MOV || h == MOVF || h == CMOV || h == BITS || h == BITSF || h == LD || h == LDK || h == LDC);
            for (int k = 0; k < n; k++) if (on[k]) F(d.a, k) = keeps ? cut(v[k]) : r.fp18 ? f18(v[k]) : v[k];
        } else
            for (int k = 0; k < n; k++) if (on[k]) R(d.a, k) = v[k];
    }

    void memory(const Ins& q, Mask on) {
        const vector<Arg>& a = q.a; int i = q.op == ST ? 0 : 1; const string& s = a[i + 2].s;
        if (s != "p") for (int k = 0; k < n; k++) on[k] = on[k] && !helper[k];
        for (int k = 0; k < n; k++) if (on[k]) need(!(addr(a[i], k) & 3), "an address that is no word's");
        static thread_local vector<U> at, v; at.assign(n, 0); v.assign(n, 0);
        for (int k = 0; k < n; k++) { at[k] = addr(a[i], k); v[k] = get(a[i + 1], k); }
        string what = q.op == ATOM ? q.name.substr(5) : "";
        for (int k = 0; k < n; k++) if (on[k]) {
            U& b = space(s, at[k] >> 2, k); U x = v[k], o = b;
            if (q.op == ST) { b = x; continue; }
            U& d = R(a[0].a, k);
            if (q.op == CAS) { if (o == d) b = x; d = o; continue; }
            U y = what == "add" ? o + x : what == "and" ? o & x : what == "or" ? o | x : what == "xor" ? o ^ x : what == "min" ? (S(o) < S(x) ? o : x) : what == "max" ? (S(o) > S(x) ? o : x)
                : what == "umin" ? (o < x ? o : x) : what == "umax" ? (o > x ? o : x) : x;
            if (what != "add" && what != "and" && what != "or" && what != "xor" && what != "min" && what != "max" && what != "umin" && what != "umax" && what != "swap") throw Fail{5, what};
            b = y; d = o;
        }
    }
};

extern "C" void sim_run(Run* r) {
    r->error = 0;
    try {
        vector<string> names; { std::istringstream s(r->names); string x; while (s >> x) names.push_back(x); }
        vector<Ins> code; vector<int> srs;
        std::istringstream all_(r->code); string line;
        while (std::getline(all_, line)) {
            std::istringstream s(line); Ins q; if (!(s >> q.name)) continue;
            q.op = opcode(q.name); Arg x;
            while (s >> x.k) {
                x.a = x.b = 0; x.s.clear();
                if (x.k == 's') { s >> x.s; x.a = -1; for (size_t i = 0; i < names.size(); i++) if (names[i] == x.s) x.a = int(i); }
                else if (x.k == 'm') s >> x.a >> x.b;
                else s >> x.a;
                q.a.push_back(x);
            }
            code.push_back(q);
        }
        vector<Warp> W;
        for (int k = 0; k < r->n; k += r->warp) W.emplace_back(*r, code, srs, k, k + r->warp < r->n ? k + r->warp : r->n);
        auto left = [&] { for (auto& w : W) if (!w.stack.empty()) return true; return false; };
        auto ready = [&] { for (auto& w : W) if (!w.stack.empty() && !w.wait) return true; return false; };
        while (left()) {
            for (auto& w : W) w.wait = false;
            while (ready())                         // (a slice each, so that atomic operations of several warps mix)
                for (auto& w : W) for (int i = 0; i < 7; i++) if (!w.stack.empty() && !w.wait) w.step();
        }
    } catch (const Fail& f) {
        r->error = f.kind; snprintf(r->message, sizeof r->message, "%s", f.what.c_str());
    }
}
