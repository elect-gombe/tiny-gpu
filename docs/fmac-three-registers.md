# FM3: multiply and add with a third register (138K)

`FM3` = 1 in `top_ddr.sv` (0 as it comes). Needs `RF2X` = 2, the double-clocked register file. 0xF800061C bit 30 says that it is there.

FMUL and FMULI (ins[31:28] = 0xC, ins[11] = 0) with ins[46] set:

    rd = +- rs * rt +- F[ins[45:41]]

| bits | what |
|---|---|
| 46 | there is a third register |
| 45:41 | its number, always an F register |
| 40 | to be set (F) |
| 39 | the product is negated |
| 38 | the third register is negated |

- One is issued every clock, as with FMUL. The latency is FMUL's.
- The result is rounded as FMUL followed by FADD or FSUB would round it: the product is not kept in full.
- The third register has to be ready as rs and rt: results of the FP unit, loads and TEX by the wait field of the instruction. For an instruction of the same warp just before it that writes an F register in the integer path the core waits by itself.

How it is made: the register files have no free read port. The third register is read through port A, the write port, in the cycle after the issue. The issue takes that slot in the same table that holds the write slots of the other instructions, so nothing is written there then; the preload of the rasterizer stays away from it too. The value waits in one register of 32 bits a lane and goes into the adder's input where the constant of FMA goes.

Checked in simulation: 8 random programs, about 13,000 of these instructions executed in each, against FMUL and FADD / FSUB: no difference.
