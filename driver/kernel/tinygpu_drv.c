// SPDX-License-Identifier: MIT
/* DRM driver for tiny-gpu on the Tang Console 138K (syn/x138): a render node (jobs of tinygpu_drm.h) and a fixed
 * 640 x 480 screen.
 *
 * Device tree:
 *	reserved-memory { gpu_mem: gpu@0 { reg = <0x0 0x800000>; no-map; }; };
 *	gpu@f8000000 { compatible = "tinygpu,console138k"; reg = <0xf8000000 0x1000>;
 *		       memory-region = <&gpu_mem>; interrupts = <..>; };
 *
 * That is the circuit whose addresses have 21 bits: more than 8 MB are not used, whatever the region's size. "tinygpu,console138k-wide":
 * the circuit has 26 bits and the region is the first 256 MB; it takes the frame to show as in tg_job.h, TG_IO_SHOW.
 *
 * Two interrupts, the drawing's end and the screen's next frame (ae350_cpu.sv's GP_INT 0 and 1): they wait in a register of that circuit (byte 0x61c: a 1 takes one back).
 * The interrupt may come for any reason (a launch or a picture done, the screen's next frame): the handler looks at
 * the status word and does what there is to do. Without one a timer does the same.
 *
 * Copies (CMD_COPY) are the shared DMA's, whose driver is another module (tinygpu_dma.c, channel 1): looked for at the start and whenever a program asks what there is; without it, or on a circuit
 * that has none, there are no copies and all else is the same. Its interrupt comes here through tg_told().
 *
 * Buffers: drm_gem_vram_helper: in the GPU's memory while something needs them there, in ordinary memory else. A job's buffers
 * are pinned when it is submitted, not when it runs: moving one out waits for the jobs that use it, so if the queue
 * itself had to make room it could wait for a job behind it.
 *
 * From queue_work() until its fence is signalled a job takes no lock of a buffer and allocates nothing: whoever holds
 * such a lock, or is asked for memory, may be waiting for this very fence. */
#include <linux/delay.h>
#include <linux/dma-fence.h>
#include <linux/dma-resv.h>
#include <linux/hrtimer.h>
#include <linux/interrupt.h>
#include <linux/io.h>
#include <linux/iosys-map.h>
#include <linux/module.h>
#include <linux/of.h>
#include <linux/of_reserved_mem.h>
#include <linux/platform_device.h>
#include <linux/slab.h>
#include <linux/version.h>
#include <linux/workqueue.h>

#include <drm/drm_atomic.h>
#include <drm/drm_atomic_helper.h>
#include <drm/drm_drv.h>
#include <drm/drm_fbdev_generic.h>
#include <drm/drm_file.h>
#include <drm/drm_fourcc.h>
#include <drm/drm_framebuffer.h>
#include <drm/drm_gem.h>
#include <drm/drm_gem_framebuffer_helper.h>
#include <drm/drm_gem_vram_helper.h>
#include <drm/drm_ioctl.h>
#include <drm/drm_managed.h>
#include <drm/drm_modeset_helper_vtables.h>
#include <drm/drm_probe_helper.h>
#include <drm/drm_simple_kms_helper.h>
#include <drm/drm_syncobj.h>
#include <drm/drm_vblank.h>
#include <drm/drm_gem_atomic_helper.h>
#include <drm/ttm/ttm_bo.h>
#include <drm/ttm/ttm_device.h>
#include <drm/ttm/ttm_resource.h>

#include "../common/tg_job.h"
#include "tinygpu_dma.h"

#define TG_REGION	(128u << 10)			/* the driver's own: at the end of the GPU's memory, behind it the descriptors */
#define TG_DESC		(64u << 10)
#define TG_MAX_DESC	(TG_DESC / 4)			/* words */
#define TG_TICK		ms_to_ktime(4)			/* without an interrupt: for the picture's change */
#define TG_BUSY		ns_to_ktime(1000 * clamp(READ_ONCE(busy_us), 20u, 5000u))	/* .. and while the GPU works: a pass takes some ms, and waits for three things */
#define TG_LATE		ms_to_ktime(20)			/* .. where everything it waits for has an interrupt: should one get lost */
#define TG_FRAME	ns_to_ktime(16683333)
#define TG_CURSOR	64				/* the largest pointer, both ways */

static unsigned int timeout_ms = 5000;
module_param(timeout_ms, uint, 0444);
static bool fixed_size;
module_param(fixed_size, bool, 0444);
static bool no_irq;
module_param(no_irq, bool, 0444);
static unsigned int busy_us = 1000;		/* (200: a window follows the mouse at 47 pictures a second, 1000: at 50, the CPU is what it waits for) */
module_param(busy_us, uint, 0644);
static bool one_list = true;
module_param(one_list, bool, 0644);
static bool any_count;
module_param(any_count, bool, 0644);
static bool dma_copies = true;
module_param(dma_copies, bool, 0644);
static unsigned int late_copies;
module_param(late_copies, uint, 0444);
static unsigned int trace;
module_param(trace, uint, 0644);
MODULE_PARM_DESC(busy_us, "from look to look while the GPU works (a pass ends without an interrupt)");
MODULE_PARM_DESC(one_list, "launches and passes of a job as one list, if the circuit can do that (0: each pass by registers, as before)");
MODULE_PARM_DESC(any_count, "launches need not be a multiple of 16 threads (circuits from f10 on; an older one hangs)");
MODULE_PARM_DESC(dma_copies, "copies by the shared DMA, if there is one (0: programs are told that there is none)");
MODULE_PARM_DESC(late_copies, "copies whose end was seen by the timer: their interrupt was lost");
MODULE_PARM_DESC(trace, "so many jobs from now on: when each of their steps was done");
MODULE_PARM_DESC(no_irq, "look by a timer even where there are interrupts");
MODULE_PARM_DESC(fixed_size, "the circuit draws pictures of 640 x 480 only");
MODULE_PARM_DESC(timeout_ms, "a job that takes longer has hung the GPU");

struct tg_device {
	struct drm_device drm;
	phys_addr_t base;				/* of the GPU's memory */
	struct drm_simple_display_pipe pipe;
	struct tg_cursor *cursor;
	struct drm_connector connector;
	void __iomem *io;
	void __iomem *own;				/* region and descriptors */
	u32 pool; bool wide;				/* bytes for buffers: from 0 to the driver's own */
	u32 caps; bool pass_irq;			/* TG_CAP_*; triangles started by a register have an interrupt at their end */
	struct drm_gem_vram_object *zero;		/* the page at address 0: a launch's records can not go there */
	struct drm_gem_object_funcs gem_funcs; void (*gem_free)(struct drm_gem_object *o);
	const struct tg_dma_now *dma_now; struct tg_dma *dma; u32 dma_caps; struct mutex dma_find;	/* the shared DMA; NULL: none (yet). Once found it stays */
	atomic_t staying;				/* bytes of buffers with BO_STAYS that are in their places */
	int irq; bool two_irqs;
	struct hrtimer timer; ktime_t next_frame;
	bool vblank_on; u32 field;

