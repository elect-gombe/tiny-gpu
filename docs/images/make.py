#!/usr/bin/env python3
"""The pictures of docs/images that describe this fork, made again from the sources (docs/images/README.md). From the repository's root:
  python3 docs/images/make.py [diagrams] [cubes] [demos] [raster]      (without a name: all)
diagrams: chip.svg, core.svg: nothing but Python. cubes: cubes.png: numpy, Pillow, cc. demos: demo_*.png (syn/host/mcu/demos): the same, and ESP-IDF's RISC-V GCC is not needed. raster: raster_tex.png, raster_fog.png: Pillow, Verilator, yowasp-yosys (.venv)"""
import os, shutil, subprocess, sys, tempfile
from html import escape
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.abspath(os.path.join(HERE, "../.."))
ENV = dict(os.environ)          # as it was started: the modules that cubes() imports set variables of their own, which run_raster.py would take for its parameters

# ---- block diagrams: boxes at places given by hand, arrows from side to side
COL = {"cpu": "#dbeafe", "gpu": "#dcfce7", "mem": "#fef3c7", "io": "#ede9fe", "off": "#f3f4f6"}


class Svg:
    def __init__(self, w, h, title):
        self.w, self.h, self.back, self.lines, self.front, self.boxes = w, h, [], [], [], {}
        self.text(16, 26, title, 17, "start", True)

    def text(self, x, y, s, size=12, anchor="middle", bold=False):
        self.front.append(f'<text x="{x}" y="{y}" font-size="{size}" text-anchor="{anchor}"{" font-weight=\"bold\"" if bold else ""}>{escape(s)}</text>')

    def frame(self, x, y, w, h, name):
        self.back.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="8" fill="none" stroke="#6b7280" stroke-dasharray="6 4"/>')
        self.text(x + 10, y + 18, name, 12, "start", True)

    def box(self, key, x, y, w, h, kind, *lines):
        self.boxes[key] = (x, y, w, h)
        self.back.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="5" fill="{COL[kind]}" stroke="#374151"/>')
        top = y + h / 2 - 8 * (len(lines) - 1) + 4
        for i, s in enumerate(lines):
            self.text(x + w / 2, top + 16 * i, s, 13 if i == 0 else 11, "middle", i == 0)

    def arrow(self, a, sa, b, sb, label="", both=False, fa=0.5, fb=0.5, dx=0, dy=0, via=()):
        """from side sa (l, r, t, b) of a, at fraction fa along it, to side sb of b; via: corners between"""
        def at(k, s, f):
            x, y, w, h = self.boxes[k]
            return {"l": (x, y + h * f), "r": (x + w, y + h * f), "t": (x + w * f, y), "b": (x + w * f, y + h)}[s]
        p = [at(a, sa, fa), *via, at(b, sb, fb)]
        m = ' marker-end="url(#a)"' + (' marker-start="url(#a)"' if both else "")
        self.lines.append(f'<polyline points="{" ".join(f"{x:.0f},{y:.0f}" for x, y in p)}" fill="none" stroke="#374151" stroke-width="1.3"{m}/>')
        if label:
            (x0, y0), (x1, y1) = p[len(p) // 2 - 1], p[len(p) // 2]
            self.text((x0 + x1) / 2 + dx, (y0 + y1) / 2 - 4 + dy, label, 10)

    def save(self, name):
        head = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.w}" height="{self.h}" viewBox="0 0 {self.w} {self.h}" font-family="Helvetica, Arial, sans-serif" fill="#111827">\n'
                f'<defs><marker id="a" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" fill="#374151"/></marker></defs>\n'
                f'<rect width="{self.w}" height="{self.h}" fill="#ffffff"/>\n')
        open(os.path.join(HERE, name), "w").write(head + "\n".join(self.back + self.lines + self.front) + "\n</svg>\n")
        print(name)


