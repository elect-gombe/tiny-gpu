// SPDX-License-Identifier: MIT
/* The SD card with 4 data lines (sd_host.sv), up to 50 MHz: an mmc host. Long data goes by channel 0 of the shared DMA (tinygpu_dma.c), short answers by the circuit's own 2 KB.
 * > The marks first: circuits without it answer at its addresses with the GPU's registers.
 * > Who has the card: CTRL bit 0, which the boot program leaves set when the card answered with 4 lines. If it is clear the card is in SPI mode until its power goes: then this driver stays away and
 *   tinygpu_sd.c takes it; if it is set, that one stays away. Neither changes the bit before the other has looked.
 * > A transfer has two ends, the DMA's and the card's, in any order: both are awaited, then both are judged. If only the DMA fails, the card's side waits for it for ever: CTRL bit 9 ends that.
 * > When to look at what the card sends (CTRL 8:4) is found by trying, at 25 and 50 MHz, and again after errors.
 * > Only STAT says that a command is over, and it is read after the interrupt's bit was cleared, never before: what ends in between would be missed. An interrupt may come while the command still runs. Nothing is written
 *   to ARG and CMD before STAT 1:0 are 0: the circuit would leave it out without a word.
 * > An interrupt can get lost at this chip's PLIC: whoever waits looks by itself now and then (look_ms). */
#include <linux/module.h>
#include <linux/of.h>
#include <linux/platform_device.h>
#include <linux/interrupt.h>
#include <linux/wait.h>
#include <linux/delay.h>
#include <linux/io.h>
#include <linux/scatterlist.h>
#include <linux/mmc/host.h>
#include <linux/mmc/mmc.h>
#include <linux/mmc/sd.h>
#include "tinygpu_dma.h"

#define H_CTRL 0
#define H_ARG 4
#define H_CMD 8
#define H_STAT 12
#define H_RESP 16
#define H_BUF 0x800
#define CT_ON 1u
#define CT_WIDE 8u
#define CT_DROP (1u << 9)		/* give the data part up, or the waiting for a busy card */
#define PAUSES (1u << 6)		/* beside a setting: CTRL bit 10, the card's clock stops for half of each 640 ns: only to look for the setting */
#define C_KIND(n) ((n) << 6)		/* the answer: 0 none, 1 48 bits, 2 136 bits, 3 48 bits without a CRC */
#define C_BUSY (1u << 8)
#define C_READ (1u << 9)
#define C_WRITE (2u << 9)
#define C_DMA (1u << 11)
#define C_LEN(n) ((n) << 12)		/* 0: 512 bytes, 1: 64, 2: 8, 3: 4 */
#define ST_RUNS 3u
#define ST_NOANS 4u
#define ST_ANSCRC 8u
#define ST_CRC 16u
#define ST_LATE 32u			/* no data, or busy for too long */
#define ST_BUSY 64u
#define ST_ASKED 128u			/* asked for what it cannot do */
#define ST_ERR (ST_NOANS | ST_ANSCRC | ST_CRC | ST_LATE | ST_ASKED)
#define OVER (1u << 31)			/* (ours: it did not end by itself) */
#define ASK_CARD 16u			/* in the word of marks and interrupts */
#define HAS_DMA (1u << 16)
#define HAS_HOST (1u << 17)
#define SMALL 2048u
#define BLOCKS 1024u
#define BOUNCE (BLOCKS * 512 / PAGE_SIZE)

static unsigned int look_ms = 10; module_param(look_ms, uint, 0644); MODULE_PARM_DESC(look_ms, "who waits looks so often without an interrupt");
static unsigned int wait_ms = 10000; module_param(wait_ms, uint, 0644); MODULE_PARM_DESC(wait_ms, "the longest transfer (the circuit has its own limits: 250 ms for a block, 1 s of being busy)");
static unsigned int by_cpu = 1024; module_param(by_cpu, uint, 0644); MODULE_PARM_DESC(by_cpu, "up to so many bytes (at most 2048) the CPU moves itself");
static unsigned int max_mhz = 50; module_param(max_mhz, uint, 0444); MODULE_PARM_DESC(max_mhz, "50, 25 or 12");
static bool always_copy; module_param(always_copy, bool, 0644); MODULE_PARM_DESC(always_copy, "a test: all of the DMA's data through pages of our own");
static unsigned int lost, crcs, tunes, slower, given_up, works, timing; module_param(lost, uint, 0444); module_param(crcs, uint, 0444); module_param(tunes, uint, 0444); module_param(slower, uint, 0444);
module_param(given_up, uint, 0444); module_param(works, uint, 0444); module_param(timing, uint, 0444); MODULE_PARM_DESC(works, "the settings taken into account at the last trying, a bit each"); MODULE_PARM_DESC(timing, "the setting in use, in 5 ns");

