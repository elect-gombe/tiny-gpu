// gsim.cpp FILE.sim SEEDS CYCLES [PERIOD_ps CORNER] : the synthesized circuit (side A) and the one
// put together from our wires (side B), side by side.
// every run starts from a random state of all registers and memories; after each clock edge every
// register, block output and memory write is compared.
// with PERIOD: side B runs with real delays (events in ps), clock arrival and all; compared with
// the delay-free side A; set-up and hold windows watched. CORNER 0 slow, 1 fast
// FILE.sim comes from gnet.py (side B: our wires, the tables of the netlist) or from fsgnet.py
// (side B: wires, tables and register kinds as read from the bitstream). Which of the two it is
// shows in the file itself, see loadLut.
// gsim.cpp FILE.sim T VECTORS : the cell models alone, against what celltest.py got from Gowin's
//
// environment
//   NETS=n   only n random states: every net and every next value compared
//   ROOT=1   show the first cells that differ although their inputs agree
//   MUT=k    a wrong wire put in on purpose
//   SKEW=k   a late clock put in on purpose
//   DBG=n    show what arrives late
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <cstdint>
#include <array>
#include <vector>
#include <string>
#include <algorithm>
#include <map>
#include <random>
using namespace std;
typedef unsigned char u8;
typedef uint64_t u64;
typedef __int128 i128;

// source (net*2+inverted) on side A and B; delay slow rise, fall, fast rise, fall
struct Pin {
    int s[2];
    int d[4];
};

struct Arc {
    int in, d[4];
};

struct Out {
    int net;
    int ck[4];
    vector<Arc> a;
};

struct Su {
    int v[4];
};  // set-up rise, fall, hold rise, fall

struct Port {
    int w, rd, bs, dom, cs, cf;
};

// init, init2: a table as side A and as side B has it; p[0] of a register: bit 0 its set/reset
// value on side A, bit 1 on side B; st: first state byte
struct Cell {
    char k;
    int p[10];
    u64 init, init2;
    int dom, cs, cf;
    vector<Pin> in;
    vector<Out> out;
    vector<Su> su;
    Port pt[2];
    vector<pair<int, array<u64, 4>>> ini;
    int st, ns;
};

vector<Cell> C;
int nn;
vector<string> nm;
FILE *f;

int gi() {
    int x;
    if (fscanf(f, "%d", &x) != 1) {
        printf("read error\n");
        exit(1);
    }
    return x;
}

Pin gp() {
    Pin p;
    p.s[0] = gi();
    p.s[1] = gi();
    for (int k = 0; k < 4; k++)
        p.d[k] = gi();
    return p;
}

Su gs() {
    Su s;
    for (int k = 0; k < 4; k++)
        s.v[k] = gi();
    return s;
}

void arcs(Out &o) {
    char t[4];
    if (fscanf(f, "%3s", t) != 1 || t[0] != 'A') {
        printf("no arcs\n");
        exit(1);
    }
    int n = gi();
    while (n--) {
        Arc a;
        a.in = gi();
        for (int k = 0; k < 4; k++)
            a.d[k] = gi();
        o.a.push_back(a);
    }
}

void ck(Out &o) {
    for (int k = 0; k < 4; k++)
        o.ck[k] = gi();
}

int nst = 0;
int tables = 0;  // tables a LUT has in this file: 1 (the same on both sides) or 2

// "k INIT [INIT_B] net, k pins of 6 numbers, arcs": the count of numbers before the arcs' "A" tells
// whether there is a second table
void loadLut(Cell &c) {
    c.p[0] = gi();
    vector<long long> v;
    char t[32];
    while (fscanf(f, "%31s", t) == 1 && t[0] != 'A')
        v.push_back(atoll(t));
    ungetc('A', f);
    const int n = (int)v.size() - 1 - 6 * c.p[0];
    if ((n != 1 && n != 2) || (tables && tables != n)) {
        printf("a LUT with %d tables, others with %d\n", n, tables);
        exit(1);
    }
    tables = n;
    c.init = v[0];
    c.init2 = v[n - 1];
    c.out.resize(1);
    c.out[0].net = (int)v[n];
    const long long *p = v.data() + n + 1;
    for (int k = 0; k < c.p[0]; k++, p += 6)
        c.in.push_back(Pin{{(int)p[0], (int)p[1]}, {(int)p[2], (int)p[3], (int)p[4], (int)p[5]}});
    arcs(c.out[0]);
}

void load(const char *fn) {
    f = fopen(fn, "r");
    int nc = gi();
    nn = gi();
    C.resize(nc);
    for (auto &c : C) {
        char t[8];
        if (fscanf(f, "%7s", t) != 1)
            exit(1);
        c.k = t[0];
        c.st = nst;
        c.ns = 0;
        c.init = 0;
        if (c.k == 'L') {
            loadLut(c);
        } else if (c.k == 'A') {
            c.p[0] = gi();
            c.out.resize(2);
            c.out[0].net = gi();
            c.out[1].net = gi();
            for (int k = 0; k < 4; k++)
                c.in.push_back(gp());
            arcs(c.out[0]);
            arcs(c.out[1]);
        } else if (c.k == 'M') {
            c.out.resize(1);
            c.out[0].net = gi();
            for (int k = 0; k < 3; k++)
                c.in.push_back(gp());
            arcs(c.out[0]);
        } else if (c.k == 'F') {
            c.p[0] = gi();
            c.out.resize(1);
            c.out[0].net = gi();
            c.dom = gi();
            c.cs = gi();
            c.cf = gi();
            ck(c.out[0]);
            for (int k = 0; k < 3; k++)
                c.in.push_back(gp());
            for (int k = 0; k < 3; k++)
                c.su.push_back(gs());
            c.ns = 1;
        } else if (c.k == 'R') {
            int w = c.p[0] = gi();
            c.out.resize(w);
            for (auto &o : c.out)
                o.net = gi();
            c.dom = gi();
            c.cs = gi();
            c.cf = gi();
            for (int k = 0; k < 9 + w; k++)
                c.in.push_back(gp());
            for (int k = 0; k < 4; k++)
                c.su.push_back(Su{{-99999, -99999, -99999, -99999}});
            for (int k = 0; k < 5 + w; k++)
                c.su.push_back(gs());
            for (auto &o : c.out)
                arcs(o);
            for (auto &o : c.out)
                for (int k = 0; k < 4; k++)
                    o.ck[k] = 500;
            c.ns = 16 * w;
        } else if (c.k == 'B') {
            int nb = c.p[0] = gi();
            c.p[1] = gi();
            c.out.resize(2 * nb);
            for (int q = 0; q < 2; q++) {
                Port &p = c.pt[q];
                p.w = gi();
                p.rd = gi();
                p.bs = gi();
                p.dom = gi();
                p.cs = gi();
                p.cf = gi();
                int k4[4];
                for (int &z : k4)
                    z = gi();
                for (int k = 0; k < nb; k++) {
                    c.out[q * nb + k].net = gi();
                    memcpy(c.out[q * nb + k].ck, k4, 16);
                }
                for (int k = 0; k < 21 + nb; k++)
                    c.in.push_back(gp());
                for (int k = 0; k < 21 + nb; k++)
                    c.su.push_back(gs());
            }
            char z[4];
            if (fscanf(f, "%3s", z) != 1)
                exit(1);
            int n = gi();
            while (n--) {
                int a = gi();
                char h[80];
                if (fscanf(f, "%79s", h) != 1)
                    exit(1);
                array<u64, 4> v;
                for (int k = 0; k < 4; k++) {
                    char q[17];
                    memcpy(q, h + 48 - 16 * k, 16);
                    q[16] = 0;
                    v[k] = strtoull(q, 0, 16);
                }
                c.ini.push_back({a, v});
            }
            // memory, then per port the plain and the second output register
            c.ns = (nb == 18 ? 18432 : 16384) + 4 * nb;
        } else if (c.k == 'X') {
            for (int k = 0; k < 9; k++)
                c.p[k] = gi();
            c.dom = gi();
            c.cs = gi();
            c.cf = gi();
            int no = gi();
            c.out.resize(no);
            for (auto &o : c.out)
                o.net = gi();
            int ni = gi();
            for (int k = 0; k < ni; k++)
                c.in.push_back(gp());
            for (int k = 0; k < ni; k++)
                c.su.push_back(gs());
            for (auto &o : c.out) {
                char z[4];
                if (fscanf(f, "%3s", z) != 1)
                    exit(1);
                ck(o);
                arcs(o);
            }
            c.ns = 27 + 36 + 63 + 63;
        } else if (c.k == 'I' || c.k == 'P') {
            c.out.resize(1);
            c.out[0].net = gi();
        }
        nst += c.ns;
    }
    if (tables != 2)
        for (auto &c : C)
            if (c.k == 'F')
                c.p[0] *= 3;
}

