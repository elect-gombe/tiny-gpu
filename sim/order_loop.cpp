// The order of a kernel's loop, by simulated annealing on a model of the core and its data memory, cycle by cycle, for a whole launch of 4 warps:
// - core_pipe_wide.sv, SB = 2: in kernels the same warp issues while it can, then the next (ISSP = 1); the wait fields as sbann.py sets them (a load's result waits for all
//   of the warp's loads), write port reservations, the gap after multiplies, the branch, the instruction buffers and the one look-up a cycle that fills them, the LSUs (P, Q, R).
// - dmem_sd.sv: which lanes are answered together, the cache's lines (what drives what out), the shared memory, the DMA that fills and empties it; sd_arb.sv, sdram_ctrl.sv.
// The addresses are made up (scene): matrices as a host that sorts every 128 vertices by their matrix has them, vertices anywhere.
// Not in it: instruction cache misses, the program before the loop, the display's reads. The pixel shaders' counterpart: tools/shc/wide/order.cpp.
// Two things an order may do besides taking long: crowded(), and for a core without SMH (strict: core_pipe_wide.sv) a warp that runs too far ahead stops everything (lead())
// stdin:  "evaluations seed strict nodes int-registers fp-registers", then a node a line: "class memory base offset file const nops ops.. nprec prec..", in a valid order.
//         memory: 0 none, 1 the shared memory, 2 the vertex memory, entry by entry, 3 the same, any vertex, 4 a matrix, 5 a table (2 words an entry) and 6 a matrix that are written
//         without being read first; base: a number for each address register; file: of its result, 0 int, 1 FP, -1: none that needs a register of its own
//         const: a constant's number (-1: something else): it may leave the loop for a register of its own, shared by the nodes with this number
//         ops: nodes whose result it reads (x + nodes: the one of the turn before); prec: nodes that have to come first
// stdout: "cycles-before cycles-after evaluations" (a turn of the 4 warps, x 100), the order, the nodes that left the loop
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <random>
#include <thread>
#include <vector>
using std::vector;

enum { INT, INTF, CMP, BR, FADD, FCVT1, FCVT2, FMUL, FMAI, LD, LDF, ST };
const int DONE[] = {3, 3, 3, 3, 6, 7, 6, 8, 9, 0, 0, 0};
const bool FP[] = {0, 0, 0, 0, 1, 1, 1, 1, 1, 0, 0, 0}, IPORT[] = {1, 0, 0, 0, 0, 1, 1, 0, 1, 0, 0, 0}, FPORT[] = {0, 1, 0, 0, 1, 0, 0, 1, 0, 0, 0, 0};
const int W = 4, MAXN = 512;
struct Node { int c, m, b, off, file, cn; vector<int> ops, prec; };
vector<Node> node; int N, cap[2];
struct Order {
    vector<int> v; vector<char> out;                                 // out, by constant: before the loop
    bool gone(int x) const { return node[x].cn >= 0 && out[node[x].cn]; }
    bool operator<(const Order& b) const { return v < b.v; }
};

struct Prog { int n, c[MAXN], k[MAXN], back[MAXN], id[MAXN]; bool mem[MAXN]; };

// Instructions that wait while 8 of the warp's FP instructions can be in flight (8 multiplies, one a cycle): sbann.py lets an earlier one wait there, because a core with a
// count of 3 bits (before 2ac27e7) would let them go at once: how many
static int crowded(const Prog& p) {
    int bad = 0;
    for (int i = 8; i < p.n; i++) if (p.k[i] < 3) {
        int t = 0, mul = -9, end[12], a = 0, b = 0;                                      // end[a .. b - 1]: when those in flight are done
        for (int j = std::max(0, i - 10); j <= i; j++) {
            int c = p.c[j]; t++;
            if (FP[c] && c != FMUL && c != FMAI) t = std::max(t, mul + 4);
            if (c == FMUL || c == FMAI) mul = t;
            while (a < b && end[a] < t) a++;
            if (j == i) break;
            if (p.k[j] < 3) a = std::max(a, b - p.k[j]);
            if (FP[c]) end[b++] = t + DONE[c];
        }
        bad += b - a >= 8;
    }
    return bad;
}

