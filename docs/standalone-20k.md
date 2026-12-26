# The 20K without a host: a small RISC-V gives the commands

`syn/host/mcu/`, parameter `MCU = 1` (default 0: nothing changes). Question: can a CPU of about 1000 LUTs on the chip send what the SPI host sends? For the commands of a frame, yes. It also loads them from the board's flash (below). Not on a board yet.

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

## What a board alone still lacks

| | size | on the board alone |
|---|---|---|
| vertices, indices, textures, shaders, launch lists | some hundred KB, once | from the flash, as above |
| the bones | 125 matrices of 12 words: 6 KB a frame | computed before and kept in the flash (10 s at 30 frames a second: 1.8 MB), copied each frame. Blending them is the GPU's work already |
| the shadow map | once a frame | has to be drawn by the GPU, or left out |

The core has no multiplier and no floating point: computing the motion (interpolation, IK) on it is not realistic.