/* clk: what the core wants (0: 390 kHz, 1: 12.5, 2: 25, 3: 50 MHz), cap: what has been seen to work, at: the setting for clk 2 and 3; chosen: the card takes data commands; app: the last one was CMD55;
 * tune: look for the time anew: before the next command (another clock), or before the next blocks (after an error: what the core asks the card about that error must come first, above all how many blocks it wrote) */
struct tg_mmc {
	struct mmc_host *mmc; struct device *dev; void __iomem *r, *word; struct tg_dma *dma; wait_queue_head_t wait; bool asked, chosen, app, switches, wide; u32 ctrl, rca, clk, cap, at, heat; enum { NO, BLOCKS_NEXT, AT_ONCE } tune; unsigned long tuned;
	u32 small[SMALL / 4]; void *page[BOUNCE];
};

#ifdef SDHOST_FAKE
#include "../test/linux/fake_sdhost.h"
#else
/* No fences in here: each writes this CPU's whole data cache back and empties it. The registers keep their order without them, and the memory of the DMA is tg_dma_start()'s and tg_dma_finish()'s matter. */
static u32 hr(struct tg_mmc *h, u32 a) { return readl_relaxed(h->r + a); }
static void hw(struct tg_mmc *h, u32 a, u32 v) { writel_relaxed(v, h->r + a); }
static u32 word_rd(struct tg_mmc *h) { return readl_relaxed(h->word); }
static void word_wr(struct tg_mmc *h, u32 v) { writel_relaxed(v, h->word); }
static void buf_rd(struct tg_mmc *h, u32 *p, u32 bytes) { u32 i; for (i = 0; i < bytes; i += 4) *p++ = readl_relaxed(h->r + H_BUF + i); }
static void buf_wr(struct tg_mmc *h, const u32 *p, u32 bytes) { u32 i; for (i = 0; i < bytes; i += 4) writel_relaxed(*p++, h->r + H_BUF + i); }
#endif

static irqreturn_t mmc_irq(int irq, void *p)		/* the line is the DMA's, too */
{
	struct tg_mmc *h = p;

	if (!(word_rd(h) & ASK_CARD))
		return IRQ_NONE;
	word_wr(h, ASK_CARD); WRITE_ONCE(h->asked, true); wake_up(&h->wait); return IRQ_HANDLED;
}

static void set(struct tg_mmc *h, u32 clk, u32 at)
{
	h->ctrl = CT_ON | clk << 1 | (h->wide ? CT_WIDE : 0) | at << 4; hw(h, H_CTRL, h->ctrl);
}

/* ---- one command: clear(), the DMA's start if it takes part, go(), ended() */

