// rtime.h : timing of a routing inside the router, by the rules of sta.py: wire delays from the
// routed trees (Gowin's table, fan-out, crossings), then the circuit level by level.
// STATICDIR (gstaexp.py): the circuit. NAME.tim (rtx.py): which connection of the circuit hangs on
// which net and input wire. Whole numbers of 2^-20 ns, as in gstaeng.cs.
struct Timer {
    static const int NEG = -(1 << 30), BIG = 1 << 30;
    static constexpr double UN = 1048576.;
    VI lv, nc, c0, csrc, ccell, a0, ac, ak, lcell, lsh, lclk, o0, on, ok, ec, ecell, esh, eclk, ed,
        es, rows, ct, py, px, ps, cnet, cx, cy, clet, co, cn, cl2;
    int NNo = 0, NC = 0, NE = 0, NL = 0;

    // delay of a wire at each of its reading places; ratio class; ratio per fan-out
    struct RF {
        float r, f;
    };

    vector<RF> tap;
    vector<unsigned char> tk;
    vector<RF> self;
    vector<unsigned char> selfk;
    vector<vector<RF>> ratio;
    VI wx, wy, cl, arr, esl, nsl, csl, lt, et, pick;
    vector<VI> byn;
    vector<int> cb;
    int st[4], n0[4], n1[4], worst = 0;
    bool ok_ = false;
    int rel[4] = {20971520, 20934820, 20934820, 10485760};
    bool RMAX = false;
    double tw = 0, tl = 0;

    static VI ri(const string &f) {
        FILE *q = fopen(f.c_str(), "rb");
        if (!q) {
            printf("no file %s\n", f.c_str());
            exit(6);
        }
        fseek(q, 0, SEEK_END);
        long n = ftell(q) / 4;
        rewind(q);
        VI a(n);
        if (fread(a.data(), 4, n, q) != (size_t)n)
            exit(6);
        fclose(q);
        return a;
    }

    vector<string> cls;
    vector<pair<int, int>> RX, CX;

    struct WV {
        double r, f;
    };

    vector<pair<string, WV>> XW, XF;

    WV get(const vector<pair<string, WV>> &m, const string &k, const string &alt = "") {
        for (auto &x : m)
            if (x.first == k)
                return x.second;
        if (alt.size())
            return get(m, alt);
        printf("no delay for %s\n", k.c_str());
        exit(6);
    }

    int flag(int r0, int q0, int a, int b) {
        int fl = 0;
        for (auto &p : RX)
            if (min(r0, a) <= p.first && p.first < max(r0, a))
                fl = p.second;
        for (auto &p : CX)
            if (min(q0, b) <= p.first && p.first < max(q0, b))
                fl = p.second;
        return fl;
    }

    vector<string> rn;

    int rc(const string &n) {
        for (size_t i = 0; i < rn.size(); i++)
            if (rn[i] == n)
                return i;
        rn.push_back(n);
        return rn.size() - 1;
    }

