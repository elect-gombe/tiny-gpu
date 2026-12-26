// anneal IN OUT SECONDS: global placement of a GW2AR-18 netlist by simulated annealing (after the 138K board's one, syn/x138/place).
// Cost: weighted half-perimeter wire length + crowded tiles + a price on places with more wiring demand than TGT.
// IN (export.py): "c kind row column slot" a cell, "n weight k i .." a net, "g k i dx .." cells that move as one, dx columns right of the first.
// Kinds: 0 LUT 1 FF 2 ALU 3 RAM16 4 BSRAM 5 MULT 6 MULTADDALU 7 MUX2 8 fixed 9 INV (no place of its own). Environment: LC, FC (LUTs, FFs a tile), TGT, T0, SEED.
#include <cstdio>
#include <cstdlib>
#include <cmath>
#include <vector>
#include <chrono>
#include <algorithm>
using namespace std;
const int H = 57, W = 58;
struct Cell { int k; short y, x, s; }; struct Grp { vector<int> m, dx, nt; int w; };
vector<Cell> c; vector<vector<int>> net, cn; vector<float> nw, nc; vector<Grp> G;
float lo[H][W], fo[H][W], price[H][W]; double dem[H][W];
unsigned long long s0 = 88172645463325252ULL; inline unsigned rnd() { s0 ^= s0 << 13; s0 ^= s0 >> 7; s0 ^= s0 << 17; return s0 >> 16; } inline double u() { return (rnd() & 0xFFFFFF) / 16777216.0; }
double env(const char *n, double d) { const char *e = getenv(n); return e ? atof(e) : d; }
double LC = env("LC", 7), FC = env("FC", 5), TGT = env("TGT", 1e9);
bool clb(int y, int x) { return y >= 2 && y <= 54 && y != 10 && y != 19 && y != 28 && y != 37 && y != 46 && x >= 2 && x <= 55; }
float wl(int n) { int a = 999, b = -1, d = 999, e = -1; for (int i : net[n]) { auto &q = c[i]; a = min<int>(a, q.y); b = max<int>(b, q.y); d = min<int>(d, q.x); e = max<int>(e, q.x); } return (b - a + e - d) * nw[n]; }
inline double over(double o, double cap, double hard) { double e = o - cap, z = o - hard; return (e > 0 ? e * e * 1.5 : 0) + (z > 0 ? z * z * 30 : 0) + o * o * 0.02; }
float wt(int k) { return k == 3 ? 6 : k == 0 || k == 2 ? 1 : 0; } float wf(int k) { return k == 1; }
double hot(double &mx) {
  static double D[H + 1][W + 1]; for (auto &r : D) for (double &v : r) v = 0;
  for (size_t n = 0; n < net.size(); n++) { int a = 999, b = -1, d = 999, e = -1; for (int i : net[n]) { auto &q = c[i]; a = min<int>(a, q.y); b = max<int>(b, q.y); d = min<int>(d, q.x); e = max<int>(e, q.x); }
    double v = nc[n] / nw[n] / ((b - a + 1.0) * (e - d + 1)); D[a][d] += v; D[a][e + 1] -= v; D[b + 1][d] -= v; D[b + 1][e + 1] += v; }
  for (int y = 0; y < H; y++) { double r = 0; for (int x = 0; x < W; x++) { r += D[y][x]; dem[y][x] = r + (y ? dem[y - 1][x] : 0); } }
  mx = 0; double sm = 0; const int B = 4;
  for (int y = 0; y < H; y += B) for (int x = 0; x < W; x += B) { double a = 0; int n = 0; for (int i = y; i < min(H, y + B); i++) for (int j = x; j < min(W, x + B); j++) { a += dem[i][j]; n++; }
    a /= n; mx = max(mx, a); double e = max(0.0, a / TGT - 1); sm += e;
    for (int i = y; i < min(H, y + B); i++) for (int j = x; j < min(W, x + B); j++) price[i][j] = max(0.0, 0.6 * price[i][j] + (e > 0 ? e * 10 : -0.2)); }
  return sm; }