	struct mutex submit_lock;			/* order of the queue = order of the numbers; one pins at a time */
	struct workqueue_struct *queue;
	u64 fence_context, submitted;
	spinlock_t fence_lock;

	spinlock_t run_lock;				/* run, running */
	struct tg_run run; bool running, all_irq; int err;	/* all_irq: all that this job waits for has an interrupt; err: a copy failed */
	struct { u32 at, us; } mark[96]; u32 marks; ktime_t begun;	/* (trace) */
	wait_queue_head_t wait;				/* a job or its fence is done */
	u64 finished;
	u64 failed[16]; u32 nfailed;			/* the last jobs that did not come to their end (written before finished) */
	bool dead;
	struct drm_gem_object **lost; u32 lost_n;	/* the buffers of the job that hangs, pinned */
};
#define to_tg(d) container_of(d, struct tg_device, drm)

/* a buffer: the helper's, and what BO_STAYS needs */
struct tg_bo { struct drm_gem_vram_object g; bool stays, placed; };
static struct tg_bo *tg_bo_of(struct drm_gem_object *o) { return container_of(drm_gem_vram_of_gem(o), struct tg_bo, g); }

static void tg_cursor_blank(struct tg_device *tg);

struct tg_job {
	struct work_struct work;
	struct tg_device *tg;
	struct dma_fence fence;
	struct dma_fence *in;
	u64 seqno; ktime_t sent;
	u32 *cmds, words; struct drm_tinygpu_reloc *rel; u32 nrel;
	struct drm_gem_object **obj; struct tg_bo_range *range; void __iomem **map; u32 nbo, pinned;
	struct tg_count count; u32 caps;
	struct tg_op *ops; u32 *desc;
};

/* ---- the hardware */

#ifdef TG_FAKE						/* driver/test/linux: no GPU, but something that answers like one */
#include "../test/linux/fake_gpu.h"
static u32 tg_marks(struct tg_device *tg) { return 0; }
#else
#define TG_BASE_OK(b)	((b) == 0)			/* the GPU's address 0 is the DDR3's */
/* (writel: what the CPU stored before gets to the memory first) */
static void tg_writel(struct tg_device *tg, u32 word, u32 val) { writel(val, tg->io + 4 * word); }
static u32 tg_readl(struct tg_device *tg) { return readl(tg->io); }
static u32 tg_marks(struct tg_device *tg) { return readl(tg->io + 0x61c); }
#endif

static void tg_wr(void *p, u32 word, u32 val)
{
	tg_writel(p, word, val);
}

static u32 tg_rd(void *p)
{
	return tg_readl(p);
}

static int tg_copy(void *p, u32 at)			/* (the GPU's memory begins at the DMA's address 0, too: TG_BASE_OK) */
{
	struct tg_device *tg = p;

	return tg->dma_now->start(tg->dma, TG_DMA_COPY, at);
}

static int tg_copied(void *p, u32 records)
{
	struct tg_device *tg = p;

	return tg->dma_now->look(tg->dma, TG_DMA_COPY, records);
}

static void tg_look(struct tg_device *tg, bool late)	/* from the interrupts, the timer (late), and once after a job was started */
{
	const struct tg_io io = { tg_wr, tg_rd, tg, tg_copy, tg_copied }; unsigned long flags; u32 j, at;

	spin_lock_irqsave(&tg->run_lock, flags);
	for (j = 0, at = tg->run.at; tg->running; j++) {
		u32 was = tg->run.at; int end = tg_step(&tg->run, &io);

		if (late && !j && tg->all_irq && (end || tg->run.at != was) && tg->run.op[was].kind == TG_WAIT_COPY)
			late_copies++;

		if (READ_ONCE(trace) && (tg->run.at != was || end) && tg->marks < ARRAY_SIZE(tg->mark)) {
			tg->mark[tg->marks].at = tg->run.at;
			tg->mark[tg->marks++].us = ktime_us_delta(ktime_get(), tg->begun);
		}
		if (end) {
			tg->err = min(end, 0);
			tg->running = false;
			wake_up_all(&tg->wait);
			break;
		}
		if (at == tg->run.at || j == 10)	/* (something began just now: the short steps are done at once) */
			break;
		udelay(1);
	}
	spin_unlock_irqrestore(&tg->run_lock, flags);
}

static void tg_told(void *p) { tg_look(p, false); }	/* the DMA's interrupt */

static irqreturn_t tg_irq(int irq, void *p)
{
	struct tg_device *tg = p; u32 f;

#ifndef TG_FAKE
	if (tg->two_irqs)
		writel(3, tg->io + 0x61c);	/* (before the look: what comes later asks again) */
#endif
	f = tg_readl(tg) & TG_ST_FIELD;
	if (f != tg->field) {
		tg->field = f;
		tg_cursor_blank(tg);
		if (READ_ONCE(tg->vblank_on))
			drm_crtc_handle_vblank(&tg->pipe.crtc);
	}
	tg_look(tg, false);
	return IRQ_HANDLED;
}

/* (a job that begins on another CPU may start the timer while it is here: then its time is set already. run_lock: tg_job_do starts it under that) */
static void tg_again(struct tg_device *tg, ktime_t in)
{
	unsigned long flags;

	spin_lock_irqsave(&tg->run_lock, flags);
	if (!hrtimer_is_queued(&tg->timer))
		hrtimer_forward_now(&tg->timer, in);
	spin_unlock_irqrestore(&tg->run_lock, flags);
}

static enum hrtimer_restart tg_timer(struct hrtimer *t)
{
	struct tg_device *tg = container_of(t, struct tg_device, timer); ktime_t now = ktime_get();

	if (tg->irq > 0) {		/* (triangles started by a register, not by a launch list, end without an interrupt) */
		tg_look(tg, true);
		if (!READ_ONCE(tg->running))
			return HRTIMER_NORESTART;
		tg_again(tg, READ_ONCE(tg->all_irq) ? TG_LATE : TG_BUSY);
		return HRTIMER_RESTART;
	}
	if (ktime_after(now, tg->next_frame)) {
		tg->next_frame = ktime_add(now, TG_FRAME);
		tg_cursor_blank(tg);
		if (READ_ONCE(tg->vblank_on))
			drm_crtc_handle_vblank(&tg->pipe.crtc);
	}
	tg_look(tg, false);
	tg_again(tg, READ_ONCE(tg->running) ? TG_BUSY : TG_TICK);
	return HRTIMER_RESTART;
}

/* ---- jobs */

static const char *tg_fence_driver(struct dma_fence *f) { return "tinygpu"; }
static const char *tg_fence_timeline(struct dma_fence *f) { return "jobs"; }
static void tg_job_free(struct tg_job *job);
static void tg_fence_release(struct dma_fence *f)
{
	struct tg_job *job = container_of(f, struct tg_job, fence);

	kfree_rcu(job, fence.rcu);
}
static const struct dma_fence_ops tg_fence_ops = {
	.get_driver_name = tg_fence_driver, .get_timeline_name = tg_fence_timeline, .release = tg_fence_release,
};

