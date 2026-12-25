// gmods.cs : modules in the placer: module of every group, swaps of equal modules (lanes, caches
// ..) with their hard blocks, swaps of two rectangles
using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Text.RegularExpressions;

static partial class T3
{
    public static int NMOD;
    public static int[] gmod;
    public static string[] mname;
    public static double[] mw;
    static int[][] gcell;
    static int[] gn0,
        gnn,
        gt0,
        gc0,
        gcl,
        uo;
    static string[] nm;

    class Fam
    {
        public string key;
        public SortedDictionary<int, Dictionary<string, int>> mem =
            new SortedDictionary<int, Dictionary<string, int>>();
        public Dictionary<int, int[][]> pairs = new Dictionary<int, int[][]>();
        public int[] ids;
    }

    static List<Fam> fams = new List<Fam>();
    static int SWP = (int)E("SWP", 0),
        RSW = (int)E("RSW", 0);
    static double SEND = E("SEND", 0.85),
        ST = E("ST", 4);
    public static long sT,
        sA,
        rT,
        rA;
    public static double sG,
        rG,
        tMod;
    public static List<int[]> pend = new List<int[]>();
    static int[] nst,
        cst;
    static int stp;
    static List<int> ln = new List<int>(),
        lc = new List<int>();

    public static void ModLoad()
    {
        gn0 = I("gn0");
        gnn = I("gnn");
        gt0 = I("gt0");
        int nc = k.Length;
        nst = new int[qf.Length];
        cst = new int[NC];
        uo = new int[nc];
        for (int i = 0; i < nc; i++)
            uo[i] = -1;
        for (int u = 0; u < un.Length; u++)
            foreach (int i in un[u])
                uo[i] = u;
        var tmp = new List<int>[NG];
        for (int i = 0; i < nc; i++)
            if (cg[i] >= 0)
            {
                if (tmp[cg[i]] == null)
                    tmp[cg[i]] = new List<int>();
                tmp[cg[i]].Add(i);
            }
        gcell = new int[NG][];
        for (int g = 0; g < NG; g++)
            gcell[g] = tmp[g] == null ? new int[0] : tmp[g].ToArray();
        gc0 = new int[NG + 1];
        for (int c = 0; c < NC; c++)
            if (cf[c] < 0)
            {
                int a = cg[tdrv[cs[c]]],
                    b = cg[ci[c]];
                if (a >= 0)
                    gc0[a + 1]++;
                if (b >= 0 && b != a)
                    gc0[b + 1]++;
            }
        for (int g = 0; g < NG; g++)
            gc0[g + 1] += gc0[g];
        gcl = new int[gc0[NG]];
        var at = (int[])gc0.Clone();
        for (int c = 0; c < NC; c++)
            if (cf[c] < 0)
            {
                int a = cg[tdrv[cs[c]]],
                    b = cg[ci[c]];
                if (a >= 0)
                    gcl[at[a]++] = c;
                if (b >= 0 && b != a)
                    gcl[at[b]++] = c;
            }
        gmod = new int[NG];
        string f = Path.Combine(dir, "names");
        if (!File.Exists(f))
        {
            NMOD = 1;
            mname = new[] { "" };
            mw = new double[1];
            SWP = 0;
            return;
        }
        nm = File.ReadAllLines(f);
        if (nm.Length < nc)
            throw new Exception("names: " + nm.Length + " lines for " + nc + " cells");
        var pa = new string[NG];
        var cnt = new Dictionary<string, int>();
        for (int g = 0; g < NG; g++)
        {
            string n = gcell[g].Length > 0 ? nm[gcell[g][0]] : "";
            int p = n.LastIndexOf('/');
            pa[g] = p < 0 ? "" : n.Substring(0, p);
            int v;
            cnt.TryGetValue(pa[g], out v);
            cnt[pa[g]] = v + 1;
        }
        int MINM = (int)E("MINM", 64);
        while (true)
        {
            string w0 = null;
            foreach (var z in cnt)
                if (z.Value < MINM && z.Key != "" && (w0 == null || z.Key.Length > w0.Length))
                    w0 = z.Key;
            if (w0 == null)
                break;
            int p = w0.LastIndexOf('/');
            string up = p < 0 ? "" : w0.Substring(0, p);
            int v;
            cnt.TryGetValue(up, out v);
            cnt[up] = v + cnt[w0];
            cnt.Remove(w0);
            for (int g = 0; g < NG; g++)
                if (pa[g] == w0)
                    pa[g] = up;
        }
        var id = new Dictionary<string, int>();
        var ml = new List<string>();
        for (int g = 0; g < NG; g++)
        {
            int v;
            if (!id.TryGetValue(pa[g], out v))
            {
                id[pa[g]] = v = ml.Count;
                ml.Add(pa[g]);
            }
            gmod[g] = v;
        }
        mname = ml.ToArray();
        NMOD = ml.Count;
        mw = null;
        if (SWP > 0)
        {
            var fd = new Dictionary<string, Fam>();
            var rx = new Regex(@"\[(\d+)\]");
            for (int i = 0; i < nc; i++)
            {
                if (cg[i] < 0 && uo[i] < 0)
                    continue;
                string n = nm[i];
                int p = n.LastIndexOf('/');
                if (p < 0)
                    continue;
                foreach (Match m in rx.Matches(n))
                {
                    if (m.Index > p)
                        break;
                    string pre = n.Substring(0, m.Index);
                    if (pre.EndsWith("core") || pre.EndsWith("cores"))
                        continue;
                    int x = int.Parse(m.Groups[1].Value);
                    string rest = n.Substring(m.Index + m.Length);
                    Put(fd, pre, x, rest, i);
                    int sl = rest.IndexOf('/');
                    if (sl > 0)
                        Put(fd, pre + "[*]" + rest.Substring(0, sl), x, rest, i);
                    if (pre.EndsWith("lane"))
                    {
                        Put(fd, "LANE", x, pre + rest, i);
                        break;
                    }
                }
            }
            foreach (var z in fd.Values)
            {
                if (z.mem.Count < 2)
                    continue;
                z.ids = new int[z.mem.Count];
                z.mem.Keys.CopyTo(z.ids, 0);
                int c0 = 0;
                foreach (var q in z.mem.Values)
                    c0 = Math.Max(c0, q.Count);
                var pr = Pairs(z, 0, 1);
                if (pr[0].Length + pr[2].Length == 0)
                    continue;
                fams.Add(z);
                if (E("SAYF", 0) > 0)
                    Console.WriteLine(
                        "family "
                            + z.key
                            + " members "
                            + z.mem.Count
                            + " cells "
                            + c0
                            + " | (0,1): groups that match "
                            + pr[0].Length
                            + " of "
                            + pr[4][0]
                            + ", hard units "
                            + pr[2].Length
                    );
            }
            Console.WriteLine("modules " + NMOD + ", families of equal modules " + fams.Count);
        }
    }

