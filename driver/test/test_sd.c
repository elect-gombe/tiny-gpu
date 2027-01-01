/* SPDX-License-Identifier: MIT */
/* boot/sd.c (the firmware's side) against the model of a card in linux/fake_sd.h, on the PC:  test_sd CARD_PICTURE KERNEL DTB [FLIP [KEY]]. The "memory" is mapped where the board has it.
 * FOUR=trip[,best[,mute[,small]]] in the environment: a circuit with sd_host, the card with 4 lines by linux/fake_sdhost.h (trip: ns to the card and back; best: the fastest clock that works, 0 .. 3; mute: every so many commands no answer;
 * RUNS=0: a reading from before the start is under way, 1: and bit 9 does not end it; small: an old card with byte addresses); STUCK=1: that card is in SPI mode since before the start. "accesses": a sum over each access to the SPI port in its order: a change for new circuits must not change it for the old ones. */
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
typedef unsigned int u32; typedef unsigned short u16; typedef unsigned char u8;
#define FAKE_ON_PC
#include "linux/fake_sd.h"
typedef unsigned long long u64;
#include "linux/fake_sdhost.h"
#define SH_HAS() four
static int four; static u32 accesses;
static u32 sh_get(int a) { return fk_host_get(a * 4); } static void sh_put(int a, u32 v) { fk_host_put(a * 4, v); }
static void fk_flip(unsigned n) { fake_flip4 = n; }
static long key_at = -1, words; static int sd_key(void) { return key_at >= 0 && words + (long)fk.reads * 100 > key_at; }
static u32 sd_get(int a) { u32 v = fake_get(0, a * 4); words++; accesses = accesses * 31 + a + v; if (fk.ctrl & 1) fk_bad("both have the pins", a); return v; }
static void sd_put(int a, u32 v) { words++; accesses = accesses * 37 + a + v; if (fk.ctrl & 1) fk_bad("both have the pins", a); fake_put(0, a * 4, v); }
static void putch(int c) { putchar(c); } static void puts_(const char *s) { fputs(s, stdout); } static void hex(u32 v) { printf("%08x", v); }
#define SD_LOW 0x10100000u
#define SD_HIGH 0x40000000u
#ifndef BUS_HZ
#define BUS_HZ 50000000u	/* (the tree stays as it is; other clocks: sd_clocks) */
#endif
#include "../boot/sd.c"
static u8 *file(const char *n, u32 *size) { FILE *f = fopen(n, "rb"); if (!f) exit(3); fseek(f, 0, SEEK_END); *size = ftell(f); rewind(f); u8 *p = malloc(*size + 1); if (fread(p, 1, *size, f) != *size) exit(3); fclose(f); return p; }
int main(int n, char **a)
{
	u32 size, ks, ds, k = 0, d = 0; u8 *kernel = file(a[2], &ks), *dtb = file(a[3], &ds); int e, bad = 0;
	fs.mem = file(a[1], &size); fs.blocks = size / 512; fs.idle = true; fs.nb = -1; fake_flip = n > 4 ? atoi(a[4]) : 0; if (n > 5) key_at = atol(a[5]);
	if (mmap((void *)0x10000000ul, 0x30000000ul, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS | MAP_FIXED | MAP_NORESERVE, -1, 0) == MAP_FAILED) return 3;
	if (getenv("FOUR")) { unsigned v[4] = { 5, 3, 0, 0 }; four = 1; sscanf(getenv("FOUR"), "%u,%u,%u,%u", v, v + 1, v + 2, v + 3); fake_trip = v[0]; fake_best = v[1]; fake_mute = v[2]; fake_v2 = !v[3]; fk_power(fs.mem, fs.blocks); fk.spi = !!getenv("STUCK"); fk_flip(fake_flip); if (getenv("RUNS")) { fk_running(); fake_deaf = atoi(getenv("RUNS")); } }
	e = sd_linux(&k, &d); printf("-> %d, kernel %08x, tree %08x; model: bad %u, commands %u, blocks %u, words %ld\n", e, k, d, fs.bad, fs.cmds, fs.reads, words); if (e) return fs.bad ? 4 : 2;
	printf("accesses %08x; 4 lines: %s, CTRL %03x, bad %u, commands %u, blocks %u, not allowed %u, read again %u, %llu ms\n", accesses, sh_on ? "yes" : "no", fk.ctrl, fk.bad, fk.cmds, fk.reads, fk.illegal, sd_again, fk_time / 1000000);
	if (four) { int was = sh_on; sh_give(d); printf("given to Linux with CTRL %03x\n", fk.ctrl); if ((int)(fk.ctrl & 1) != (was && getenv("KNOWS"))) bad = 1, printf("WRONG: given in the wrong mode\n"); }
	if (memcmp((void *)(unsigned long)k, kernel, ks)) { printf("WRONG: the kernel\n"); bad = 1; }
	u32 diff = 0, seed = 0; for (u32 i = 0; i < ds; i++) if (((u8 *)(unsigned long)d)[i] != dtb[i]) { diff++; seed += dtb[i] == 0xa5; } printf("tree: %u bytes changed, %u of them the seed\n", diff, seed); if (diff != seed || diff < 28) bad = 1;
	return bad || fs.bad || fk.bad;
}
