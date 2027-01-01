// SPDX-License-Identifier: MIT
/* The shared DMA of the circuit (tg_dma.sv): channel 0 for the SD card (with sd_host.sv), channel 1 copies in the memory, fills it and merges pictures. Records: ../common/tg_dma.h.
 * > The marks first: circuits without it answer at its addresses with the GPU's registers.
 * > The data cache: this CPU's fence for devices writes it back and empties it. Before the start, for what is read (and so that nothing dirty lies over what is written); after the end again, for the CPU
 *   fetches ahead unasked. Between the end and that fence STAT is read once: it empties the lines behind the cache, too. The second level looks after itself.
 *   Nobody else may write to the lines (32 bytes) at the edges of a target meanwhile.
 * > An interrupt can get lost at this chip's PLIC. So whoever waits looks by itself now and then (look_ms). */
#include <linux/module.h>
#include <linux/of.h>
#include <linux/platform_device.h>
#include <linux/interrupt.h>
#include <linux/mutex.h>
#include <linux/spinlock.h>
#include <linux/wait.h>
#include <linux/delay.h>
#include <linux/mm.h>
#include <linux/ktime.h>
#include <linux/io.h>
#include "tinygpu_dma.h"

#define D_HEAD 0
#define D_STAT 4
#define D_DONE 8
#define ST_BUSY 1u
#define ST_BAD 2u		/* an address or a kind */
#define ST_CARD 4u
#define ST_STOPPED 8u
#define HAS_DMA (1u << 16)	/* in the word of marks and interrupts */
#define HAS_MERGE (1u << 18)
#define HAS_SPLIT (1u << 19)
#define ASKS(c) (4u << (c))
#define RECORDS (PAGE_SIZE / sizeof(struct tg_dma_rec))

static unsigned int look_ms = 10; module_param(look_ms, uint, 0644); MODULE_PARM_DESC(look_ms, "who waits looks so often without an interrupt");
static unsigned int lost, stops; module_param(lost, uint, 0444); module_param(stops, uint, 0444); MODULE_PARM_DESC(lost, "ends that were seen without their interrupt");
static unsigned int test; module_param(test, uint, 0444); MODULE_PARM_DESC(test, "so many random jobs when the driver starts, each compared with the CPU's");

struct tg_dma {
	struct device *dev; void __iomem *r, *word; u32 has; bool tells, half, split;
	struct tg_chan { struct mutex lock; struct tg_dma_list list; wait_queue_head_t wait; bool asked; u32 before; unsigned long begun; spinlock_t tell_lock; void (*tell)(void *p); void *who; } ch[2];
};
static struct tg_dma *the_dma;

#ifdef DMA_FAKE
#include "../test/linux/fake_dma_hw.h"
#else
static u32 rd(struct tg_dma *t, int c, u32 a) { return readl(t->r + 0x20 * c + a); }
static void wr(struct tg_dma *t, int c, u32 a, u32 v) { writel(v, t->r + 0x20 * c + a); }
static u32 word_rd(struct tg_dma *t) { return readl(t->word); }
static void word_wr(struct tg_dma *t, u32 v) { writel(v, t->word); }
#endif

static void whole_cache(void)
{
#ifdef CONFIG_RISCV
	__asm__ __volatile__ ("fence iorw, iorw" : : : "memory");
#else
	mb();
#endif
}

static irqreturn_t dma_irq(int irq, void *p)		/* the line is the card's side's, too */
{
	struct tg_dma *t = p; u32 v = word_rd(t) & (ASKS(0) | ASKS(1)); int c; unsigned long f;

	if (!v)
		return IRQ_NONE;
	word_wr(t, v);
	for (c = 0; c < 2; c++) if (v & ASKS(c)) {
		struct tg_chan *h = &t->ch[c];

		WRITE_ONCE(h->asked, true); wake_up_all(&h->wait);
		spin_lock_irqsave(&h->tell_lock, f);
		if (h->tell)
			h->tell(h->who);
		spin_unlock_irqrestore(&h->tell_lock, f);
	}
	return IRQ_HANDLED;
}

struct tg_dma *tg_dma_get(void) { return smp_load_acquire(&the_dma); }
EXPORT_SYMBOL_GPL(tg_dma_get);
bool tg_dma_can_merge(struct tg_dma *t) { return t->has & HAS_MERGE; }
EXPORT_SYMBOL_GPL(tg_dma_can_merge);
bool tg_dma_can_half(struct tg_dma *t) { return t->half; }
EXPORT_SYMBOL_GPL(tg_dma_can_half);
bool tg_dma_can_split(struct tg_dma *t) { return t->split; }
EXPORT_SYMBOL_GPL(tg_dma_can_split);