    // delay without the part that grows with the fan-out; k: which ratio
    RF one(int x, int u, unsigned char &k) {
        const int w = x % W, r0 = x / W / C, q0 = x / W % C, a = u / C, b = u % C;
        const string &c = cls[w];
        if (c == "F" || c == "Q" || c == "OF") {
            k = c == "F" ? 0 : c == "Q" ? 1 : 2;
            return {0, 0};
        }
        if (c != "X0" && c != "X1" && c != "X2" && c != "X8") {
            k = 255;
            return {.55f, .55f};
        }
        int A = a, B = b;
        const string &n = nm[w];
        if ((n[0] == 'N' || n[0] == 'S' || n[0] == 'E' || n[0] == 'W') &&
            (n[1] == '2' || n[1] == '8')) {
            int l = n[1] - '0';
            A = r0;
            B = q0;
            if (n[0] == 'N')
                A = max(0, r0 - l);
            if (n[0] == 'S')
                A = min(H - 1, r0 + l);
            if (n[0] == 'W')
                B = max(0, q0 - l);
            if (n[0] == 'E')
                B = min(C - 1, q0 + l);
        }
        auto t3 = [](int f) {
            return f == 2 || f == 4 || f == 6;
        };
        const int f1 = flag(r0, q0, a, b);
        int fl = t3(f1) ? f1 : flag(r0, q0, A, B);
        string base = c;
        double kk = 1;
        WV cut{0, 0};
        bool isc = false;
        if (t3(fl) && !t3(f1))
            fl = 0;
        const WV ld = get(XW, "X8_LOAD_DERATE");
        static const char *KN[] = {"", "",          "_VBUF_EBR", "", "_VBUF_DSP",
                                   "", "_HBUF_VIQ", "_HOS_RPT",  "", "_HOS_SPINE"};
        if (t3(fl) && c != "X0") {
            base = c + KN[fl];
            kk = 1.1;
            if (c == "X8") {
                int at = -1;
                for (auto &p : RX)
                    if (p.second == fl && min(r0, a) <= p.first && p.first < max(r0, a) && at < 0)
                        at = abs(p.first - r0);
                for (auto &p : CX)
                    if (p.second == fl && min(q0, b) <= p.first && p.first < max(q0, b) && at < 0)
                        at = abs(p.first - q0);
                if (at < 0) {
                    puts("crossing not found");
                    exit(6);
                }
                cut = {(8 - at) * ld.r, (8 - at) * ld.f};
                isc = cut.r != 0;
            }
        }
        if (c == "X8" && !isc) {
            int far = -1;
            for (auto &p : RX)
                if ((p.second == 2 || p.second == 4) && min(r0, A) <= p.first &&
                    p.first < max(r0, A) && far < 0)
                    far = abs(p.first - r0);
            for (auto &p : CX)
                if (p.second == 6 && min(q0, B) <= p.first && p.first < max(q0, B) && far < 0)
                    far = abs(p.first - q0);
            if (far >= 0 && !t3(fl))
                cut = {(8 - far) * ld.r, (8 - far) * ld.f};
        }
        WV v = get(XW, base);
        double r = v.r * kk - cut.r, f = v.f * kk - cut.f;
        if ((fl == 7 || fl == 9) && c != "X0") {
            WV z = get(XW, c + KN[fl]);
            r += z.r;
            f += z.f;
        }
        k = rc(base);
        return {(float)(.9 * r), (float)(.9 * f)};
    }

