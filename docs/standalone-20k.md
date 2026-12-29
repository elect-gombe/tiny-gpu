# The 20K without a host: a small RISC-V gives the commands

> **2026-12-27 の状態**: 基板はフラッシュから単体で起動し、`rv_pipe` で 640x480 の踊りを 30.00 fps で描きます。今の構成は [architecture.md](architecture.md) にあります。`rv_min` の節は、前の CPU の記録です。HDMI の画面はまだつないでいません。


`syn/host/mcu/`, parameter `MCU = 1` (default 0: nothing changes). Question: can a CPU of about 1000 LUTs on the chip send what the SPI host sends? For the commands of a frame, yes. It also loads them from the board's flash (below). What it did on the board: "What the board showed" and "A motion".

## The core, `rv_min.sv`

RV32I without byte and halfword loads and stores, CSRs and traps. One block RAM of 512 words is everything: words 0 to 31 are the registers, the rest the program, its data and its stack. One adder for sums, comparisons, addresses and jumps; shifts go one bit a cycle.

| | |
|---|---|
| Gowin synthesis (Education edition), the core | 472 LUTs, 64 ALUs, 143 registers, 1 BSRAM |
| the port into `spi_host.sv` | 70 LUTs |
| whole circuit, against the build without it (both Standard edition) | 11,587 -> 12,063 LUTs, 1873 -> 1938 ALUs, 45 -> 46 of 46 BSRAMs |
| placed and routed on the Mac | Logic 14,439 (70%; 67% without), CLS 80%, 74.9 MHz, no violation at 63 MHz |
| speed | 6.7 cycles an instruction in random programs: about 9 million a second at 63 MHz |
| `test.py` | 120 random programs, 36,798 instructions against a model: registers, memory and outside, 0 mismatches |

It takes the last block RAM.

## Commands

A store to 0x8000_0000 + 4 A goes where an SPI frame would: A = 0 to 31 a register of the raster unit, 32 to 39 CTRL 0 to 7, 64 to 71 the eight words of a burst into the SDRAM, 128 its address. A load gives the status byte. A store waits until the one before is taken (`gpu.h`). The CPU starts when CTRL 0 bit 2 is written; the SPI has to be quiet from then on.

`mk.sh` compiles C with the RISC-V GCC of ESP-IDF and refuses programs with instructions that the core does not have. `frame.c` is a whole frame: the launch list, the program, ten registers, clear, bin, draw. 77 words of 480.

Simulated: a sixteenth of the dance frame (`run_spvf.py`, `PART=3/16`), every command from the CPU. 0 mismatches in matrices, records, y table and pixels, the same picture as over SPI, 283,080 cycles instead of 293,088 (no SPI in between).
The same on Gowin's synthesised netlist (`NET=... NETVL=1`, `tb.MCU=300000`: so many cycles, since a netlist does not show the CPU's last store): 0 mismatches, the same picture.

```
python3 syn/host/mcu/frame_h.py DIR/cmds.txt > DIR/frame.h; syn/host/mcu/mk.sh syn/host/mcu/frame.c DIR/frame.hex -I DIR
PS=cel3d PART=3/16 MCU_INIT=$PWD/DIR/frame.hex XPX="-P tb.MCU=1 -P tb.SIMT=100000000" python3 syn/host/run_spvf.py
```

## From the flash (`MCU = 2`)

The CPU starts by itself in `boot.S`, 26 instructions in the last 32 words of its memory, the only thing in the bitstream. It looks at byte 0x100000 of the board's SPI flash (behind the bitstream of 907 KB): with the mark "RV20" there it loads the program that follows and jumps to it, without it it stops and the host's SPI works as ever. A new program needs a new flash image, not a new circuit.

Circuit: `sr` of `spi_host.sv` is also the flash's shift register (32 bits a store, clk / 2 = 31.5 MHz, command 03), a read of 8 SDRAM words into the host buffer, a serial line and two lamps, one register bit each. Pins: flash 59 to 62, USB serial 69 and 70, lamps 17 and 18.

`standalone.c` copies the flash's data into the SDRAM, draws the frame again and again and tests everything itself, so a screen is not needed: the sum of the flash's words, the SDRAM against the flash word by word, each picture's sum against that of the simulation. It tells on the USB serial line (115200 baud), and sends the picture when asked (`watch.py`).