struct tg_dma_list *tg_dma_lock(struct tg_dma *t, int c)
{
	mutex_lock(&t->ch[c].lock); t->ch[c].list.n = 0; t->ch[c].list.split = t->split; return &t->ch[c].list;
}
EXPORT_SYMBOL_GPL(tg_dma_lock);
void tg_dma_unlock(struct tg_dma *t, int c) { mutex_unlock(&t->ch[c].lock); }
EXPORT_SYMBOL_GPL(tg_dma_unlock);

int tg_dma_start(struct tg_dma *t, int c)
{
	struct tg_chan *h = &t->ch[c];

	lockdep_assert_held(&h->lock);
	if (!h->list.n)
		return -EINVAL;
	if (rd(t, c, D_STAT) & ST_BUSY)
		return -EBUSY;			/* (one that did not stop) */
	h->before = rd(t, c, D_DONE); WRITE_ONCE(h->asked, false); word_wr(t, ASKS(c));
	whole_cache(); wr(t, c, D_HEAD, h->list.at); return 0;
}
EXPORT_SYMBOL_GPL(tg_dma_start);

static int dma_say(struct tg_dma *t, int c, int e, u32 st, u32 done, u32 of)
{
	if (e == -EPIPE)		/* (the card's driver knows better what that was, and says it) */
		dev_dbg(t->dev, "channel %d: the card's side had an error, %u of %u records done\n", c, done, of);
	else
		dev_err(t->dev, "channel %d: status %x, %u of %u records done, stopped at %x\n", c, st, done, of, rd(t, c, D_HEAD));
	return e;
}

int tg_dma_finish(struct tg_dma *t, int c, u32 ms)
{
	struct tg_chan *h = &t->ch[c]; unsigned long end = jiffies + msecs_to_jiffies(ms) + 1; u32 st, n; bool late = false, told;

	for (;;) {
		told = wait_event_timeout(h->wait, READ_ONCE(h->asked), msecs_to_jiffies(READ_ONCE(look_ms)) + 1); WRITE_ONCE(h->asked, false);
		st = rd(t, c, D_STAT);
		if (!(st & ST_BUSY))
			break;
		if (time_after(jiffies, end)) {
			if (late)
				break;
			late = true; stops++; end = jiffies + msecs_to_jiffies(50) + 1; wr(t, c, D_STAT, 1);	/* it stops when what it asked the memory for is over */
		}
	}
	if (!told)
		lost++;
	n = rd(t, c, D_DONE) - h->before; whole_cache();
	if (!st && n == h->list.n)
		return 0;
	return dma_say(t, c, late ? -ETIMEDOUT : st & ST_CARD ? -EPIPE : -EIO, st, n, h->list.n);
}
EXPORT_SYMBOL_GPL(tg_dma_finish);

/* ---- without sleeping (tinygpu_dma.h) */

static void now_tell(struct tg_chan *h, void (*tell)(void *), void *p)
{
	unsigned long f;

	spin_lock_irqsave(&h->tell_lock, f); h->tell = tell; h->who = p; spin_unlock_irqrestore(&h->tell_lock, f);
}
static bool now_tells(struct tg_dma *t) { return t->tells; }
static void now_lock(struct tg_dma *t, int c, void (*tell)(void *), void *p) { tg_dma_lock(t, c); now_tell(&t->ch[c], tell, p); }
static void now_unlock(struct tg_dma *t, int c) { now_tell(&t->ch[c], NULL, NULL); tg_dma_unlock(t, c); }

static int now_start(struct tg_dma *t, int c, u32 at)
{
	struct tg_chan *h = &t->ch[c];

	if (rd(t, c, D_STAT) & ST_BUSY)
		return -EBUSY;
	h->before = rd(t, c, D_DONE); h->begun = jiffies; WRITE_ONCE(h->asked, false); word_wr(t, ASKS(c));
	wr(t, c, D_HEAD, at); return 0;
}

static int now_look(struct tg_dma *t, int c, u32 records)
{
	struct tg_chan *h = &t->ch[c]; u32 st = rd(t, c, D_STAT), n;

	if (st & ST_BUSY)
		return 0;
	n = rd(t, c, D_DONE) - h->before;
	if (!st && n == records)
		return 1;
	/* Right after the start STAT may still be that of the time before: an error is believed when its interrupt has come (each end has one), or after a while */
	if (!READ_ONCE(h->asked) && time_before(jiffies, h->begun + msecs_to_jiffies(10) + 1))
		return 0;
	return dma_say(t, c, st & ST_CARD ? -EPIPE : -EIO, st, n, records);
}

