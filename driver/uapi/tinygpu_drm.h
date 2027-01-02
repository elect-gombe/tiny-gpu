/* SPDX-License-Identifier: MIT */
/* tiny-gpu on the Tang Console 138K: what programs and the kernel driver say to each other.
 *
 * The GPU has a piece of the DDR3 of its own (its first 8 MB; 256 MB with a circuit of wide addresses), by physical address, and no page tables. So
 *  - a buffer has no fixed address: the driver may move it out of there and back between jobs;
 *  - a job never names an address. Where one is needed it has a relocation (buffer + offset), and the
 *    driver writes the number when the buffers are in their places.
 * What the driver cannot check: an address that a shader works out by itself. A program that may open
 * the render node can therefore read and write all of the GPU's memory (docs/driver-138k.md, "Not protected"). */
#ifndef TINYGPU_DRM_H
#define TINYGPU_DRM_H

#include <drm/drm.h>

#if defined(__cplusplus)
extern "C" {
#endif

#define DRM_TINYGPU_GEM_CREATE	0x00
#define DRM_TINYGPU_GEM_MMAP	0x01
#define DRM_TINYGPU_SUBMIT	0x02
#define DRM_TINYGPU_WAIT	0x03
#define DRM_TINYGPU_INFO	0x04

/* flags of a buffer */
#define TINYGPU_BO_SCANOUT	0x1	/* may be shown: begins at a multiple of 256 KB */
#define TINYGPU_BO_PROGRAM	0x2	/* holds programs: begins at a multiple of 4 KB */
#define TINYGPU_BO_STAYS	0x4	/* (INFO_STAYS) from the first job that names it on it stays in its place until it is freed: addresses of
					 * such buffers that a relocation has written into such a buffer remain right, so later jobs need not have
					 * those relocations again. Every job still names both buffers. At most half of the memory: then the job gets -ENOSPC */

struct drm_tinygpu_gem_create {
	__u32 size;		/* in: bytes; out: rounded up */
	__u32 flags;
	__u32 handle;		/* out */
	__u32 pad;
};

struct drm_tinygpu_gem_mmap {
	__u32 handle;
	__u32 pad;
	__u64 offset;		/* out: for mmap() on the device */
};

/* ---- a job: 32-bit words, commands one after the other, run in their order.
 * Word 0 of each: type | words << 16. "@": a relocation has to be there (WORD). "@?": there may be one. */
#define TINYGPU_CMD_LAUNCH	1	/* a program in N threads: vertices, compute */
#define TINYGPU_CMD_PASS	2	/* a whole picture: cleared, triangles drawn, written out */
#define TINYGPU_CMD_LAUNCH_DMA	3	/* (INFO_DMA) a LAUNCH whose threads find their input in the chip's shared memory, and may leave records there */
#define TINYGPU_CMD_TABLE	4	/* (INFO_SHORT_RECORDS) what the short records leave out */
#define TINYGPU_CMD_COPY	5	/* (INFO_COPY) rows of memory copied, filled or merged by the circuit's DMA, without threads */

/* LAUNCH, 19 words */
#define TINYGPU_L_PROG		1	/* @ a multiple of 4 KB */
#define TINYGPU_L_THREADS	2	/* 16 .. 992, a multiple of 16 (of 32 where a warp has 32); others are refused where the status does not promise it: they hang circuits before f10 */
#define TINYGPU_L_CONST		3	/* @? c[16] .. c[31] */
#define TINYGPU_L_WORDS		19

/* LAUNCH_DMA, 22 words. Thread i has the slot(s) of 16 words i (vertices) or 2 i and 2 i + 1 (pairs), at the shader's address 0x20000 + 32 * slot in 16-bit words;
 * the first 8 words are its 32 bytes of the input. The rules for the program are the circuit's (docs/gpu-guide.md, dmem_mb.sv): all threads of a warp use the same word of
 * their slots, and the last store of every thread goes to half word 25: 2: the slot is free, or with PAIRS kind << 2 | 1: the record is finished. A program that forgets it hangs.
 * The chip has 512 slots, a ring that is freed in order. A thread with a slot more than 512 behind the oldest unfinished one waits, and may keep that one from finishing: so more than 512 threads are refused.
 * Pairs have two slots each: up to 256 of them cannot get there; 512 ran well on the board, 992 stood still after some 30,000 launches.
 * What the launches of a job leave in the vertex memory (0x8000 .. 0x9fff, 1024 vertices of 8 half words) stays for the later launches of the same job; at a job's start it is anything.
 * The input is read ahead, while the launch before may still run: it must not be written by a launch of the same job with no PASS between the two. */
#define TINYGPU_D_PROG		1	/* @ a multiple of 4 KB */
#define TINYGPU_D_THREADS	2	/* a multiple of 16, up to 512 */
#define TINYGPU_D_FLAGS		3
#define TINYGPU_D_INPUT		4	/* @ 32 bytes a thread, from a multiple of 128 bytes on */
#define TINYGPU_D_OUTPUT	5	/* with PAIRS @: the records, 128 bytes a thread, from a multiple of 128 bytes on; else 0 */
#define TINYGPU_D_CONST		6	/* @? c[16] .. c[31] */
#define TINYGPU_D_WORDS		22

#define TINYGPU_DMA_PAIRS	0x1	/* pairs of triangles: two slots a thread, the record goes out to OUTPUT */

/* TABLE, 49 words: 16 numbers for each of the kinds 1, 2, 3 (of 1 and 2 only 9 .. 11 count, of 3 only 3 .. 11), as the raster unit's register 12 takes them.
 * It holds for the passes behind it, to the end of the job; another job starts with anything */
#define TINYGPU_T_KIND(k)	(1 + 16 * ((k) - 1))
#define TINYGPU_T_WORDS		49

/* PASS, 27 words */
#define TINYGPU_P_FLAGS		1
#define TINYGPU_P_PROG		2	/* @ */
#define TINYGPU_P_FB		3	/* @ RGB565, rows of 2048 bytes; as many and as wide as SIZE says */
#define TINYGPU_P_RECORDS	4	/* @ 128 bytes a pair of triangles, with RECORDS_64 256; from a multiple of 256 bytes on */
#define TINYGPU_P_YTABLE	5	/* @ a word a pair, with RECORDS_64 two; from a multiple of 128 bytes on, read up to one of 32 */
#define TINYGPU_P_PAIRS		6	/* 1 .. 16383, with RECORDS_64 .. 8191 */
#define TINYGPU_P_CLEAR		7	/* RGB565; in a group also << 16: the tiles of 64 x 64 that it reaches, first column | last column << 4 | first row << 8 | last row << 12 */
#define TINYGPU_P_TEX		8	/* @? the raster unit's texture, or 0 */
#define TINYGPU_P_TEXSIZE	9	/* log2 of its width | log2 of its height << 4: 3 .. 8 each */
#define TINYGPU_P_SIZE		10	/* width | height << 16: a multiple of 64, one of 32, up to 1024 each; 0: 640 x 480 */
#define TINYGPU_P_CONST		11	/* @? c[16] .. c[31] */
#define TINYGPU_P_WORDS		27

#define TINYGPU_PASS_RECORDS_64	0x1	/* 28 numbers a triangle, not 12 */
#define TINYGPU_PASS_PIXEL_Y	0x2	/* the program wants the pixel's row in R3 (its column is always in R2) */
#define TINYGPU_PASS_NEIGHBOURS	0x8	/* (INFO_NEIGHBOURS) the program looks at what the other three threads of its 2 x 2 pixels have (dFdx, dFdy, fwidth done that way). A circuit that puts the
				 * pixels of two such squares together then leaves this pass alone; without the flag some pixels come out wrong there. The other circuits do not care */
/* (INFO_GROUPS) A group: up to 16 PASSes, one right behind the other, into one picture. The circuit goes from tile to tile and draws all of them in each, so the colours and depths of one are still there
 * for the next, and a tile is read and written once. All have the same FB and SIZE; the first one's CLEAR and KEEP count. No program of a group may read its picture: what the group draws is not in the memory yet */
#define TINYGPU_PASS_KEEP	0x10	/* no clear: where nothing is drawn the picture stays. (The depth begins anew.) Not in the later ones of a group */
#define TINYGPU_PASS_MORE	0x20	/* the next command is a PASS of the same group */
#define TINYGPU_PASS_DEPTH_ANEW	0x40	/* in the later ones of a group: the depths so far are forgotten */
#define TINYGPU_PASS_SHORT_RECORDS 0x4	/* the words of YTABLE may have a kind in their bits 1 .. 0 (and the records in theirs): a TABLE has to come before it in this job. Not with RECORDS_64 */

/* COPY, 10 words. It begins when all commands before it are done, those behind it begin when it is done; COPYs one after the other may run as one. Every byte that it names has to lie in the buffer of its
 * relocation. The places read and the places written must not overlap. An address or a length that is not allowed: -EINVAL */
#define TINYGPU_C_FLAGS		1	/* COPY_* */
#define TINYGPU_C_DST		2	/* @ RELOC_PLACE */
#define TINYGPU_C_SRC		3	/* @ RELOC_PLACE; with FILL 0 */
#define TINYGPU_C_SECOND	4	/* with MERGE @ RELOC_PLACE: the upper 16 bits of each result (SRC: the lower ones); with FILL the 32 bits that are written; with SPLIT @ RELOC_PLACE: where the upper halves go (DST: the lower ones); else 0 */
#define TINYGPU_C_ROW		5	/* bytes written in a row, 2 .. 65535: a MERGE reads half as many from each of its two. HALF, SPLIT: bytes read in a row; half as many are written */
#define TINYGPU_C_ROWS		6	/* 1 .. 65535 */
#define TINYGPU_C_DST_PITCH	7	/* bytes from row to row, up to 65535 each */
#define TINYGPU_C_SRC_PITCH	8
#define TINYGPU_C_SECOND_PITCH	9
#define TINYGPU_C_WORDS		10

#define TINYGPU_COPY_COPY	0x0	/* addresses, ROW and pitches: multiples of 2 */
#define TINYGPU_COPY_FILL	0x1	/* .. of 4 */
#define TINYGPU_COPY_MERGE	0x2	/* (INFO_MERGE) two pictures of 16 bits become one of 32: DST, DST_PITCH and ROW multiples of 4, those of the two of 2 */
#define TINYGPU_COPY_SWAP	0x200	/* (INFO_MERGE) with COPY or MERGE: bytes 0 and 2 of every 32-bit result change places (red and blue); a COPY then needs multiples of 4. (INFO_HALF) with HALF: before the half is taken */
#define TINYGPU_COPY_HALF	0x5	/* (INFO_HALF) of a picture of 32 bits one half of each pixel, 16 bits: SRC, SRC_PITCH and ROW multiples of 4, DST and DST_PITCH of 2 */
#define TINYGPU_COPY_UPPER	0x400	/* with HALF only: the upper 16 bits, else the lower ones */
#define TINYGPU_COPY_SPLIT	0x6	/* (INFO_HALF) both halves at once: the lower 16 bits of each pixel to DST, the upper ones to SECOND. DST_PITCH is for both, SECOND_PITCH 0, multiples as with HALF; SWAP: before the split.
					 * The two places written must not overlap each other either. (The driver does it in one go or in two, as the circuit can) */

/* what a relocation writes: a = the address in bytes of buffer + delta, from the start of the GPU's memory */
#define TINYGPU_RELOC_WORD	0	/* a / 4: what the commands take */
#define TINYGPU_RELOC_BYTE	1	/* a shader's byte address of it (the driver knows where those begin) */
#define TINYGPU_RELOC_HALF	2	/* half of that: a shader's address in 16-bit words */

#define TINYGPU_RELOC_PLACE	3	/* a itself: a COPY's addresses */

#define TINYGPU_RELOC_CMDS	0xffff	/* .where: the commands themselves */

struct drm_tinygpu_reloc {
	__u32 at;		/* which word is written; those of the commands first, in rising order */
	__u16 where;		/* the buffer it is in (its place in the job's list), or RELOC_CMDS */
	__u16 bo;		/* the buffer it points to */
	__u32 delta;		/* bytes */
	__u32 mode;
};

struct drm_tinygpu_submit {
	__u64 cmds;		/* __u32[] */
	__u64 relocs;		/* struct drm_tinygpu_reloc[] */
	__u64 bos;		/* __u32[]: handles */
	__u32 cmd_words;
	__u32 reloc_count;
	__u32 bo_count;
	__u32 in_sync;		/* a syncobj to wait for, or 0 */
	__u32 out_sync;		/* a syncobj that gets the job's fence, or 0 */
	__u32 flags;		/* 0 */
	__u64 seqno;		/* out: for WAIT */
};

struct drm_tinygpu_wait {
	__u64 seqno;
	__s64 timeout_ns;	/* from now */
};

struct drm_tinygpu_info {
	__u32 memory;		/* bytes that the GPU reaches */
	__u32 threads;		/* of a warp: programs are made for this number */
	__u32 width, height;	/* the biggest picture of a PASS */
	__u32 stride;
	__u32 features;		/* INFO_*; a driver from before them: 0 */
};
#define TINYGPU_INFO_DMA	0x1	/* CMD_LAUNCH_DMA */
#define TINYGPU_INFO_SHORT_RECORDS 0x2	/* CMD_TABLE, PASS_SHORT_RECORDS; the kinds 2 and 3 have 8 words, kind 1 has 24 */
#define TINYGPU_INFO_STAYS	0x4	/* BO_STAYS */
#define TINYGPU_INFO_ONE_LIST	0x8	/* (to know, not to use) launches and passes of a job run without the CPU between them */
#define TINYGPU_INFO_FIELDS	0x10	/* the instructions FSAT, FMAI / FMULI / FCVT / FCVTU with a field of a pixel. A circuit without them hangs at FSAT */
#define TINYGPU_INFO_PIXELS	0x20	/* SETF, LERP8, PK565, UP565 */
#define TINYGPU_INFO_COPY	0x40	/* CMD_COPY: COPY and FILL */
#define TINYGPU_INFO_MERGE	0x80	/* .. and MERGE, SWAP */
#define TINYGPU_INFO_HALF	0x100	/* .. and HALF, UPPER, SPLIT */
#define TINYGPU_INFO_LD2	0x200	/* LD2: two words of the same 8 bytes at once. A circuit without it does an LD */
#define TINYGPU_INFO_ST2	0x400	/* ST2 */
#define TINYGPU_INFO_NEIGHBOURS	0x800	/* (the driver, not the circuit) PASS_NEIGHBOURS is allowed */
#define TINYGPU_INFO_LD4	0x1000	/* LD4 and ST4: four words of the same 16 bytes */
#define TINYGPU_INFO_LONG	0x2000	/* programs of up to 1024 instructions. A circuit without it reads instruction 512 + n as n, and may never end: 512 at most */
#define TINYGPU_INFO_GROUPS	0x8000	/* PASS_KEEP, PASS_MORE, PASS_DEPTH_ANEW */
#define TINYGPU_INFO_FUNCTIONS	0x4000	/* FRCP with bits 34:32: 0 1 / x, 1 1 / sqrt, 2 sqrt, 3 2^x, 4 log2, 5 sin, 6 cos (of turns); bit 35: what follows goes on, wait bit 3 waits for it. Older circuits make 1 / x of them all */

#define DRM_IOCTL_TINYGPU_GEM_CREATE	DRM_IOWR(DRM_COMMAND_BASE + DRM_TINYGPU_GEM_CREATE, struct drm_tinygpu_gem_create)
#define DRM_IOCTL_TINYGPU_GEM_MMAP	DRM_IOWR(DRM_COMMAND_BASE + DRM_TINYGPU_GEM_MMAP, struct drm_tinygpu_gem_mmap)
#define DRM_IOCTL_TINYGPU_SUBMIT	DRM_IOWR(DRM_COMMAND_BASE + DRM_TINYGPU_SUBMIT, struct drm_tinygpu_submit)
#define DRM_IOCTL_TINYGPU_WAIT		DRM_IOW(DRM_COMMAND_BASE + DRM_TINYGPU_WAIT, struct drm_tinygpu_wait)
#define DRM_IOCTL_TINYGPU_INFO		DRM_IOR(DRM_COMMAND_BASE + DRM_TINYGPU_INFO, struct drm_tinygpu_info)

#if defined(__cplusplus)
}
#endif
#endif