| simulated, SDRAM full of rubbish at the start, nothing over SPI | |
|---|---|
| a sixteenth of the dance frame, 173 KB | loaded in 4.85M cycles (77 ms), the same picture |
| the whole dance frame, 506 KB | loaded in 15.75M cycles (0.25 s), drawn in 1.61M, 0 mismatches in the picture |
| the self-test, two frames | "fls 0", "ram 0", both pictures right |

```
M=syn/host/mcu; D=a folder of run_spvf.py (NOSIM=1 is enough) with cmds.txt, frame.hex; FB=the fb.hex of its simulation
python3 $M/frame_h.py $D/cmds.txt > $D/frame.h; $M/mk.sh $M/standalone.c $D/board.hex -I $D
python3 $M/image.py $D/board.hex.bin $D/frame.hex $FB $D/board          # board.bin goes to byte 0x100000 of the flash
python3 $M/watch.py /dev/cu.usbserial-... 20 $FB picture.png
```

## Over the serial line, for tests

`bootser.S` in place of `boot.S`: the same 32 words, but the program and the data come over the USB serial line (1.2 MB for the whole dance frame, 124 s) and nothing touches the flash. Another loader needs no synthesis: `patch_net.py NET.vg LOADER.hex OUT.vg`, then the same `.cst` through Gowin again (80 s).

```
$M/mk.sh $M/standalone.c $D/ser.hex -I $D -DSERIAL=46; python3 $M/image.py $D/ser.hex.bin $D/frame.hex $FB $D/ser; python3 $M/serial_image.py $D/ser.hex $D/board_ser
$M/prog.sh sram net.fs; SEND=$D/board_ser.bin python3 $M/watch.py PORT 6; python3 $M/fetch.py PORT $FB          # reports; one picture, pixel by pixel
```

With `-DMON` the program goes back to the loader when the data is in the SDRAM, and `probe.py` sends small programs that use it: they draw, then compare every 64 words of what the GPU wrote with the simulation's SDRAM (`tb.DUMP`) by their sums and fetch the blocks that differ. A question to the board then takes seconds, not two minutes. `ramtest.c` with `runser.py`: the SDRAM alone.

## What the board showed that no simulation had

| what was wrong | how it showed | now |
|---|---|---|
| SDRAM reads taken a cycle late, in the controller and in our model alike | every word read was the next one | `sdram_ctrl.sv`: the pipes one shorter; the model as the chip |
| the pads turned on together with the first word written | bits 16 to 31 of a burst's first word wrong | the pads drive from the ACTIVE on; the model reports a bus that nobody drives |
| the second port of a block RAM of 4096 x 4 bits (DPB) writes a bit wrong in some words of 10^4 while the first port writes, too | some 10 vertices a frame wrong by one bit of the upper half, their triangles in a wrong place | `tex_cache.sv`: even and odd addresses in two memories, a 32-bit word goes in through both memories' first port |
| the branch stack's block RAM (x36) written one half at a time: the chip changes bits of the other half, too (`syn/gw2a/bram_be`, issue 19) | a thread got lost, the launch never ended: the `toon` demo stopped in its 11th or 39th frame (2026-12-28) | `core_pipe_wide.sv`: both halves are always written |

