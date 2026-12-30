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
#define TG_MAX_LAUNCH	992u
#define TG_WIDTH	640u
#define TG_HEIGHT	480u
#define TG_STRIDE	2048u
#define TG_MAX_PICTURE	1024u		/* a pass: so wide and so high (a circuit with a fixed size draws TG_WIDTH x TG_HEIGHT whatever is written) */
#define TG_DESC_WORDS	24u		/* a launch's descriptor with its constants */
#define TG_FB_ALIGN	128u		/* bytes */
#define TG_MAX_CMD_WORDS 65536u
#define TG_MAX_RELOCS	262144u
#define TG_MAX_BOS	1024u

struct tg_bo_range { u32 addr, size; };	/* bytes, from the start of the GPU's memory (addr: only once it is in its place) */

struct tg_count { u32 launches, ops; };	/* what tg_build() will need */

/* Is the job allowed? cmds and relocs are the driver's own copies; only the sizes in bo[] are looked at.
 * 0 or -EINVAL; *err: the word of the commands (or the relocation) that is wrong. */
int tg_check(const u32 *cmds, u32 words, const struct drm_tinygpu_reloc *rel, u32 nrel,
	     const struct tg_bo_range *bo, u32 nbo, struct tg_count *count, u32 *err);

/* the number that a relocation writes */
u32 tg_reloc_value(const struct drm_tinygpu_reloc *r, const struct tg_bo_range *bo, u32 base);	/* base: TG_SHADER_BASE() */

enum tg_op_kind { TG_REG, TG_PROGRAM, TG_LIST, TG_WAIT_IDLE, TG_WAIT_DONE };
struct tg_op { u8 kind, reg; u32 val; };

/* A checked job whose relocations have been written -> ops[count->ops], desc[count->launches * TG_DESC_WORDS]:
 * the launches' descriptors, which go to byte desc_at; region: byte address of 128 KB that belong to the driver
 * (what a shader reaches by the small addresses). -> the number of ops */
u32 tg_build(const u32 *cmds, u32 words, u32 *desc, u32 desc_at, u32 region, struct tg_op *ops);

/* The hardware, as words of the CPU's window (0xF8000000) */
#define TG_IO_REG(n)	(n)
#define TG_IO_CTRL(n)	(32 + (n))
#define TG_IO_SHOW	134		/* the frame on the screen: its number (byte address / 256 KB) | 32; with wide addresses: | 0x80000000 */
#define TG_ST_SCAN	0x01u
#define TG_ST_BUSY	0x02u
#define TG_ST_REG_PEND	0x08u
#define TG_ST_MEM	0x10u
#define TG_ST_DONE	0x20u
#define TG_ST_FIELD	0x80000000u

struct tg_io { void (*wr)(void *p, u32 word, u32 val); u32 (*rd)(void *p); void *p; };
struct tg_run { const struct tg_op *op; u32 n, at; };

/* Goes on with the job as far as it gets without waiting -> 1: all done; 0: call again at the next interrupt (or after a while) */
int tg_step(struct tg_run *r, const struct tg_io *io);
#endif