    void load(const string &dir, const string &tim, const string &wires, int nth) {
        lv = ri(dir + "/lv");
        nc = ri(dir + "/nc");
        c0 = ri(dir + "/c0");
        csrc = ri(dir + "/csrc");
        ccell = ri(dir + "/ccell");
        a0 = ri(dir + "/a0");
        ac = ri(dir + "/ac");
        ak = ri(dir + "/ak");
        lcell = ri(dir + "/lcell");
        lsh = ri(dir + "/lsh");
        lclk = ri(dir + "/lclk");
        o0 = ri(dir + "/o0");
        on = ri(dir + "/on");
        ok = ri(dir + "/ok");
        ec = ri(dir + "/ec");
        ecell = ri(dir + "/ecell");
        esh = ri(dir + "/esh");
        eclk = ri(dir + "/eclk");
        ed = ri(dir + "/ed");
        es = ri(dir + "/es");
        rows = ri(dir + "/rows");
        ct = ri(dir + "/ct");
        NNo = nc.size();
        NC = csrc.size();
        NE = ec.size();
        NL = lcell.size();
        VI z = ri(tim);
        size_t p = 5;
        auto tk_ = [&](VI &a, size_t n) {
            a.assign(z.begin() + p, z.begin() + p + n);
            p += n;
        };
        if (z[0] != 0x74696d31 || z[2] != NC || z[4] != (int)N.size()) {
            printf("%s does not belong here\n", tim.c_str());
            exit(6);
        }
        tk_(py, z[1]);
        tk_(px, z[1]);
        tk_(ps, z[1]);
        tk_(cnet, NC);
        tk_(cx, NC);
        tk_(cy, NC);
        tk_(clet, NC);
        tk_(co, NC + 1);
        tk_(cn, z[3]);
        tk_(cl2, z[3]);
        byn.assign(N.size(), VI());
        for (int c = 0; c < NC; c++)
            if (cnet[c] >= 0)
                byn[cnet[c]].push_back(c);
        cb.resize(lv.size());
        for (size_t l = 0; l < lv.size(); l++)
            cb[l] = c0[lv[l]];
        wx = cx;
        wy = cy;
        cl = clet;
        arr.resize(4 * (size_t)NNo);
        esl.resize(2 * (size_t)NC);
        nsl.resize(2 * (size_t)NNo);
        csl.resize(NC);
        lt.resize(NL);
        et.resize(NE);
        pick.assign(NC, -1);
        clocks();
        ifstream q(wires);
        string a, b;
        double r, f;
        while (q >> a) {
            if (a == "C") {
                q >> b;
                cls.push_back(b);
            } else if (a == "R" || a == "K") {
                int i, j;
                q >> i >> j;
                (a == "R" ? RX : CX).push_back({i, j});
            } else {
                q >> b >> r >> f;
                (a == "W" ? XW : XF).push_back({b, {r, f}});
            }
        }
        // all ratio classes known before the threads start
        rn = {"F", "Q", "OFX"};
        tap.resize(al.size());
        tk.resize(al.size());
        self.resize((size_t)H * C * W);
        selfk.resize(self.size());
        {
            unsigned char k;
            for (int w = 0; w < W; w++)
                for (int y : {5, 27, 28, 29, 54, 55, 56, 57, 90})
                    for (int x = 0; x < C; x++)
                        for (int i = as_[(y * C + x) * W + w]; i < as_[(y * C + x) * W + w + 1];
                             i++)
                            one((y * C + x) * W + w, al[i] / NS, k);
            for (int y = 0; y < H; y++)
                for (int w = 0; w < W; w++)
                    for (int x : {3, 40, 100, 160}) {
                        size_t n = ((size_t)y * C + x) * W + w;
                        one(n, n / W, k);
                        for (int i = as_[n]; i < as_[n + 1]; i++)
                            one(n, al[i] / NS, k);
                    }
        }
        const size_t nr = rn.size();
        vector<thread> th;
        for (int t = 0; t < nth; t++)
            th.emplace_back([&, t] {
                const size_t NN = self.size();
                for (size_t x = NN * t / nth; x < NN * (t + 1) / nth; x++) {
                    if ((int)(x % W) >= W)
                        continue;
                    self[x] = one(x, x / W, selfk[x]);
                    for (int i = as_[x]; i < as_[x + 1]; i++)
                        tap[i] = one(x, al[i] / NS, tk[i]);
                }
            });
        for (auto &x : th)
            x.join();
        if (rn.size() != nr) {
            puts("ratio classes came late");
            exit(6);
        }
        ratio.assign(rn.size(), vector<RF>(4096));
        for (size_t k = 0; k < rn.size(); k++)
            for (int n = 0; n < 4096; n++) {
                string sfx = n < 5    ? "_range_1_5"
                             : n < 9  ? "_range_5_9"
                             : n < 13 ? "_range_9_13"
                                      : "";
                WV v = get(XF, "FAN_RATIO_" + rn[k] + sfx, "FAN_RATIO_" + rn[k]);
                ratio[k][n] = {(float)(.9 * v.r * n), (float)(.9 * v.f * n)};
            }
        ok_ = true;
        RMAX = getenv("RMAX") != 0;
    }

