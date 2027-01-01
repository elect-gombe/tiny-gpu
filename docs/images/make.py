#!/usr/bin/env python3
"""The pictures of docs/images that describe this fork, made again from the sources (docs/images/README.md). From the repository's root:
  python3 docs/images/make.py [diagrams] [cubes] [demos] [raster]      (without a name: all)
diagrams: chip.svg, core.svg (Tang Nano 20K), chip138.svg, core138.svg (Tang Console 138K): nothing but Python. cubes: cubes.png: numpy, Pillow, cc. demos: demo_*.png (syn/host/mcu/demos): the same, and ESP-IDF's RISC-V GCC is not needed. raster: raster_tex.png, raster_fog.png: Pillow, Verilator, yowasp-yosys (.venv)"""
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
    s.box("cpu", 190, 80, 190, 70, "cpu", "rv_pipe", "RISC-V rv32i_zmmul", "cache 2 KB")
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


def chip138():
    s = Svg(1190, 790, "Tang Console 138K: top_ddr (GPU 75 MHz, CPU 750 MHz, DDR3-800)")
    s.frame(155, 42, 870, 725, "GW5AST-138 (FPGA)")
    s.box("uart", 15, 72, 115, 40, "off", "USB serial")
    s.box("flash", 15, 185, 115, 40, "off", "SPI flash")
    s.box("usbs", 15, 267, 115, 40, "off", "USB socket")
    s.box("card", 15, 335, 115, 40, "off", "SD card")
    s.box("cpu", 195, 70, 200, 70, "cpu", "AE350 (hard RISC-V)", "Andes A25, rv32", "runs Linux")
    s.box("apb", 195, 180, 200, 50, "io", "ae350_cpu, ae350_apb", "registers, boot ROM, interrupts")
    s.box("usb", 195, 265, 200, 44, "io", "usb_lite", "host, 12 / 1.5 Mbit/s, 2 KB")
    s.box("sd", 195, 333, 200, 44, "io", "sd_host (1 or 4 lines)", "sd_port (SPI)")
    s.box("dma", 195, 405, 200, 50, "mem", "tg_dma", "copy, fill, merge, card data")
    s.box("cmem", 195, 490, 200, 60, "mem", "ae350_ddr", "8 lines, read ahead,", "second-level cache 128 KB")
    s.box("host", 460, 175, 180, 60, "io", "spi_host_x", "GPU registers, launch list,", "window of 8 words")
    s.box("gpu", 720, 70, 275, 170, "gpu", "gpu", "1 core: 8 warps x 16 threads", "raster unit: 64 x 64 tiles,", "textures, depth, blending")
    s.box("dmem", 720, 310, 275, 86, "mem", "dmem_mb", "data cache 32 KB", "shared memory 32 KB, vertex memory 16 KB", "list / record DMA")
    s.box("vid", 455, 420, 166, 50, "io", "video_dvi", "aa_scan: smooth edges")
    s.box("scan", 455, 505, 166, 44, "io", "fb_scan", "line buffer, RGB565")
    s.box("ports", 195, 620, 800, 44, "mem", "ddr_ports: 16 ports, 128 bits a cycle each way", "GPU clock <-> 100 MHz")
    s.box("ctl", 445, 706, 300, 44, "mem", "DDR3 controller (Gowin IP)", "256 bits at 100 MHz")
    s.box("ddr", 1060, 706, 115, 44, "off", "DDR3 1 GB", "32 bits, 400 MHz")
    s.box("hdmi", 1060, 423, 115, 44, "off", "HDMI", "640x480 60 Hz")
    s.arrow("uart", "r", "cpu", "l", "", True, fb=0.314)
    s.arrow("flash", "r", "apb", "l", "", True)
    s.arrow("usbs", "r", "usb", "l", "", True)
    s.arrow("card", "r", "sd", "l", "", True)
    s.arrow("cpu", "b", "apb", "t", "APB (0xF8000000)", dx=54, dy=2)
    s.arrow("cpu", "l", "cmem", "l", "", True, fa=0.8, via=((174, 126), (174, 520)))
    s.text(182, 480, "AHB 64 bits (0x00000000, 1 GB)", 10, "start")
    s.arrow("apb", "r", "host", "l", "")
    s.arrow("apb", "r", "usb", "r", "", via=((418, 205), (418, 287)))
    s.arrow("apb", "r", "sd", "r", "", via=((418, 205), (418, 355)))
    s.arrow("apb", "r", "dma", "r", "", fb=0.3, via=((418, 205), (418, 420)))
    s.arrow("sd", "b", "dma", "t", "", True)
    s.arrow("dma", "r", "ports", "t", "", True, fa=0.75, fb=0.2925, via=((429, 442),))
    s.text(434, 606, "15", 10, "start")
    s.arrow("cmem", "b", "ports", "t", "", True, fb=0.125)
    s.text(300, 606, "port 14", 10, "start")
    s.arrow("host", "r", "gpu", "l", "start, registers", fb=0.794)
    s.arrow("host", "b", "ports", "t", "", True, fa=0.95, fb=0.545)
    s.text(655, 606, "6, 8", 10, "start")
    s.arrow("gpu", "b", "dmem", "t", "16 lanes: address, 32 bits", True, dx=72, dy=4)
    s.arrow("dmem", "b", "ports", "t", "", True, fa=0.4, fb=0.79375)
    s.text(836, 606, "7, 9, 10", 10, "start")
    s.arrow("gpu", "r", "ports", "r", "", True, via=((1010, 155), (1010, 642)))
    s.text(1004, 500, "textures 1, records 3,", 10, "end"); s.text(1004, 513, "picture 4, 11, y table 5,", 10, "end"); s.text(1004, 526, "instructions 8", 10, "end")
    s.arrow("ports", "t", "scan", "b", "", fa=0.42875)
    s.text(542, 606, "0", 10, "start")
    s.arrow("scan", "t", "vid", "b", "")
    s.arrow("vid", "r", "hdmi", "l", "DVI, 25.25 MHz pixels", dx=-130)
    s.arrow("ports", "b", "ctl", "t", "", True)
    s.arrow("ctl", "r", "ddr", "l", "", True)
    s.save("chip138.svg")


