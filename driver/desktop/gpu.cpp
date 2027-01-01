// SPDX-License-Identifier: MIT
/* gpu RAM: the GPU of the guest, outside it. RAM: the file that QEMU has as the machine's memory (from 0x80000000 on). The driver (test/linux/fake_gpu.h, share=1) leaves its register writes in the page
 * at 0xa1000000; they go to driver/model, whose memory is the guest's own (256 MB from 0x90000000 on). GPU_DUMP=DIR: when the file DIR/want is there (a number in it), that many starts are kept, each with the memory before and after and the writes, for the circuit's simulation: circuit.py.
 * GPU_WAIT=US: each start waits that long first, so that the guest runs ahead of it as on the board. */
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <csignal>
#include <vector>
#include <atomic>
#include <fcntl.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>
#include "../model/tg_model.h"
struct page { uint32_t magic, put, done, show, pad[4], ring[508][2]; };
static void keep(const std::string &name, const char *m)			/* the pages of 64 KB that are not empty: their numbers, then all of them */
{
	static const char none[65536] = { 0 }; std::vector<uint32_t> no; FILE *f = fopen((name + ".bin").c_str(), "wb"); if (!f) return;
	for (uint32_t k = 0; k < 4096; k++) if (memcmp(m + k * 65536ul, none, 65536)) no.push_back(k), fwrite(m + k * 65536ul, 65536, 1, f);
	fclose(f); f = fopen((name + ".idx").c_str(), "wb"); fwrite(no.data(), 4, no.size(), f); fclose(f);
}
static double now() { timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec + 1e-9 * t.tv_nsec; }
int main(int argc, char **argv)
{
	int fd = open(argv[1], O_RDWR); if (argc < 2 || fd < 0) { perror("gpu"); return 1; }
	char *ram = (char *)mmap(0, 0x24000000, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0); if (ram == MAP_FAILED) { perror("gpu"); return 1; }
	volatile page *p = (volatile page *)(ram + 0x21000000); uint32_t *mem = (uint32_t *)(ram + 0x10000000), got = 0, starts = 0; bool on = false; double busy = 0, said = now(); unsigned long passes = 0, lists = 0;
	struct tgm *g = tgm_new(mem, 256 << 20, argc > 2 ? atoi(argv[2]) : 8); int idle = 0; const char *dir = getenv("GPU_DUMP"); int left = 0, no = 0, qemu = 0; const int wait_us = getenv("GPU_WAIT") ? atoi(getenv("GPU_WAIT")) : 0; std::string log; char b[64];
	for (;;) {
		if (p->magic != 0x74677075) { on = false; usleep(2000); continue; }
		if (!on || p->put < got) { got = p->done == 0 ? 0 : p->put; starts = p->done; on = true; printf("the driver is there\n"); fflush(stdout); }
		uint32_t put = p->put; std::atomic_thread_fence(std::memory_order_acquire);
		if (put == got) { if (++idle > 2000) usleep(100); if (idle > 2000 && now() - said > 10 && passes + lists) { printf("%lu launches, %lu passes, %.1f ms of work\n", lists, passes, 1e3 * busy); fflush(stdout); said = now(); passes = lists = 0; busy = 0; } continue; }
		idle = 0;
		while (got != put) {
			uint32_t w = p->ring[got % 508][0], v = p->ring[got % 508][1]; double t = now(); got++; bool start = (w == 1 && v == 8) || w == 39, kept = false;
			if (dir) {						/* (the words of the simulation's bench: syn/x138, cmds.txt) */
				if (w == 1 && v != 8) log += "i\n";
				if (w < 32) snprintf(b, sizeof b, "%02x %x\n", w, v), log += b; else if (w == 38) snprintf(b, sizeof b, "p %x\n", v), log += b; else if (w == 39) snprintf(b, sizeof b, "l %x\n", v), log += b;
				if (start) log += "i\n";
				if (start && !left) { FILE *f = fopen((std::string(dir) + "/want").c_str(), "r"); if (f) { if (fscanf(f, "%d", &left) != 1) left = 8; fclose(f); unlink((std::string(dir) + "/want").c_str()); no = 0; } }
				if (start && left) { if (!qemu) { FILE *f = fopen((std::string(dir) + "/../pid").c_str(), "r"); if (f) { if (fscanf(f, "%d", &qemu) != 1) qemu = 0; fclose(f); } } if (qemu > 1) kill(qemu, SIGSTOP), usleep(30000);	/* (the guest's CPUs write to other parts of the memory) */
					std::string n = std::string(dir) + "/" + std::to_string(no); mkdir(n.c_str(), 0755); keep(n + "/before", (char *)mem); FILE *f = fopen((n + "/cmds.txt").c_str(), "w"); fprintf(f, "c 0\n%sc 1\n", log.c_str()); fclose(f); kept = true; }
				if (start) log.clear();
			}
			if (start && wait_us) usleep(wait_us);
			tgm_wr(g, w, v);
			if (kept) { keep(std::string(dir) + "/" + std::to_string(no++) + "/after", (char *)mem); if (qemu > 1) kill(qemu, SIGCONT); if (!--left) printf("%d starts kept\n", no), fflush(stdout); }
			if (start) {
				const char *e = tgm_error(g); if (e) printf("WRONG: %s\n", e), fflush(stdout);
				busy += now() - t; (w == 39 ? lists : passes)++; std::atomic_thread_fence(std::memory_order_release); p->done = ++starts;
			}
		}
	}
}
