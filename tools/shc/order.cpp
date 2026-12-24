// The order of a pixel shader's instructions, by simulated annealing on a model of the core (core_pipe_wide.sv, SB = 2, a warp's quads one after another as raster.sv
// launches them). The model follows the circuit cycle by cycle: round robin issue, the wait fields as sim/sbann.py sets them, write port reservations, the gap after
// multiplies, the texture unit's one request, branches, the instruction buffers and the one look-up a cycle that fills them, the launcher's register writes.
// Not in it: where quads come from (there is always one waiting), texture misses other than at random.
// stdin:  "budget (x 1000 runs of the model) seed miss% misscycles leaves blocks nodes", a block a line: "parent taken? leaf-or--1 weight", a node a line: "class other-class block n operands..":
//         other-class: an instruction of that class does the same (-1: none). Classes below. A node is an instruction, named by its number; an operand is the node
//         that makes it. Nodes are in a valid order.
// stdout: "cycles-before cycles-after a 1000 quads", then a line a block: its nodes; the nodes that take their other class
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <random>
#include <thread>
#include <vector>
using std::vector;

enum { INT, INTF, CMP, BR, FADD, FCVT1, FCVT2, FMUL, FMAI, TEX, EMIT };          // INTF: CONST.F, LDC.F; FCVT1: to an integer; FCVT2: the upper half
const int DONE[] = {3, 3, 3, 3, 6, 7, 6, 8, 9, 0, 0};                             // issue to write
const bool FP[] = {0, 0, 0, 0, 1, 1, 1, 1, 1, 0, 0}, IPORT[] = {1, 0, 0, 0, 0, 1, 1, 0, 1, 0, 0}, FPORT[] = {0, 1, 0, 0, 1, 0, 0, 1, 0, 0, 0};
const int W = 4, MAXN = 256;

struct Node { int c, c2, b, n, s[4]; };
struct Block { int parent, taken, leaf; double weight; };
vector<Node> node;
vector<Block> blk;
int leaves;
double missP; int missT;
struct Order {                                          // per block: nodes; per node: which class
    vector<vector<int>> b; vector<char> alt;
    vector<int>& operator[](int k) { return b[k]; }
    const vector<int>& operator[](int k) const { return b[k]; }
    int c(int x) const { return alt[x] ? node[x].c2 : node[x].c; }
};

struct Prog {                                           // as the core sees it, addresses block after block
    int n, bad, c[MAXN], k[MAXN], id[MAXN], tgt[MAXN], back[MAXN];         // k: FP instructions in flight at most (3: any); bad: crowded(); back: bit d: needs the integer result of the instruction d + 1 before
    bool tex[MAXN];                                     // waits for the texel
    uint32_t goes[MAXN];                                // a branch: the leaves it is taken for
};

struct State { int fp[4 * MAXN]; int nf; int tex; int last[3]; int n = 0, hc[11], hk[11]; };         // hc, hk: class and k of the 11 instructions up to this one

// With 8 of a warp's FP instructions in flight (8 multiplies, one a cycle) a core that counts them in 3 bits (before 2ac27e7) has 0, and an instruction that waits for one
// of them goes at once and reads the old value. Could that happen at the last instruction of s? (sim/order_loop.cpp has the same for kernels)
static bool crowded(const State& s) {
    if (s.hk[s.n - 1] == 3) return false;
    int t = 0, mul = -9, end[11], a = 0, b = 0;                                          // end[a .. b - 1]: when those in flight are done
    for (int j = 0; j < s.n; j++) {
        int c = s.hc[j]; t++;
        if (FP[c] && c != FMUL && c != FMAI) t = std::max(t, mul + 4);
        if (c == FMUL || c == FMAI) mul = t;
        while (a < b && end[a] < t) a++;
        if (j == s.n - 1) break;
        if (s.hk[j] < 3) a = std::max(a, b - s.hk[j]);
        if (FP[c]) end[b++] = t + DONE[c];
    }
    return b - a >= 8;
}

