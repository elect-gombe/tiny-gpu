#!/usr/bin/env python3
"""The fastest in the circuit of several orders sim/order_loop.py finds for the loops of a frame's kernels -> tools/shc/wide/orders.txt, which it takes them from after that: so an ordinary
compile needs no simulator and gives the same programs every time. Again after a change of the compiler or of a shader: a loop whose question is not in the file is searched as if it did not exist.
  [variables of syn/host/run_frame.py: SHC=1 POSE=.. VSORT=128 ..] python3 tools/shc/wide/pick.py [-n 12] [-j 4] [-c POSE ..]
-n: orders (seeds of the search) a loop, -j: simulations side by side (KONLY=1: the kernels alone), -c: other poses to compare what was picked with the search's own answer on.
A run whose records are not the model's, or that stops, does not count. Logs: OUT/pick-*.txt"""
import argparse
import contextlib
import json
import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.join(HERE, "..", "..", "..")


def one(f):
    """run_frame.py in this process -> f: ok, programs: [[address, [[question, order, what goes before the loop]]]], cycles by address"""
    sys.path[:0] = [os.path.join(ROOT, "syn", "host"), os.path.join(ROOT, "sim")]
    import order_loop
    import run_frame
    import sbann
    import sched
    progs = []; own = sched.for_env
    def for_env(words, src, env, *a):
        order_loop.NOTE = n = []; r = own(words, src, env, *a); order_loop.NOTE = None
        if n:
            progs.append((sbann.for_env(r[0], env), n))
        return r
    sched.for_env = for_env
    with open(f + ".txt", "w") as log, contextlib.redirect_stdout(log):
        ok = not run_frame.main()
    mem, at, cyc = {}, 0, {}
    for l in open(os.path.join(os.environ["OUT"], "frame.hex")):
        if l[0] == "@":
            at = int(l[1:], 16)
        else:
            mem[at] = int(l, 16); at += 1
    for p, y in re.findall(r"^KERNEL LAUNCH (\w+) \S+ \S+ (\d+)", open(f + ".txt").read(), re.M):
        cyc[p] = cyc.get(p, 0) + int(y)
    where = lambda ws: next((p for p in cyc if all(mem.get((int(p, 16) << 8) + k) == w for k, w in enumerate(ws))), None)
    json.dump(dict(ok=ok and bool(cyc), progs=[(where(ws), n) for ws, n in progs], cyc=cyc), open(f, "w"))


def main():
    if sys.argv[1:2] == ["-one"]:
        return one(sys.argv[2])
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("-n", type=int, default=12); p.add_argument("-j", type=int, default=4); p.add_argument("-c", nargs="*", default=[]); a = p.parse_args()
    out = os.path.abspath(os.environ.get("OUT", os.path.join(ROOT, "syn", "build", "pick"))); os.makedirs(out, exist_ok=True); orders = os.path.join(HERE, "orders.txt")
    def run(name, **v):
        f = os.path.join(out, name); env = dict(os.environ, KONLY="1", OUT=os.path.join(out, name + ".d"), **v)
        if os.path.exists(f):
            os.remove(f)
        r = subprocess.run([sys.executable, os.path.abspath(__file__), "-one", f], env=env, stderr=subprocess.PIPE, text=True)
        r = json.load(open(f)) if os.path.exists(f) else dict(ok=False, progs=[], cyc={}, error=r.stderr[-300:])
        print(f"{name:12}", " ".join(f"{p}:{c}" for p, c in r["cyc"].items()), "sum", sum(r["cyc"].values()), "" if r["ok"] else "NOT OK " + r.get("error", ""), flush=True); return r
    go = lambda s: run(f"pick-{s}", SCHED_SEED=str(s)); R = [go(1)]                         # (the first one alone: it builds the simulator, which the others find in sim/memo.py's store)
    with ThreadPoolExecutor(a.j) as ex:
        R = [r for r in R + list(ex.map(go, range(2, a.n + 1))) if r["ok"]]
    if not R:
        return 1
    text = lambda n: " : ".join([key(n[0]), " ".join(map(str, n[1])), " ".join(map(str, n[2]))]).rstrip() + "\n"
    keep = {}
    for l in open(orders) if os.path.exists(orders) else []:
        if l[0] != "#":
            keep[l.split(" ")[0]] = l
    for k, (at, _) in enumerate(R[0]["progs"]):
        if at:
            for n in min(R, key=lambda r: r["cyc"][at])["progs"][k][1]:
                keep[key(n[0])] = text(n)
    with open(orders, "w") as f:
        f.write("# tools/shc/wide/pick.py: the orders of loops that were the fastest in the circuit. The question (order_loop.py) : the order : what goes before the loop\n" + "".join(keep.values()))
    with ThreadPoolExecutor(a.j) as ex:                                                  # as an ordinary compile has it now, and as it had it before
        P = [os.environ.get("POSE", ""), *a.c]; list(ex.map(lambda x: run(f"{x[1]}-{x[0]}", POSE=P[x[0]], **({"SCHED_SEED": "1"} if x[1] == "search" else {})), [(i, w) for i in range(len(P)) for w in ("search", "picked")]))


def key(text, o=[]):
    if not o:
        sys.path[:0] = [os.path.join(ROOT, "sim")]; import order_loop; o.append(order_loop)
    return o[0].key(text)


if __name__ == "__main__":
    sys.exit(main())
