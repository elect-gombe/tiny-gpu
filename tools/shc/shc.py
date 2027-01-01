#!/usr/bin/env python3
"""The shader compiler: C++ (.cpp, tgpu.h) or Vulkan's SPIR-V (.spv, .spvasm) -> the core's assembly. docs/shader-compiler.md.

  python3 tools/shc/shc.py shaders/toon.cpp -f toon_vs -o toon_vs.s -v              C++, for the core with 32-bit integers
  python3 tools/shc/shc.py shader.spv [-f ENTRY] [-s STATE.json] [-o out.s] -v      SPIR-V, for the same core (--target full: with the instructions it could have)
  python3 tools/shc/shc.py --target wide shaders/pixel.cpp -f gtoon                 C++, for the older core with 16-bit integers (tools/shc/wide)
  compile(path, name, ...) -> text, info, ...: cpp.Program or spv.Shader

> cpp.py and spv.py: the languages. Shared: clang.py, the reader of its output (llir.py), which instructions (core32.Select, k138.legal, bits.py), registers and branches (core32.Alloc), words (k138.py), the order (order.py; SPIR-V: --order), the model (sim32.py)."""
import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "..", "sim")]
from spirv import Err                                       # noqa: E402

spirv_file = lambda path: path.endswith((".spv", ".spvasm"))


def compile(path, name=None, defs=(), slots=(), order=None, fast=False, state=None, target=None, regs=32):
    """order None: C++ yes, SPIR-V no (the board's sim/sched32.py orders it)"""
    if not spirv_file(path):
        if target not in (None, "138k") or state:
            raise Err("a C++ shader has no --state, and no --target but wide")
        import cpp
        return cpp.compile_shader(path, name, defs, slots, order, fast)
    if defs or slots or fast:
        raise Err("-D, --slots and --fast are for C++")
    import spv
    if order and target == "full":
        raise Err("--order knows the instructions of the core only")
    r = spv.compile(spv.load(path), {**(state or {}), **({"entry": name} if name else {})}, (regs, regs), target or "138k")
    if order:
        r.text = ordered(r)
    return r


def ordered(r):
    """a program of spv.py (Shader) in the order that order.py finds"""
    import cpp
    import order
    no = sorted({x.split()[0] for x in r.text.split("\n") if x.strip() and x.split()[0].split(".")[0] in ("ATOM", "VOTE", "BRALL", "BRV")})
    if no:
        raise Err(f"--order cannot move {', '.join(no)}")
    return order.assembly(r.text, cpp.NREG, pixel=r.info["stage"] == "Fragment")


def main():
    if "--target" in sys.argv[:-1] and sys.argv[sys.argv.index("--target") + 1] == "wide":
        i = sys.argv.index("--target"); os.execv(sys.executable, [sys.executable, os.path.join(HERE, "wide", "shc.py"), *sys.argv[1: i], *sys.argv[i + 2:]])
    p = argparse.ArgumentParser(description="C++ and SPIR-V shaders for tiny-gpu"); p.add_argument("file"); p.add_argument("-f", "-e", "--name", "--entry", dest="name", help="the shader's name (SPIR-V: the entry point)")
    p.add_argument("-o"); p.add_argument("-v", action="store_true", help="counts and what a driver needs, to stderr"); p.add_argument("--ir", action="store_true", help="clang's output"); p.add_argument("--words", action="store_true", help="the instructions' words in front")
    p.add_argument("--target", choices=("138k", "full", "wide"), help="138k (default): the core with 32-bit integers, on the 138K and the 20K; full: SPIR-V with every instruction of docs/vulkan-shaders.md, sim32.py only; wide: the core with 16-bit integers")
    p.add_argument("--order", action="store_true", default=None, help="search the instructions' order (C++: always)"); p.add_argument("--no-order", action="store_false", dest="order")
    c = p.add_argument_group("C++"); c.add_argument("-D", action="append", default=[]); c.add_argument("--slots", default="", help="k of frame(k) that are free for the compiler, with commas"); c.add_argument("--fast", action="store_true", help="sums and products in another order, where that is shorter")
    s = p.add_argument_group("SPIR-V"); s.add_argument("-s", "--state", help="JSON: what the pipeline knows (tocpp.Cpp)"); s.add_argument("--cpp", action="store_true", help="the C++ it is translated to"); s.add_argument("--regs", type=int, default=32)
    a = p.parse_args(); defs = dict((x.split("=", 1) + ["1"])[:2] for x in a.D)
    try:
        import spv
        state = spv.state_of(a.state) if a.state else None
        if a.cpp:
            import tocpp
            print(tocpp.Cpp(spv.load(a.file), {**(state or {}), **({"entry": a.name} if a.name else {})}).text(), end=""); return
        if a.ir and not spirv_file(a.file):
            import cpp
            print(cpp.to_ir(a.file, defs)); return
        r = compile(a.file, a.name, defs, [int(x) for x in a.slots.split(",") if x], a.order, a.fast, state, a.target, a.regs); t = r.ir if a.ir else r.text
        if a.words and not a.ir:
            import k138
            t = "".join(f"{'' if l.endswith(':') else ' ' * 16 if w is None else f'{w:016x}'}{l}\n" for l, w in k138.words(t))
    except Err as e:
        sys.exit(f"shc: {e}")
    if a.v:
        print("\n".join(f"{k}: {v}" for k, v in r.info.items()), file=sys.stderr)
    open(a.o, "w").write(t) if a.o else print(t, end="")


if __name__ == "__main__":
    main()
