#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""rust-parts.py CRATES OUT Cargo.lock ..: unpacks the .crate files (as crates.io gives them) that these lock files name to OUT, as cargo wants them for work without the network. Each one has to match its checksum."""
import hashlib, json, os, re, sys, tarfile
src, out = sys.argv[1:3]; n = 0; os.makedirs(out, exist_ok=True)
for lock in sys.argv[3:]:
    for name, ver, want in re.findall(r'\[\[package\]\]\nname = "([^"]+)"\nversion = "([^"]+)"\nsource = "registry[^"]*"\nchecksum = "([0-9a-f]{64})"', open(lock).read()):
        d = f"{out}/{name}-{ver}"; f = f"{src}/{name}-{ver}.crate"; n += 1
        if os.path.exists(d + "/.cargo-checksum.json"): continue
        if hashlib.sha256(open(f, "rb").read()).hexdigest() != want: sys.exit(f"{f}: not what the lock file wants")
        with tarfile.open(f) as t: t.extractall(out, filter="data")
        json.dump({"files": {}, "package": want}, open(d + "/.cargo-checksum.json", "w"))
print(n, "crates in", out)
import subprocess
for p in sorted(os.listdir(P := os.path.join(os.path.dirname(os.path.abspath(__file__)), "rust-patches"))):		# (what 32-bit RISC-V needs; a second time changes nothing)
    d = f"{out}/{p[:-6]}"
    if os.path.isdir(d) and subprocess.run(["patch", "-p1", "-N", "-s", "--dry-run", "-d", d, "-i", f"{P}/{p}"], capture_output=True).returncode == 0: subprocess.run(["patch", "-p1", "-N", "-s", "-d", d, "-i", f"{P}/{p}"], check=True); print("patched", p[:-6])
import shutil		# (the crate of libseccomp gives way to our own: see rust-seccomp/src/lib.rs)
if os.path.isdir(d := out + "/libseccomp-0.4.0"):
    sums = open(d + "/.cargo-checksum.json").read(); shutil.rmtree(d); shutil.copytree(os.path.join(os.path.dirname(P), "rust-seccomp"), d); open(d + "/.cargo-checksum.json", "w").write(sums); print("libseccomp is our own")
