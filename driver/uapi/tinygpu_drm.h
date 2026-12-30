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

/* LAUNCH, 19 words */
#define TINYGPU_L_PROG		1	/* @ a multiple of 4 KB */
#define TINYGPU_L_THREADS	2	/* 1 .. 992 */
#define TINYGPU_L_CONST		3	/* @? c[16] .. c[31] */
#define TINYGPU_L_WORDS		19

/* PASS, 27 words */
#define TINYGPU_P_FLAGS		1
#define TINYGPU_P_PROG		2	/* @ */
#define TINYGPU_P_FB		3	/* @ RGB565, rows of 2048 bytes; as many and as wide as SIZE says */
#define TINYGPU_P_RECORDS	4	/* @ 128 bytes a pair of triangles, with RECORDS_64 256; from a multiple of 256 bytes on */
#define TINYGPU_P_YTABLE	5	/* @ a word a pair, with RECORDS_64 two; from a multiple of 128 bytes on, read up to one of 32 */
#define TINYGPU_P_PAIRS		6	/* 1 .. 16383, with RECORDS_64 .. 8191 */
#define TINYGPU_P_CLEAR		7	/* RGB565 */
#define TINYGPU_P_TEX		8	/* @? the raster unit's texture, or 0 */
#define TINYGPU_P_TEXSIZE	9	/* log2 of its width | log2 of its height << 4: 3 .. 8 each */
#define TINYGPU_P_SIZE		10	/* width | height << 16: a multiple of 64, one of 32, up to 1024 each; 0: 640 x 480 */
#define TINYGPU_P_CONST		11	/* @? c[16] .. c[31] */
#define TINYGPU_P_WORDS		27

#define TINYGPU_PASS_RECORDS_64	0x1	/* 28 numbers a triangle, not 12 */
#define TINYGPU_PASS_PIXEL_Y	0x2	/* the program wants the pixel's row in R3 (its column is always in R2) */

/* what a relocation writes: a = the address in bytes of buffer + delta, from the start of the GPU's memory */
#define TINYGPU_RELOC_WORD	0	/* a / 4: what the commands take */
#define TINYGPU_RELOC_BYTE	1	/* a shader's byte address of it (the driver knows where those begin) */
#define TINYGPU_RELOC_HALF	2	/* half of that: a shader's address in 16-bit words */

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
	__u32 pad;
};

#define DRM_IOCTL_TINYGPU_GEM_CREATE	DRM_IOWR(DRM_COMMAND_BASE + DRM_TINYGPU_GEM_CREATE, struct drm_tinygpu_gem_create)
#define DRM_IOCTL_TINYGPU_GEM_MMAP	DRM_IOWR(DRM_COMMAND_BASE + DRM_TINYGPU_GEM_MMAP, struct drm_tinygpu_gem_mmap)
#define DRM_IOCTL_TINYGPU_SUBMIT	DRM_IOWR(DRM_COMMAND_BASE + DRM_TINYGPU_SUBMIT, struct drm_tinygpu_submit)
#define DRM_IOCTL_TINYGPU_WAIT		DRM_IOW(DRM_COMMAND_BASE + DRM_TINYGPU_WAIT, struct drm_tinygpu_wait)
#define DRM_IOCTL_TINYGPU_INFO		DRM_IOR(DRM_COMMAND_BASE + DRM_TINYGPU_INFO, struct drm_tinygpu_info)

#if defined(__cplusplus)
}
#endif
#endif
