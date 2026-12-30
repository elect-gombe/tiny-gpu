"""The SPIR-V front end of shc.py: Vulkan shaders for a tiny-gpu with 32-bit integer registers: SPIR-V -> C++ (tocpp.py, rt.h) -> clang -O2 -> LLVM IR -> core32.py -> assembly.

  compile(module's bytes, state) -> Shader: text, info (descriptors, varyings, outputs, work group ...: what a driver needs), data (the constant arrays' words)"""
import copy
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import clang                                               # noqa: E402
import core32                                              # noqa: E402
import spirv                                               # noqa: E402
import tocpp                                               # noqa: E402
from spirv import Err                                      # noqa: E402

UNROLL = ["-mllvm", "-unroll-threshold=300"]              # (138K: a turn's copies, counting and branch cost more there than words of the program do)
PLUS = ["-fno-signed-zeros"]                                # (x + 0 is x)
LONG = 900                                                 # instructions; with more than that loops stay loops (the program memory: 1024)


class Shader:
    def __init__(self, text, info, data, cpp, ir):
        self.text, self.info, self.data, self.cpp, self.ir = text, info, data, cpp, ir


def to_ir(cpp, more=()):
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "shader.cpp"); open(p, "w").write(cpp)
        return clang.llvm_ir("-w", *more, p)


def compile(data, state=None, nreg=(32, 32), target="full", threads=16, tri=12):
    """state["launch"]: [(set, binding) or byte]: buffers whose address is another one in each launch: always in its slots (c[16] ..), never read from the constant memory
    threads: of a warp, for the 138K core; tri: a triangle's numbers in the core (more: from memory)"""
    if target == "138k":
        if (state or {}).get("color", "rgb565") != "rgb565":
            raise Err("a pixel of 32 bits (138K: rgb565)")
        state = {**(state or {}), "color": "rgb565", "demote": True, "TG_138K": True}
    c = tocpp.Cpp(data, state); cpp = "#define TG_138K 1\n" * (target == "138k") + "#define TG_TEXLF 1\n" * bool(target == "138k" and int(os.environ.get("TG_TEXLF", 0))) + c.text(); base = {**c.info, "stage": c.model, "local": c.local, "threads": threads, "tri": tri}
    if (state or {}).get("launch"):
        base["launch"] = [k if isinstance(k, int) else c.info["descriptors"][tuple(k)] for k in state["launch"]]
    for more in (UNROLL + PLUS, PLUS) if target == "138k" else ((),):
        ir = to_ir(cpp, more); info = copy.deepcopy(base)
        try:
            t, words = core32.compile_ir(ir, "sh_main", nreg, info, target)
        except Err as e:
            e.cpp, e.ir = cpp, ir
            if not more:
                raise
        else:
            if not more or info["instructions"] <= LONG:
                break
    lost = [b for b in info.get("launch", ()) if ("half", b) not in info["slots"]]
    if lost:                                                # (read from the constant memory, which has not the launch's number)
        raise Err(f"constants that a launch changes got no slot: {lost}")
    return Shader(t, info, words, cpp, ir)


CLIP = 64                                                   # (link: behind the push constants of these shaders)


def link(fs, size, depth=False, affine=()):
    """what a vertex shader's state gets from its pixel shader (Shader): the outputs that are read, and for "screen" what is divided by w, scaled and moved where the pixel shader
    wants that (numbers known here only; the rest is left to the program that makes the triangles' numbers: outputs of the vertex shader's info with "scaled" are done).
    depth: z / w = a + b / w for all vertices, as every plain perspective projection has it, and the driver knows a and b: no output for it.
    affine: outputs (location, component) that are a linear function of the place in the world (a place in a shadow map): no output for them either, the driver gives the function to the setup.
    One that the pixel shader takes without perspective: the vertex shader works it out from gl_Position (x, y, w and 1 times four floats of the constant memory, from byte state["screen"]["clip"][key] on: with the pixel shader's scale and summand in them)"""
    v = fs.info["varyings"]; at = {x["tri"]: (x["location"], x["component"]) for x in v if x["kind"] == "perspective"}; lin = {x["tri"]: (x["location"], x["component"]) for x in v if x["kind"] == "linear"}; done = {}
    clip = {k: CLIP + 16 * j for j, k in enumerate(k for k in affine if k in lin.values())}; affine = [k for k in affine if k not in clip]
    for k, m, s, *w in fs.info.get("scaled", ()):
        if k == 0 and not any(w) and not isinstance(s, tuple) or k in at and any(w) or k in lin and not any(w):
            done["z" if k == 0 else at.get(k) or lin[k]] = (m, 0, s) if isinstance(s, tuple) else (m, s)      # (a summand that the constant memory has: left to the setup)
    return {"reads": [(x["location"], x["component"]) for x in v if (x["location"], x["component"]) not in affine], "screen": {"size": tuple(size), "perspective": [k for k in at.values() if k not in affine], "scaled": {k: x for k, x in done.items() if (k != "z" or not depth) and k not in affine}, "depth": depth, "clip": clip}}


def load(path):
    b = open(path, "rb").read()
    return b if b[:4] in (b"\x03\x02\x23\x07", b"\x07\x23\x02\x03") else spirv.assemble(b.decode())


def state_of(path):
    s = json.load(open(path)); key = lambda k: tuple(int(x) for x in k.split(","))
    return {**s, "spec": {int(k): v for k, v in s.get("spec", {}).items()}, "vertex": {int(k): v for k, v in s.get("vertex", {}).items()}, "images": {key(k): v for k, v in s.get("images", {}).items()}}
