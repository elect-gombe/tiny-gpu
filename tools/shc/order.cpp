// The order of one block's instructions, by simulated annealing on a model of the core with 32-bit integers (core_pipe_wide.sv: I32 = 1, SB = 2, RF2X = 2, RCP1 = 1, STQ = 1): 4 warps run the block
// over and over. In it: which warp issues (kernels: the same one while it can; pixels: round robin), the wait fields as sim/sbann.py sets them, integer results, the two write ports,
// the gaps after products and after FRCP, the instruction buffers and the one look-up a cycle that fills them, the memory unit's queue. The memory itself: so many cycles an access of each kind,
// measured in the circuit (the vertex program's and the setup's traces), and a miss now and then. The shared memory's loads with one slot a thread take
// 4 cycles after a store and 2 after one that had to wait for its slot (docs/shader-compiler.md). Not in it: the threads of a warp going different ways, instruction cache misses.
// stdin:  "evaluations seed kind nodes values int-registers fp-registers", a node a line: "class nops ops.. nprec prec..", ops: nodes whose result it reads (+ nodes: of the turn before), prec: nodes that come first;
//         a value a line: "file live-in live-out nodes..": the nodes that read or write it
//         kind: 1: a pixel shader, + 2: the block is the whole program, and it reads its input in the shared memory (its DMA is in the model then), + 4: a thread has two or more slots there
// stdout: "cycles-before cycles-after" (a turn of the 4 warps, x 100), the order
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <random>
#include <thread>
#include <vector>
using std::vector;

enum { INT, FADD, FCVTI, FMUL, FMAI, FRCP, TEX, LDS, LDP, LDG, STS, STP, STG, END };      // S: the shared memory, P: the vertex memory, G: through the cache
const int DONE[] = {3, 6, 7, 8, 9, 10, 0, 0, 0, 0, 0, 0, 0, 0};                    // issue to write
const bool FP[] = {0, 1, 1, 1, 1, 1, 0, 0, 0, 0, 0, 0, 0, 0}, APORT[] = {1, 0, 1, 0, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0}, BPORT[] = {0, 1, 0, 1, 0, 1, 0, 0, 0, 0, 0, 0, 0, 0};
int SERVE[] = {0, 0, 0, 0, 0, 0, 0, 4, 5, 9, 3, 4, 9, 0}; int LAG = 3, MISS = 6, MISST = 40, TEXT = 7, FILL = 48, FILL1 = 19, FREE = 4, LAT = 15, IDLE = 1; // cycles in the memory unit; from issue to it; misses of 100 through the cache, what one takes; TEX;
                                                                                    // the shared memory's DMA: 4 threads' input, one's, giving a slot back, the first word of an input; between two accesses
bool WIDE = false;                                                                  // two slots a thread: its loads and stores go two lanes at a time
const int W = 4, MAXN = 512;
static bool load(int c) { return c >= LDS && c <= LDG; }
static bool memory(int c) { return c >= LDS && c <= STG; }
struct Node { int c; vector<int> ops, prec; };
struct Value { int file; bool in, out; vector<int> at; };
vector<Node> node; vector<Value> value; int N, cap[2]; bool PIXEL;

struct Prog { int last; int n, c[MAXN], k[MAXN], back[MAXN]; bool mem[MAXN], tex[MAXN]; };