static void tg_unpin_one(struct drm_gem_object *o)	/* (drm_gem_vram_unpin() gives up when a signal waits, and the buffer would stay pinned) */
{
	struct ttm_buffer_object *b = &drm_gem_vram_of_gem(o)->bo;

	ttm_bo_reserve(b, false, false, NULL);		/* (without interruption: it can not fail) */
	ttm_bo_unpin(b);
	ttm_bo_unreserve(b);				/* (back into the list of those that may be moved out) */
}

static void tg_unpin(struct tg_job *job)
{
	while (job->pinned)
		tg_unpin_one(job->obj[--job->pinned]);
}

static void tg_job_free(struct tg_job *job)		/* all but the fence, which others may still hold */
{
	u32 j;

	for (j = 0; job->map && j < job->nbo; j++)
		if (job->map[j])
			iounmap(job->map[j]);
	tg_unpin(job);
	for (j = 0; job->obj && j < job->nbo; j++)
		if (job->obj[j])
			drm_gem_object_put(job->obj[j]);
	dma_fence_put(job->in);
	kvfree(job->map); kvfree(job->obj); kvfree(job->range); kvfree(job->rel); kvfree(job->cmds); kvfree(job->ops); kvfree(job->desc);
	job->map = NULL; job->obj = NULL; job->range = NULL; job->rel = NULL; job->cmds = NULL; job->ops = NULL; job->desc = NULL; job->in = NULL;
}

/* The buffers that words are written in are mapped (tg_map), and tg_check() has looked at every place */
static void tg_write_relocs(struct tg_job *job)
{
	u32 j, base = TG_SHADER_BASE(job->tg->wide ? TG_WIDE_MEMORY : TG_MEMORY);

	for (j = 0; j < job->nrel; j++) {
		const struct drm_tinygpu_reloc *r = job->rel + j; u32 v = tg_reloc_value(r, job->range, base);

		if (r->where == TINYGPU_RELOC_CMDS)
			job->cmds[r->at] = v;
		else
			writel_relaxed(v, job->map[r->where] + 4 * r->at);
	}
}

/* after a job that does not end: registers, caches and the list's state are as after the start (every job sets what it needs); the memory and the screen stay */
static bool tg_recover(struct tg_device *tg)
{
	unsigned int k;

	if (!(tg_readl(tg) & TG_ST_HAS_RESET))
		return false;
	tg_writel(tg, TG_IO_CTRL(0), 8);
	for (k = 0; k < 1000; k++) {			/* (some 80 us) */
		usleep_range(20, 50);
		if (!(tg_readl(tg) & (TG_ST_RESETS | TG_ST_BUSY | TG_ST_MEM | TG_ST_REG_PEND)))
			break;
	}
	if (k == 1000)
		return false;
#ifndef TG_FAKE
	if (tg->two_irqs)
		writel(1, tg->io + 0x61c);
#endif
	return true;
}

static int tg_job_do(struct tg_job *job)
{
	struct tg_device *tg = job->tg; bool done;

	if (READ_ONCE(tg->dead))
		return -EIO;
	tg_write_relocs(job);
	tg->run.op = job->ops; tg->run.at = 0;
	tg->run.n = tg_build(job->cmds, job->words, job->desc, tg->pool + TG_REGION, tg->pool, job->ops, job->caps);
	memcpy_toio(tg->own + TG_REGION, job->desc, 4 * job->count.words);
	WRITE_ONCE(tg->all_irq, (tg->pass_irq || job->caps & TG_CAP_ONE_LIST) && (!job->count.copies || tg->dma_now->tells(tg->dma)));
	tg->err = 0; tg->marks = 0; tg->begun = ktime_get();
	mb();						/* (the AE350 writes back and empties its data cache here: the GPU reads the memory) */
	spin_lock_irq(&tg->run_lock);
	tg->running = true;
	spin_unlock_irq(&tg->run_lock);
	tg_look(tg, false);
	spin_lock_irq(&tg->run_lock);
	if (tg->running)
		hrtimer_start(&tg->timer, tg->irq > 0 && tg->all_irq ? TG_LATE : TG_BUSY, HRTIMER_MODE_REL);
	spin_unlock_irq(&tg->run_lock);
	done = wait_event_idle_timeout(tg->wait, !READ_ONCE(tg->running), msecs_to_jiffies(timeout_ms));
	spin_lock_irq(&tg->run_lock);			/* (the interrupt does not look at ops from here on) */
	tg->running = false;
	spin_unlock_irq(&tg->run_lock);
	mb();						/* (.. and here: nothing old may be left of what the GPU has written. After copies the DMA's STAT was read, tg_copied: that has to come before) */
	if (trace) {
		char s[256]; int n = 0; u32 j;

		trace--;
		for (j = 0; j < tg->marks && n < sizeof(s) - 24; j++)
			n += scnprintf(s + n, sizeof(s) - n, " %u:%u", tg->mark[j].at, tg->mark[j].us);
		drm_info(&tg->drm, "job %llu, %u launches, %u steps:%s; sent %lld begun %lld\n", job->seqno, job->count.launches, tg->run.n, s, ktime_to_us(job->sent), ktime_to_us(tg->begun));
	}
	if (!done && tg->run.at < tg->run.n && job->ops[tg->run.at].kind == TG_WAIT_COPY) {	/* the DMA hangs, the GPU has nothing to do */
		bool again = !tg->dma_now->stop(tg->dma, TG_DMA_COPY);

		mb();
		drm_err(&tg->drm, "job %llu hangs in a copy at step %u of %u: %s\n", job->seqno, tg->run.at, tg->run.n,
			again ? "the DMA was stopped, the next jobs go on" : "it does not stop, so the GPU is not used any more");
		if (!again)
			WRITE_ONCE(tg->dead, true);
		return -EIO;
	}
	if (done && tg->err) {
		drm_err(&tg->drm, "job %llu: a copy failed at step %u of %u: %d\n", job->seqno, tg->run.at, tg->run.n, tg->err);
		return -EIO;
	}
	if (!done) {
		u32 st = tg_readl(tg); bool again = tg_recover(tg);

		/* (circuits without the reset: nothing ends its accesses to the memory, so no job after this one) */
		drm_err(&tg->drm, "job %llu hangs at step %u of %u, status %08x: %s\n", job->seqno, tg->run.at, tg->run.n, st,
			again ? "the GPU was reset, the next jobs go on" : "the GPU is not used any more");
		if (!again)
			WRITE_ONCE(tg->dead, true);
		return -EIO;
	}
	return 0;
}