    void clocks() {
        for (int k = 0; k < NL; k++) {
            int i = lcell[k];
            lt[k] = ct[lclk[k] * 20868 + py[i] * 188 + px[i] + lsh[k]];
        }
        for (int k = 0; k < NE; k++) {
            int i = ecell[k];
            et[k] = ct[eclk[k] * 20868 + py[i] * 188 + px[i] + esh[k]];
        }
    }

    inline RF at(int x, int u, int n) const {
        RF v;
        unsigned char k;
        if (as_[x] == as_[x + 1]) {
            v = self[x];
            k = selfk[x];
        } else {
            int i = as_[x];
            while (al[i] / NS != u)
                i++;
            v = tap[i];
            k = tk[i];
        }
        if (k != 255) {
            const RF &q = ratio[k][n];
            v.r += q.r;
            v.f += q.f;
        }
        return v;
    }

    // per thread: marks and delays of the wires of the net in hand
    struct Wk {
        int *fan;
        RF *d;
        uint32_t *mk;
        uint32_t s = 0;
    };

    vector<Wk> wk;

    void netdelay(int i, Wk &t) {
        const Net &n = N[i];
        if (byn[i].empty())
            return;
        const uint32_t s = ++t.s;
        t.mk[n.s] = s;
        t.fan[n.s] = 0;
        t.d[n.s] = {0, 0};
        for (auto &e : n.e) {
            t.mk[e.second] = s;
            t.fan[e.second] = 0;
        }
        for (auto &e : n.e)
            t.fan[e.first]++;
        for (auto &e : n.e) {
            RF v = at(e.first, e.second / W, t.fan[e.first]), &p = t.d[e.first];
            t.d[e.second] = {p.r + v.r, p.f + v.f};
        }
        for (int c : byn[i]) {
            int b = -1;
            for (int j = co[c]; j < co[c + 1]; j++)
                if (t.mk[cn[j]] == s &&
                    (b < 0 || (RMAX && cl2[j] == cl2[b] ? t.d[cn[j]].r > t.d[cn[b]].r
                                                        : t.d[cn[j]].r < t.d[cn[b]].r)))
                    b = j;
            pick[c] = b;
            if (b < 0) {
                wx[c] = wy[c] = 3 * (int)UN;
                cl[c] = 0;
                continue;
            }
            wx[c] = cx[c] + (int)lrint(t.d[cn[b]].r * UN);
            wy[c] = cy[c] + (int)lrint(t.d[cn[b]].f * UN);
            cl[c] = cl2[b];
        }
    }