static bool lay(const vector<int>& v, Prog& p, int* most = nullptr) {
    static thread_local int at[MAXN]; for (int i = 0; i < N; i++) at[v[i]] = i;
    p.n = N; p.last = -1; for (int i = 0; i < N; i++) if (node[v[i]].c == STS) p.last = i;
    for (int i = 0; i < N; i++) {
        const Node& q = node[v[i]];
        for (int a : q.ops) if (a < N && at[a] >= i) return false;
        for (int a : q.prec) if (at[a] >= i) return false;
    }
    static thread_local int d[2][MAXN + 1]; for (auto& x : d) std::fill(x, x + N + 1, 0);
    for (auto& x : value) {                                     // from its first instruction to its last one: a register that is written may be one that is read for the last time in the same instruction
        int a = N, b = -1; for (int y : x.at) { a = std::min(a, at[y]); b = std::max(b, at[y]); }
        if (x.in) a = 0; if (x.out) b = N;
        if (a < b) { d[x.file][a]++; d[x.file][b]--; } else if (a == b && a < N) { d[x.file][a]++; d[x.file][a + 1]--; }
    }
    for (int f = 0; f < 2; f++) { int s = 0, m = 0; for (int i = 0; i < N; i++) { s += d[f][i]; m = std::max(m, s); } if (most) most[f] = m; else if (m > cap[f]) return false; }
    int fp[3 * MAXN], nf = 0, lst[3] = {-1, -1, -1}; static thread_local vector<char> ld; ld.assign(N, 0); int tex = -1;
    for (int turn = 0; turn < 2; turn++) {
        if (turn == 0) { nf = 0; }
        for (int i = 0; i < N; i++) {
            int x = v[i]; const Node& q = node[x]; p.c[i] = q.c; p.k[i] = 3; p.back[i] = 0; p.mem[i] = p.tex[i] = false;
            for (int a0 : q.ops) {
                int a = a0 % N; if (a0 >= N && turn == 0) continue;
                int c = node[a].c;
                if (load(c)) p.mem[i] |= ld[a];
                else if (c == TEX) p.tex[i] |= tex == a;
                else if (FP[c]) { for (int f = 0; f < nf; f++) if (fp[f] == a) { p.k[i] = std::min(p.k[i], std::min(f, 2)); break; } }
                else for (int e = 0; e < 3; e++) if (lst[e] == a) p.back[i] |= 1 << e;
            }
            if (p.k[i] < 3) nf = std::min(nf, p.k[i]);
            if (p.mem[i]) std::fill(ld.begin(), ld.end(), 0);
            if (p.tex[i]) tex = -1;
            if (FP[q.c]) { nf = std::min(nf, 10); for (int f = nf; f > 0; f--) fp[f] = fp[f - 1]; fp[0] = x; nf++; }
            if (load(q.c)) ld[x] = 1;
            if (q.c == TEX) tex = x;
            lst[2] = lst[1]; lst[1] = lst[0]; lst[0] = x;
            if (q.c == END) { nf = 0; std::fill(ld.begin(), ld.end(), 0); tex = -1; }
        }
    }
    return true;
}

struct Warp { int pc = 0, ib = -1, fpc = 0, ld = 0, turn = 0, last[3] = {-9, -9, -9}, dec[16] = {}, start = 0, hold = 0; int block = 0; bool nb = false, fetching = false, tex = false, done = false; };
struct Scene { int start[W]; uint32_t seed; };
struct Op { int w, c, left, need; bool rel; };