static int now_stop(struct tg_dma *t, int c)
{
	int k;

	if (rd(t, c, D_STAT) & ST_BUSY) {
		stops++; wr(t, c, D_STAT, 1);
	}
	for (k = 0; rd(t, c, D_STAT) & ST_BUSY; k++) {		/* (what it asked the memory for has to be over) */
		if (k == 200)
			return -EBUSY;
		usleep_range(300, 600);		/* (not more often: each look may hold the bus for 0.1 ms while the GPU works) */
	}
	return 0;
}

const struct tg_dma_now tg_dma_now = { .get = tg_dma_get, .can_merge = tg_dma_can_merge, .can_half = tg_dma_can_half, .can_split = tg_dma_can_split, .tells = now_tells, .lock = now_lock, .unlock = now_unlock, .start = now_start, .look = now_look, .stop = now_stop };
EXPORT_SYMBOL_GPL(tg_dma_now);

/* ---- the test: 2 MB, the first half read, the second written */

static u32 swapped(u32 v) { return (v & 0xff00ff00) | (v >> 16 & 255) | (v & 255) << 16; }
static void by_cpu(const struct tg_dma_rect *q, u8 *b, u8 *w, u32 base)
{
	u32 k = q->kind & 15, y, x, v;

	for (y = 0; y < q->rows; y++) {
		u8 *d = w + (q->dst - base) + y * q->dst_pitch, *s = b + (q->src - base) + y * q->src_pitch, *o = b + (q->second - base) + y * q->second_pitch;

		for (x = 0; x < (k == DMA_MERGE ? q->row / 2 : q->row); x += (k == DMA_COPY && !(q->kind & DMA_SWAP)) || k == DMA_MERGE ? 2 : 4) {
			if (k == DMA_FILL)
				*(u32 *)(d + x) = q->second;
			else if (k == DMA_MERGE) {
				v = *(u16 *)(s + x) | *(u16 *)(o + x) << 16; *(u32 *)(d + 2 * x) = q->kind & DMA_SWAP ? swapped(v) : v;
			} else if (k == DMA_SPLIT) {
				v = *(u32 *)(s + x); v = q->kind & DMA_SWAP ? swapped(v) : v; *(u16 *)(d + x / 2) = v; *(u16 *)(w + (q->second - base) + y * q->dst_pitch + x / 2) = v >> 16;
			} else if (k == DMA_HALF) {
				v = *(u32 *)(s + x); v = q->kind & DMA_SWAP ? swapped(v) : v; *(u16 *)(d + x / 2) = q->kind & DMA_UPPER ? v >> 16 : v;
			} else if (q->kind & DMA_SWAP)
				*(u32 *)(d + x) = swapped(*(u32 *)(s + x));
			else
				*(u16 *)(d + x) = *(u16 *)(s + x);
		}
	}
}
static u32 seed = 1; static u32 any(u32 n) { seed ^= seed << 13; seed ^= seed >> 17; seed ^= seed << 5; return seed % n; }
static void dma_test(struct tg_dma *t, u32 rounds)
{
	const u32 mb = 1u << 20; const int order = get_order(2 * mb); struct page *pb = alloc_pages(GFP_KERNEL, order), *pw = alloc_pages(GFP_KERNEL, order); u8 *b, *w; u32 base, i, r, bad = 0, fail = 0, us[2]; u64 a; struct tg_dma_list *l;

	if (!pb || !pw)
		goto out;
	b = page_address(pb); w = page_address(pw); base = page_to_phys(pb);
	for (i = 0; i < 2 * mb; i += 4)
		*(u32 *)(b + i) = any(~0u);
	memcpy(w, b, 2 * mb);
	for (r = 0; r < rounds && bad < 5 && fail < 5; r++) {
		int jobs = 1 + any(5), j;

		l = tg_dma_lock(t, TG_DMA_COPY);
		for (j = 0; j < jobs; j++) {
			struct tg_dma_rect q = { .kind = any(t->half ? 5 : tg_dma_can_merge(t) ? 3 : 2) }; u32 u = 2, k, half, du; bool small;

			if (q.kind >= 3)
				q.kind = q.kind == 3 ? DMA_HALF : DMA_SPLIT;
			k = q.kind; small = k == DMA_HALF || k == DMA_SPLIT;
			if (k != DMA_FILL && tg_dma_can_merge(t) && any(2))
				q.kind |= DMA_SWAP;
			if (q.kind != DMA_COPY)
				u = 4;
			du = small ? 2 : u;
			if (k == DMA_HALF && any(2))
				q.kind |= DMA_UPPER;
			q.row = u * (1 + any(300)); q.rows = 1 + any(120); half = k == DMA_MERGE ? q.row / 2 : q.row; q.src_pitch = half + (k == DMA_MERGE ? 2 : u) * any(40); q.second_pitch = half + 2 * any(40); q.dst_pitch = (small ? q.row / 2 : q.row) + du * any(40);
			q.src = base + (k == DMA_MERGE ? 2 : u) * any(mb / 8); q.second = k == DMA_FILL ? any(~0u) : base + 2 * any(mb / 4); q.dst = base + mb + du * any(mb / 2 / du);
			if (k == DMA_SPLIT) {		/* (the other one behind it: its rows and 120 * 680 bytes fit) */
				q.second = q.dst + q.rows * q.dst_pitch + 2 * any(500); q.second_pitch = 0;
				if (any(2))
					swap(q.dst, q.second);
			}
			if (!tg_dma_add(l, &q))
				by_cpu(&q, b, w, base);
			else
				fail++;
		}
		if (tg_dma_start(t, TG_DMA_COPY) || tg_dma_finish(t, TG_DMA_COPY, 500)) {
			fail++; memcpy(w, b, 2 * mb);		/* (what was done of it is unknown) */
		}
		tg_dma_unlock(t, TG_DMA_COPY);
		if (memcmp(b, w, 2 * mb)) {
			for (i = 0; b[i] == w[i]; i++)
				;
			dev_err(t->dev, "test %u: unlike from byte %x on\n", r, i); bad++; memcpy(w, b, 2 * mb);
		}
	}
	whole_cache(); a = ktime_get_ns(); memcpy(b + mb, b, mb); whole_cache(); us[0] = div_u64(ktime_get_ns() - a, 1000);
	l = tg_dma_lock(t, TG_DMA_COPY); tg_dma_add_line(l, base + mb, base, mb); a = ktime_get_ns();
	if (tg_dma_start(t, TG_DMA_COPY) || tg_dma_finish(t, TG_DMA_COPY, 500))
		fail++;
	us[1] = div_u64(ktime_get_ns() - a, 1000); tg_dma_unlock(t, TG_DMA_COPY);
	dev_info(t->dev, "test: %u rounds, %u unlike, %u failed, %u interrupts lost; 1 MB: %u us by the CPU, %u us by the DMA\n", r, bad, fail, lost, us[0], us[1]);
	if (rd(t, TG_DMA_COPY, D_STAT) & ST_BUSY) {
		dev_err(t->dev, "it does not stop: the test's memory stays taken\n"); return;
	}
out:	if (pb)
		__free_pages(pb, order);
	if (pw)
		__free_pages(pw, order);
}