static bool lay(const Order& o, Prog& p) {
    static thread_local int at[MAXN], last[MAXN]; int left[2] = {cap[0], cap[1]}, n = 0; static thread_local vector<int> l; l.clear();
    static thread_local vector<char> paid; paid.assign(o.out.size(), 0);
    for (int x : o.v) {
        last[x] = at[x] = -1;
        if (!o.gone(x)) { at[x] = n++; l.push_back(x); } else if (!paid[node[x].cn]) { paid[node[x].cn] = 1; left[node[x].file]--; }
    }
    p.n = n;
    for (int i = 0; i < n; i++) {
        const Node& q = node[l[i]];
        for (int a : q.ops) if (a < N) { if (at[a] >= i) return false; last[a] = i; }
        for (int a : q.prec) if (at[a] >= i) return false;
    }
    int live[2] = {0, 0}; static thread_local vector<int> ends[MAXN]; for (int i = 0; i < n; i++) ends[i].clear();
    for (int x = 0; x < N; x++) if (at[x] >= 0 && node[x].file >= 0 && last[x] >= 0) ends[last[x]].push_back(node[x].file);
    if (left[0] < 0 || left[1] < 0) return false;
    for (int i = 0; i < n; i++) {
        for (int f : ends[i]) live[f]--;
        int f = node[l[i]].file; if (f >= 0 && last[l[i]] >= 0 && ++live[f] > left[f]) return false;
    }
    int fp[4 * MAXN], nf = 0, lst[3] = {-1, -1, -1}; static thread_local vector<char> ld; ld.assign(N, 0);
    for (int turn = 0; turn < 2; turn++) for (int i = 0; i < n; i++) {
        int x = l[i]; const Node& q = node[x];
        p.c[i] = q.c; p.id[i] = x; p.k[i] = 3; p.back[i] = 0; p.mem[i] = false;
        for (int a0 : q.ops) {
            int a = a0 % N;
            if (node[a].c == LD || node[a].c == LDF) p.mem[i] |= ld[a];
            else if (FP[node[a].c]) { for (int f = 0; f < nf; f++) if (fp[f] == a) { p.k[i] = std::min(p.k[i], std::min(f, 2)); break; } }
            else for (int d = 0; d < 3; d++) if (lst[d] == a) p.back[i] |= 1 << d;
        }
        if (p.k[i] < 3) nf = std::min(nf, p.k[i]);
        if (p.mem[i]) std::fill(ld.begin(), ld.end(), 0);
        if (FP[q.c]) { nf = std::min(nf, 6); for (int f = nf; f > 0; f--) fp[f] = fp[f - 1]; fp[0] = x; nf++; }
        if (q.c == LD || q.c == LDF) ld[x] = 1;
        lst[2] = lst[1]; lst[1] = lst[0]; lst[0] = x;
    }
    return true;
}

struct Warp { int pc = 0, ib = -1, fpc = 0, last[3] = {-9, -9, -9}, dec[16] = {}, ld = 0, turn = 0; int slot = -1; bool far = false, nb = false, fetching = false, old = false, br = false, done = false; };
const int MAXE = 1024, SLOTS = 128;
int PAIR; bool STRICT;                                                            // PAIR: 1: a thread has two slots a turn (dmem_sd.sv PAIRS); STRICT: for a core that does not hold back a warp too far ahead (core_pipe_wide.sv SMH = 0)
struct Scene { int turns, start[W], mat[8][MAXE], vtx[16][MAXE]; bool draw[MAXE]; };       // mat, vtx: by base and entry; draw: the entry's record is written out
static Scene scene(std::mt19937& g, int turns, bool odd = false) {
    Scene s; s.turns = turns; auto pc = [&](int p) { return int(g() % 100) < p; };
    for (auto& m : s.mat) {                                                                  // (a host sorts every 128 vertices by their matrix)
        int pool[40]; for (int& x : pool) x = g() % 160;
        for (int e = 0; e < MAXE; e += 128) {
            for (int& x : pool) if (pc(30)) x = g() % 160;
            int own[128]; for (int k = 0; k < 128; k++) own[k] = k && pc(83) ? -1 : pool[g() % 40];
            vector<int> l; for (int x : own) if (x >= 0) l.push_back(x);
            std::sort(l.begin(), l.end()); size_t at = 0;
            for (int k = 0; k < 128; k++) { if (own[k] >= 0 && k) at++; m[e + k] = l[at]; }
        }
    }
    for (auto& v : s.vtx) for (int& x : v) x = g() % 512;
    for (bool& d : s.draw) d = pc(60);
    if (odd) {                                                                               // launches that push the warps apart: some always miss, some always hit; no record is drawn, all are, or some warps' are
        int miss = g() % 16, drawn = g() % 16; for (int e = 0; e < MAXE; e++) {
            int w = e / 4 % W; s.draw[e] = drawn >> w & 1;
            for (auto& m : s.mat) m[e] = miss >> w & 1 ? g() % 900 : 0;
        }
    }
    int far = odd ? g() % 4 * 150 : g() % 3 * 60; for (int& x : s.start) x = far ? g() % far : 0;                   // the warps leave the prologue together or apart
    return s;
}
struct MemOp { int w; bool ld, f; int A[4]; };

