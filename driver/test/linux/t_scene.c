/* SPDX-License-Identifier: MIT */
/* A scene of test_draw.c through the kernel driver (bridge=1): t_scene x x /h N. A second process carries each start of the GPU to /h, where bridge.py has the simulated circuit do it. The frame: /h/fb.raw */
#include <sys/ioctl.h>
#include <sys/mman.h>
#include "../../user/tg_draw.h"
#define ON_LINUX
#define G "/sys/kernel/debug/tinygpu_fake/"
static char cb[65536]; enum { CB = sizeof cb };
static int seek(int f, u32 at) { long long r; return my_syscall5(__NR_llseek, f, 0, at, &r, 0) != 0; }	/* (32-bit RISC-V has no lseek) */
static int part(int f, int wr, char *b, int n) { int k, t; for (k = 0; k < n && (t = wr ? write(f, b + k, n - k) : read(f, b + k, n - k)) > 0; k += t) ; return k; }
/* the GPU's memory, in pieces of 64 KB: their numbers in FILE.idx, one after the other in FILE. Out: those that are not all zeros; back: those that are not as they were */
static int out(void) { int a = open(G "mem", O_RDONLY), c = open("/h/mem.bin", O_WRONLY | O_CREAT | O_TRUNC, 0644), x = open("/h/mem.idx", O_WRONLY | O_CREAT | O_TRUNC, 0644), k; for (k = 0; part(a, 0, cb, CB) == CB; k++) { u32 any = 0; for (int j = 0; j < CB / 4; j++) any |= ((u32 *)cb)[j]; if (any && (part(c, 1, cb, CB) != CB || part(x, 1, (char *)&k, 4) != 4)) return -1; } close(a); close(c); close(x); return a < 0 || c < 0 || x < 0 || k < 128; }
static int back(void) { int a = open("/h/mem.out", O_RDONLY), x = open("/h/mem.oux", O_RDONLY), c = open(G "mem", O_WRONLY), k; while (part(x, 0, (char *)&k, 4) == 4) if (part(a, 0, cb, CB) != CB || seek(c, k * CB) || part(c, 1, cb, CB) != CB) return -1; close(a); close(c); close(x); return a < 0 || c < 0 || x < 0; }
static void carry(void)
{
	static char b[65536], nm[32]; int f, n;
	for (int k = 0;; k++) { char *q; f = open(G "cmds", O_RDONLY); n = read(f, b, sizeof b); close(f); if (n <= 0) exit(1);
		f = open("/h/cmds.txt", O_WRONLY | O_CREAT | O_TRUNC, 0644); write(f, b, n); close(f); if (out()) printf("WRONG copy\n");
		strcpy(nm, "/h/go"); q = nm + 5; *q++ = '0' + k / 10; *q++ = '0' + k % 10; *q = 0; close(open(nm, O_WRONLY | O_CREAT, 0644)); strcpy(nm, "/h/ok"); nm[5] = '0' + k / 10; nm[6] = '0' + k % 10; nm[7] = 0;
		while ((f = open(nm, O_RDONLY)) < 0) nap_us(200000); close(f); if (back()) printf("WRONG copy back\n"); f = open(G "done", O_WRONLY); write(f, "1", 1); close(f); }
}
static struct tg_winsys *open_drm(void) { int f = open("/dev/dri/renderD128", O_RDWR); if (f < 0) { printf("no device\n"); exit(1); } return tg_winsys_drm(f); }
#define WINSYS(v) open_drm()
static struct tg_shader *load(const char *d, const char *n); static int over(const void *p, const struct tg_stats *q);
static int carrier;
#define main scene
#include "../test_draw.c"
#undef main
static struct tg_shader *load(const char *d, const char *n) { static char b[65536], p[64]; strcpy(p, d); strcat(p, "/"); strcat(p, n); strcat(p, ".tgsh"); int f = open(p, O_RDONLY), k = read(f, b, sizeof b); close(f); struct tg_shader *s = k > 0 ? tg_shader_load(cx, b, k) : 0; if (!s) { printf("WRONG shader %s\n", p); exit(1); } return s; }
static int over(const void *p, const struct tg_stats *q) { static char b[2048]; int f = open("/h/fb.raw", O_WRONLY | O_CREAT | O_TRUNC, 0644), k = 0, t; while (k < 2048 * H && (memcpy(b, (const char *)p + k, 2048), t = write(f, b, 2048)) == 2048) k += t; close(f); printf("RESULT scene: drawn through the kernel driver, %u launches, %u pairs, %u passes\n", q->launches, q->pairs, q->passes); kill(carrier, 9); child(carrier); return k != 2048 * H; }
int main(int n, char **v) { carrier = fork(); if (!carrier) carry(); return scene(n, v); }