static void tg_job_work(struct work_struct *w)
{
	struct tg_job *job = container_of(w, struct tg_job, work); struct tg_device *tg = job->tg; int ret = 0; bool mark, copies;

	if (job->in) {
		ret = dma_fence_wait(job->in, false);
		if (!ret)
			ret = min(0, dma_fence_get_status(job->in));
	}
	mark = dma_fence_begin_signalling();		/* (lockdep looks at what is done from here on) */
	if (!ret && job->count.copies)			/* (nobody holds the channel for long: who does may not wait for a fence) */
		tg->dma_now->lock(tg->dma, TG_DMA_COPY, tg_told, tg);
	copies = !ret && job->count.copies;
	if (!ret)
		ret = tg_job_do(job);
	if (copies)
		tg->dma_now->unlock(tg->dma, TG_DMA_COPY);
	/* a GPU that hangs may still write: the job's buffers stay where they are until the driver goes (tg_stop) */
	if (READ_ONCE(tg->dead) && !tg->lost && job->pinned) {
		tg->lost = job->obj; tg->lost_n = job->pinned;
		job->obj = NULL; job->pinned = 0;
	}
	if (ret)
		dma_fence_set_error(&job->fence, ret);
	dma_fence_signal(&job->fence);
	dma_fence_end_signalling(mark);
	tg_job_free(job);				/* (takes the buffers' locks: after the signal) */
	if (ret)
		WRITE_ONCE(tg->failed[tg->nfailed++ % ARRAY_SIZE(tg->failed)], job->seqno);
	smp_wmb();					/* (failed before finished) */
	WRITE_ONCE(tg->finished, job->seqno);
	wake_up_all(&tg->wait);
	dma_fence_put(&job->fence);
}

/* The shared DMA's driver may come after this one, or never. It can not go while this one is there (symbol_get) */
static void tg_find_dma(struct tg_device *tg)
{
	const struct tg_dma_now *d; struct tg_dma *t;

	if (smp_load_acquire(&tg->dma))
		return;
	mutex_lock(&tg->dma_find);
	d = tg->dma ? NULL : symbol_get(tg_dma_now);
	t = d ? d->get() : NULL;
	if (t) {
#ifdef TG_FAKE
		tg_fake_dma();
#endif
		tg->dma_now = d; tg->dma_caps = TG_CAP_COPY | (d->can_merge(t) ? TG_CAP_MERGE : 0) | (d->can_half(t) ? TG_CAP_HALF : 0) | (d->can_split(t) ? TG_CAP_SPLIT : 0);
		smp_store_release(&tg->dma, t);
		drm_info(&tg->drm, "copies by the shared DMA\n");
	} else if (d) {
		symbol_put(tg_dma_now);
	}
	mutex_unlock(&tg->dma_find);
}

static u32 tg_dma_caps(struct tg_device *tg) { return READ_ONCE(dma_copies) && smp_load_acquire(&tg->dma) ? tg->dma_caps : 0; }

/* Frames stay pinned for long while they are shown: at the upper end, so that the rest is one piece */
static int tg_pin_one(struct drm_gem_vram_object *g)
{
	return drm_gem_vram_pin(g, DRM_GEM_VRAM_PL_FLAG_VRAM | (g->bo.page_alignment > 1 || tg_bo_of(&g->bo.base)->stays ? DRM_GEM_VRAM_PL_FLAG_TOPDOWN : 0));
}

static int tg_pin(struct tg_job *job)
{
	int ret; s64 at;

	while (job->pinned < job->nbo) {
		struct drm_gem_vram_object *g = drm_gem_vram_of_gem(job->obj[job->pinned]);

		ret = tg_pin_one(g);
		if (ret)
			return ret;
		at = drm_gem_vram_offset(g);
		job->range[job->pinned++].addr = at;
		if (at < 0)
			return at;
	}
	return 0;
}

/* the buffers that stay from their first job on: pinned once more, until they are freed (tg_bo_free) */
static int tg_place(struct tg_job *job)
{
	struct tg_device *tg = job->tg; u32 j; int ret;

	for (j = 0; j < job->nbo; j++) {
		struct tg_bo *b = tg_bo_of(job->obj[j]); u32 size = job->obj[j]->size;

		if (!b->stays || b->placed)
			continue;
		if (size > tg->pool / 2 - (u32)atomic_read(&tg->staying))
			return -ENOSPC;
		ret = drm_gem_vram_pin(&b->g, 0);	/* (it is pinned: only the count goes up) */
		if (ret)
			return ret;
		b->placed = true; atomic_add(size, &tg->staying);
	}
	return 0;
}

static int tg_map(struct tg_job *job)			/* (each buffer for itself: a 32-bit kernel has no room for all of a large memory) */
{
	u32 j;

	for (j = 0; j < job->nrel; j++) {
		u32 w = job->rel[j].where;

		if (w == TINYGPU_RELOC_CMDS || job->map[w])
			continue;
		job->map[w] = ioremap_wc(job->tg->base + job->range[w].addr, job->range[w].size);
		if (!job->map[w])
			return -ENOMEM;
	}
	return 0;
}

