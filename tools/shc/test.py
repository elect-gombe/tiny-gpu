#!/usr/bin/env python3
"""All tests of the shader compiler, side by side: python3 tools/shc/test.py [cpp pairs programs spv wide]     (default: all; JOBS: processes in all, default 8). Without a circuit."""
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
PARTS = dict(cpp=("test_cpp.py", 2), pairs=("test_pairs.py", 1), programs=("programs.py", 2), spv=("test_spv.py", 2), wide=("wide/test.py", 2))      # (processes, of 8)


def main():
    names = sys.argv[1:] or list(PARTS); jobs = int(os.environ.get("JOBS", 8)); share = sum(PARTS[n][1] for n in names); t = time.time(); run = {}; bad = 0
    for n in names:
        run[n] = subprocess.Popen([sys.executable, os.path.join(HERE, PARTS[n][0])], env=dict(os.environ, JOBS=str(max(1, jobs * PARTS[n][1] // share))), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    for n, p in run.items():
        out = p.communicate()[0]; bad += bool(p.returncode); print(out if p.returncode else f"{n}: " + (out.strip().split("\n") or [""])[-1], flush=True)
        if p.returncode:
            print(f"{n}: FAILED")
    print(f"{'FAIL' if bad else 'PASS'}: {len(names)} parts, {time.time() - t:.0f} s"); sys.exit(bool(bad))


if __name__ == "__main__":
    main()
