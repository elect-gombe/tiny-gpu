/* SPDX-License-Identifier: MIT */
/* The GPU as a function: what its programs and its raster unit do to the memory, instruction by instruction, not when. It takes the same register writes as the circuit
 * (common/tg_job.h: TG_IO_*), so the driver cannot tell them apart. Numbers are the circuit's, bit by bit (18 bits a float; tools/shc/sim32.py is the slow model it was made from). */
#ifndef TG_MODEL_H
#define TG_MODEL_H
#include <stdint.h>
#ifdef __cplusplus
extern "C" {
#endif
struct tgm;
struct tgm_stats { uint64_t warps, instructions, pixels, launches, passes; };	/* instructions: warps times instructions, as the circuit issues them */
struct tgm *tgm_new(uint32_t *memory, uint32_t bytes, int workers);	/* bytes: 8 MB or 256 MB (the circuit's MA = 21 or 26); workers: 1 .. 8, 0: as many as are sensible */
void tgm_free(struct tgm *);
void tgm_wr(struct tgm *, uint32_t word, uint32_t value);	/* a register; what it starts is done when this returns */
uint32_t tgm_rd(struct tgm *);					/* the status: never busy */
const char *tgm_error(struct tgm *);				/* what a program did that the circuit has no answer for, or 0; forgets it */
const struct tgm_stats *tgm_stats(struct tgm *);
#ifdef __cplusplus
}
#endif
#endif