// dmem_sd.sv: the cache, the shared memory with its DMA, the vertex memory; sd_arb.sv, sdram_ctrl.sv
struct Dmem {
    enum { IDLE, LOOK, RD, FILL, WB, ACK };                          // ds, the DMA: 0 D_POLL, 1 D_W, 2 D_CHK, 3 D_OUT, 4 D_CLR, 5 D_IN, 6 D_W2, 7 D_CHK2
    int st = IDLE, cur = 0, cur2 = 0, A = 0, A2 = 0; bool opw = false, v2 = false, qv = false, evict = false; int tag[64] = {}; bool val[64] = {}, dirty[64] = {};
    int in_p = 0, in_d = 0, out_p = 0, n = 0, ds = 0; bool mark[SLOTS] = {}, two = false; int lead = 0;     // slots filled, given back; mark: a slot is finished; lead: most slots
                                                                     // between the oldest one and a load: at 128 the load waits for ever, and every other warp behind it
    bool rq[2] = {}, rwe[2]; int rad[2], rnb[2], own = -1, ready = 0, end = 0, idle = 0, tail = 0, bank = -1, ref = 700; bool taken = false;   // SDRAM requests of the cache and the DMA
    int inw = 0, inat = 0, innb = 0;                                 // slots still to come of the DMA's read, when the next one is there
    bool filled(int a, int p) const { int r = (((a >> 5) & 255) | 1) - (p & 255); return r & 128; }
    bool finished() const { return out_p >= n && ds < 3; }
};
static inline bool issm(int a) { return a >> 16 == 2; }
static inline bool isvm(int a) { return a >> 15 == 1; }