static u32 slow_at(u32 clk) { return clk ? 6 : 16; }	/* up to 12.5 MHz nobody has to look for it: 30 ns after the clock rises (80 at 390 kHz) is right for both ways a card may send */
static u32 state(struct tg_mmc *h) { WRITE_ONCE(h->asked, false); word_wr(h, ASK_CARD); return hr(h, H_STAT); }	/* (in this order) */
/* the last means, when CT_DROP did not help: whatever runs is over then, but the clock is cut short, and the card and the pins may drive against each other */
static void restart(struct tg_mmc *h) { hw(h, H_CTRL, h->ctrl & ~CT_ON); udelay(5); hw(h, H_CTRL, h->ctrl); }
static void clear(struct tg_mmc *h) { WRITE_ONCE(h->asked, false); word_wr(h, ASK_CARD); hw(h, H_STAT, 0); }
static void go(struct tg_mmc *h, u32 cmd, u32 arg) { hw(h, H_ARG, arg); hw(h, H_CMD, cmd); }
static u32 ended(struct tg_mmc *h, u32 ms, bool soon)	/* STAT */
{
	unsigned long end = jiffies + msecs_to_jiffies(ms) + 1; bool told, late = false; u32 st; int i;

	for (i = 0; soon && i < 40; i++) {		/* (a command without data takes 2 to 5 us at the fast clocks) */
		st = state(h);
		if (!(st & ST_RUNS))
			return st;
		udelay(1);
	}
	for (;;) {
		told = wait_event_timeout(h->wait, READ_ONCE(h->asked), msecs_to_jiffies(READ_ONCE(look_ms)) + 1); st = state(h);
		if (!(st & ST_RUNS))
			break;
		if (!time_after(jiffies, end))
			continue;
		if (late) {
			dev_err(h->dev, "the circuit's card side hangs: status %x\n", st);
			restart(h); return st | OVER;
		}
		late = true; given_up++; hw(h, H_CTRL, h->ctrl | CT_DROP); end = jiffies + msecs_to_jiffies(50) + 1;
	}
	if (!told)
		lost++;
	return late ? st | OVER : st;
}
static u32 quick(struct tg_mmc *h, u32 cmd, u32 arg) { clear(h); go(h, cmd, arg); return ended(h, cmd & (C_READ | C_BUSY) ? 1500 : 20, true); }

static bool still_busy(struct tg_mmc *h, u32 ms)	/* (slow cards may need longer than the circuit's 1 s) */
{
	unsigned long end = jiffies + msecs_to_jiffies(ms) + 1;

	while (hr(h, H_STAT) & ST_BUSY) {
		if (time_after(jiffies, end))
			return true;
		usleep_range(100, 1000);
	}
	return false;
}

static u32 how(const struct mmc_command *c)
{
	u32 kind = !(c->flags & MMC_RSP_PRESENT) ? 0 : c->flags & MMC_RSP_136 ? 2 : c->flags & MMC_RSP_CRC ? 1 : 3;

	return c->opcode | C_KIND(kind) | (c->flags & MMC_RSP_BUSY ? C_BUSY : 0);
}
static void answer(struct tg_mmc *h, struct mmc_command *c, u32 st)
{
	int i;

	c->error = st & ST_ASKED ? -EINVAL : st & ST_ANSCRC ? -EILSEQ : st & ST_NOANS || (st & OVER && !c->data) ? -ETIMEDOUT : 0;
	if (c->flags & MMC_RSP_136)
		for (i = 0; i < 4; i++)
			c->resp[i] = hr(h, H_RESP + 12 - 4 * i);
	else if (c->flags & MMC_RSP_PRESENT)
		c->resp[0] = hr(h, H_RESP);
}
static void alone(struct tg_mmc *h, struct mmc_command *c)
{
	u32 st;

	if (c->opcode == MMC_GO_IDLE_STATE) {		/* the card may still be sending, from before a restart or an error: CMD12 first (one that sends nothing does not answer it) */
		quick(h, MMC_STOP_TRANSMISSION | C_KIND(1) | C_BUSY, 0); still_busy(h, 500);
	}
	clear(h); go(h, how(c), c->arg); st = ended(h, c->flags & MMC_RSP_BUSY ? 1500 : 100, h->ctrl & 6); answer(h, c, st);
	if (!c->error && st & ST_LATE && still_busy(h, 2000))
		c->error = -ETIMEDOUT;
}

/* ---- data */

