/* SPDX-License-Identifier: MIT */
/* In place of the GPU, inside the driver (TG_FAKE; run.sh): the status word and the registers behave as those of the circuit do, a while after each start there is an interrupt. What a job computes:
 *  - a launch with c[19] = 0x7467666b: dst[i] = src[i] + add for each thread, c[16] = dst, c[17] = add, c[18] = src (byte addresses as shaders have them);
 *  - a pass: the clear colour, all over the frame.
 * With share=1 it computes nothing either: the page of registers is memory that QEMU shares with a program outside (driver/desktop/gpu.cpp), which has the GPU's memory in the same way: struct fk_page.
 * With bridge=1 it computes nothing: a program outside takes the commands and the memory (debugfs tinygpu_fake/), lets the simulated circuit do the work and brings the memory back. */
#include <linux/debugfs.h>
#include <linux/uaccess.h>
#include <linux/random.h>

static bool fake_irq = true, fake_hang, bridge, share; static unsigned int fake_us = 100;
module_param(fake_irq, bool, 0444); module_param(fake_hang, bool, 0644); module_param(bridge, bool, 0444); module_param(share, bool, 0444); module_param(fake_us, uint, 0644);
#define TG_BASE_OK(b) ((b) != 0)
#define FAKE_LOG 65536
struct fk_page { u32 magic, put, done, show, pad[4]; u32 ring[508][2]; };	/* put: register writes so far, each at ring[number % 508]; done: starts that are finished (by the other side) */

static struct {
	spinlock_t lock; struct hrtimer work, frame; struct dentry *dir; struct tg_device *tg;
	u32 reg[32], list, st, show, consts; bool is_list, want;
	char *log; u32 n; wait_queue_head_t wait; u32 jobs, passes, bad, top, size, starts; void __iomem *mem; struct fk_page *page;
} fk;

static irqreturn_t tg_irq(int irq, void *p);

static void fake_bad(const char *what, u32 a) { fk.bad++; pr_err("tinygpu_fake: BAD %s %08x\n", what, a); }
static void __iomem *fake_at(u32 a, u32 bytes, const char *what)	/* a: from the start of the GPU's memory */
{
	if (a > fk.size || bytes > fk.size - a || a & 3) {
		fake_bad(what, a); return NULL;
	}
	fk.top = max(fk.top, a + bytes); return fk.mem + a;
}

static void fake_compute(void)
{
	u32 j, k, y;

	if (fk.is_list) {
		for (j = 0;; j++) {
			u32 d[TG_DESC_WORDS]; void __iomem *p = fake_at(4 * (fk.list + TG_DESC_WORDS * j), sizeof(d), "descriptor"), *dst, *src;

			if (!p || j > 1000)
				break;
			memcpy_fromio(d, p, sizeof(d));
			if (d[7] || !d[1] || d[1] > TG_MAX_LAUNCH || d[2] != fk.tg->pool >> 2 || !(d[0] & 2))
				fake_bad("descriptor's words", d[1]);
			if (d[8 + 3] == 0x7467666b) {
				dst = fake_at(d[8] - TG_SHADER_BASE(fk.size), 4 * d[1], "dst"); src = fake_at(d[8 + 2] - TG_SHADER_BASE(fk.size), 4 * d[1], "src");
				for (k = 0; dst && src && k < d[1]; k++)
					writel_relaxed(readl_relaxed(src + 4 * k) + d[8 + 1], dst + 4 * k);
			}
			fk.jobs++;
			if (d[0] & 1)
				break;
		}
	} else {
		void __iomem *p = fake_at(4 * fk.reg[0x1c], TG_STRIDE * TG_HEIGHT, "frame");

		if (fk.consts != 16)
			fake_bad("number of constants", fk.consts);
		for (y = 0; p && y < TG_HEIGHT; y++)
			memset_io(p + TG_STRIDE * y, fk.reg[0x17] & 0xff, 2 * TG_WIDTH);	/* (the tests' colours have two equal bytes) */
		fk.passes++;
	}
}

