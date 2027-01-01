/* SPDX-License-Identifier: MIT */
/* In place of the circuit's sd_port and of the card in the slot (SD_FAKE; sd.sh): the two words behave as those of the circuit do, behind them is a high-capacity card in SPI mode, written from the SD
 * association's simplified specification and not from the driver. It checks what it is given: CRC7 and CRC16, the order of the start, the clock during it, bytes sent while it is not chosen. */
#ifdef FAKE_ON_PC			/* ../test_sd.c: the firmware's reader */
#define pr_err(...) printf(__VA_ARGS__)
#define module_param(...)
#define MODULE_PARM_DESC(...)
#define sd_get fake_get
#define sd_put fake_put
#define SD_SET 0
#define SD_DATA 4
struct tg_sd; struct dentry;
static u8 crc7_be(u8 c, const u8 *p, int n) { while (n--) { c ^= *p++; for (int k = 0; k < 8; k++) c = c & 0x80 ? c << 1 ^ 0x12 : c << 1; } return c; }
static u16 crc_itu_t(u16 c, const u8 *p, int n) { while (n--) { c ^= *p++ << 8; for (int k = 0; k < 8; k++) c = c & 0x8000 ? c << 1 ^ 0x1021 : c << 1; } return c; }
#else
#include <linux/vmalloc.h>
#include <linux/crc7.h>
#include <linux/crc-itu-t.h>
#include <linux/debugfs.h>
#endif

static unsigned int fake_mb = 64, fake_hz = 12500000, fake_flip; module_param(fake_mb, uint, 0444); module_param(fake_hz, uint, 0444);
static unsigned int fake_bus, fake_clock; module_param(fake_bus, uint, 0444); module_param(fake_clock, uint, 0444);		/* the circuit's clock (0: not told); what the driver chose last */
module_param(fake_flip, uint, 0644); MODULE_PARM_DESC(fake_flip, "every so many blocks read, one bit arrives wrong");
static struct {
	u8 *mem; u32 blocks, set, sh, bad, cmds, reads, writes, flips; bool idle, app, ready, crc, multi, taking, wmulti; int asked;
	u8 in[6]; int nin; u8 out[2100]; int at, end; u8 buf[514]; int nb; u32 lba; struct dentry *dir;
} fs;

static void fs_bad(const char *what, u32 v) { fs.bad++; pr_err("fake_sd: BAD %s %x\n", what, v); }
static void fs_out(u8 b) { if (fs.end < sizeof(fs.out)) fs.out[fs.end++] = b; else fs_bad("queue", fs.end); }
static void fs_data(const u8 *p, int n)		/* a block to the reader: some waiting, the token, the bytes, CRC16 */
{
	u16 c = crc_itu_t(0, p, n); int k, at;

	for (k = 0; k < 5; k++)
		fs_out(0xff);
	fs_out(0xfe); at = fs.end;
	for (k = 0; k < n; k++)
		fs_out(p[k]);
	fs_out(c >> 8); fs_out(c);
	if (n == 512 && fake_flip && ++fs.flips % fake_flip == 0)
		fs.out[at + 77] ^= 4;
}
static void fs_block(void)
{
	if (fs.lba >= fs.blocks) {
		fs_out(0x08); fs.multi = false; return;		/* (error token: out of range) */
	}
	fs_data(fs.mem + 512 * fs.lba++, 512); fs.reads++;
}
static void fs_r1(u8 e) { fs_out(0xff); fs_out(0xff); fs_out(e | (fs.idle ? 1 : 0)); }

static void fs_cmd(void)
{
	u8 c = fs.in[0] & 63, r[64] = { 0 }; u32 a = fs.in[1] << 24 | fs.in[2] << 16 | fs.in[3] << 8 | fs.in[4]; bool app = fs.app;

	fs.cmds++; fs.app = false;
	if (c == 12) {					/* stops a reading: what was on its way ends, one byte of no meaning, the answer, busy */
		fs.at = fs.end = 0; fs.multi = false; fs_out(0x5a); fs_r1(0); fs_out(0); fs_out(0); return;
	}
	if (fs.at != fs.end || fs.multi)
		fs_bad("command into data", c);
	fs.at = fs.end = 0;
	if ((fs.crc || c == 0 || c == 8) && (crc7_be(0, fs.in, 5) | 1) != fs.in[5]) {
		fs_bad("CRC7 of command", c); fs_r1(8); return;
	}
	if (app && c == 41) {
		if (++fs.asked >= 3 && a >> 30 & 1) {
			fs.idle = false; fs.ready = true;
		}
		fs_r1(0); return;
	}
	if (app && c == 13) { fs_r1(0); fs_out(0); fs_data(r, 64); return; }
	if (app && c == 51) { r[0] = 2; r[1] = 0x35; r[2] = 0x80; fs_r1(0); fs_data(r, 8); return; }
	if (app && c == 23) { fs_r1(0); return; }
	switch (c) {
	case 0: fs.idle = true; fs.ready = false; fs.crc = false; fs.asked = 0; fs_r1(0); return;
	case 8: fs_r1(0); fs_out(0); fs_out(0); fs_out(a >> 8 & 15); fs_out(a); return;
	case 55: fs.app = true; fs_r1(0); return;
	case 58: fs_r1(0); fs_out(fs.ready ? 0xc0 : 0); fs_out(0xff); fs_out(0x80); fs_out(0); return;
	case 59: fs.crc = a & 1; fs_r1(0); return;
	case 1: fs_r1(4); return;			/* (an SD card started as an MMC) */
	case 5: case 52: fs_r1(4); return;		/* (questions for SDIO) */
	}
	if (!fs.ready) { fs_bad("command before the card is ready", c); fs_r1(4); return; }
	switch (c) {
	case 9: r[0] = 0x40; r[1] = 0x0e; r[3] = 0x32; r[4] = 0x5b; r[5] = 0x59; a = fs.blocks / 1024 - 1; r[7] = a >> 16 & 63; r[8] = a >> 8; r[9] = a; r[10] = 0x7f; r[11] = 0x80; r[12] = 0x0a; r[13] = 0x40;
		r[15] = crc7_be(0, r, 15) | 1; fs_r1(0); fs_data(r, 16); return;
	case 10: memcpy(r, "\x03TGFAKE1\x10\x00\x00\x00\x01\x01\x9c", 15); r[15] = crc7_be(0, r, 15) | 1; fs_r1(0); fs_data(r, 16); return;
	case 13: fs_r1(0); fs_out(0); return;
	case 16: if (a != 512) fs_bad("block length", a); fs_r1(0); return;
	case 6: r[13] = 1; fs_r1(0); fs_data(r, 64); return;
	case 17: case 18: if (a >= fs.blocks) { fs_r1(0x40); return; } fs.lba = a; fs_r1(0); fs.multi = c == 18; fs_block(); return;
	case 24: case 25: if (a >= fs.blocks) { fs_r1(0x40); return; } fs.lba = a; fs_r1(0); fs.taking = true; fs.wmulti = c == 25; fs.nb = -1; return;
	}
	fs_bad("unknown command", c | app << 8); fs_r1(4);
}

