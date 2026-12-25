// rroute3 GRAPH.bin NETS OUT.route [threads] [max turns] [seconds], env CRIT=file, BLOCKF=file :
// the same task and costs as rroutet, made for many threads:
//  - what a search touches lies together (one record per wire), and big pages are asked for: the
//    old one spent its time waiting for memory
//  - the estimate of the rest of the way is the least possible cost from the real reading places
//    of the wires: about 1/17 of the old steps, same best ways
//  - PART=1: a net keeps the connections that share nothing. Faster still, but measured worse in
//    timing (12 runs each: 22 ends below 1 ns instead of 8), so not the default
//  - nets are handed out by place: every thread works in its own part of the chip and takes over
//    work from others when done
// Each wire carries one net. Ends when no wire is shared.
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <cmath>
#include <cstdint>
#include <vector>
#include <string>
#include <algorithm>
#include <atomic>
#include <thread>
#include <mutex>
#include <chrono>
#include <fstream>
#include <sstream>
#include <random>
#include <unordered_map>
#include <sys/mman.h>
using namespace std;
typedef vector<int> VI;

static double now() {
    return chrono::duration<double>(chrono::steady_clock::now().time_since_epoch()).count();
}

static double envf(const char *n, double d) {
    const char *s = getenv(n);
    return s ? atof(s) : d;
}

