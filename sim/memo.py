"""Runs a build step once for the same input: sim/memo.py OUT FILE... -- COMMAND ... has COMMAND make OUT from the FILEs and keeps a copy;
a later call with the same command and file contents (their folders do not matter) gets the copy instead. Of several calls for the same thing
at a time the first makes it and the others wait. The copies: SIMCACHE (default syn/build/cache), the 80 newest; SIMCACHE=- keeps none."""
import fcntl, hashlib, os, shutil, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))


def main():
    a = sys.argv[1:]
    i = a.index("--")
    out, files, cmd = a[0], a[1:i], a[i + 1:]
    keep = os.environ.get("SIMCACHE") or os.path.join(os.path.dirname(HERE), "syn", "build", "cache")
    if keep == "-":
        return subprocess.call(cmd)
    text = "\0".join(cmd)
    for f in sorted(files + [out], key=len, reverse=True):
        text = text.replace(f, os.path.basename(f))
    h = hashlib.sha256(text.encode())
    tool = os.path.realpath(shutil.which(cmd[0]) or cmd[0])          # another version of the tool: another result
    h.update(f"{tool} {os.path.getsize(tool)} {int(os.path.getmtime(tool))}".encode())
    for f in files:
        h.update(hashlib.sha256(open(f, "rb").read()).digest())
    os.makedirs(keep, exist_ok=True)
    k = os.path.join(keep, h.hexdigest()[:32])
    with open(k + ".lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)         # (gone when this process ends, however it ends)
        if os.path.exists(k):
            if os.path.exists(out):
                os.remove(out)                   # a new file, never new contents in an old program's place (macOS stops those)
            shutil.copy(k, out); os.utime(k)
            return 0
        rc = subprocess.call(cmd)
        if rc == 0 and os.path.exists(out):
            shutil.copy(out, k + ".new"); os.replace(k + ".new", k)
            old = sorted((x for x in os.scandir(keep) if len(x.name) == 32), key=lambda x: -x.stat().st_mtime)[80:]
            for x in old:
                for f in (x.path, x.path + ".lock"):
                    if os.path.exists(f):
                        os.remove(f)
        return rc


if __name__ == "__main__":
    sys.exit(main())
