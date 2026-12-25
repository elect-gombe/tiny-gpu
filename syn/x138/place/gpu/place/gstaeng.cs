// gstaeng.cs : timing of the whole chip on the GPU (OpenCL). The circuit in levels (gstaexp.py,
// from sta.py), all cells of a level at once.
// Times are whole numbers of 2^-20 ns. Where the wire delays come from is chosen by the caller and
// never mixed:
//   LIN  sta.py's straight line over the distance     TAB  the placer's distance table, LUT inputs
//   ranked by arrival     GIVEN  delays of a finished routing
using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;

static class CL
{
    const string L = "OpenCL.dll";

    [DllImport(L)]
    public static extern int clGetPlatformIDs(uint n, IntPtr[] p, out uint c);

    [DllImport(L)]
    public static extern int clGetDeviceIDs(IntPtr p, ulong t, uint n, IntPtr[] d, out uint c);

    [DllImport(L)]
    public static extern IntPtr clCreateContext(
        IntPtr p,
        uint n,
        IntPtr[] d,
        IntPtr cb,
        IntPtr u,
        out int e
    );

    [DllImport(L)]
    public static extern IntPtr clCreateCommandQueue(IntPtr c, IntPtr d, ulong p, out int e);

    [DllImport(L)]
    public static extern IntPtr clCreateBuffer(IntPtr c, ulong f, IntPtr s, byte[] h, out int e);

    [DllImport(L)]
    public static extern IntPtr clCreateProgramWithSource(
        IntPtr c,
        uint n,
        string[] s,
        IntPtr l,
        out int e
    );

    [DllImport(L)]
    public static extern int clBuildProgram(
        IntPtr p,
        uint n,
        IntPtr[] d,
        string o,
        IntPtr cb,
        IntPtr u
    );

    [DllImport(L)]
    public static extern int clGetProgramBuildInfo(
        IntPtr p,
        IntPtr d,
        uint w,
        IntPtr s,
        byte[] v,
        out IntPtr r
    );

    [DllImport(L)]
    public static extern IntPtr clCreateKernel(IntPtr p, string n, out int e);

    [DllImport(L)]
    public static extern int clSetKernelArg(IntPtr k, uint i, IntPtr s, ref IntPtr v);

    [DllImport(L, EntryPoint = "clSetKernelArg")]
    public static extern int SetI(IntPtr k, uint i, IntPtr s, ref int v);

    [DllImport(L, EntryPoint = "clSetKernelArg")]
    public static extern int SetF(IntPtr k, uint i, IntPtr s, ref float v);

    [DllImport(L)]
    public static extern int clEnqueueNDRangeKernel(
        IntPtr q,
        IntPtr k,
        uint d,
        IntPtr[] o,
        IntPtr[] g,
        IntPtr[] l,
        uint n,
        IntPtr w,
        IntPtr e
    );

    [DllImport(L)]
    public static extern int clFinish(IntPtr q);

    [DllImport(L)]
    public static extern int clFlush(IntPtr q);

    [DllImport(L)]
    public static extern int clEnqueueReadBuffer(
        IntPtr q,
        IntPtr b,
        uint bl,
        IntPtr o,
        IntPtr s,
        IntPtr p,
        uint n,
        IntPtr w,
        IntPtr e
    );

    [DllImport(L)]
    public static extern int clEnqueueWriteBuffer(
        IntPtr q,
        IntPtr b,
        uint bl,
        IntPtr o,
        IntPtr s,
        IntPtr p,
        uint n,
        IntPtr w,
        IntPtr e
    );

    public static void Ck(int e, string w)
    {
        if (e != 0)
            throw new Exception(w + " error " + e);
    }

    public static IntPtr ctx,
        q,
        dev;