static int tg_ioctl_submit(struct drm_device *drm, void *data, struct drm_file *file)
{
	struct tg_device *tg = to_tg(drm); struct drm_tinygpu_submit *a = data; struct drm_syncobj *out = NULL;
	struct tg_job *job; u32 *handles = NULL, j, err; int ret; struct ww_acquire_ctx ctx;

	if (READ_ONCE(tg->dead))
		return -EIO;
	if (a->flags || !a->cmd_words || a->cmd_words > TG_MAX_CMD_WORDS || a->reloc_count > TG_MAX_RELOCS || !a->bo_count || a->bo_count > TG_MAX_BOS)
		return -EINVAL;
	job = kzalloc(sizeof(*job), GFP_KERNEL);
	if (!job)
		return -ENOMEM;
	INIT_WORK(&job->work, tg_job_work);
	job->tg = tg; job->words = a->cmd_words; job->nrel = a->reloc_count; job->nbo = a->bo_count;
	job->cmds = vmemdup_user(u64_to_user_ptr(a->cmds), 4 * job->words);
	if (IS_ERR(job->cmds)) {
		ret = PTR_ERR(job->cmds); job->cmds = NULL;
		goto fail;
	}
	if (job->nrel) {
		job->rel = vmemdup_user(u64_to_user_ptr(a->relocs), sizeof(*job->rel) * job->nrel);
		if (IS_ERR(job->rel)) {
			ret = PTR_ERR(job->rel); job->rel = NULL;
			goto fail;
		}
	}
	handles = vmemdup_user(u64_to_user_ptr(a->bos), 4 * job->nbo);
	if (IS_ERR(handles)) {
		ret = PTR_ERR(handles); handles = NULL;
		goto fail;
	}
	job->obj = kvcalloc(job->nbo, sizeof(*job->obj), GFP_KERNEL);
	job->range = kvcalloc(job->nbo, sizeof(*job->range), GFP_KERNEL);
	job->map = kvcalloc(job->nbo, sizeof(*job->map), GFP_KERNEL);
	if (!job->obj || !job->range || !job->map) {
		ret = -ENOMEM;
		goto fail;
	}
	for (j = 0; j < job->nbo; j++) {
		u32 q;

		for (q = 0; q < j; q++)			/* (one twice could not be locked twice) */
			if (handles[q] == handles[j]) {
				ret = -EINVAL;
				goto fail;
			}
		job->obj[j] = drm_gem_object_lookup(file, handles[j]);
		if (!job->obj[j]) {
			ret = -ENOENT;
			goto fail;
		}
		job->range[j].size = job->obj[j]->size;
	}
	job->caps = (READ_ONCE(one_list) ? tg->caps : tg->caps & ~TG_CAP_ONE_LIST) | (fixed_size ? TG_CAP_FIXED : 0) | (READ_ONCE(any_count) ? TG_CAP_ANY : 0) | tg_dma_caps(tg);
	ret = tg_check(job->cmds, job->words, job->rel, job->nrel, job->range, job->nbo, &job->count, &err, job->caps);
	if (!ret && job->count.words > TG_MAX_DESC && job->caps & TG_CAP_ONE_LIST) {	/* (passes need no room if registers start them) */
		job->caps &= ~TG_CAP_ONE_LIST;
		ret = tg_check(job->cmds, job->words, job->rel, job->nrel, job->range, job->nbo, &job->count, &err, job->caps);
	}
	if (!ret && job->count.words > TG_MAX_DESC)
		ret = -E2BIG;
	if (ret) {
		drm_dbg(drm, "job refused at word %u\n", err);
		goto fail;
	}
	job->ops = kvmalloc_array(job->count.ops, sizeof(*job->ops), GFP_KERNEL);
	job->desc = kvcalloc(max(job->count.words, 1u), 4, GFP_KERNEL);
	if (!job->ops || !job->desc) {
		ret = -ENOMEM;
		goto fail;
	}
	if (a->in_sync) {
		ret = drm_syncobj_find_fence(file, a->in_sync, 0, 0, &job->in);
		if (ret)
			goto fail;
	}
	if (a->out_sync) {
		out = drm_syncobj_find(file, a->out_sync);
		if (!out) {
			ret = -ENOENT;
			goto fail;
		}
	}

	ret = mutex_lock_interruptible(&tg->submit_lock);
	if (ret)
		goto fail;
	ret = tg_pin(job);
	if (ret == -ENOMEM || ret == -ENOSPC) {		/* no room beside the jobs before it: alone, then */
		tg_unpin(job);
		ret = wait_event_interruptible(tg->wait, READ_ONCE(tg->finished) == tg->submitted);
		if (!ret)
			ret = tg_pin(job);
		if (ret == -ENOMEM || ret == -ENOSPC) {	/* room, but in pieces: all out but what is shown, and in again side by side */
			struct ttm_device *ttm = &drm->vram_mm->bdev;

			tg_unpin(job);
			ret = ttm_resource_manager_evict_all(ttm, ttm_manager_type(ttm, TTM_PL_VRAM));
			if (!ret)
				ret = tg_pin(job);
		}
	}
	if (!ret)
		ret = tg_place(job);
	if (!ret)
		ret = tg_map(job);
	if (ret)
		goto fail_lock;
	ret = drm_gem_lock_reservations(job->obj, job->nbo, &ctx);
	if (ret)
		goto fail_lock;
	for (j = 0; j < job->nbo && !ret; j++)
		ret = dma_resv_reserve_fences(job->obj[j]->resv, 1);
	if (ret) {
		drm_gem_unlock_reservations(job->obj, job->nbo, &ctx);
		goto fail_lock;
	}
	job->seqno = ++tg->submitted; job->sent = ktime_get();
	dma_fence_init(&job->fence, &tg_fence_ops, &tg->fence_lock, tg->fence_context, job->seqno);
	for (j = 0; j < job->nbo; j++)			/* (which ones it writes is not said: all) */
		dma_resv_add_fence(job->obj[j]->resv, &job->fence, DMA_RESV_USAGE_WRITE);
	drm_gem_unlock_reservations(job->obj, job->nbo, &ctx);
	if (out)
		drm_syncobj_replace_fence(out, &job->fence);
	a->seqno = job->seqno;
	queue_work(tg->queue, &job->work);		/* (job is the queue's from here on) */
	mutex_unlock(&tg->submit_lock);
	if (out)
		drm_syncobj_put(out);
	kvfree(handles);
	return 0;

fail_lock:
	mutex_unlock(&tg->submit_lock);
fail:
	if (out)
		drm_syncobj_put(out);
	tg_job_free(job);
	kvfree(handles);
	kfree(job);
	return ret;
}

static int tg_ioctl_wait(struct drm_device *drm, void *data, struct drm_file *file)
{
	struct tg_device *tg = to_tg(drm); struct drm_tinygpu_wait *a = data; long t; u32 k;

	if (a->timeout_ns < 0)
		return -EINVAL;
	/* (its number has to have been given out: else the wait would be for a job that nobody sent) */
	mutex_lock(&tg->submit_lock);
	t = a->seqno <= tg->submitted;
	mutex_unlock(&tg->submit_lock);
	if (!t)
		return -EINVAL;
	t = wait_event_interruptible_timeout(tg->wait, READ_ONCE(tg->finished) >= a->seqno, nsecs_to_jiffies(a->timeout_ns) + 1);
	if (t < 0)
		return t;
	if (!t)
		return -ETIME;
	smp_rmb();
	for (k = 0; k < ARRAY_SIZE(tg->failed); k++)
		if (a->seqno && READ_ONCE(tg->failed[k]) == a->seqno)
			return -EIO;
	return READ_ONCE(tg->dead) ? -EIO : 0;
}

/* ---- buffers */

static struct drm_gem_object *tg_bo_new(struct drm_device *drm, size_t size)
{
	struct tg_bo *b = kzalloc(sizeof(*b), GFP_KERNEL);

	BUILD_BUG_ON(offsetof(struct tg_bo, g));	/* (the helper frees what it takes for its own) */
	return b ? &b->g.bo.base : ERR_PTR(-ENOMEM);
}

static void tg_bo_free(struct drm_gem_object *o)	/* (no job has it any more: each holds its buffers) */
{
	struct tg_device *tg = to_tg(o->dev); struct tg_bo *b = tg_bo_of(o);

	if (b->placed) {
		tg_unpin_one(o); atomic_sub(o->size, &tg->staying);
	}
	tg->gem_free(o);
}

