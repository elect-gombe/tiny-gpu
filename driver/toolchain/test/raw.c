/* as the first program of a system: does a real A instruction raise an exception here? (QEMU with a=false: yes. Never on the board: an amo can stop that CPU for good) */
#include <setjmp.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <sys/reboot.h>
#include <unistd.h>
static sigjmp_buf j; static void on(int s) { siglongjmp(j, s); }
#define T(n, c) do { int s = sigsetjmp(j, 1); if (s) printf("RAW %s: signal %d\n", n, s); else { c; printf("RAW %s: no exception\n", n); } } while (0)
int main(void)
{
	static uint32_t w; uint32_t o; signal(SIGILL, on); setvbuf(stdout, 0, _IONBF, 0);

	T("amoadd", asm volatile(".insn r 0x2f,2,0,%0,%1,%2" : "=&r"(o) : "r"(&w), "r"(1) : "memory"));
	T("lr", asm volatile(".insn r 0x2f,2,8,%0,%1,x0" : "=&r"(o) : "r"(&w)));
	T("sc", asm volatile(".insn r 0x2f,2,12,%0,%1,x0" : "=&r"(o) : "r"(&w) : "memory"));
	if (getpid() == 1) { sync(); reboot(RB_POWER_OFF); for (;;) pause(); }
	return 0;
}
