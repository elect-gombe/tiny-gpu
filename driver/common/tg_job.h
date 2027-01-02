/* SPDX-License-Identifier: MIT */
/* A job of tinygpu_drm.h: checked, then turned into what is written to the GPU's registers. Plain C without a
 * library: the kernel driver and the tests (driver/test) build the same file. */
#ifndef TG_JOB_H
#define TG_JOB_H
#ifdef __KERNEL__
#include <linux/types.h>
#include <linux/errno.h>
#else
#include <stdint.h>
#include <errno.h>
#include <linux/types.h>
typedef uint8_t u8; typedef uint16_t u16; typedef uint32_t u32; typedef uint64_t u64;
#endif
#include "../uapi/tinygpu_drm.h"

#define TG_MEMORY	(8u << 20)	/* what the circuit with addresses of 21 bits (words) reaches */
#define TG_SHADER_BASE(size)	((size) > TG_MEMORY ? (u32)TG_WIDE_MEMORY : (u32)TG_MEMORY)	/* a shader's byte address of the memory's first byte: one bit above all of it */
#define TG_WIDE_MEMORY	(256u << 20)	/* .. and one with 26 bits */
#define TG_THREADS	32u
#define TG_LAUNCH_STEP	16u		/* the threads of a launch come in warps: with a part of one the circuit never ends the list (board, 2026-12-31: 8, 241, 247 of them hang, 16 .. 256 do not) */
#define TG_MAX_LAUNCH	992u
#define TG_WIDTH	640u
#define TG_HEIGHT	480u
#define TG_STRIDE	2048u
#define TG_MAX_PICTURE	1024u		/* a pass: so wide and so high (a circuit with a fixed size draws TG_WIDTH x TG_HEIGHT whatever is written) */
#define TG_DESC_WORDS	24u		/* a launch's descriptor with its constants */
#define TG_COPY_WORDS	8u		/* a COPY's record for the DMA (struct tg_dma_rec). All three sizes are multiples of 8 words: so each record lies at a multiple of 32 bytes, as it has to, if the first descriptor does */
#define TG_PASS_WORDS	32u		/* .. a pass's, in the same list (TG_CAP_ONE_LIST) */
#define TG_MAX_DMA	512u		/* a LAUNCH_DMA: all slots of the shared memory; more can stand still (tinygpu_drm.h) */
#define TG_FB_ALIGN	128u		/* bytes */
#define TG_MAX_CMD_WORDS 65536u
#define TG_MAX_RELOCS	262144u
#define TG_MAX_BOS	1024u

struct tg_bo_range { u32 addr, size; };	/* bytes, from the start of the GPU's memory (addr: only once it is in its place) */

struct tg_count { u32 launches, ops, words, copies; };	/* what tg_build() will need: words of descriptors (a COPY's record is one, too) */

/* what the circuit has (and how to use it) */
#define TG_MAX_GROUP 16			/* passes into one picture, tile by tile */
#define TG_CAP_FIXED	1u		/* it draws TG_WIDTH x TG_HEIGHT whatever is written, so there must be room for that */
#define TG_CAP_ONE_LIST	2u		/* a launch list may have passes: a job is one list, with one interrupt at its end. And groups of passes (TINYGPU_PASS_MORE) */
#define TG_CAP_ONCHIP	4u		/* LAUNCH_DMA, TABLE and the short records (SREC = 3) */
#define TG_CAP_FIELDS	8u		/* FSAT, and floats to and from a field of a pixel */
#define TG_CAP_PIXELS	16u		/* SETF, LERP8, PK565, UP565 */
#define TG_CAP_ANY	32u		/* a LAUNCH may have any number of threads (right on the board with f10, 2027-01-01. The status says so from f19 on; for f10 .. f18 there is the driver's parameter any_count) */
#define TG_CAP_COPY	64u		/* the shared DMA is there: CMD_COPY with COPY and FILL. (Not in the GPU's status: who has the DMA adds these) */
#define TG_CAP_MERGE	128u		/* .. and MERGE, SWAP */
#define TG_CAP_HALF	256u		/* .. and HALF, UPPER, SPLIT */
#define TG_CAP_SPLIT	512u		/* .. a SPLIT is one record of the DMA's, else two: the upper halves after the lower ones */
#define TG_CAP_LD2	1024u		/* LD2, ST2: two words with one instruction */
#define TG_CAP_ST2	2048u
#define TG_CAP_LD4	4096u		/* LD4, ST4 */
#define TG_CAP_LONG	8192u		/* programs of more than 512 instructions run right */
#define TG_CAP_FUNCTIONS 16384u		/* FRCP makes roots, powers, logarithms and sines too, and what follows it goes on */
#define TG_CAPS(status)	((((status) >> 20 & 15) ? TG_CAP_ONE_LIST | TG_CAP_ONCHIP : 0u) | ((status) >> 29 & 1 ? TG_CAP_FIELDS | TG_CAP_ANY : 0u) | ((status) >> 30 & 1 ? TG_CAP_PIXELS : 0u))	/* (all circuits with passes in lists have the other things too) */
#define TG_CAPS_MARKS(marks)	(((marks) >> 21 & 1 ? TG_CAP_LD2 : 0u) | ((marks) >> 22 & 1 ? TG_CAP_ST2 : 0u) | ((marks) >> 25 & 1 ? TG_CAP_LD4 : 0u) | ((marks) >> 24 & 1 ? TG_CAP_LONG : 0u) | ((marks) >> 29 & 1 ? TG_CAP_FUNCTIONS : 0u))	/* the word at byte 0x61c, not the status: there bits 23:20 are the version of the lists. Older circuits have 0 here */