// lays the blocks out (a block, then what it falls into, then where it jumps) and sets the wait fields; false: not in a valid order
static bool lay(const Order& o, Prog& p) {
    p.n = p.bad = 0;
    static thread_local vector<char> have; have.assign(node.size(), 0);
    struct R {
        const Order& o; Prog& p; bool ok = true;
        uint32_t under(int b) {
            if (blk[b].leaf >= 0) return 1u << blk[b].leaf;
            uint32_t m = 0;
            for (size_t k = 0; k < blk.size(); k++) if (blk[k].parent == b) m |= under(k);
            return m;
        }
        void go(int b, State s) {
            int br = -1;
            for (int x : o[b]) {
                const Node& q = node[x]; int i = p.n++;
                p.c[i] = o.c(x); p.id[i] = x; p.k[i] = 3; p.back[i] = 0; p.tex[i] = false;
                for (int j = 0; j < q.n; j++) {
                    int a = q.s[j];
                    if (!have[a]) { ok = false; return; }
                    if (node[a].c == TEX) p.tex[i] |= s.tex == a;
                    else if (FP[node[a].c]) { for (int f = 0; f < s.nf; f++) if (s.fp[f] == a) { p.k[i] = std::min(p.k[i], std::min(f, 2)); break; } }
                    else for (int d = 0; d < 3; d++) if (s.last[d] == a) p.back[i] |= 1 << d;
                }
                if (p.k[i] < 3) s.nf = std::min(s.nf, p.k[i]);
                if (s.n == 11) { memmove(s.hc, s.hc + 1, 10 * sizeof(int)); memmove(s.hk, s.hk + 1, 10 * sizeof(int)); s.n--; }
                s.hc[s.n] = p.c[i]; s.hk[s.n++] = p.k[i]; p.bad += crowded(s);
                if (p.tex[i]) s.tex = -1;
                if (FP[q.c]) { memmove(s.fp + 1, s.fp, sizeof(int) * s.nf); s.fp[0] = x; s.nf++; }
                if (q.c == TEX) s.tex = x;
                s.last[2] = s.last[1]; s.last[1] = s.last[0]; s.last[0] = x;
                have[x] = 1;
                if (q.c == BR) br = i;
            }
            for (int t = 0; t < 2 && ok; t++)
                for (size_t k = 0; k < blk.size(); k++) if (blk[k].parent == b && blk[k].taken == t) {
                    if (t) { p.tgt[br] = p.n; p.goes[br] = under(k); }
                    go(k, s);
                }
            for (int x : o[b]) have[x] = 0;
        }
    } r{o, p};
    State s; s.nf = 0; s.tex = -1; s.last[0] = s.last[1] = s.last[2] = -1;
    r.go(0, s);
    return r.ok;
}

struct Warp {
    int pc = 0, ib = -1, fpc = 0, last[3] = {-9, -9, -9}, dec[16] = {}, quad = 0;
    bool nb = false, fetching = false, old = false, br = false, tex = false, done = true;
    bool rrun = false, start = false, reset = true;     // the raster unit's side
};

