"""shaders/*.cpp in place of the hand-written programs of syn/host and sim/raster (SHC=1): the same functions, compiled"""
import hashlib
import json
import os

from shc import compile_shader

D = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "shaders")
INFO = []


def build(file, name, defs, lat):
    """compile_shader, with what was compiled before from the same sources kept in syn/build/shc"""
    here = os.path.dirname(os.path.abspath(__file__)); h = hashlib.sha256(repr((file, name, sorted(defs.items()), lat, sorted((k, v) for k, v in os.environ.items() if k[:3] in ("LFP", "LIN", "LME", "SCH")))).encode())
    for f in [os.path.join(D, file)] + [os.path.join(here, x) for x in ("tgpu.h", "irread.py", "shc.py", "backend.py", "../../sim/sched.py", "../../sim/asm.py")]:
        h.update(open(f, "rb").read())
    c = os.path.join(here, "..", "..", "syn", "build", "shc", h.hexdigest()[:24] + ".json")
    if os.path.exists(c):
        i, t = json.load(open(c))
    else:
        i = {}; t = compile_shader(os.path.join(D, file), name, defs, lat, i)
        os.makedirs(os.path.dirname(c), exist_ok=True); tmp = f"{c}.{os.getpid()}"
        json.dump([i, t], open(tmp, "w")); os.replace(tmp, c)
    INFO.append(i)
    return t


def install(V, S, RR):
    """SHC_ONLY=px or kn: only the pixel shaders or only the kernels"""
    only = os.environ.get("SHC_ONLY")
    lat = (6, 4, 20)
    b32 = lambda x: f"{hex(V.hi16(x) << 16)}UL"
    def kernel_f(stride=3, light=None, width=None, away=0, plain=False, union=None):
        assert not width and not plain
        d = {"STRIDE": stride}
        if light:
            d.update(zip(("LA", "LB", "LC"), map(b32, light)))
        if union:
            d.update(zip(("WX", "WY"), map(b32, union)))
        return build("vertex.cpp", "all" if union else "lit" if light else "plain", d, lat)
    def kernel_p(ybit=0, hdr="#{}, @1", hb=0, cull=None, flat=False, part=None):
        return build("setup.cpp", "pairs", dict(YBIT=ybit, HR=1 if "@1" in hdr else 0, HB=hb, CULL=-1 if cull is None else cull, FLAT=int(flat), PART={None: 0, "outline": 1, "shadow": 2}[part],
                                                LIT=int(S.LIT), AWAY=S.OUT_AWAY), (9, 5, 34))
    if only != "px":
        V.kernel_f = kernel_f; S.kernel_p = kernel_p
        V.kernel_l = lambda stride, at: build("vertex.cpp", "light", {"STRIDE": stride, "VIEW": at}, lat)
        V.kernel_mix = lambda: build("vertex.cpp", "mix", {}, lat)
        V.kernel_copy = lambda w, h, tu, tv: build("vertex.cpp", "copy", {"COPY_W": w, "COPY_TU": tu, "COPY_TV": tv}, lat)
    gen = RR.gen_shaders
    def gen_shaders():
        gen()
        for n in ("gtexi", "gdepth", "gtoon") + (("gself",) if RR.SELF else ()):
            RR.SHADERS[n] = build_px(RR, n)
    if only != "kn":
        RR.gen_shaders = gen_shaders


def build_px(RR, n):
    d = {"TOON_THR": int(RR.TOON_THR * 8192), "TOON_K0": RR.TOON_K[0], "TOON_K1": RR.TOON_K[1]}
    if n == "gself":
        d["SELF"] = 1; d.update({k.upper(): f"two({a}u,{b}u)" for k, (a, b) in zip(RR.SELF_REG, RR.SELF["num"])})
    return build("pixel.cpp", n, d, RR.SHADER_LAT)