static inline u64 msk(int n) {
    return n >= 64 ? ~0ull : (1ull << n) - 1;
}

static inline int64_t sx(u64 v, int n) {
    return (int64_t)(v << (64 - n)) >> (64 - n);
}

// what a cell puts out, from its input values and its state
struct DspV {
    u64 dout;
    u64 soa;
};

template <class G>
DspV dsp(const Cell &c, G in, const u8 *s) {
    const int *p = c.p;
    int kd = p[0], na = kd == 2 ? 12 : 27,
        nb = kd == 0   ? 18
             : kd == 1 ? 36
                       : 12,
        no = kd == 0   ? 48
             : kd == 1 ? 63
                       : 24;
    u64 a = 0, b = 0, cc = 0, cas = 0;
    if (p[1])
        for (int k = 0; k < na; k++)
            a |= (u64)s[k] << k;
    else {
        int o = p[5] ? na + nb + 48 : 0;
        for (int k = 0; k < na; k++)
            a |= (u64)in(o + k) << k;
    }
    if (p[2])
        for (int k = 0; k < nb; k++)
            b |= (u64)s[27 + k] << k;
    else
        for (int k = 0; k < nb; k++)
            b |= (u64)in(na + k) << k;
    i128 m = (i128)sx(a, na) * sx(b, nb);
    u64 r = (u64)m;
    if (p[3]) {
        r = 0;
        for (int k = 0; k < 63; k++)
            r |= (u64)s[63 + k] << k;
        r = (u64)sx(r, 63);
    }
    if (kd == 0) {
        if (p[6])
            for (int k = 0; k < 48; k++)
                cc |= (u64)in(na + nb + k) << k;
        if (p[7])
            for (int k = 0; k < 48; k++)
                cas |= (u64)in(na + nb + 48 + 27 + k) << k;
        r = (p[8] ? 0 - r : r) + cc + cas;
    }
    if (p[4]) {
        r = 0;
        for (int k = 0; k < 63; k++)
            r |= (u64)s[126 + k] << k;
    }
    return {r & msk(no), a & msk(27)};
}

template <class G>
void dspclk(const Cell &c, G in, const u8 *s, u8 *t) {  // next state
    const int *p = c.p;
    int kd = p[0], na = kd == 2 ? 12 : 27,
        nb = kd == 0   ? 18
             : kd == 1 ? 36
                       : 12,
        n = (int)c.in.size();
    bool ce = in(n - 2), rs = in(n - 1);
    memcpy(t, s, c.ns);
    if (rs) {
        memset(t, 0, c.ns);
        return;
    }
    if (!ce)
        return;
    int o = p[5] ? na + nb + 48 : 0;
    if (p[1])
        for (int k = 0; k < na; k++)
            t[k] = in(o + k);
    if (p[2])
        for (int k = 0; k < nb; k++)
            t[27 + k] = in(na + k);
    if (p[3]) {
        Cell q;
        memcpy(q.p, c.p, sizeof q.p);
        q.p[3] = q.p[4] = q.p[6] = q.p[7] = q.p[8] = 0;
        DspV v = dsp(q, in, s);
        u64 r = v.dout;
        if (kd == 0)
            r = (u64)sx(r, 48);
        for (int k = 0; k < 63; k++)
            t[63 + k] = r >> k & 1;
    }
    if (p[4]) {
        Cell q;
        memcpy(q.p, c.p, sizeof q.p);
        q.p[4] = 0;
        u64 r = dsp(q, in, s).dout;
        for (int k = 0; k < 63; k++)
            t[126 + k] = r >> k & 1;
    }
}

static inline int sh(int w) {
    return w >= 16 ? 4 : w == 8 || w == 9 ? 3 : w == 4 ? 2 : w == 2 ? 1 : 0;
}