    // ---- pull on whole modules: the slow connections that leave a module pull on all its groups
    // and hard blocks alike, so that it moves as one piece
    public static int NFM;
    public static int[] gfm;
    static int[] ufm;
    static double[] fn;
    public static float[] mf,
        mfNew;
    static double MF = E("MF", 0),
        HW = E("HW", 3);
    static string[] fname;

    public static void PullLoad()
    {
        gfm = new int[NG];
        ufm = new int[un.Length];
        NFM = 1;
        mf = new float[2];
        fname = new[] { "" };
        if (nm == null || MF <= 0)
            return;
        var rx = new Regex(@"^(.*?lane\[\d+\])");
        var id = new Dictionary<string, int>();
        Func<int, int> of = i =>
        {
            string n = nm[i];
            int p = n.LastIndexOf('/');
            n = p < 0 ? "" : n.Substring(0, p);
            var m = rx.Match(n);
            if (m.Success)
                n = m.Groups[1].Value;
            int v;
            if (!id.TryGetValue(n, out v))
                id[n] = v = id.Count;
            return v;
        };
        for (int g = 0; g < NG; g++)
            if (gcell[g].Length > 0)
                gfm[g] = of(gcell[g][0]);
        for (int u = 0; u < un.Length; u++)
            ufm[u] = of(un[u][0]);
        NFM = id.Count;
        fname = new string[NFM];
        foreach (var z in id)
            fname[z.Value] = z.Key;
        fn = new double[NFM];
        for (int g = 0; g < NG; g++)
            fn[gfm[g]]++;
        for (int u = 0; u < un.Length; u++)
            fn[ufm[u]] += HW;
        mf = new float[2 * NFM];
    }

    static int Fm(int i)
    {
        return cg[i] >= 0 ? gfm[cg[i]]
            : uo[i] >= 0 ? ufm[uo[i]]
            : -1;
    }