static double run(const Prog& p, const Scene& z, int turns, bool dma = false) {
    static thread_local vector<int> ready; static thread_local vector<char> rel; int in = 0, out = 0, dt = 0, next = W, total = turns * W; if (dma) { ready.assign(4 * total, 1 << 30); rel.assign(total, 0); }
    Warp w[W]; uint32_t pa = 0, pb = 0; int last = 0, mul = -9, rcp = -9, iclast = W - 1, lkw = 0, lkpc = 0, done = 0, cnt = 0; bool lk = false; uint32_t r = z.seed;
    Op q[4]; int qn = 0, qat[4]; bool hv = false; int hw = 0; int tw = -1, tready = 0, warm = 0, fast = 0, busy = 0;      // the memory unit's queue; hv: a load's result waits for the port
    for (int x = 0; x < W; x++) { w[x].start = z.start[x]; w[x].block = x; }
    int t = 0;
    for (; t < 3000 * turns; t++) {
        int iw = -1;
        for (int k = 0; k < W; k++) {
            int x = (last + k + PIXEL) % W; Warp& a = w[x];
            if (a.done || a.ib < 0 || t < a.start || t < a.hold) continue;
            int i = a.ib, c = p.c[i];
            if (p.k[i] < a.fpc && p.k[i] < 3) continue;
            if ((p.mem[i] && a.ld) || (p.tex[i] && a.tex)) continue;
            if (p.back[i] && (((p.back[i] & 1) && t < a.last[0] + 4) || ((p.back[i] & 2) && t < a.last[1] + 4) || ((p.back[i] & 4) && t < a.last[2] + 4))) continue;
            if (FP[c] && ((c != FMUL && c != FMAI && t <= mul + 3) || t <= rcp + 4)) continue;
            if (APORT[c] && pa >> DONE[c] & 1) continue;
            if (BPORT[c] && pb >> DONE[c] & 1) continue;
            if (memory(c) && cnt >= 2) continue;
            if (c == TEX && (a.tex || tw >= 0)) continue;
            if (c == END && (a.fpc || a.ld || a.tex || t < a.last[0] + 4)) continue;
            iw = x; break;
        }
        if (dma && t >= dt) {                                       // the shared memory's DMA: slots given back in order, 4 threads' input at a time while there is room, else one's
            if (out < 4 * total && rel[out / 4]) { out++; dt = t + FREE; }
            else if (in < 4 * total && in < out + 128) { int n = in % 4 == 0 && in < out + 124 ? 4 : 1; for (int k = 0; k < n; k++) ready[in++] = t + LAT + 8 * k; dt = t + (n == 4 ? FILL : FILL1); }
        }
        // the memory unit: one access after the other
        bool ta = tw >= 0 && t >= tready && !(pa & 1);
        if (hv && !ta && !(pa & 1)) { w[hw].ld--; hv = false; }
        if (ta) { w[tw].tex = false; tw = -1; }
        if (qn && t >= qat[0] && dma && q[0].need >= 0 && t < ready[q[0].need]) fast = 1;                 // (waits for its input)
        else if (qn && t >= qat[0]) {
            if (!busy) {                                            // its first cycle: how many it takes
                busy = 1; int c = q[0].c;
                if (c == LDS && !WIDE) { q[0].left = fast >= 4 ? 2 : fast >= 2 ? 3 : 4; if (fast) fast++; }
                else if ((c == LDS || c == STS) && WIDE) q[0].left = 2;
                if (!load(c)) fast = 0;
            }
            if (q[0].left > 1) q[0].left--;
            else if (!load(q[0].c) || !hv) {
                if (load(q[0].c)) { hv = true; hw = q[0].w; }
                if (dma && q[0].rel) rel[q[0].need < 0 ? -1 - q[0].need : 0] = 1;
                cnt--; busy = 0; for (int i = 1; i < qn; i++) { q[i - 1] = q[i]; qat[i - 1] = qat[i]; } qn--; if (qn) qat[0] = std::max(qat[0], t + 1 + IDLE);
            }
        }
        // instruction look-up
        bool any = false; int icw = iclast;
        for (int k = 1; k <= W && !any; k++) {
            int x = (iclast + k) % W; Warp& a = w[x]; if (a.fetching || a.done || t < a.hold - 2) continue;
            if (a.ib >= 0 && (a.nb || p.c[a.ib] == END)) continue;
            any = true; icw = x;
        }
        bool spec = !any && lk && !w[lkw].nb && lkpc < p.n + 4; int icpc = any ? (w[icw].ib >= 0 ? w[icw].pc + 1 : w[icw].pc) : lkpc + 1, icgw = any ? icw : lkw;
        bool deliver = false, pfd = false;
        if (lk) { Warp& a = w[lkw]; deliver = lkpc < p.n && lkpc == (iw == lkw ? a.pc + 1 : a.pc) && !(iw == lkw && p.c[a.pc] == END); pfd = a.ib >= 0 && iw != lkw && !a.nb && lkpc == a.pc + 1 && lkpc < p.n; }
        int dw = lk && deliver ? lkw : -1;
        // ---- the clock edge
        pa >>= 1; pb >>= 1;
        for (int x = 0; x < W; x++) {
            Warp& a = w[x]; a.fpc -= a.dec[t & 15]; a.dec[t & 15] = 0;
            if (lk && lkw == x) a.fetching = false;
            if ((any || spec) && icgw == x) a.fetching = true;
            if (dw == x) a.ib = lkpc; else if (pfd && lkw == x) a.nb = true;
        }
        lk = any || spec; if (any) iclast = icw;
        if (lk) { lkw = icgw; lkpc = icpc; }
        if (iw >= 0) {
            Warp& a = w[iw]; int i = a.pc, c = p.c[i]; last = iw;
            if (a.nb) { a.ib = i + 1; a.nb = false; } else if (dw != iw) a.ib = -1;
            a.last[2] = a.last[1]; a.last[1] = a.last[0]; a.last[0] = t;
            if (FP[c]) { a.fpc++; a.dec[(t + DONE[c]) & 15]++; if (c == FMUL || c == FMAI) mul = t; if (c == FRCP) rcp = t; }
            if (APORT[c]) pa |= 1u << (DONE[c] - 1);
            if (BPORT[c]) pb |= 1u << (DONE[c] - 1);
            if (memory(c)) {
                int s = SERVE[c]; r = r * 1664525u + 1013904223u; if ((c == LDG || c == STG) && int((r >> 16) % 100) < MISS) s += MISST;
                q[qn] = {iw, c, s, c == LDS ? 4 * a.block + 3 : -1 - a.block, i == p.last}; qat[qn++] = t + LAG; cnt++; if (load(c)) a.ld++;
            }
            if (c == TEX) { a.tex = true; tw = iw; tready = t + TEXT; }
            a.pc = i + 1;
            if (c == END) {
                a.pc = 0; a.ib = -1; a.nb = false; a.hold = t + 4; if (lk && lkw == iw) lk = false; a.fetching = false;
                if (dma ? (a.block = next++) >= total : ++a.turn == turns) { a.done = true; if (++done == W) break; }
            }
        }
    }
    return double(t) / turns;
}

static double cost(const vector<int>& o, const vector<Scene>& s, int turns, bool dma = false) {
    static thread_local Prog p; if (!lay(o, p)) return 1e18;
    double c = 0; for (auto& z : s) c += run(p, z, turns, dma);
    return c / s.size();
}

