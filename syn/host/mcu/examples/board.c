/* The board's lamps, its second button and its SD card. The serial line says what the card holds, then the button's presses; the lamps count them and walk.
     sd 00000000 blocks ...: sd_init's result (0: fine); block 0's last word (....aa55 ....: a formatted card); a sum of the first 64 blocks, read twice
     s2 00000003: the button has been pressed three times
   Build: RVP=1 mk.sh board.c OUT.hex. Reads only */
#include "../gpu.h"
#define UN 180
#include "../uart.h"

static u32 block[128];
static u32 sum(u32 *bad) {
    u32 s = 0;
    for (u32 b = 0; b < 64; b++) {
        if (sd_read(b, block)) (*bad)++;
        for (int i = 0; i < 128; i++) s = (s << 1 | s >> 31) ^ block[i];
    }
    return s;
}

int main(void) {
    u32 count = 0, was = 0, step = 0, at = 0;
    for (;;) {
        int e = sd_init();
        P4("sd  "); hex(e);
        if (!e) {
            u32 bad = 0;
            e = sd_read(0, block);
            P4(" rd "); hex(e); P4(" w127"); hex(block[127]); P4(" sdsc"); hex(sd_blocks_are_bytes);
            u32 a = sum(&bad), b = sum(&bad);
            P4(" sum"); hex(a); hex(b); P4(" bad"); hex(bad);
        }
        nl();
        for (u32 t = 0; t < 3000; t++) {                        /* about three seconds, then the card again */
            u32 now = button();
            if (now && !was) { count++; P4("s2  "); hex(count); nl(); }
            was = now;
            if (++step == 150) step = 0, at = at == 5 ? 0 : at + 1;
            set_leds(now ? 63 : 1u << at | (count & 1) << 5);
            for (u32 i = 0; i < 6000; i++) __asm__ volatile("");
        }
    }
}
