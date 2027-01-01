// SPDX-License-Identifier: MIT
/* sdboot: puts Linux on an SD card for the firmware (sdboot.h), on the board or into a picture of a card on the PC.
 *   sdboot DEVICE new                            a new partition table: 128 MB for Linux, the rest for files. What was on the card is gone
 *   sdboot DEVICE write KERNEL_ADDR DTB_ADDR FILE[:OFFSET:BYTES]@ADDR ..   into the place that is not in use
 *   sdboot DEVICE files FILE                     an empty file system made on the PC (cardfs.py) for the second part
 *   sdboot DEVICE show        sdboot DEVICE seed (32 fresh random bytes for the next start) */
#define _FILE_OFFSET_BITS 64
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <sys/random.h>
#include <sys/stat.h>
#include <unistd.h>
#include <linux/fs.h>
#include "sdboot.h"

static int fd; static unsigned char buf[1 << 18];
static void die(const char *w) { fprintf(stderr, "sdboot: %s: %s\n", w, errno ? strerror(errno) : "wrong"); exit(1); }
static void get(void *p, unsigned at, unsigned n) { if (pread(fd, p, n, 512LL * at) != (ssize_t)n) die("reading the card"); }
static void put(const void *p, unsigned at, unsigned n) { if (pwrite(fd, p, n, 512LL * at) != (ssize_t)n) die("writing the card"); }
static unsigned sum(unsigned s, const unsigned char *p, unsigned n) { while (n--) s = s * 31 + *p++; return s; }
static int ok(const struct sd_head *h) { return h->magic == SD_MAGIC && h->n <= SD_FILES && sum(0, (const void *)h, 508) == h->sum; }
static void seed(void) { unsigned s[128] = { SD_SEED_MAGIC }; if (getrandom(s + 1, 32, 0) != 32) die("random"); put(s, SD_SEED, 512); }
static void part(unsigned char *e, int type, unsigned at, unsigned n) { memset(e, 0, 16); memset(e + 1, 0xfe, 2); e[3] = 0xff; e[4] = type; memset(e + 5, 0xfe, 2); e[7] = 0xff; for (int i = 0; i < 4; i++) e[8 + i] = at >> 8 * i, e[12 + i] = n >> 8 * i; }