static void fake_log(const char *f, u32 a, u32 b) { if (bridge && fk.n < FAKE_LOG - 40) fk.n += sprintf(fk.log + fk.n, f, a, b); }

static void tg_writel(struct tg_device *tg, u32 word, u32 v)
{
	unsigned long flags; bool start = false;

	wmb();
	spin_lock_irqsave(&fk.lock, flags);
	if (fk.page && word != TG_IO_SHOW) {
		u32 k = fk.page->put; fk.page->ring[k % 508][0] = word; fk.page->ring[k % 508][1] = v; smp_wmb(); WRITE_ONCE(fk.page->put, k + 1);
	} else if (fk.page) {
		WRITE_ONCE(fk.page->show, v);
	}
	if (word == TG_IO_SHOW) {
		fk.show = v;
	} else if (fk.st & (TG_ST_BUSY | TG_ST_MEM)) {
		fake_bad("write while busy, word", word);
	} else if (word < 32) {
		if (word == 0) fk.consts = 0;
		if (word == 0x0c) fk.consts++;
		if (word == 1) fake_log(v == 8 ? "" : "i\n", 0, 0);
		fk.reg[word] = v; fake_log("%02x %x\n", word, v);
		if (word == 1 && v == 8) fake_log("i\n", 0, 0);
		start = word == 1 && (v == 8 || !(bridge || share)) && (v == 4 || v == 8);
		fk.is_list = false;
	} else if (word == TG_IO_CTRL(6)) {
		fake_log("p %x\n", v, 0);
	} else if (word == TG_IO_CTRL(7)) {
		fake_log("l %x\ni\n", v, 0); fk.list = v; fk.is_list = start = true; fk.st &= ~TG_ST_DONE;
	} else if (word != TG_IO_CTRL(0)) {
		fake_bad("register", word);
	}
	if (start) {
		fk.st |= TG_ST_BUSY;
		if (share) { fk.starts++; hrtimer_start(&fk.work, ns_to_ktime(50000), HRTIMER_MODE_REL); }
		else if (bridge) { fk.want = true; wake_up_all(&fk.wait); }
		else if (!fake_hang) hrtimer_start(&fk.work, ns_to_ktime(1000ull * (fake_us + get_random_u32_below(fake_us + 1))), HRTIMER_MODE_REL);
	}
	spin_unlock_irqrestore(&fk.lock, flags);
}

static u32 tg_readl(struct tg_device *tg) { return READ_ONCE(fk.st); }

static enum hrtimer_restart fake_work(struct hrtimer *t)
{
	unsigned long flags;

	if (share && READ_ONCE(fk.page->done) != READ_ONCE(fk.starts)) {
		hrtimer_forward_now(t, ns_to_ktime(100000)); return HRTIMER_RESTART;
	}
	smp_rmb();
	spin_lock_irqsave(&fk.lock, flags);
	if (share)
		;
	else if (fk.is_list || fk.reg[1] == 8)
		fake_compute();
	fk.st = (fk.st & ~TG_ST_BUSY) | (fk.is_list ? TG_ST_DONE : 0);
	spin_unlock_irqrestore(&fk.lock, flags);
	if (fake_irq)
		tg_irq(0, fk.tg);
	return HRTIMER_NORESTART;
}

static enum hrtimer_restart fake_frame(struct hrtimer *t)
{
	unsigned long flags;

	spin_lock_irqsave(&fk.lock, flags); fk.st ^= TG_ST_FIELD; spin_unlock_irqrestore(&fk.lock, flags);
	if (fake_irq)
		tg_irq(0, fk.tg);
	hrtimer_forward_now(t, TG_FRAME); return HRTIMER_RESTART;
}