// port q's edge: reads the memory as it was, writes afterwards
template <class G>
void bramclk(const Cell &c, int q, G in0, const u8 *s, u8 *t, vector<pair<int, u8>> &wr) {
    const Port &p = c.pt[q];
    int nb = c.p[0], ms = nb == 18 ? 18432 : 16384, of = q * (21 + nb);
    auto in = [&](int k) {
        return in0(of + k);
    };
    const u8 *r1 = s + ms + 2 * nb * q, *r2 = r1 + nb;
    u8 *t1 = t + ms + 2 * nb * q, *t2 = t1 + nb;
    int ad = 0;
    for (int k = 0; k < 14; k++)
        ad |= in(k) << k;
    int bs = in(14) | in(15) << 1 | in(16) << 2;
    bool ce = in(17) && bs == p.bs, oce = in(18), rs = in(19), we = in(20);
    int w = p.w;
    long base = nb == 18 ? (long)(ad >> 3) * 9 : ad >> sh(w) << sh(w);
    if (nb == 18 && w == 18)
        base = (long)(ad >> 4) * 18;
    if (rs) {
        memset(t1, 0, nb);
        memset(t2, 0, nb);
    } else {
        if (oce)
            memcpy(t2, r1, nb);
        if (ce && !we)
            for (int k = 0; k < w; k++)
                t1[k] = s[base + k];
    }
    if (ce && we)
        for (int k = 0; k < w; k++) {
            if (w >= 16 && !in(k >= w / 2 ? 1 : 0))
                continue;
            wr.push_back({(int)base + k, (u8)in(21 + k)});
        }
}

// which side is being worked out: B has its own tables, read from the bitstream
int SB = 1;

template <class G>
void comb(const Cell &c, G in, const u8 *s, u8 *o) {
    switch (c.k) {
    case 'L': {
        int a = 0;
        for (int k = 0; k < c.p[0]; k++)
            a |= in(k) << k;
        o[0] = (SB ? c.init2 : c.init) >> a & 1;
        break;
    }
    case 'M':
        o[0] = in(2) ? in(1) : in(0);
        break;
    case 'A': {
        int a = in(0), b = in(1), d = in(2), ci = in(3), S = 0, K = 0;
        switch (c.p[0]) {
        case 0:
            S = a ^ b;
            K = a;
            break;
        case 1:
            S = a ^ b ^ 1;
            K = a;
            break;
        case 2:
            S = d ? a ^ b : a ^ b ^ 1;
            K = a;
            break;
        case 3:
            S = a ^ b ^ 1;
            K = 1;
            break;
        default:
            printf("adder mode %d\n", c.p[0]);
            exit(1);
        }
        o[0] = S ^ ci;
        o[1] = S ? ci : K;
        break;
    }
    case 'F':
        o[0] = s[0];
        break;
    case 'R': {
        int a = in(0) | in(1) << 1 | in(2) << 2 | in(3) << 3;
        for (int k = 0; k < c.p[0]; k++)
            o[k] = s[16 * k + a];
        break;
    }
    case 'B': {
        int nb = c.p[0], ms = nb == 18 ? 18432 : 16384;
        for (int q = 0; q < 2; q++)
            memcpy(o + q * nb, s + ms + 2 * nb * q + (c.pt[q].rd ? nb : 0), nb);
        break;
    }
    case 'X': {
        DspV v = dsp(c, in, s);
        int no = c.p[0] == 0 ? 48 : c.p[0] == 1 ? 63 : 24;
        for (int k = 0; k < no; k++)
            o[k] = v.dout >> k & 1;
        if (c.p[0] == 0) {
            for (int k = 0; k < 48; k++)
                o[48 + k] = o[k];
            for (int k = 0; k < 27; k++)
                o[96 + k] = v.soa >> k & 1;
        }
        break;
    }
    }
}

// which inputs an output of the cell can follow without a clock
bool follows(const Cell &c, int k) {
    if (c.k == 'L' || c.k == 'A' || c.k == 'M')
        return true;
    if (c.k == 'R')
        return k < 4;
    if (c.k != 'X')
        return false;
    const int *p = c.p;
    int kd = p[0], na = kd == 2 ? 12 : 27, nb = kd == 0 ? 18 : kd == 1 ? 36 : 12;
    if (k >= (int)c.in.size() - 2)
        return false;
    if (k < na)
        return !p[5] && !p[1] && (kd == 0 || !(p[3] || p[4]));
    if (k < na + nb)
        return !p[2] && !p[3] && !p[4];
    if (k < na + nb + 48)
        return p[6] && !p[4];
    if (k < na + nb + 75)
        return p[5] && !p[1];
    return p[7] && !p[4];
}

struct Side {
    int b;
    vector<int> ord;
    vector<u8> v, s;
};

// cells in an order in which every one comes after what it follows
void order(Side &S) {
    vector<int> drv(nn, -1), dep(C.size(), 0);
    vector<vector<int>> to(C.size());
    for (size_t i = 0; i < C.size(); i++)
        for (auto &o : C[i].out)
            if (o.net)
                drv[o.net] = (int)i;
    for (size_t i = 0; i < C.size(); i++)
        for (size_t k = 0; k < C[i].in.size(); k++) {
            int n = C[i].in[k].s[S.b] >> 1;
            if (n && follows(C[i], (int)k)) {
                to[drv[n]].push_back((int)i);
                dep[i]++;
            }
        }
    for (size_t i = 0; i < C.size(); i++)
        if (!dep[i])
            S.ord.push_back((int)i);
    for (size_t q = 0; q < S.ord.size(); q++)
        for (int j : to[S.ord[q]])
            if (!--dep[j])
                S.ord.push_back(j);
    if (S.ord.size() != C.size())
        printf("side %c: %zu cells in loops\n", 'A' + S.b, C.size() - S.ord.size());
}

void settle(Side &S) {
    u8 o[160];
    SB = S.b;
    for (int i : S.ord) {
        Cell &c = C[i];
        if (c.k == 'I' || c.k == 'P' || c.k == 'O')
            continue;
        auto in = [&](int k) {
            int x = c.in[k].s[S.b];
            return S.v[x >> 1] ^ (x & 1);
        };
        comb(c, in, S.s.data() + c.st, o);
        for (size_t k = 0; k < c.out.size(); k++)
            if (c.out[k].net)
                S.v[c.out[k].net] = o[k];
    }
}

vector<u8> tmp;
long lastchg = 0;