    void levels() {  // forwards, ends, backwards
        for (int n = 0; n < NNo; n++) {
            int r[4] = {NEG, NEG, NEG, NEG};
            const int s = ps[nc[n]];
            for (int p = a0[n]; p < a0[n + 1]; p++) {
                int c = ac[p], k = ak[p];
                if (c < 0) {
                    int q = -1 - c, t = lt[q], o = lclk[q] ? 2 : 0;
                    r[o] = max(r[o], t + rows[k * 16 + s * 2]);
                    r[o + 1] = max(r[o + 1], t + rows[k * 16 + s * 2 + 1]);
                    continue;
                }
                const int *a = &arr[4 * (size_t)csrc[c]];
                if (k < 0)
                    k = cl[c] < 4 ? cl[c] : 0;
                const int x = rows[k * 16 + s * 2], y = rows[k * 16 + s * 2 + 1];
                for (int o = 0; o < 4; o += 2)
                    if (a[o] > NEG) {
                        int m = max(a[o] + wx[c], a[o + 1] + wy[c]);
                        r[o] = max(r[o], m + x);
                        r[o + 1] = max(r[o + 1], m + y);
                    }
            }
            memcpy(&arr[4 * (size_t)n], r, 16);
        }
        fill(esl.begin(), esl.end(), BIG);
        fill(nsl.begin(), nsl.end(), BIG);
        for (int q = 0; q < 4; q++) {
            st[q] = BIG;
            n0[q] = n1[q] = 0;
        }
        for (int e = 0; e < NE; e++) {
            const int c = ec[e], L = cl[c], k2 = eclk[e];
            const int *a = &arr[4 * (size_t)csrc[c]];
            int s0 = es[2 * e], s1 = es[2 * e + 1];
            if (ed[e] & 1) {
                if (L < 4) {
                    int z = ps[ecell[e]], m = max(rows[L * 16 + z * 2], rows[L * 16 + z * 2 + 1]);
                    s0 += m;
                    s1 += m;
                } else if (L == 4) {
                    s0 = 214958;
                    s1 = 274727;
                } else if (ed[e] & 2) {
                    s0 = -9437;
                    s1 = -11534;
                }
            }
            for (int k = 0; k < 2; k++) {
                if (a[2 * k] <= NEG)
                    continue;
                const int h = k * 2 + k2,
                          sl = rel[h] + et[e] -
                               max(a[2 * k] + wx[c] + s0, a[2 * k + 1] + wy[c] + s1);
                esl[2 * c + k] = min(esl[2 * c + k], sl);
                st[h] = min(st[h], sl);
                n0[h] += sl < 0;
                n1[h] += sl < 1048576;
            }
        }
        for (int c = NC - 1; c >= 0; c--) {
            const int n = csrc[c];
            const int *a = &arr[4 * (size_t)n];
            int s[2] = {esl[2 * c], esl[2 * c + 1]};
            const int wm = max(wx[c], wy[c]), lr = cl[c] < 4 ? cl[c] : 0;
            for (int o = o0[c]; o < o0[c + 1]; o++) {
                const int m = on[o];
                int k = ok[o];
                if (k < 0)
                    k = lr;
                const int z = ps[nc[m]], x = max(rows[k * 16 + z * 2], rows[k * 16 + z * 2 + 1]);
                const int *b = &arr[4 * (size_t)m];
                for (int q = 0; q < 2; q++)
                    if (nsl[2 * m + q] < BIG && a[2 * q] > NEG)
                        s[q] = min(s[q], max(b[2 * q], b[2 * q + 1]) + nsl[2 * m + q] -
                                             max(a[2 * q], a[2 * q + 1]) - wm - x);
            }
            for (int q = 0; q < 2; q++)
                nsl[2 * n + q] = min(nsl[2 * n + q], s[q]);
            csl[c] = min(s[0], s[1]);
        }
        worst = min(min(st[0], st[1]), min(st[2], st[3]));
    }

    void run(int nth, const VI *only = 0) {
        double t0 = now();
        if (wk.empty()) {
            wk.resize(nth);
            for (auto &t : wk) {
                t.fan = big<int>(self.size());
                t.d = big<RF>(self.size());
                t.mk = big<uint32_t>(self.size());
            }
        }
        const int m = only ? only->size() : N.size();
        if (m < 200)
            for (int i = 0; i < m; i++)
                netdelay(only ? (*only)[i] : i, wk[0]);
        else {
            atomic<int> q(0);
            vector<thread> th;
            for (int k = 0; k < nth; k++)
                th.emplace_back([&, k] {
                    int i;
                    while ((i = q.fetch_add(64)) < m)
                        for (int j = i; j < min(i + 64, m); j++)
                            netdelay(only ? (*only)[j] : j, wk[k]);
                });
            for (auto &x : th)
                x.join();
        }
        tw += now() - t0;
        t0 = now();
        levels();
        tl += now() - t0;
    }

    // ---- small changes: only the cells behind the changed wires are worked out again; everything
    // can be taken back
    VI lev, cend;
    vector<float> esc;
    double score = 0;
    float TAU = .1f, REF = 1; /* REF follows the worst slack, ends 2 ns better do not count */
    vector<vector<int>> bk;
    vector<char> mark;

    struct UA {
        int n, a[4];
    };

    struct UW {
        int c, x, y, l, p;
    };

    struct UE {
        int e;
        float s;
    };

