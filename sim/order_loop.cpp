// The order of a kernel's loop, by simulated annealing on a model of the core (core_pipe_wide.sv, SB = 2, 4 warps in the same loop): round robin issue, the wait
// fields as sbann.py sets them (a load's result waits for all of the warp's loads), write port reservations, the gap after multiplies, the LSUs' queue (two ops not
// finished at most), the branch, the instruction buffers and the one look-up a cycle that fills them. The pixel shaders' counterpart: tools/shc/order.cpp.
// Not in it: the slot DMA (records are always there), instruction cache misses, the SDRAM's other users.
// stdin:  "evaluations seed nodes int-registers fp-registers", then a node a line: "class time group miss% misscycles file const nops ops.. nprec prec..", in a valid order.
//         time: a memory op's cycles x 100, on average; group: loads of one cache line (-1: always hits); file: of its result, 0 int, 1 FP, -1: none that needs a register of its own
//         const: a constant's number (-1: something else): it may leave the loop for a register of its own, shared by the nodes with this number
//         ops: nodes whose result it reads (x + nodes: the one of the turn before); prec: nodes that have to come first
// stdout: "cycles-before cycles-after evaluations" (a turn of the 4 warps, x 100), the order, the nodes that left the loop
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <random>
#include <vector>
using std::vector;

enum { INT, INTF, CMP, BR, FADD, FCVT1, FCVT2, FMUL, FMAI, LD, LDF, ST };
const int DONE[] = {3, 3, 3, 3, 6, 7, 6, 8, 9, 0, 0, 0};
const bool FP[] = {0, 0, 0, 0, 1, 1, 1, 1, 1, 0, 0, 0}, IPORT[] = {1, 0, 0, 0, 0, 1, 1, 0, 1, 0, 0, 0}, FPORT[] = {0, 1, 0, 0, 1, 0, 0, 1, 0, 0, 0, 0};
const int W = 4, MAXN = 512;
struct Node { int c, s, g, missp, misst, file, cn; vector<int> ops, prec; };
vector<Node> node; int N, cap[2];
struct Order {
    vector<int> v; vector<char> out;                                 // out, by constant: before the loop
    bool gone(int x) const { return node[x].cn >= 0 && out[node[x].cn]; }
    bool operator<(const Order& b) const { return v < b.v; }
};

struct Prog { int n, c[MAXN], k[MAXN], back[MAXN], s[MAXN], id[MAXN]; bool mem[MAXN]; };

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
        p.c[i] = q.c; p.s[i] = q.s; p.id[i] = x; p.k[i] = 3; p.back[i] = 0; p.mem[i] = false;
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

struct Warp { int pc = 0, ib = -1, fpc = 0, last[3] = {-9, -9, -9}, dec[16] = {}, ld = 0; uint64_t seen = 0; bool nb = false, fetching = false, old = false, br = false; };
struct Mem { int w, s, i; };