// the rf clock always ticks, the gpu clock every other time
void clocks(Side &S, bool gpu) {
    static vector<pair<int, u8>> chg;
    chg.clear();
    tmp.resize(256);
    static vector<pair<int, u8>> wr;
    for (size_t i = 0; i < C.size(); i++) {
        Cell &c = C[i];
        if (!c.ns)
            continue;
        auto in = [&](int k) {
            int x = c.in[k].s[S.b];
            return S.v[x >> 1] ^ (x & 1);
        };
        u8 *s = S.s.data() + c.st;
        if (c.k != 'B' && !(gpu || c.dom))
            continue;
        if (c.k == 'F') {
            u8 q = in(2) ? c.p[0] >> S.b & 1 : in(1) ? in(0) : s[0];
            if (q != s[0])
                chg.push_back({c.st, q});
        } else if (c.k == 'R') {
            if (in(8)) {
                int a = in(4) | in(5) << 1 | in(6) << 2 | in(7) << 3;
                for (int k = 0; k < c.p[0]; k++)
                    chg.push_back({c.st + 16 * k + a, (u8)in(9 + k)});
            }
        } else if (c.k == 'X') {
            if (!(c.p[1] | c.p[2] | c.p[3] | c.p[4]))
                continue;
            dspclk(c, in, s, tmp.data());
            for (int k = 0; k < c.ns; k++)
                if (tmp[k] != s[k])
                    chg.push_back({c.st + k, tmp[k]});
        } else if (c.k == 'B') {
            int nb = c.p[0], ms = nb == 18 ? 18432 : 16384;
            static vector<u8> t;
            t.assign(s, s + c.ns);
            wr.clear();
            for (int q = 0; q < 2; q++)
                if (gpu || c.pt[q].dom)
                    bramclk(c, q, in, s, t.data(), wr);
            for (int k = ms; k < c.ns; k++)
                if (t[k] != s[k])
                    chg.push_back({c.st + k, t[k]});
            for (auto &w : wr)
                chg.push_back({c.st + w.first, w.second});
        }
    }
    for (auto &x : chg)
        S.s[x.first] = x.second;
    lastchg = (long)chg.size();
}

int cellof(int st) {
    int a = 0, b = (int)C.size() - 1;
    while (a < b) {
        int m = (a + b + 1) / 2;
        if (C[m].st <= st)
            a = m;
        else
            b = m - 1;
    }
    while (!C[a].ns)
        a--;
    return a;
}

// ---- events with delays, on side B
// 0 input pin takes a value; 1 output changes; 2 clock edge of a cell (a = cell, val = port)
struct Ev {
    int kind, a, val;
    unsigned ver;
};

// V cell inputs outputs, before and after each clock edge by turns
int celltest(const char *fn) {
    FILE *g = fopen(fn, "r");
    static char l[4000], a[2000], b[2000];
    int last = -1, ph = 0, bad = 0, n = 0;
    vector<u8> s, t;
    map<string, array<int, 3>> R;
    vector<pair<int, u8>> wr;
    u8 o[400];
    while (fgets(l, 4000, g)) {
        int i;
        if (sscanf(l, "V %d %1999s %1999s", &i, a, b) != 3)
            continue;
        Cell &c = C[i];
        if (i != last) {
            s.assign(max(1, c.ns), 0);
            for (auto &q : c.ini)
                for (int k = 0; k < (c.p[0] == 18 ? 288 : 256); k++)
                    if (k < 256)
                        s[q.first * (c.p[0] == 18 ? 288 : 256) +
                          (c.p[0] == 18 ? k / 8 * 9 + k % 8 : k)] =
                            q.second[k >> 6] >> (k & 63) & 1;
            last = i;
            ph = 0;
            if (c.k == 'F')
                s[0] = c.p[0] & 1;
        }
        auto in = [&](int k) {
            return a[k] == '1';
        };
        if (ph) {
            if (c.k == 'F')
                s[0] = in(2) ? c.p[0] & 1 : in(1) ? in(0) : s[0];
            else if (c.k == 'R') {
                if (in(8)) {
                    int w = in(4) | in(5) << 1 | in(6) << 2 | in(7) << 3;
                    for (int k = 0; k < c.p[0]; k++)
                        s[16 * k + w] = in(9 + k);
                }
            } else if (c.k == 'X') {
                if (c.p[1] | c.p[2] | c.p[3] | c.p[4]) {
                    t.resize(256);
                    dspclk(c, in, s.data(), t.data());
                    copy(t.begin(), t.begin() + c.ns, s.begin());
                }
            } else if (c.k == 'B') {
                t = s;
                wr.clear();
                for (int q = 0; q < 2; q++)
                    bramclk(c, q, in, s.data(), t.data(), wr);
                s = t;
                for (auto &w : wr)
                    s[w.first] = w.second;
            }
        }
        comb(c, in, s.data(), o);
        int d = 0;
        for (size_t k = 0; k < c.out.size(); k++)
            if ((b[k] == '0' || b[k] == '1') && b[k] - '0' != o[k])
                d++;
        auto &r = R[nm[i].substr(nm[i].rfind(' ') + 1)];
        r[0]++;
        if (d) {
            r[1]++;
            if (r[1] <= 3) {
                printf("cell %d %s phase %d vector %d: %d bits differ\n  in  %.200s\n  G   "
                       "%.150s\n  we  ",
                       i, nm[i].c_str(), ph, n, d, a, b);
                for (size_t k = 0; k < c.out.size() && k < 150; k++)
                    putchar('0' + o[k]);
                printf("\n");
            }
        }
        n++;
        ph ^= 1;
        if (d)
            bad++;
        for (size_t k = 0; k < c.out.size(); k++)
            if (b[k] == '0' || b[k] == '1') {
                r[2]++;
            }
    }
    for (auto &r : R)
        printf("%-14s vectors %6d, wrong %5d, output bits compared %d\n", r.first.c_str(),
               r.second[0], r.second[1], r.second[2]);
    return bad;
}

void readNames(const string &fn) {
    FILE *g = fopen(fn.c_str(), "r");
    char l[1000];
    while (g && fgets(l, 1000, g)) {
        l[strcspn(l, "\n")] = 0;
        nm.push_back(l);
    }
}

// a fault put in on purpose: one input of side B hangs on another net
void wrongWire(int seed) {
    mt19937_64 q(seed + 1);
    while (1) {
        Cell &c = C[q() % C.size()];
        if (c.in.empty())
            continue;
        Pin &p = c.in[q() % c.in.size()];
        if (p.s[1] < 2)
            continue;
        int n = 1 + q() % (nn - 1);
        if (n == p.s[1] >> 1)
            continue;
        printf("FAULT wire: %s\n", nm[&c - &C[0]].c_str());
        p.s[1] = n * 2 + (p.s[1] & 1);
        break;
    }
}

// a fault put in on purpose: the clock of one register comes 2 ns late
void lateClock(int seed) {
    mt19937_64 q(seed + 1);
    while (1) {
        Cell &c = C[q() % C.size()];
        if (c.k != 'F')
            continue;
        c.cs += 2000;
        c.cf += 2000;
        printf("FAULT clock 2 ns late: %s\n", nm[&c - &C[0]].c_str());
        break;
    }
}

// a cell that fsgnet.py added for a table that no cell of the netlist owns
bool isExtraTable(size_t i) {
    return i < nm.size() && nm[i].substr(0, 5) == "table";
}