static int add(struct tg_dma_list *l, u32 mem, u32 n, bool to_card)
{
	struct tg_dma_rec *r = l->r + l->n;

	if (mem % 32 || !n || n % 512 || n > DMA_ROW || mem >= DMA_TOP || n > DMA_TOP - mem || l->n == l->max)
		return -EINVAL;
	*r = (struct tg_dma_rec) { .how = to_card ? DMA_TO_SD : DMA_FROM_SD, .src = to_card ? mem : 0, .dst = to_card ? 0 : mem, .size = 1u << 16 | n, .pitch = n << 16 | n };
	if (l->n)
		r[-1].next = l->at + 32 * l->n;
	l->n++; return 0;
}
/* the records for this data; memory the DMA cannot take goes through pages of our own (*own) */
static int records(struct tg_mmc *h, struct mmc_data *d, struct tg_dma_list *l, bool *own)
{
	u32 n = d->blocks * d->blksz, at, k; bool out = d->flags & MMC_DATA_WRITE; struct scatterlist *sg; int i, e = 0;

	*own = always_copy;
	for_each_sg(d->sg, sg, d->sg_len, i) if (sg_phys(sg) % 32 || sg->length % 512 || sg->length > DMA_ROW)
		*own = true;
	if (!*own) {
		for_each_sg(d->sg, sg, d->sg_len, i) if (!e)
			e = add(l, sg_phys(sg), sg->length, out);
		return e;
	}
	for (i = 0, at = 0; at < n && !e; i++, at += k) {
		if (i == BOUNCE)
			return -EINVAL;
		if (!h->page[i])
			h->page[i] = (void *)__get_free_page(GFP_NOIO);
		if (!h->page[i])
			return -ENOMEM;
		k = min_t(u32, n - at, PAGE_SIZE);
		if (out && sg_pcopy_to_buffer(d->sg, d->sg_len, h->page[i], k, at) != k)
			return -EINVAL;
		e = add(l, virt_to_phys(h->page[i]), k, out);
	}
	return e;
}
static void with_data(struct tg_mmc *h, struct mmc_command *c, struct mmc_data *d)
{
	u32 n = d->blocks * d->blksz, len = d->blksz == 512 ? 0 : d->blksz == 64 ? 1 : d->blksz == 8 ? 2 : d->blksz == 4 ? 3 : 4, cmd = how(c) | C_LEN(len) | d->blocks << 16, st, at; bool out = d->flags & MMC_DATA_WRITE, own; int e = 0;

	cmd |= out ? C_WRITE : C_READ; d->bytes_xfered = 0;
	if (len > 3 || !n || (len && n > SMALL) || d->blocks > BLOCKS || (!h->dma && n > SMALL)) {
		c->error = d->error = -EINVAL; return;
	}
	if (len || !h->dma || n <= min(READ_ONCE(by_cpu), SMALL)) {
		if (out) {
			sg_copy_to_buffer(d->sg, d->sg_len, h->small, n); buf_wr(h, h->small, n);
		}
		clear(h); go(h, cmd, c->arg); st = ended(h, 3000, false);
		if (!out && !(st & (ST_ERR | OVER))) {
			buf_rd(h, h->small, n); sg_copy_from_buffer(d->sg, d->sg_len, h->small, n);
		}
	} else {
		struct tg_dma_list *l = tg_dma_lock(h->dma, TG_DMA_CARD);

		e = records(h, d, l, &own);
		if (!e) {
			clear(h); e = tg_dma_start(h->dma, TG_DMA_CARD);	/* (an error of the card's that still stands would stop it at once) */
		}
		if (e) {
			tg_dma_unlock(h->dma, TG_DMA_CARD); c->error = d->error = e; return;
		}
		go(h, cmd | C_DMA, c->arg); e = tg_dma_finish(h->dma, TG_DMA_CARD, READ_ONCE(wait_ms));
		if (e && e != -EPIPE) {
			given_up++; hw(h, H_CTRL, h->ctrl | CT_DROP);
		}
		st = ended(h, 3000, true);
		if (e == -EPIPE && st & ST_ERR)
			e = 0;					/* (the reason is in st) */
		if (!out && own && !e && !(st & (ST_ERR | OVER)))
			for (at = 0; at < n; at += PAGE_SIZE)
				sg_pcopy_from_buffer(d->sg, d->sg_len, h->page[at / PAGE_SIZE], min_t(u32, n - at, PAGE_SIZE), at);
		tg_dma_unlock(h->dma, TG_DMA_CARD);
	}
	answer(h, c, st);
	d->error = st & ST_CRC ? -EILSEQ : st & (ST_LATE | OVER) ? -ETIMEDOUT : e == -ETIMEDOUT ? e : e ? -EIO : 0;
	if (!c->error && !d->error)
		d->bytes_xfered = n;
}

