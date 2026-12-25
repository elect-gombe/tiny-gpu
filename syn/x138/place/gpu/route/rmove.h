// rmove.h : cells that may move (NAME.mv of rtm.py), and what a move changes: slots, input wires,
// sources, timing data
struct Mover {
    // SAFE: registers only join groups that have their clock, enable and reset already
    int NU = 0, NCL = 0;
    VI ul, uf, cu, ctl, onet, slot, gfix, gm, gc, nm_;
    VI tile;
    vector<vector<pair<int, int>>> mp;
    vector<vector<VI>> fx;
    vector<VI> cnets, ccon, cnode, claun, cends;
    bool on = false;
    const bool safe = getenv("SAFE") != 0;

    static int g3(int s) { return s < 2 ? 0 : s < 4 ? 1 : 2; }

    void load(const string &f, Timer &T) {
        VI z = Timer::ri(f);
        size_t p = 0;
        auto tk = [&](VI &a, size_t n) {
            a.assign(z.begin() + p, z.begin() + p + n);
            p += n;
        };
        NU = z[0];
        NCL = z[1];
        const int nn = z[2], nb = z[3], nd = z[4];
        p = 5;
        if (nn != (int)N.size()) {
            puts("moving data of other nets");
            exit(8);
        }
        VI u, a, b, c, d;
        tk(u, 2 * NU);
        for (int i = 0; i < NU; i++) {
            ul.push_back(u[2 * i]);
            uf.push_back(u[2 * i + 1]);
        }
        tk(cu, NCL);
        tk(ctl, NCL);
        tk(onet, NCL);
        tk(slot, (size_t)H * C * 8);
        tk(tile, H * C);
        tk(gfix, (size_t)H * C * 3);
        tk(a, nn + 1);
        tk(b, nb);
        tk(c, nn + 1);
        tk(d, nd);
        tk(nm_, 4 * 8 + 8 + 3 + 3 + 8 + 8);
        mp.resize(nn);
        fx.resize(nn);
        cnets.resize(NCL);
        for (int i = 0; i < nn; i++) {
            for (int j = a[i]; j < a[i + 1]; j += 2) {
                mp[i].push_back({b[j], b[j + 1]});
                VI &q = cnets[b[j]];
                if (find(q.begin(), q.end(), i) == q.end())
                    q.push_back(i);
            }
            for (int j = c[i]; j < c[i + 1]; j += d[j] + 1)
                fx[i].push_back(VI(d.begin() + j + 1, d.begin() + j + 1 + d[j]));
        }
        for (int i = 0; i < NCL; i++)
            if (onet[i] >= 0) {
                VI &q = cnets[i];
                if (find(q.begin(), q.end(), onet[i]) == q.end())
                    q.push_back(onet[i]);
            }
        ccon.resize(NCL);
        cnode.resize(NCL);
        claun.resize(NCL);
        cends.resize(NCL);
        for (int k = 0; k < T.NC; k++)
            if (cu[T.ccell[k]] >= 0)
                ccon[T.ccell[k]].push_back(k);
        for (int k = 0; k < T.NNo; k++)
            if (cu[T.nc[k]] >= 0)
                cnode[T.nc[k]].push_back(k);
        for (int k = 0; k < T.NL; k++)
            if (cu[T.lcell[k]] >= 0)
                claun[T.lcell[k]].push_back(k);
        for (int k = 0; k < T.NE; k++)
            if (cu[T.ecell[k]] >= 0)
                cends[T.ecell[k]].push_back(k);
        gm.assign((size_t)H * C * 3, -1);
        gc.assign((size_t)H * C * 3, 0);
        for (int i = 0; i < NU; i++)
            if (uf[i] >= 0) {
                int g = tl(uf[i], T) * 3 + g3(T.ps[uf[i]]);
                gm[g] = ctl[uf[i]];
                gc[g]++;
            }
        on = true;
    }

    static int tl(int c, Timer &T) { return (T.py[c] - 1) * C + T.px[c] - 1; }

    int cell(int u) const { return ul[u] >= 0 ? ul[u] : uf[u]; }

    // wires of a pin at tile t, slot s: 0 LUT input, 1 register input, 2 enable, 3 set/reset
    void wires(int kd, int t, int s, VI &o) const {
        o.clear();
        const int b = t * W;
        if (kd < 2) {
            for (int q = 0; q < 4; q++)
                o.push_back(b + nm_[q * 8 + s]);
            if (kd == 1)
                o.push_back(b + nm_[32 + s]);
        } else
            o.push_back(b + nm_[(kd == 2 ? 40 : 43) + g3(s)]);
    }

    int src(int c, int t, int s) const { return t * W + nm_[(ctl[c] >= 0 ? 54 : 46) + s]; }

    // the same wire of another slot of another tile
    int moved(int node, int t1, int s1, int t2, int s2) const {
        const int w = node - t1 * W;
        for (int q = 0; q < 5; q++)
            if (w == nm_[q * 8 + s1])
                return t2 * W + nm_[q * 8 + s2];
        if (w == nm_[40 + g3(s1)])
            return t2 * W + nm_[40 + g3(s2)];
        if (w == nm_[43 + g3(s1)])
            return t2 * W + nm_[43 + g3(s2)];
        printf("wire %s of a moved cell is not known\n", nm[w].c_str());
        exit(8);
    }

