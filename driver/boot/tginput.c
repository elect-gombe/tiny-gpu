/* SPDX-License-Identifier: MIT */
/* tginput TTY [SHELL]: mouse and keyboard over the board's serial line, beside the shell on it. The PC's side is remote.cs.
 * A piece of input: 0x1e, a letter, bytes of 6 bits each (| 0x80), the sum of the letter and those bytes (6 bits, | 0x80). Everything else is typed into the shell. Never 0x1d: the firmware takes that one.
 *   m: the pointer, x and y of 15 bits (x first, high bits first, 5 bytes); b: buttons held (1 left, 2 right, 4 middle); w: the wheel, 1 up, 2 down; k: a key, Linux's code (2 bytes) and 1 down, 0 up; r: nothing is held any more
 * The two devices are made by uinput. There is no udevd here: what it would say about them is written into its place, libinput reads it from there. */
#include <errno.h>
#include <fcntl.h>
#include <linux/uinput.h>
#include <poll.h>
#include <pty.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <termios.h>
#include <unistd.h>
#include <dirent.h>

static int mouse = -1, keys = -1; static unsigned held; static unsigned char down[KEY_MAX + 1];
static const int button[3] = { BTN_LEFT, BTN_RIGHT, BTN_MIDDLE };

static void tell_udev(int fd, const char *kind)
{
	char name[64], path[400], line[64]; DIR *d; struct dirent *e; FILE *f; int i;

	if (ioctl(fd, UI_GET_SYSNAME(sizeof(name)), name) < 0)
		return;
	mkdir("/run/udev", 0755); mkdir("/run/udev/data", 0755);
	for (i = 0; i < 50; i++) {
		snprintf(path, sizeof(path), "/sys/devices/virtual/input/%s", name); d = opendir(path);
		while (d && (e = readdir(d)))
			if (!strncmp(e->d_name, "event", 5)) {
				snprintf(path, sizeof(path), "/sys/devices/virtual/input/%s/%s/dev", name, e->d_name); f = fopen(path, "r");
				if (!f || !fgets(line, sizeof(line), f))
					break;
				fclose(f); line[strcspn(line, "\n")] = 0; snprintf(path, sizeof(path), "/run/udev/data/c%s", line); f = fopen(path, "w");
				if (f) {
					fprintf(f, "I:1\nE:ID_INPUT=1\nE:ID_INPUT_%s=1\n%sV:1\n", kind, kind[0] == 'K' ? "E:ID_INPUT_KEY=1\n" : ""); fclose(f);
				}
				closedir(d); return;
			}
		if (d)
			closedir(d);
		usleep(20000);
	}
}
static int make(const char *name, int is_mouse)
{
	struct uinput_setup s = { .id = { .bustype = BUS_VIRTUAL, .vendor = 0x7467, .product = 1 + is_mouse } }; struct uinput_abs_setup a = { .absinfo = { .maximum = 32767 } }; int fd = open("/dev/uinput", O_WRONLY | O_NONBLOCK | O_CLOEXEC), k;

	if (fd < 0) {
		perror("/dev/uinput"); return -1;
	}
	strcpy(s.name, name); ioctl(fd, UI_SET_EVBIT, EV_KEY);
	if (is_mouse) {
		for (k = 0; k < 3; k++)
			ioctl(fd, UI_SET_KEYBIT, button[k]);
		ioctl(fd, UI_SET_EVBIT, EV_REL); ioctl(fd, UI_SET_RELBIT, REL_WHEEL); ioctl(fd, UI_SET_EVBIT, EV_ABS);
		a.code = ABS_X; ioctl(fd, UI_ABS_SETUP, &a); a.code = ABS_Y; ioctl(fd, UI_ABS_SETUP, &a);
	} else
		for (k = 1; k < 248; k++)
			ioctl(fd, UI_SET_KEYBIT, k);
	if (ioctl(fd, UI_DEV_SETUP, &s) < 0 || ioctl(fd, UI_DEV_CREATE) < 0) {
		perror(name); close(fd); return -1;
	}
	tell_udev(fd, is_mouse ? "MOUSE" : "KEYBOARD"); return fd;
}
static void put(int fd, int type, int code, int value)
{
	struct input_event e = { .type = type, .code = code, .value = value };

	if (fd >= 0 && write(fd, &e, sizeof(e)) < 0 && errno != EAGAIN)
		perror("uinput");
}
static void sync_(int fd) { put(fd, EV_SYN, SYN_REPORT, 0); }
static void buttons(unsigned b)
{
	int k;

	for (k = 0; k < 3; k++)
		if ((b ^ held) >> k & 1)
			put(mouse, EV_KEY, button[k], b >> k & 1);
	if (b != held)
		sync_(mouse);
	held = b;
}
static void act(int c, const unsigned char *p)
{
	int k; unsigned v = 0;

	switch (c) {
	case 'm': for (k = 0; k < 5; k++) v = v << 6 | p[k]; put(mouse, EV_ABS, ABS_X, v >> 15 & 32767); put(mouse, EV_ABS, ABS_Y, v & 32767); sync_(mouse); break;
	case 'b': buttons(p[0] & 7); break;
	case 'w': put(mouse, EV_REL, REL_WHEEL, p[0] == 1 ? 1 : -1); sync_(mouse); break;
	case 'k': k = p[0] << 6 | p[1]; if (k > 0 && k < 248 && down[k] != p[2]) { down[k] = p[2]; put(keys, EV_KEY, k, p[2] & 1); sync_(keys); } break;
	case 'r': buttons(0); for (k = 0; k < 248; k++) if (down[k]) { down[k] = 0; put(keys, EV_KEY, k, 0); } sync_(keys); break;
	}
}
static void all(int fd, const unsigned char *b, int n)
{
	int k;

	while (n > 0 && ((k = write(fd, b, n)) > 0 || errno == EINTR))
		if (k > 0) {
			b += k; n -= k;
		}
}
static int bytes_of(int c) { switch (c) { case 'm': return 5; case 'b': case 'w': return 1; case 'k': return 3; case 'r': return 0; } return -1; }

