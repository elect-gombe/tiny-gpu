/* SPDX-License-Identifier: MIT */
/* The circuit's shared DMA (tg_dma.sv): its jobs in memory, a chain of 32-byte records. Here: records made and checked, no hardware. For the kernel and for programs on a PC (test/test_dma.c). */
#ifndef TG_DMA_H
#define TG_DMA_H
#ifdef __KERNEL__
#include <linux/types.h>
#else
#include <stdint.h>
#include <stdbool.h>
#include <stddef.h>
typedef uint32_t u32; typedef uint8_t u8; typedef uint16_t u16; typedef uint64_t u64;
#endif

struct tg_dma_rec { u32 next, how, src, dst, second, size, pitch, pitch2; };	/* at a multiple of 32; next: 0 at the end; size: rows << 16 | bytes; pitch: the destination's << 16 | the source's */
enum { DMA_COPY, DMA_FILL, DMA_MERGE, DMA_FROM_SD, DMA_TO_SD, DMA_HALF, DMA_SPLIT };	/* how 3:0; half: 16 of the 32 bits of each pixel; split: the lower 16 to dst, the upper ones to second (both with dst's pitch); second: the merge's other picture (upper halves), or what a fill writes */
#define DMA_ASK		0x100u		/* an interrupt when this record is done (the chain's end gives one anyway) */
#define DMA_SWAP	0x200u		/* bytes 0 and 2 of every 32-bit pixel change places (before a half is taken, or the split) */
#define DMA_UPPER	0x400u		/* half: the upper 16 bits, else the lower ones */
#ifndef DMA_TOP
#define DMA_TOP		0x40000000u	/* the DDR3: 1 GB from address 0 */
#endif
#define DMA_ROW		65024u		/* the longest row for the card: a multiple of 512 below 65,536 */

struct tg_dma_list { struct tg_dma_rec *r; u32 at; int n, max; bool split; };		/* r[max], which lies at address at; split: the circuit has that kind (else, as after tg_dma_begin(), a split becomes two halves) */
struct tg_dma_rect { u32 kind, src, second, dst, row, rows, src_pitch, second_pitch, dst_pitch; };	/* row: bytes of a row of dst; a merge reads half as many from each of its two. Half, split: bytes of a row of src, half as many are written; a split's second_pitch is 0 */

void tg_dma_begin(struct tg_dma_list *l, struct tg_dma_rec *r, u32 at, int max);
int tg_dma_add(struct tg_dma_list *l, const struct tg_dma_rect *q);			/* 0; -1: nothing the circuit can do, -2: the list is full; then nothing was added */
int tg_dma_add_line(struct tg_dma_list *l, u32 dst, u32 src, u32 bytes);		/* memory without rows, an even number of bytes */
int tg_dma_add_card(struct tg_dma_list *l, u32 mem, u32 bytes, bool to_card);	/* mem: a multiple of 32, bytes: of 512 */
#endif