def core138():
    s = Svg(1190, 850, "138K: GPU core (core_pipe_wide), raster unit (raster_x), data memory (dmem_mb)")
    s.box("disp", 30, 50, 170, 44, "io", "dispatch", "blocks of 16 threads")
    s.box("icache", 260, 50, 210, 44, "mem", "instruction cache", "1024 x 64 bit")
    s.box("imem", 530, 50, 120, 44, "off", "ddr_ports 8")
    s.box("ibuf", 260, 130, 210, 44, "gpu", "instruction buffers", "a pair for each of 8 warps")
    s.box("issue", 260, 210, 210, 44, "gpu", "ISSUE: one warp a cycle", "scoreboard: wait fields")
    s.box("rf", 260, 290, 210, 50, "mem", "READ: register files", "R0..R31, F0..F31, 16 lanes")
    s.box("exec", 260, 385, 210, 44, "gpu", "EXEC", "lane masks")
    s.box("wb", 30, 290, 170, 50, "gpu", "WB", "integer results")
    s.box("br", 30, 385, 170, 44, "gpu", "branch / join / vote", "a stack for each warp")
    s.box("alu", 30, 490, 145, 72, "gpu", "integer x16", "32 bits: add, logic,", "compare, multiply,", "shift")
    s.box("fpu", 190, 490, 145, 72, "gpu", "fp_exec", "16 FP lanes (FMA),", "4 reciprocal units")
    s.box("px", 350, 490, 145, 72, "gpu", "pixel unit x16", "pack, unpack, LERP8,", "RGB565 times / plus")
    s.box("lsu", 510, 490, 130, 72, "gpu", "LSU x16", "shared by", "the warps")
    s.frame(30, 625, 640, 150, "dmem_mb")
    s.box("dc", 50, 660, 180, 90, "mem", "data cache 32 KB", "256 lines of 128 bytes,", "goes on during 4 misses;", "option: 4 banks")
    s.box("sm", 250, 660, 190, 90, "mem", "shared memory 32 KB", "512 slots of 64 bytes, 8 banks;", "filled and emptied", "by the list / record DMA")
    s.box("vm", 460, 660, 190, 90, "mem", "vertex memory 16 KB", "1024 vertices of 16 bytes,", "8 banks; y table")
    s.frame(715, 42, 455, 733, "raster_x")
    s.box("bctl", 745, 80, 395, 56, "io", "band_ctl", "tile lists, triangle records, y table, groups of passes,", "writes finished tiles to the DDR3")
    s.box("tset", 745, 175, 180, 50, "gpu", "tri_setup", "edge functions")
    s.box("walk", 745, 262, 180, 62, "gpu", "walker", "looks at 4 quads a cycle,", "early depth test")
    s.box("launch", 745, 362, 180, 50, "gpu", "launcher", "4 quads fill a warp")
    s.box("cmem", 960, 175, 180, 56, "mem", "constants C[ ]", "32 triangles x 16 words")
    s.box("tex", 745, 470, 395, 62, "mem", "texture unit: tex_cache_w, 8 KB", "64 tiles of 8 x 8 texels, up to 1024 x 1024,", "nearest or bilinear (TEX.L, TEX.LF)")
    s.box("rop", 745, 580, 395, 50, "gpu", "ROP: a quad a cycle", "depth test, blending (4 pixels)")
    s.box("buf", 745, 680, 395, 62, "mem", "tile buffers, 64 x 64 pixels, 4 banks", "colour: two (one is drawn, one goes out),", "depth: one")
    s.box("ports", 30, 798, 1140, 34, "mem", "ddr_ports")
    s.arrow("disp", "b", "issue", "l", "start, threads", via=((115, 232),), dx=46, dy=-4)
    s.arrow("imem", "l", "icache", "r")
    s.arrow("icache", "b", "ibuf", "t")
    s.arrow("ibuf", "b", "issue", "t")
    s.arrow("issue", "b", "rf", "t")
    s.arrow("rf", "b", "exec", "t")
    s.arrow("exec", "l", "br", "r")
    s.arrow("exec", "b", "alu", "t", "", fa=0.1)
    s.arrow("exec", "b", "fpu", "t", "", fa=0.3)
    s.arrow("exec", "b", "px", "t", "", fa=0.7)
    s.arrow("exec", "b", "lsu", "t", "", fa=0.9)
    s.arrow("alu", "l", "wb", "l", "", via=((14, 526), (14, 315)))
    s.arrow("wb", "r", "rf", "l", "write")
    s.arrow("fpu", "b", "rf", "r", "", via=((262, 584), (660, 584), (660, 325)), fb=0.7)
    s.arrow("px", "b", "rf", "r", "", via=((422, 584), (660, 584), (660, 325)), fb=0.7)
    s.text(655, 598, "results", 10, "end")
    s.arrow("lsu", "b", "dc", "t", "", True, fa=0.25, via=((542, 608), (140, 608)))
    s.arrow("lsu", "b", "sm", "t", "", True, fa=0.25, via=((542, 608), (345, 608)))
    s.arrow("lsu", "b", "vm", "t", "", True, fa=0.5, fb=0.605)
    s.arrow("dc", "b", "ports", "t", "", True, fb=0.0965); s.text(146, 790, "7", 10, "start")
    s.arrow("sm", "b", "ports", "t", "", True, fb=0.2763); s.text(351, 790, "9 in, 10 out", 10, "start")
    s.arrow("bctl", "b", "tset", "t", "", fa=0.228)
    s.arrow("bctl", "b", "cmem", "t", "", fa=0.772)
    s.arrow("tset", "b", "walk", "t")
    s.arrow("walk", "b", "launch", "t", "covered quads", dx=40, dy=4)
    s.arrow("launch", "l", "rf", "r", "", fb=0.3, via=((690, 387), (690, 305)))
    s.text(478, 300, "start values; then the warp starts", 10, "start")
    s.arrow("cmem", "b", "rf", "r", "", fb=0.5, via=((1050, 346), (600, 346), (600, 315)))
    s.text(1044, 340, "constants", 10, "end")
    s.arrow("exec", "r", "tex", "l", "", True, fa=0.3, fb=0.3, via=((700, 398), (700, 489)))
    s.text(480, 393, "TEX: u, v; texels back", 10, "start")
    s.arrow("exec", "r", "rop", "l", "", fa=0.75, via=((676, 418), (676, 605)))
    s.text(480, 413, "EMIT: colour, depth", 10, "start")
    s.arrow("rop", "b", "buf", "t", "", True)
    s.arrow("buf", "r", "bctl", "r", "", via=((1158, 711), (1158, 108)))
    s.arrow("bctl", "l", "ports", "t", "", True, fa=0.35, via=((728, 100),), fb=0.6123)
    s.text(740, 790, "3, 4, 5, 11", 10, "start")
    s.arrow("ports", "t", "tex", "r", "", fa=0.9807, via=((1148, 501),))
    s.text(1142, 790, "1", 10, "end")
    s.save("core138.svg")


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
        {"diagrams": lambda: (chip(), core(), chip138(), core138()), "cubes": cubes, "demos": demos, "raster": raster}[n]()