    vector<UA> ua;
    vector<UW> uw;
    vector<UE> ue;
    double score0 = 0;
    long touched = 0;

    inline float endcost(int e) {
        const int c = ec[e], L = cl[c], k2 = eclk[e];
        const int *a = &arr[4 * (size_t)csrc[c]];
        int s0 = es[2 * e], s1 = es[2 * e + 1];
        if (ed[e] & 1) {
            if (L < 4) {
                int z = ps[ecell[e]], m = max(rows[L * 16 + z * 2], rows[L * 16 + z * 2 + 1]);
                s0 += m;
                s1 += m;
            } else if (L == 4) {
                s0 = 214958;
                s1 = 274727;
            } else if (ed[e] & 2) {
                s0 = -9437;
                s1 = -11534;
            }
        }
        // rf to rf has half the period: counts double
        float v = 0;
        for (int k = 0; k < 2; k++) {
            if (a[2 * k] <= NEG)
                continue;
            const int h = k * 2 + k2,
                      sl = rel[h] + et[e] - max(a[2 * k] + wx[c] + s0, a[2 * k + 1] + wy[c] + s1);
            float q = sl / 1048576.f;
            if (h == 3)
                q *= 2;
            if (q < REF + 2)
                v += expf((REF - q) / TAU);
        }
        return v;
    }

    void incinit() {
        lev.resize(NNo);
        for (size_t l = 0; l + 1 < lv.size(); l++)
            for (int n = lv[l]; n < lv[l + 1]; n++)
                lev[n] = l;
        cend.assign(NC, -1);
        esc.assign(NE, 0);
        nxe.assign(NE, -1);
        for (int e = 0; e < NE; e++) {
            nxe[e] = cend[ec[e]];
            cend[ec[e]] = e;
        }
        bk.assign(lv.size(), VI());
        mark.assign(NNo, 0);
        rescore();
    }

    VI nxe;

    void follow() {
        float m = 0;
        for (float v : esc)
            m = max(m, v);
        const float q = m > 0 ? REF - TAU * logf(m) : REF + 2;
        if (fabsf(q - REF) > .2f) {
            REF = q;
            rescore();
        }
    }

    void rescore() {
        score = 0;
        for (int e = 0; e < NE; e++)
            score += esc[e] = endcost(e);
    }

    inline void node(int n, int *r) {
        r[0] = r[1] = r[2] = r[3] = NEG;
        const int s = ps[nc[n]];
        for (int p = a0[n]; p < a0[n + 1]; p++) {
            int c = ac[p], k = ak[p];
            if (c < 0) {
                int q = -1 - c, t = lt[q], o = lclk[q] ? 2 : 0;
                r[o] = max(r[o], t + rows[k * 16 + s * 2]);
                r[o + 1] = max(r[o + 1], t + rows[k * 16 + s * 2 + 1]);
                continue;
            }
            const int *a = &arr[4 * (size_t)csrc[c]];
            if (k < 0)
                k = cl[c] < 4 ? cl[c] : 0;
            const int x = rows[k * 16 + s * 2], y = rows[k * 16 + s * 2 + 1];
            for (int o = 0; o < 4; o += 2)
                if (a[o] > NEG) {
                    int m = max(a[o] + wx[c], a[o + 1] + wy[c]);
                    r[o] = max(r[o], m + x);
                    r[o + 1] = max(r[o + 1], m + y);
                }
        }
    }

    void push(int c) {
        for (int o = o0[c]; o < o0[c + 1]; o++) {
            int m = on[o];
            if (!mark[m]) {
                mark[m] = 1;
                bk[lev[m]].push_back(m);
            }
        }
        for (int e = cend[c]; e >= 0; e = nxe[e])
            dirt.push_back(e);
    }

    VI dirt;