// the same random contents of all registers and memories on both sides: does every net agree, and
// does every register get the same next value?
int randomStates(Side &A, Side &B, const vector<int> &io, int lock, int n) {
    long dn = 0, dq = 0, dp = 0;
    map<string, int> wh;
    vector<char> h1(nn, 0), h0(nn, 0);
    for (int q = 0; q < n; q++) {
        mt19937_64 r(q * 104729 + 5);
        A.v.assign(nn, 0);
        A.s.assign(nst, 0);
        if (q % 4 != 3)
            for (auto &x : A.s)
                x = r() & 1;
        else
            for (size_t i = 0; i < C.size(); i++) {
                u8 z = r() % 8 ? 0 : 1;
                for (int k = 0; k < C[i].ns; k++)
                    A.s[C[i].st + k] = z ^ (r() % 8 == 0);
            }
        for (int x : io)
            A.v[x] = r() & 1;
        if (lock)
            A.v[lock] = r() % 8 != 0;
        B.s = A.s;
        B.v = A.v;
        settle(A);
        settle(B);
        for (size_t i = 0; i < C.size(); i++) {
            if (isExtraTable(i))
                continue;
            for (auto &o : C[i].out)
                if (o.net) {
                    (A.v[o.net] ? h1 : h0)[o.net] = 1;
                    if (A.v[o.net] != B.v[o.net]) {
                        dn++;
                        bool in = false;
                        for (auto &p : C[i].in)
                            if ((p.s[0] > 1 && A.v[p.s[0] >> 1] != B.v[p.s[0] >> 1]))
                                in = true;
                        if (!in)
                            wh[nm[i]]++;
                    }
                }
        }
        // also where the enable is off
        for (size_t i = 0; i < C.size(); i++) {
            Cell &c = C[i];
            if (!c.ns)
                continue;
            for (size_t k = 0; k < c.in.size(); k++) {
                int x = c.in[k].s[0], y = c.in[k].s[1];
                if ((A.v[x >> 1] ^ (x & 1)) != (B.v[y >> 1] ^ (y & 1))) {
                    dp++;
                    if (wh.size() < 400)
                        wh["input pin " + to_string(k) + " of " + nm[i]]++;
                }
            }
        }
        clocks(A, true);
        clocks(B, true);
        for (int k = 0; k < nst; k++)
            if (A.s[k] != B.s[k]) {
                dq++;
                if (wh.size() < 400)
                    wh["next value of " + nm[cellof(k)]]++;
            }
    }
    long both = 0, all = 0;
    for (size_t i = 0; i < C.size(); i++) {
        if (isExtraTable(i))
            continue;
        for (auto &o : C[i].out)
            if (o.net) {
                all++;
                both += h1[o.net] && h0[o.net];
            }
    }
    printf("RANDOM STATES: %d, nets seen at both values %ld of %ld, values that differ: nets "
           "%ld, pins of registers and memories %ld, next states %ld, first in %zu places\n",
           n, both, all, dn, dp, dq, wh.size());
    int z = 0;
    for (auto &w : wh)
        if (z++ < 8)
            printf("   differs %s (%d)\n", w.first.c_str(), w.second);
    return dn || dq || dp;
}

// same state on both sides: the first cells whose output differs although every net they use agrees
void showRoots(Side &A, Side &B) {
    vector<char> bad(nn, 0);
    int nb = 0, sh = 0;
    for (auto &c : C)
        for (auto &o : c.out)
            if (o.net && A.v[o.net] != B.v[o.net] && c.k != 'I') {
                bad[o.net] = 1;
                nb++;
            }
    printf("ROOT: nets that differ with equal state %d\n", nb);
    map<char, int> kn;
    for (size_t i = 0; i < C.size(); i++) {
        Cell &c = C[i];
        if (i >= nm.size() || isExtraTable(i))
            continue;
        bool d = false, in = false;
        for (auto &o : c.out)
            if (o.net && bad[o.net])
                d = true;
        for (auto &p : c.in)
            if ((p.s[0] >> 1 && bad[p.s[0] >> 1]) || (p.s[1] >> 1 && bad[p.s[1] >> 1]))
                in = true;
        if (!d || in)
            continue;
        kn[c.k]++;
        if (sh++ < 12) {
            printf("  %s init %llx / %llx A:", nm[i].c_str(), (unsigned long long)c.init,
                   (unsigned long long)c.init2);
            for (auto &p : c.in)
                printf(" %d", p.s[0]);
            printf(" | B:");
            for (auto &p : c.in)
                printf(" %d", p.s[1]);
            printf("\n");
        }
    }
    for (auto &q : kn)
        printf("  kind %c: %d\n", q.first, q.second);
}

