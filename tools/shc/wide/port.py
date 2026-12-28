"""shaders/*.cpp in place of the hand-written programs of syn/host and sim/raster (SHC=1): the same functions, compiled, and what they do differently in the
reference model: the light comes less the shade's threshold; SELF=1: a triangle wholly in the shade is marked and its pixels take a short way"""
import hashlib
import json
import os

from shc import Slots, compile_shader

HERE = os.path.dirname(os.path.abspath(__file__))
D = os.path.join(HERE, "..", "..", "..", "shaders")
INFO = []
FRAME = ("ud", "uc", "ua", "vd", "vc", "vb", "dd", "dk")       # shaders/pixel.cpp gself: frame(0 ..)
DARK = 0xC7000000                          # -32768: gself's mark
FAR = 15700                                # the map where nothing is: more than any depth in it (600 .. 15600, run_setup.py self_numbers), and no difference has 15 bits


def build(file, name, defs, lat, slots=None):
    """compile_shader, with what was compiled before from the same sources kept in syn/build/shc -> (text, info)"""
    h = hashlib.sha256(repr((file, name, sorted(defs.items()), lat, slots and (slots.n, sorted(slots.at.items()), sorted(slots.host)),
                             sorted((k, v) for k, v in os.environ.items() if k[:3] in ("LFP", "LIN", "LME", "SCH", "SHC")))).encode())
    for f in [os.path.join(D, file)] + [os.path.join(HERE, x) for x in ("tgpu.h", "../irread.py", "opt.py", "shc.py", "backend.py", "order.cpp", "../../../sim/sched.py", "../../../sim/order_loop.py", "../../../sim/order_loop.cpp", "../../../sim/asm.py")]:
        h.update(open(f, "rb").read())
    c = os.path.join(HERE, "..", "..", "..", "syn", "build", "shc", h.hexdigest()[:24] + ".json")
    if os.path.exists(c):
        i, t = json.load(open(c))
    else:
        i = {}; t = compile_shader(os.path.join(D, file), name, defs, lat, i, slots)
        os.makedirs(os.path.dirname(c), exist_ok=True); tmp = f"{c}.{os.getpid()}"
        json.dump([i, t], open(tmp, "w")); os.replace(tmp, c)
    i["frame"] = {int(k): b for k, b in i.get("frame", {}).items()}
    if slots:
        slots.at.update({b: k for k, b in i["frame"].items()})
    INFO.append(i)
    return t, i


def same(V, S, RR):
    """SHC=same: shaders/same, the hand-written programs' own computation, in their places: the host and the reference model stay as they are for those"""
    v, s = (6, 4, 20), (9, 5, 34); b32 = lambda x: f"{hex(V.hi16(x) << 16)}UL"; b = lambda f, *a: build("same/" + f, *a)[0]
    hand = V.kernel_f, S.kernel_p, V.kernel_copy
    def kernel_f(stride=3, light=None, width=None, away=0, plain=False, union=None, view=None):
        if width or plain or view is not None:
            return hand[0](stride, light, width, away, plain, union, view)
        d = {"STRIDE": stride, **(dict(zip(("LA", "LB", "LC"), map(b32, light))) if light else {}), **(dict(zip(("WX", "WY"), map(b32, union))) if union else {})}
        return b("vertex.cpp", "all" if union else "lit" if light else "plain", d, v)
    def kernel_p(ybit=0, hdr="#{}, @1", hb=0, cull=None, flat=False, part=None, ext=None):
        if ext is not None or part == "light":
            return hand[1](ybit, hdr, hb, cull, flat, part, ext)
        return b("setup.cpp", "pairs", dict(YBIT=ybit, HR=1 if "@1" in hdr else 0, HB=hb, CULL=-1 if cull is None else cull, FLAT=int(flat), PART={None: 0, "outline": 1, "shadow": 2}[part],
                                            LIT=int(S.LIT), AWAY=S.OUT_AWAY), s)
    V.kernel_f = kernel_f; S.kernel_p = kernel_p
    V.kernel_l = lambda stride, at: b("vertex.cpp", "light", {"STRIDE": stride, "VIEW": at}, v)
    V.kernel_mix = lambda: b("vertex.cpp", "mix", {}, v)
    V.kernel_copy = lambda w, h, tu, tv, dx=0: hand[2](w, h, tu, tv, dx) if dx else b("vertex.cpp", "copy", {"COPY_W": w, "COPY_TU": tu, "COPY_TV": tv}, v)
    gen = RR.gen_shaders
    def gen_shaders():
        gen()
        for n in ("gtexi", "gdepth", "gtoon") + (("gself",) if RR.SELF else ()):
            d = {"TOON_THR": int(RR.TOON_THR * 8192)}
            if n == "gself":                                # (its products' numbers: the frame's constants as the hand-written one has them)
                N = dict(zip(RR.SELF_REG, RR.SELF["N"])); d.update(SELF=1, **{k.upper(): f"{hex(N[k])}UL" for k in ("g", "ud", "vd", "dd")})
            s_ = Slots(16 if n != "gself" else 7, range(16, 25) if n == "gself" else ()); t, i = build("same/pixel.cpp", n, d, RR.SHADER_LAT, s_)
            k = {16 + j: x for j, x in enumerate(RR.CONSTS.get(n, []))}; k.update(i["frame"])
            RR.SHADERS[n], RR.CONSTS[n] = t, [k.get(j, 0) for j in range(16, max(k, default=15) + 1)]
    RR.gen_shaders = gen_shaders