/* ---- when to look at what the card sends */

/* Does this setting work? Block 0 twice, and the 64 bytes of CMD6 (which changes nothing so): each line's CRC is checked by the circuit. *dead: answers whose data never began, a quarter of a second each */
static bool good(struct tg_mmc *h, int *dead)
{
	u32 st; int i;

	if (*dead > 7)
		return false;
	for (i = 0, st = 0; i < 2 && !(st & (ST_ERR | OVER)); i++)
		st = quick(h, MMC_READ_SINGLE_BLOCK | C_KIND(1) | C_READ | 1u << 16, 0);
	if (!(st & (ST_ERR | OVER)) && h->switches)
		st = quick(h, SD_SWITCH | C_KIND(1) | C_READ | C_LEN(1) | 1u << 16, 0x00ffffff);
	if (!(st & (ST_ERR | OVER)))
		return true;
	if (st & ST_LATE)
		++*dead;
	quick(h, MMC_STOP_TRANSMISSION | C_KIND(1) | C_BUSY, 0);	/* (the block may still be on its way: the next command would not be taken) */
	still_busy(h, 100); return false;
}
/* From the latest setting down: the first row of them that works, no more of it than one clock is long, and its middle. The card's clock pauses meanwhile, as it does when the DMA is late: a setting that looks at a bit the card
 * sends only with the next clock works as long as the clock runs on, and fails here. */
static void find_time(struct tg_mmc *h)
{
	u32 st, clk, i, n, top, ok, card; int dead;

	set(h, 1, slow_at(1)); st = quick(h, MMC_SEND_STATUS | C_KIND(1), h->rca);		/* slowly, so that it is surely understood */
	card = hr(h, H_RESP); h->tuned = jiffies;
	if (st & (ST_ERR | OVER)) {
		h->tune = NO; goto end;		/* no card; or the next error brings us here again */
	}
	if (R1_CURRENT_STATE(card) != R1_STATE_TRAN || !(card & R1_READY_FOR_DATA))
		goto end;				/* later: who makes the requests first gets it out of this */
	h->tune = NO; tunes++;
	for (clk = min(h->clk, h->cap); clk > 1; clk--) {
		for (i = 32, n = top = ok = 0, dead = 0; i-- && n < (clk == 3 ? 4 : 8);) {
			set(h, clk, i | PAUSES);
			if (good(h, &dead)) {
				ok |= 1u << i; top = n++ ? top : i;
			} else if (n)
				break;
		}
		works = ok;
		if (n) {
			h->at = top - n / 2; break;
		}
		dev_warn(h->dev, "nothing works at %d MHz (%08x): slower\n", clk == 3 ? 50 : 25, ok); slower++; h->cap = clk - 1;
	}
	set(h, 1, slow_at(1)); quick(h, MMC_SEND_STATUS | C_KIND(1), h->rca);		/* (takes the marks of the commands that were not in order) */
	dev_dbg(h->dev, "%u MHz, 4 lines %d: %08x work, %u taken\n", clk == 3 ? 50 : clk == 2 ? 25 : 12, h->wide, works, h->at);
end:	clk = min(h->clk, h->cap); timing = clk > 1 ? h->at : slow_at(clk); set(h, clk, timing); h->mmc->actual_clock = clk == 3 ? 50000000 : clk == 2 ? 25000000 : clk ? 12500000 : 390625;
}

/* ---- what the core calls */