    static double Sl(int a, int b, bool y)
    {
        int p = y ? a : b,
            q = Math.Max(0, p - 6);
        if (p == q)
            return 0;
        return y
            ? (dt[p * 184 + b] - dt[q * 184 + b]) / (p - q)
            : (dt[a * 184 + p] - dt[a * 184 + q]) / (p - q);
    }

    static void Pull(double el)
    {
        if (MF <= 0)
            return;
        var f = new double[2 * NFM];
        for (int c = 0; c < NC; c++)
        {
            if (cf[c] >= 0 || w[c] <= 2 * WMIN)
                continue;
            int i = tdrv[cs[c]],
                j = ci[c],
                a = Fm(i),
                b = Fm(j);
            if (a == b)
                continue;
            int dy = Y(j) - Y(i),
                dx = X(j) - X(i),
                ay = Math.Abs(dy),
                ax = Math.Min(183, Math.Abs(dx));
            double fy = w[c] * Sl(ay, ax, true) * Math.Sign(dy),
                fx = w[c] * Sl(ay, ax, false) * Math.Sign(dx);
            if (a >= 0)
            {
                f[2 * a] += fy;
                f[2 * a + 1] += fx;
            }
            if (b >= 0)
            {
                f[2 * b] -= fy;
                f[2 * b + 1] -= fx;
            }
        }
        double z = MF * (el > 0.9 ? Math.Max(0, (1 - el) * 10) : 1);
        var r = new float[2 * NFM];
        for (int m = 0; m < NFM; m++)
        for (int o = 0; o < 2; o++)
        {
            double v = z * f[2 * m + o] / Math.Max(1, fn[m]);
            v = 0.7 * mf[2 * m + o] + 0.3 * Math.Max(-20, Math.Min(20, v));
            r[2 * m + o] = (float)v;
        }
        mfNew = r;
        if (E("SAYP", 0) > 0 && (++np_) % 400 == 0)
        {
            var ix = new int[NFM];
            var ky = new double[NFM];
            for (int m = 0; m < NFM; m++)
            {
                ix[m] = m;
                ky[m] = -Math.Abs(r[2 * m]) - Math.Abs(r[2 * m + 1]);
            }
            Array.Sort(ky, ix);
            string s_ = "";
            for (int m = 0; m < 5; m++)
                s_ += string.Format(
                    CultureInfo.InvariantCulture,
                    " {0} {1:F1}/{2:F1};",
                    fname[ix[m]].Length > 34
                        ? fname[ix[m]].Substring(fname[ix[m]].Length - 34)
                        : fname[ix[m]],
                    r[2 * ix[m]],
                    r[2 * ix[m] + 1]
                );
            Console.WriteLine("pull (rows/columns)" + s_);
        }
    }

    static int np_;

    static double Fu(int u, int y0, int s0, int y1, int s1)
    {
        if (MF <= 0)
            return 0;
        int m = ufm[u];
        return -HW * (mf[2 * m] * (y1 - y0) + mf[2 * m + 1] * 3 * (s1 - s0));
    }

    static void Put(Dictionary<string, Fam> d, string key, int x, string rel, int cell)
    {
        Fam f;
        if (!d.TryGetValue(key, out f))
        {
            f = new Fam();
            f.key = key;
            d[key] = f;
        }
        Dictionary<string, int> q;
        if (!f.mem.TryGetValue(x, out q))
        {
            q = new Dictionary<string, int>();
            f.mem[x] = q;
        }
        q[rel] = cell;
    }

    static int Wd(int g)
    {
        return gt0[g + 1] - gt0[g];
    }