    public static void Open()
    {
        int e;
        uint c;
        var Pl = new IntPtr[8];
        Ck(clGetPlatformIDs(8, Pl, out c), "platform");
        for (int i = 0; i < c; i++)
        {
            var d = new IntPtr[8];
            uint m;
            if (clGetDeviceIDs(Pl[i], 4, 8, d, out m) == 0 && m > 0)
            {
                dev = d[0];
                break;
            }
        }
        ctx = clCreateContext(IntPtr.Zero, 1, new[] { dev }, IntPtr.Zero, IntPtr.Zero, out e);
        Ck(e, "context");
        q = clCreateCommandQueue(ctx, dev, 0, out e);
        Ck(e, "queue");
    }

    public static IntPtr Prog(string src, string opt)
    {
        int e;
        var p = clCreateProgramWithSource(ctx, 1, new[] { src }, IntPtr.Zero, out e);
        Ck(e, "source");
        e = clBuildProgram(p, 1, new[] { dev }, opt, IntPtr.Zero, IntPtr.Zero);
        if (e != 0)
        {
            var l = new byte[20000];
            IntPtr r;
            clGetProgramBuildInfo(p, dev, 0x1183, (IntPtr)20000, l, out r);
            throw new Exception(Encoding.ASCII.GetString(l).TrimEnd('\0'));
        }
        return p;
    }
}