int main(int argc, char **argv)
{
	int tty, pt, n, i, st = 0, need = 0, got = 0, c = 0; unsigned sum = 0; unsigned char b[512], t[512], p[8]; struct termios raw, was; pid_t sh; struct winsize ws = { .ws_row = 24, .ws_col = 200 };

	if (argc < 2 || (tty = open(argv[1], O_RDWR | O_NOCTTY | O_CLOEXEC)) < 0) {
		fprintf(stderr, "tginput TTY [SHELL]\n"); return 1;
	}
	mouse = make("tiny-gpu serial mouse", 1); keys = make("tiny-gpu serial keyboard", 0);
	tcgetattr(tty, &was); raw = was; cfmakeraw(&raw); raw.c_cc[VMIN] = 1; raw.c_cc[VTIME] = 0; tcsetattr(tty, TCSANOW, &raw);
	sh = forkpty(&pt, NULL, NULL, &ws);
	if (sh == 0) {
		execlp(argc > 2 ? argv[2] : "sh", argc > 2 ? argv[2] : "sh", (char *)NULL); _exit(127);
	}
	fcntl(pt, F_SETFD, FD_CLOEXEC); signal(SIGPIPE, SIG_IGN);
	for (;;) {
		struct pollfd f[2] = { { tty, POLLIN, 0 }, { pt, POLLIN, 0 } }; int m = 0;

		if (sh < 0 || (poll(f, 2, -1) < 0 && errno != EINTR))
			break;
		if (f[1].revents) {
			n = read(pt, b, sizeof(b));
			if (n <= 0)
				break;					/* (the shell has ended) */
			all(tty, b, n);
		}
		if (!(f[0].revents & POLLIN))
			continue;
		n = read(tty, b, sizeof(b));
		for (i = 0; i < n; i++) {
			if (b[i] == 0x1e) { st = 1; continue; }
			if (st == 0) { t[m++] = b[i]; continue; }
			if (st == 1) { c = b[i]; need = bytes_of(c); sum = c; got = 0; st = need < 0 ? 0 : 2; continue; }
			if (!(b[i] & 0x80)) { st = 0; t[m++] = b[i]; continue; }		/* (a piece was cut off) */
			if (got < need) { p[got++] = b[i] & 63; sum += b[i] & 63; continue; }
			if ((sum & 63) == (b[i] & 63u))
				act(c, p);
			st = 0;
		}
		all(pt, t, m);
	}
	act('r', p); tcsetattr(tty, TCSANOW, &was); waitpid(sh, NULL, WNOHANG); return 0;
}