/* Halves have the merge's mark, but a circuit may be without them: then a try ends with ST_BAD. (A split has a mark of its own, and the same numbers as result.) The list's page has room for it: its last two lines of 32 bytes */
static bool dma_try(struct tg_dma *t, bool split)
{
	const int c = TG_DMA_COPY; struct tg_dma_list *l = tg_dma_lock(t, c); u8 *page = (u8 *)l->r; u32 *s = (u32 *)(page + PAGE_SIZE - 64), at = l->at + PAGE_SIZE - 64, j, k, st; u16 *d = (u16 *)(s + 8); bool right = true, ok = false;

	for (j = 0; j < 8; j++) {
		s[j] = 0x12345678 + 0x01020304 * j; d[j] = d[8 + j] = 0;
	}
	l->split = split;
	if (split)
		tg_dma_add(l, &(struct tg_dma_rect) { .kind = DMA_SPLIT, .src = at, .dst = at + 32, .second = at + 48, .row = 32, .rows = 1, .src_pitch = 32, .dst_pitch = 16 });
	for (k = 0; k < 2 && !split; k++)
		tg_dma_add(l, &(struct tg_dma_rect) { .kind = DMA_HALF | (k ? DMA_UPPER : 0), .src = at, .dst = at + 32 + 16 * k, .row = 32, .rows = 1, .src_pitch = 32, .dst_pitch = 16 });
	if (!tg_dma_start(t, c)) {
		for (j = 0; rd(t, c, D_STAT) & ST_BUSY && j < 200; j++)
			usleep_range(100, 300);
		k = rd(t, c, D_DONE) - t->ch[c].before; st = rd(t, c, D_STAT); whole_cache();
		if (st & ST_BUSY && now_stop(t, c))
			dev_err(t->dev, "a small job does not end\n");
		for (j = 0; j < 8; j++)
			right = right && d[j] == (u16)s[j] && d[8 + j] == s[j] >> 16;
		ok = !st && k == l->n && right;
		if (!ok && (split || !(st & ST_BAD)))
			dev_warn(t->dev, "%s do not work: status %x, %u records done, the numbers are %s\n", split ? "splits" : "halves", st, k, right ? "right" : "wrong");
	} else {
		dev_warn(t->dev, "%s could not be tried: %u records\n", split ? "splits" : "halves", l->n);
	}
	tg_dma_unlock(t, c); return ok;
}