static int tg_ioctl_create(struct drm_device *drm, void *data, struct drm_file *file)
{
	struct drm_tinygpu_gem_create *a = data; struct drm_gem_vram_object *g; int ret;

	if (!a->size || a->size > to_tg(drm)->pool || a->flags & ~(TINYGPU_BO_SCANOUT | TINYGPU_BO_PROGRAM | TINYGPU_BO_STAYS) || a->pad)
		return -EINVAL;
	a->size = PAGE_ALIGN(a->size);			/* (pages of 4 KB: programs lie right anyway) */
	g = drm_gem_vram_create(drm, a->size, a->flags & TINYGPU_BO_SCANOUT ? (256 << 10) >> PAGE_SHIFT : 0);
	if (IS_ERR(g))
		return PTR_ERR(g);
	if (a->flags & TINYGPU_BO_STAYS) {		/* (all others have the helper's functions as they are) */
		tg_bo_of(&g->bo.base)->stays = true;
		g->bo.base.funcs = &to_tg(drm)->gem_funcs;
	}
	ret = drm_gem_handle_create(file, &g->bo.base, &a->handle);
	drm_gem_object_put(&g->bo.base);
	return ret;
}

static int tg_ioctl_mmap(struct drm_device *drm, void *data, struct drm_file *file)
{
	struct drm_tinygpu_gem_mmap *a = data; struct drm_gem_object *o;

	if (a->pad)
		return -EINVAL;
	o = drm_gem_object_lookup(file, a->handle);
	if (!o)
		return -ENOENT;
	a->offset = drm_vma_node_offset_addr(&o->vma_node);
	drm_gem_object_put(o);
	return 0;
}

static int tg_ioctl_info(struct drm_device *drm, void *data, struct drm_file *file)
{
	u32 dma;

	tg_find_dma(to_tg(drm));
	dma = tg_dma_caps(to_tg(drm));
	*(struct drm_tinygpu_info *)data = (struct drm_tinygpu_info){ .memory = to_tg(drm)->pool, .threads = TG_THREADS, .width = fixed_size ? TG_WIDTH : TG_MAX_PICTURE, .height = fixed_size ? TG_HEIGHT : TG_MAX_PICTURE, .stride = TG_STRIDE,
		.features = TINYGPU_INFO_STAYS | TINYGPU_INFO_NEIGHBOURS | (to_tg(drm)->caps & TG_CAP_ONCHIP ? TINYGPU_INFO_DMA | TINYGPU_INFO_SHORT_RECORDS : 0) | (to_tg(drm)->caps & TG_CAP_ONE_LIST && READ_ONCE(one_list) ? TINYGPU_INFO_ONE_LIST | TINYGPU_INFO_GROUPS : 0) |
			(to_tg(drm)->caps & TG_CAP_FIELDS ? TINYGPU_INFO_FIELDS : 0) | (to_tg(drm)->caps & TG_CAP_PIXELS ? TINYGPU_INFO_PIXELS : 0) |
			(to_tg(drm)->caps & TG_CAP_LD2 ? TINYGPU_INFO_LD2 : 0) | (to_tg(drm)->caps & TG_CAP_ST2 ? TINYGPU_INFO_ST2 : 0) | (to_tg(drm)->caps & TG_CAP_LD4 ? TINYGPU_INFO_LD4 : 0) | (to_tg(drm)->caps & TG_CAP_LONG ? TINYGPU_INFO_LONG : 0) | (to_tg(drm)->caps & TG_CAP_FUNCTIONS ? TINYGPU_INFO_FUNCTIONS : 0) |
			(dma & TG_CAP_COPY ? TINYGPU_INFO_COPY : 0) | (dma & TG_CAP_MERGE ? TINYGPU_INFO_MERGE : 0) | (dma & TG_CAP_HALF ? TINYGPU_INFO_HALF : 0) };
	return 0;
}

static const struct drm_ioctl_desc tg_ioctls[] = {
	DRM_IOCTL_DEF_DRV(TINYGPU_GEM_CREATE, tg_ioctl_create, DRM_RENDER_ALLOW),
	DRM_IOCTL_DEF_DRV(TINYGPU_GEM_MMAP, tg_ioctl_mmap, DRM_RENDER_ALLOW),
	DRM_IOCTL_DEF_DRV(TINYGPU_SUBMIT, tg_ioctl_submit, DRM_RENDER_ALLOW),
	DRM_IOCTL_DEF_DRV(TINYGPU_WAIT, tg_ioctl_wait, DRM_RENDER_ALLOW),
	DRM_IOCTL_DEF_DRV(TINYGPU_INFO, tg_ioctl_info, DRM_RENDER_ALLOW),
};

static int tg_dumb_create(struct drm_file *file, struct drm_device *drm, struct drm_mode_create_dumb *a)
{
	/* (a picture for the pointer: the old call for it takes the rows to be next to each other) */
	return drm_gem_vram_fill_create_dumb(file, drm, (256 << 10) >> PAGE_SHIFT, a->bpp == 32 && a->width <= TG_CURSOR ? 4 : TG_STRIDE, a);
}

/* ---- the screen: 640 x 480, 60 times a second, nothing to set but which frame */

static const struct drm_display_mode tg_mode = {
	DRM_MODE("640x480", DRM_MODE_TYPE_DRIVER | DRM_MODE_TYPE_PREFERRED, 25175, 640, 656, 752, 800, 0, 480, 490, 492, 525, 0, DRM_MODE_FLAG_NHSYNC | DRM_MODE_FLAG_NVSYNC)
};

#include "tinygpu_cursor.c"

static int tg_get_modes(struct drm_connector *c)
{
	struct drm_display_mode *m = drm_mode_duplicate(c->dev, &tg_mode);

	if (!m)
		return 0;
	/* millimetres for 96 dots an inch, whatever the screen is. With 0 WebKitGTK divides by it: every page but the first is enlarged without end */
	c->display_info.width_mm = DIV_ROUND_CLOSEST(TG_WIDTH * 254, 960); c->display_info.height_mm = DIV_ROUND_CLOSEST(TG_HEIGHT * 254, 960);
	drm_mode_probed_add(c, m);
	return 1;
}

static enum drm_mode_status tg_mode_valid(struct drm_simple_display_pipe *p, const struct drm_display_mode *m)
{
	return m->hdisplay == TG_WIDTH && m->vdisplay == TG_HEIGHT ? MODE_OK : MODE_BAD;
}

static int tg_pipe_check(struct drm_simple_display_pipe *p, struct drm_plane_state *ps, struct drm_crtc_state *cs)
{
	/* the frame begins at a multiple of 256 KB, its rows are 2048 bytes apart */
	return ps->fb && (ps->fb->pitches[0] != TG_STRIDE || ps->fb->offsets[0] || ps->src_x || ps->src_y) ? -EINVAL : 0;
}

static int tg_prepare_fb(struct drm_simple_display_pipe *p, struct drm_plane_state *ps)
{
	struct drm_gem_vram_object *g = ps->fb ? drm_gem_vram_of_gem(ps->fb->obj[0]) : NULL; int ret;

	ret = g ? tg_pin_one(g) : 0;			/* (says where; the helper's own pin is the one that stays) */
	if (ret)
		return ret;
	ret = drm_gem_vram_simple_display_pipe_prepare_fb(p, ps);
	if (g)
		drm_gem_vram_unpin(g);
	if (g && !ret) {				/* (for the pointer; the mapping stays the same one as long as the frame is pinned) */
		struct iosys_map map;

		ret = drm_gem_vmap_unlocked(ps->fb->obj[0], &map);
		if (ret)
			drm_gem_vram_simple_display_pipe_cleanup_fb(p, ps);
	}
	return ret;
}

