/* The frames of the demos whose triangles the GPU makes: at the end of the demo, after what gpusetup.h asks for */
static void make(u32 frame, u32 c[NLAUNCH][16]) {
    for (int l = 0; l < NLAUNCH; l++) for (int i = 0; i < 16; i++) c[l][i] = 0;
    prepare(frame, c);
}
#define PROG_WORDS(k) (PROG_AT + 0x800u * ((k) + 1))

#ifdef HOST
/* NAME_host FRAME: NPAIR; the launches (their number; program, threads, 16 constants each); SDRAM from 0x140000 to 0x174000; the texture's 4096 words; the background */
int main(int argc, char **argv) {
    u32 frame = strtoul(argv[1], 0, 0), c[NLAUNCH][16];
    setup(); make_texture();
    if (argc > 2) {                                                         /* reel.py: the SDRAM before the first frame */
        gpu::upload(PROG_AT, knot_ps); for (u32 k = 0; k < NPROG; k++) gpu::upload(PROG_WORDS(k), programs[k].w, programs[k].n);
        FILE *f = fopen(argv[2], "wb"); fwrite(mem, 4, 1 << 21, f); fclose(f); return 0;
    }
    for (u32 i = 0; i < NPAIR; i++) mem[YTAB + i] = NOLINES;
    make(frame, c); cpu_pairs(frame);
    printf("%x\n%x\n", NPAIR, NLAUNCH);
    for (int l = 0; l < NLAUNCH; l++) { printf("%x\n%x\n", jobs[l].prog, jobs[l].threads); for (int i = 0; i < 16; i++) printf("%x\n", c[l][i]); }
    for (u32 i = 0; i < 0x34000; i++) printf("%x\n", mem[0x140000 + i]);
    for (u32 i = 0; i < 4096; i++) printf("%x\n", mem[TEX_AT + i]);
    printf("%x\n", CLEAR);
    return 0;
}
#else
int main(void) {
    u32 back = FRAME1, frame = 0;
#ifndef REEL
    gpu::upload(PROG_AT, knot_ps);                                          /* program 0 of the SDRAM: the pixel shader */
    for (u32 k = 0; k < NPROG; k++) gpu::upload(PROG_WORDS(k), programs[k].w, programs[k].n);
    make_texture();
#endif
    const gpu::List list{LIST};
    setup();
    P4(NAME4); nl();
    for (;;) {
        u32 f0, c[NLAUNCH][16];
        gpu::free_to_draw(back != 0);                                       /* the frame to draw into is not on the screen any more */
        f0 = status(); wait_idle();
        make(frame, c);
        for (int l = 0; l < NLAUNCH; l++) {
            list.put(l, {jobs[l].threads, 0, {DATA_AT, DATA_AT, DATA_AT, DATA_AT}, PROG_WORDS(jobs[l].prog)}, l == NLAUNCH - 1);
            list.constants(l, c[l]);
        }
        gpu::mode(gpu::COMPUTE); gpu::start(LIST);                          /* the GPU makes its records ... */
        cpu_pairs(frame);                                                   /* ... while the CPU makes its own */
        gpu::wait_done();
        gpu::draw(drawing(back, RREC, YTAB, NPAIR));
        wait_idle();
        gpu::leds(frame);                                                   /* (LEDs; and rvprof.c counts frames by it) */
        show(back, f0, frame, NPAIR);
        if (!(frame & 63)) { put4('f'); hex(frame); hex(NPAIR); nl(); }
        back ^= FRAME1; frame++;
    }
}
#endif