def install(V, S, RR):
    if os.environ.get("SHC") == "same":
        return same(V, S, RR)
    if os.environ.get("EXT") == "1":
        raise SystemExit("SHC=1: EXT=1 has hand-written programs only")
    own = os.environ.get("SELF") == "1"; lat = (6, 4, 20); hand = V.kernel_f, S.kernel_p, V.kernel_copy
    V.LONG = True
    model(V, S, RR, own)
    # the frame's constants while the kernels run (SHC_KC=0: none): 0 .. 13 the shadow's numbers and 1, -1; then the light's view (12) and the same two, written in between
    use = os.environ.get("SHC_KC", "1") == "1" and os.environ.get("LISTM", "1") == "1"
    first = Slots(2 if use else 0, range(16, 30))
    if use:                                                 # 1 and -1: sums and differences as x 1 + y (backend.py ones), in the setup programs too
        first.at.update({0x3F800000: 30, 0xBF800000: 31})
    def frame_constants(sn, gn):
        rows = lambda g: [g[4 * r + j] for r in range(3) for j in (3, 0, 1, 2)]
        if not use:
            return [], []
        a = (rows(sn) if sn else [0] * 12) + depth() + [next((b for b, k in first.at.items() if k == j), 0) for j in (30, 31)]
        while a and not a[-1]:
            a.pop()
        return a, rows(gn) + [0, 0] + a[14:] if gn else []
    V.frame_constants = frame_constants
    depth = lambda: S.shadow_numbers(V, S.mmd_eff["cam"], S.mmd_input[4])[12:14]        # a point's depth is the first + the second / w
    if use:
        def of_w(rw):
            a, b = depth.k if hasattr(depth, "k") else depth.__dict__.setdefault("k", depth()); return V.f2i(V.fadd(V.fmul(rw, b), a))
        S.DEPTH = of_w
    S.EMPTY = os.environ.get('EMPTY', '1') == '1'
    S.SKIP = S.NEAR_ONLY = S.EYE_AXES = True
    b32 = lambda x: f"{hex(V.hi16(x) << 16)}UL"
    row2 = []                                               # somebody reads the matrices' third row
    V.MIXZ = lambda: not use or bool(row2)
    def kernel_f(stride=3, light=None, width=None, away=0, plain=False, union=None, view=None):
        if width or plain or view is not None:
            row2.append(1); return hand[0](stride, light, width, away, plain, union, view)
        d = {"STRIDE": stride, **({"FRAME": 1} if use else {})}
        if light:
            d.update(zip(("LA", "LB", "LC"), map(b32, light)), THR=f"{V.LIGHT0}.f")
        if union:
            d.update(zip(("WX", "WY"), map(b32, union)))
        return build("vertex.cpp", "all" if union else "lit" if light else "plain", d, lat, first)[0]
    def kernel_p(ybit=0, hdr="#{}, @1", hb=0, cull=None, flat=False, part=None, ext=None):
        return build("setup.cpp", "pairs", dict(YBIT=ybit, HR=1 if "@1" in hdr else 0, HB=hb, CULL=-1 if cull is None else cull, FLAT=int(flat), PART={None: 0, "outline": 1, "shadow": 2}[part],
                                                LIT=int(S.LIT), AWAY=S.OUT_AWAY, MARK=int(own), SKIP=int(S.EMPTY and part != 'outline')), (9, 5, 34), first)[0]
    V.kernel_f = kernel_f; S.kernel_p = kernel_p
    hand_entry = S.pair_entry
    def pair_entry(us, vs, ad):
        """the same numbers where shaders/setup.cpp wants them: 32-bit words 0 .. 7 of the record's place, then 16 .. 23"""
        o = hand_entry(us, vs, ad); w = [o[2 * i] | o[2 * i + 1] << 16 for i in range(16)]
        u0, u1, u2, v0, v1, v2, a, b, u3, v3 = w[:10]; t = 17 if S.LIT else 14
        r = {0: a, 1: b, 2: v2, 3: u0, 4: u1, 5: u2, 6: v0, 7: v1, 16: u3, 18: v3, t + 3: u0, t + 6: v0}
        return [h for i in (*range(8), *range(16, 24)) for h in (r.get(i, 0) & 0xFFFF, r.get(i, 0) >> 16)]
    S.pair_entry = pair_entry
    V.kernel_l = lambda stride, at: build("vertex.cpp", "light", {"STRIDE": stride, "VIEW": at, **({"FRAME": 1} if use else {})}, lat, first)[0]
    V.kernel_mix = lambda: build("vertex.cpp", "mix", {"OUT": 3 if V.WINDOWS else 0, **({} if V.MIXZ() else {"FRAME": 1})}, lat, first)[0]
    def copy_plan(at):
        """-> where the frame's address starts so that its lines and the texture's never share a cache line (its number: address bits 9:4), threads"""
        x, y, w, h = at; assert x % 8 == 0
        tiles = {(t * 4 + r) & 63 for t in range(x // 8, (x + w + 7) // 8) for r in range(4)}
        s = next(s for s in range(32) if not tiles & {(s + a + b) & 63 for a in range(-(-w // 16)) for b in (0, 32)})
        return 16 * s, 4 * -(-w // 16)
    V.copy_plan = copy_plan
    V.kernel_copy = lambda w, h, tu, tv, dx=0: hand[2](w, h, tu, tv, dx) if dx else build("vertex.cpp", "copy", {"COPY_W": w, "COPY_H": h, "COPY_TU": tu, "COPY_TV": tv, "COPY_S": copy_plan((4 * tu, 4 * tv, w, h))[0]}, lat)[0]
    gen = RR.gen_shaders
    def gen_shaders():
        gen()
        for n in ("gtexi", "gdepth", "gtoon") + (("gself",) if RR.SELF else ()):
            RR.SHADERS[n], RR.CONSTS[n] = build_px(RR, n)
    RR.gen_shaders = gen_shaders


def build_px(RR, n):
    """-> a pixel shader's text, the frame's constants from 16 on"""
    s = Slots(); t, i = build("pixel.cpp", n, {"AXIS": RR.SELF["axis"]} if n == "gself" else {}, RR.SHADER_LAT, s)
    k = dict(i["frame"])
    if n == "gself":
        N = numbers_of(RR); k.update({16 + j: N[x] for j, x in enumerate(FRAME)})
    return t, [k.get(j, 0) for j in range(16, max(k, default=15) + 1)]


def model(V, S, RR, own):
    """the reference model's part"""
    V.LIGHT0 = int(RR.TOON_THR * 8192); RR.TOON_THR = 0
    S.MARK = (DARK, DARK) if own else (V.i2f(-1), None)
    S.MAPFAR = FAR
    def row(g, r, a):                                       # 1's number first (shaders/vertex.cpp)
        t = g[4 * r + 3]
        for k, x in enumerate((a[0], a[1], a[3])):
            t = V.fadd(t, V.fmul(g[4 * r + k], x))
        return t
    V.model_light = lambda acc, g: [V.f2i(row(g, r, acc)) for r in range(3)]
    def model_shadow(acc, g, offs):
        x, y, w = (row(g, r, acc) for r in range(3)); w = V.R.frcp(w, 1)
        return [V.f2i(V.fadd(V.fmul(x, w), offs[0])), V.f2i(V.fadd(V.fmul(y, w), offs[1])), V.f2i(V.fadd(V.fmul(w, g[13]), g[12]))]
    V.model_shadow = model_shadow
    numbers = S.self_numbers
    def self_numbers(*a, **k):
        r = numbers(*a, **k); RR.SELF["pixel"] = pixel(V, RR, numbers_of(RR), RR.SELF["axis"])
        return r
    S.self_numbers = self_numbers


def numbers_of(RR):
    N = dict(zip(RR.SELF_REG, RR.SELF["N"])); N["dk"] = N[("da", "db", "dc")[RR.SELF["axis"]]]
    return N


def pixel(V, RR, N, axis):
    """gself, bit-exact: (texture, texel, pixel, triangle) -> its colour"""
    s16 = lambda x: (x & 0xFFFF) - ((x & 0x8000) << 1)
    def f(tex, c, px, py, t):
        P, o = t["gplanes"], t["org"]
        if P[3][0] == DARK:
            return RR.toon_model(c, -1)
        x, y = V.i2f(16 * px + 8 - o[0]), V.i2f(16 * py + 8 - o[1])
        at = lambda p: V.fadd(V.fmul(x, p[1]), p[0])
        light = s16(V.f2i(V.fadd(V.fmul(y, P[3][2]), at(P[3])))); w = V.R.frcp(V.fadd(V.fmul(y, P[0][2]), at(P[0])), 1)
        p, q = V.fmul(V.i2f(px), w), V.fmul(V.i2f(py), w)
        a = [V.fadd(V.fmul(w, N[k + "c"]), N[k + "d"]) for k in "uv"]
        mu = V.f2i(V.fadd(V.fmul(p, N["ua"]), a[0]))
        mv = V.f2i(V.fadd(V.fmul(q, N["vb"]), a[1])); md = V.f2i(V.fadd(V.fmul((p, q, w)[axis], N["dk"]), N["dd"]))
        x0, y0, mw, mh = RR.SELF["at"]
        assert x0 <= mu >> 8 < x0 + mw and y0 <= mv >> 8 < y0 + mh, f"{mu / 256}, {mv / 256} at {px}, {py}: outside the map"
        d = s16(tex[(mv >> 8) << 8 | mu >> 8]) - s16(md)
        assert -16384 <= d < 16384 and -16384 <= light < 16384, f"light {light}, depths {d} apart at {px}, {py}: more than 15 bits"
        return RR.toon_model(c, min(light, d))
    return f