The last one is not timing: the same rate at 45 MHz, 10 ns of setup and 2 ns of hold left at the pins by Gowin's report. It was found by computing for every wrong record which single bit of a vertex gives it (all of them bits 16 to 31), and proved by exchanging the two ports in the finished netlist, with nothing else moved: the errors went to bits 0 to 15. Why the block RAM does so is not known; Gowin's model does not show it. The other memories whose second port writes (the shared memory's DMA, the register files, 16 bits wide) have shown no error so far, a hand-written 16-bit store to an odd address of the vertex memory still uses a second port, but never while the first one of the same memory writes.

Two suspicions that were wrong: hold time at the register files' writes (0.04 ns; a register more, 0.27 ns now, changed nothing) and the two halves of a word in one row of the block RAM.

Words 35 and 51 of a record are used by nobody and hold what was in the shared memory before; they differ from the simulation's.

| with all three mended (2026-12-26, a Tang Nano 20K, whole dance frame, data over the serial line, the circuit in the volatile memory) | |
|---|---|
| circuit | 12,294 LUTs, 1937 ALUs, 46 BSRAMs; 70.8 MHz for 63, no violation |
| `probe.py`, 12 frames, two placements | matrices, records (but words 35 and 51) and pictures as simulated |
| `standalone.c`, a minute and a half | 2128 frames, 0 wrong (63,744 when it was left running); the GPU's part is 1.636M cycles, 26 ms; with the sum of every picture 19.7 frames a second |
| `fetch.py` | 0 pixels differ |

The flash is read right: its first MByte 65 times by the CPU, the same sum as of its dump each time, 2.7 MB/s. Not tried then: a screen on the HDMI socket, and starting from the flash (done later, "The board starts by itself").

`programmer_cli --run 32` (external flash, C binary) ignored `--spiaddr` and wrote to byte 0, over the board's own circuit: `prog.sh data` is switched off. `flashdump.sv` with `flashdump.py` reads the flash back.

## A motion

`load.c` brings everything into the SDRAM (from the flash, or `-DSERIAL`), looks at every burst again, then fetches the second program, `anim.c`, from the SDRAM into the CPU's memory: both together do not fit into 448 words. `anim.py` makes the data from consecutive poses. From one frame to the next only some 3000 words change (the bones' matrices, the shadow's map, the face's vertices, a few constants of the camera), so a frame's record is a list of bursts of 8 words with their addresses, 3855 words on average with the lists; the last frame's goes back to the first. The CPU copies them without looking at them: a read fills the host port's buffer, and the buffer's eighth word written with itself starts the write.

Two frames (`fb_scan.sv`, `band_host_system.sv`): the GPU draws at word 0 or 0x10000 in turn (`fb_base` was a register already), a store to word 134 chooses the one for the screen, taken in the blanking; bit 6 of the status is the one that is shown. A few LUTs and one register (the build has 12,205 LUTs, the one before had 12,294). The next frame starts when the last one is on the screen: it takes more than one field and less than two, so the motion runs at exactly 30 frames a second without a clock.

```
COUNT=121 syn/host/pose.sh POSES 25                                                                      # 4 s of the dance
for k in ..; do PS=cel3d POSE=POSES/s25_$k.txt NOSIM=1 OUT=$D/m$k python3 syn/host/run_spvf.py; done     # 18 s each, side by side
python3 $M/anim.py $D 121 $D/x; $M/mk.sh $M/anim.c $D/an.hex -I DIR_OF_frame.h; $M/mk.sh $M/load.c $D/lo.hex; $M/mk.sh $M/load.c $D/lo_ser.hex -DSERIAL
python3 $M/anim.py $D 121 $D/x $D/lo $D/an          # x.bin for the flash (2.4 MB), x.ser for the serial line (227 s)
$M/runanim.sh NET.fs PORT $D 121 $D/out 14          # or all of it over the serial line: data, programs, the circuit into the volatile memory, what the board tells
python3 $M/anim_ties.py $D FILE          # what anim_rounds.py printed: is a sum that differs only a tie?
python3 $M/anim_speed.py PORT 121 20; python3 $M/anim_rounds.py PORT 60; python3 $M/anim_fetch.py PORT $D 5 11          # all pictures summed up, round after round; single pictures, pixel by pixel
```

The simulation of three small frames (loader, change of programs, the frames on the screen in turn, scan-out running): 0 mismatches. `sim/video/run_scan.sh FB.hex`: the TMDS symbols of the scan-out decoded again, 640 x 480 at 60 Hz, all pixels right, the change of frames between two fields.

On the board (2026-12-26, 72.8 MHz build, data over the serial line, volatile memory only): 121 whole frames, 4 s of the dance, round after round at 30.0 frames a second, timed on the points it sends once a round (39.5 when it did not wait for the screen). Loading: 0 bursts wrong. 8 rounds with every picture summed up: 102 of the 121 pictures have the model's sum each time, the other 19 the same other sum each time. Those 19 were fetched and compared pixel by pixel: 28 pixels differ, all of them ties, 0 others. Not seen yet: the picture on a screen, and a start from the flash.

A sum that is not the model's need not be an error: where two triangles are equally deep the circuit may show the other one, and at a few pixels which one depends on the moment (frame 11 gave one of two sums in turn). `anim_fetch.py` tells such pixels from wrong ones.

