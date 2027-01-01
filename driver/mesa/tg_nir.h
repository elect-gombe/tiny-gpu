/* SPDX-License-Identifier: MIT */
#ifndef TG_NIR_H
#define TG_NIR_H
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
struct nir_shader;
/* what of the state is in the program */
struct tg_key {
   uint8_t blend;                                        /* pixel: may read the frame's colour (blending, and all passes but the first) */
   uint8_t half, ch[2];                                  /* pixel: 0: the frame is RGB565; 1: it is one half of a picture with 8 bits a channel, ch: the channels of its two bytes (0 .. 3: r .. a, 4: always 1) */
   uint8_t keep;                                         /* pixel: one that changes nothing still leaves its depth */
   uint8_t alpha, asrc, adst;                            /* pixel: alpha has other factors than the colours: enum TG_ZERO .. (driver/user/tg_draw.h) */
   struct { uint8_t linear, wrap_s, wrap_t; } samp[4];   /* wrap: 0 clamp to edge, 1 repeat */
   uint32_t flat[8];                                     /* pixel: inputs that are the same at the three corners of every triangle: bit 4 * location + component */
   struct { uint8_t kind, vb; uint16_t at, stride; } attr[16];
   uint8_t ids, ids_at;                                  /* vertex: 0: a vertex' number is its place in the buffers; else buffer ids - 1 (the stride of attr[0]'s .. all of it the same) has at 4 * ids_at: gl_VertexID, gl_InstanceID, the first instance, the vertex' number without its base */
   uint16_t ids_stride;
   /* attr: vertex: 0: 0, 0, 0, 1; 1 .. 4: that many 32-bit floats; 5: four UNORM8; at, stride: multiples of 4 */
};
/* where a stage's constant memory has what (behind the core's own things: driver/user/tg_draw.c) */
enum { TG_C_VBO = 160, TG_C_TEX = 192, TG_C_UBO = 256, TG_C_DATA = 148, TG_C_DEST = 152, TG_C_BLEND = 4096, TG_C_FAR = 4096 + 64 };
/* the shader in NIR (not changed) -> a file for tg_shader_load(), malloc()ed; NULL: why says what the GPU's compiler does not know */
extern int tg_more;                 /* what this circuit can do beyond the first ones. 1: FSAT, and FMAI, FMULI, FCVT, FCVTU with a field of a pixel (older ones take FSAT for a branch and hang). 4: LD2, 8: ST2: two words with one instruction. 16: programs of up to 1024 instructions, else 512 */
uint32_t *tg_compile(const struct nir_shader *nir, const struct tg_key *key, size_t *bytes, char *why, size_t why_n, int *instructions);
/* what a vertex shader's outputs are that it only hands on: to[4 * location + component]: 0: something worked out; 1 + 4 * attribute + component; 255: the same number for all vertices */
void tg_handed_on(const struct nir_shader *nir, uint8_t to[256]);
struct nir_shader *tg_plain(const struct nir_shader *nir);		/* a copy, simplified, for the CPU to read */
#endif