// cycles for quads q[0 .. n - 1] (their leaves), less the last few: a warp alone can lose its instruction look-up for a while
static int run(const Prog& p, const uint8_t* q, const uint8_t* miss, int n, long limit = 1L << 40) {
    Warp w[W]; uint32_t pi = 0, pf = 0;                 // write ports: bit j: taken j cycles from now
    int last = W - 1, mul = -9, texat = -9, given = 0, ended = 0, lkw = 0, lkpc = 0, iclast = W - 1, plk = 0, plw = 0; bool lk = false, plb = false;
    int credit = 1, tw = -1, tready = 0;                // the texture unit: whose request, when its answer can be there
    int bat[4] = {-1, -1, -1, -1}, bof[4], bpc[4];      // the branches in the pipe, by the cycle of their write-back (mod 4): whose, where
    for (int t = 0;; t++) {
        if (t > limit) return 1 << 30;
        // issue
        int iw = -1;
        for (int k = 1; k <= W; k++) {
            int x = (last + k) % W; Warp& a = w[x];
            if (!a.start || a.done || a.ib < 0 || a.old || a.br) continue;
            int i = a.ib, c = p.c[i];
            if (p.k[i] < a.fpc && p.k[i] < 3) continue;
            if (p.tex[i] && a.tex) continue;
            if (p.back[i] && (((p.back[i] & 1) && t < a.last[0] + 4) || ((p.back[i] & 2) && t < a.last[1] + 4) || ((p.back[i] & 4) && t < a.last[2] + 4))) continue;
            if (FP[c] && c != FMUL && c != FMAI && t <= mul + 3) continue;
            if (IPORT[c] && pi >> DONE[c] & 1) continue;
            if (FPORT[c] && pf >> DONE[c] & 1) continue;
            if (c == TEX && (a.tex || t == texat + 1 || !credit)) continue;
            if (c == EMIT && (a.fpc || a.tex || t < a.last[0] + 4)) continue;
            iw = x; break;
        }
        // the texture unit's answer, the launcher's register writes
        bool txgo = tw >= 0 && t >= tready && !(pi & 1);
        bool plok = !(pi & 1) && !txgo && !(plk < 2 && (pf & 1)), plend = plb && plk == 2 && plok;
        int fw = -1;
        for (int x = W - 1; x >= 0; x--) if ((!w[x].rrun || (w[x].start && w[x].done)) && !(plb && plw == x)) fw = x;
        bool accept = given < n && fw >= 0 && (!plb || plend);
        // instruction look-up
        bool any = false; int icw = iclast;
        for (int k = 1; k <= W && !any; k++) {
            int x = (iclast + k) % W; Warp& a = w[x];
            if (a.reset || a.done || a.fetching) continue;
            int c = a.ib >= 0 ? p.c[a.ib] : -1;
            if (a.ib >= 0 && (a.old || a.nb || a.br || c == BR || c == EMIT)) continue;
            any = true; icw = x;
        }
        bool spec = !any && lk && w[lkw].start && !w[lkw].done && !w[lkw].nb;
        int icpc = any ? (w[icw].ib >= 0 || w[icw].br ? w[icw].pc + 1 : w[icw].pc) : (lkpc + 1) & 1023, icgw = any ? icw : lkw;
        bool deliver = false, pfd = false, brk = bat[t & 3] == t; int bw = bof[t & 3], bp = bpc[t & 3]; bool taken = brk && (p.goes[bp] >> q[w[bw].quad] & 1);
        if (lk) {
            Warp& a = w[lkw];
            deliver = lkpc == (taken && bw == lkw ? p.tgt[bp] : iw == lkw || a.br ? a.pc + 1 : a.pc);
            pfd = a.ib >= 0 && iw != lkw && !a.br && !a.nb && !a.old && lkpc == a.pc + 1 && p.c[a.ib] != BR && p.c[a.ib] != EMIT;
        }
        int dw = lk && deliver ? lkw : -1;
#ifdef TRACE
        // the format of XPX=-DITRACE (syn/host/tb_host.v), for tools/itrace.py
        int st[W];
        for (int x = 0; x < W; x++) {
            Warp& a = w[x]; int i = a.ib, c = i >= 0 ? p.c[i] : -1;
            st[x] = !a.start || a.done ? 0 : x == iw ? 1 : i < 0 || a.old ? 2 : a.br ? 6 : p.k[i] < a.fpc && p.k[i] < 3 ? 4 :
                (p.tex[i] && a.tex) || ((p.back[i] & 1) && t < a.last[0] + 4) || ((p.back[i] & 2) && t < a.last[1] + 4) || ((p.back[i] & 4) && t < a.last[2] + 4) ? 5 :
                (IPORT[c] && pi >> DONE[c] & 1) || (FPORT[c] && pf >> DONE[c] & 1) || (c == TEX && (a.tex || t == texat + 1 || !credit)) || (c == EMIT && (a.fpc || a.tex || t < a.last[0] + 4)) ? 6 :
                iw >= 0 ? 7 : 9;
        }
        fprintf(TRACE, "%d %x%x%x%x %d %d %d %d %d %d 0\n", t, st[3], st[2], st[1], st[0], iw >= 0, std::max(iw, 0), iw >= 0 ? w[iw].pc : 0, given < n, plb, 0);
#endif
        // ---- the clock edge
        pi >>= 1; pf >>= 1;
        for (int x = 0; x < W; x++) {
            Warp& a = w[x];
            a.fpc -= a.dec[t & 15]; a.dec[t & 15] = 0;
            bool old = a.old; a.old = taken && bw == x && dw != x;
            if (old) { a.ib = -1; a.nb = false; }
            if (lk && lkw == x) a.fetching = false;
            if ((any || spec) && icgw == x) a.fetching = true;
            if (dw == x) a.ib = lkpc;
            else if (pfd && lk && lkw == x) a.nb = true;
        }
        lk = any || spec; if (any) iclast = icw;
        if (lk) { lkw = icgw; lkpc = icpc; }
        if (txgo) { w[tw].tex = false; credit = 1; tw = -1; }
        if (brk) { Warp& a = w[bw]; a.pc = taken ? p.tgt[bp] : a.pc + 1; a.br = false; }
        if (iw >= 0) {
            Warp& a = w[iw]; int i = a.pc, c = p.c[i]; last = iw;
            if (a.nb) { a.ib = i + 1; a.nb = false; } else if (dw != iw) a.ib = -1;
            a.last[2] = a.last[1]; a.last[1] = a.last[0]; a.last[0] = t;
            if (FP[c]) { a.fpc++; a.dec[(t + DONE[c]) & 15]++; if (c == FMUL || c == FMAI) mul = t; }
            if (IPORT[c]) pi |= 1u << (DONE[c] - 1);
            if (FPORT[c]) pf |= 1u << (DONE[c] - 1);
            if (c == TEX) { a.tex = true; credit = 0; texat = t; tw = iw; tready = t + 4 + (miss[a.quad] ? missT : 0); }
            if (c == EMIT) { a.done = true; if (++ended == n - W) return t; }
            else if (c == BR) { a.br = true; int z = t + 3 & 3; bat[z] = t + 3; bof[z] = iw; bpc[z] = i; }
            else a.pc = i + 1;
        }
        if (plb && plok) plk++;
        for (int x = 0; x < W; x++) if (w[x].reset && !w[x].rrun) w[x].reset = false;
        if (plend) { plb = false; Warp& a = w[plw]; a.rrun = a.start = true; a.reset = false; }
        if (accept) { plb = true; plk = 0; plw = fw; w[fw].quad = given++; }
        for (int x = 0; x < W; x++) {
            Warp& a = w[x];
            if (a.rrun && a.start && a.done && !(iw == x)) { a.rrun = a.start = false; a.reset = true; a.done = false; a.pc = 0; a.ib = -1; a.nb = a.fetching = a.old = a.br = false; }
            else if (!a.rrun && a.done && !(iw == x)) a.done = false;           // (the first quads)
        }
    }
}