static void tg_cleanup_fb(struct drm_simple_display_pipe *p, struct drm_plane_state *ps)
{
	struct drm_framebuffer *now = p->plane.state->fb; struct drm_gem_object *obj = ps->fb ? ps->fb->obj[0] : NULL; struct iosys_map map;

	if (!obj)
		return;
	if (!now || now->obj[0] != obj)
		tg_cursor_forget(to_tg(p->crtc.dev), obj);
	map = drm_gem_vram_of_gem(obj)->map;		/* (a copy: the call empties what it is given) */
	drm_gem_vunmap_unlocked(obj, &map);
	drm_gem_vram_simple_display_pipe_cleanup_fb(p, ps);
}

static void tg_show(struct drm_simple_display_pipe *p)
{
	struct tg_device *tg = to_tg(p->crtc.dev); struct drm_framebuffer *fb = p->plane.state->fb; s64 at;

	if (!fb)
		return;
	at = drm_gem_vram_offset(drm_gem_vram_of_gem(fb->obj[0]));
	if (WARN_ON(at < 0 || at & ((256 << 10) - 1)))
		return;
	tg_cursor_frame(tg, fb->obj[0], drm_gem_vram_of_gem(fb->obj[0])->map.vaddr_iomem);
	tg_writel(tg, TG_IO_SHOW, (u32)at >> 18 | (tg->wide ? BIT(31) : 32));	/* (taken at the next blanking) */
}

static void tg_pipe_update(struct drm_simple_display_pipe *p, struct drm_plane_state *old)
{
	struct drm_crtc *crtc = &p->crtc; struct drm_pending_vblank_event *ev = crtc->state->event;

	tg_show(p);
	if (trace && p->plane.state->fb)
		drm_info(crtc->dev, "frame %u set at %lld\n", p->plane.state->fb->base.id, ktime_to_us(ktime_get()));
	if (!ev)
		return;
	crtc->state->event = NULL;
	spin_lock_irq(&crtc->dev->event_lock);
	if (crtc->state->active && !drm_crtc_vblank_get(crtc))
		drm_crtc_arm_vblank_event(crtc, ev);
	else
		drm_crtc_send_vblank_event(crtc, ev);
	spin_unlock_irq(&crtc->dev->event_lock);
}

static void tg_pipe_enable(struct drm_simple_display_pipe *p, struct drm_crtc_state *cs, struct drm_plane_state *ps)
{
	drm_crtc_vblank_on(&p->crtc);
	tg_show(p);
}

static void tg_pipe_disable(struct drm_simple_display_pipe *p) { drm_crtc_vblank_off(&p->crtc); tg_cursor_forget(to_tg(p->crtc.dev), NULL); }
static int tg_vblank_enable(struct drm_simple_display_pipe *p) { WRITE_ONCE(to_tg(p->crtc.dev)->vblank_on, true); return 0; }
static void tg_vblank_disable(struct drm_simple_display_pipe *p) { WRITE_ONCE(to_tg(p->crtc.dev)->vblank_on, false); }

static const struct drm_simple_display_pipe_funcs tg_pipe_funcs = {
	.mode_valid = tg_mode_valid, .check = tg_pipe_check, .enable = tg_pipe_enable, .disable = tg_pipe_disable, .update = tg_pipe_update,
	.prepare_fb = tg_prepare_fb, .cleanup_fb = tg_cleanup_fb,
	.enable_vblank = tg_vblank_enable, .disable_vblank = tg_vblank_disable,
};
static const struct drm_connector_helper_funcs tg_connector_helper = { .get_modes = tg_get_modes };
static const struct drm_connector_funcs tg_connector_funcs = {
	.fill_modes = drm_helper_probe_single_connector_modes, .destroy = drm_connector_cleanup, .reset = drm_atomic_helper_connector_reset,
	.atomic_duplicate_state = drm_atomic_helper_connector_duplicate_state, .atomic_destroy_state = drm_atomic_helper_connector_destroy_state,
};
static const struct drm_mode_config_funcs tg_mode_funcs = {
	.fb_create = drm_gem_fb_create, .mode_valid = drm_vram_helper_mode_valid, .atomic_check = drm_atomic_helper_check, .atomic_commit = drm_atomic_helper_commit,
};

static int tg_screen(struct tg_device *tg)
{
	static const u32 formats[] = { DRM_FORMAT_RGB565 }; static const u64 modifiers[] = { DRM_FORMAT_MOD_LINEAR, DRM_FORMAT_MOD_INVALID };
	struct drm_device *drm = &tg->drm; int ret = drmm_mode_config_init(drm);

	if (ret)
		return ret;
	tg->cursor = drmm_kzalloc(drm, sizeof(*tg->cursor), GFP_KERNEL);
	if (!tg->cursor)
		return -ENOMEM;
	spin_lock_init(&tg->cursor->lock); tg->cursor->shown = tg->cursor->put; tg->cursor->next = tg->cursor->put + 1;
	drm->mode_config.min_width = drm->mode_config.min_height = 1;	/* (the pointer) */
	drm->mode_config.max_width = TG_WIDTH; drm->mode_config.max_height = TG_HEIGHT;
	drm->mode_config.preferred_depth = 16;
	drm->mode_config.funcs = &tg_mode_funcs;
	drm_connector_helper_add(&tg->connector, &tg_connector_helper);
	ret = drm_connector_init(drm, &tg->connector, &tg_connector_funcs, DRM_MODE_CONNECTOR_HDMIA);
	if (ret)
		return ret;
	ret = drm_simple_display_pipe_init(drm, &tg->pipe, &tg_pipe_funcs, formats, ARRAY_SIZE(formats), modifiers, &tg->connector);
	if (ret)
		return ret;
	ret = tg_cursor_init(tg);
	if (ret)
		return ret;
	ret = drm_vblank_init(drm, 1);
	if (!ret)
		drm_mode_config_reset(drm);
	return ret;
}

/* ---- the device */

DEFINE_DRM_GEM_FOPS(tg_fops);
static const struct drm_driver tg_driver = {
	.driver_features = DRIVER_GEM | DRIVER_RENDER | DRIVER_MODESET | DRIVER_ATOMIC | DRIVER_SYNCOBJ,
	.fops = &tg_fops, .gem_create_object = tg_bo_new, .ioctls = tg_ioctls, .num_ioctls = ARRAY_SIZE(tg_ioctls),
	.dumb_create = tg_dumb_create, .dumb_map_offset = drm_gem_ttm_dumb_map_offset,
	.name = "tinygpu", .desc = "tiny-gpu, Tang Console 138K", .date = "20261230", .major = 0, .minor = 1,
};