static double run(const Prog& p, const Scene& z, int* lead = nullptr) {      // cycles a turn of the 4 warps, for a whole launch; lead: Dmem::lead if it is more
    Warp w[W]; uint32_t pi = 0, pf = 0; int last = 0, mul = -9, iclast = W - 1, lkw = 0, lkpc = 0, done = 0; bool lk = false;
    int bat[4] = {-1, -1, -1, -1}, bof[4]; const int turns = z.turns;
    MemOp pipe[4]; int pat[4] = {-9, -9, -9, -9};                  // issued at t: in EXEC at t + 2
    MemOp P{}, Q{}; bool pv = false, qv = false; int qen = 0, cnt = 0; bool rv = false; MemOp R{};
    Dmem d; d.n = turns * 16 * (PAIR ? 2 : 1);
    int t = 0;
    for (; t < 4000 * turns; t++) {
        int iw = -1;
        for (int k = 0; k < W; k++) {
            int x = (last + k) % W; Warp& a = w[x];
            if (a.done || a.ib < 0 || a.old || a.br || t < z.start[x]) continue;
            int i = a.ib, c = p.c[i];
            if (p.k[i] < a.fpc && p.k[i] < 3) continue;
            if (p.mem[i] && a.ld) continue;
            if (p.back[i] && (((p.back[i] & 1) && t < a.last[0] + 4) || ((p.back[i] & 2) && t < a.last[1] + 4) || ((p.back[i] & 4) && t < a.last[2] + 4))) continue;
            if (FP[c] && c != FMUL && c != FMAI && t <= mul + 3) continue;
            if (IPORT[c] && pi >> DONE[c] & 1) continue;
            if (FPORT[c] && pf >> DONE[c] & 1) continue;
            if (c >= LD && (cnt >= 2 || a.far)) continue;
            iw = x; break;
        }
        // ---- the data memory in this cycle
        bool take = rv && (!R.ld || !((R.f ? pf : pi) & 1)), rok = !rv || take;
        const MemOp* s2 = pat[t & 3] == t - 2 ? &pipe[t & 3] : nullptr;
        const MemOp* pt = qv ? &Q : s2; int en = qv ? qen : s2 ? 15 : 0;
        bool sm = issm(d.A), vm = isvm(d.A);
        bool early = d.st == Dmem::LOOK && d.qv && !d.opw && (sm ? d.filled(d.A, d.in_d) : vm);
        bool sth = (d.st == Dmem::LOOK && (sm || vm) && d.opw) || d.st == Dmem::ACK;
        if (d.st == Dmem::LOOK && sm && !d.opw && !d.filled(d.A, d.in_p) && ((d.A >> 5) - d.out_p & 255) >= 128 && !d.mark[d.out_p & 127] && d.ds != 3 && d.ds != 4) { if (lead) *lead = SLOTS; return 1e6; }       // it waits for a record that waits for the memory
        bool ok2 = d.v2 && d.st == Dmem::LOOK && ((vm && isvm(d.A2)) || (sm && issm(d.A2) && ((d.A2 ^ d.A) & 64) && (d.opw || d.filled(d.A2, d.in_d))));
        int same = 0, ans = 1 << d.cur, ans2 = d.v2 ? 1 << d.cur2 : 0;
        if (pt && pt->ld) for (int c = 0; c < 4; c++) if (en >> c & 1 && pt->A[c] == d.A) same |= 1 << c;
        bool rdn = d.st == Dmem::RD || early;
        int rr = rdn ? same | ans | (ok2 ? ans2 : 0) : 0, wr = sth ? ans | (ok2 ? ans2 : 0) : 0;
        int pc1 = -1, pc2 = -1;
        for (int c = 0; c < 4; c++) if (en >> c & 1) {
            if (ans >> c & 1 || (d.st == Dmem::LOOK && ans2 >> c & 1) || ((d.st == Dmem::RD || (d.st == Dmem::LOOK && !d.opw)) && same >> c & 1)) continue;       // answered in this cycle (ans: the last one asked for, in S_IDLE too)
            if (pc1 < 0) pc1 = c; else if (pc2 < 0) { pc2 = c; break; }
        }
        if (!STRICT && pc1 < 0 && d.st == Dmem::IDLE && en >> d.cur & 1) pc1 = d.cur;
        bool lone = rdn && !(same & ~ans & ~ans2);
        bool fast = (sth || lone) && pc1 >= 0;
        int qans = qv ? (Q.ld ? (rok ? rr & qen : 0) : wr & qen) : 0;
        bool qend = qv && rok && !(qen & ~qans);
        // ---- instruction look-up
        bool any = false; int icw = iclast;
        for (int k = 1; k <= W && !any; k++) {
            int x = (iclast + k) % W; Warp& a = w[x]; if (a.fetching || a.done) continue;
            int c = a.ib >= 0 ? p.c[a.ib] : -1;
            if (a.ib >= 0 && (a.old || a.nb || a.br || c == BR)) continue;
            any = true; icw = x;
        }
        bool spec = !any && lk && !w[lkw].nb && lkpc < p.n + 8;            // (it reads on behind the loop until it misses)
        int icpc = any ? (w[icw].ib >= 0 || w[icw].br ? w[icw].pc + 1 : w[icw].pc) : lkpc + 1, icgw = any ? icw : lkw;
        bool deliver = false, pfd = false, taken = bat[t & 3] == t; int bw = bof[t & 3];
        if (lk) {
            Warp& a = w[lkw];
            deliver = lkpc < p.n && lkpc == (taken && bw == lkw ? 0 : iw == lkw || a.br ? a.pc + 1 : a.pc);
            pfd = a.ib >= 0 && iw != lkw && !a.br && !a.nb && !a.old && lkpc == a.pc + 1 && p.c[a.ib] != BR;
        }
        int dw = lk && deliver ? lkw : -1;
        // ---- the clock edge: a warp whose last slot is 65 or more ahead (in steps of 32) issues no memory op
        if (!STRICT) {
            for (Warp& a : w) { int k = (a.slot >> 5) - (d.out_p >> 5) & 7; a.far = a.slot >= 0 && (k == 3 || k == 4); }
            if (qv && Q.ld && issm(Q.A[0])) w[Q.w].slot = Q.A[0] >> 5 & 255;
        }
        // ---- the data memory
        {
            bool go = (d.st == Dmem::IDLE && pc1 >= 0) || fast;
            bool nqv = go && !(d.st == Dmem::LOOK && d.opw); int idx = d.A >> 4 & 63, tg = d.A >> 10;
            // the marks of finished records
            if (d.st == Dmem::LOOK && sm && d.opw) for (int a : {d.A, ok2 ? d.A2 : -1}) if (a >= 0 && (a & 31) == 25) d.mark[a >> 5 & 127] = true;
            int nst = d.st;
            // SDRAM done for the cache?
            bool cdone = d.own == 0 && d.taken && t == d.end;
            switch (d.st) {
                case Dmem::IDLE: break;
                case Dmem::LOOK:
                    if (early) nst = Dmem::IDLE;
                    else if (sm) { if (d.opw) nst = Dmem::IDLE; else if (d.filled(d.A, d.in_p) && !d.qv) nst = Dmem::RD; }
                    else if (!vm) {
                        bool nofill = d.opw && d.A >> 15 == 7 && !(d.val[idx] && d.dirty[idx]), hit = nofill || (d.val[idx] && d.tag[idx] == tg);
                        if (!hit) { d.evict = d.val[idx] && d.dirty[idx]; d.rq[0] = true; d.rwe[0] = d.evict; d.rad[0] = d.evict ? 5 : d.A >> 9; d.rnb[0] = 1; nst = d.evict ? Dmem::WB : Dmem::FILL; }
                        else if (d.opw) { d.val[idx] = d.dirty[idx] = true; d.tag[idx] = tg; nst = Dmem::ACK; } else nst = Dmem::RD;
                    } else nst = d.opw ? Dmem::IDLE : Dmem::RD;
                    break;
                case Dmem::RD: case Dmem::ACK: nst = Dmem::IDLE; break;
                case Dmem::FILL: if (cdone) { d.val[idx] = true; d.dirty[idx] = false; d.tag[idx] = tg; nst = Dmem::LOOK; } break;
                case Dmem::WB: if (cdone) { d.dirty[idx] = false; d.val[idx] = false; d.rq[0] = true; d.rwe[0] = false; d.rad[0] = d.A >> 9; nst = Dmem::FILL; } break;
            }
            if (go) {
                d.cur = pc1; d.opw = !pt->ld; d.A = pt->A[pc1]; d.v2 = pc2 >= 0; if (d.v2) { d.cur2 = pc2; d.A2 = pt->A[pc2]; } nst = Dmem::LOOK;
                if (issm(d.A)) d.lead = std::max(d.lead, (d.A >> 5) - d.out_p & 255);
            }
            d.st = nst; d.qv = nqv;
            // the DMA
            d.in_d = d.in_p;
            bool ddone = d.own == 1 && d.taken && t == d.end;
            if (d.inat && t == d.inat) { d.in_p++; d.inat = --d.inw ? d.inat + 8 : 0; }                // a slot is filled
            int o = d.out_p & 127;
            switch (d.ds) {
                case 0: d.ds = 1; break;                             // D_POLL
                case 1: d.ds = 2; break;                             // D_W
                case 2: {                                            // D_CHK
                    if (d.out_p != d.in_p && d.mark[o]) {
                        if (PAIR && z.draw[d.out_p / 2]) d.ds = 6; else { d.mark[o] = false; d.two = false; d.ds = 4; }
                    } else if (d.in_p - d.out_p < SLOTS && d.in_p < d.n) {
                        bool in4 = !(d.in_p & 3) && d.in_p - d.out_p < 124; d.innb = in4 ? 4 : 1;
                        d.rq[1] = true; d.rwe[1] = false; d.rad[1] = 64 + (d.in_p * 8 >> 8); d.rnb[1] = d.innb; d.ds = 5;
                    } else d.ds = 0;
                    break; }
                case 6: d.ds = 7; break;                             // D_W2
                case 7: d.two = !(d.out_p & 1) && d.mark[(d.out_p + 1) & 127] && d.in_p - d.out_p >= 2; d.rq[1] = true; d.rwe[1] = true; d.rad[1] = 130 + (d.out_p * 16 >> 8); d.rnb[1] = d.two ? 4 : 2; d.ds = 3; break;
                case 3: if (ddone) { d.mark[o] = false; d.ds = 4; } break;
                case 4: d.out_p++; if (d.two) { d.mark[d.out_p & 127] = false; d.two = false; } else d.ds = 0; break;
                case 5: if (ddone) d.ds = 0; break;
            }
            // arbiter and controller
            if (d.own >= 0 && d.taken && t == d.end) { d.own = -1; d.taken = false; }
            else if (d.own < 0) { for (int k = 0; k < 2; k++) if (d.rq[k]) { d.own = k; d.ready = t + 1; d.rq[k] = false; d.taken = false; break; } }
            else if (!d.taken && t >= d.ready) {
                int b = d.rad[d.own] & 3;
                if (d.ref <= 0) { if (t >= d.idle) { d.idle = t + 7; d.ref = 700; } }
                else if (t >= d.idle || (t >= d.tail && b != d.bank)) {
                    int nb = d.rnb[d.own]; d.taken = true; d.bank = b; if (d.own == 1 && !d.rwe[1]) { d.inat = t + 15; d.inw = nb; }
                    if (d.rwe[d.own]) { d.end = t + 3 + 8 * nb; d.tail = d.end; d.idle = t + 8 + 8 * nb; } else { d.end = t + 6 + 8 * nb; d.tail = t + 6 + 8 * nb; d.idle = t + 9 + 8 * nb; }
                }
            }
            d.ref--;
        }
        // ---- the LSUs
        if (take) { if (R.ld) w[R.w].ld--; rv = false; }
        if (qend) { R = Q; rv = true; cnt--; }
        if (!qv || qend) {
            const bool fromp = pv; bool nv = pv || s2;
            if (nv) { Q = fromp ? P : *s2; qen = 15; }
            qv = nv; if (fromp) { pv = false; if (s2) { P = *s2; pv = true; } }
        } else { qen &= ~qans; if (s2) { P = *s2; pv = true; } }
        // ---- the core
        pi >>= 1; pf >>= 1;
        for (int x = 0; x < W; x++) {
            Warp& a = w[x]; a.fpc -= a.dec[t & 15]; a.dec[t & 15] = 0;
            bool old = a.old; a.old = taken && bw == x && dw != x;
            if (old) { a.ib = -1; a.nb = false; }
            if (lk && lkw == x) a.fetching = false;
            if ((any || spec) && icgw == x) a.fetching = true;
            if (dw == x) a.ib = lkpc; else if (pfd && lkw == x) a.nb = true;
        }
        lk = any || spec; if (any) iclast = icw;
        if (lk) { lkw = icgw; lkpc = icpc; }
        if (taken) {
            Warp& a = w[bw]; a.pc = 0; a.br = false;
            if (++a.turn == turns) { a.done = true; done++; }
        }
        if (done == W && !cnt && !rv && d.finished()) break;
        if (iw >= 0) {
            Warp& a = w[iw]; int i = a.pc, c = p.c[i]; last = iw;
            if (a.nb) { a.ib = i + 1; a.nb = false; } else if (dw != iw) a.ib = -1;
            a.last[2] = a.last[1]; a.last[1] = a.last[0]; a.last[0] = t;
            if (FP[c]) { a.fpc++; a.dec[(t + DONE[c]) & 15]++; if (c == FMUL || c == FMAI) mul = t; }
            if (IPORT[c]) pi |= 1u << (DONE[c] - 1);
            if (FPORT[c]) pf |= 1u << (DONE[c] - 1);
            if (c >= LD) {
                const Node& q = node[p.id[i]]; MemOp& m = pipe[(t + 2) & 3]; pat[(t + 2) & 3] = t; m.w = iw; m.ld = c != ST; m.f = c == LDF;
                for (int l = 0; l < 4; l++) {
                    int e = 16 * a.turn + 4 * iw + l, A;
                    switch (q.m) {
                        case 1: A = 0x20000 | ((e << PAIR & 255) * 32 + q.off); break;
                        case 2: A = 0x8000 | ((8 * e + q.off) & 4095); break;
                        case 3: A = 0x8000 | (8 * z.vtx[q.b & 15][e] + q.off); break;
                        case 4: A = 1024 + 32 * z.mat[q.b & 7][e] + q.off; break;
                        case 5: A = 0x38000 + ((2 * e + q.off) & 1023); break;
                        default: A = 0x38000 + ((32 * e + q.off) & 32767);
                    }
                    m.A[l] = A;
                }
                cnt++; if (c != ST) a.ld++;
            }
            if (c == BR) { a.br = true; int zz = (t + 3) & 3; bat[zz] = t + 3; bof[zz] = iw; } else a.pc = i + 1;
        }
    }
    if (lead) *lead = std::max(*lead, d.lead);
    return t < 4000 * turns ? double(t) / turns * (1 + std::max(0, d.lead - 96) * .005) : 1e6;
}