**No violation is not enough, and one reason is very likely found (2026-12-29).** Circuits without a violation drew wrong pixels, or stopped, with some placements and not with others. The same placement and routing, run slower (`margin.py route`: only the PLL's numbers change), was right: 63 MHz wrong, 49.5 MHz right. So it is a delay the report does not show.

Gowin puts nets with many pins on the clock lines that the clocks leave free: a multiplier's enable, the select between sum and product (`fm.mm`), and so on. Such a net's way to the clock lines and through them seems to take longer than its report says (inferred from the faults, not measured). They went with the nets: with a lane's select there, single pixels of that lane were wrong; with that net kept off and the CPU's `h_v` and `p_63_9` in its place, whole frames were wrong and the program stopped; with no data net there at all, both failing placements were right, at the same places (63 MHz, 28 frames of `mandel` and 76 of `ridge` each; routed anew, so the other wires moved too). `local20.py` writes the constraints (`CLOCK_LOC .. LOCAL_CLOCK`) and `mac20.sh` adds them: only clocks and resets are on the clock network now.

`syn/host/mcu/demos/margin.py` tests a circuit on the board: demos that send check sums of every frame, compared with those of a good circuit, at 63 MHz and above. One board only.

A violation has to be read with its size: x.sdc keeps 1.2 ns in reserve, so a few end points below zero may be harmless or not. `report20.py` says `USABLE` or `DO NOT USE` (short of the clock itself). A placement 0.67 ns short in the path from the constants to the product (`cap_*` to `s3_val`) drew every frame of `mandel` wrong while `ridge` and `knot` were right; another placement of the same netlist was right in all three.

## 640 x 480

The circuit with tiles (`TILE=1`, `docs/spirv-20k.md`) draws a picture of any size, so `anim.c` is the same program for both; `frame.h` has the size. The frames are made with `RES=640 PS=celshadow` (`run_spvf.py`), the second one lies at word 0x1A0000. A frame's record is 4,477 words on average, 2.7 MB of flash for 121 frames.

Time is short at this size, so the parts of a frame overlap: what only the vertices and the setup read is copied while the frame before is drawn, and the vertices and the setup run while that one waits for the screen. A frame that takes longer than 1/30 s does no harm if its neighbours take less.
Bit 31 of the status word changes with every frame of the screen (one register); `anim.c` keeps every frame there for two of them, so the motion runs at an even 30 frames a second.

On the board (2026-12-27, data over the serial line, volatile memory only, the shorter shaders, 4,926 words a frame): **30.00 frames a second** timed over 7 rounds of 121 frames, 0 bursts wrong; 10 rounds with every picture summed up: the model's sums but for 13 frames, and those differ by one pixel each where two triangles are equally deep (`anim_ties.py`). The circuit: 12,170 LUTs, 2001 ALUs, 7681 registers, 46 block RAMs; without the wait for the screen's period it ran at 32.55 frames a second with the longer shaders.

**How much time a placement has to have to spare.** The same circuit, the same data, three placements, all with 0 violations by Gowin's report:

| | within `clk_gpu` | from the register files' block RAMs, half a period | pictures that no tie explains |
|---|---|---|---|
| `t3w/r_s3r1` | 1.84 ns | 1.83 ns | 24 of 484, single pixels in the wrong colour, others in every round |
| `t1w/r_s1` (without bit 31) | 2.50 ns | 2.84 ns | 0 of 1,089 |
| `t3w/r_s9r3` | 2.55 ns | 3.15 ns | 0 of 1,210 |

Which of the two paths was too slow is not known. Builds that were right before had 1.75 and 3.51, 2.13 and 2.27; the wrong one before 1.17 and 2.29. So take 2.1 ns within `clk_gpu` and 2.25 ns from the block RAMs as the least, more if it is to be had: six more seeds (`SEEDS=".." J=6 SECS=60 mac20.sh`) take about seven minutes. The router needs longer than half an hour for a rare placement: stop it and take another one.

`anim_ties.py` misses some wrong pixels at odd places (its header says why), so 0 means none found.

## What a board alone still lacks

| | size | on the board alone |
|---|---|---|
| vertices, indices, textures, shaders, launch lists | some hundred KB, once | from the flash, as above |
| the bones | 125 matrices of 12 words: 6 KB a frame | computed before, 15 KB a frame with the shadow's map and the face (see A motion): 8 MB of flash hold about 14 s at 30 frames a second |
| the shadow map | once a frame | computed before, too; drawn by the GPU it would leave the flash to the bones |

`rv_min` has no multiplier and no floating point: computing the motion (interpolation, IK) on it is not realistic. (`rv_pipe` below multiplies.)

## A pipelined CPU that runs from the SDRAM (RVP = 1)

`syn/host/mcu/rv_pipe.sv` takes the place of `rv_min.sv`: rv32i with the multiplications, four stages, code and data in the SDRAM behind one cache of 2 KB
(one block RAM, 64 lines of 32 bytes, direct mapped, write-back). A load or a store takes two cycles, a taken branch or a jump two too, everything else one.

| | rv_min | rv_pipe |
|---|---|---|
| program and data | 448 words | SDRAM |
| cycles an instruction | 6.7 | 2.1 (bones.c, 14 cycles to the SDRAM's first word), 3.5 (60 cycles: a busy SDRAM) |
| whole circuit, Gowin synthesis: Logic | 14,545 (71%) | 15,621 (75%) |
| block RAMs | 46 | 46 |
| alone, placed for 91 MHz | 76.1 MHz | 86.8 MHz |

- `test_pipe.py`: random programs whose data shares the cache's lines with the code, against a model; every line goes back to the SDRAM at the end, which is compared.
- `test_bones.py`: 125 bones: two keys mixed, the parents' chain, 3 x 4 matrices of floats: 181,000 cycles with a quiet SDRAM, 297,000 with a busy one (9% and 14% of 1/30 s at 63 MHz);
  the largest error against double precision: 0.00005 in the rotation. The first version, with its float conversion inlined twelve times, missed the cache 43 times a bone instead of 15: code and data share 2 KB.
- The tags are read a cycle early with the block RAM, one copy at a taken branch's target and one at the address it would be otherwise, so the branch's decision only chooses (71.5 -> 86.8 MHz alone, about 130 of Logic).
- A load from outside takes two cycles at least: the SDRAM's buffer gives a word a cycle behind its address. rv_min was too slow to notice, the first boot in the simulation was not.

The loader is the same 32 words (`boot_rvp.hex`), now in the last lines of the cache, marked as written: it goes into the SDRAM by itself when its place is wanted. It puts the program at byte 0x7F0000 and jumps there.
`RVP=1 mk.sh "A.c B.c" OUT.hex` makes such a program (`rvp.ld`): `load.c` and `anim.c` are one, 569 words, and nothing has to fit into 448 any more.

### The board starts by itself

`flash_image.py` puts the circuit and the data into one image, because the programmer writes a C binary to byte 0 whatever `--spiaddr` says; `prog.sh flash` erases, writes and compares it (3.9 MB, 96 s).

```
export RVP=1; python3 $M/anim.py $D 121 $O/frame; $M/mk.sh "$M/load.c $M/anim.c" $O/lo.hex -I$O; $M/mk.sh "$M/load.c $M/anim.c" $O/lo_ser.hex -I$O -DSERIAL
python3 $M/anim.py $D 121 $O/flash $O/lo; python3 $M/flash_image.py NET.bin $O/flash.bin $O/board.bin; $M/prog.sh flash $O/board.bin       # NET.bin: beside net.fs
```

On the board (2026-12-27, 2.43 ns to spare within clk_gpu): it starts from the flash without a host: "lod 0 0", 30.00 frames a second, 12 rounds of the 121 pictures summed up:
the same 13 pictures as with rv_min differ from the model, each by one pixel where two triangles are equally deep, 0 not explained. What was in the flash before is kept outside of the repository
(8 MB, its sums compared; only a circuit, nothing behind byte 0xDE000).

### Byte writes (issue 19, mended 2026-12-27)

`rv_pipe` wrote `sb` and `sh` with the block RAM's byte enables. On the GW2AR a partial write changes bits of the disabled bytes (`syn/gw2a/bram_be` shows it with the block RAM alone). Now it reads the word, puts the new bytes in and writes 32 bits (+8 LUTs).
On the board: `examples/stores.c` 0 wrong words in every round, the dance's pictures as before. The image in the flash has this circuit (written 2026-12-27; a start by switching the power off and on has not been tried).
