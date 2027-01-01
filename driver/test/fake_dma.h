/* SPDX-License-Identifier: MIT */
/* What tg_dma.sv does with a chain, one record after the other, written from the table of its records and not from the driver. Strict: what the circuit need not understand is BAD. FM(a): the byte at address a. */
static u32 fd_bad; static void fd_say(const char *what, u32 v) { fd_bad++; FD_PRINT("fake_dma: BAD %s %x\n", what, v); }
static u32 fd_rd(u32 a, int n) { u32 v = 0; while (n--) v = v << 8 | *FM(a + n); return v; }
static void fd_wr(u32 a, int n, u32 v) { for (; n--; a++, v >>= 8) *FM(a) = v; }
static u8 *fd_card; static u32 fd_card_at;		/* the stream to and from the card's side */
static bool fd_no_split;					/* a circuit without kind 6 */
/* one record; its next one */
static u32 fd_step(u32 head)
{
	u32 next, how, src, dst, sec, row, rows, ps, pd, p2, x, y, v;

	if (head & 31 || head >= DMA_TOP) { fd_say("record at", head); return 0; }
	next = fd_rd(head, 4); how = fd_rd(head + 4, 4); src = fd_rd(head + 8, 4); dst = fd_rd(head + 12, 4); sec = fd_rd(head + 16, 4);
	row = fd_rd(head + 20, 2); rows = fd_rd(head + 22, 2); ps = fd_rd(head + 24, 2); pd = fd_rd(head + 26, 2); p2 = fd_rd(head + 28, 2);
	if (!row || !rows || how & ~0x70fu || (how & 15) > (fd_no_split ? 5 : 6) || row & 1 || (how & 0x400 && (how & 15) != 5) || ((how & 15) >= 5 && ((row | src | ps) & 3 || (dst | pd) & 1)) || ((how & 15) == 6 && sec & 1)) { fd_say("record", how); return 0; }
	for (y = 0; y < rows; y++, src += ps, dst += pd, sec += (how & 15) == 6 ? pd : p2) switch (how & 15) {
	case 0: for (x = 0; x < row; x += how & 0x200 ? 4 : 2) { if (how & 0x200) { v = fd_rd(src + x, 4); fd_wr(dst + x, 4, (v & 0xff00ff00) | (v >> 16 & 255) | (v & 255) << 16); } else fd_wr(dst + x, 2, fd_rd(src + x, 2)); } break;
	case 1: for (x = 0; x < row; x += 4) fd_wr(dst + x, 4, sec); break;
	case 2: if (row & 3) fd_say("merge", row); for (x = 0; x < row / 2; x += 2) { v = fd_rd(src + x, 2) | fd_rd(sec + x, 2) << 16; if (how & 0x200) v = (v & 0xff00ff00) | (v >> 16 & 255) | (v & 255) << 16; fd_wr(dst + 2 * x, 4, v); } break;
	case 5: for (x = 0; x < row; x += 4) { v = fd_rd(src + x, 4); if (how & 0x200) v = (v & 0xff00ff00) | (v >> 16 & 255) | (v & 255) << 16; fd_wr(dst + x / 2, 2, how & 0x400 ? v >> 16 : v); } break;
	case 6: for (x = 0; x < row; x += 4) { v = fd_rd(src + x, 4); if (how & 0x200) v = (v & 0xff00ff00) | (v >> 16 & 255) | (v & 255) << 16; fd_wr(dst + x / 2, 2, v); fd_wr(sec + x / 2, 2, v >> 16); } break;
	case 3: if (row % 512 || dst % 32) fd_say("from the card", row); for (x = 0; x < row; x++) *FM(dst + x) = fd_card[fd_card_at++]; break;
	case 4: if (row % 512 || src % 32) fd_say("to the card", row); for (x = 0; x < row; x++) fd_card[fd_card_at++] = *FM(src + x); break;
	}
	return next;
}