int main() {
    double budget; int seed, pix, nv; if (scanf("%lf %d %d %d %d %d %d", &budget, &seed, &pix, &N, &nv, &cap[0], &cap[1]) != 7 || N > MAXN) return 1;
    PIXEL = pix & 1; const bool WHOLE = pix & 2; WIDE = pix & 4; if (const char* e = getenv("ORDER_MEM")) sscanf(e, "%d,%d,%d,%d,%d,%d,%d,%d,%d", &SERVE[LDS], &SERVE[LDP], &SERVE[LDG], &SERVE[STS], &SERVE[STP], &SERVE[STG], &LAG, &MISS, &MISST);
    node.resize(N); value.resize(nv); vector<int> o(N);
    for (int i = 0; i < N; i++) { int n; o[i] = i; if (scanf("%d", &node[i].c) != 1) return 1; for (auto* l : {&node[i].ops, &node[i].prec}) { if (scanf("%d", &n) != 1) return 1; l->resize(n); for (int& x : *l) if (scanf("%d", &x) != 1) return 1; } }
    for (auto& v : value) { int a, b, n; if (scanf("%d %d %d %d", &v.file, &a, &b, &n) != 4) return 1; v.in = a; v.out = b; v.at.resize(n); for (int& x : v.at) if (scanf("%d", &x) != 1) return 1; }
    std::mt19937 g(seed); auto scenes = [&](int n) { vector<Scene> s(n); for (int i = 0; i < n; i++) { int far = i % 3 * (N / 2 + 8); for (int& x : s[i].start) x = far ? g() % far : 0; s[i].seed = g(); } return s; };
    vector<Scene> test = scenes(WHOLE ? 12 : 36); const int SHORT = 4, LONG = WHOLE ? 32 : 10;
    int most[2]; Prog p0; if (!lay(o, p0, most)) { fprintf(stderr, "order: the block is not in a valid order\n"); return 1; }
    for (int f = 0; f < 2; f++) cap[f] = std::max(cap[f], most[f]);           // (as it is it did get its registers)
    double before = cost(o, test, LONG, WHOLE); auto u = [](std::mt19937& r) { return r() / 4294967296.; };
    const int PARTS = 4; vector<std::pair<double, vector<int>>> found[PARTS];
    auto search = [&](int r) {
        std::mt19937 g(1000 * seed + r); auto s = scenes(1); vector<Scene> train; { std::mt19937 h(77 * seed + r); for (int i = 0; i < 9; i++) { Scene z; for (int& x : z.start) x = i % 3 ? h() % (i % 3 * N / 2 + 8) : 0; z.seed = h(); train.push_back(z); } }
        vector<Scene> all = train; train.resize(3);                      // (the last third: three times the scenes, so that it does not learn three by heart)
        vector<int> cur = o, best = o, x; double c = cost(cur, train, SHORT), bc = c, T0 = c * .02, T1 = c * .0005, n = 0, f; int end = N - (node[N - 1].c == END); if (end < 2) return;
        while ((f = n * PARTS / budget) < 1) {
            double T = T0 * std::pow(T1 / T0, f), one = train.size() / 3.;
            if (f > .67 && one == 1) { train = all; c = cost(cur, train, SHORT); best = cur; bc = c; one = 3; }
            for (int k = 0; k < 20; k++) {
                x = cur; int kind = g() % 100, i = g() % end, len = kind < 75 ? 1 : 1 + g() % 6, j = i + (kind < 25 ? (g() % 2 ? 1 : -1) : kind < 55 ? int(g() % 25) - 12 : int(g() % 121) - 60); n += .02;
                if (i + len > end || j < 0 || j + len > end || j == i) continue;
                if (i < j) std::rotate(x.begin() + i, x.begin() + i + len, x.begin() + j + len); else std::rotate(x.begin() + j, x.begin() + i, x.begin() + i + len);
                double d = cost(x, train, SHORT); n += d < 1e17 ? one : 0;
                if (d <= c || (d < 1e17 && u(g) < std::exp((c - d) / T))) { std::swap(cur, x); c = d; if (c < bc) { bc = c; best = cur; } }
            }
        }
        found[r] = {{cost(best, test, LONG, WHOLE), best}, {cost(cur, test, LONG, WHOLE), cur}};
    };
    if (budget > 0) { vector<std::thread> th; for (int r = 0; r < PARTS; r++) th.emplace_back(search, r); for (auto& t : th) t.join(); }
    std::pair<double, vector<int>> w{before, o}; for (auto& l : found) for (auto& x : l) if (x.first < w.first) w = x;
    printf("%.0f %.0f\n", 100 * before, 100 * w.first); for (int x : w.second) printf("%d ", x); printf("\n");
}
