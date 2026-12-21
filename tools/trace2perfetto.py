#!/usr/bin/env python3
"""trace.txt (tb_host TRACE=1) -> Chrome/Perfetto JSON (open in https://ui.perfetto.dev).

usage: trace2perfetto.py trace.txt out.json [kernel.s] [--from C] [--to C] [--mhz 63]
Tracks: one per warp (state spans + each issued instruction), dmem FSM, DMA FSM,
shared-memory reads/writes (port a: gpu, port b: DMA), counters in_p/out_p/mem_claim.
Time: 1 cycle at --mhz (default 63 MHz, so 1 us ~ 63 cycles)."""
import json, re, sys

ST = ["idle", "issue", "fetch", "mem_wait", "fp_wait", "operand", "hazard", "other_warp",
      "fp_spacing", "mul_spacing", "mem_claim", "other"]
OPN = {0: "G0", 1: "BR", 2: "CMP", 3: "ADD", 4: "SUB", 5: "MUL", 6: "DIV", 7: "LDR", 8: "STR",
       9: "CONST", 10: "FADD", 11: "FSUB", 12: "FMUL/FMA", 13: "FCMP", 14: "FCVT", 15: "RET"}
DMS = ["IDLE", "LOOK", "RD", "FILL", "WB", "ACK", "FL", "FL2"]
DMA = ["POLL", "W", "CHK", "OUT", "CLR", "IN", "INE", "d7"]

def main():
    a = sys.argv[1:]
    opt = {"--from": 0, "--to": 1 << 62, "--mhz": 63.0}
    pos = []
    i = 0
    while i < len(a):
        if a[i] in opt: opt[a[i]] = float(a[i + 1]); i += 2
        else: pos.append(a[i]); i += 1
    src, dst = pos[0], pos[1]
    asm = []
    if len(pos) > 2:     # pc -> source line: one instruction a line, labels and comments skipped
        for l in open(pos[2]):
            l = re.sub(r"(;|//).*$", "", l).strip()
            if not l or l.endswith(":") or l.startswith("."): continue
            asm.append(l)
    us = 1.0 / opt["--mhz"]
    ev = []
    def meta(tid, name, order):
        ev.append({"ph": "M", "pid": 1, "tid": tid, "name": "thread_name", "args": {"name": name}})
        ev.append({"ph": "M", "pid": 1, "tid": tid, "name": "thread_sort_index", "args": {"sort_index": order}})
    ev.append({"ph": "M", "pid": 1, "name": "process_name", "args": {"name": "tiny-gpu core 0"}})
    open_span = {}          # track -> (name, start cycle)
    def span(tid, name, c):
        cur = open_span.get(tid)
        if cur and cur[0] == name: return
        if cur and cur[0] is not None:
            ev.append({"ph": "X", "pid": 1, "tid": tid, "name": cur[0], "ts": cur[1] * us, "dur": (c - cur[1]) * us})
        open_span[tid] = (name, c)
    nw = None; last = 0; prev = {}
    for line in open(src):
        t = line.split()
        c = int(t[1])
        if c < opt["--from"]: continue
        if c >= opt["--to"]: break
        last = c
        if t[0] == "C":
            st = t[2]
            if nw is None:
                nw = len(st)
                for w in range(nw): meta(10 + w, f"warp {w}", w)
                meta(100, "dmem FSM", 50); meta(101, "DMA FSM", 51); meta(102, "SM port a (gpu)", 52); meta(103, "SM port b (DMA)", 53)
            for w in range(nw):
                s = int(st[nw - 1 - w], 16)
                span(10 + w, None if s == 0 else ST[s] if s < len(ST) else f"s{s}", c)
            if t[3] == "1":
                w, op, pc = int(t[4]), int(t[5], 16), int(t[6])
                name = asm[pc] if pc < len(asm) else f"{OPN.get(op, op)} pc={pc}"
                ev.append({"ph": "i", "s": "t", "pid": 1, "tid": 10 + w, "name": name, "ts": c * us,
                           "args": {"pc": pc, "op": OPN.get(op, op)}})
            span(100, DMS[int(t[8])], c); span(101, DMA[int(t[9])], c)
            for k, v in (("mem_claim", int(t[7])), ("in_p", int(t[10])), ("out_p", int(t[11]))):
                if prev.get(k) != v:
                    ev.append({"ph": "C", "pid": 1, "name": k, "ts": c * us, "args": {k: v}}); prev[k] = v
        elif t[0] in ("AW", "AR"):
            A = int(t[2], 16)
            ev.append({"ph": "i", "s": "t", "pid": 1, "tid": 102, "ts": c * us,
                       "name": f"{'W' if t[0] == 'AW' else 'R'} slot{(A & 0x1fff) >> 5} w{A & 31}",
                       "args": {"addr": hex(A), "data": t[3]}})
        elif t[0] == "BW":
            bi = int(t[2], 16)
            ev.append({"ph": "i", "s": "t", "pid": 1, "tid": 103, "ts": c * us,
                       "name": f"DMA slot{bi >> 4} k{bi & 15}", "args": {"data": t[3], "we": t[4]}})
    for tid in list(open_span): span(tid, "__end", last + 1)
    json.dump({"traceEvents": ev, "displayTimeUnit": "ns"}, open(dst, "w"))
    print(f"{len(ev)} events, cycles up to {last}, asm lines {len(asm)}")

main()
