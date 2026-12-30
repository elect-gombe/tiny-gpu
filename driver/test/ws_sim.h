#ifndef WS_SIM_H
#define WS_SIM_H
struct tg_winsys *tg_winsys_sim(const char *dir, const char *simulator);
unsigned tg_sim_cycles(void);
int tg_sim_stray(void);	/* something was written in no buffer */
#endif