int main(int a, char **v) {
  FILE *f = fopen(v[1], "r"); char t;
  while (fscanf(f, " %c", &t) == 1) {
    if (t == 'c') { int k, y, x, s; fscanf(f, "%d%d%d%d", &k, &y, &x, &s); c.push_back({k, (short)y, (short)x, (short)s}); }
    else if (t == 'g') { int k; fscanf(f, "%d", &k); Grp g; g.w = 0; while (k--) { int i, d; fscanf(f, "%d%d", &i, &d); g.m.push_back(i); g.dx.push_back(d); g.w = max(g.w, d); } G.push_back(g); }
    else { float w; int k; fscanf(f, "%f%d", &w, &k); vector<int> q(k); for (int &i : q) fscanf(f, "%d", &i); net.push_back(q); nw.push_back(w); } }
  fclose(f); double T = atof(v[3]); s0 += (long)env("SEED", 0) * 7919;
  cn.resize(c.size()); for (size_t n = 0; n < net.size(); n++) { int k = net[n].size(); nw[n] *= k <= 3 ? 1 : 1 + 0.08 * pow(k - 3, 0.8); for (int i : net[n]) cn[i].push_back(n); }
  vector<char> ing(c.size(), 0); for (auto &g : G) for (int i : g.m) ing[i] = 1;
  for (size_t i = 0; i < c.size(); i++) if (!ing[i] && (c[i].k <= 3 || c[i].k == 7 || c[i].k == 9)) { Grp g; g.m = {(int)i}; g.dx = {0}; g.w = 0; G.push_back(g); }
  // hard sites: a block RAM, or half a DSP block with all it holds. at[site] = its cells
  struct Site { int t, y, x, h; vector<int> m; }; vector<Site> S;
  for (int y : {10, 28, 46}) for (int x = 2; x <= 53; x += 3) if (y == 28 ? !(x >= 26 && x <= 29) && x <= 47 : x >= 5 && x <= 50) S.push_back({4, y, x, 0, {}});
  for (int y : {19, 37}) for (int x = 2; x <= 47; x += 9) for (int h = 0; h < 2; h++) S.push_back({5, y, x, h, {}});
  vector<int> lock(S.size(), 0);
  for (size_t i = 0; i < c.size(); i++) if (c[i].k >= 4 && c[i].k <= 6 || (c[i].k == 8 && (c[i].y == 19 || c[i].y == 37) && c[i].x % 9 == 2)) { bool ok = false;
    for (size_t j = 0; j < S.size(); j++) { auto &z = S[j]; int h = c[i].k == 6 ? c[i].s : c[i].s >> 1; if ((c[i].k == 4) == (z.t == 4) && z.y == c[i].y && z.x == c[i].x && (z.t == 4 || z.h == h)) { z.m.push_back(i); ok = true; if (c[i].k == 8) lock[j] = 1; } }
    if (!ok) printf("no site for cell %zu kind %d at %d %d\n", i, c[i].k, c[i].y, c[i].x); }
  for (auto &g : G) { for (size_t j = 0; j < g.m.size(); j++) { auto &q = c[g.m[j]]; g.nt.insert(g.nt.end(), cn[g.m[j]].begin(), cn[g.m[j]].end()); }
    sort(g.nt.begin(), g.nt.end()); g.nt.erase(unique(g.nt.begin(), g.nt.end()), g.nt.end());
    auto o = c[g.m[0]]; if (!clb(o.y, o.x)) { o.x = max(2, min(55 - g.w, (int)o.x)); o.y = max(2, min(54, (int)o.y)); if (!clb(o.y, o.x)) o.y++; }     // (a register in an I/O cell goes to the next tile: the tool moves it back if it wants)
    for (size_t j = 0; j < g.m.size(); j++) { auto &q = c[g.m[j]]; q.y = o.y; q.x = o.x + g.dx[j]; lo[q.y][q.x] += wt(q.k); fo[q.y][q.x] += wf(q.k); } }
  double tot = 0; for (size_t n = 0; n < net.size(); n++) { nc.push_back(wl(n)); tot += nc[n]; } double mx, h = hot(mx); for (auto &r : price) for (float &p : r) p = 0;
  printf("cells %zu nets %zu; the tool's own placement: wire %.0f, peak demand %.1f\n", c.size(), net.size(), tot, mx); fflush(stdout);
  auto t0 = chrono::steady_clock::now(); double Ts = env("T0", 3), tp = Ts, T1 = 0.1, R = 20; long it = 0; int rep = 0; vector<float> z; vector<int> ns;
  while (1) {
    for (int b = 0; b < 200000; b++) { it++;
      if (rnd() % 400 == 0) { int p = rnd() % S.size(), q = rnd() % S.size(); if (p == q || S[p].t != S[q].t || lock[p] || lock[q] || (S[p].m.empty() && S[q].m.empty())) continue;
        ns.clear(); for (int e : {p, q}) for (int i : S[e].m) ns.insert(ns.end(), cn[i].begin(), cn[i].end()); sort(ns.begin(), ns.end()); ns.erase(unique(ns.begin(), ns.end()), ns.end());
        auto swp = [&]() { swap(S[p].m, S[q].m); for (int e : {p, q}) for (int i : S[e].m) { c[i].y = S[e].y; c[i].x = S[e].x; c[i].s = c[i].k == 5 ? (c[i].s & 1) + 2 * S[e].h : S[e].h; } };
        swp(); double d = 0; z.clear(); for (int n : ns) { float l = wl(n); z.push_back(l); d += l - nc[n]; }
        if (d <= 0 || u() < exp(-d / (tp * 4))) { tot += d; for (size_t j = 0; j < ns.size(); j++) nc[ns[j]] = z[j]; } else swp();
        continue; }
      Grp &g = G[rnd() % G.size()]; auto o = c[g.m[0]]; int ny, nx;
      if (rnd() % 3 == 0 && !g.nt.empty()) { auto &q = net[g.nt[rnd() % g.nt.size()]]; auto &p = c[q[rnd() % q.size()]]; ny = p.y + int(rnd() % 5) - 2; nx = p.x + int(rnd() % 5) - 2; }
      else { int r = max(2, (int)R); ny = o.y + int(rnd() % (2 * r + 1)) - r; nx = o.x + int(rnd() % (2 * r + 1)) - r; }
      if (!clb(ny, nx) || !clb(ny, nx + g.w) || (ny == o.y && nx == o.x)) continue;
      double d = 0; int M = g.m.size();
      auto put = [&](int y, int x, float s) { for (int j = 0; j < M; j++) { int k = c[g.m[j]].k; float w = wt(k) * s, e = wf(k) * s; float &L = lo[y][x + g.dx[j]], &F = fo[y][x + g.dx[j]]; d += over(L + w, LC, 8) - over(L, LC, 8) + over(F + e, FC, 6) - over(F, FC, 6) + s * price[y][x + g.dx[j]]; L += w; F += e; } };
      auto pos = [&](int y, int x) { for (int j = 0; j < M; j++) { auto &q = c[g.m[j]]; q.y = y; q.x = x + g.dx[j]; } };
      put(o.y, o.x, -1); put(ny, nx, 1); pos(ny, nx); z.clear(); double dw = 0; for (int n : g.nt) { float l = wl(n); z.push_back(l); dw += l - nc[n]; } d += dw;
      if (d <= 0 || u() < exp(-d / tp)) { tot += dw; for (size_t j = 0; j < z.size(); j++) nc[g.nt[j]] = z[j]; } else { pos(o.y, o.x); put(ny, nx, -1); put(o.y, o.x, 1); } }
    double el = chrono::duration<double>(chrono::steady_clock::now() - t0).count() / T; if (el >= 1) break;
    tp = Ts * pow(T1 / Ts, min(1.0, el / 0.95)); R = 2 + 18 * pow(1 - el, 1.5);
    if (int(el * 40) > rep) { rep = el * 40; h = hot(mx); if (rep % 5 == 0) { printf("%3.0f%% T %.2f wire %.0f peak %.1f over %.1f moves %ldM\n", el * 100, tp, tot, mx, h, it / 1000000); fflush(stdout); } } }
  h = hot(mx); int nl = 0, nf = 0; for (int y = 0; y < H; y++) for (int x = 0; x < W; x++) { nl += lo[y][x] > 8; nf += fo[y][x] > 6; }
  printf("end: wire %.0f, peak demand %.1f, tiles with too many LUTs %d, registers %d\n", tot, mx, nl, nf);
  f = fopen(v[2], "w"); for (auto &q : c) fprintf(f, "%d %d %d %d\n", q.k, q.y, q.x, q.s); fclose(f);
}
