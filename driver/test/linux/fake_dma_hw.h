/* SPDX-License-Identifier: MIT */
/* In place of tg_dma.sv (DMA_FAKE; dma.sh): its registers and the word of interrupts; the work is ../fake_dma.h's, some time after the start. fake_lose: every so many ends come without an interrupt;
 * The GPU's memory (addresses below 256 MB) is where fake_gpu.h says.
 * fake_no_half: a circuit without kind 5 (and 6): an error; fake_no_split: one without kind 6 and its mark.
 * fake_hang: every so many starts do nothing until they are stopped; fake_err: every so many end with an error in the middle. */
#define FD_PRINT pr_err
static u8 *fh_at(u32 a);
#define FM(a) fh_at(a)
#include "../fake_dma.h"
static unsigned int fake_lose, fake_hang, fake_err, fake_us = 300, fake_bad; module_param(fake_lose, uint, 0644); module_param(fake_hang, uint, 0644); module_param(fake_err, uint, 0644); module_param(fake_us, uint, 0644); module_param(fake_bad, uint, 0444);
static bool fake_no_half, fake_no_split; module_param(fake_no_half, bool, 0444); module_param(fake_no_split, bool, 0444);
static irqreturn_t dma_irq(int irq, void *p);
static struct { struct tg_dma *t; struct delayed_work w; u32 word, head, st, done, starts, ends; bool hangs; spinlock_t lock; u8 *gpu; u32 gpu_size; } fh = { .word = HAS_DMA | HAS_MERGE, .lock = __SPIN_LOCK_UNLOCKED(fh.lock) };
void fake_dma_memory(void __iomem *mem, u32 size);
void fake_dma_memory(void __iomem *mem, u32 size) { fh.gpu = (u8 __force *)mem; fh.gpu_size = size; }
EXPORT_SYMBOL_GPL(fake_dma_memory);
static u8 *fh_at(u32 a) { static u8 none; if (a >= 256u << 20) return phys_to_virt(a); if (a < fh.gpu_size) return fh.gpu + a; fd_say("address", a); return &none; }
static void fh_end(u32 st)
{
	unsigned long f;

	local_irq_save(f); spin_lock(&fh.lock); fh.word |= ASKS(1); spin_unlock(&fh.lock); mb(); smp_store_release(&fh.st, st); if (!fake_lose || ++fh.ends % fake_lose) dma_irq(0, fh.t); fake_bad = fd_bad; local_irq_restore(f);
}
static void fh_work(struct work_struct *w)
{
	int n = 0; bool err = fake_err && fh.starts % fake_err == 0;

	if (fh.hangs)
		return;
	fd_no_split = fake_no_half || fake_no_split;
	while (fh.head) {
		if ((err && n++ == 1) || (fake_no_half && (fd_rd(fh.head + 4, 4) & 15) == DMA_HALF)) {
			fh_end(2); return;
		}
		fh.head = fd_step(fh.head); fh.done++;
	}
	fh_end(0);
}
static u32 rd(struct tg_dma *t, int c, u32 a) { return c ? a == D_STAT ? smp_load_acquire(&fh.st) : a == D_DONE ? fh.done : fh.head : 0; }
static void wr(struct tg_dma *t, int c, u32 a, u32 v)
{
	if (!c)
		return;
	if (a == D_HEAD) {
		if (fh.st & 1) { fd_say("start while it works", v); return; }
		if (!fh.t) INIT_DELAYED_WORK(&fh.w, fh_work);
		fh.t = t; fh.head = v; fh.st = 1; fh.starts++; fh.hangs = fake_hang && fh.starts % fake_hang == 0; schedule_delayed_work(&fh.w, usecs_to_jiffies(fake_us));
	} else if (a == D_STAT && v & 1 && fh.st & 1) {
		cancel_delayed_work_sync(&fh.w); fh_end(8);
	}
}
static u32 word_rd(struct tg_dma *t) { return READ_ONCE(fh.word) | (fake_no_half || fake_no_split ? 0 : HAS_SPLIT); }
static void word_wr(struct tg_dma *t, u32 v) { unsigned long f; if (v >> 31) fd_say("the word's top bit", v); spin_lock_irqsave(&fh.lock, f); fh.word &= ~(v & 0x1f); spin_unlock_irqrestore(&fh.lock, f); }
static void fake_end(void) { if (fh.t) cancel_delayed_work_sync(&fh.w); }
