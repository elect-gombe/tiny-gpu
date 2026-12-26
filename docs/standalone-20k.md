# The 20K without a host: a small RISC-V gives the commands

`syn/host/mcu/`, parameter `MCU = 1` (default 0: nothing changes). Question: can a CPU of about 1000 LUTs on the chip send what the SPI host sends? For the commands of a frame, yes. Not on a board yet, and the data still comes from outside (below).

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

## What the host still does

| | size | on the board alone |
|---|---|---|
| vertices, indices, textures, shaders, launch lists | some hundred KB, once | from the board's SPI flash at the start: a reader is missing |
| the bones | 125 matrices of 12 words: 6 KB a frame | computed before and kept in the flash (10 s at 30 frames a second: 1.8 MB), copied each frame. Blending them is the GPU's work already |
| the shadow map | once a frame | has to be drawn by the GPU, or left out |

The core has no multiplier and no floating point: computing the motion (interpolation, IK) on it is not realistic.