class Eng
{
    const string S =
        @"
#define NEG (-(1 << 30))
#define BIG (1 << 30)
#define UN 1048576
typedef global const int *I;

// ---- positions of the cells from the placer's groups
kernel void cellpos(I cg, I cd, I cy, I cx, I gy, I gx, global int *py, global int *px) {
    int i = get_global_id(0);
    if (i >= NCELL)
        return;
    int g = cg[i];
    py[i] = g < 0 ? cy[i] : gy[g];
    px[i] = g < 0 ? cx[i] : gx[g] + cd[i];
}

// ---- clocks: arrival by place
kernel void clocks(I cell, I sh, I clk, I ct, I py, I px, global int *t, int n) {
    int k = get_global_id(0);
    if (k >= n)
        return;
    int i = cell[k];
    t[k] = ct[clk[k] * 20868 + py[i] * 188 + px[i] + sh[k]];
}

// ---- wires, estimated from the distance. LIN: the rules of sta.py for cells that share a place
kernel void wlin(I csrc, I nc, I ccell, I ckind, I cbit, I clet, I py, I px, I ps, I dt,
                 global int2 *w, global int *cl) {
    int c = get_global_id(0);
    if (c >= NC)
        return;
    int a = nc[csrc[c]], i = ccell[c], k = ckind[c], ya = py[a], xa = px[a], y = py[i], x = px[i],
        d = -1;
    if (k == 0)
        d = 0;
    else if (k == 1) {
        if (ya == y && xa == x && (ps[a] == ps[i] || cbit[c] == ps[i] && cbit[c] >= 0))
            d = 0;
    } else if (k == 2) {
        if (ya == y && (ps[a] < 5 ? xa == x && ps[i] == ps[a] + 1 : xa + 1 == x && ps[i] == 0))
            d = 229638;
    }
    if (d >= 0) {
        w[c] = d;
        cl[c] = 5;
    } else {
        w[c] = dt[abs(ya - y) * 184 + min(183, (int)abs(xa - x))];
        cl[c] = clet[c];
    }
}

kernel void wtab(I csrc, I nc, I ccell, I tf, I ta, I clr, I py, I px, I dt, global int2 *w,
                 global int *cl) {
    int c = get_global_id(0);
    if (c >= NC)
        return;
    if (tf[c] >= 0) {
        w[c] = tf[c];
        cl[c] = 5;
        return;
    }
    int a = nc[csrc[c]], i = ccell[c];
    w[c] = dt[abs(py[a] - py[i]) * 184 + min(183, (int)abs(px[a] - px[i]))] + ta[c];
    cl[c] = clr[c];
}

// ---- forwards: latest arrival (rise, fall) for each of the two launching clocks
kernel void fwd(I a0, I ac, I ak, I csrc, I nc, I ps, I rows, I lclk, I lt, I nlut,
                global const int2 *w, global int *cl, global int4 *arr, int to, int rank) {
    int n = get_global_id(0);
    if (n >= to)
        return;
    int p0 = a0[n], p1 = a0[n + 1], s = ps[nc[n]];
    int4 r = (int4)(NEG);
    if (rank) {
        s = nlut[n] == 2 ? s : 0;
        if (nlut[n] == 1 && p1 - p0 <= 6) {
            int v[6], m = p1 - p0;
            for (int j = 0; j < m; j++) {
                int c = ac[p0 + j];
                int4 a = arr[csrc[c]];
                int h = max(max(a.x, a.y), max(a.z, a.w));
                v[j] = h <= NEG ? NEG + w[c].x : h + w[c].x;
            }
            for (int j = 0; j < m; j++) {
                int q = 0;
                for (int z = 0; z < m; z++)
                    q += v[z] > v[j] || (v[z] == v[j] && z < j);
                cl[ac[p0 + j]] = max(0, 3 - q);
            }
        }
    }
    for (int p = p0; p < p1; p++) {
        int c = ac[p], k = ak[p];
        if (c < 0) {
            int t = lt[-1 - c];
            int2 x = (int2)(t + rows[k * 16 + s * 2], t + rows[k * 16 + s * 2 + 1]);
            if (lclk[-1 - c])
                r.zw = max(r.zw, x);
            else
                r.xy = max(r.xy, x);
            continue;
        }
        int4 a = arr[csrc[c]];
        int2 d = w[c];
        if (k < 0)
            k = cl[c] < 4 ? cl[c] : 0;
        int2 x = (int2)(rows[k * 16 + s * 2], rows[k * 16 + s * 2 + 1]);
        if (a.x > NEG)
            r.xy = max(r.xy, max(a.x + d.x, a.y + d.y) + x);
        if (a.z > NEG)
            r.zw = max(r.zw, max(a.z + d.x, a.w + d.y) + x);
    }
    arr[n] = r;
}

kernel void clr2(global int2 *a, int n, int v) {
    int i = get_global_id(0);
    if (i < n)
        a[i] = v;
}

// ---- end points
kernel void ends(I ec, I ecell, I eclk, I ed, I es, I et, I csrc, I ps, I rows,
                 global const int2 *w, I cl, global const int4 *arr, global int2 *esl,
                 global int *st, int n, int rank, int full, I rel) {
    int e = get_global_id(0);
    if (e >= n)
        return;
    int c = ec[e], L = cl[c], k2 = eclk[e];
    int4 a = arr[csrc[c]];
    int2 d = w[c], s = (int2)(es[e * 2], es[e * 2 + 1]);
    if (ed[e] & 1) {
        if (L < 4) {
            int z = rank ? 0 : ps[ecell[e]];
            s += max(rows[L * 16 + z * 2], rows[L * 16 + z * 2 + 1]);
        } else if (L == 4)
            s = (int2)(214958, 274727);
        else if (ed[e] & 2)
            s = (int2)(-9437, -11534);
    }
    int2 r = BIG;
    for (int k = 0; k < 2; k++) {
        int2 q = k ? a.zw : a.xy;
        if (q.x <= NEG)
            continue;
        int sl = rel[k * 2 + k2] + et[e] - max(q.x + d.x + s.x, q.y + d.y + s.y);
        if (k)
            r.y = sl;
        else
            r.x = sl;
        int h = k * 2 + k2;
        atomic_min(st + h, sl);
        if (full) {
            atomic_inc(st + 12 + h);
            if (sl < 0)
                atomic_inc(st + 4 + h);
            if (sl < UN)
                atomic_inc(st + 8 + h);
        }
    }
    esl[c] = r;
}

// ---- backwards: slack of every connection
kernel void bwd(I csrc, I nc, I ps, I rows, I o0, I on, I ok, global const int2 *w, I cl,
                global const int4 *arr, global const int2 *esl, global int *nsl, global int *csl,
                int to, int rank, I nlut) {
    int c = get_global_id(0);
    if (c >= to)
        return;
    int n = csrc[c];
    int4 a = arr[n];
    int2 s1 = esl[c];
    int wm = max(w[c].x, w[c].y), ax = max(a.x, a.y) + wm, az = max(a.z, a.w) + wm,
        lr = cl[c] < 4 ? cl[c] : 0;
    for (int o = o0[c]; o < o0[c + 1]; o++) {
        int m = on[o], k = ok[o];
        if (k < 0)
            k = lr;
        int s = rank && nlut[m] != 2 ? 0 : ps[nc[m]];
        int x = max(rows[k * 16 + s * 2], rows[k * 16 + s * 2 + 1]);
        int4 b = arr[m];
        int q = nsl[m * 2];
        if (q < BIG && a.x > NEG)
            s1.x = min(s1.x, max(b.x, b.y) + q - ax - x);
        q = nsl[m * 2 + 1];
        if (q < BIG && a.z > NEG)
            s1.y = min(s1.y, max(b.z, b.w) + q - az - x);
    }
    if (s1.x < BIG)
        atomic_min(nsl + n * 2, s1.x);
    if (s1.y < BIG)
        atomic_min(nsl + n * 2 + 1, s1.y);
    csl[c] = min(s1.x, s1.y);
}

kernel void least(I csl, global int *st) {
    int c = get_global_id(0);
    int v = BIG;
    if (c < NC)
        v = csl[c];
    if (v < st[16])
        atomic_min(st + 16, v);
}

// ---- for the placer: weight of every connection by its slack (the rule of gpusa4's Weights), and
// per group the connections that count
kernel void wupd(I tf, I csl, I st, global float *wt, float beta, float scl, float tgt, float gap,
                 float dec, float wmin, float wmax, float rate, float ex) {
    int c = get_global_id(0);
    if (c >= NC || tf[c] >= 0 || csl[c] >= BIG)
        return;
    float ws = min(min(st[0], st[1]), min(st[2], st[3])) / 1048576.0f;
    if (rate > 0) {
        float g = min(tgt, ws + gap),
              x = clamp((g - csl[c] / 1048576.0f) / max(g - ws, 0.1f), 0.0f, 1.0f);
        wt[c] += rate * (wmin + (wmax - wmin) * pow(x, ex) - wt[c]);
        return;
    }
    float z = clamp((min(tgt, ws + gap) - csl[c] / 1048576.0f) / scl, -1.0f, 1.0f);
    if (z < 0)
        z *= dec;
    wt[c] = clamp(wt[c] * exp(beta * z), wmin, wmax);
}

kernel void wlist(I tn0, I sc, I sg, I sd, I csl, global const float *wt, global int *tn1,
                  global int *tg, global int *tdd, global float *tw, float cut, int ng) {
    int g = get_global_id(0);
    if (g >= ng)
        return;
    int p = tn0[g];
    for (int q = p, z = tn0[g + 1]; q < z; q++) {
        int c = sc[q];
        float w = wt[c];
        if (w <= cut || csl[c] >= BIG)
            continue;
        tg[p] = sg[q];
        tdd[p] = sd[q];
        tw[p] = w;
        p++;
    }
    tn1[g] = p;
}

// ---- how urgent a connection is for the router, as sta.py writes it
kernel void crit(I csl, I st, global float *cr, float top) {
    int c = get_global_id(0);
    if (c >= NC)
        return;
    float s = csl[c] / 1048576.0f, lo = min(0.0f, st[16] / 1048576.0f);
    cr[c] = csl[c] >= BIG || s > top - 0.3f ? -1.0f : pow((top - s) / (top - lo), 1.5f) * 0.95f;
}
";
    public int NN,
        NC,
        NE,
        NL,
        NCELL,
        LV;
    public int[] lv,
        c0,
        ec;
    public Dictionary<string, IntPtr> B = new Dictionary<string, IntPtr>();
    IntPtr prog;
    IntPtr kWu,
        kWl,
        kPos,
        kCl,
        kCe,
        kLin,
        kTab,
        kFwd,
        kClr,
        kEnd,
        kBwd,
        kLeast,
        kCrit;
    int[] cb;
    string dir;
    public int WG = 128;

