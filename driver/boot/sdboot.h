/* sdboot.h: how Linux lies on the card (sdboot.c writes it, sd.c in the firmware reads it). Sectors of 512 bytes.
 * 0: the partition table (1: this area, type da; 2: the user's files); SEED: 32 fresh random bytes for the next start, after "SEED"; from SLOT0 on two places of SLOT sectors, each a head and the files behind it.
 * The head with the higher number is taken; if anything in there is wrong, the other one. A new system is written into the place that is not in use, its head last. */
#ifndef SDBOOT_H
#define SDBOOT_H
enum { SD_SEED = 2047, SD_SLOT0 = 2048, SD_SLOT = 131072, SD_FILES = 8, SD_MAGIC = 0x31534754 /* "TGS1" */, SD_SEED_MAGIC = 0x44454553 };
struct sd_file { unsigned int at, bytes, to, sum; };			/* at: sectors behind the head; sum: s = s * 31 + byte */
struct sd_head { unsigned int magic, number, kernel, dtb, n; struct sd_file f[SD_FILES]; unsigned int zero[90], sum; };	/* sum: of the 508 bytes before it */
#endif