static void mmc_follow(struct tg_mmc *h, struct mmc_command *c)
{
	h->app = c->opcode == MMC_APP_CMD && !c->error;
	if (c->opcode == MMC_GO_IDLE_STATE || (c->opcode == MMC_SELECT_CARD && !c->arg))
		h->chosen = false;
	else if (c->opcode == MMC_SELECT_CARD && !c->error) {
		h->chosen = true; h->rca = c->arg;
	} else if (c->opcode == SD_SWITCH && c->data && !c->error && !c->data->error)
		h->switches = true;
	if (c->opcode == MMC_GO_IDLE_STATE)
		h->switches = false;
}
static void mmc_request(struct mmc_host *m, struct mmc_request *q)
{
	struct tg_mmc *h = mmc_priv(m); struct mmc_command *c = q->cmd; struct mmc_data *d = q->data; bool crc, silent;

	if (h->chosen && !h->app && (h->tune == AT_ONCE || (h->tune && d && d->blksz == 512)))
		find_time(h);
	if (q->sbc)
		alone(h, q->sbc);
	if (!q->sbc || !q->sbc->error) {
		if (d)
			with_data(h, c, d);
		else
			alone(h, c);
		if (d && q->stop && !c->error && (!q->sbc || d->error))
			alone(h, q->stop);		/* (after CMD23 the card stops by itself, if all went well) */
	}
	mmc_follow(h, c); crc = c->error == -EILSEQ || (d && d->error == -EILSEQ) || (q->sbc && q->sbc->error == -EILSEQ) || (q->stop && q->stop->error == -EILSEQ); silent = c->error == -ETIMEDOUT || (d && d->error == -ETIMEDOUT);
	if (crc) {
		crcs++; h->heat += 16;
		if (h->heat > 100 && h->cap > 1) {	/* again and again although the time was chosen anew */
			h->cap = min(h->clk, h->cap); h->cap -= h->cap > 1; h->heat = 0; slower++; dev_warn(h->dev, "too many wrong CRCs: at most %s MHz from now on\n", h->cap == 2 ? "25" : "12.5"); h->tune = BLOCKS_NEXT;
		}
	} else if (h->heat)
		h->heat--;
	if ((crc || silent) && h->clk > 1 && time_after(jiffies, h->tuned + HZ / 4))
		h->tune = max(h->tune, BLOCKS_NEXT);
	mmc_request_done(m, q);
}
static void mmc_ios(struct mmc_host *m, struct mmc_ios *ios)
{
	struct tg_mmc *h = mmc_priv(m); u32 clk = ios->clock >= 50000000 ? 3 : ios->clock >= 25000000 ? 2 : ios->clock >= 12500000 ? 1 : 0; bool wide = ios->bus_width == MMC_BUS_WIDTH_4;

	if (ios->power_mode == MMC_POWER_OFF) {		/* (there is no switch for the card's power; its clock goes on) */
		clk = 0; wide = false; h->chosen = h->app = false;
	}
	if (clk == h->clk && wide == h->wide && h->ctrl)
		return;
	h->clk = clk; h->wide = wide; h->tune = clk > 1 ? AT_ONCE : NO; clk = min(clk, h->cap);
	udelay(25);					/* (it may have been told to be fast just now: 8 clocks later it is, of 2.56 us at the start) */
	set(h, clk, clk > 1 ? h->at : slow_at(clk));
	m->actual_clock = clk == 3 ? 50000000 : clk == 2 ? 25000000 : clk ? 12500000 : 390625;
}
static int mmc_busy(struct mmc_host *m) { return !!(hr(mmc_priv(m), H_STAT) & ST_BUSY); }
static const struct mmc_host_ops mmc_ops = { .request = mmc_request, .set_ios = mmc_ios, .card_busy = mmc_busy };

