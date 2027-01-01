// SPDX-License-Identifier: MIT
/* The SD card's slot of the Tang Console 138K, on the circuit's own small sender (sd_port in syn/x138/ae350_cpu.sv): an SPI controller with one card on it. Linux's mmc_spi does the rest.
 * Two words. SET: bit 0: the card is chosen; 2:1: the clock; 3: the data's words are single bytes; 4: a read of DATA sends the next 1s at once; 5: the pins are the chip's SPI2's (not used here).
 * DATA: a write sends 32 bits, the low byte first; a read waits for the end and gives what came back. A write of either word waits while a transfer is under way, so nothing is polled here.
 * No barriers in the loops: there is no DMA, and each fence of this CPU writes its whole data cache back. */
#include <linux/module.h>
#include <linux/of.h>
#include <linux/platform_device.h>
#include <linux/spi/spi.h>
#include <linux/unaligned/packed_struct.h>
#include <linux/io.h>

#define SD_SET 0
#define SD_DATA 4
#define SET_CARD 1u
#define SET_CLOCK(n) ((n) << 1)
#define SET_BYTES 8u
#define SET_NEXT 16u
#define HAS_SD (1u << 26)		/* in the GPU's status word: this circuit has the slot */
#define HAS_HOST (1u << 17)		/* in the word of marks: and sd_host, for 4 lines (tinygpu_mmc.c) */

struct tg_sd { void __iomem *r; u32 set, hz; };		/* hz: the circuit's clock, "clock-frequency" in the device tree, 50 MHz if it is not there */

#ifdef SD_FAKE
#define SD_NAME "tinygpu-sd-fake"
#include "../test/linux/fake_sd.h"
#else
#define SD_NAME "tinygpu-sd"
static u32 sd_get(struct tg_sd *s, u32 a) { return readl_relaxed(s->r + a); }
static void sd_put(struct tg_sd *s, u32 a, u32 v) { writel_relaxed(v, s->r + a); }
#endif

static void sd_set(struct tg_sd *s, u32 v)
{
	if (v != s->set) {
		s->set = v; sd_put(s, SD_SET, v);
	}
}

static void sd_cs(struct spi_device *spi, bool high)
{
	struct tg_sd *s = spi_controller_get_devdata(spi->controller);

	sd_set(s, high ? s->set & ~SET_CARD : s->set | SET_CARD);
}

static int sd_transfer(struct spi_controller *c, struct spi_device *spi, struct spi_transfer *t)
{
	static const struct { u32 by, n; } clock[] = { { 2, 2 }, { 4, 1 }, { 8, 3 }, { 128, 0 } };
	struct tg_sd *s = spi_controller_get_devdata(c); const u8 *tx = t->tx_buf; u8 *rx = t->rx_buf; u32 i, n = t->len / 4, set; int k = 0;

	while (k < 3 && s->hz / clock[k].by > t->speed_hz)
		k++;
	t->effective_speed_hz = s->hz / clock[k].by; set = (s->set & SET_CARD) | SET_CLOCK(clock[k].n);
	if (tx && rx && !memchr_inv(tx, 0xff, t->len))
		tx = NULL;				/* (mmc_spi reads with a buffer of 1s) */
	if (n && !tx && rx) {
		sd_set(s, set | SET_NEXT); sd_put(s, SD_DATA, ~0u);
		for (i = 1; i < n; i++, rx += 4)
			__put_unaligned_cpu32(sd_get(s, SD_DATA), rx);
		sd_set(s, set); __put_unaligned_cpu32(sd_get(s, SD_DATA), rx); rx += 4;
	} else if (n) {
		sd_set(s, set);
		for (i = 0; i < n; i++) {
			sd_put(s, SD_DATA, tx ? __get_unaligned_cpu32(tx + 4 * i) : ~0u);
			if (rx) {
				__put_unaligned_cpu32(sd_get(s, SD_DATA), rx); rx += 4;
			}
		}
	}
	if (t->len & 3) {
		sd_set(s, set | SET_BYTES);
		for (i = 4 * n; i < t->len; i++) {
			sd_put(s, SD_DATA, tx ? tx[i] : 0xff);
			if (rx)
				*rx++ = sd_get(s, SD_DATA);
		}
	}
	return 0;
}