/* ---- the way out */
static ssize_t fk_cmds(struct file *f, char __user *u, size_t n, loff_t *at)	/* waits for work; a read gives all of it */
{
	int r = wait_event_interruptible(fk.wait, READ_ONCE(fk.want));

	if (r)
		return r;
	if (n < fk.n || copy_to_user(u, fk.log, fk.n))
		return -EFAULT;
	WRITE_ONCE(fk.want, false); return fk.n;
}
static ssize_t fk_done(struct file *f, const char __user *u, size_t n, loff_t *at)
{
	unsigned long flags;

	spin_lock_irqsave(&fk.lock, flags);
	fk.n = 0; fk.st = (fk.st & ~TG_ST_BUSY) | (fk.is_list ? TG_ST_DONE : 0);
	spin_unlock_irqrestore(&fk.lock, flags);
	local_irq_save(flags); tg_irq(0, fk.tg); local_irq_restore(flags); return n;
}
static ssize_t fk_mem(struct file *f, char __user *u, size_t n, loff_t *at) { static char b[4096]; if (*at >= fk.size) return 0; n = min_t(size_t, min_t(size_t, n, sizeof(b)), fk.size - *at); memcpy_fromio(b, fk.mem + *at, n); if (copy_to_user(u, b, n)) return -EFAULT; *at += n; return n; }
static ssize_t fk_memw(struct file *f, const char __user *u, size_t n, loff_t *at) { static char b[4096]; if (*at >= fk.size) return -ENOSPC; n = min_t(size_t, min_t(size_t, n, sizeof(b)), fk.size - *at); if (copy_from_user(b, u, n)) return -EFAULT; memcpy_toio(fk.mem + *at, b, n); *at += n; return n; }
static const struct file_operations fk_cmds_f = { .owner = THIS_MODULE, .read = fk_cmds }, fk_done_f = { .owner = THIS_MODULE, .write = fk_done }, fk_mem_f = { .owner = THIS_MODULE, .read = fk_mem, .write = fk_memw, .llseek = default_llseek };

static void tg_fake_stop(void *p) { debugfs_remove(fk.dir); hrtimer_cancel(&fk.frame); hrtimer_cancel(&fk.work); kvfree(fk.log); iounmap(fk.mem); if (fk.page) memunmap(fk.page); }
static int tg_fake_start(struct tg_device *tg)
{
	memset(&fk, 0, sizeof(fk)); fk.tg = tg; spin_lock_init(&fk.lock); init_waitqueue_head(&fk.wait); fk.log = kvmalloc(FAKE_LOG, GFP_KERNEL);
	fk.size = tg->pool + TG_REGION + TG_DESC; fk.mem = ioremap_wc(tg->base, fk.size);
	if (!fk.log || !fk.mem)
		return -ENOMEM;
	if (share) {
		struct resource *q = platform_get_resource(to_platform_device(tg->drm.dev), IORESOURCE_MEM, 0);

		fk.page = q ? memremap(q->start, sizeof(*fk.page), MEMREMAP_WB) : NULL;
		if (!fk.page)
			return -ENOMEM;
		memset(fk.page, 0, sizeof(*fk.page)); smp_wmb(); WRITE_ONCE(fk.page->magic, 0x74677075);
	}
	hrtimer_init(&fk.work, CLOCK_MONOTONIC, HRTIMER_MODE_REL); fk.work.function = fake_work; hrtimer_init(&fk.frame, CLOCK_MONOTONIC, HRTIMER_MODE_REL); fk.frame.function = fake_frame;
	fk.dir = debugfs_create_dir("tinygpu_fake", NULL); debugfs_create_file("cmds", 0400, fk.dir, NULL, &fk_cmds_f); debugfs_create_file("done", 0200, fk.dir, NULL, &fk_done_f); debugfs_create_file("mem", 0600, fk.dir, NULL, &fk_mem_f);
	debugfs_create_u32("show", 0400, fk.dir, &fk.show); debugfs_create_u32("launches", 0400, fk.dir, &fk.jobs); debugfs_create_u32("passes", 0400, fk.dir, &fk.passes); debugfs_create_u32("top", 0400, fk.dir, &fk.top); debugfs_create_u32("bad", 0400, fk.dir, &fk.bad);
	hrtimer_start(&fk.frame, TG_FRAME, HRTIMER_MODE_REL);
	return devm_add_action_or_reset(tg->drm.dev, tg_fake_stop, tg);
}
