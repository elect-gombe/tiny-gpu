# LD2 and ST2: two words with one memory instruction (138K)

For the data cache with one bank (`NB` > 0, `BK` = 1, `CRW` = 2). Four parameters of `top_ddr.sv`, all 0 as they come (the circuit is then the same as without them):

| parameter | what the core gets | 0xF800061C |
|---|---|---|
| `P2L` | LD2 rd, [rs + #k]: LD with ins[17] set; rd and rd + 1 | bit 21 |
| `P2S` | ST2 [rs + #k], rt: ST with ins[27] set; rt and rt + 1 | bit 22 |
| `P4` (with `P2L`, `P2S`) | LD4 rd, [rs + #k]: LD with ins[17:16] = 3, rd .. rd + 3; ST4 [rs + #k], rt: ST with ins[27:26] = 3, rt .. rt + 3 | bit 25 |
| `FALL` | F registers keep all 32 bits (LD, LDC.F, MOV.F, the preload); MIN16 and MAX16 may have one as rt (ins[5]) | bit 23 |

Rules:

- rd and rt are even. Integer and F registers are both allowed.
- The address is one of the data cache (SDRAM) and a multiple of 8 bytes (4 half words). At 8 n + 4 the first register belongs to the word at the address and the second one to the other word of the same 8 bytes, at 8 n, not to the next word. Nothing crosses 8 bytes.
- In the shared and the vertex memory the first register is as with LD and ST. LD2's second register then holds anything, ST2 leaves the second word as it was.
- LD2 writes its two registers one after the other. A program waits for it as for a load; the wait covers both registers. ST2 reads rt + 1 a cycle after rt, and no instruction issues in between.
- `FALL`: the FP unit still takes the lowest 6 bits of an F register for 0. All other instructions see them: a comparison or FSAT of a loaded F register may give other low bits than without `FALL`.

LD4 and ST4:

- rd and rt are multiples of 4, integer or F. The address, with the region's base, is one of the data cache and a multiple of 16 bytes; the registers are the four words in order. Anything else: `SB_ERROR` in simulation, no defined result on the board.
- ST4 can leave words as they are, by ins[25] and ins[4]: 0: all four are stored, 1: not word 3, 2: not word 2, 3: not words 0 and 3.
- LD4 writes its registers in four cycles, the wait covers all. ST4 reads them in four; no instruction issues in the three after it.
- ins[25] and ins[26] would be the sixth bits of registers in a core with 64 of them.
- Not for the cache with two or four banks as it stands here.

In simulation (`SB_SIM`) the core prints `PAIR NOTE` for a pair in the shared or the vertex memory and for one at 8 n + 4, with the instruction's number, and the count at the end. The 8 n + 4 is of the program's address, before the region's base.

How it is made: a row of the data cache's four block RAMs is read together, so the second word is there already. It goes to the lanes through one register (`dm_q2`), the choice of it is made once. For a store the cache says which lane is next (`dm_sl`), the core gives that lane's second word (`dm_w2`), and the block RAM beside the first one is written in the same cycle.

`P4`: all four words of the row go to the lanes (`dm_q2`, 96 bits) and come from them (`dm_w2`), so an op of four words takes the cache as long as one of one word. A lane keeps the three words behind the first and moves them down one by one; an ST4 waits in the unit until its last register has come. Random test: sim/x138exp/four-words/quad_random.py on the branch 138k-sim-experiments.

## The forms of `P4`

| `P4` | LD4 | ST4 | words that wait for the store |
|---|---|---|---|
| 1 | the three words behind the first move down one by one | four words in one access | three groups of 16 block RAMs |
| 3 | the same words, chosen by a 4:1 multiplexer: fewer LUTs than 1 | as 1 | as 1 |
| 4 | none | one instruction that the unit sends as two ST2s | LUT-RAM |
| 7 | as 3 | as 4 | LUT-RAM |

Synthesis of the whole circuit (16 lanes) against `P4` = 4: 3 takes 573 LUTs and 48 block RAMs more and 127 LUT-RAMs fewer, 1 takes 810 LUTs more.

`P4H` = 1 with `P4` = 1 or 3: no block RAM for the words that wait. They stay in the two LUT-RAMs that every lane has (words 1 and 3, words 2 and 4; twice as many rows), which are read twice a cycle on the double clock. A register beside each lane takes them and is 0 for the lanes that are not served, so the way to the cache is an OR. Same cycles as with block RAM. Whole circuit with `P4` = 3 and `FM3`: 72,518 LUTs and 260 block RAMs (with block RAM 71,953 and 308).

This form works (the synthesized netlist passes the tests), but it is too dense to route as well: the core has 11 % more nets than with `P4` = 4, and about three times as many crowded tiles. `P4` = 7 (an LD4 in one access, an ST4 as two halves) has about half of that growth and half of the gain. `FM3` alone adds 189 LUTs and 122 nets.

Forms that bring four words of all lanes to one place, in LUT-RAM or in block RAM, were too dense to route.
