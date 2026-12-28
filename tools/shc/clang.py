"""clang for both front ends (spv.py: SPIR-V, cpp.py: C++): the target and what it must not do to the core's numbers and loops."""
import os
import subprocess
import sys

from spirv import Err

HERE = os.path.dirname(os.path.abspath(__file__))
CLANG = os.environ.get("SHC_CLANG", "clang")
FLAGS = ["--target=armv7-none-eabi", "-std=c++20", "-O2", "-ffreestanding", "-fno-exceptions", "-fno-rtti", "-fwrapv", "-ffp-contract=off", "-fno-math-errno", "-fno-vectorize", "-fno-slp-vectorize", "-fno-strict-aliasing",
         "-fno-jump-tables", "-fno-finite-loops", "-mllvm", "-unroll-runtime=false", "-mllvm", "-replexitval=never", "-I", HERE]


def llvm_ir(*args, text=None):
    """the LLVM IR of a file (args: more flags and its name) or of a text (the name is -); clang's warnings go to stderr"""
    r = subprocess.run([CLANG, *FLAGS, "-S", "-emit-llvm", "-o", "-", *args], input=text, capture_output=True, text=True)
    if r.returncode:
        raise Err("clang: " + r.stderr[:3000])
    if r.stderr:
        print(r.stderr, file=sys.stderr)
    return r.stdout