    public static int[] RI(string f)
    {
        var z = File.ReadAllBytes(f);
        var r = new int[z.Length / 4];
        Buffer.BlockCopy(z, 0, r, 0, r.Length * 4);
        return r;
    }

    public void Buf(string n, int len)
    {
        int e;
        var z = new byte[Math.Max(16, 4L * len)];
        B[n] = CL.clCreateBuffer(CL.ctx, 1 | 32, (IntPtr)z.Length, z, out e);
        CL.Ck(e, "buffer " + n);
    }

    public void Buf(string n, Array v)
    {
        int e;
        var z = new byte[Math.Max(16, Buffer.ByteLength(v))];
        Buffer.BlockCopy(v, 0, z, 0, Buffer.ByteLength(v));
        B[n] = CL.clCreateBuffer(CL.ctx, 1 | 32, (IntPtr)z.Length, z, out e);
        CL.Ck(e, "buffer " + n);
    }

    public void Put(string n, Array v)
    {
        var h = GCHandle.Alloc(v, GCHandleType.Pinned);
        CL.Ck(
            CL.clEnqueueWriteBuffer(
                CL.q,
                B[n],
                1,
                IntPtr.Zero,
                (IntPtr)Buffer.ByteLength(v),
                h.AddrOfPinnedObject(),
                0,
                IntPtr.Zero,
                IntPtr.Zero
            ),
            "write " + n
        );
        h.Free();
    }