static void fs_take(u8 b)				/* the writer's side: a token, 512 bytes and their CRC16, or the end */
{
	int k;

	if (fs.nb < 0) {
		if (b == 0xff)
			return;
		if (b == (fs.wmulti ? 0xfc : 0xfe)) { fs.nb = 0; return; }
		if (b == 0xfd && fs.wmulti) { fs.taking = false; fs_out(0xff); for (k = 0; k < 40; k++) fs_out(0); return; }
		fs_bad("token", b); fs.taking = false; return;
	}
	fs.buf[fs.nb++] = b;
	if (fs.nb < 514)
		return;
	fs.nb = -1; fs.taking = fs.wmulti;
	if (fs.crc && crc_itu_t(0, fs.buf, 512) != (fs.buf[512] << 8 | fs.buf[513])) { fs_bad("CRC16 at block", fs.lba); fs_out(0xeb); return; }
	if (fs.lba >= fs.blocks) { fs_bad("write behind the end", fs.lba); fs_out(0xed); return; }
	memcpy(fs.mem + 512 * fs.lba++, fs.buf, 512); fs.writes++; fs_out(0xe5);
	for (k = 0; k < 300; k++)
		fs_out(0);				/* busy */
}

static u8 fs_byte(u8 mosi)
{
	u8 r = 0xff; bool was_out = false;

	if (!(fs.set & 1)) {
		if (mosi != 0xff)
			fs_bad("byte to a card not chosen", mosi);
		return 0xff;
	}
	if (!fs.ready && (fs.set >> 1 & 3) != 0)
		fs_bad("clock too fast for the start", fs.set);
	if (fs.at != fs.end) {
		r = fs.out[fs.at++]; was_out = true;
		if (fs.at == fs.end) {
			fs.at = fs.end = 0;
			if (fs.multi)
				fs_block();
		}
	}
	if (fs.taking && !fs.nin) {
		if (was_out && mosi != 0xff)
			fs_bad("byte while busy or answering", mosi);
		else if (!was_out)
			fs_take(mosi);
	} else if (fs.nin || (mosi & 0xc0) == 0x40) {
		fs.in[fs.nin++] = mosi;
		if (fs.nin == 6) {
			fs.nin = 0; fs_cmd();
		}
	} else if (mosi != 0xff)
		fs_bad("byte between commands", mosi);
	return r;
}

static void fs_send(u32 v)
{
	int k, n = fs.set & 8 ? 1 : 4; u32 got = fs.set & 8 ? fs.sh : 0;

	if (n == 1)
		got = 0;
	for (k = 0; k < n; k++)
		got |= (u32)fs_byte(v >> 8 * k) << 8 * k;
	fs.sh = got;
}
static u32 sd_get(struct tg_sd *s, u32 a)
{
	u32 v = fs.sh;

	if (a == SD_SET)
		return fs.set | 7 << 8;
	if (fs.set & 16)
		fs_send(~0u);
	return v;
}
static void sd_put(struct tg_sd *s, u32 a, u32 v)
{
	if (a == SD_DATA) {
		fs_send(v); return;
	}
	if (v & 32)
		fs_bad("SPI2 asked for", v);
	if ((fs.set & 1) && !(v & 1) && fs.taking && fs.nb >= 0)
		fs_bad("left in the middle of a block", fs.nb);
	fs.set = v & 63; fake_clock = v >> 1 & 3;
}
#ifdef FAKE_ON_PC
#undef sd_get
#undef sd_put
#undef SD_SET
#undef SD_DATA
#else
static int fake_sd_start(void)
{
	fs.blocks = fake_mb * 2048; fs.mem = vzalloc(fake_mb << 20); if (!fs.mem) return -ENOMEM;
	fs.idle = true; fs.nb = -1; fs.dir = debugfs_create_dir("fake_sd", NULL); debugfs_create_u32("bad", 0444, fs.dir, &fs.bad); debugfs_create_u32("commands", 0444, fs.dir, &fs.cmds);
	debugfs_create_u32("reads", 0444, fs.dir, &fs.reads); debugfs_create_u32("writes", 0444, fs.dir, &fs.writes); return 0;
}
static void fake_sd_stop(void) { debugfs_remove(fs.dir); vfree(fs.mem); }
#endif