int main(int n, char **a)
{
	struct sd_head h[2]; int k, use; off_t size;

	if (n < 3) { fprintf(stderr, "sdboot DEVICE new | write KERNEL DTB FILE[:OFFSET:BYTES]@ADDR .. | show | seed\n"); return 1; }
	if (sizeof h[0] != 512) die("the head's size");
	fd = open(a[1], strcmp(a[2], "show") ? O_RDWR : O_RDONLY); if (fd < 0) die(a[1]);
	size = lseek(fd, 0, SEEK_END); if (size < (off_t)(SD_SLOT0 + 2 * SD_SLOT) * 512) die("the card is too small");
	if (!strcmp(a[2], "new")) {
		unsigned long long s = size / 512; const unsigned from = SD_SLOT0 + 2 * SD_SLOT; struct stat st;

		if (s > 0xffffffffu) s = 0xffffffffu;
		s &= ~7ull; memset(buf, 0, sizeof buf); put(buf, SD_SLOT0, 512); put(buf, SD_SLOT0 + SD_SLOT, 512); put(buf, from, 65536); put(buf, 1, 511 * 512);
		part(buf + 446, 0xda, SD_SLOT0, 2 * SD_SLOT); if (s > from + 2048) part(buf + 462, 0x83, from, s - from);
		buf[510] = 0x55; buf[511] = 0xaa; if (getrandom(buf + 440, 4, 0) != 4) die("random");
		put(buf, 0, 512); seed(); if (fsync(fd)) die("writing the card");
		if (!fstat(fd, &st) && S_ISBLK(st.st_mode) && ioctl(fd, BLKRRPART)) die("the kernel does not read the new table");
		return 0;
	}
	if (!strcmp(a[2], "seed")) {						/* (only on a card of ours) */
		get(buf, SD_SEED, 512); if (*(unsigned *)buf != SD_SEED_MAGIC) return 2;
		seed(); return fsync(fd) ? 1 : 0; }
	if (!strcmp(a[2], "files") && n > 3) {				/* pieces: sector, sectors (bit 31: they are 0), data; the first says how many sectors it was made for */
		unsigned w[2]; const unsigned from = SD_SLOT0 + 2 * SD_SLOT; FILE *f = fopen(a[3], "rb"); unsigned long long room = size / 512 & ~7ull;

		if (!f || fread(w, 4, 2, f) != 2) die(a[3]);
		errno = 0; if (w[0] != 0x31465354 || w[1] > room - from) die("made for another card");
		while (fread(w, 4, 2, f) == 2) {
			unsigned at = w[0], left = w[1] & 0x7fffffff, zero = w[1] >> 31;
			while (left) { unsigned m = left < sizeof buf / 512 ? left : sizeof buf / 512; if (zero) memset(buf, 0, m * 512); else if (fread(buf, 512, m, f) != m) die("the file is shorter"); put(buf, from + at, m * 512); at += m; left -= m; }
		}
		return fsync(fd) ? 1 : 0;
	}
	for (k = 0; k < 2; k++) get(h + k, SD_SLOT0 + k * SD_SLOT, 512);
	use = ok(h) && (!ok(h + 1) || h[0].number >= h[1].number) ? 0 : ok(h + 1) ? 1 : -1;
	if (!strcmp(a[2], "show")) {
		for (k = 0; k < 2; k++) {
			printf("place %c: %s\n", 'A' + k, !ok(h + k) ? "empty" : k == use ? "in use" : "the one before"); if (!ok(h + k)) continue;
			printf("  number %u, kernel %08x, device tree %08x\n", h[k].number, h[k].kernel, h[k].dtb); for (unsigned i = 0; i < h[k].n; i++) printf("  %9u bytes to %08x, sum %08x\n", h[k].f[i].bytes, h[k].f[i].to, h[k].f[i].sum);
		}
		return 0;
	}
	if (strcmp(a[2], "write") || n < 6 || n - 5 > SD_FILES) { errno = 0; die("write KERNEL DTB FILE@ADDR .."); }
	struct sd_head w = { .magic = SD_MAGIC, .number = use < 0 ? 1 : h[use].number + 1, .kernel = strtoul(a[3], 0, 0), .dtb = strtoul(a[4], 0, 0), .n = n - 5 }; unsigned at = 1; k = use < 0 ? 0 : !use;
	memset(buf, 0, 512); put(buf, SD_SLOT0 + k * SD_SLOT, 512);			/* (this place holds nothing until its files are there) */
	for (int i = 0; i < n - 5; i++) {
		char *f = a[5 + i], *to = strrchr(f, '@'), *c; unsigned long long from = 0, left = ~0ull, got = 0; int in; ssize_t r; unsigned s = 0;

		errno = 0; if (!to) die(f);
		*to++ = 0; if ((c = strchr(f, ':'))) { *c++ = 0; from = strtoull(c, &c, 0); if (*c != ':') die("FILE:OFFSET:BYTES@ADDR"); left = strtoull(c + 1, 0, 0); }
		in = open(f, O_RDONLY); if (in < 0) die(f);
		const unsigned char *mem = 0;							/* /dev/mem: what lies outside Linux's own memory can only be mapped (OFFSET: whole pages) */
		if (!strcmp(f, "/dev/mem")) { mem = mmap(0, left, PROT_READ, MAP_SHARED, in, from); if (mem == MAP_FAILED) die(f); }
		else if (lseek(in, from, SEEK_SET) < 0) die(f);
		while (left) {
			unsigned want = left < sizeof buf ? left : sizeof buf, have = 0;

			if (mem) memcpy(buf, mem + got, have = want);
			while (have < want && (r = read(in, buf + have, want - have)) > 0) have += r;
			if (!have) break;
			if (at + (got + have + 511) / 512 > SD_SLOT) { errno = 0; die("too much for a place of 64 MB"); }
			s = sum(s, buf, have); memset(buf + have, 0, (512 - have % 512) % 512); put(buf, SD_SLOT0 + k * SD_SLOT + at + got / 512, (have + 511) / 512 * 512); got += have; left -= have;
			if (have < want) break;
		}
		if (left != ~0ull && c && left) { errno = 0; die("the file is shorter"); }
		w.f[i] = (struct sd_file){ at, got, strtoul(to, 0, 0), s }; at += (got + 511) / 512; close(in);
	}
	if (fsync(fd)) die("writing the card");
	ioctl(fd, BLKFLSBUF); posix_fadvise(fd, 0, 0, POSIX_FADV_DONTNEED);
	for (int i = 0; i < (int)w.n; i++) {							/* what is on the card now */
		unsigned s = 0, left = w.f[i].bytes, p = SD_SLOT0 + k * SD_SLOT + w.f[i].at;
		while (left) { unsigned m = left < sizeof buf ? left : sizeof buf; get(buf, p, (m + 511) / 512 * 512); s = sum(s, buf, m); left -= m; p += m / 512; }
		if (s != w.f[i].sum) { errno = 0; die("read back"); }
	}
	w.sum = sum(0, (const void *)&w, 508); put(&w, SD_SLOT0 + k * SD_SLOT, 512); if (fsync(fd)) die("writing the card");
	printf("place %c, number %u, %u KB\n", 'A' + k, w.number, at / 2); return 0;
}
