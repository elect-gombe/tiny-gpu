#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""view.py RAM QMP [PORT] [SIMULATOR]: the guest's screen in a web browser, http://127.0.0.1:PORT, with mouse and keyboard. RAM: the file with the guest's memory; the picture is the one whose number the driver gave to the GPU
(the page at 0xa1000000: test/linux/fake_gpu.h), as the board's HDMI output would read it. QMP: QEMU's control socket, for the input. Only this computer can reach it.
With SIMULATOR there is a button that has the circuit (Verilator, 256 MB) do the next ten starts of the GPU once more and compares the memory (circuit.py)."""
import http.server, json, mmap, os, shutil, socket, struct, subprocess, sys, threading, time
import zlib
ram = open(sys.argv[1], "rb"); M = mmap.mmap(ram.fileno(), 0x24000000, prot=mmap.PROT_READ); PORT = int(sys.argv[3]) if len(sys.argv) > 3 else 8138
W, H, STRIDE = 640, 480, 2048
PAGE = """<!doctype html><meta charset=utf-8><title>tinygpu</title><style>body{margin:0;background:#1b1d21;color:#c9ccd2;font:13px sans-serif;display:grid;justify-items:center;gap:8px;padding:10px}canvas{outline:1px solid #444;cursor:none;image-rendering:pixelated;max-width:100%}canvas:focus{outline-color:#7aa2f7}</style>
<canvas id=c width=640 height=480 tabindex=0></canvas><div id=s>...</div><button id=b hidden>Check the next pictures with the circuit simulation (about a minute)</button><pre id=r style="font-size:12px;margin:0"></pre><script>
const c=document.getElementById('c'),g=c.getContext('2d'),im=g.createImageData(640,480),o=new Uint32Array(im.data.buffer),s=document.getElementById('s');let n=0,t0=performance.now(),q=[],busy=false;
const T=new Uint32Array(65536);for(let i=0;i<65536;i++){const r=i>>11,v=i>>5&63,b=i&31;T[i]=(255<<24|(b<<3|b>>2)<<16|(v<<2|v>>4)<<8|(r<<3|r>>2))>>>0}
(async()=>{let last='0';for(;;){try{const r=await fetch('/f?'+last);if(r.status==200){last=r.headers.get('x-n');const a=new Uint16Array(await r.arrayBuffer());for(let i=0;i<a.length;i++)o[i]=T[a[i]];g.putImageData(im,0,0);n++}
const t=performance.now();if(t-t0>1000){s.textContent=(n*1000/(t-t0)).toFixed(1)+' pictures a second. Click the picture to type into it.';n=0;t0=t}}catch(e){s.textContent='no connection';await new Promise(f=>setTimeout(f,1000))}}})();
const B=document.getElementById('b'),R=document.getElementById('r');B.onclick=()=>fetch('/c',{method:'POST',headers:{'x-tinygpu':'1'},body:'[]'});setInterval(async()=>{try{const j=await(await fetch('/s')).json();B.hidden=!j.can;B.disabled=j.busy;R.textContent=j.text}catch(e){}},1000);
async function go(){if(busy)return;busy=true;while(q.length){const b=q;q=[];try{await fetch('/i',{method:'POST',headers:{'x-tinygpu':'1'},body:JSON.stringify(b)})}catch(e){}}busy=false}
const at=e=>{const r=c.getBoundingClientRect();return[(e.clientX-r.left)/r.width,(e.clientY-r.top)/r.height]};
const mv=e=>{const p=at(e);if(q.length&&q[q.length-1][0]=='m')q.pop();q.push(['m',...p])};
c.onpointermove=e=>{mv(e);go()};c.onpointerdown=e=>{c.focus();c.setPointerCapture(e.pointerId);mv(e);q.push(['b',e.button,1]);go();e.preventDefault()};c.onpointerup=e=>{mv(e);q.push(['b',e.button,0]);go()};c.oncontextmenu=e=>e.preventDefault();
c.addEventListener('wheel',e=>{q.push(['w',e.deltaY>0?1:-1]);go();e.preventDefault()},{passive:false});c.onkeydown=e=>{if(!e.repeat)q.push(['k',e.code,1]);go();e.preventDefault()};c.onkeyup=e=>{q.push(['k',e.code,0]);go();e.preventDefault()};</script>"""
KEY = {f"Key{a}": a.lower() for a in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"} | {f"Digit{d}": str(d) for d in range(10)} | {f"F{k}": f"f{k}" for k in range(1, 13)} | dict(
    Enter="ret", Escape="esc", Backspace="backspace", Tab="tab", Space="spc", Minus="minus", Equal="equal", BracketLeft="bracket_left", BracketRight="bracket_right", Backslash="backslash", Semicolon="semicolon", Quote="apostrophe", Backquote="grave_accent",
    Comma="comma", Period="dot", Slash="slash", ShiftLeft="shift", ShiftRight="shift_r", ControlLeft="ctrl", ControlRight="ctrl_r", AltLeft="alt", AltRight="alt_r", MetaLeft="meta_l", MetaRight="meta_r", CapsLock="caps_lock",
    ArrowUp="up", ArrowDown="down", ArrowLeft="left", ArrowRight="right", Home="home", End="end", PageUp="pgup", PageDown="pgdn", Insert="insert", Delete="delete")


class Qmp:
    def __init__(s): s.f = None; s.lock = threading.Lock()
    def say(s, **a):
        s.f.write(json.dumps(a) + "\n"); s.f.flush()
        while True:
            r = json.loads(s.f.readline())
            if "return" in r or "error" in r: return r
    def send(s, ev):
        with s.lock:
            for _ in range(2):
                try:
                    if not s.f: k = socket.socket(socket.AF_UNIX); k.connect(sys.argv[2]); s.f = k.makefile("rw"); s.f.readline(); s.say(execute="qmp_capabilities")
                    return s.say(execute="input-send-event", arguments={"events": ev})
                except (OSError, ValueError): s.f = None


qmp = Qmp()
SIM = sys.argv[4] if len(sys.argv) > 4 and os.path.exists(sys.argv[4]) else None; KEEP = os.path.join(os.path.dirname(os.path.abspath(sys.argv[2])), "keep"); check = {"can": bool(SIM), "busy": False, "text": ""}
def circuit():
    try:
        for d in os.listdir(KEEP):
            if d.isdigit(): shutil.rmtree(f"{KEEP}/{d}")
        open(KEEP + "/want", "w").write("10"); check["text"] = "waiting for ten jobs: move the mouse in the picture"; t = time.time()
        while not os.path.exists(KEEP + "/9/after.idx"):
            if time.time() - t > 60: check["text"] = "nothing was drawn"; return
            time.sleep(.2)
        time.sleep(.5); check["text"] = "the circuit is at work .."; r = subprocess.run([sys.executable, "-I", os.path.join(os.path.dirname(os.path.abspath(__file__)), "circuit.py"), KEEP, SIM, "6"], capture_output=True, text=True, preexec_fn=lambda: os.nice(10))
        check["text"] = "\n".join(l.split(" (")[0] for l in r.stdout.splitlines()) or r.stderr[-500:]
    except Exception as e: check["text"] = repr(e)
    finally: check["busy"] = False


def events(b):
    btn = lambda n, d: {"type": "btn", "data": {"button": n, "down": bool(d)}}
    for e in b:
        if e[0] == "m": yield [{"type": "abs", "data": {"axis": a, "value": max(0, min(32767, int(v * 32767)))}} for a, v in zip("xy", e[1:3])]
        elif e[0] == "b": yield [btn(("left", "middle", "right")[e[1] if e[1] in (0, 1, 2) else 0], e[2])]
        elif e[0] == "w": n = "wheel-down" if e[1] > 0 else "wheel-up"; yield [btn(n, 1)]; yield [btn(n, 0)]
        elif e[0] == "k" and e[1] in KEY: yield [{"type": "key", "data": {"key": {"type": "qcode", "data": KEY[e[1]]}, "down": bool(e[2])}}]


def picture():
    show = struct.unpack_from("<I", M, 0x21000000 + 12)[0]; a = 0x10000000 + ((show & 0x7FFFFFFF) << 18)
    if not show or a + STRIDE * H > 0x20000000: return bytes(2 * W * H)
    b = M[a:a + STRIDE * H]; return b"".join(b[y * STRIDE:y * STRIDE + 2 * W] for y in range(H))


class Web(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def log_message(s, *a): pass
    def mine(s): return s.headers.get("host", "").split(":")[0] in ("127.0.0.1", "localhost")          # (not under another name: no other site's page may ask)
    def answer(s, code, body=b"", kind="application/octet-stream", **h):
        s.send_response(code); s.send_header("content-length", str(len(body))); s.send_header("content-type", kind); s.send_header("cache-control", "no-store")
        for k, v in h.items(): s.send_header(k.replace("_", "-"), v)
        s.end_headers(); s.wfile.write(body)
    def do_GET(s):
        if not s.mine(): return s.answer(403)
        if s.path == "/": return s.answer(200, PAGE.encode(), "text/html")
        if s.path == "/s": return s.answer(200, json.dumps(check).encode(), "application/json")
        if not s.path.startswith("/f"): return s.answer(404)
        last = s.path.partition("?")[2]; end = time.time() + 1
        while True:
            b = picture(); n = str(zlib.crc32(b))
            if n != last: return s.answer(200, b, x_n=n)
            if time.time() > end: return s.answer(204)
            time.sleep(.015)
    def do_POST(s):
        b = s.rfile.read(min(int(s.headers.get("content-length", 0)), 1 << 16))
        if not s.mine() or s.headers.get("x-tinygpu") != "1" or s.path not in ("/i", "/c"): return s.answer(403)
        if s.path == "/c":
            if SIM and not check["busy"]: check["busy"] = True; threading.Thread(target=circuit, daemon=True).start()
            return s.answer(204)
        for e in events(json.loads(b)): qmp.send(e)
        s.answer(204)


if __name__ == "__main__":
    print(f"http://127.0.0.1:{PORT}", flush=True); http.server.ThreadingHTTPServer(("127.0.0.1", PORT), Web).serve_forever()