def chip():
    s = Svg(1000, 600, "Tang Nano 20K: band_host_system (63 MHz)")
    s.frame(150, 45, 690, 535, "GW2AR-18 (FPGA)")
    s.box("uart", 15, 90, 110, 44, "off", "USB serial")
    s.box("flash", 15, 180, 110, 44, "off", "SPI flash")
    s.box("spi", 15, 270, 110, 44, "off", "SPI host", "(optional)")
    s.box("cpu", 190, 80, 190, 70, "cpu", "rv_pipe", "RISC-V rv32i_zmmul", "caches 4 KB + 4 KB")
    s.box("host", 190, 200, 190, 70, "io", "spi_host", "registers, host port", "buffer 8 words")
    s.box("gpu", 510, 80, 290, 190, "gpu", "gpu", "4 warps x 4 threads", "raster unit (64x64 tiles)")
    s.box("dmem", 510, 330, 290, 70, "mem", "dmem_sd", "data cache 8 KB, shared memory,", "vertex memory, DMA")
    s.box("arb", 250, 440, 440, 40, "mem", "sd_arb: 7 clients")
    s.box("sdc", 390, 515, 160, 40, "mem", "sdram_ctrl")
    s.box("sdram", 870, 515, 115, 40, "off", "SDRAM 8 MB")
    s.box("scan", 190, 330, 190, 50, "io", "fb_scan", "line buffers")
    s.box("vid", 870, 330, 115, 50, "off", "HDMI", "640x480 60 Hz")
    s.arrow("uart", "r", "cpu", "l", "", True)
    s.arrow("flash", "r", "host", "l", "", True, fb=0.2)
    s.arrow("spi", "r", "host", "l", "", True, fb=0.8)
    s.arrow("cpu", "b", "host", "t", "I/O stores: A[7:0], D[31:0]", dx=78)
    s.arrow("host", "r", "gpu", "l", "reg[4:0], start", fa=0.4, fb=0.75, dy=-2)
    s.arrow("gpu", "b", "dmem", "t", "4 channels: addr 23b, data 16b+16b", True, fa=0.7, fb=0.7)
    s.arrow("dmem", "t", "gpu", "b", "vertex memory", True, fa=0.15, fb=0.15, dy=-14)
    s.arrow("cpu", "r", "arb", "t", "lines", True, fa=0.5, fb=0.4, via=((450, 115),), dx=16)
    s.arrow("gpu", "l", "arb", "t", "", True, fa=0.95, fb=0.5, via=((470, 261),))
    s.text(478, 420, "textures, records,", 10, "start"); s.text(478, 432, "frame, instructions", 10, "start")
    s.arrow("host", "b", "arb", "t", "", True, fa=0.9, fb=0.34, via=((361, 292), (400, 292)))
    s.arrow("dmem", "b", "arb", "t", "", True, fb=0.9, via=((655, 420), (646, 420)))
    s.arrow("arb", "l", "scan", "b", "", False, fb=0.21, via=((230, 460),))
    s.arrow("arb", "b", "sdc", "t", "addr[20:0], nb, 32b", True, fa=0.5, dx=60, dy=4)
    s.arrow("sdc", "r", "sdram", "l", "32 bits", True)
    s.arrow("scan", "t", "vid", "l", "", False, via=((285, 310), (850, 310), (850, 355)))
    s.text(345, 305, "RGB565 (video_dvi)", 10)
    s.save("chip.svg")


def core():
    s = Svg(1000, 640, "GPU core (core_pipe_wide): one instruction of one warp a cycle")
    s.box("disp", 30, 50, 170, 44, "io", "dispatch", "blocks of 4 threads")
    s.box("icache", 260, 50, 200, 44, "mem", "instruction cache", "512 x 64 bit")
    s.box("sdram", 520, 50, 150, 44, "off", "SDRAM")
    s.box("ibuf", 260, 130, 200, 44, "gpu", "instruction buffers", "2 a warp, predecoded")
    s.box("issue", 260, 210, 200, 44, "gpu", "ISSUE", "scoreboard: wait fields")
    s.box("rf", 260, 290, 200, 50, "mem", "READ: register files", "R0..R28, F0..F31, 4 lanes")
    s.box("exec", 260, 385, 200, 44, "gpu", "EXEC", "lane masks (am)")
    s.box("alu", 30, 480, 170, 56, "gpu", "integer x4", "add, logic, compare,", "multiply / shift")
    s.box("fpu", 220, 480, 170, 56, "gpu", "fp_exec", "4 FP lanes,", "1 reciprocal")
    s.box("lsu", 410, 480, 170, 56, "gpu", "LSU x4", "shared by the warps")
    s.box("br", 30, 385, 170, 44, "gpu", "branch / join", "stack of 16 levels")
    s.box("wb", 30, 290, 170, 50, "gpu", "WB", "integer results")
    s.box("dmem", 410, 580, 170, 40, "mem", "dmem_sd")
    s.frame(660, 130, 320, 420, "raster unit")
    s.box("launch", 690, 165, 260, 50, "gpu", "scanner, launcher", "2x2 quads, preload")
    s.box("cmem", 690, 260, 260, 44, "mem", "constants C[0..31]")
    s.box("tex", 690, 385, 260, 44, "mem", "tex_cache", "4x4 texel lines")
    s.box("rop", 690, 480, 260, 50, "gpu", "ROP: depth test", "colour / Z tile buffers")
    s.arrow("disp", "b", "issue", "l", "start, block id, threads", via=((115, 232),), dx=20, dy=-4)
    s.arrow("sdram", "l", "icache", "r")
    s.arrow("icache", "b", "ibuf", "t")
    s.arrow("ibuf", "b", "issue", "t")
    s.arrow("issue", "b", "rf", "t")
    s.arrow("rf", "b", "exec", "t", "rs, rt", dx=20)
    s.arrow("exec", "l", "br", "r")
    s.arrow("exec", "b", "alu", "t", "", fa=0.2)
    s.arrow("exec", "b", "fpu", "t", "", fa=0.4)
    s.arrow("exec", "b", "lsu", "t", "", fa=0.8)
    s.arrow("alu", "l", "wb", "l", "", via=((14, 508), (14, 315)))
    s.arrow("wb", "r", "rf", "l", "write")
    s.arrow("fpu", "b", "rf", "r", "", via=((305, 560), (630, 560), (630, 330)), fb=0.8)
    s.text(350, 574, "results", 10)
    s.arrow("lsu", "b", "dmem", "t", "addr 23b, 32b", True, dx=50, dy=4)
    s.arrow("launch", "l", "rf", "r", "", fb=0.2, via=((600, 190), (600, 300)))
    s.text(575, 165, "preload: R1, R2, F0, F1;", 10); s.text(575, 178, "warp start", 10)
    s.arrow("exec", "r", "tex", "l", "TEX: u, v", fb=0.5, dy=-2)
    s.arrow("exec", "r", "cmem", "l", "", fa=0.2, via=((540, 394), (540, 282)))
    s.text(570, 276, "c_raddr", 10)
    s.arrow("exec", "r", "rop", "l", "", fa=0.85, via=((650, 422), (650, 505)))
    s.text(555, 438, "EMIT: 4 colours, 4 depths", 10)
    s.save("core.svg")