    /// groups and hard units of two members that correspond: the same cells by name, the same shape
    static int[][] Pairs(Fam f, int a, int b)
    {
        int[][] r;
        int key = a * 1000 + b;
        if (f.pairs.TryGetValue(key, out r))
            return r;
        var A = f.mem[f.ids[a]];
        var B = f.mem[f.ids[b]];
        var m = new Dictionary<int, int>();
        foreach (var z in A)
        {
            int j;
            if (B.TryGetValue(z.Key, out j) && k[j] == k[z.Value])
                m[z.Value] = j;
        }
        var ga = new List<int>();
        var gb = new List<int>();
        var ua = new List<int>();
        var ub = new List<int>();
        var sg = new HashSet<int>();
        var su = new HashSet<int>();
        var hit = new HashSet<int>();
        int all = 0;
        foreach (int i in A.Values)
        {
            int g = cg[i];
            if (g >= 0)
            {
                if (!sg.Add(g))
                    continue;
                all++;
                int j,
                    h = -1;
                bool ok = true;
                foreach (int c in gcell[g])
                {
                    if (
                        !m.TryGetValue(c, out j)
                        || cg[j] < 0
                        || cd[j] != cd[c]
                        || (h >= 0 && cg[j] != h)
                    )
                    {
                        ok = false;
                        break;
                    }
                    h = cg[j];
                }
                if (
                    ok
                    && h >= 0
                    && h != g
                    && gcell[h].Length == gcell[g].Length
                    && Wd(h) == Wd(g)
                    && hit.Add(h)
                )
                {
                    ga.Add(g);
                    gb.Add(h);
                }
            }
            else
            {
                int u = uo[i];
                if (u < 0 || !su.Add(u))
                    continue;
                int j,
                    h = -1;
                bool ok = true;
                for (int q = 0; q < un[u].Length; q++)
                {
                    if (!m.TryGetValue(un[u][q], out j) || uo[j] < 0 || (h >= 0 && uo[j] != h))
                    {
                        ok = false;
                        break;
                    }
                    h = uo[j];
                    if (q >= un[h].Length || un[h][q] != j)
                    {
                        ok = false;
                        break;
                    }
                }
                if (ok && h != u && un[h].Length == un[u].Length)
                {
                    ua.Add(u);
                    ub.Add(h);
                }
            }
        }
        var bs_ = new HashSet<int>(gb);
        foreach (int g in ga)
            if (bs_.Contains(g))
                throw new Exception("a group on both sides");
        r = new[] { ga.ToArray(), gb.ToArray(), ua.ToArray(), ub.ToArray(), new[] { all } };
        f.pairs[key] = r;
        return r;
    }

    static void TouchG(int g)
    {
        for (int p = gn0[g]; p < gn0[g + 1]; p++)
        {
            int n = gnn[p];
            if (nst[n] != stp && np0[n + 1] - np0[n] <= 400)
            {
                nst[n] = stp;
                ln.Add(n);
            }
        }
        for (int p = gc0[g]; p < gc0[g + 1]; p++)
        {
            int c = gcl[p];
            if (cst[c] != stp)
            {
                cst[c] = stp;
                lc.Add(c);
            }
        }
    }

    static void TouchU(int u)
    {
        foreach (int n in uc[u])
            if (nst[n] != stp && np0[n + 1] - np0[n] <= 400)
            {
                nst[n] = stp;
                ln.Add(n);
            }
        foreach (int c in ut[u])
            if (cst[c] != stp)
            {
                cst[c] = stp;
                lc.Add(c);
            }
    }

    static double Cost()
    {
        double d = 0;
        foreach (int n in ln)
            d += Wl(n);
        if (WMAX > 0)
            foreach (int c in lc)
                d += Tc(c);
        return d;
    }

    static void Ex(int[][] p)
    {
        for (int i = 0; i < p[0].Length; i++)
        {
            int a = p[0][i],
                b = p[1][i],
                t = gy[a];
            gy[a] = gy[b];
            gy[b] = t;
            t = gx[a];
            gx[a] = gx[b];
            gx[b] = t;
        }
        for (int i = 0; i < p[2].Length; i++)
        {
            int a = p[2][i],
                b = p[3][i],
                ya = cy[un[a][0]],
                sa = (cx[un[a][0]] - 2) / 3,
                yb = cy[un[b][0]],
                sb = (cx[un[b][0]] - 2) / 3;
            Own(a, ya, sa, false);
            Own(b, yb, sb, false);
            Go(a, yb, sb);
            Go(b, ya, sa);
            Own(a, yb, sb, true);
            Own(b, ya, sa, true);
        }
    }

    static int[] hd,
        nx;

    static bool Clb(int y, int x)
    {
        return y >= 3 && y <= 108 && y % 9 != 1 && x >= 3 && x <= 180;
    }