struct Load { vector<uint8_t> leaf, miss; };             // the quads of a test
static Load load(int n, std::mt19937& g) {               // leaves come in runs, as triangles do
    vector<double> wt(leaves, 0); for (auto& b : blk) if (b.leaf >= 0) wt[b.leaf] = b.weight;
    auto u = [](std::mt19937& r) { return r() / 4294967296.; }; double all = 0; for (double x : wt) all += x;
    auto pick = [&](std::mt19937& r) { double x = u(r) * all; int k = 0; while (k < leaves - 1 && x >= wt[k]) x -= wt[k++]; return k; };
    Load l; int cur = pick(g);
    for (int i = 0; i < n; i++) { if (u(g) < .1) cur = pick(g); l.leaf.push_back(cur); l.miss.push_back(u(g) < missP); }
    return l;
}
static double cost(const Order& o, const vector<Load>& ls) {
    static thread_local Prog p;
    if (!lay(o, p)) return 1e18;
    double c = 0, n = 0;
    for (auto& l : ls) { c += run(p, l.leaf.data(), l.miss.data(), l.leaf.size(), 400L * l.leaf.size()); n += l.leaf.size(); }
    return 1000 * c / n * (1 + p.bad);
}

static bool fixed_(int c) { return c == CMP || c == BR || c == EMIT; }
static bool uses(const Order& o, int b, int x) {         // does anything in b or below need x
    for (int y : o[b]) for (int j = 0; j < node[y].n; j++) if (node[y].s[j] == x) return true;
    for (size_t k = 0; k < blk.size(); k++) if (blk[k].parent == b && uses(o, k, x)) return true;
    return false;
}
static void drop(Order& o, int b, int x) {               // x out of everything below b
    for (size_t k = 0; k < blk.size(); k++) if (blk[k].parent == b) { auto& v = o[k]; v.erase(std::remove(v.begin(), v.end(), x), v.end()); drop(o, k, x); }
}

