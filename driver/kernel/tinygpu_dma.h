/* SPDX-License-Identifier: MIT */
/* The circuit's shared DMA for other drivers in the kernel. One user at a time and channel: tg_dma_lock() .. tg_dma_unlock(), what is between may sleep. */
#ifndef TINYGPU_DMA_H
#define TINYGPU_DMA_H
#include "../common/tg_dma.h"
struct tg_dma;
enum { TG_DMA_CARD, TG_DMA_COPY };
struct tg_dma *tg_dma_get(void);				/* NULL: the circuit has none, or its driver is not here yet */
bool tg_dma_can_merge(struct tg_dma *t);
bool tg_dma_can_half(struct tg_dma *t);			/* (a circuit that merges may be without it) */
bool tg_dma_can_split(struct tg_dma *t);			/* .. in one record. tg_dma_add() makes two of a DMA_SPLIT where it is not so */
struct tg_dma_list *tg_dma_lock(struct tg_dma *t, int channel);	/* an empty list; add to it with tg_dma_add .. */
void tg_dma_unlock(struct tg_dma *t, int channel);
int tg_dma_start(struct tg_dma *t, int channel);		/* what the CPU stored before is in the memory then */
int tg_dma_finish(struct tg_dma *t, int channel, u32 ms);	/* 0: done, and the CPU sees it; -EIO: an error, -EPIPE: the card's side had one, -ETIMEDOUT: stopped */

/* The same for the GPU's driver, whose jobs go on in interrupts: start and look never sleep. One symbol that it looks for with symbol_get(): so it also works where this module is not, or comes later.
 * Who has channel 1 waits for no fence and asks for no memory meanwhile: the GPU's jobs, which others wait for, may be waiting for the channel. */
struct tg_dma_now {
	struct tg_dma *(*get)(void);
	bool (*can_merge)(struct tg_dma *t), (*can_half)(struct tg_dma *t), (*can_split)(struct tg_dma *t);
	bool (*tells)(struct tg_dma *t);				/* it has an interrupt */
	void (*lock)(struct tg_dma *t, int channel, void (*tell)(void *p), void *p);	/* sleeps. tell: called at the channel's interrupts, with interrupts off, until unlock (which waits for it) */
	void (*unlock)(struct tg_dma *t, int channel);
	int (*start)(struct tg_dma *t, int channel, u32 at);		/* a chain of the caller's own, at address at; it is in the memory already */
	int (*look)(struct tg_dma *t, int channel, u32 records);	/* 1: all of them are done, and STAT was read after that: the CPU sees it once it has emptied its cache; 0: not yet; < 0: an error, it has stopped */
	int (*stop)(struct tg_dma *t, int channel);			/* sleeps. 0: it does nothing any more; -EBUSY: it can not be stopped */
};
extern const struct tg_dma_now tg_dma_now;
#endif