    bool regok(int c, int t, int s, int leave = -1) const {
        if (!(tile[t] & 2))
            return false;
        const int g = t * 3 + g3(s);
        if (gfix[g] >= 0 && gfix[g] != ctl[c])
            return false;
        const bool rest = gc[g] - (leave >= 0 ? 1 : 0) > 0;
        if (!rest && gfix[g] < 0)
            return !safe;
        return !rest || gm[g] == ctl[c];
    }

    // may unit u go to t,s, whose present unit v (or -1) goes to where u is?
    bool may(int u, int v, int t, int s, Timer &T) const {
        const int cu_ = cell(u), t0 = tl(cu_, T), s0 = T.ps[cu_];
        if (!(tile[t] & 1) || (t == t0 && s == s0))
            return false;
        const int f = uf[u], fv = v >= 0 ? uf[v] : -1;
        const int ga = t * 3 + g3(s), gb = t0 * 3 + g3(s0);
        if (ga == gb)
            return true;
        if (f >= 0 && !regok(f, t, s, fv))
            return false;
        if (fv >= 0 && !regok(fv, t0, s0, f))
            return false;
        return true;
    }

    // moves the cells and their wires; slots are set by the caller
    void put(int u, int t, int s, Timer &T) {
        for (int c : {ul[u], uf[u]})
            if (c >= 0) {
                const int t1 = tl(c, T), s1 = T.ps[c];
                for (int k : ccon[c])
                    if (T.cnet[k] >= 0)
                        for (int j = T.co[k]; j < T.co[k + 1]; j++)
                            T.cn[j] = moved(T.cn[j], t1, s1, t, s);
                T.py[c] = t / C + 1;
                T.px[c] = t % C + 1;
                T.ps[c] = s;
                for (int k : claun[c])
                    T.lt[k] = T.ct[T.lclk[k] * 20868 + T.py[c] * 188 + T.px[c] + T.lsh[k]];
                for (int k : cends[c])
                    T.et[k] = T.ct[T.eclk[k] * 20868 + T.py[c] * 188 + T.px[c] + T.esh[k]];
            }
    }

    void take(int u, Timer &T, int d) {
        const int f = uf[u];
        if (f < 0)
            return;
        const int g = tl(f, T) * 3 + g3(T.ps[f]);
        gc[g] += d;
        gm[g] = gc[g] > 0 ? ctl[f] : -1;
    }

    void swapto(int u, int t, int s, Timer &T) {
        const int c = cell(u), t0 = tl(c, T), s0 = T.ps[c], v = slot[(size_t)t * 8 + s];
        take(u, T, -1);
        if (v >= 0)
            take(v, T, -1);
        put(u, t, s, T);
        if (v >= 0)
            put(v, t0, s0, T);
        take(u, T, 1);
        if (v >= 0)
            take(v, T, 1);
        slot[(size_t)t * 8 + s] = u;
        slot[(size_t)t0 * 8 + s0] = v;
    }

    // the net's source and sinks as the cells stand now; ways to sinks that stay are kept
    unordered_map<int, int> h;
    vector<pair<int, int>> tmp_;

    void renet(int i, Timer &T) {
        Net &n = N[i];
        int s = n.s;
        for (int c : {srcc[i]})
            if (c >= 0)
                s = src(c, tl(c, T), T.ps[c]);
        if (s != n.s) {
            n.s = s;
            n.whole = true;
        }
        h.clear();
        for (int k = 0; k < n.ns(); k++)
            h[n.tg[n.to[k]]] = k;
        vector<pair<int, int>> ks;
        VI tg, to(1, 0), got;
        vector<float> cr;
        VI w;
        unordered_map<int, char> seen;
        auto add = [&](const VI &q) {
            if (!seen.emplace(q[0], 1).second)
                return;
            auto z = h.find(q[0]);
            for (int x : q)
                tg.push_back(x);
            to.push_back(tg.size());
            if (z != h.end() && n.to[z->second + 1] - n.to[z->second] == (int)q.size()) {
                got.push_back(n.got[z->second]);
                cr.push_back(n.cr[z->second]);
            } else {
                got.push_back(-1);
                cr.push_back(.05f);
            }
        };
        for (auto &q : fx[i])
            add(q);
        for (auto &q : mp[i]) {
            wires(q.second, tl(q.first, T), T.ps[q.first], w);
            add(w);
        }
        n.tg.swap(tg);
        n.to.swap(to);
        n.got.swap(got);
        n.cr.swap(cr);
        n.r0 = n.r1 = n.s / W / C;
        n.c0 = n.c1 = n.s / W % C;
        for (int k = 0; k < n.ns(); k++) {
            int u = n.tg[n.to[k]] / W;
            n.r0 = min(n.r0, u / C);
            n.r1 = max(n.r1, u / C);
            n.c0 = min(n.c0, u % C);
            n.c1 = max(n.c1, u % C);
        }
        n.key = 0;
    }

    VI srcc;

    void sources() {
        srcc.assign(N.size(), -1);
        for (int c = 0; c < NCL; c++)
            if (onet[c] >= 0)
                srcc[onet[c]] = c;
    }
};