def cubes():
    sys.path.insert(0, os.path.join(ROOT, "syn", "host", "mcu", "cubes"))
    import cubes as C
    import PIL        # (cubes.py writes no picture without it)
    with tempfile.TemporaryDirectory() as d:
        open(f"{d}/cubes_ps.h", "w").write(C.gpuasm.header(f"{C.HERE}/cubes_ps.s", "cubes_ps"))
        C.model(d, 95)                                      # the frame that cubes.py board compared with the board's
        shutil.copy(f"{d}/model.png", os.path.join(HERE, "cubes.png"))
    print("cubes.png")


def demos():
    """the frames of the demos, by their models (a process each: demo.py's modules set variables)"""
    tool = os.path.join(ROOT, "syn", "host", "mcu", "demos", "demo.py")
    for name, header, src, frame in (("knot", "knot_ps.h", "knot_ps", 40), ("terrain", "knot_ps.h", "knot_ps", 129), ("waves", "knot_ps.h", "knot_ps", 40), ("julia", "julia_h.h", "julia", 40), ("mandel", "mandel_h.h", "mandel", 270), ("ridge", "knot_ps.h", "knot_ps", 40)):
        with tempfile.TemporaryDirectory() as d:
            sys.path.insert(0, os.path.dirname(tool))
            import demo
            demo.headers(name, d)
            subprocess.run([sys.executable, tool, "model", name, d, str(frame)], env=ENV, check=True, capture_output=True)
            shutil.copy(f"{d}/model.png", os.path.join(HERE, f"demo_{name}.png"))
        print(f"demo_{name}.png")
    # model.cpp's: the mesh is made by mesh.py first (Spot from demos/assets; "knot": made by mesh.py itself)
    for name, mesh_of, frame in (("spot", os.path.join(os.path.dirname(tool), "assets", "spot", "spot_quadrangulated.obj"), 30), ("uvknot", "knot", 30)):
        with tempfile.TemporaryDirectory() as d:
            sys.path.insert(0, os.path.dirname(tool))
            import demo, mesh
            mesh.build(mesh_of, d); demo.headers("model", d)
            subprocess.run([sys.executable, tool, "model", "model", d, str(frame)], env=ENV, check=True, capture_output=True)
            shutil.copy(f"{d}/model.png", os.path.join(HERE, f"demo_{name}.png"))
        print(f"demo_{name}.png")


def raster():
    venv = os.path.join(ROOT, ".venv")
    for shader in ("tex", "fog"):
        with tempfile.TemporaryDirectory() as d:
            env = dict(ENV, SCENE="scene", SHADER=shader, OUT=d)
            if os.path.isdir(venv):
                env.update(PATH=ENV["PATH"] + os.pathsep + os.path.join(venv, "bin"), YOWASP_CACHE_DIR=os.path.join(venv, "yowasp-cache"))
            subprocess.run([sys.executable, os.path.join(ROOT, "sim", "raster", "run_raster.py")], env=env, check=True)     # (fails unless every pixel is the model's)
            shutil.copy(f"{d}/gpu.png", os.path.join(HERE, f"raster_{shader}.png"))
        print(f"raster_{shader}.png")


if __name__ == "__main__":
    for n in sys.argv[1:] or ["diagrams", "cubes", "demos", "raster"]:
        {"diagrams": lambda: (chip(), core()), "cubes": cubes, "demos": demos, "raster": raster}[n]()