// comes zeroed
template <class T>
T *big(size_t n) {
    size_t b = (n * sizeof(T) + (2u << 20) - 1) & ~size_t((2u << 20) - 1);
    void *p = mmap(0, b + (2u << 20), PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    if (p == MAP_FAILED)
        exit(3);
    p = (void *)(((uintptr_t)p + (2u << 20) - 1) & ~uintptr_t((2u << 20) - 1));
    madvise(p, b, MADV_HUGEPAGE);
    return (T *)p;
}

int H, C, W, ND, NS, NT, NA;
VI tt, as_, al;
vector<VI> ts, tl;
vector<string> nm;
vector<float> base, dly;
vector<char> pin;

// shared by all threads; odd: its reading places are not the usual ones of its kind (chip edge)
struct Wire {
    float hist;
    atomic<int16_t> occ;
    int16_t odd;
};

// one search of one thread: cost, from where, 2*search (+1 when done), net whose tree holds it
struct St {
    float g;
    int prev;
    uint32_t st, tr;
};

// for a shared wire: the most urgent net on it (urgency, number); it stays, the others go
int *OWN;
bool ECO = false;
Wire *X;
atomic<uint64_t> *WIN;
bool WINNER = false;

// usual reading places of a wire kind, relative to its own tile
struct Off {
    int n;
    int16_t r[6], c[6];
};

vector<Off> off;

// per tile kind and source: ordinary wires dv[a..b), cell inputs dv[b..c)
struct Dst {
    int a, b, c;
};

vector<vector<Dst>> dl;
vector<vector<int16_t>> dv;

struct Net {
    int s;
    VI to, tg, got;
    vector<float> cr;
    vector<pair<int, int>> e;
    int r0, r1, c0, c1, grow = 0, stuck = 0;
    bool whole = false;
    float cost = 0;
    int key = 0;

    int ns() const { return (int)got.size(); }
};

vector<Net> N;
float pres = 0.6f;
float HK = 1;
bool WHOLE = false;
#include "rtime.h"
Timer TM;
#include "rmove.h"
Mover MV;
// least possible cost of n rows / n columns, by urgency 0..1 in steps of 1/16
const int CG = 16;
vector<float> FR[CG + 1], FC[CG + 1];

// from the real reading places of every wire kind, also those at the edge: no way can be cheaper
// than this
static void leastcost() {
    struct Mv {
        int w, o;
    };

    vector<Mv> mr, mc;
    vector<char> sr((size_t)W * 256, 0), sc((size_t)W * 256, 0);
    const size_t NN = (size_t)H * C * W;
    for (size_t x = 0; x < NN; x++) {
        const int w = x % W, u = x / W;
        if (w >= ND || pin[w] || as_[x] == as_[x + 1])
            continue;
        for (int i = as_[x]; i < as_[x + 1]; i++) {
            int u2 = al[i] / NS, a = abs(u2 / C - u / C), b = abs(u2 % C - u % C);
            if (a && b) {
                puts("a wire that turns a corner");
                exit(5);
            }
            if (a)
                sr[(size_t)w * 256 + a] = 1;
            if (b)
                sc[(size_t)w * 256 + b] = 1;
        }
    }
    for (int w = 0; w < W; w++)
        for (int o = 1; o < 256; o++) {
            if (sr[(size_t)w * 256 + o])
                mr.push_back({w, o});
            if (sc[(size_t)w * 256 + o])
                mc.push_back({w, o});
        }
    for (int g = 0; g <= CG; g++) {
        const float cr = g / (float)CG;
        for (int z = 0; z < 2; z++) {
            auto &F = z ? FC[g] : FR[g];
            auto &m = z ? mc : mr;
            const int L = (z ? C : H) + 16;
            F.assign(L, 1e9f);
            F[0] = 0;
            for (bool ch = true; ch;) {
                ch = false;
                for (int d = 1; d < L; d++)
                    for (auto &q : m) {
                        float c = cr * dly[q.w] + (1 - cr) * base[q.w] + F[abs(d - q.o)];
                        if (c < F[d] - 1e-6f) {
                            F[d] = c;
                            ch = true;
                        }
                    }
            }
        }
    }
}

struct Q {
    float k;
    int x;
};

struct Heap {
    vector<Q> h;

    void clear() { h.clear(); }

    bool empty() const { return h.empty(); }

    inline void push(float k, int x) {
        size_t i = h.size();
        h.push_back({k, x});
        while (i) {
            size_t p = (i - 1) >> 2;
            if (h[p].k <= k)
                break;
            h[i] = h[p];
            i = p;
        }
        h[i] = {k, x};
    }

    inline Q pop() {
        Q r = h[0], l = h.back();
        h.pop_back();
        size_t n = h.size();
        if (n) {
            size_t i = 0;
            for (;;) {
                size_t c = 4 * i + 1;
                if (c >= n)
                    break;
                size_t m = c, e = min(c + 4, n);
                for (size_t j = c + 1; j < e; j++)
                    if (h[j].k < h[m].k)
                        m = j;
                if (h[m].k >= l.k)
                    break;
                h[i] = h[m];
                i = m;
            }
            h[i] = l;
        }
        return r;
    }
};

struct Th {
    St *S;
    float *dn;
    vector<float> fr, fc;
    Heap q;
    VI tree, chain, redo, hit;
    uint32_t stamp = 0, net = 0;
    long pops = 0, puts = 0;
    double busy = 0;
};

inline int kindReach(const string &s) {
    return (s[0] == 'N' || s[0] == 'S' || s[0] == 'E' || s[0] == 'W') && s.size() == 4 &&
                   isdigit(s[1])
               ? s[1] - '0'
               : 0;
}

inline uint64_t claim(float cr, int i) {
    return ((uint64_t)(uint32_t)(cr * 1e6f) << 32) | (uint32_t)(i + 1);
}

// urgency of net i on every wire it uses: that of its most urgent connection there
static void claims(int i, Th &t) {
    Net &n = N[i];
    bool any = false;
    for (auto &e : n.e)
        if (X[e.second].occ.load(memory_order_relaxed) > 1) {
            any = true;
            break;
        }
    if (!any)
        return;
    const uint32_t s2 = 2 * ++t.stamp;
    for (auto &e : n.e) {
        St &a = t.S[e.second];
        a.st = s2;
        a.prev = e.first;
        a.g = -1;
    }
    for (int k = 0; k < n.ns(); k++)
        for (int x = n.got[k]; x >= 0 && x != n.s && t.S[x].g < n.cr[k]; x = t.S[x].prev)
            t.S[x].g = n.cr[k];
    for (auto &e : n.e) {
        const int y = e.second;
        if (X[y].occ.load(memory_order_relaxed) > 1) {
            const uint64_t c = claim(max(0.f, t.S[y].g), i);
            uint64_t o = WIN[y].load(memory_order_relaxed);
            while (o < c && !WIN[y].compare_exchange_weak(o, c, memory_order_relaxed))
                ;
        }
    }
}

static void route(Net &n, Th &t) {
    const uint32_t myid = (uint32_t)(&n - &N[0]) + 1;
    St *S = t.S;
    const int nk = n.ns();
    const uint32_t me = ++t.net;
    t.tree.clear();
    t.tree.push_back(n.s);
    S[n.s].tr = me;
    t.dn[n.s] = 0;
    t.redo.clear();
    if (n.e.empty() || WHOLE || n.whole) {
        n.whole = false;
        for (auto &e : n.e)
            X[e.second].occ.fetch_sub(1, memory_order_relaxed);
        n.e.clear();
        for (int i = 0; i < nk; i++) {
            t.redo.push_back(i);
            n.got[i] = -1;
        }
    } else {  // keep every connection whose whole way is free of sharing
        const uint32_t s2 = 2 * ++t.stamp;
        for (auto &e : n.e) {
            St &a = S[e.second];
            a.st = s2;
            a.prev = e.first;
            a.g = 0;
        }
        for (int i = 0; i < nk; i++) {
            int x = n.got[i];
            if (x < 0) {
                t.redo.push_back(i);
                continue;
            }
            t.chain.clear();
            while (x != n.s && S[x].g == 0) {
                t.chain.push_back(x);
                x = S[x].prev;
            }
            bool bad = x != n.s && S[x].g == 2;
            for (size_t k = t.chain.size(); k--;) {
                int y = t.chain[k];
                if (X[y].occ.load(memory_order_relaxed) > 1 &&
                    !(WINNER && (uint32_t)WIN[y].load(memory_order_relaxed) == myid))
                    bad = true;
                S[y].g = bad ? 2 : 1;
            }
            if (S[n.got[i]].g == 2) {
                t.redo.push_back(i);
                n.got[i] = -1;
                continue;
            }
            t.chain.clear();
            for (x = n.got[i]; S[x].tr != me; x = S[x].prev)
                t.chain.push_back(x);
            for (size_t k = t.chain.size(); k--;) {
                int y = t.chain[k];
                t.dn[y] = t.dn[x] + dly[y % W];
                S[y].tr = me;
                if (!pin[y % W])
                    t.tree.push_back(y);
                x = y;
            }
        }
        size_t w = 0;
        for (auto &e : n.e) {
            if (S[e.second].tr == me)
                n.e[w++] = e;
            else
                X[e.second].occ.fetch_sub(1, memory_order_relaxed);
        }
        n.e.resize(w);
    }
    stable_sort(t.redo.begin(), t.redo.end(),
                [&](int a, int b) { return int(n.cr[a] * 5) > int(n.cr[b] * 5); });
    bool all = true;
    const float pr = n.grow > 2 ? min(pres, 3.f) : pres;
    const int M = 6 + n.grow * 6, r0 = max(0, n.r0 - M), r1 = min(H - 1, n.r1 + M),
              c0 = max(0, n.c0 - M), c1 = min(C - 1, n.c1 + M);
    const long lim = 400000L << min(n.grow, 3);
    for (int si : t.redo)
        for (int tryn = 0; tryn < 2; tryn++) {
            const int *ta = &n.tg[n.to[si]], *tb = &n.tg[0] + n.to[si + 1];
            const int tile = *ta / W, tr = tile / C, tc = tile % C;
            const float cr = n.grow > 3 ? 0 : n.grow > 1 ? n.cr[si] * .5f : n.cr[si], cq = 1 - cr;
            t.q.clear();
            const uint32_t s2 = 2 * ++t.stamp;
            float pinc = 1e9f;
            for (const int *z = ta; z < tb; z++)
                pinc = min(pinc, cr * dly[*z % W] + cq * base[*z % W]);
            pinc *= HK;
            {
                const float gx = min(cr, 1.f) * CG;
                const int g0 = min(CG - 1, (int)gx);
                const float b = (gx - g0) * HK, a = HK - b;
                const float *p = FR[g0].data(), *q = FR[g0 + 1].data(), *p2 = FC[g0].data(),
                            *q2 = FC[g0 + 1].data();
                float *r = t.fr.data(), *r2 = t.fc.data();
                const int L1 = H, L2 = C;
                for (int i = 0; i < L1; i++)
                    r[i] = a * p[i] + b * q[i];
                for (int i = 0; i < L2; i++)
                    r2[i] = a * p2[i] + b * q2[i];
            }
            const float *fr = t.fr.data(), *fc = t.fc.data();
            auto hh = [&](int y, int d, int ur, int uc) -> float {
                if (d < ND && pin[d])
                    return 0;
                float b;
                if (X[y].odd) {
                    if (as_[y] == as_[y + 1])
                        b = fr[abs(ur - tr)] + fc[abs(uc - tc)];
                    else {
                        b = 1e9f;
                        for (int i = as_[y]; i < as_[y + 1]; i++) {
                            int u2 = al[i] / NS;
                            b = min(b, fr[abs(u2 / C - tr)] + fc[abs(u2 % C - tc)]);
                        }
                    }
                } else {
                    const Off &o = off[d];
                    b = 1e9f;
                    for (int i = 0; i < o.n; i++) {
                        const int a = abs(ur + o.r[i] - tr), c = abs(uc + o.c[i] - tc);
                        if (a < H && c < C)
                            b = min(b, fr[a] + fc[c]);
                    }
                }
                return b + pinc;
            };
            auto seed = [&](int x) {
                St &a = S[x];
                float g = cr * t.dn[x];
                a.st = s2;
                a.g = g;
                a.prev = -1;
                int u = x / W;
                t.q.push(g + hh(x, x % W, u / C, u % C), x);
            };
            bool near = false;
            if (tryn == 0 && t.tree.size() > 40 && cr < .2f) {
                for (int R = 6; R <= 24 && !near; R *= 2)
                    for (int x : t.tree) {
                        int u = x / W;
                        if (abs(u / C - tr) <= R && abs(u % C - tc) <= R) {
                            if (S[x].st != s2)
                                seed(x);
                            near = true;
                        }
                    }
            }
            if (!near)
                for (int x : t.tree)
                    seed(x);
            int got = -1;
            long cnt = 0;
            while (!t.q.empty()) {
                Q q = t.q.pop();
                const int x = q.x;
                St &a = S[x];
                if (a.st & 1)
                    continue;
                a.st |= 1;
                cnt++;
                const int w = x % W;
                if (w < ND && pin[w]) {
                    got = x;
                    break;
                }
                const float g = a.g;
                auto open = [&](int u, int s) {
                    const int ur = u / C, uc = u % C;
                    if (ur < r0 || ur > r1 || uc < c0 || uc > c1)
                        return;
                    const int k = tt[u];
                    const Dst &D = dl[k][s];
                    const int16_t *v = dv[k].data();
                    const int o0 = u * W;
                    auto put = [&](int d) {
                        const int y = o0 + d;
                        St &b = S[y];
                        const uint32_t bs = b.st;
                        if (bs == s2 + 1 || b.tr == me)
                            return;
                        const Wire &z = X[y];
                        if (z.hist > 9e5f)
                            return;
                        const float g2 =
                            g + cr * dly[d] +
                            cq * (base[d] + z.hist) * (1 + pr * z.occ.load(memory_order_relaxed));
                        if (bs == s2 && b.g <= g2)
                            return;
                        b.st = s2;
                        b.g = g2;
                        b.prev = x;
                        t.q.push(g2 + hh(y, d, ur, uc), y);
                        t.puts++;
                    };
                    for (int i = D.a; i < D.b; i++)
                        put(v[i]);
                    if (u == tile)
                        for (int i = D.b; i < D.c; i++)
                            for (const int *z = ta; z < tb; z++)
                                if (*z == o0 + v[i]) {
                                    put(v[i]);
                                    break;
                                }
                };
                if (as_[x] < as_[x + 1]) {
                    for (int i = as_[x]; i < as_[x + 1]; i++)
                        open(al[i] / NS, al[i] % NS);
                } else
                    open(x / W, w);
                if (cnt > lim)
                    break;
            }
            t.pops += cnt;
            if (got < 0) {
                if (tryn == 0 && near)
                    continue;
                all = false;
                break;
            }
            n.got[si] = got;
            t.chain.clear();
            int x = got;
            for (; S[x].prev >= 0; x = S[x].prev)
                t.chain.push_back(x);
            for (size_t k = t.chain.size(); k--;) {
                int y = t.chain[k];
                t.dn[y] = t.dn[x] + dly[y % W];
                S[y].tr = me;
                n.e.push_back({x, y});
                if (!pin[y % W])
                    t.tree.push_back(y);
                const int o = X[y].occ.fetch_add(1, memory_order_relaxed);
                if (ECO) {
                    if (o > 0)
                        t.hit.push_back(__atomic_load_n(&OWN[y], __ATOMIC_RELAXED));
                    __atomic_store_n(&OWN[y], (int)myid - 1, __ATOMIC_RELAXED);
                }
                x = y;
            }
            break;
        }
    if (!all && n.grow < 8)
        n.grow++;
}

static int hilbert(int r, int c) {
    int x = c, y = r, d = 0;
    for (int s = 128; s > 0; s /= 2) {
        int rx = (x & s) > 0, ry = (y & s) > 0;
        d += s * s * ((3 * rx) ^ ry);
        if (!ry) {
            if (rx) {
                x = 255 - x;
                y = 255 - y;
            }
            swap(x, y);
        }
    }
    return d;
}

int main(int c_, char **v) {
    const double tb = now();
    FILE *f = fopen(v[1], "rb");
    int h[8];
    if (!f || fread(h, 4, 8, f) != 8)
        return 1;
    H = h[0];
    C = h[1];
    W = h[2];
    ND = h[3];
    NS = h[4];
    NT = h[5];
    NA = h[6];
    auto rd = [&](VI &a, size_t n) {
        a.resize(n);
        if (fread(a.data(), 4, n, f) != n)
            exit(2);
    };
    rd(tt, H * C);
    ts.resize(NT);
    tl.resize(NT);
    for (int i = 0; i < NT; i++) {
        rd(ts[i], NS + 1);
        rd(tl[i], ts[i][NS]);
    }
    rd(as_, (size_t)H * C * W + 1);
    rd(al, NA);
    fclose(f);
    {
        ifstream q(string(v[1]) + ".names");
        string s;
        while (q >> s)
            nm.push_back(s);
    }
    const int nth = max(1, c_ > 4 ? atoi(v[4]) : 16), maxit = c_ > 5 ? atoi(v[5]) : 60;
    const double lim = c_ > 6 ? atof(v[6]) : 120;
    HK = envf("HK", 1);
    WHOLE = getenv("PART") == 0;
    const bool prof = getenv("PROF") != 0;
    base.assign(W, 1);
    pin.assign(W, 0);
    dly.assign(W, 0);
    const size_t NN = (size_t)H * C * W;
    for (int w = 0; w < W; w++) {
        const string &s = nm[w];
        int k = kindReach(s);
        bool one = s.substr(0, 2) == "SN" || s.substr(0, 2) == "EW";
        base[w] = k == 1        ? 1.0f
                  : k == 2      ? 1.25f
                  : k == 8      ? 2.2f
                  : s[0] == 'X' ? 0.9f
                  : one         ? 1.1f
                                : 0.4f;
        if (w < ND && !k && s[0] != 'X' && !one)
            pin[w] = 1;
    }
    // delay / 0.145 ns
    for (int w = 0; w < W; w++) {
        int k = kindReach(nm[w]);
        const string &s = nm[w];
        bool lp = pin[w] && s.size() == 2 && s[0] >= 'A' && s[0] <= 'D';
        dly[w] = lp            ? (s[0] == 'A'   ? 1.8f
                                  : s[0] == 'B' ? 1.7f
                                  : s[0] == 'C' ? 1.3f
                                                : 0.05f)
                 : pin[w]      ? 0.05f
                 : k == 1      ? 1.07f
                 : k == 2      ? 1.31f
                 : k == 8      ? 1.95f
                 : s[0] == 'X' ? 0.93f
                               : 1.07f;
    }
    dl.resize(NT);
    dv.resize(NT);
    for (int k = 0; k < NT; k++) {
        dl[k].resize(NS);
        for (int s = 0; s < NS; s++) {
            Dst &D = dl[k][s];
            D.a = dv[k].size();
            for (int i = ts[k][s]; i < ts[k][s + 1]; i++)
                if (!pin[tl[k][i]])
                    dv[k].push_back(tl[k][i]);
            D.b = dv[k].size();
            for (int i = ts[k][s]; i < ts[k][s + 1]; i++)
                if (pin[tl[k][i]])
                    dv[k].push_back(tl[k][i]);
            D.c = dv[k].size();
        }
    }
    X = big<Wire>(NN);
    WIN = big<atomic<uint64_t>>(NN);
    OWN = big<int>(NN);
    off.assign(W, Off{1, {0}, {0}});
    long odd = 0;
    {
        auto list = [&](size_t x, Off &o) -> bool {
            int u = x / W;
            o.n = 0;
            if (as_[x] == as_[x + 1]) {
                o.n = 1;
                o.r[0] = o.c[0] = 0;
                return true;
            }
            for (int i = as_[x]; i < as_[x + 1]; i++) {
                int u2 = al[i] / NS, a = u2 / C - u / C, b = u2 % C - u % C;
                bool z = false;
                for (int j = 0; j < o.n; j++)
                    z |= o.r[j] == a && o.c[j] == b;
                if (z)
                    continue;
                if (o.n == 6)
                    return false;
                o.r[o.n] = a;
                o.c[o.n++] = b;
            }
            return true;
        };
        auto same = [](const Off &a, const Off &b) {
            if (a.n != b.n)
                return false;
            for (int i = 0; i < a.n; i++) {
                bool z = false;
                for (int j = 0; j < b.n; j++)
                    z |= a.r[i] == b.r[j] && a.c[i] == b.c[j];
                if (!z)
                    return false;
            }
            return true;
        };
        const int mid = (H / 2) * C + C / 2;
        for (int w = 0; w < W; w++) {
            Off o;
            if (list((size_t)(mid - 3 * C - 7) * W + w, o))
                off[w] = o;
        }
        for (size_t x = 0; x < NN; x++) {
            Off o;
            X[x].odd = !(list(x, o) && same(o, off[x % W]));
            odd += X[x].odd;
        }
    }
    leastcost();
    ifstream q(v[2]);
    int nn;
    q >> nn;
    string ln;
    getline(q, ln);
    N.resize(nn);
    long sinks = 0;
    for (auto &n : N) {
        getline(q, ln);
        istringstream is(ln);
        int k;
        is >> n.s >> k;
        string a;
        int t = n.s / W;
        const int sr = t / C, sc = t % C;
        n.r0 = n.r1 = sr;
        n.c0 = n.c1 = sc;
        vector<VI> z(k);
        for (auto &y : z) {
            is >> a;
            char *p = &a[0];
            while (*p) {
                y.push_back(strtol(p, &p, 10));
                if (*p)
                    p++;
            }
            int u = y[0] / W;
            n.r0 = min(n.r0, u / C);
            n.r1 = max(n.r1, u / C);
            n.c0 = min(n.c0, u % C);
            n.c1 = max(n.c1, u % C);
        }
        sort(z.begin(), z.end(), [&](const VI &a, const VI &b) {
            auto d = [&](const VI &x) {
                int u = x[0] / W;
                return abs(u / C - sr) + abs(u % C - sc);
            };
            int x = d(a), y = d(b);
            return x != y ? x < y : a < b;
        });
        n.to.push_back(0);
        for (auto &y : z) {
            for (int i : y)
                n.tg.push_back(i);
            n.to.push_back(n.tg.size());
        }
        n.got.assign(k, -1);
        n.cr.assign(k, 0);
        sinks += k;
        n.key = hilbert((n.r0 + n.r1) / 2, (n.c0 + n.c1) / 2);
    }
    if (getenv("BLOCKF")) {
        ifstream z(getenv("BLOCKF"));
        size_t i;
        long k = 0;
        while (z >> i)
            if (i < NN) {
                X[i].hist = 1e6f;
                k++;
            }
        printf("wires kept out of our reach %ld\n", k);
    }
    printf("%d nets, %ld sinks, %zu wires (%ld at the edge), %d threads\n", nn, sinks, NN, odd,
           nth);
    const double t0 = now();
    if (getenv("CHECK")) {  // timing of a finished routing: CHECK=file.route TIMDIR= TIM= WIRES=
        TM.load(getenv("TIMDIR"), getenv("TIM"), getenv("WIRES"), nth);
        ifstream z(getenv("CHECK"));
        string l;
        size_t i = 0;
        while (getline(z, l)) {
            const char *p = l.c_str();
            char *q;
            int s = strtol(p, &q, 10);
            strtol(q, &q, 10);
            if (i >= N.size() || N[i].s != s) {
                puts("the routing does not belong to the nets");
                return 7;
            }
            for (;;) {
                while (*q == ' ')
                    q++;
                if (!*q)
                    break;
                int a = strtol(q, &q, 10);
                q++;
                int b = strtol(q, &q, 10);
                N[i].e.push_back({a, b});
            }
            i++;
        }
        const double t1 = now();
        TM.run(nth);
        printf("CHECK %s | %s\n", getenv("CHECK"), TM.say().c_str());
        double t2 = now();
        for (int k = 0; k < 20; k++)
            TM.run(nth);
        printf("%.1f ms a timing (wires %.1f, levels %.1f), first %.1f\n", (now() - t2) * 50,
               TM.tw / 21 * 1e3, TM.tl / 21 * 1e3, (t2 - t1) * 1e3);
        if (getenv("CHKOUT")) {
            string d = getenv("CHKOUT");
            FILE *o = fopen((d + "/x_csl").c_str(), "wb");
            fwrite(TM.csl.data(), 4, TM.csl.size(), o);
            fclose(o);
            o = fopen((d + "/x_esl").c_str(), "wb");
            fwrite(TM.esl.data(), 4, TM.esl.size(), o);
            fclose(o);
            o = fopen((d + "/x_wx").c_str(), "wb");
            fwrite(TM.wx.data(), 4, TM.wx.size(), o);
            fclose(o);
        }
        return 0;
    }
    if (getenv("CRIT")) {
        vector<pair<int, int>> id(nn);
        for (int i = 0; i < nn; i++)
            id[i] = {N[i].s, i};
        sort(id.begin(), id.end());
        ifstream z(getenv("CRIT"));
        int a, b;
        float c;
        long hit = 0, miss = 0;
        while (z >> a >> b >> c) {
            auto it = lower_bound(id.begin(), id.end(), make_pair(a, -1));
            bool ok = false;
            if (it != id.end() && it->first == a) {
                Net &n = N[it->second];
                for (int k = 0; k < n.ns(); k++)
                    for (int j = n.to[k]; j < n.to[k + 1]; j++)
                        if (n.tg[j] == b) {
                            n.cr[k] = max(n.cr[k], c);
                            ok = true;
                        }
            }
            ok ? hit++ : miss++;
        }
        printf("urgencies used %ld, not matched %ld\n", hit, miss);
    }
    {
        float a = envf("CRMIN", .05), b = envf("CRBIG", .3);
        for (auto &n : N) {
            const int k = n.ns();
            VI o(k);
            for (int i = 0; i < k; i++)
                o[i] = i;
            stable_sort(o.begin(), o.end(),
                        [&](int x, int y) { return int(n.cr[x] * 5) > int(n.cr[y] * 5); });
            VI tg, to(1, 0);
            vector<float> c;
            for (int i : o) {
                for (int j = n.to[i]; j < n.to[i + 1]; j++)
                    tg.push_back(n.tg[j]);
                to.push_back(tg.size());
                c.push_back(max(n.cr[i], k > 30 ? b : k > 8 ? (a + b) / 2 : a));
            }
            n.tg = tg;
            n.to = to;
            n.cr = c;
        }
    }
    const bool TD = getenv("TIMDIR") != 0;
    if (TD) {
        double z = now();
        TM.load(getenv("TIMDIR"), getenv("TIM"), getenv("WIRES"), nth);
        printf("timing data read in %.2f s\n", now() - z);
    }
    const float TOP = envf("TOP", 6), EX = envf("EX", 1.5), CMAX = envf("CMAX", .95),
                MIXC = envf("MIXC", .5), CB = envf("CRBIG", .3), CM = envf("CRMIN", .05);
    vector<vector<float>> floor_;
    if (TD)
        for (auto &n : N)
            floor_.push_back(vector<float>(n.cr.size(), n.ns() > 30  ? CB
                                                        : n.ns() > 8 ? (CB + CM) / 2
                                                                     : CM));
    vector<VI> csink;  // connection -> the sinks of its net that carry it
    if (TD) {
        csink.resize(TM.NC);
        unordered_map<int, int> m;
        for (size_t i = 0; i < N.size(); i++) {
            Net &n = N[i];
            m.clear();
            for (int k = 0; k < n.ns(); k++)
                for (int j = n.to[k]; j < n.to[k + 1]; j++)
                    m.emplace(n.tg[j], k);
            for (int c : TM.byn[i])
                for (int j = TM.co[c]; j < TM.co[c + 1]; j++) {
                    auto z = m.find(TM.cn[j]);
                    if (z != m.end() && (csink[c].empty() || find(csink[c].begin(), csink[c].end(),
                                                                  z->second) == csink[c].end()))
                        csink[c].push_back(z->second);
                }
        }
    }
    auto relink = [&](int i) {
        static thread_local unordered_map<int, int> m;
        m.clear();
        Net &n = N[i];
        for (int k = 0; k < n.ns(); k++)
            for (int j = n.to[k]; j < n.to[k + 1]; j++)
                m.emplace(n.tg[j], k);
        for (int c : TM.byn[i]) {
            VI &q = csink[c];
            q.clear();
            for (int j = TM.co[c]; j < TM.co[c + 1]; j++) {
                auto z = m.find(TM.cn[j]);
                if (z != m.end() && find(q.begin(), q.end(), z->second) == q.end())
                    q.push_back(z->second);
            }
        }
        floor_[i].assign(n.ns(), n.ns() > 30 ? CB : n.ns() > 8 ? (CB + CM) / 2 : CM);
    };
    auto urg = [&](float mix) {
        const float U = 1 / 1048576.f, ws = TM.worst * U, span = max(TOP - min(ws, 0.f), .5f);
        atomic<int> q(0);
        vector<thread> th;
        for (int k = 0; k < nth; k++)
            th.emplace_back([&] {
                int i;
                vector<float> w;
                while ((i = q.fetch_add(128)) < nn)
                    for (int j = i; j < min(i + 128, nn); j++) {
                        Net &n = N[j];
                        w = floor_[j];
                        for (int c : TM.byn[j]) {
                            const float s = TM.csl[c] * U;
                            if (s > TOP - .3f)
                                continue;
                            const float v = pow((TOP - s) / span, EX) * CMAX;
                            for (int z : csink[c])
                                w[z] = max(w[z], v);
                        }
                        for (int z = 0; z < n.ns(); z++)
                            n.cr[z] = mix * w[z] + (1 - mix) * n.cr[z];
                    }
            });
        for (auto &x : th)
            x.join();
    };
    vector<Th> T(nth);
    for (auto &t : T) {
        t.S = big<St>(NN);
        t.dn = big<float>(NN);
        t.fr.resize(H);
        t.fc.resize(C);
    }

    struct alignas(64) Part {
        mutex m;
        int a = 0, b = 0;
    };

    vector<Part> P(nth);
    VI todo(nn);
    for (int i = 0; i < nn; i++)
        todo[i] = i;
    auto span = [&](int i) {
        return N[i].r1 - N[i].r0 + N[i].c1 - N[i].c0;
    };
    const int LONG_ = (int)envf("LONGNET", 40);
    srand(1);
    for (int it = 1; it <= maxit; it++) {
        const double t1 = now();
        const int use = max(1, min<int>(nth, todo.size() / (int)envf("MINPART", 12)));
        // the long ones first, one after another from a common list; the others by place, in parts
        // of about the same effort
        auto mid = stable_partition(todo.begin(), todo.end(),
                                    [&](int i) { return it == 1 && span(i) > LONG_; });
        const int nl = mid - todo.begin();
        sort(todo.begin(), mid, [&](int a, int b) { return span(a) > span(b); });
        sort(mid, todo.end(),
             [&](int a, int b) { return N[a].key != N[b].key ? N[a].key < N[b].key : a < b; });
        {
            double sum = 0;
            auto wt = [&](int i) {
                return it == 1 || N[i].cost == 0 ? (4. + span(i)) * N[i].ns() : N[i].cost;
            };
            for (size_t i = nl; i < todo.size(); i++)
                sum += wt(todo[i]);
            double z = 0;
            int k = 0;
            for (auto &p : P)
                p.a = p.b = todo.size();
            P[0].a = nl;
            for (size_t i = nl; i < todo.size(); i++) {
                while (k < use - 1 && z >= sum * (k + 1) / use) {
                    P[k].b = i;
                    P[++k].a = i;
                }
                z += wt(todo[i]);
            }
            P[k].b = todo.size();
        }
        atomic<int> lg(0);
        vector<thread> th;
        for (int k = 0; k < use; k++)
            th.emplace_back([&, k] {
                Th &t = T[k];
                const double b0 = now();
                auto one = [&](int i) {
                    long p = t.pops;
                    route(N[i], t);
                    N[i].cost = t.pops - p + 20;
                };
                int i;
                while ((i = lg++) < nl)
                    one(todo[i]);
                for (;;) {
                    int j = -1;
                    {
                        lock_guard<mutex> g(P[k].m);
                        if (P[k].a < P[k].b)
                            j = P[k].a++;
                    }
                    if (j >= 0) {
                        one(todo[j]);
                        continue;
                    }
                    int bst = -1, len = 0;
                    for (int o = 0; o < use; o++) {
                        int l = P[o].b - P[o].a;
                        if (o != k && l > len) {
                            len = l;
                            bst = o;
                        }
                    }
                    if (bst < 0)
                        break;
                    int a, b;
                    {
                        lock_guard<mutex> g(P[bst].m);
                        a = P[bst].a;
                        b = P[bst].b;
                        if (a >= b)
                            continue;
                        a = a + (b - a) / 2;
                        P[bst].b = a;
                    }
                    lock_guard<mutex> g(P[k].m);
                    P[k].a = a;
                    P[k].b = b;
                }
                t.busy += now() - b0;
            });
        for (auto &x : th)
            x.join();
        const double t2 = now();
        // count what is shared, make it dearer, choose what goes again
        vector<long> ov(nth, 0), us(nth, 0), bd(nth, 0);
        vector<VI> nx(nth);
        vector<thread> t3;
        for (int k = 0; k < nth; k++)
            t3.emplace_back([&, k] {
                for (size_t x = NN * k / nth, e = NN * (k + 1) / nth; x < e; x++) {
                    int o = X[x].occ.load(memory_order_relaxed);
                    us[k] += o > 0;
                    WIN[x].store(0, memory_order_relaxed);
                    if (o > 1) {
                        ov[k]++;
                        X[x].hist += .35f * base[x % W] * (o - 1) * (1 + max(0, it - 10) * .5f);
                    }
                }
            });
        for (auto &x : t3)
            x.join();
        t3.clear();
        for (int k = 0; k < nth; k++)
            t3.emplace_back([&, k] {
                for (size_t i = (size_t)nn * k / nth, e = (size_t)nn * (k + 1) / nth; i < e; i++) {
                    bool b = false;
                    for (int g : N[i].got)
                        if (g < 0) {
                            b = true;
                            bd[k]++;
                        }
                    if (!b)
                        for (auto &y : N[i].e)
                            if (X[y.second].occ.load(memory_order_relaxed) > 1) {
                                b = true;
                                break;
                            }
                    if (b)
                        nx[k].push_back(i);
                }
            });
        for (auto &x : t3)
            x.join();
        {
            static const int WI = (int)envf("WINTURNS", 0);
            WINNER = it <= WI;
            if (WINNER) {
                atomic<int> q(0);
                VI L;
                for (auto &z : nx)
                    L.insert(L.end(), z.begin(), z.end());
                vector<thread> t4;
                for (int k = 0; k < nth; k++)
                    t4.emplace_back([&, k] {
                        int i;
                        while ((i = q.fetch_add(32)) < (int)L.size())
                            for (int j = i; j < min<int>(i + 32, L.size()); j++)
                                claims(L[j], T[k]);
                    });
                for (auto &x : t4)
                    x.join();
            }
        }
        long over = 0, used = 0, bad = 0, ex = 0;
        const size_t did = todo.size();
        todo.clear();
        for (int k = 0; k < nth; k++) {
            over += ov[k];
            used += us[k];
            bad += bd[k];
            ex += T[k].pops;
            todo.insert(todo.end(), nx[k].begin(), nx[k].end());
        }
        if (it < 12 || it % 10 == 0 || todo.empty())
            printf("turn %d: routed %zu nets in %.2f s | wires shared %ld, sinks not reached %ld, "
                   "nets to redo %zu | wires used %ld | %.1f s, %ldM steps\n",
                   it, did, now() - t1, over, bad, todo.size(), used, now() - t0, ex / 1000000);
        if (prof) {
            double b = 0;
            for (auto &t : T) {
                b += t.busy;
                t.busy = 0;
            }
            printf("PROF   threads %d, route %.3f s, busy %.0f%%, count and choose %.3f s\n", use,
                   t2 - t1, 100 * b / ((t2 - t1) * use), now() - t2);
        }
        fflush(stdout);
        if (TD && bad == 0) {
            TM.run(nth);
            static const int TT = (int)envf("TTURNS", 30);
            static const float NEARW = envf("NEARW", .4), SLOWT = envf("SLOWT", 8);
            if (it <= TT)
                urg(MIXC);
            if (it < 12 || todo.empty())
                printf("   timing: %s\n", TM.say().c_str());
            if (it <= SLOWT && todo.size()) {
                vector<char> in(nn, 0);
                for (int i : todo)
                    in[i] = 1;
                const int lim_ = TM.worst + (int)(NEARW * 1048576);
                int m = 0;
                for (int i = 0; i < nn; i++)
                    if (!in[i])
                        for (int c : TM.byn[i])
                            if (TM.csl[c] < lim_) {
                                todo.push_back(i);
                                m++;
                                break;
                            }
            }
        }
        if (todo.empty())
            break;
        {
            static const int WT = (int)envf("WHOLETURNS", 0);
            static const float WC = envf("WHOLECRIT", 9);
            for (int i : todo) {
                if (it <= WT)
                    N[i].whole = true;
                else if (WC < 2)
                    for (float x : N[i].cr)
                        if (x >= WC) {
                            N[i].whole = true;
                            break;
                        }
            }
        }
        // the end: nets that keep sharing are taken up whole; if that does not help either, the
        // nets on the wires round the shared place are taken up with them
        {
            const int S1 = (int)envf("STUCK", 4);
            if (todo.size() < 60)
                for (int i : todo)
                    if (++N[i].stuck >= S1)
                        N[i].whole = true;
            if ((int)todo.size() < 60) {
                vector<char> hot;
                for (int i : todo)
                    if (N[i].stuck >= 2 * S1)
                        for (auto &y : N[i].e)
                            if (X[y.second].occ.load() > 1) {
                                if (hot.empty())
                                    hot.assign(H * C, 0);
                                const int u = y.second / W;
                                for (int dr = -1; dr <= 1; dr++)
                                    for (int dc = -1; dc <= 1; dc++) {
                                        int r = u / C + dr, c = u % C + dc;
                                        if (r >= 0 && r < H && c >= 0 && c < C)
                                            hot[r * C + c] = 1;
                                    }
                            }
                if (!hot.empty()) {
                    vector<char> in(nn, 0);
                    for (int i : todo)
                        in[i] = 1;
                    int more = 0;
                    for (int i = 0; i < nn; i++)
                        if (!in[i] && N[i].ns() < 200) {
                            bool z = false;
                            for (auto &y : N[i].e)
                                if (hot[y.second / W]) {
                                    z = true;
                                    break;
                                }
                            if (z) {
                                N[i].whole = true;
                                todo.push_back(i);
                                more++;
                            }
                        }
                    for (int i : todo)
                        N[i].stuck = 0;
                    printf("   the end: %d neighbours taken up as well\n", more);
                }
            }
        }
        static int same = 0;
        static long last = -1;
        same = (over == 0 && bad == last) ? same + 1 : 0;
        last = bad;
        if (same > 5) {
            puts("no wire shared, but some sinks cannot be reached");
            break;
        }
        if (now() - t0 > lim) {
            puts("time is up");
            break;
        }
        pres = min(pres * 1.45f, 60.f);
    }
    // ---- the slowest paths one by one: their nets by the fastest way, the others make room; kept
    // only if the whole circuit gets faster
    if (TD && todo.empty() && envf("ECO", 0) > 0) {
        const double es = now(), lim2 = envf("ECO", 0);
        double lastp = es;
        ECO = true;
        WHOLE = false;
        TM.TAU = envf("TAU", .1);
        TM.run(nth);
        TM.incinit();
        for (int i = 0; i < nn; i++)
            for (auto &x : N[i].e)
                OWN[x.second] = i;
        const float HD = envf("HDEC", .2);
        for (size_t x = 0; x < NN; x++)
            if (X[x].hist < 9e5f)
                X[x].hist *= HD;
        printf("ECO start: %s\n", TM.say().c_str());
        Th &t = T[0];
        mt19937 rg((unsigned)envf("SEED", 1));
        auto rnd = [&] {
            return rg() / 4294967296.f;
        };
        long tr = 0, okk = 0, unl = 0, worse = 0;
        VI act, foc, P, L;
        vector<char> in(nn, 0);

        struct Old {
            int i;
            VI got;
            vector<pair<int, int>> e;
            vector<float> cr;
            VI tg, to;
            int s;
        };

        vector<Old> old;
        const float PM = getenv("MV") ? envf("PMOVE", .5) : 0;
        if (getenv("MV")) {
            MV.load(getenv("MV"), TM);
            MV.sources();
        }
        long mt = 0, mk = 0, mp = 0;
        VI mnode, mend;

        struct Mvd {
            int u, t, s;
        };

        Mvd mv{-1, 0, 0};
        vector<char> isfoc(nn, 0);
        const float U = 1 / 1048576.f;
        VI order;
        bool fresh = true;
        vector<pair<float, int>> wl;
        auto add = [&](int i) {
            if (in[i])
                return;
            in[i] = 1;
            act.push_back(i);
            const Net &n = N[i];
            if (mv.u >= 0)
                old.push_back({i, n.got, n.e, n.cr, n.tg, n.to, n.s});
            else
                old.push_back({i, n.got, n.e, n.cr, VI(), VI(), n.s});
        };
        auto claimw = [&](int i) {
            for (auto &x : N[i].e)
                OWN[x.second] = i;
        };
        while (now() - es < lim2) {
            tr++;
            if (fresh) {
                TM.levels();
                urg(1);
                TM.follow();
                wl.clear();
                for (int e = 0; e < TM.NE; e++)
                    if (TM.esc[e] > 0)
                        wl.push_back({-TM.esc[e], e});
                const size_t k = min<size_t>(wl.size(), 200);
                partial_sort(wl.begin(), wl.begin() + k, wl.end());
                wl.resize(k);
                fresh = false;
            }
            const int e = wl[(int)(wl.size() * powf(rnd(), 3))].second;
            TM.path(e, P);
            foc.clear();
            act.clear();
            old.clear();
            mv.u = -1;
            const float take = .25f + .75f * rnd();
            const float hc = .9f + .095f * rnd();
            if (PM > 0 &&
                rnd() < PM) {  // a cell of the slow path goes nearer to its neighbours on the path
                float sum = 0;
                for (int c : P)
                    if (TM.cnet[c] >= 0)
                        sum += TM.wx[c];
                float r = rnd() * sum;
                int at = -1;
                for (size_t j = 0; j < P.size(); j++)
                    if (TM.cnet[P[j]] >= 0) {
                        r -= TM.wx[P[j]];
                        if (r <= 0) {
                            at = j;
                            break;
                        }
                    }
                if (at < 0)
                    continue;
                const int c = P[at], a = TM.nc[TM.csrc[c]], b = TM.ccell[c];
                int x = rnd() < .5f ? a : b;
                if (MV.cu[x] < 0)
                    x = x == a ? b : a;
                if (MV.cu[x] < 0)
                    continue;
                const int u = MV.cu[x];
                // before and after it on the path
                int p = -1, q = -1;
                if (x == a) {
                    q = b;
                    if (at + 1 < (int)P.size())
                        p = TM.nc[TM.csrc[P[at + 1]]];
                } else {
                    p = a;
                    if (at > 0)
                        q = TM.ccell[P[at - 1]];
                }
                while (p >= 0 && MV.cu[p] == u)
                    p = -1;
                if (q >= 0 && MV.cu[q] == u)
                    q = at > 1 ? TM.ccell[P[at - 2]] : -1;
                if (p < 0)
                    p = x;
                if (q < 0)
                    q = x;
                const float z = rnd();
                int ty = (int)lrintf(TM.py[p] + z * (TM.py[q] - TM.py[p])),
                    tx = (int)lrintf(TM.px[p] + rnd() * .0f + z * (TM.px[q] - TM.px[p]));
                if (rnd() < .35f) {
                    ty = TM.py[x];
                    tx = TM.px[x];
                }
                const int R = 1 + (int)(6 * rnd() * rnd());
                mp++;
                const int t0 = Mover::tl(x, TM);
                int bt = -1, bs = 0;
                float bg = 1e9f;
                const VI &cs = MV.ccon[MV.ul[u] >= 0 ? MV.ul[u] : MV.uf[u]];
                const int o = MV.uf[u] >= 0 ? MV.uf[u] : MV.ul[u];
                // worst slack to be expected at (y,x) from the straight distance, for all
                // connections of the unit
                auto guess = [&](int uu, int y, int xx) -> float {
                    float g = 9;
                    for (int cc : {MV.ul[uu], MV.uf[uu]})
                        if (cc >= 0) {
                            for (int k : MV.ccon[cc])
                                if (TM.cnet[k] >= 0 && TM.csl[k] < Timer::BIG) {
                                    int s = TM.nc[TM.csrc[k]];
                                    float d = abs(TM.py[s] - y) + abs(TM.px[s] - xx) -
                                              abs(TM.py[s] - TM.py[cc]) - abs(TM.px[s] - TM.px[cc]);
                                    g = min(g, TM.csl[k] * U - .036f * d);
                                }
                            for (int m : MV.cnode[cc])
                                for (int k = TM.c0[m]; k < TM.c0[m + 1]; k++)
                                    if (TM.cnet[k] >= 0 && TM.csl[k] < Timer::BIG) {
                                        int s = TM.ccell[k];
                                        if (MV.cu[s] == uu)
                                            continue;
                                        float d = abs(TM.py[s] - y) + abs(TM.px[s] - xx) -
                                                  abs(TM.py[s] - TM.py[cc]) -
                                                  abs(TM.px[s] - TM.px[cc]);
                                        g = min(g, TM.csl[k] * U - .036f * d);
                                    }
                        }
                    return g;
                };
                const float g0 = guess(u, TM.py[x], TM.px[x]);
                (void)cs;
                (void)o;
                for (int k = 0; k < 24; k++) {
                    const int y = ty + (int)((2 * rnd() - 1) * (R + 1)),
                              xx = tx + (int)((2 * rnd() - 1) * (R + 1));
                    if (y < 1 || y > H || xx < 1 || xx > C)
                        continue;
                    const int tt_ = (y - 1) * C + xx - 1, s = rg() & 7;
                    const int v = MV.slot[(size_t)tt_ * 8 + s];
                    if (v == -2 || v == u || !MV.may(u, v, tt_, s, TM))
                        continue;
                    float g = guess(u, y, xx);
                    if (v >= 0)
                        g = min(g, guess(v, TM.py[x], TM.px[x]) - .05f);
                    g += .02f * rnd();
                    if (bt < 0 || g > bg || false) {
                        bt = tt_;
                        bs = s;
                        bg = g;
                    }
                }
                if (bt < 0 || (bg < g0 + .01f && rnd() < .9f))
                    continue;
                const int v = MV.slot[(size_t)bt * 8 + bs];
                mt++;
                mv = {u, t0, TM.ps[x]};
                mnode.clear();
                mend.clear();
                VI L2;
                for (int uu : {u, v})
                    if (uu >= 0)
                        for (int cc : {MV.ul[uu], MV.uf[uu]})
                            if (cc >= 0) {
                                for (int i : MV.cnets[cc])
                                    add(i);
                                mnode.insert(mnode.end(), MV.cnode[cc].begin(), MV.cnode[cc].end());
                                mend.insert(mend.end(), MV.cends[cc].begin(), MV.cends[cc].end());
                            }
                MV.swapto(u, bt, bs, TM);
                for (int i : act) {
                    MV.renet(i, TM);
                    relink(i);
                }
                const float lo = TM.csl[P[0]] * U + .6f;
                foc = act;
                for (int i : foc) {
                    for (int cc : TM.byn[i])
                        if (TM.csl[cc] * U < lo)
                            for (int z2 : csink[cc])
                                N[i].cr[z2] = max(N[i].cr[z2], hc);
                }
                sort(foc.begin(), foc.end(), [&](int i, int j) {
                    float a_ = 0, b_ = 0;
                    for (float q_ : N[i].cr)
                        a_ = max(a_, q_);
                    for (float q_ : N[j].cr)
                        b_ = max(b_, q_);
                    return a_ != b_ ? a_ > b_ : i < j;
                });
            } else
                for (int c : P)
                    if (TM.cnet[c] >= 0 && rnd() < take) {
                        const int i = TM.cnet[c];
                        add(i);
                        if (find(foc.begin(), foc.end(), i) == foc.end())
                            foc.push_back(i);
                        for (int z : csink[c])
                            N[i].cr[z] = max(N[i].cr[z], hc);
                    }
            if (foc.empty())
                continue;
            t.hit.clear();
            pres = 1.5f + 3 * rnd();
            bool good = true;
            for (int i : foc) {
                if (mv.u < 0)
                    N[i].whole = true;
                N[i].grow = 0;
                route(N[i], t);
            }
            for (int k = 0;; k++) {  // who shares now?
                for (int i : t.hit)
                    add(i);
                t.hit.clear();
                L.clear();
                bool any = false;
                for (int i : act) {
                    bool b = false;
                    for (int g : N[i].got)
                        if (g < 0)
                            good = false;
                    for (auto &x : N[i].e)
                        if (X[x.second].occ.load(memory_order_relaxed) > 1) {
                            b = true;
                            if (k > 2 && X[x.second].hist < 9e5f)
                                X[x.second].hist += .2f;
                        }
                    if (b) {
                        any = true;
                        L.push_back(i);
                    }
                }
                if (!good || !any)
                    break;
                if (k > 14 || act.size() > 400) {
                    good = false;
                    break;
                }
                const bool ff = k < 5;
                VI M;
                for (int i : L)
                    if (!(ff && find(foc.begin(), foc.end(), i) != foc.end()))
                        M.push_back(i);
                if (M.empty()) {
                    M = L;
                    for (int i : M)
                        for (float &q : N[i].cr)
                            q = min(q, .93f - .04f * k);
                }
                for (int i : M)
                    route(N[i], t);
                pres *= 1.6f;
            }
            bool keep = false;
            if (good) {
                for (int i : act)
                    claimw(i);
                const double b = TM.score,
                             a = mv.u >= 0 ? TM.change(act, &mnode, &mend) : TM.change(act);
                keep = a < b;
                if (keep && mv.u >= 0)
                    mk++;
                if (!keep) {
                    TM.back();
                    worse++;
                }
            } else
                unl++;
            if (keep) {
                okk++;
                fresh = true;
            } else {
                for (auto &o : old)
                    for (auto &x : N[o.i].e)
                        X[x.second].occ.fetch_sub(1, memory_order_relaxed);
                if (mv.u >= 0)
                    MV.swapto(mv.u, mv.t, mv.s, TM);
                for (auto &o : old) {
                    Net &n = N[o.i];
                    n.e.swap(o.e);
                    n.got.swap(o.got);
                    n.cr.swap(o.cr);
                    n.grow = 0;
                    n.whole = false;
                    if (mv.u >= 0 && o.to.size()) {
                        n.tg.swap(o.tg);
                        n.to.swap(o.to);
                        n.s = o.s;
                        relink(o.i);
                    }
                    for (auto &x : n.e) {
                        X[x.second].occ.fetch_add(1, memory_order_relaxed);
                        OWN[x.second] = o.i;
                    }
                }
            }
            for (int i : act)
                in[i] = 0;
            if (now() - lastp > envf("ECOSAY", 10)) {
                lastp = now();
                if (fresh)
                    TM.levels();
                printf("ECO %.0f s: tries %ld, kept %ld (moves %ld of %ld), no room %ld, not "
                       "better %ld | %s\n",
                       now() - es, tr, okk, mk, mt, unl, worse, TM.say().c_str());
                fflush(stdout);
            }
        }
        if (getenv(
                "SHOW")) {  // the slowest paths: every connection now, and alone on an empty chip
            auto alone = [&](int c) -> float {
                const int i = TM.cnet[c];
                Net m;
                Net &n = N[i];
                m.s = n.s;
                int k = csink[c][0];
                for (int z : csink[c])
                    if (TM.pick[c] >= 0 && n.got[z] == TM.cn[TM.pick[c]])
                        k = z;
                for (int j = n.to[k]; j < n.to[k + 1]; j++)
                    m.tg.push_back(n.tg[j]);
                m.to = {0, (int)m.tg.size()};
                m.got = {-1};
                m.cr = {.99f};
                m.r0 = n.r0;
                m.r1 = n.r1;
                m.c0 = n.c0;
                m.c1 = n.c1;
                const float p0 = pres;
                pres = 0;
                ECO = false;
                route(m, T[1 % nth]);
                ECO = true;
                pres = p0;
                Timer::RF d{0, 0};
                for (auto &x : m.e) {
                    auto v = TM.at(x.first, x.second / W, 1);
                    d.r += v.r;
                    d.f += v.f;
                    X[x.second].occ.fetch_sub(1);
                }
                return d.r + TM.cx[c] * U;
            };
            TM.levels();
            vector<pair<int, int>> z;
            for (int e = 0; e < TM.NE; e++)
                if (TM.esc[e] > 0)
                    z.push_back({-(int)(1000 * log(TM.esc[e])), e});
            sort(z.begin(), z.end());
            for (int q = 0; q < min<int>(4, z.size()); q++) {
                TM.path(z[q].second, P);
                printf("path %d, slack %.3f, end cell %d:", q, TM.csl[P[0]] * U,
                       TM.ecell[z[q].second]);
                for (size_t j = P.size(); j--;) {
                    int c = P[j], a = TM.nc[TM.csrc[c]], b = TM.ccell[c];
                    if (TM.cnet[c] < 0)
                        printf(" [%.2f]", TM.wx[c] * U);
                    else
                        printf(" (%d,%d)>(%d,%d) %.2f/%.2f f%d", TM.py[a], TM.px[a], TM.py[b],
                               TM.px[b], TM.wx[c] * U, alone(c), N[TM.cnet[c]].ns());
                }
                puts("");
            }
        }
        if (MV.on && getenv("MVOUT")) {
            FILE *q = fopen(getenv("MVOUT"), "w");
            for (int c = 0; c < MV.NCL; c++)
                if (MV.cu[c] >= 0)
                    fprintf(q, "%d %d %d %d\n", c, TM.py[c], TM.px[c], TM.ps[c]);
            fclose(q);
            q = fopen((string(getenv("MVOUT")) + ".net").c_str(), "w");
            fprintf(q, "%d\n", nn);
            for (auto &n : N) {
                fprintf(q, "%d %d", n.s, n.ns());
                for (int k = 0; k < n.ns(); k++)
                    for (int j = n.to[k]; j < n.to[k + 1]; j++)
                        fprintf(q, "%c%d", j == n.to[k] ? ' ' : '|', n.tg[j]);
                fputs("\n", q);
            }
            fclose(q);
        }
        TM.levels();
        printf("ECO %.0f s: tries %ld, kept %ld, no room %ld, not better %ld, cells worked out per "
               "try %.0f\n   timing: %s\n",
               now() - es, tr, okk, unl, worse, TM.touched / (double)max(1L, tr), TM.say().c_str());
        double sc = TM.score;
        TM.run(nth);
        TM.rescore();
        long sh = 0;
        for (size_t x = 0; x < NN; x++)
            sh += X[x].occ.load() > 1;
        printf("whole timing again: %s, score %.6g and %.6g, wires shared %ld\n", TM.say().c_str(),
               sc, TM.score, sh);
    }
    FILE *o = fopen(v[3], "w");
    vector<long> uk(W, 0);
    for (auto &n : N) {
        fprintf(o, "%d %zu", n.s, n.e.size());
        for (auto &e : n.e) {
            fprintf(o, " %d>%d", e.first, e.second);
            uk[e.second % W]++;
        }
        fputs("\n", o);
    }
    fclose(o);
    long k1 = 0, k2 = 0, k8 = 0, kx = 0;
    for (int w = 0; w < ND; w++) {
        int k = kindReach(nm[w]);
        if (k == 1 || nm[w].substr(0, 2) == "SN" || nm[w].substr(0, 2) == "EW")
            k1 += uk[w];
        else if (k == 2)
            k2 += uk[w];
        else if (k == 8)
            k8 += uk[w];
        else if (nm[w][0] == 'X')
            kx += uk[w];
    }
    printf("wires used by kind: 1-tile %ld 2-tile %ld 8-tile %ld in-tile %ld\nwhole run %.2f s\n",
           k1, k2, k8, kx, now() - tb);
}