static int mmc_probe(struct platform_device *p)
{
	struct device *dev = &p->dev; struct mmc_host *m = devm_mmc_alloc_host(dev, sizeof(struct tg_mmc)); struct tg_mmc *h; int irq = 0, e; u32 has;

	if (!m)
		return -ENOMEM;
	h = mmc_priv(m); h->mmc = m; h->dev = dev; init_waitqueue_head(&h->wait); h->cap = 3; h->at = slow_at(1);
#ifndef SDHOST_FAKE
	{	/* (the word of marks lies in the GPU driver's page: mapped, not claimed) */
		struct resource *w = platform_get_resource(p, IORESOURCE_MEM, 1);

		if (!w)
			return -EINVAL;
		h->word = devm_ioremap(dev, w->start, 4);
		if (!h->word)
			return -ENOMEM;
	}
#endif
	has = word_rd(h);
	if (!(has & HAS_HOST)) {
		dev_info(dev, "this circuit has one line for the SD card, not four\n"); return -ENODEV;
	}
#ifndef SDHOST_FAKE
	h->r = devm_platform_ioremap_resource(p, 0);
	if (IS_ERR(h->r))
		return PTR_ERR(h->r);
#endif
	if (!(hr(h, H_CTRL) & CT_ON)) {
		dev_info(dev, "the card was started in SPI mode, and stays there until its power goes\n"); return -ENODEV;
	}
	h->dma = tg_dma_get();
	if (!h->dma && has & HAS_DMA)
		return dev_err_probe(dev, -EPROBE_DEFER, "the DMA's driver is not here yet\n");
	m->ops = &mmc_ops; m->f_min = 390625; m->f_max = max_mhz >= 50 ? 50000000 : max_mhz >= 25 ? 25000000 : 12500000; m->ocr_avail = MMC_VDD_32_33 | MMC_VDD_33_34; m->max_busy_timeout = 1000;
	m->caps = MMC_CAP_4_BIT_DATA | MMC_CAP_SD_HIGHSPEED | MMC_CAP_WAIT_WHILE_BUSY | MMC_CAP_CMD23; m->caps2 = MMC_CAP2_NO_SDIO | MMC_CAP2_NO_MMC | MMC_CAP2_NO_WRITE_PROTECT;
	m->max_blk_size = 512; m->max_blk_count = h->dma ? BLOCKS : SMALL / 512; m->max_req_size = m->max_blk_count * 512; m->max_segs = PAGE_SIZE / sizeof(struct tg_dma_rec); m->max_seg_size = DMA_ROW;
	platform_set_drvdata(p, m); h->ctrl = hr(h, H_CTRL);
	if (state(h) & ST_RUNS) {			/* (from before) */
		int i;

		hw(h, H_CTRL, h->ctrl | CT_DROP);
		for (i = 0; i < 200 && state(h) & ST_RUNS; i++)
			usleep_range(200, 400);
		dev_info(dev, "a transfer from before was ended\n");
		if (i == 200)
			restart(h);
	}
	word_wr(h, ASK_CARD); set(h, 0, slow_at(0));
#ifndef SDHOST_FAKE
	irq = platform_get_irq_optional(p, 0); e = irq > 0 ? devm_request_irq(dev, irq, mmc_irq, IRQF_SHARED, "tinygpu-mmc", h) : 0;
	if (e)
		return e;
#endif
	e = mmc_add_host(m);
	if (!e)
		dev_info(dev, "SD card with 4 lines, %s, %s\n", h->dma ? "data by the DMA" : "data by the CPU", irq > 0 ? "with an interrupt" : "looked at by a timer");
	return e;
}
static void mmc_remove(struct platform_device *p)	/* (CTRL bit 0 stays: the card is still in this mode) */
{
	struct mmc_host *m = platform_get_drvdata(p); struct tg_mmc *h = mmc_priv(m); int i;

	mmc_remove_host(m);
	for (i = 0; i < BOUNCE; i++)
		free_page((unsigned long)h->page[i]);
}

static const struct of_device_id mmc_ids[] = { { .compatible = "tinygpu,console138k-mmc" }, { } };
MODULE_DEVICE_TABLE(of, mmc_ids);
static struct platform_driver mmc_driver = { .probe = mmc_probe, .remove_new = mmc_remove, .driver = { .name = "tinygpu-mmc", .of_match_table = mmc_ids } };
#ifdef SDHOST_FAKE
static struct platform_device *fake_dev;
static int __init mmc_init(void)
{
	int e = platform_driver_register(&mmc_driver);

	if (!e) {
		fake_dev = platform_device_register_simple("tinygpu-mmc", PLATFORM_DEVID_NONE, NULL, 0); e = PTR_ERR_OR_ZERO(fake_dev);
	}
	return e;
}
static void __exit mmc_exit(void) { platform_device_unregister(fake_dev); platform_driver_unregister(&mmc_driver); fake_end(); }
module_init(mmc_init); module_exit(mmc_exit);
#else
module_platform_driver(mmc_driver);
#endif
MODULE_DESCRIPTION("SD card with 4 lines on the Tang Console 138K"); MODULE_LICENSE("Dual MIT/GPL");