    /// whole modules and rectangles, on the places of the last copy; what is taken is noted in pend
    /// and done to the GPU's places at the next call
    public static void Mods(double T, double el)
    {
        var w1 = System.Diagnostics.Stopwatch.StartNew();
        var m = new double[NMOD];
        for (int c = 0; c < NC; c++)
            if (w[c] > 2 * WMIN && cf[c] < 0)
            {
                int a = cg[tdrv[cs[c]]],
                    b = cg[ci[c]];
                if (a >= 0)
                    m[gmod[a]] += w[c];
                if (b >= 0)
                    m[gmod[b]] += w[c];
            }
        mw = m;
        Pull(el);
        if (el > SEND)
            return;
        if (fams.Count > 0)
            for (int q = 0; q < SWP; q++)
            {
                var f = fams[(int)(Rnd() % fams.Count)];
                int a = (int)(Rnd() % f.ids.Length),
                    b = (int)(Rnd() % f.ids.Length);
                if (a == b)
                    continue;
                if (a > b)
                {
                    int t = a;
                    a = b;
                    b = t;
                }
                var p = Pairs(f, a, b);
                if (p[0].Length + p[2].Length == 0)
                    continue;
                stp++;
                ln.Clear();
                lc.Clear();
                foreach (int g in p[0])
                    TouchG(g);
                foreach (int g in p[1])
                    TouchG(g);
                foreach (int u in p[2])
                    TouchU(u);
                foreach (int u in p[3])
                    TouchU(u);
                double d = -Cost();
                Ex(p);
                d += Cost();
                sT++;
                if (d <= 0 || U() < Math.Exp(-d / (T * ST)))
                {
                    sA++;
                    sG -= d;
                    for (int i = 0; i < p[0].Length; i++)
                        pend.Add(new[] { 0, p[0][i], p[1][i] });
                }
                else
                    Ex(p);
            }
        if (RSW > 0)
        {
            const int W = 184;
            if (hd == null)
            {
                hd = new int[111 * W];
                nx = new int[NG];
            }
            for (int i = 0; i < hd.Length; i++)
                hd[i] = -1;
            for (int g = 0; g < NG; g++)
            {
                int t = gy[g] * W + gx[g];
                nx[g] = hd[t];
                hd[t] = g;
            }
            var L1 = new List<int>();
            var L2 = new List<int>();
            var crit = new List<int>();
            for (int c = (int)(Rnd() % 7); c < NC; c += 1 + (int)(Rnd() % 7))
                if (cf[c] < 0 && w[c] > 20 * WMIN)
                    crit.Add(c);
            for (int q = 0; q < RSW; q++)
            {
                int hh = 2 + (int)(Rnd() % 7),
                    ww = 4 + (int)(Rnd() % 21),
                    y1,
                    x1,
                    y2,
                    x2;
                if (crit.Count > 0 && Rnd() % 4 != 0)
                {
                    int c = crit[(int)(Rnd() % crit.Count)],
                        a = tdrv[cs[c]],
                        b = ci[c];
                    if (Rnd() % 2 == 0)
                    {
                        int t = a;
                        a = b;
                        b = t;
                    }
                    y1 = Y(a);
                    x1 = X(a);
                    double z = 0.2 + 0.8 * U();
                    y2 = (int)(y1 + z * (Y(b) - y1));
                    x2 = (int)(x1 + z * (X(b) - x1));
                    y1 -= (int)(Rnd() % hh);
                    x1 -= (int)(Rnd() % ww);
                    y2 -= (int)(Rnd() % hh);
                    x2 -= (int)(Rnd() % ww);
                }
                else
                {
                    y1 = 3 + (int)(Rnd() % 100);
                    x1 = 3 + (int)(Rnd() % 150);
                    y2 = y1 + 9 * ((int)(Rnd() % 7) - 3);
                    x2 = x1 + (int)(Rnd() % 61) - 30;
                }
                int dy = (int)Math.Round((y2 - y1) / 9.0) * 9,
                    dx = x2 - x1;
                if (Math.Abs(dx) < ww && dy == 0)
                    continue;
                if (x1 < 3 || x1 + dx < 3 || x1 + ww - 1 > 180 || x1 + dx + ww - 1 > 180)
                    continue;
                bool ok = true;
                for (int y = y1; y < y1 + hh; y++)
                    if (!Clb(y, x1) || !Clb(y + dy, x1))
                    {
                        ok = false;
                        break;
                    }
                if (!ok)
                    continue;
                L1.Clear();
                L2.Clear();
                for (int o = 0; o < 2; o++)
                for (int y = y1 + o * dy; y < y1 + o * dy + hh; y++)
                for (int x = x1 + o * dx; x < x1 + o * dx + ww; x++)
                for (int g = hd[y * W + x]; g >= 0; g = nx[g])
                    if (x + Wd(g) <= x1 + o * dx + ww)
                        (o == 0 ? L1 : L2).Add(g);
                if (L1.Count + L2.Count == 0)
                    continue;
                stp++;
                ln.Clear();
                lc.Clear();
                foreach (int g in L1)
                    TouchG(g);
                foreach (int g in L2)
                    TouchG(g);
                double d = -Cost();
                foreach (int g in L1)
                {
                    gy[g] += dy;
                    gx[g] += dx;
                }
                foreach (int g in L2)
                {
                    gy[g] -= dy;
                    gx[g] -= dx;
                }
                d += Cost();
                rT++;
                if (d <= 0 || U() < Math.Exp(-d / (T * ST)))
                {
                    rA++;
                    rG -= d;
                    for (int y = y1; y < y1 + hh; y++)
                    for (int x = x1; x < x1 + ww; x++)
                    for (int o = 0; o < 2; o++)
                    {
                        int t = (y + o * dy) * W + x + o * dx,
                            g = hd[t],
                            keep = -1;
                        while (g >= 0)
                        {
                            int n = nx[g];
                            if (gy[g] * W + gx[g] == t)
                            {
                                nx[g] = keep;
                                keep = g;
                            }
                            g = n;
                        }
                        hd[t] = keep;
                    }
                    foreach (int g in L1)
                    {
                        int t = gy[g] * W + gx[g];
                        nx[g] = hd[t];
                        hd[t] = g;
                        pend.Add(new[] { 1, g, dy, dx });
                    }
                    foreach (int g in L2)
                    {
                        int t = gy[g] * W + gx[g];
                        nx[g] = hd[t];
                        hd[t] = g;
                        pend.Add(new[] { 1, g, -dy, -dx });
                    }
                }
                else
                {
                    foreach (int g in L1)
                    {
                        gy[g] -= dy;
                        gx[g] -= dx;
                    }
                    foreach (int g in L2)
                    {
                        gy[g] += dy;
                        gx[g] += dx;
                    }
                }
            }
        }
        tMod += w1.Elapsed.TotalMilliseconds;
    }