static bool move(Order& o, std::mt19937& g) {
    auto rnd = [&](int n) { return int(g() % unsigned(n)); };
    int kind = rnd(100);
    int b = 0, tot = 0; for (auto& v : o.b) tot += v.size();
    for (int r = rnd(tot); r >= (int)o[b].size(); b++) r -= o[b].size();
    auto& v = o[b]; int n = v.size(), i = rnd(n), x = v[i];
    int end = n - (node[v[n - 1]].c == BR || node[v[n - 1]].c == EMIT);
    if (node[x].c2 >= 0 && kind % 4 == 0) { o.alt[x] ^= 1; return true; }
    if (kind < 80 || blk.size() == 1) {
        if (i >= end || end < 2) return false;
        int j = kind < 25 ? i + (rnd(2) ? 1 : -1) : i + rnd(17) - 8;
        if (j < 0 || j >= end || j == i) return false;
        if (i < j) std::rotate(v.begin() + i, v.begin() + i + 1, v.begin() + j + 1);
        else std::rotate(v.begin() + j, v.begin() + i, v.begin() + i + 1);
        return true;
    }
    if (fixed_(node[x].c)) return false;
    if (kind < 90) {                                     // up, over the branch
        int a = blk[b].parent; if (a < 0) return false;
        drop(o, a, x); o[a].insert(o[a].begin() + rnd(o[a].size()), x); return true;
    }
    bool leafy = false;                                  // down, into what needs it
    for (size_t k = 0; k < blk.size(); k++) if (blk[k].parent == b) leafy = true;
    if (!leafy) return false;
    v.erase(v.begin() + i);
    for (size_t k = 0; k < blk.size(); k++) if (blk[k].parent == b && uses(o, k, x)) {
        int first = 0, m = o[k].size();
        while (first < m && std::find(node[o[k][first]].s, node[o[k][first]].s + node[o[k][first]].n, x) == node[o[k][first]].s + node[o[k][first]].n) first++;
        o[k].insert(o[k].begin() + rnd(std::min(first, m - 1) + 1), x);
    }
    return true;
}

int main() {
    double sec, missp; int seed, nb, nn;
    if (scanf("%lf %d %lf %d %d %d %d", &sec, &seed, &missp, &missT, &leaves, &nb, &nn) != 7) return 1;
    missP = missp / 100; blk.resize(nb); node.resize(nn);
    for (auto& b : blk) if (scanf("%d %d %d %lf", &b.parent, &b.taken, &b.leaf, &b.weight) != 4) return 1;
    Order o{vector<vector<int>>(nb), vector<char>(nn, 0)};
    for (int i = 0; i < nn; i++) {
        Node& q = node[i]; if (scanf("%d %d %d %d", &q.c, &q.c2, &q.b, &q.n) != 4) return 1;
        for (int j = 0; j < q.n; j++) if (scanf("%d", &q.s[j]) != 1) return 1;
        o[q.b].push_back(i);
    }
    std::mt19937 g(seed);
    vector<Load> test;
    for (int i = 0; i < 4; i++) test.push_back(load(3000, g));
    double before = cost(o, test);
    if (before > 1e17) { fprintf(stderr, "order: the program is not in a valid order\n"); return 1; }
    auto u = [](std::mt19937& r) { return r() / 4294967296.; };        // (the libraries' distributions differ from one computer to another)
    vector<std::pair<double, Order>> found{{before, o}};
    const double budget = sec * 1000; const int ROUNDS = 3, PARTS = 4;      // (runs of the model, not seconds: the same answer on a busy computer)
    vector<std::pair<double, Order>> part[PARTS]; double all[PARTS] = {};
    auto search = [&](int p) {                                             // 4 searches side by side, each on quads of its own
    std::mt19937 g(1000 * seed + p); vector<Load> train; for (int i = 0; i < 2; i++) train.push_back(load(300, g));
    auto& found = part[p]; double& evals = all[p]; found = {{before, o}};
    for (int r = 0; r < ROUNDS && budget > 0; r++) {        // each from the best so far
        Order cur = std::min_element(found.begin(), found.end(), [](auto& a, auto& b) { return a.first < b.first; })->second, best = cur; double c = cost(cur, train), bc = c, T0 = c * .012, T1 = c * .0004, f;
        while ((f = evals * ROUNDS / budget - r) < 1) {
            double T = T0 * std::pow(T1 / T0, f);
            for (int k = 0; k < 50; k++) {
                Order x = cur; evals += .02; if (!move(x, g)) continue;
                double d = cost(x, train); evals += d < 1e17 ? 1 : 0;
                if (d <= c || u(g) < std::exp((c - d) / T)) { std::swap(cur, x); c = d; if (c < bc) { bc = c; best = cur; } }
            }
        }
        found.push_back({cost(best, test), best}); found.push_back({cost(cur, test), cur});
    }
    };
    vector<std::thread> th; for (int p = 0; p < PARTS; p++) th.emplace_back(search, p);
    for (auto& t : th) t.join();
    for (auto& p : part) found.insert(found.end(), p.begin(), p.end());
    auto& w = *std::min_element(found.begin(), found.end(), [](auto& a, auto& b) { return a.first < b.first; });
    printf("%.0f %.0f %.0f\n", before, w.first, all[0] + all[1] + all[2] + all[3]);
    for (auto& v : w.second.b) { for (int x : v) printf("%d ", x); printf("\n"); }
    for (int x = 0; x < nn; x++) if (w.second.alt[x]) printf("%d ", x);
    printf("\n");
}
