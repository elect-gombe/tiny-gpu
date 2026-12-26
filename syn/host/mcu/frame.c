/* One frame of run_spvf.py from the CPU on the chip: frame.h is its cmds.txt (frame_h.py) */
#include "gpu.h"
#include "frame.h"
int main(void) {
    run_list(LIST); program(PROG);
    for (const u32 *p = regs; p < regs + sizeof regs / 4; p++) reg(*p >> 24, *p & 0xFFFFFF);
    wait_idle(); reg(1, 4); wait_idle(); reg(1, COUNT); reg(1, 8); wait_idle();
    IO[192] = 1;                                                    /* (the simulation: finished) */
    return 0;
}