    /// new wires of the nets in L -> new score; begin with nothing to take back
    double change(const VI &L, const VI *nodes = 0, const VI *ends = 0) {
        ua.clear();
        uw.clear();
        ue.clear();
        dirt.clear();
        score0 = score;
        if (nodes)
            for (int n : *nodes)
                if (!mark[n]) {
                    mark[n] = 1;
                    bk[lev[n]].push_back(n);
                }
        if (ends)
            for (int e : *ends)
                dirt.push_back(e);
        for (int i : L) {
            const size_t z = uw.size();
            for (int c : byn[i])
                uw.push_back({c, wx[c], wy[c], cl[c], pick[c]});
            netdelay(i, wk[0]);
            for (size_t j = z; j < uw.size(); j++) {
                const UW &q = uw[j];
                if (wx[q.c] != q.x || wy[q.c] != q.y || cl[q.c] != q.l)
                    push(q.c);
            }
        }
        return spread();
    }

    double spread() {
        for (size_t l = 0; l < bk.size(); l++) {
            for (size_t j = 0; j < bk[l].size(); j++) {
                const int n = bk[l][j];
                mark[n] = 0;
                int r[4];
                node(n, r);
                int *a = &arr[4 * (size_t)n];
                touched++;
                if (memcmp(a, r, 16)) {
                    UA u;
                    u.n = n;
                    memcpy(u.a, a, 16);
                    ua.push_back(u);
                    memcpy(a, r, 16);
                    for (int c = c0[n]; c < c0[n + 1]; c++)
                        push(c);
                }
            }
            bk[l].clear();
        }
        for (int e : dirt) {
            float v = endcost(e);
            if (v != esc[e]) {
                ue.push_back({e, esc[e]});
                score += (double)v - esc[e];
                esc[e] = v;
            }
        }
        return score;
    }

    void back() {
        for (size_t j = uw.size(); j--;) {
            const UW &q = uw[j];
            wx[q.c] = q.x;
            wy[q.c] = q.y;
            cl[q.c] = q.l;
            pick[q.c] = q.p;
        }
        for (size_t j = ua.size(); j--;)
            memcpy(&arr[4 * (size_t)ua[j].n], ua[j].a, 16);
        for (size_t j = ue.size(); j--;)
            esc[ue[j].e] = ue[j].s;
        score = score0;
    }

    /// connections of the slowest path into end e
    void path(int e, VI &P) {
        int c = ec[e];
        P.clear();
        int k =
            arr[4 * (size_t)csrc[c]] > NEG && (arr[4 * (size_t)csrc[c] + 2] <= NEG ||
                                               rel[eclk[e]] - arr[4 * (size_t)csrc[c]] <
                                                   rel[2 + eclk[e]] - arr[4 * (size_t)csrc[c] + 2])
                ? 0
                : 2;
        for (int g = 0; g < 200; g++) {
            P.push_back(c);
            const int n = csrc[c], s = ps[nc[n]];
            int b = NEG, bc = -1;
            for (int p = a0[n]; p < a0[n + 1]; p++) {
                int q = ac[p], r = ak[p];
                if (q < 0)
                    continue;
                const int *a = &arr[4 * (size_t)csrc[q]];
                if (a[k] <= NEG)
                    continue;
                if (r < 0)
                    r = cl[q] < 4 ? cl[q] : 0;
                int m = max(a[k] + wx[q], a[k + 1] + wy[q]) +
                        max(rows[r * 16 + s * 2], rows[r * 16 + s * 2 + 1]);
                if (m > b) {
                    b = m;
                    bc = q;
                }
            }
            if (bc < 0)
                break;
            c = bc;
        }
    }

    string say() {
        char b[400];
        sprintf(b, "gpu %.3f rf %.3f to rf %.3f to gpu %.3f | below 0: %d %d %d %d, below 1 ns %d",
                st[0] / UN, st[3] / UN, st[1] / UN, st[2] / UN, n0[0], n0[3], n0[1], n0[2],
                n1[0] + n1[1] + n1[2] + n1[3]);
        return b;
    }
};