    public void Get(string n, Array v)
    {
        var h = GCHandle.Alloc(v, GCHandleType.Pinned);
        CL.Ck(
            CL.clEnqueueReadBuffer(
                CL.q,
                B[n],
                1,
                IntPtr.Zero,
                (IntPtr)Buffer.ByteLength(v),
                h.AddrOfPinnedObject(),
                0,
                IntPtr.Zero,
                IntPtr.Zero
            ),
            "read " + n
        );
        h.Free();
    }

    public IntPtr Ker(IntPtr p, string n, params string[] a)
    {
        int e;
        var k = CL.clCreateKernel(p, n, out e);
        CL.Ck(e, "kernel " + n);
        for (uint i = 0; i < a.Length; i++)
            if (a[i] != "-")
            {
                var b = B[a[i]];
                CL.Ck(CL.clSetKernelArg(k, i, (IntPtr)8, ref b), n + " arg " + a[i]);
            }
        return k;
    }

    static void AI(IntPtr k, uint i, int v)
    {
        CL.Ck(CL.SetI(k, i, (IntPtr)4, ref v), "arg " + i);
    }

    public void Go(IntPtr k, int from, int n)
    {
        if (n < 1)
            return;
        CL.Ck(
            CL.clEnqueueNDRangeKernel(
                CL.q,
                k,
                1,
                new[] { (IntPtr)from },
                new[] { (IntPtr)((n + WG - 1) / WG * WG) },
                new[] { (IntPtr)WG },
                0,
                IntPtr.Zero,
                IntPtr.Zero
            ),
            "run"
        );
    }