    /// the noted moves, done to the places of now
    public static bool Apply(int[] y, int[] x)
    {
        if (pend.Count == 0)
            return false;
        foreach (var p in pend)
        {
            if (p[0] == 0)
            {
                int t = y[p[1]];
                y[p[1]] = y[p[2]];
                y[p[2]] = t;
                t = x[p[1]];
                x[p[1]] = x[p[2]];
                x[p[2]] = t;
            }
            else
            {
                int g = p[1],
                    a = y[g] + p[2],
                    b = x[g] + p[3];
                if (Clb(a, b) && Clb(a, b + Wd(g) - 1))
                {
                    y[g] = a;
                    x[g] = b;
                }
            }
        }
        pend.Clear();
        return true;
    }

    public static uint R32()
    {
        return Rnd2();
    }

    static uint sd2 = 88172645u;

    static uint Rnd2()
    {
        sd2 ^= sd2 << 13;
        sd2 ^= sd2 >> 17;
        sd2 ^= sd2 << 5;
        return sd2;
    }

    public static void Seed2(uint s)
    {
        sd2 = 88172645u + s * 2654435761u;
        if (sd2 == 0)
            sd2 = 1;
    }

    /// groups in blocks of 32, module by module, the ones with much work first; m0 = first block of
    /// every module
    static int OK = (int)E("OK", 1),
        OB = (int)E("OB", 40);

    public static int[] Order(out int[] m0)
    {
        var by = new List<int>[NMOD];
        for (int m = 0; m < NMOD; m++)
            by[m] = new List<int>();
        for (int g = 0; g < NG; g++)
            by[gmod[g]].Add(g);
        var o = new List<int>();
        m0 = new int[NMOD + 1];
        for (int m = 0; m < NMOD; m++)
        {
            m0[m] = o.Count / 32;
            var a = by[m].ToArray();
            var key = new long[a.Length];
            for (int i = 0; i < a.Length; i++)
            {
                int sz = gn0[a[i] + 1] - gn0[a[i]] + (gc0[a[i] + 1] - gc0[a[i]]) / 2;
                key[i] =
                    OK == 0 ? -((long)sz << 20) + (Rnd2() & 0xfffff)
                    : OK == 1 ? a[i]
                    : (sz > OB ? -(1L << 40) - ((long)sz << 20) : 0) + a[i];
            }
            Array.Sort(key, a);
            o.AddRange(a);
            while (o.Count % 32 != 0)
                o.Add(-1);
        }
        m0[NMOD] = o.Count / 32;
        return o.ToArray();
    }
}