int main(int ac, char **av) {
    load(av[1]);
    readNames(string(av[1]) + ".names");
    if (av[2][0] == 'T')
        return celltest(av[3]) ? 1 : 0;
    int seeds = atoi(av[2]), cyc = atoi(av[3]), per = ac > 4 ? atoi(av[4]) : 0,
        cor = ac > 5 ? atoi(av[5]) : 0;
    if (getenv("MUT"))
        wrongWire(atoi(getenv("MUT")));
    if (getenv("SKEW"))
        lateClock(atoi(getenv("SKEW")));
    Side A{0}, B{1};
    order(A);
    order(B);
    long same = 0, diff = 0;
    map<string, int> who;
    printf("cells %zu nets %d state bits %d\n", C.size(), nn, nst);
    fflush(stdout);
    vector<int> io;
    for (auto &c : C)
        if (c.k == 'I')
            io.push_back(c.out[0].net);
    int lock = 0;
    for (auto &c : C)
        if (c.k == 'P')
            lock = c.out[0].net;
    if (getenv("NETS"))
        return randomStates(A, B, io, lock, atoi(getenv("NETS")));

    // structures for the timed run
    struct Tp {
        int cell, k;
    };

    vector<vector<Tp>> rd(nn);
    vector<int> pb(C.size() + 1, 0), ob(C.size() + 1, 0);
    for (size_t i = 0; i < C.size(); i++) {
        pb[i + 1] = pb[i] + (int)C[i].in.size();
        ob[i + 1] = ob[i] + (int)C[i].out.size();
        for (size_t k = 0; k < C[i].in.size(); k++) {
            int n = C[i].in[k].s[1] >> 1;
            if (n)
                rd[n].push_back({(int)i, (int)k});
        }
    }
    vector<char> took(C.size() * 2, 0);
    int cR0 = -1, cR1 = -1, cCt = -1, cG = -1;
    for (size_t i = 0; i < C.size() && i < nm.size(); i++) {
        auto e = [&](const char *z) {
            string y = nm[i];
            y = y.substr(0, y.find(' '));
            size_t n = strlen(z);
            return y.size() >= n && y.compare(y.size() - n, n, z) == 0;
        };
        if (nm[i].substr(0, 8) == "rs_0_s0 ")
            cR0 = (int)i;
        if (nm[i].substr(0, 8) == "rs_1_s0 ")
            cR1 = (int)i;
        if (e("host/ctl_reset_s1"))
            cCt = (int)i;
        if (e("core[0].sys/g_reset_s1"))
            cG = (int)i;
    }
    long moved = 0, edges = 0;
    long toggles = 0, events = 0, late = 0, early = 0;
    int wsu = 1 << 30, who_su = -1, wh = 1 << 30, who_h = -1;
    map<string, int> vio;
    vector<char> fol(pb.back());
    for (size_t i = 0; i < C.size(); i++)
        for (size_t k = 0; k < C[i].in.size(); k++)
            fol[pb[i] + k] = follows(C[i], (int)k);
    for (int sd = 0; sd < seeds; sd++) {
        mt19937_64 r(sd * 7919 + 17);
        A.v.assign(nn, 0);
        A.s.assign(nst, 0);
        for (auto &x : A.s)
            x = r() & 1;
        for (int n : io)
            A.v[n] = r() & 1;
        if (lock)
            A.v[lock] = 1;
        if (cR0 >= 0 && cR1 >= 0 && cCt >= 0 && cG >= 0) {
            A.s[C[cR0].st] = A.s[C[cR1].st] = 0;
            A.v[io[1]] = 0;
            for (int b = 0; b < 2; b++) {
                A.s[C[cCt].st] = b;
                settle(A);
                if (!A.v[C[cG].out[0].net])
                    break;
            }
            if (!sd)
                printf("RUNNING: reset released, g_reset %d\n", A.v[C[cG].out[0].net]);
        }
        settle(A);
        if (per)
            for (int k = 0; k < 4; k++) {
                clocks(A, !(k & 1));
                settle(A);
            } /* the 100 MHz side finds its phase by itself within two edges */
        B.s = A.s;
        B.v = A.v;
        settle(B);
        if (getenv("ROOT") && !sd)
            showRoots(A, B);
        vector<u8> pv, ov;
        vector<int> plast, pch, pche;
        vector<unsigned> over;
        vector<int> otim;
        vector<u8> opend;
        vector<vector<Ev>> Q;
        int now = 0;
        const int QN = 1 << 16;
        int off = 0;
        {
            int mn = 1 << 30, mx = -(1 << 30);
            string wn, wx;
            for (size_t i = 0; i < C.size(); i++) {
                Cell &c = C[i];
                if (!c.ns)
                    continue;
                auto one = [&](int x) {
                    if (x < mn) {
                        mn = x;
                        wn = nm[i];
                    }
                    if (x > mx) {
                        mx = x;
                        wx = nm[i];
                    }
                };
                if (c.k == 'B') {
                    for (int q = 0; q < 2; q++)
                        one(cor ? c.pt[q].cf : c.pt[q].cs);
                } else if (c.k != 'X' || (c.p[1] | c.p[2] | c.p[3] | c.p[4]))
                    one(cor ? c.cf : c.cs);
            }
            off = mn + 1000 - 100;
            if (!sd && per)
                printf("clock arrival %d .. %d ps (%s, %s)%s\n", mn, mx, wn.c_str(), wx.c_str(),
                       mx - mn + 200 > per / 2 ? "  SPREAD TOO WIDE" : "");
        }
        if (per) {
            pv.resize(pb.back());
            plast.assign(pb.back(), -1000000);
            pch.assign(pb.back(), -1000000);
            ov.assign(ob.back(), 0);
            over.assign(ob.back(), 0);
            otim.assign(ob.back(), -1);
            opend.assign(ob.back(), 0);
            Q.assign(QN, {});
            for (size_t i = 0; i < C.size(); i++) {
                for (size_t k = 0; k < C[i].in.size(); k++) {
                    int x = C[i].in[k].s[1];
                    pv[pb[i] + k] = B.v[x >> 1] ^ (x & 1);
                }
                for (size_t k = 0; k < C[i].out.size(); k++)
                    ov[ob[i] + k] = B.v[C[i].out[k].net];
            }
        }
        u8 o[160];
        vector<pair<int, int>> hold;
        auto pushnet = [&](int n, u8 v, int t) {
            B.v[n] = v;
            toggles++;
            for (auto &q : rd[n]) {
                const Pin &p = C[q.cell].in[q.k];
                int id = pb[q.cell] + q.k, w = max(t + p.d[(cor ? 2 : 0) + (v ? 0 : 1)], plast[id]);
                plast[id] = w;
                Q[w & (QN - 1)].push_back({0, id, (v ^ (p.s[1] & 1)) | q.cell << 1, 0});
            }
        };
        // pin < 0: the clock did it (then -1 - port)
        auto eval = [&](int i, int t, int pin) {
            SB = 1;
            Cell &c = C[i];
            auto in = [&](int k) {
                return pv[pb[i] + k];
            };
            comb(c, in, B.s.data() + c.st, o);
            int nb = c.p[0];
            for (size_t k = 0; k < c.out.size(); k++) {
                Out &q = c.out[k];
                if (!q.net)
                    continue;
                int id = ob[i] + (int)k;
                u8 cur = otim[id] >= 0 ? opend[id] : ov[id];
                if (o[k] == cur)
                    continue;
                int e = (cor ? 2 : 0) + (o[k] ? 0 : 1), d = -1;
                if (pin < 0)
                    d = q.ck[e];
                else
                    for (auto &a : q.a)
                        if (a.in == pin)
                            d = a.d[e];
                if (d < 0)
                    d = cor ? 100 : 300;
                if (c.k == 'B' && pin < 0)
                    d = q.ck[e];
                over[id]++;
                if (o[k] == ov[id]) {
                    otim[id] = -1;
                    continue;
                }
                otim[id] = t + d;
                opend[id] = o[k];
                Q[(t + d) & (QN - 1)].push_back({1, id, i, over[id]});
            }
            (void)nb;
        };
        for (int cy = 0; cy < cyc; cy++) {
            bool gpu = !(cy & 1);
            clocks(A, gpu);
            edges++;
            moved += lastchg;
            for (int n : io)
                if ((r() & 15) == 0 && gpu && n != io[1])
                    A.v[n] ^= 1;
            vector<u8> ioV;
            for (int n : io)
                ioV.push_back(A.v[n]);
            settle(A);
            if (!per) {
                clocks(B, gpu);
                for (size_t k = 0; k < io.size(); k++)
                    B.v[io[k]] = ioV[k];
                settle(B);
            } else {
                int half = per / 2, T = cy * half;
                for (size_t i = 0; i < C.size(); i++) {
                    Cell &c = C[i];
                    if (!c.ns)
                        continue;
                    if (c.k == 'B') {
                        for (int q = 0; q < 2; q++)
                            if (gpu || c.pt[q].dom)
                                Q[(T + (cor ? c.pt[q].cf : c.pt[q].cs) - off + 1000) & (QN - 1)]
                                    .push_back({2, (int)i, q, 0});
                    } else if ((gpu || c.dom) &&
                               (c.k != 'X' || (c.p[1] | c.p[2] | c.p[3] | c.p[4])))
                        Q[(T + (cor ? c.cf : c.cs) - off + 1000) & (QN - 1)].push_back(
                            {2, (int)i, 0, 0});
                }
                for (size_t k = 0; k < io.size(); k++)
                    if (ioV[k] != B.v[io[k]])
                        pushnet(io[k], ioV[k], T + 1000);
                static vector<pair<int, u8>> wr;
                static vector<u8> t;
                for (; now < T + half; now++) {
                    auto &L = Q[now & (QN - 1)];
                    if (L.empty())
                        continue;
                    // a clock edge looks at the values just before it
                    for (int pass = 0; pass < 2; pass++)
                        for (size_t z = 0; z < L.size(); z++) {
                            Ev e = L[z];
                            if ((e.kind == 2) != (pass == 0))
                                continue;
                            events++;
                            if (e.kind == 0) {
                                int i = e.val >> 1;
                                if (pv[e.a] == (e.val & 1))
                                    continue;
                                pv[e.a] = e.val & 1;
                                pch[e.a] = now;
                                int k = e.a - pb[i];
                                if (fol[e.a])
                                    eval(i, now, k);
                                Cell &c = C[i];
                                if (c.ns && !(c.k == 'R' && k < 4)) {
                                    int ho = -99999;
                                    if (!c.su.empty())
                                        ho = c.su[k].v[2 + (e.val & 1 ? 0 : 1)];
                                    int le = c.k == 'B' ? (k >= 21 + c.p[0]) : 0;
                                    int lc = plast[pb[i]] * 0 + otim.size() * 0;
                                    (void)lc;
                                    if (ho > -5000)
                                        hold.push_back({i * 4 + le, now});
                                    static vector<int> ce;
                                    if (ce.size() != C.size() * 2)
                                        ce.assign(C.size() * 2, -1000000);
                                    extern vector<int> lastck;
                                    int g = lastck[i * 2 + le];
                                    bool dl = c.k == 'F'   ? k == 0
                                              : c.k == 'R' ? k != 8
                                              : c.k == 'B' ? k != le * (21 + c.p[0]) + 17
                                                           : k < (int)c.in.size() - 2;
                                    if (dl && !took[i * 2 + le])
                                        g = -1000000;
                                    if (ho > -5000 && g > -900000) {
                                        int sl = now - g - ho;
                                        if (sl < wh) {
                                            wh = sl;
                                            who_h = i;
                                        }
                                        if (sl < 0) {
                                            early++;
                                            vio["hold " + nm[i]]++;
                                        }
                                    }
                                }
                            } else if (e.kind == 3)
                                B.s[e.a] = (u8)e.val;
                            else if (e.kind == 1) {
                                if (e.ver != over[e.a] || otim[e.a] != now)
                                    continue;
                                otim[e.a] = -1;
                                ov[e.a] = opend[e.a];
                                Cell &c = C[e.val];
                                pushnet(c.out[e.a - ob[e.val]].net, ov[e.a], now);
                            } else {
                                int i = e.a;
                                Cell &c = C[i];
                                extern vector<int> lastck;
                                lastck[i * 2 + e.val] = now;
                                auto in = [&](int k) {
                                    return pv[pb[i] + k];
                                };
                                took[i * 2 + e.val] = c.k == 'F'   ? in(1) && !in(2)
                                                      : c.k == 'R' ? in(8)
                                                      : c.k == 'B' ? in(e.val * (21 + c.p[0]) + 17)
                                                                   : in((int)c.in.size() - 2);
                                u8 *s = B.s.data() + c.st;
                                int k0 = c.k == 'B' ? e.val * (21 + c.p[0]) : 0,
                                    k1 = c.k == 'B' ? k0 + 21 + c.p[0] : (int)c.in.size();
                                bool chg = false;
                                for (int k = k0; k < k1; k++) {
                                    int q = c.su[k].v[pv[pb[i] + k] ? 0 : 1];
                                    if (q < -5000 || pch[pb[i] + k] < now - per)
                                        continue;
                                    if (c.k == 'F' && k == 0 && (!in(1) || in(2)))
                                        continue;
                                    if (c.k == 'R' && k != 8 && !in(8))
                                        continue;
                                    if (c.k == 'B' && k != k0 + 17 && !in(k0 + 17))
                                        continue;
                                    if (c.k == 'X' && k < k1 - 2 && !in(k1 - 2))
                                        continue;
                                    int sl = now - q - pch[pb[i] + k];
                                    if (sl < wsu) {
                                        wsu = sl;
                                        who_su = i;
                                    }
                                    if (sl < 0) {
                                        late++;
                                        vio["set-up " + nm[i]]++;
                                    }
                                }
                                if (c.k == 'F') {
                                    u8 q = in(2) ? c.p[0] >> 1 & 1 : in(1) ? in(0) : s[0];
                                    chg = q != s[0];
                                    s[0] = q;
                                } else if (c.k == 'R') {
                                    if (in(8)) {
                                        int a = in(4) | in(5) << 1 | in(6) << 2 | in(7) << 3;
                                        for (int k = 0; k < c.p[0]; k++)
                                            s[16 * k + a] = in(9 + k);
                                        chg = true;
                                    }
                                } else if (c.k == 'X') {
                                    t.resize(256);
                                    dspclk(c, in, s, t.data());
                                    chg = memcmp(t.data(), s, c.ns);
                                    memcpy(s, t.data(), c.ns);
                                } else {
                                    t.assign(s, s + c.ns);
                                    wr.clear();
                                    bramclk(c, e.val, in, s, t.data(), wr);
                                    int ms = c.p[0] == 18 ? 18432 : 16384;
                                    memcpy(s + ms, t.data() + ms, c.ns - ms);
                                    for (auto &w : wr)
                                        Q[(now + 300) & (QN - 1)].push_back(
                                            {3, c.st + w.first, w.second, 0});
                                    chg = true;
                                }
                                if (chg)
                                    eval(i, now, -1);
                            }
                        }
                    L.clear();
                }
            }
            if (per && getenv("DBG") && !sd && (cy & 1)) {
                extern vector<int> lastck;
                vector<int> dn(nn, -1);
                for (size_t i = 0; i < C.size(); i++)
                    for (auto &q : C[i].out)
                        if (q.net)
                            dn[q.net] = (int)i;
                auto bad = [&](int i, int k) {
                    int x = C[i].in[k].s[1];
                    return (x >> 1) && pv[pb[i] + k] != (A.v[x >> 1] ^ (x & 1));
                };
                int nb = 0, sh = 0;
                for (size_t i = 0; i < C.size(); i++)
                    for (size_t k = 0; k < C[i].in.size(); k++)
                        if (bad((int)i, (int)k)) {
                            nb++;
                            int nt = C[i].in[k].s[1] >> 1, d = dn[nt];
                            bool root = true;
                            if (d >= 0)
                                for (size_t j = 0; j < C[d].in.size(); j++)
                                    if (bad(d, (int)j))
                                        root = false;
                            if (!root || sh++ >= atoi(getenv("DBG")))
                                continue;
                            int ok = -1;
                            if (d >= 0)
                                for (size_t j = 0; j < C[d].out.size(); j++)
                                    if (C[d].out[j].net == nt)
                                        ok = (int)j;
                            printf("LATE cy %d pin %d of %s (wire %d) net %d should %d | driver %s "
                                   "out %d ov %d pending %d state same %d clock %d ck %d | pins",
                                   cy, (int)k, nm[i].c_str(), C[i].in[k].d[cor ? 2 : 0], B.v[nt],
                                   A.v[nt], d < 0 ? "-" : nm[d].c_str(), ok,
                                   d < 0 ? 0 : ov[ob[d] + ok], d < 0 ? 0 : otim[ob[d] + ok],
                                   d < 0 ? 0
                                         : !memcmp(A.s.data() + C[d].st, B.s.data() + C[d].st,
                                                   C[d].ns),
                                   d < 0 ? 0 : lastck[d * 2],
                                   d < 0 ? 0 : C[d].out[ok].ck[cor ? 2 : 0]);
                            if (d >= 0)
                                for (size_t j = 0; j < C[d].in.size() && j < 70; j++)
                                    if (pch[pb[d] + j] > -900000)
                                        printf(" %d@%d", (int)j, pch[pb[d] + j]);
                            printf("\n");
                        }
                printf("LATE cy %d total %d\n", cy, nb);
            }
            // compare: with delays the state is looked at just before the next edge (all edges of
            // this one are through)
            if (memcmp(A.s.data(), B.s.data(), nst)) {
                for (int k = 0; k < nst; k++)
                    if (A.s[k] != B.s[k]) {
                        diff++;
                        int c = cellof(k);
                        if (who.size() < 400)
                            who[nm[c]]++;
                    }
                if (per) {
                    if (getenv("DBG") && !sd) {
                        extern vector<int> lastck;
                        vector<int> dn(nn, -1);
                        for (size_t i = 0; i < C.size(); i++)
                            for (auto &q : C[i].out)
                                if (q.net)
                                    dn[q.net] = (int)i;
                        int sh = 0, pc = -1;
                        for (int k = 0; k < nst && sh < atoi(getenv("DBG")); k++)
                            if (A.s[k] != B.s[k]) {
                                int c = cellof(k);
                                if (c == pc)
                                    continue;
                                pc = c;
                                sh++;
                                printf(
                                    "DBG edge %d cell %s want %d has %d, its clock at %d, now %d\n",
                                    cy, nm[c].c_str(), A.s[k], B.s[k], lastck[c * 2], now);
                                int lim = 1 << 30;
                                for (int st = 0; st < 14 && c >= 0; st++) {
                                    int b = -1;
                                    for (size_t j = 0; j < C[c].in.size(); j++) {
                                        int v = pch[pb[c] + j];
                                        if (v <= lim && v > -900000 &&
                                            (b < 0 || v > pch[pb[c] + b]))
                                            b = (int)j;
                                    }
                                    if (b < 0) {
                                        printf("   stop at %s: pins", nm[c].c_str());
                                        for (size_t j = 0; j < C[c].in.size(); j++) {
                                            int x = C[c].in[j].s[1];
                                            printf(" %d:%d/%d@%d", (int)j, pv[pb[c] + j],
                                                   A.v[x >> 1] ^ (x & 1), pch[pb[c] + j]);
                                        }
                                        printf(" | outs");
                                        for (size_t j = 0; j < C[c].out.size() && j < 6; j++)
                                            printf(" %d/%d", ov[ob[c] + j], A.v[C[c].out[j].net]);
                                        printf(" clock %d state same %d\n", lastck[c * 2],
                                               !memcmp(A.s.data() + C[c].st, B.s.data() + C[c].st,
                                                       C[c].ns));
                                        break;
                                    }
                                    int nt = C[c].in[b].s[1] >> 1;
                                    printf("   pin %d of %s changed at %d (wire %d) net value %d "
                                           "right %d\n",
                                           b, nm[c].c_str(), pch[pb[c] + b],
                                           C[c].in[b].d[cor ? 2 : 0], B.v[nt], A.v[nt]);
                                    lim = pch[pb[c] + b];
                                    c = dn[nt];
                                    if (c >= 0 && C[c].ns && C[c].k != 'R') {
                                        printf("   from %s, its clock at %d\n", nm[c].c_str(),
                                               lastck[c * 2]);
                                        break;
                                    }
                                }
                            }
                    }
                    B.s = A.s;
                    B.v = A.v;
                    settle(B);
                    break;
                }
                B.s = A.s;
                settle(B);
            } else
                same++;
        }
        extern vector<int> lastck;
        fill(lastck.begin(), lastck.end(), -1000000);
    }
    printf("state bits that change per edge: %.0f\n", (double)moved / max(1l, edges));
    printf("%s: clock edges with every state bit equal %ld, bits that differ %ld in %zu cells\n",
           per ? "WITH DELAYS" : "FUNCTION", same, diff, who.size());
    int z = 0;
    for (auto &w : who)
        if (z++ < 12)
            printf("   differs %s (%d)\n", w.first.c_str(), w.second);
    if (per) {
        printf("period %d ps, %s corner: events %.1fM, net changes %.1fM, set-up violations %ld, "
               "hold violations %ld; smallest seen: set-up %d ps at %s, hold %d ps at %s\n",
               per, cor ? "fast" : "slow", events / 1e6, toggles / 1e6, late, early, wsu,
               who_su < 0 ? "-" : nm[who_su].c_str(), wh, who_h < 0 ? "-" : nm[who_h].c_str());
        z = 0;
        for (auto &w : vio)
            if (z++ < 8)
                printf("   %s (%d)\n", w.first.c_str(), w.second);
    }
}

vector<int> lastck = vector<int>(400000, -1000000);