    public Eng(string d, int cells)
    {
        dir = d;
        const string files =
            "nc c0 csrc ccell a0 ac ak lcell lsh lclk o0 on ok ckind cbit clet "
            + "ec ecell esh eclk ed es rows ct nlut";
        foreach (var f in files.Split(' '))
            Buf(f, RI(d + "/" + f));
        lv = RI(d + "/lv");
        c0 = RI(d + "/c0");
        ec = RI(d + "/ec");
        NN = RI(d + "/nc").Length;
        NC = RI(d + "/csrc").Length;
        NE = ec.Length;
        NL = RI(d + "/lcell").Length;
        NCELL = cells;
        LV = lv.Length - 1;
        cb = new int[LV + 1];
        for (int l = 0; l <= LV; l++)
            cb[l] = c0[lv[l]];
        foreach (var f in "py px ps".Split(' '))
            Buf(f, NCELL);
        Buf("lt", NL);
        Buf("et", NE);
        Buf("w", 2 * NC);
        Buf("cl", NC);
        Buf("arr", 4 * NN);
        Buf("esl", 2 * NC);
        Buf("nsl", 2 * NN);
        Buf("csl", NC);
        Buf("st", 32);
        Buf("cr", NC);
        Buf("rel", REL);
        prog = CL.Prog(S, "-DNC=" + NC + " -DNCELL=" + NCELL);
        var lin = new int[111 * 184];
        for (int y = 0; y < 111; y++)
        for (int x = 0; x < 184; x++)
            lin[y * 184 + x] = (int)Math.Round((.25 + .0385 * (y + x)) * 1048576);
        Buf("lin", lin);
        kCl = Ker(prog, "clocks", "lcell", "lsh", "lclk", "ct", "py", "px", "lt");
        AI(kCl, 7, NL);
        kCe = Ker(prog, "clocks", "ecell", "esh", "eclk", "ct", "py", "px", "et");
        AI(kCe, 7, NE);
        kLin = Ker(
            prog,
            "wlin",
            "csrc",
            "nc",
            "ccell",
            "ckind",
            "cbit",
            "clet",
            "py",
            "px",
            "ps",
            "lin",
            "w",
            "cl"
        );
        kFwd = Ker(
            prog,
            "fwd",
            "a0",
            "ac",
            "ak",
            "csrc",
            "nc",
            "ps",
            "rows",
            "lclk",
            "lt",
            "nlut",
            "w",
            "cl",
            "arr"
        );
        kClr = Ker(prog, "clr2");
        kEnd = Ker(
            prog,
            "ends",
            "ec",
            "ecell",
            "eclk",
            "ed",
            "es",
            "et",
            "csrc",
            "ps",
            "rows",
            "w",
            "cl",
            "arr",
            "esl",
            "st",
            "-",
            "-",
            "-",
            "rel"
        );
        kBwd = Ker(
            prog,
            "bwd",
            "csrc",
            "nc",
            "ps",
            "rows",
            "o0",
            "on",
            "ok",
            "w",
            "cl",
            "arr",
            "esl",
            "nsl",
            "csl",
            "-",
            "-",
            "nlut"
        );
        kLeast = Ker(prog, "least", "csl", "st");
        kCrit = Ker(prog, "crit", "csl", "st", "cr");
    }

    public void TabData(int[] tf, int[] ta, int[] clr, int[] dt)
    {
        Buf("tf", tf);
        Buf("ta", ta);
        Buf("clr", clr);
        Buf("dt", dt);
        kTab = Ker(
            prog,
            "wtab",
            "csrc",
            "nc",
            "ccell",
            "tf",
            "ta",
            "clr",
            "py",
            "px",
            "dt",
            "w",
            "cl"
        );
    }

    public void FromGroups(Dictionary<string, IntPtr> G)
    {
        foreach (var n in "cg cd cy cx gy gx".Split(' '))
            B["g_" + n] = G[n];
        kPos = Ker(prog, "cellpos", "g_cg", "g_cd", "g_cy", "g_cx", "g_gy", "g_gx", "py", "px");
    }

    public static readonly int[] REL = { 20971520, 20934820, 20934820, 10485760 };

    /// margins asked of the four clock pairs (ns); all 0 = as sta.py
    public void Margins(double gg, double gr, double rg, double rr)
    {
        var m = new[] { gg, gr, rg, rr };
        var r = new int[4];
        for (int i = 0; i < 4; i++)
            r[i] = REL[i] - (int)Math.Round(m[i] * 1048576);
        Put("rel", r);
    }

    int ngr;

    static void AF(IntPtr k, uint i, double v)
    {
        float f = (float)v;
        CL.Ck(CL.SetF(k, i, (IntPtr)4, ref f), "arg " + i);
    }