static double run(const Prog& p, const vector<uint8_t>& u, int from, int to) {          // cycles a turn of the 4 warps, from turn `from` to `to` (of all warps together)
    Warp w[W]; uint32_t pi = 0, pf = 0; int last = W - 1, mul = -9, iclast = W - 1, lkw = 0, lkpc = 0, turns = 0, t0 = 0; bool lk = false; unsigned nu = 0;
    int bat[4] = {-1, -1, -1, -1}, bof[4];
    Mem fifo[8]; int fr = 0, fn = 0, qend = -1, cnt = 0; int arr[8]; bool rv = false; Mem r{}; int rat = 0;      // the LSUs: ops waiting or at work, one finished
    for (int t = 0; t < 400000; t++) {
        int iw = -1;
        for (int k = 1; k <= W; k++) {
            int x = (last + k) % W; Warp& a = w[x];
            if (a.ib < 0 || a.old || a.br) continue;
            int i = a.ib, c = p.c[i];
            if (p.k[i] < a.fpc && p.k[i] < 3) continue;
            if (p.mem[i] && a.ld) continue;
            if (p.back[i] && (((p.back[i] & 1) && t < a.last[0] + 4) || ((p.back[i] & 2) && t < a.last[1] + 4) || ((p.back[i] & 4) && t < a.last[2] + 4))) continue;
            if (FP[c] && c != FMUL && c != FMAI && t <= mul + 3) continue;
            if (IPORT[c] && pi >> DONE[c] & 1) continue;
            if (FPORT[c] && pf >> DONE[c] & 1) continue;
            if (c >= LD && cnt >= 2) continue;
            iw = x; break;
        }
        // the LSUs: a finished op's result goes when its port is free
        bool take = rv && t >= rat && (r.i == ST || !((r.i == LD ? pi : pf) & 1));
        bool end = false;
        if (fn && qend < 0 && arr[fr] <= t) {
            const Mem& m = fifo[fr]; qend = t + m.s;
        }
        if (fn && qend >= 0 && t >= qend && (!rv || take)) end = true;
        bool any = false; int icw = iclast;
        for (int k = 1; k <= W && !any; k++) {
            int x = (iclast + k) % W; Warp& a = w[x]; if (a.fetching) continue;
            int c = a.ib >= 0 ? p.c[a.ib] : -1;
            if (a.ib >= 0 && (a.old || a.nb || a.br || c == BR)) continue;
            any = true; icw = x;
        }
        bool spec = !any && lk && !w[lkw].nb;
        int icpc = any ? (w[icw].ib >= 0 || w[icw].br ? w[icw].pc + 1 : w[icw].pc) : lkpc + 1, icgw = any ? icw : lkw;
        bool deliver = false, pfd = false, taken = bat[t & 3] == t; int bw = bof[t & 3];
        if (lk) {
            Warp& a = w[lkw];
            deliver = lkpc < p.n && lkpc == (taken && bw == lkw ? 0 : iw == lkw || a.br ? a.pc + 1 : a.pc);
            pfd = a.ib >= 0 && iw != lkw && !a.br && !a.nb && !a.old && lkpc == a.pc + 1 && p.c[a.ib] != BR;
        }
        int dw = lk && deliver ? lkw : -1;
        // ---- the clock edge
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
        if (take) { if (r.i != ST) w[r.w].ld--; rv = false; }
        if (end) { r = fifo[fr]; rv = true; rat = t + 1; fr = (fr + 1) & 7; fn--; cnt--; qend = -1; }
        if (taken) {
            Warp& a = w[bw]; a.pc = 0; a.br = false; a.seen = 0; turns++;
            if (turns == from) t0 = t;
            if (turns == to) return 4.0 * (t - t0) / (to - from);
        }
        if (iw >= 0) {
            Warp& a = w[iw]; int i = a.pc, c = p.c[i]; last = iw;
            if (a.nb) { a.ib = i + 1; a.nb = false; } else if (dw != iw) a.ib = -1;
            a.last[2] = a.last[1]; a.last[1] = a.last[0]; a.last[0] = t;
            if (FP[c]) { a.fpc++; a.dec[(t + DONE[c]) & 15]++; if (c == FMUL || c == FMAI) mul = t; }
            if (IPORT[c]) pi |= 1u << (DONE[c] - 1);
            if (FPORT[c]) pf |= 1u << (DONE[c] - 1);
            if (c >= LD) {
                const Node& q = node[p.id[i]]; int s = p.s[i] / 100 + (u[nu++ % u.size()] < p.s[i] % 100);
                if (q.missp && !(q.g >= 0 && a.seen >> q.g & 1)) { if (u[nu++ % u.size()] < q.missp) s += q.misst; if (q.g >= 0) a.seen |= 1ull << q.g; }
                int e = (fr + fn) & 7; fifo[e] = {iw, s, c}; arr[e] = t + 2; fn++; cnt++; if (c != ST) a.ld++;
            }
            if (c == BR) { a.br = true; int z = (t + 3) & 3; bat[z] = t + 3; bof[z] = iw; } else a.pc = i + 1;
        }
    }
    return 1e9;
}