static int dma_probe(struct platform_device *p)
{
	struct device *dev = &p->dev; struct tg_dma *t = devm_kzalloc(dev, sizeof(*t), GFP_KERNEL); int c, irq, e; void *page;

	if (!t)
		return -ENOMEM;
	t->dev = dev;
#ifndef DMA_FAKE
	{	/* (the word of marks lies in the GPU driver's page: mapped, not claimed) */
		struct resource *w = platform_get_resource(p, IORESOURCE_MEM, 1);

		if (!w)
			return -EINVAL;
		t->word = devm_ioremap(dev, w->start, 4);
		if (!t->word)
			return -ENOMEM;
	}
#endif
	t->has = word_rd(t);
	if (!(t->has & HAS_DMA)) {
		dev_info(dev, "this circuit has no shared DMA\n"); return -ENODEV;
	}
#ifndef DMA_FAKE
	t->r = devm_platform_ioremap_resource(p, 0);
	if (IS_ERR(t->r))
		return PTR_ERR(t->r);
#endif
	for (c = 0; c < 2; c++) {
		page = (void *)devm_get_free_pages(dev, GFP_KERNEL, 0);
		if (!page)
			return -ENOMEM;
		mutex_init(&t->ch[c].lock); spin_lock_init(&t->ch[c].tell_lock); init_waitqueue_head(&t->ch[c].wait); tg_dma_begin(&t->ch[c].list, page, virt_to_phys(page), RECORDS);
		if (rd(t, c, D_STAT) & ST_BUSY)
			wr(t, c, D_STAT, 1);		/* (from before a restart) */
	}
	word_wr(t, ASKS(0) | ASKS(1) | 16);	/* (16: the card's side, on the same line: the boot program may have left it. If tinygpu_mmc.c stays away nobody would take it, and the line is switched off after 100,000 calls) */
#ifdef DMA_FAKE
	irq = 1; e = 0;			/* (fh_end() calls dma_irq()) */
#else
	irq = platform_get_irq_optional(p, 0); e = irq > 0 ? devm_request_irq(dev, irq, dma_irq, IRQF_SHARED, "tinygpu-dma", t) : 0;
#endif
	if (e)
		return e;
	t->tells = irq > 0;
	t->half = t->has & HAS_MERGE && dma_try(t, false); t->split = t->half && t->has & HAS_SPLIT && dma_try(t, true);
	platform_set_drvdata(p, t); smp_store_release(&the_dma, t);
	dev_info(dev, "shared DMA, %s, %s\n", t->split ? "copies, fills, merges, halves, splits" : t->half ? "copies, fills, merges, halves" : t->has & HAS_MERGE ? "copies, fills, merges" : "copies and fills", irq > 0 ? "with an interrupt" : "looked at by a timer");
	if (test)
		dma_test(t, test);
	return 0;
}
static void dma_remove(struct platform_device *p) { WRITE_ONCE(the_dma, NULL); }

static const struct of_device_id dma_ids[] = { { .compatible = "tinygpu,console138k-dma" }, { } };
MODULE_DEVICE_TABLE(of, dma_ids);
static struct platform_driver dma_driver = { .probe = dma_probe, .remove_new = dma_remove, .driver = { .name = "tinygpu-dma", .of_match_table = dma_ids, .suppress_bind_attrs = true } };
#ifdef DMA_FAKE
static struct platform_device *fake_dev;
static int __init dma_init(void)
{
	int e = platform_driver_register(&dma_driver);

	if (!e) {
		fake_dev = platform_device_register_simple("tinygpu-dma", PLATFORM_DEVID_NONE, NULL, 0); e = PTR_ERR_OR_ZERO(fake_dev);
	}
	return e;
}
static void __exit dma_exit(void) { platform_device_unregister(fake_dev); platform_driver_unregister(&dma_driver); fake_end(); }
module_init(dma_init); module_exit(dma_exit);
#else
module_platform_driver(dma_driver);
#endif
MODULE_DESCRIPTION("shared DMA of the Tang Console 138K's circuit"); MODULE_LICENSE("Dual MIT/GPL");