static int sd_probe(struct platform_device *p)
{
	struct device *dev = &p->dev; struct spi_controller *c; struct tg_sd *s;

	c = devm_spi_alloc_host(dev, sizeof(*s));
	if (!c)
		return -ENOMEM;
	s = spi_controller_get_devdata(c);
#ifndef SD_FAKE
	{	/* the words lie in the GPU driver's page: mapped, not claimed */
		struct resource *r = platform_get_resource(p, IORESOURCE_MEM, 0), *w = platform_get_resource(p, IORESOURCE_MEM, 1); void __iomem *st;

		if (!r || !w)
			return -EINVAL;
		s->r = devm_ioremap(dev, r->start, resource_size(r)); st = devm_ioremap(dev, w->start, resource_size(w));
		if (!s->r || !st)
			return -ENOMEM;
		if (!(readl(st) & HAS_SD)) {
			dev_info(dev, "this circuit has no SD card slot\n"); return -ENODEV;
		}
		r = platform_get_resource(p, IORESOURCE_MEM, 2); w = platform_get_resource(p, IORESOURCE_MEM, 3);
		if (r && w) {	/* (without them the device tree is an older one: then the firmware left the card to us) */
			st = devm_ioremap(dev, r->start, 4);
			if (!st)
				return -ENOMEM;
			if (readl(st) & HAS_HOST) {
				st = devm_ioremap(dev, w->start, 4);
				if (!st)
					return -ENOMEM;
				if (readl(st) & 1) {
					dev_info(dev, "the card is in use with 4 lines\n"); return -ENODEV;
				}
			}
		}
	}
#endif
	s->hz = 50000000; device_property_read_u32(dev, "clock-frequency", &s->hz);
	s->set = 0; sd_put(s, SD_SET, 0);
	c->dev.of_node = dev->of_node; c->bus_num = -1; c->num_chipselect = 1; c->mode_bits = SPI_CS_HIGH; c->bits_per_word_mask = SPI_BPW_MASK(8);
	c->min_speed_hz = min(s->hz / 128, 400000u); c->max_speed_hz = s->hz / 2;	/* (cards start at 400 kHz: a smaller number than ours must be allowed) */
	 c->set_cs = sd_cs; c->transfer_one = sd_transfer; platform_set_drvdata(p, c);
	return devm_spi_register_controller(dev, c);
}

static const struct of_device_id sd_ids[] = { { .compatible = "tinygpu,console138k-sd" }, { } };
MODULE_DEVICE_TABLE(of, sd_ids);
static struct platform_driver sd_driver = { .probe = sd_probe, .driver = { .name = SD_NAME, .of_match_table = sd_ids } };

#ifdef SD_FAKE
static struct platform_device *fake_dev; static struct spi_device *fake_card;
static int __init sd_init(void)
{
	struct spi_board_info card = { .modalias = "mmc-spi-slot", .max_speed_hz = fake_hz, .mode = SPI_MODE_0 }; int e = fake_sd_start();
	const struct property_entry clk[] = { PROPERTY_ENTRY_U32("clock-frequency", fake_bus), { } };
	const struct platform_device_info info = { .name = SD_NAME, .id = PLATFORM_DEVID_NONE, .properties = fake_bus ? clk : NULL };

	if (e)
		return e;
	e = platform_driver_register(&sd_driver);
	if (e) {
		fake_sd_stop(); return e;
	}
	fake_dev = platform_device_register_full(&info);
	if (IS_ERR(fake_dev) || !platform_get_drvdata(fake_dev))
		return -ENODEV;
	fake_card = spi_new_device(platform_get_drvdata(fake_dev), &card); return fake_card ? 0 : -ENODEV;
}
static void __exit sd_exit(void) { spi_unregister_device(fake_card); platform_device_unregister(fake_dev); platform_driver_unregister(&sd_driver); fake_sd_stop(); }
module_init(sd_init); module_exit(sd_exit);
#else
module_platform_driver(sd_driver);
#endif
MODULE_DESCRIPTION("SD card slot of the Tang Console 138K"); MODULE_LICENSE("Dual MIT/GPL");