struct Load { vector<uint8_t> u; int from, to; };
static double cost(const Order& o, const vector<Load>& ls) {
    static thread_local Prog p; if (!lay(o, p)) return 1e18;
    double c = 0; for (auto& l : ls) c += run(p, l.u, l.from, l.to);
    return c / ls.size();
}

int main() {
    double budget; int seed;
    if (scanf("%lf %d %d %d %d", &budget, &seed, &N, &cap[0], &cap[1]) != 5 || N > MAXN) return 1;
    node.resize(N); Order o; o.v.resize(N); int nc = 0;
    for (int i = 0; i < N; i++) {
        Node& q = node[i]; int n; o.v[i] = i;
        if (scanf("%d %d %d %d %d %d %d", &q.c, &q.s, &q.g, &q.missp, &q.misst, &q.file, &q.cn) != 7) return 1;
        nc = std::max(nc, q.cn + 1);
        for (auto* l : {&q.ops, &q.prec}) { if (scanf("%d", &n) != 1) return 1; l->resize(n); for (int& x : *l) if (scanf("%d", &x) != 1) return 1; }
    }
    o.out.assign(nc, 0);
    std::mt19937 g(seed); vector<Load> train, test;
    auto load = [&](int from, int to) { Load l; l.from = from; l.to = to; for (int i = 0; i < 997; i++) l.u.push_back(g() % 100); return l; };
    for (int i = 0; i < 2; i++) train.push_back(load(8, 32));
    for (int i = 0; i < 4; i++) test.push_back(load(8, 408));
    double before = cost(o, test); if (before > 1e17) { fprintf(stderr, "order_loop: the program is not in a valid order or needs too many registers\n"); return 1; }
    std::uniform_real_distribution<double> u(0, 1); vector<std::pair<double, Order>> found{{before, o}};
    double evals = 0; const int ROUNDS = 3; int end = N; while (end && node[end - 1].c == BR) end--;
    for (int r = 0; r < ROUNDS && budget > 0; r++) {
        Order cur = std::min_element(found.begin(), found.end())->second, best = cur; double c = cost(cur, train), bc = c, T0 = c * .01, T1 = c * .0004, f;
        while ((f = evals * ROUNDS / budget - r) < 1) {
            double T = T0 * std::pow(T1 / T0, f);
            for (int k = 0; k < 20; k++) {
                Order x = cur; int kind = g() % 100, i = g() % end, len = kind < 75 ? 1 : 1 + g() % 6, j = i + (kind < 30 ? (g() % 2 ? 1 : -1) : kind < 60 ? int(g() % 25) - 12 : int(g() % 81) - 40);
                if (nc && kind >= 92) x.out[g() % nc] ^= 1;
                else if (i + len > end || j < 0 || j + len > end || j == i) continue;                // `len` instructions together to another place
                else if (i < j) std::rotate(x.v.begin() + i, x.v.begin() + i + len, x.v.begin() + j + len); else std::rotate(x.v.begin() + j, x.v.begin() + i, x.v.begin() + i + len);
                double d = cost(x, train); evals += d < 1e17 ? 1 : .02;
                if (d <= c || (d < 1e17 && u(g) < std::exp((c - d) / T))) { std::swap(cur, x); c = d; if (c < bc) { bc = c; best = cur; } }
            }
        }
        found.push_back({cost(best, test), best}); found.push_back({cost(cur, test), cur});
    }
    auto& w = *std::min_element(found.begin(), found.end());
    printf("%.0f %.0f %.0f\n", 100 * before, 100 * w.first, evals); for (int x : w.second.v) printf("%d ", x); printf("\n");
    for (int x : w.second.v) if (w.second.gone(x)) printf("%d ", x); printf("\n");
}