static double cost(const Order& o, const vector<Scene>& ls) {
    static thread_local Prog p; if (!lay(o, p)) return 1e18;
    double c = 0; int bad = crowded(p); for (auto& l : ls) c += run(p, l);
    return c / ls.size() * (1 + bad);
}

// The search runs short launches; in the longest ones (1024 slots) the warps drift further apart, seldom and then far: how near to the 128 slots any of these gets
const int NEAR = 88;
static int lead(const Order& o, vector<const Scene*>& ls, size_t n) {                       // of the first n of ls; one that gets too near comes to the front, to be the first next time
    static thread_local Prog p; int l = 0; if (!lay(o, p)) return SLOTS;
    for (size_t i = 0; i < n; i++) { run(p, *ls[i], &l); if (l > NEAR) { std::rotate(ls.begin(), ls.begin() + i, ls.begin() + i + 1); break; } }
    return l;
}

int main() {
    double budget; int seed;
    int strict; if (scanf("%lf %d %d %d %d %d", &budget, &seed, &strict, &N, &cap[0], &cap[1]) != 6 || N > MAXN) return 1;
    STRICT = strict;
    node.resize(N); Order o; o.v.resize(N); int nc = 0;
    for (int i = 0; i < N; i++) {
        Node& q = node[i]; int n; o.v[i] = i;
        if (scanf("%d %d %d %d %d %d", &q.c, &q.m, &q.b, &q.off, &q.file, &q.cn) != 6) return 1;
        nc = std::max(nc, q.cn + 1);
        for (auto* l : {&q.ops, &q.prec}) { if (scanf("%d", &n) != 1) return 1; l->resize(n); for (int& x : *l) if (scanf("%d", &x) != 1) return 1; }
    }
    o.out.assign(nc, 0);
    std::mt19937 g(seed); vector<Scene> train, test;
    for (auto& q : node) if (q.m == 1 && q.off >= 32) PAIR = 1;
    for (int i = 0; i < 2; i++) train.push_back(scene(g, PAIR ? 8 : 16));
    for (int i = 0; i < 6; i++) test.push_back(scene(g, PAIR ? 32 : 64));
    vector<Scene> more = test; for (int i = 0; i < 114; i++) more.push_back(scene(g, PAIR ? 32 : 64, i & 1));
    vector<const Scene*> every; for (auto& z : more) every.push_back(&z);
    auto judge = [&](const Order& x, vector<const Scene*>& every) { double c = cost(x, test); return c > 1e17 || !STRICT ? c : lead(x, every, every.size()) > NEAR ? 1e9 + c : c; };       // (over 1e9: could stop the GPU)
    double before = cost(o, test); if (before > 1e17) { fprintf(stderr, "order_loop: the program is not in a valid order or needs too many registers\n"); return 1; }
    auto u = [](std::mt19937& r) { return r() / 4294967296.; }; vector<std::pair<double, Order>> found{{budget > 0 ? judge(o, every) : before, o}};
    int end = N; while (end && node[end - 1].c == BR) end--;
    const int PARTS = 4, TRIES = 8; double evals[PARTS] = {}, all = 0; vector<std::pair<double, Order>> part[PARTS]; vector<const Scene*> tough[PARTS];         // searches of their own, side by side (always 4: the same answer on any computer)
    for (int again = 0; again < TRIES && budget > 0 && (!again || std::min_element(found.begin(), found.end())->first >= 1e9); again++) {
        auto search = [&](int r) {
            std::mt19937 g(seed * 1000 + again * 100 + r); Order cur = o, best = o; double& n = evals[r] = 0; double c = cost(cur, train), bc = 1e18, T0 = c * .01, T1 = c * .0004, f; auto hard = every; bool safe = false; int stuck = 0;
            while ((f = n * PARTS / budget) < 1) {
                double T = T0 * std::pow(T1 / T0, f);
                for (int k = 0; k < 20; k++) {
                    Order x = cur; int kind = g() % 100, i = g() % end, len = kind < 75 ? 1 : 1 + g() % 6, j = i + (kind < 30 ? (g() % 2 ? 1 : -1) : kind < 60 ? int(g() % 25) - 12 : int(g() % 81) - 40);
                    if (nc && kind >= 92) x.out[g() % nc] ^= 1;
                    else if (i + len > end || j < 0 || j + len > end || j == i) continue;                // `len` instructions together to another place
                    else if (i < j) std::rotate(x.v.begin() + i, x.v.begin() + i + len, x.v.begin() + j + len); else std::rotate(x.v.begin() + j, x.v.begin() + i, x.v.begin() + i + len);
                    double d = cost(x, train); n += d < 1e17 ? 1 : .02;
                    if (d <= c || (d < 1e17 && u(g) < std::exp((c - d) / T))) {
                        if (f > .4) {                                                                        // from here on it stays among the orders that pass the hardest launches so far
                            bool ok = !STRICT || lead(x, hard, d < bc ? 24 : 2) <= NEAR;
                            if (safe && !ok && ++stuck < 40) continue;
                            safe = ok; stuck = 0; if (ok && d < bc) { bc = d; best = x; }
                        }
                        std::swap(cur, x); c = d;
                    }
                }
            }
            part[r] = {{judge(best, hard), best}, {judge(cur, hard), cur}}; tough[r] = hard;
        };
        vector<std::thread> th; for (int r = 0; r < PARTS; r++) th.emplace_back(search, r);
        for (auto& t : th) t.join();
        for (auto& p : part) found.insert(found.end(), p.begin(), p.end());
        for (double x : evals) all += x;
        for (int k = 3; k >= 0; k--) for (auto& t : tough) {                                     // the next try begins with the launches that were too much for this one
            auto i = std::find(every.begin(), every.end(), t[k]); std::rotate(every.begin(), i, i + 1);
        }
    }
    auto& w = *std::min_element(found.begin(), found.end());
    if (budget > 0 && w.first >= 1e9) { fprintf(stderr, "order_loop: no order found that keeps the warps within %d slots of the shared memory (more could stop the GPU: dmem_sd.sv, 128)\n", NEAR); return 2; }
    printf("%.0f %.0f %.0f\n", 100 * before, 100 * (budget > 0 ? w.first : before), all); for (int x : w.second.v) printf("%d ", x); printf("\n");
    for (int x : w.second.v) if (w.second.gone(x)) printf("%d ", x); printf("\n");
}