/* Is the job allowed? cmds and relocs are the driver's own copies; only the sizes in bo[] are looked at.
 * 0 or -EINVAL; *err: the word of the commands (or the relocation) that is wrong. */
int tg_check(const u32 *cmds, u32 words, const struct drm_tinygpu_reloc *rel, u32 nrel,
	     const struct tg_bo_range *bo, u32 nbo, struct tg_count *count, u32 *err, u32 caps);

/* the number that a relocation writes */
u32 tg_reloc_value(const struct drm_tinygpu_reloc *r, const struct tg_bo_range *bo, u32 base);	/* base: TG_SHADER_BASE() */

enum tg_op_kind { TG_REG, TG_PROGRAM, TG_LIST, TG_WAIT_IDLE, TG_WAIT_DONE, TG_COPY, TG_WAIT_COPY };	/* COPY: val: byte address of the chain's first record; WAIT_COPY: val: its records */
struct tg_op { u8 kind, reg; u32 val; };

/* A checked job whose relocations have been written -> ops[count->ops], desc[count->words]:
 * the descriptors of the launch lists and the chains of the COPYs, which go to byte desc_at (a multiple of 32); region: byte address of 128 KB that belong to the driver
 * (what a shader reaches by the small addresses). caps: the same as in tg_check(). A LAUNCH_DMA's output must not be at address 0
 * (the circuit takes that for none): no buffer may lie there. -> the number of ops */
u32 tg_build(const u32 *cmds, u32 words, u32 *desc, u32 desc_at, u32 region, struct tg_op *ops, u32 caps);

/* The hardware, as words of the CPU's window (0xF8000000) */
#define TG_IO_REG(n)	(n)
#define TG_IO_CTRL(n)	(32 + (n))
#define TG_IO_SHOW	134		/* the frame on the screen: its number (byte address / 256 KB) | 32; with wide addresses: | 0x80000000 */
#define TG_ST_SCAN	0x01u
#define TG_ST_BUSY	0x02u
#define TG_ST_REG_PEND	0x08u
#define TG_ST_MEM	0x10u
#define TG_ST_DONE	0x20u
#define TG_ST_RESETS	(1u << 24)	/* a reset (8 in CTRL 0) is under way: no writes */
#define TG_ST_HAS_RESET	(1u << 25)	/* this circuit has it: also programs that never end, and what they still do to the memory, are over after it */
#define TG_ST_PASS_IRQ	(1u << 27)	/* triangles started by a register end with an interrupt too, not only lists */
#define TG_ST_FIELD	0x80000000u

struct tg_io {
	void (*wr)(void *p, u32 word, u32 val); u32 (*rd)(void *p); void *p;
	/* the DMA, only for jobs checked with TG_CAP_COPY (else they may be missing). Addresses: bytes from the start of the GPU's memory, in the records too */
	int (*copy)(void *p, u32 at);		/* starts the chain at `at` -> 0, or an error (< 0) */
	int (*copied)(void *p, u32 records);	/* that chain -> 1: all of its records are done and in the memory; 0: it works; < 0: it stopped with an error */
};
struct tg_run { const struct tg_op *op; u32 n, at; };

/* Goes on with the job as far as it gets without waiting -> 1: all done; 0: call again at the next interrupt (or after a while); < 0: a copy failed, the job is over (the GPU has nothing to do then) */
int tg_step(struct tg_run *r, const struct tg_io *io);
#endif