static void tg_stop(void *p)
{
	struct tg_device *tg = p;

	destroy_workqueue(tg->queue);
	hrtimer_cancel(&tg->timer);			/* (after the last job: each one starts it) */
	while (tg->lost_n) {
		struct drm_gem_object *o = tg->lost[--tg->lost_n];

		tg_unpin_one(o); drm_gem_object_put(o);
	}
	kvfree(tg->lost);
	if (tg->dma)
		symbol_put(tg_dma_now);
	if (tg->zero) {
		tg_unpin_one(&tg->zero->bo.base); drm_gem_vram_put(tg->zero);
	}
}

/* What the circuit can do, and what follows from that before there are any buffers */
static int tg_ask(struct tg_device *tg)
{
	struct drm_gem_vram_object *g; u32 st = tg_readl(tg); int ret;

	tg->caps = TG_CAPS(st) | TG_CAPS_MARKS(tg_marks(tg)); tg->pass_irq = st & TG_ST_PASS_IRQ;
	g = drm_gem_vram_create(&tg->drm, PAGE_SIZE, 0);
	if (IS_ERR(g))
		return PTR_ERR(g);
	tg->gem_funcs = *g->bo.base.funcs; tg->gem_free = tg->gem_funcs.free; tg->gem_funcs.free = tg_bo_free;
	ret = tg->caps & TG_CAP_ONCHIP ? drm_gem_vram_pin(g, DRM_GEM_VRAM_PL_FLAG_VRAM) : 0;	/* (the first one: it gets the first page) */
	if (ret || !(tg->caps & TG_CAP_ONCHIP)) {
		drm_gem_vram_put(g);
		return ret;
	}
	tg->zero = g;
	return WARN_ON(drm_gem_vram_offset(g)) ? -ENXIO : 0;
}

static int tg_probe(struct platform_device *pdev)
{
	struct device *dev = &pdev->dev; struct tg_device *tg; struct device_node *np; struct reserved_mem *mem; u32 size; int ret;

	tg = devm_drm_dev_alloc(dev, &tg_driver, struct tg_device, drm);
	if (IS_ERR(tg))
		return PTR_ERR(tg);
	platform_set_drvdata(pdev, tg);
	tg->io = devm_platform_ioremap_resource(pdev, 0);
	if (IS_ERR(tg->io))
		return PTR_ERR(tg->io);
	tg->wide = of_device_is_compatible(dev->of_node, "tinygpu,console138k-wide");
	size = tg->wide ? TG_WIDE_MEMORY : TG_MEMORY; tg->pool = size - TG_REGION - TG_DESC;
	np = of_parse_phandle(dev->of_node, "memory-region", 0);
	mem = np ? of_reserved_mem_lookup(np) : NULL;
	of_node_put(np);
	if (!mem || !TG_BASE_OK(mem->base) || mem->size < size)
		return dev_err_probe(dev, -EINVAL, "memory-region has to be at the start of the DDR3, %u MB\n", size >> 20);
	/* (the kernel goes on when it could not keep the region free: then it is in use, and the GPU would write over that) */
	if (region_intersects(mem->base, size, IORESOURCE_SYSTEM_RAM, IORES_DESC_NONE) != REGION_DISJOINT)
		return dev_err_probe(dev, -EBUSY, "memory-region is not free: the kernel uses it (no-map?)\n");
	tg->base = mem->base;
	tg->own = devm_ioremap_wc(dev, mem->base + tg->pool, TG_REGION + TG_DESC);
	if (!tg->own)
		return -ENOMEM;
	mutex_init(&tg->submit_lock); mutex_init(&tg->dma_find); spin_lock_init(&tg->fence_lock); spin_lock_init(&tg->run_lock); init_waitqueue_head(&tg->wait);
	tg->fence_context = dma_fence_context_alloc(1);
	ret = drmm_vram_helper_init(&tg->drm, mem->base, tg->pool);
	if (ret)
		return ret;
	ret = tg_screen(tg);
	if (ret)
		return ret;
	tg->queue = alloc_ordered_workqueue("tinygpu", WQ_HIGHPRI);
	if (!tg->queue)
		return -ENOMEM;
	hrtimer_init(&tg->timer, CLOCK_MONOTONIC, HRTIMER_MODE_REL);
	tg->timer.function = tg_timer;
	ret = devm_add_action_or_reset(dev, tg_stop, tg);
	if (ret)
		return ret;
#ifdef TG_FAKE
	ret = tg_fake_start(tg);
	if (ret)
		return ret;
#endif
	ret = tg_ask(tg);
	if (ret)
		return ret;
#ifdef TG_FAKE
	if (fake_irq) {
		tg->irq = 1;	/* (its thread calls tg_irq()) */
		goto ready;
	}
#endif
	tg->irq = no_irq ? 0 : platform_get_irq_optional(pdev, 0);
	if (tg->irq == -EPROBE_DEFER)
		return tg->irq;
	if (tg->irq > 0) {
		int second = platform_get_irq_optional(pdev, 1);

		tg->two_irqs = second > 0;
#ifndef TG_FAKE
		if (tg->two_irqs)
			writel(3, tg->io + 0x61c);	/* (the screen's has waited since the start) */
#endif
		ret = devm_request_irq(dev, tg->irq, tg_irq, 0, "tinygpu", tg);
		if (!ret && second > 0)
			ret = devm_request_irq(dev, second, tg_irq, 0, "tinygpu-screen", tg);
		if (ret)
			return ret;
	} else {
		dev_info(dev, "no interrupt: a timer looks every 4 ms, every 0.2 ms while the GPU works\n");
		hrtimer_start(&tg->timer, TG_TICK, HRTIMER_MODE_REL);
	}
#ifdef TG_FAKE
ready:
#endif
	tg_find_dma(tg);
	ret = drm_dev_register(&tg->drm, 0);
	if (ret)
		return ret;
	dev_info(dev, "%u KB for buffers%s%s\n", tg->pool >> 10, tg->caps & TG_CAP_ONCHIP ? ", launches with DMA, short records" : "", tg->caps & TG_CAP_ONE_LIST ? ", passes in lists" : "");
	drm_fbdev_generic_setup(&tg->drm, 16);
	return 0;
}

static void tg_remove(struct platform_device *pdev)
{
	struct tg_device *tg = platform_get_drvdata(pdev);

	drm_dev_unplug(&tg->drm);
	drm_atomic_helper_shutdown(&tg->drm);
	flush_workqueue(tg->queue);			/* (while the interrupt is still there) */
}

static const struct of_device_id tg_match[] = { { .compatible = "tinygpu,console138k" }, { .compatible = "tinygpu,console138k-wide" }, { } };
MODULE_DEVICE_TABLE(of, tg_match);
static struct platform_driver tg_platform = {
	.probe = tg_probe, .remove_new = tg_remove, .driver = { .name = "tinygpu", .of_match_table = tg_match },
};
module_platform_driver(tg_platform);
MODULE_DESCRIPTION("tiny-gpu on the Tang Console 138K");
MODULE_LICENSE("Dual MIT/GPL");
