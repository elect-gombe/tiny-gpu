/* SPDX-License-Identifier: MIT */
/* The first program of the test's Linux: /h is a folder of the PC; /h/args: a line with the module's parameters, then a line for each program to run.
 * /h/dma: the shared DMA's driver (tgdma.ko) is there too; its first character: '<': loaded before the GPU's, '>': after it; then its parameters */
#include <linux/reboot.h>
static char b[4096]; static char *av[16];
static int sh(char *l) { int n = 0, p; for (char *q = l; *q && n < 15;) { while (*q == ' ') *q++ = 0; if (*q) av[n++] = q; while (*q && *q != ' ') q++; } av[n] = 0; if (!n) return 0; p = fork(); if (!p) { execve(av[0], av, environ); printf("cannot run %s\n", av[0]); exit(127); } return child(p); }
static void put(const char *f, const char *s) { int fd = open(f, O_WRONLY); if (fd >= 0) { write(fd, s, strlen(s)); close(fd); } }
static void leaks(void) { int fd, n; put("/sys/kernel/debug/kmemleak", "scan"); nap_us(6000000); put("/sys/kernel/debug/kmemleak", "scan"); fd = open("/sys/kernel/debug/kmemleak", O_RDONLY); printf("LEAKS:\n"); while (fd >= 0 && (n = read(fd, b, sizeof b)) > 0) write(1, b, n); printf("LEAKS END\n"); }
static char dma[256], first[] = "/h/t_drv nocopy";
static void ins(const char *f, char *par) { int fd = open(f, O_RDONLY), n = my_syscall3(__NR_finit_module, fd, par, 0); close(fd); printf("INSMOD %s %s: %d\n", f, par, n); }
int main(void)
{
	int fd, n; char *l, *e; static char a[4096];
	mkdir("/proc", 0755); mkdir("/sys", 0755); mkdir("/dev", 0755); mkdir("/h", 0755);
	mount("p", "/proc", "proc", 0, 0); mount("s", "/sys", "sysfs", 0, 0); mount("d", "/dev", "devtmpfs", 0, 0); mount("g", "/sys/kernel/debug", "debugfs", 0, 0);
	fd = open("/dev/console", O_RDWR); dup2(fd, 0); dup2(fd, 1); dup2(fd, 2);
	if (mount("h", "/h", "9p", 0, "trans=virtio,version=9p2000.L,msize=262144")) printf("no /h: %d\n", errno);
	fd = open("/h/args", O_RDONLY); n = read(fd, a, sizeof a - 1); close(fd); a[n > 0 ? n : 0] = 0;
	for (e = a; *e && *e != '\n'; e++) ; if (*e) *e++ = 0;
	fd = open("/h/dma", O_RDONLY); if (fd >= 0) { n = read(fd, dma, sizeof dma - 1); dma[n > 0 ? n : 0] = 0; for (l = dma; *l && *l != '\n'; l++) ; *l = 0; close(fd); }
	if (*dma == '<') ins("/h/tgdma.ko", dma + 1);
	ins("/h/tinygpu.ko", a);
	if (*dma == '>') { sh(first); ins("/h/tgdma.ko", dma + 1); }
	for (l = e; *l; l = e) { for (e = l; *e && *e != '\n'; e++) ; if (*e) *e++ = 0; if (*l) { static char c[256]; int k = 0; for (; l[k] && k < 255; k++) c[k] = l[k]; c[k] = 0; printf("RUN %s\n", c); n = sh(l); printf("EXIT %d of %s\n", n, c); } }
	if (*dma) { n = my_syscall2(__NR_delete_module, "tgdma", 0x800); printf("RMMOD tgdma while it is used: %d\n", n); }
	n = my_syscall2(__NR_delete_module, "tinygpu", 0x800 /* O_NONBLOCK */); printf("RMMOD: %d\n", n);
	if (*dma) { n = my_syscall2(__NR_delete_module, "tgdma", 0x800); printf("RMMOD tgdma: %d\n", n); }
	leaks(); printf("ALL OVER\n"); reboot(LINUX_REBOOT_CMD_POWER_OFF); return 0;
}