    /// tn0, sc, sg, sd: fixed lists of the connections of every group; tn1, tg, tdd, tw: what the
    /// placer reads
    public void WeightData(
        Dictionary<string, IntPtr> G,
        int ng,
        int[] sc,
        int[] sg,
        int[] sd,
        double w0
    )
    {
        ngr = ng;
        Buf("sc", sc);
        Buf("sg", sg);
        Buf("sd", sd);
        var w = new float[NC];
        for (int c = 0; c < NC; c++)
            w[c] = (float)w0;
        Buf("wt", w);
        foreach (var n in "tn0 tn1 tg tdd tw".Split(' '))
            B[n] = G[n];
        kWu = Ker(prog, "wupd", "tf", "csl", "st", "wt");
        kWl = Ker(prog, "wlist", "tn0", "sc", "sg", "sd", "csl", "wt", "tn1", "tg", "tdd", "tw");
    }

    public void Weights(
        double beta,
        double scl,
        double tgt,
        double gap,
        double dec,
        double wmin,
        double wmax,
        double rate = 0,
        double ex = 1
    )
    {
        AF(kWu, 11, rate);
        AF(kWu, 12, ex);
        AF(kWu, 4, beta);
        AF(kWu, 5, scl);
        AF(kWu, 6, tgt);
        AF(kWu, 7, gap);
        AF(kWu, 8, dec);
        AF(kWu, 9, wmin);
        AF(kWu, 10, wmax);
        Go(kWu, 0, NC);
        AF(kWl, 10, 2 * wmin);
        AI(kWl, 11, ngr);
        Go(kWl, 0, ngr);
    }

    void Clr(string b, int n, int v)
    {
        var x = B[b];
        CL.Ck(CL.clSetKernelArg(kClr, 0, (IntPtr)8, ref x), "arg");
        AI(kClr, 1, n);
        AI(kClr, 2, v);
        Go(kClr, 0, n);
    }

    public void Place()
    {
        Go(kPos, 0, NCELL);
    }

    public enum Src
    {
        LIN,
        TAB,
        GIVEN,
    }

    /// whole update: wires (unless GIVEN), arrival, end points, slack of every connection. full:
    /// count the end points below 0 and 1 ns as well
    public void Run(Src m, bool full)
    {
        int rank = m == Src.TAB ? 1 : 0;
        if (m != Src.GIVEN)
        {
            Go(kCl, 0, NL);
            Go(kCe, 0, NE);
            Go(m == Src.LIN ? kLin : kTab, 0, NC);
        }
        Clr("st", 16, 0);
        {
            var z = B["st"];
            CL.Ck(CL.clSetKernelArg(kClr, 0, (IntPtr)8, ref z), "arg");
            AI(kClr, 1, 2);
            AI(kClr, 2, 1 << 30);
            Go(kClr, 0, 2);
            AI(kClr, 1, 9);
            Go(kClr, 8, 1);
        }
        Clr("esl", NC, 1 << 30);
        Clr("nsl", NN, 1 << 30);
        AI(kFwd, 14, rank);
        for (int l = 0; l < LV; l++)
        {
            AI(kFwd, 13, lv[l + 1]);
            Go(kFwd, lv[l], lv[l + 1] - lv[l]);
        }
        AI(kEnd, 14, NE);
        AI(kEnd, 15, rank);
        AI(kEnd, 16, full ? 1 : 0);
        Go(kEnd, 0, NE);
        AI(kBwd, 14, rank);
        for (int l = LV - 1; l >= 0; l--)
            if (cb[l + 1] > cb[l])
            {
                AI(kBwd, 13, cb[l + 1]);
                Go(kBwd, cb[l], cb[l + 1] - cb[l]);
            }
        if (full)
            Go(kLeast, 0, NC);
    }

    public void Crit(float top)
    {
        CL.Ck(CL.SetF(kCrit, 3, (IntPtr)4, ref top), "arg");
        Go(kCrit, 0, NC);
    }
}
