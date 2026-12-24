`timescale 1ns/1ns
// band_system (SPI host version) as the host drives it: replays cmds.txt over SPI (mode 0,
// SCLK = clk / 8): register writes as REG frames, "w" / "i" as STATUS polls, the TEXDATA
// stream as MEMWR bursts straight into SDRAM at the TEXADDR address, the shader through PROG.
// Then reads back 8 frame words with MEMRD + RDBUF and dumps the frame from the SDRAM model
// into fb.hex.
// TEST = 1: loads kmatmul.hex, writes A / B into the compute data memory with MEMWR, sets
// 16 threads, starts the kernel, waits for done and reads C back with MEMRD + RDBUF.
module tb;
    parameter integer FBW = 320, NPIX = 320 * 240;
    // Values of the run, not of the build: +TEST=4 ... (sim/vcc passes -P tb.TEST=4 on like that), so one build serves every scene
    integer TEST = 0;        // 1: compute kernel (kmatmul.hex) on data in SDRAM, see ktest below
                                       // 2: prog.hex on din.hex (run_vtx.py), see vtest below
    integer KTHR = 16, KOUT = 0, KOUTN = 0;   // TEST 2: threads, output data word range
                                       // 3: kprog.hex (run_setup.py triangle setup) on din.hex / din1.hex,
                                       //    records -> drec.txt, then the normal replay of cmds.txt
    integer KREC = 0, KRECN = 0, KY = 0, KRS = 16;    // TEST 3: record base, count, y table base
    integer KONLY = 0;       // TEST 3: stop after the kernel
    integer KMAP = 0;        // a frame whose first 64 lines go to map.hex (run_frame.py SELF=1)
    integer KMIX = 0, KMIXN = 0;    // TEST 4: SDRAM words to write to dmix.hex after the launches (the blended matrices)
    integer LISTM = 0, LLIST = 0;   // TEST 4: launch list (SDRAM word address)
    integer KC1 = 0, KC2 = 0, LLIST2 = 0;   // the frame's constants (kconst.hex) written before it: KC1 of them; a second list with KC2 others (from 16 on in the file)
    integer KL = 1, KBLK = 0, KCH = 1024;
    integer FASTM = 1;       // 1: textures skip the SPI upload (most of a run's cycles; TEST 1 and the programs still use it)
    integer SIMT = 400000000;   // ns until TIMEOUT
    initial begin
        if ($value$plusargs("TEST=%d", TEST)) ; if ($value$plusargs("KTHR=%d", KTHR)) ; if ($value$plusargs("KOUT=%d", KOUT)) ; if ($value$plusargs("KOUTN=%d", KOUTN)) ;
        if ($value$plusargs("KREC=%d", KREC)) ; if ($value$plusargs("KRECN=%d", KRECN)) ; if ($value$plusargs("KY=%d", KY)) ; if ($value$plusargs("KRS=%d", KRS)) ;
        if ($value$plusargs("KONLY=%d", KONLY)) ; if ($value$plusargs("KMAP=%d", KMAP)) ; if ($value$plusargs("KMIX=%d", KMIX)) ;
        if ($value$plusargs("KMIXN=%d", KMIXN)) ; if ($value$plusargs("LISTM=%d", LISTM)) ; if ($value$plusargs("LLIST=%d", LLIST)) ;
        if ($value$plusargs("KC1=%d", KC1)) ; if ($value$plusargs("KC2=%d", KC2)) ; if ($value$plusargs("LLIST2=%d", LLIST2)) ; if ($value$plusargs("KL=%d", KL)) ;
        if ($value$plusargs("KBLK=%d", KBLK)) ; if ($value$plusargs("KCH=%d", KCH)) ; if ($value$plusargs("FASTM=%d", FASTM)) ; if ($value$plusargs("SIMT=%d", SIMT)) ;
    end
    parameter integer LAUNCHT = 0, TRACE = 0, TRC0 = 0, TRC1 = 2000000000;   // trace.txt for cycles TRC0..TRC1 (TRACE = 1; 2: while the band renderer runs, with R / T lines)   // TEST 3: launches, triangle-list block (SDRAM words), triangles a launch
    localparam [20:0] DBASE = 21'h0A0008;   // compute data base written with CTRL A = 2 (not the reset value)
    localparam [20:0] DBASE1 = 21'h100000;  // region 1 (data words 0x8000..), CTRL A = 3; 2^14-aligned for dmem_sd's DMA
    localparam [31:0] UNSET = 32'hDEADBEEF;   // unused program words (Verilator has no x)
    localparam [20:0] PBASE2 = 21'h0BDC00;  // the program after a "k" in cmds.txt (run_frame.py): it is there from the start (prog2.hex)
    localparam [20:0] PBASE = 21'h0BF000;   // program (up to 1024 words, 1024-aligned), CTRL A = 6
    reg clk = 0; reg rst = 1;
    parameter integer HALF = 0;        // 1: clk 8 ns (126 MHz), SDRAM 16 ns; 0: 10 ns, the SDRAM too
    localparam HP = HALF ? 4 : 5;
    always #(HP) clk = ~clk;
    reg sclk = 0, mosi = 0, cs_n = 1; wire miso;
    wire sd_clk, sd_cke, sd_cs_n, sd_ras_n, sd_cas_n, sd_we_n; wire [10:0] sd_addr; wire [1:0] sd_ba; wire [3:0] sd_dqm;
    wire [31:0] dq_o, dq; wire dq_oe;
    assign dq = dq_oe ? dq_o : 32'hzzzzzzzz;
    wire led_done, led_x; wire [15:0] fb_d;
    band_host_system sys (.clk(clk), .btn_reset(rst), .led_done(led_done), .led_x(led_x),
        .spi_sclk(sclk), .spi_mosi(mosi), .spi_cs_n(cs_n), .spi_miso(miso),
        .pclk(clk), .preset(rst), .fb_x(10'd0), .fb_y(10'd0), .row_start(1'b0), .frame_start(1'b0), .fb_d(fb_d),
        .sd_clk(sd_clk), .sd_cke(sd_cke), .sd_cs_n(sd_cs_n), .sd_ras_n(sd_ras_n), .sd_cas_n(sd_cas_n), .sd_we_n(sd_we_n),
        .sd_addr(sd_addr), .sd_ba(sd_ba), .sd_dqm(sd_dqm), .sd_dq_out(dq_o), .sd_dq_oe(dq_oe), .sd_dq_in(dq));
    sdram_model #(.MEMW(21), .TCK(HALF ? 16 : 10), .TAC(2.0)) mem (.clk(sd_clk), .cke(sd_cke), .cs_n(sd_cs_n), .ras_n(sd_ras_n),
        .cas_n(sd_cas_n), .we_n(sd_we_n), .addr(sd_addr), .ba(sd_ba), .dqm(sd_dqm), .dq(dq));

    task xfer(input [7:0] o, output [7:0] i);
        integer b;
        begin
            for (b = 7; b >= 0; b = b - 1) begin
                mosi = o[b]; #40 sclk = 1; i[b] = miso; #40 sclk = 0;
            end
        end
    endtask
    reg [7:0] rx; reg [31:0] rw;
    task frame_begin(input [7:0] c, input [23:0] a);
        begin cs_n = 0; #40; xfer(c, rx); xfer(a[23:16], rx); xfer(a[15:8], rx); xfer(a[7:0], rx); end
    endtask
    task frame_end; begin #40 cs_n = 1; #80; end endtask
    task word(input [31:0] w);
        begin xfer(w[31:24], rx); xfer(w[23:16], rx); xfer(w[15:8], rx); xfer(w[7:0], rx); end
    endtask
    task rword; begin xfer(0, rw[31:24]); xfer(0, rw[23:16]); xfer(0, rw[15:8]); xfer(0, rw[7:0]); end endtask
    reg [7:0] st;
    task status; begin cs_n = 0; #40; xfer(8'h02, rx); xfer(0, st); frame_end; end endtask
    task reg_wr(input [4:0] a, input [31:0] d);
        begin frame_begin(8'h01, {19'd0, a}); word(d); frame_end; status; while (st[3]) status; end
    endtask
    reg [31:0] tbuf [0:7]; integer tn; reg [20:0] taddr;
    task tex_flush;
        integer k;
        begin
            if (tn) begin
                while (tn < 8) begin tbuf[tn] = 0; tn = tn + 1; end
                if (FASTM) for (k = 0; k < 8; k = k + 1) mem.mem[taddr + k] = tbuf[k];      // straight into the SDRAM model
                else begin
                    status; while (st[4]) status;
                    frame_begin(8'h03, {3'd0, taddr}); for (k = 0; k < 8; k = k + 1) word(tbuf[k]); frame_end;
                end
                taddr = taddr + 8; tn = 0;
            end
        end
    endtask

    integer f, r, i, k, t0, nreg, nmem;
    reg [8*8-1:0] tok; reg [31:0] a, d;
    reg [31:0] prog [0:1023]; integer np;
    reg [31:0] kprog [0:1023];
    // the program goes to SDRAM at PBASE with MEMWR bursts (8 words each), then CTRL A = 6 (GPU held in reset)
    task loadprog(input integer which);
        integer b, j;
        reg [31:0] w;
        begin
            np = 0;
            while (np < 1024 && (which ? kprog[np] : prog[np]) !== UNSET) np = np + 1;
            for (b = 0; b < (np + 7) / 8; b = b + 1) begin
                status; while (st[4]) status;
                frame_begin(8'h03, {3'd0, 21'(PBASE + b * 8)});
                for (j = 0; j < 8; j = j + 1) begin
                    w = which ? kprog[b * 8 + j] : prog[b * 8 + j];
                    word((b * 8 + j < np) ? w : 32'd0);
                end
                frame_end;
            end
            status; while (st[4]) status;
            frame_begin(8'h07, 24'd6); word({11'd0, PBASE}); frame_end;
        end
    endtask
    integer cycles = 0;
    always @(posedge clk) cycles = cycles + 1;
    integer tf = 0;
    wire rbusy = sys.\gpu_instance.cores[0].rast.raster_instance.render_busy ;
    always @(posedge clk) if (TRACE && cycles >= TRC0 && cycles < TRC1 && (TRACE != 2 || rbusy)) begin
        if (tf == 0) tf = $fopen("trace.txt", "w");
        // C cycle warp-states issued warp opcode pc mem_claim dmem-state dma-state in_p out_p
        $fdisplay(tf, "C %0d %h %0d %0d %h %0d %0d %0d %0d %0d %0d", cycles, sys.\gpu_instance.cores[0].wide.core_instance.tc_st , sys.\gpu_instance.cores[0].wide.core_instance.tc_iss , sys.\gpu_instance.cores[0].wide.core_instance.tc_w ,
            sys.\gpu_instance.cores[0].wide.core_instance.tc_op , sys.\gpu_instance.cores[0].wide.core_instance.tc_pc , sys.\gpu_instance.cores[0].wide.core_instance.tc_mc , sys.\dmem.tr_st , sys.\dmem.tr_ds , sys.\dmem.tr_in , sys.\dmem.tr_out );
        if (TRACE >= 2) begin       // (3: the whole frame, 2: only while the band renderer runs)
            // R cycle band-state band triangle warps-running quad-x quad-y coverage flags sdram(busy owner) raster-owner band-owner, owners one-hot, ROP mask, Z pass
            // flags: scanning prime quad_valid quad_take pl_busy tri_pend fl_busy fl_clr clearing zclearing emit_valid filling m_req a_valid q_valid r_valid
            $fdisplay(tf, "R %0d %0d %0d %0d %b %0d %0d %b %b %0d %b %b %b %b %b", cycles, sys.\gpu_instance.cores[0].rast.raster_instance.bandc.ctl.rs , sys.\gpu_instance.cores[0].rast.raster_instance.bandc.ctl.band , sys.\gpu_instance.cores[0].rast.raster_instance.bandc.ctl.cur_tri , sys.\gpu_instance.cores[0].rast.raster_instance.running , sys.\gpu_instance.cores[0].rast.raster_instance.qx , sys.\gpu_instance.cores[0].rast.raster_instance.qy , sys.\gpu_instance.cores[0].rast.raster_instance.covq ,
                {sys.\gpu_instance.cores[0].rast.raster_instance.scanning ,
                 sys.\gpu_instance.cores[0].rast.raster_instance.prime ,
                 sys.\gpu_instance.cores[0].rast.raster_instance.quad_valid ,
                 sys.\gpu_instance.cores[0].rast.raster_instance.quad_take ,
                 sys.\gpu_instance.cores[0].rast.raster_instance.pl_busy ,
                 sys.\gpu_instance.cores[0].rast.raster_instance.tri_pend ,
                 sys.\gpu_instance.cores[0].rast.raster_instance.bandc.ctl.fl_busy ,
                 sys.\gpu_instance.cores[0].rast.raster_instance.bandc.ctl.fl_clr ,
                 sys.\gpu_instance.cores[0].rast.raster_instance.clearing ,
                 sys.\gpu_instance.cores[0].rast.raster_instance.zclearing ,
                 sys.\gpu_instance.cores[0].rast.raster_instance.emit_valid ,
                 sys.\gpu_instance.cores[0].rast.raster_instance.tcache.cache.filling ,
                 sys.\gpu_instance.cores[0].rast.raster_instance.tcache.cache.m_req ,
                 sys.\gpu_instance.cores[0].rast.raster_instance.tcache.cache.a_valid ,
                 sys.\gpu_instance.cores[0].rast.raster_instance.tcache.cache.q_valid ,
                 sys.\gpu_instance.cores[0].rast.raster_instance.tcache.cache.r_valid },
                sys.\arb.busy , sys.\arb.oh , sys.\gpu_instance.cores[0].rast.raster_instance.sarb.oh , sys.\gpu_instance.cores[0].rast.raster_instance.bandc.ctl.arb.oh , sys.\gpu_instance.cores[0].rast.raster_instance.w_mask , sys.\gpu_instance.cores[0].rast.raster_instance.w_pass );
        end
        if (sys.\dmem.tr_aw ) $fdisplay(tf, "AW %0d %h %h", cycles, sys.\dmem.tr_aa , sys.\dmem.tr_ad );
        if (sys.\dmem.tr_ar ) $fdisplay(tf, "AR %0d %h %h", cycles, sys.\dmem.tr_aa , sys.\dmem.tr_ad );
        if (sys.\dmem.tr_bw ) $fdisplay(tf, "BW %0d %h %h %0d", cycles, sys.\dmem.tr_bi , sys.\dmem.tr_bd , sys.\dmem.tr_bwe );
    end
    // ---- TEST = 1: compute kernel through the data memory in SDRAM
    integer ka [0:15]; integer kb [0:15]; integer kc, kerr, kr, kcol, kk;
    reg [31:0] kw [0:7];
    task ktest;
        integer b, j;
        begin
            for (j = 0; j < 16; j = j + 1) begin ka[j] = j + 1; kb[j] = ((j * 3) & 7) + 1; end
            frame_begin(8'h07, 24'd0); word(32'd1); frame_end;          // hold in reset
            loadprog(0);
            // data words 0..31 = SDRAM words DBASE .. DBASE + 15, two bursts
            for (b = 0; b < 2; b = b + 1) begin
                status; while (st[4]) status;
                frame_begin(8'h03, {3'd0, 21'(DBASE + b * 8)});
                for (j = 0; j < 8; j = j + 1) begin
                    kk = b * 16 + j * 2;
                    word({16'(kk + 1 < 16 ? ka[kk + 1] : kb[kk + 1 - 16]), 16'(kk < 16 ? ka[kk] : kb[kk - 16])});
                end
                frame_end;
            end
            status; while (st[4]) status;
            frame_begin(8'h07, 24'd0); word(32'd0); frame_end;          // release reset (it clears the DCR)
            frame_begin(8'h07, 24'd1); word(32'd16); frame_end;         // then 16 threads
            frame_begin(8'h07, 24'd2); word({11'd0, DBASE}); frame_end; // compute data base
            t0 = cycles;
            frame_begin(8'h07, 24'd0); word(32'd2); frame_end;          // start
            status; while (!st[5]) status;
            $display("KERNEL done cycles=%0d (incl. SPI polls)", cycles - t0);
            kerr = 0;
            for (b = 0; b < 2; b = b + 1) begin
                frame_begin(8'h04, {3'd0, 21'(DBASE + (b ? 21'h18 : 21'h418))}); frame_end;
                status; while (st[4]) status;
                cs_n = 0; #40; xfer(8'h05, rx); xfer(0, rx); xfer(0, rx); xfer(0, rx);
                for (j = 0; j < 8; j = j + 1) begin rword; kw[j] = rw; end
                frame_end;
                for (j = 0; j < 16; j = j + 1) begin
                    kr = j >> 2; kcol = j & 3; kc = 0;
                    for (kk = 0; kk < 4; kk = kk + 1) kc = kc + ka[kr * 4 + kk] * kb[kk * 4 + kcol];
                    kc = (kc + b) & 16'hffff;
                    if (((j & 1) ? kw[j >> 1][31:16] : kw[j >> 1][15:0]) !== kc[15:0]) begin
                        kerr = kerr + 1;
                        $display("C%0d[%0d] got %h want %h", b, j, (j & 1) ? kw[j >> 1][31:16] : kw[j >> 1][15:0], kc[15:0]);
                    end
                end
            end
            $display("KTEST mismatches=%0d", kerr);
        end
    endtask

    // ---- TEST = 2: din.hex goes straight into the SDRAM model at DBASE (the MEMWR path is
    // covered by TEST 1), the kernel runs over SPI control, dout.hex = data words KOUT ..
    integer vf;
    task vtest;
        integer j;
        reg [31:0] w;
        begin
            frame_begin(8'h07, 24'd0); word(32'd1); frame_end;
            loadprog(0);
            $readmemh("din.hex", mem.mem, DBASE);
            $readmemh("din1.hex", mem.mem, DBASE1);
            frame_begin(8'h07, 24'd0); word(32'd0); frame_end;
            frame_begin(8'h07, 24'd1); word(KTHR); frame_end;
            frame_begin(8'h07, 24'd2); word({11'd0, DBASE}); frame_end;
            frame_begin(8'h07, 24'd3); word({11'd0, DBASE1}); frame_end;
            t0 = cycles;
            frame_begin(8'h07, 24'd0); word(32'd2); frame_end;
            status; while (!st[5]) status;
            $display("KERNEL done cycles=%0d (incl. SPI polls) prog=%0d", cycles - t0, np);
            $display("KERNEL dmem accesses=%0d misses=%0d writebacks=%0d busy=%0d", sys.\dmem.n_acc , sys.\dmem.n_miss ,
                sys.\dmem.n_wb , sys.\dmem.n_busy );
            $display("KERNEL dmem farthest slot read ahead of the oldest record=%0d (128: waits)", sys.\dmem.n_ahead );
            $display("KERNEL dmem load misses r0..3=%0d %0d %0d %0d store misses=%0d %0d %0d %0d fill_cycles=%0d wb_cycles=%0d",
                sys.\dmem.n_ml0 , sys.\dmem.n_ml1 , sys.\dmem.n_ml2 , sys.\dmem.n_ml3 , sys.\dmem.n_ms0 , sys.\dmem.n_ms1 ,
                sys.\dmem.n_ms2 , sys.\dmem.n_ms3 , sys.\dmem.n_cfill , sys.\dmem.n_cwb );
            $display("KERNEL warp-cycles run=%0d issued=%0d fetch=%0d mem_wait=%0d fp_wait=%0d operand=%0d other=%0d not_picked=%0d",
                sys.\gpu_instance.cores[0].wide.core_instance.n_cyc , sys.\gpu_instance.cores[0].wide.core_instance.n_iss ,
                sys.\gpu_instance.cores[0].wide.core_instance.n_fetch , sys.\gpu_instance.cores[0].wide.core_instance.n_memw ,
                sys.\gpu_instance.cores[0].wide.core_instance.n_fpw , sys.\gpu_instance.cores[0].wide.core_instance.n_op ,
                sys.\gpu_instance.cores[0].wide.core_instance.n_oth , sys.\gpu_instance.cores[0].wide.core_instance.n_lost );
            $display("KERNEL memory ops=%0d cycles with one in flight=%0d", sys.\gpu_instance.cores[0].wide.core_instance.n_mops ,
                sys.\gpu_instance.cores[0].wide.core_instance.n_mc );
            $display("KERNEL not_picked: other_warp=%0d fp_spacing=%0d mul_spacing=%0d mem_claim=%0d",
                sys.\gpu_instance.cores[0].wide.core_instance.n_lw , sys.\gpu_instance.cores[0].wide.core_instance.n_lfp ,
                sys.\gpu_instance.cores[0].wide.core_instance.n_lmul , sys.\gpu_instance.cores[0].wide.core_instance.n_lmem );
            vf = $fopen("dout.hex", "w");
            for (j = KOUT; j < KOUT + KOUTN; j = j + 1) begin
                w = mem.mem[DBASE + j / 2];
                $fdisplay(vf, "%h", (j % 2) ? w[31:16] : w[15:0]);
            end
            $fclose(vf);
        end
    endtask

    // ---- TEST = 3: the triangle setup kernel writes records and the y table (regions 2, 3)
    task stest;
        integer j, q;
        reg [31:0] w;
        begin
            for (j = 0; j < 1024; j = j + 1) kprog[j] = UNSET;
            $readmemh("kprog.hex", kprog);
            frame_begin(8'h07, 24'd0); word(32'd1); frame_end;
            loadprog(1);
            $readmemh("din.hex", mem.mem, DBASE);
            $readmemh("din1.hex", mem.mem, DBASE1);
            t0 = cycles;
            for (q = 0; q < KL; q = q + 1) begin
                frame_begin(8'h07, 24'd0); word(32'd1); frame_end;
                frame_begin(8'h07, 24'd0); word(32'd0); frame_end;
                frame_begin(8'h07, 24'd1); word(KTHR); frame_end;
                frame_begin(8'h07, 24'd2); word({11'd0, DBASE}); frame_end;
                frame_begin(8'h07, 24'd3); word(DBASE1 + q * KBLK); frame_end;
                frame_begin(8'h07, 24'd4); word(KREC + q * KCH * KRS); frame_end;
                frame_begin(8'h07, 24'd5); word(KY + q * KCH); frame_end;
                frame_begin(8'h07, 24'd0); word(32'd2); frame_end;
                status; while (!st[5]) status;
            end
            $display("KERNEL done cycles=%0d (incl. SPI polls) prog=%0d launches=%0d", cycles - t0, np, KL);
            $display("KERNEL dmem accesses=%0d misses=%0d writebacks=%0d busy=%0d", sys.\dmem.n_acc , sys.\dmem.n_miss ,
                sys.\dmem.n_wb , sys.\dmem.n_busy );
            $display("KERNEL dmem farthest slot read ahead of the oldest record=%0d (128: waits)", sys.\dmem.n_ahead );
            $display("KERNEL dmem load misses r0..3=%0d %0d %0d %0d store misses=%0d %0d %0d %0d fill_cycles=%0d wb_cycles=%0d",
                sys.\dmem.n_ml0 , sys.\dmem.n_ml1 , sys.\dmem.n_ml2 , sys.\dmem.n_ml3 , sys.\dmem.n_ms0 , sys.\dmem.n_ms1 ,
                sys.\dmem.n_ms2 , sys.\dmem.n_ms3 , sys.\dmem.n_cfill , sys.\dmem.n_cwb );
            $display("KERNEL warp-cycles run=%0d issued=%0d fetch=%0d mem_wait=%0d fp_wait=%0d operand=%0d other=%0d not_picked=%0d",
                sys.\gpu_instance.cores[0].wide.core_instance.n_cyc , sys.\gpu_instance.cores[0].wide.core_instance.n_iss ,
                sys.\gpu_instance.cores[0].wide.core_instance.n_fetch , sys.\gpu_instance.cores[0].wide.core_instance.n_memw ,
                sys.\gpu_instance.cores[0].wide.core_instance.n_fpw , sys.\gpu_instance.cores[0].wide.core_instance.n_op ,
                sys.\gpu_instance.cores[0].wide.core_instance.n_oth , sys.\gpu_instance.cores[0].wide.core_instance.n_lost );
            $display("KERNEL memory ops=%0d cycles with one in flight=%0d", sys.\gpu_instance.cores[0].wide.core_instance.n_mops ,
                sys.\gpu_instance.cores[0].wide.core_instance.n_mc );
            $display("KERNEL not_picked: other_warp=%0d fp_spacing=%0d mul_spacing=%0d mem_claim=%0d",
                sys.\gpu_instance.cores[0].wide.core_instance.n_lw , sys.\gpu_instance.cores[0].wide.core_instance.n_lfp ,
                sys.\gpu_instance.cores[0].wide.core_instance.n_lmul , sys.\gpu_instance.cores[0].wide.core_instance.n_lmem );
            $display("KERNEL rf writes=%0d collision_cycles=%0d", sys.\gpu_instance.cores[0].wide.core_instance.n_rfw ,
                sys.\gpu_instance.cores[0].wide.core_instance.n_rfcol );
            vf = $fopen("drec.txt", "w");
            for (j = 0; j < KRECN; j = j + 1) begin
                for (q = 0; q < KRS; q = q + 1)
                    $fwrite(vf, "%0d:%h ", q, mem.mem[KREC + KRS * j + q]);
                $fdisplay(vf, "y:%h", mem.mem[KY + j]);
            end
            $fclose(vf);
        end
    endtask

    // ---- TEST = 4 (run_frame.py): vertices and setup as launches in turn. frame.hex: the SDRAM contents (programs,
    // lists, launch descriptors at LLIST). LISTM = 1: the GPU runs the launch list, 0: the host starts every one
    reg [31:0] kconst [0:31];
    task frame_const(input integer at, input integer n);
        integer q;
        if (n != 0) begin
            frame_begin(8'h07, 24'd0); word(32'd0); frame_end;
            reg_wr(5'd0, 32'd0);
            frame_begin(8'h01, 24'd12); for (q = 0; q < n; q = q + 1) word(kconst[at + q]); frame_end;
            status; while (st[3]) status;
            frame_begin(8'h07, 24'd0); word(32'd1); frame_end;
        end
    endtask
    task ftest;
        integer j, q, n; reg [20:0] a0; reg [31:0] w1;
        begin
            $readmemh("frame.hex", mem.mem);
            if (KMAP != 0) $readmemh("prog2.hex", mem.mem, PBASE2);
            frame_begin(8'h07, 24'd0); word(32'd1); frame_end;
            if (KC1 != 0 || KC2 != 0) $readmemh("kconst.hex", kconst);
            t0 = cycles; n = 0;
            if (LISTM) begin
                frame_const(0, KC1);
                frame_begin(8'h07, 24'd7); word(LLIST); frame_end;
                status; while (!st[5]) status;
                if (LLIST2 != 0) begin
                    $display("KERNEL first list cycles=%0d", cycles - t0);
                    frame_begin(8'h07, 24'd0); word(32'd1); frame_end;
                    frame_const(16, KC2);
                    frame_begin(8'h07, 24'd7); word(LLIST2); frame_end;
                    status; while (!st[5]) status;
                end
            end else begin
                a0 = LLIST; w1 = 0;
                while (!w1[0]) begin
                    w1 = mem.mem[a0];
                    frame_begin(8'h07, 24'd0); word(32'd1); frame_end;
                    for (j = 2; j < 7; j = j + 1) begin frame_begin(8'h07, 24'(j)); word(mem.mem[a0 + j]); frame_end; end
                    frame_begin(8'h07, 24'd0); word(32'd0); frame_end;
                    frame_begin(8'h07, 24'd1); word(mem.mem[a0 + 1]); frame_end;
                    frame_begin(8'h07, 24'd0); word(32'd2); frame_end;
                    status; while (!st[5]) status;
                    a0 = a0 + 8;
                end
            end
            $display("KERNEL done cycles=%0d (vertices + setup, incl. SPI)", cycles - t0);
            $display("KERNEL dmem accesses=%0d misses=%0d writebacks=%0d busy=%0d fill_cycles=%0d wb_cycles=%0d farthest slot=%0d", sys.\dmem.n_acc , sys.\dmem.n_miss ,
                sys.\dmem.n_wb , sys.\dmem.n_busy , sys.\dmem.n_cfill , sys.\dmem.n_cwb , sys.\dmem.n_ahead );
            if (KMIXN > 0) begin
                vf = $fopen("dmix.hex", "w");
                for (j = 0; j < KMIXN; j = j + 1) $fdisplay(vf, "%h", mem.mem[KMIX + j]);
                $fclose(vf);
            end
            vf = $fopen("drec.txt", "w");
            for (j = 0; j < KRECN; j = j + 1) begin
                for (q = 0; q < KRS; q = q + 1) $fwrite(vf, "%0d:%h ", q, mem.mem[KREC + KRS * j + q]);
                $fdisplay(vf, "y:%h", mem.mem[KY + j]);
            end
            $fclose(vf);
        end
    endtask

    initial begin
        for (i = 0; i < 1024; i = i + 1) prog[i] = UNSET;
        $readmemh("prog.hex", prog);
        repeat (20) @(posedge clk); #1 rst = 0;
        repeat (200) @(posedge clk);
        if (TEST == 1) begin ktest; $finish; end
        if (TEST == 2) begin vtest; $finish; end
        if (TEST == 3) begin stest; if (KONLY) $finish; end
        if (TEST == 4) begin ftest; if (KONLY) $finish; end
        // shader: hold the GPU in reset, write the program, release
        frame_begin(8'h07, 24'd0); word(32'd1); frame_end;
        loadprog(0);
        frame_begin(8'h07, 24'd0); word(32'd0); frame_end;
        $display("PROG words=%0d", np);
        tn = 0; taddr = 0; nreg = 0; nmem = 0;
        f = $fopen("cmds.txt", "r");
        while (!$feof(f)) begin
            r = $fscanf(f, "%s", tok);
            if (r == 1) begin
                if (tok == "w") begin tex_flush; status; while (st[0]) status; end
                else if (tok == "i") begin tex_flush; status; while (st[1] || st[4]) status; end
                else if (tok == "k") begin       // a launch list, then another shader (at PBASE2)
                    r = $fscanf(f, "%h", d); tex_flush;
                    frame_begin(8'h07, 24'd0); word(32'd1); frame_end;
                    frame_begin(8'h07, 24'd7); word(d); frame_end;
                    status; while (!st[5]) status;
                    frame_begin(8'h07, 24'd0); word(32'd1); frame_end;
                    frame_begin(8'h07, 24'd6); word({11'd0, PBASE2}); frame_end;
                    frame_begin(8'h07, 24'd0); word(32'd0); frame_end;
                end
                else if (tok == "c") begin r = $fscanf(f, "%d", a); $display("MARK cycle=%0d tag=%0d", cycles, a); end
                else if (tok == "b") begin       // register, count, so many words for it: one REG frame
                    r = $fscanf(f, "%h %d", a, i); tex_flush; frame_begin(8'h01, a[23:0]);
                    while (i > 0) begin r = $fscanf(f, "%h", d); word(d); nreg = nreg + 1; i = i - 1; end
                    frame_end; status; while (st[3]) status;
                end
                else begin
                    r = $sscanf(tok, "%h", a); r = $fscanf(f, "%h", d);
                    if (a == 32'h16) begin tbuf[tn] = d; tn = tn + 1; if (tn == 8) begin tex_flush; nmem = nmem + 1; end end
                    else begin
                        tex_flush;
                        if (a == 32'h15) taddr = d[20:0];
                        reg_wr(a[4:0], d); nreg = nreg + 1;
                    end
                end
            end
        end
        $fclose(f);
        $display("RESULT cycles=%0d reg_writes=%0d tex_bursts=%0d", cycles, nreg, nmem);
        // read back 8 words of frame row 100 over SPI and compare with the model memory
        frame_begin(8'h04, 24'd100 * 256 + 24'd80); frame_end;
        status; while (st[4]) status;
        cs_n = 0; #40; xfer(8'h05, rx); xfer(0, rx); xfer(0, rx); xfer(0, rx);
        k = 0;
        for (i = 0; i < 8; i = i + 1) begin rword; if (rw !== mem.mem[100 * 256 + 80 + i]) k = k + 1; end
        frame_end;
        $display("RDBUF mismatches=%0d (last word %h)", k, rw);
        if (KMAP != 0) begin
            f = $fopen("map.hex", "w");
            for (i = 0; i < 64 * 256; i = i + 1) $fdisplay(f, "%h", mem.mem[KMAP + i]);
            $fclose(f);
        end
        f = $fopen("fb.hex", "w");
        for (i = 0; i < NPIX; i = i + 1) begin
            d = mem.mem[(i / FBW) * 256 + (i % FBW) / 2];
            $fdisplay(f, "%h", (i % 2) ? d[31:16] : d[15:0]);
        end
        $fclose(f);
        $finish;
    end
`ifdef DBG
    always @(posedge clk) if (cycles % 50000 == 0)
        $display("DBG c=%0d rs=%0d bs=%0d tri=%0d n=%0d band=%0d ywr=%0d go=%0d kset=%0d st=%h", cycles,
            sys.\gpu_instance.cores[0].rast.raster_instance.bandc.ctl.rs ,
            sys.\gpu_instance.cores[0].rast.raster_instance.bandc.ctl.bs ,
            sys.\gpu_instance.cores[0].rast.raster_instance.bandc.ctl.cur_tri ,
            sys.\gpu_instance.cores[0].rast.raster_instance.bandc.ctl.next_id ,
            sys.\gpu_instance.cores[0].rast.raster_instance.bandc.ctl.band ,
            sys.\gpu_instance.cores[0].rast.raster_instance.bandc.ctl.ywr ,
            sys.\gpu_instance.cores[0].rast.raster_instance.bandc.ctl.go_render ,
            sys.\gpu_instance.cores[0].rast.raster_instance.bandc.ctl.kset , st);
    always @(posedge clk) if (cycles % 50000 == 1 && cycles > 900000)
        $display("DBG2 arb=%b/%0d/%b/%b barb=%b/%0d/%b sarb=%b/%0d/%b dmem st=%0d mreq=%b sdc req=%b nb=%0d", sys.\arb.busy , sys.\arb.oh , sys.\arb.reqing , sys.\arb.c_req ,
            sys.\gpu_instance.cores[0].rast.raster_instance.bandc.ctl.arb.busy , sys.\gpu_instance.cores[0].rast.raster_instance.bandc.ctl.arb.oh ,
            sys.\gpu_instance.cores[0].rast.raster_instance.bandc.ctl.arb.c_req ,
            sys.\gpu_instance.cores[0].rast.raster_instance.sarb.busy , sys.\gpu_instance.cores[0].rast.raster_instance.sarb.oh ,
            sys.\gpu_instance.cores[0].rast.raster_instance.sarb.c_req , sys.\dmem.st , sys.\dmem.m_req , sys.\sdc.req , sys.\sdc.nb );
`endif
`ifdef DBGSB
    always @(posedge clk) if (cycles % 20000 == 0)
        $display("DBGSB c=%0d pc=%0d,%0d,%0d done=%b run=%b ibv=%b fet=%b br=%b mem=%b claim=%b mu=%b busy=%h,%h,%h", cycles,
            sys.\gpu_instance.cores[0].wide.core_instance.pc [0], sys.\gpu_instance.cores[0].wide.core_instance.pc [1],
            sys.\gpu_instance.cores[0].wide.core_instance.pc [2], sys.\gpu_instance.cores[0].wide.core_instance.done ,
            sys.\gpu_instance.cores[0].wide.core_instance.running , sys.\gpu_instance.cores[0].wide.core_instance.ibuf_valid ,
            sys.\gpu_instance.cores[0].wide.core_instance.fetching , sys.\gpu_instance.cores[0].wide.core_instance.sb_br ,
            sys.\gpu_instance.cores[0].wide.core_instance.sb_mem , sys.\gpu_instance.cores[0].wide.core_instance.mem_claim ,
            sys.\gpu_instance.cores[0].wide.core_instance.shlsu.mu_busy ,
            sys.\gpu_instance.cores[0].wide.core_instance.sb_busy [0], sys.\gpu_instance.cores[0].wide.core_instance.sb_busy [1],
            sys.\gpu_instance.cores[0].wide.core_instance.sb_busy [2]);
`endif
    initial begin
        #1; #(SIMT); $display("TIMEOUT");
        $display("TIMEOUT dmem ds=%0d in_p=%0d out_p=%0d mk=%0d run=%0d fbusy=%0d st=%0d", sys.\dmem.ds , sys.\dmem.in_p ,
            sys.\dmem.out_p , sys.\dmem.mk , sys.\dmem.run , sys.\dmem.fbusy , sys.\dmem.st );
        $finish;
    end
    // when a kernel starts, is done, and is reported done (after the write-back)
    reg ks_d = 0, kg_d = 0, kh_d = 0;
    always @(posedge clk) if (LAUNCHT != 0) begin
        ks_d <= sys.ctl_start; kg_d <= sys.g_done; kh_d <= sys.h_done;
        if (sys.ctl_start && !ks_d) $display("KERNEL start t=%0d", cycles);
        if (sys.g_done && !kg_d) $display("KERNEL gpu done t=%0d cyc=%0d iss=%0d fetch=%0d op=%0d fpw=%0d memw=%0d oth=%0d lost=%0d lw=%0d lmem=%0d", cycles, sys.\gpu_instance.cores[0].wide.core_instance.n_cyc , sys.\gpu_instance.cores[0].wide.core_instance.n_iss , sys.\gpu_instance.cores[0].wide.core_instance.n_fetch , sys.\gpu_instance.cores[0].wide.core_instance.n_op , sys.\gpu_instance.cores[0].wide.core_instance.n_fpw , sys.\gpu_instance.cores[0].wide.core_instance.n_memw , sys.\gpu_instance.cores[0].wide.core_instance.n_oth , sys.\gpu_instance.cores[0].wide.core_instance.n_lost , sys.\gpu_instance.cores[0].wide.core_instance.n_lw , sys.\gpu_instance.cores[0].wide.core_instance.n_lmem );
        if (sys.h_done && !kh_d) $display("KERNEL host done t=%0d", cycles);
    end
    // dmem_sd printed its deadlock error: stop (a run killed from outside loses its output)
    always @(posedge clk) if (sys.\dmem.n_stuck == 15'd20005) $finish;
    // KERNEL LAUNCH: each launch's program, entries, first cycle, cycles
    integer lt0 = 0; reg lrun = 0;
    always @(posedge clk) begin
        if (sys.ctl_start && !sys.h_done && !lrun) begin lrun = 1; lt0 = cycles; end
        else if (lrun && !(sys.ctl_start && !sys.h_done)) begin lrun = 0; $display("KERNEL LAUNCH %h %0d %0d %0d", sys.pbase, sys.n_ent, lt0, cycles - lt0); end
    end
`ifdef QLOG
    // XPX=-DQLOG: quads.txt, a line for each quad a warp gets while the frame is drawn: x, y, coverage, slot, x of lanes 0 and 1, y of lanes 0 and 2 from the
    // first vertex (FP32), the triangle's constants 0 .. 11 (tools/quads.py)
    integer ql = 0, qk; reg [31:0] qx0, qx1;
    always @(posedge clk) if (rbusy && sys.\gpu_instance.cores[0].rast.raster_instance.pl_busy && sys.\gpu_instance.cores[0].rast.raster_instance.preload_ok ) begin
        if (ql == 0) ql = $fopen("quads.txt", "w");
        if (sys.\gpu_instance.cores[0].rast.raster_instance.pl_k == 0) begin
            qx0 = sys.\gpu_instance.cores[0].rast.raster_instance.pf0 ; qx1 = sys.\gpu_instance.cores[0].rast.raster_instance.pf1 ;
        end
        if (sys.\gpu_instance.cores[0].rast.raster_instance.pl_k == 1) begin
            $fwrite(ql, "%0d %0d %0d %b %0d %h %h %h %h", cycles, sys.\gpu_instance.cores[0].rast.raster_instance.b_x , sys.\gpu_instance.cores[0].rast.raster_instance.b_y ,
                sys.\gpu_instance.cores[0].rast.raster_instance.b_mask , sys.\gpu_instance.cores[0].rast.raster_instance.b_slot , qx0, qx1,
                sys.\gpu_instance.cores[0].rast.raster_instance.pf0 , sys.\gpu_instance.cores[0].rast.raster_instance.pf1 );
            for (qk = 0; qk < 12; qk = qk + 1) $fwrite(ql, " %h", sys.\gpu_instance.cores[0].rast.raster_instance.cmemg.cmem [{sys.\gpu_instance.cores[0].rast.raster_instance.b_slot , 5'(qk)}]);
            $fwrite(ql, "\n");
        end
    end
`endif
`ifdef ITRACE
    // XPX=-DITRACE=cycle: itrace.txt, 100000 cycles of drawing from that cycle on: cycle, each warp's state (core_pipe_wide.sv tc_st; the digit on the right: warp 0),
    // issued, warp, address, a quad waits, the launcher writes a warp's registers, texture miss, texture tile being loaded (tools/itrace.py)
    integer itf = 0;
    always @(posedge clk) if (rbusy && cycles >= `ITRACE && cycles < `ITRACE + 100000) begin
        if (itf == 0) itf = $fopen("itrace.txt", "w");
        $fwrite(itf, "%0d %h %b %0d %0d %b %b %b %b\n", cycles, sys.\gpu_instance.cores[0].wide.core_instance.tc_st , sys.\gpu_instance.cores[0].wide.core_instance.tc_iss ,
            sys.\gpu_instance.cores[0].wide.core_instance.tc_w , sys.\gpu_instance.cores[0].wide.core_instance.tc_pc , sys.\gpu_instance.cores[0].rast.raster_instance.qf_any ,
            sys.\gpu_instance.cores[0].rast.raster_instance.pl_busy , sys.\gpu_instance.cores[0].rast.raster_instance.tcache.cache.a_miss ,
            sys.\gpu_instance.cores[0].rast.raster_instance.tcache.cache.filling );
    end
`endif
`ifdef KTRACE
    // XPX=-DKTRACE: ktrace.txt, every cycle of the kernels: cycle, program, each warp's state (as in itrace.txt), issued, warp, address, the memory op in the LSUs: there, done, its warp;
    // the data memory's state, the SDRAM busy (tools/ktrace.py)
    integer ktf = 0;
    always @(posedge clk) if (sys.l_busy && sys.ctl_start && !sys.h_done) begin
        if (ktf == 0) ktf = $fopen("ktrace.txt", "w");
        $fwrite(ktf, "%0d %h %h %b %0d %0d %b %b %0d %0d %b\n", cycles, sys.pbase[7:0], sys.\gpu_instance.cores[0].wide.core_instance.tc_st , sys.\gpu_instance.cores[0].wide.core_instance.tc_iss ,
            sys.\gpu_instance.cores[0].wide.core_instance.tc_w , sys.\gpu_instance.cores[0].wide.core_instance.tc_pc , sys.\gpu_instance.cores[0].wide.core_instance.shlsu.q_v ,
            sys.\gpu_instance.cores[0].wide.core_instance.shlsu.q_end , sys.\gpu_instance.cores[0].wide.core_instance.shlsu.q_w , sys.\dmem.tr_st , sys.\arb.busy );
    end
`endif
`ifdef MON
    // XPX=-DMON (run_frame.py): how busy the units are: 0 while the vertex kernel runs, 1 the setup kernel (the program at
    // PBASE + 0x400), 2 between kernels, 3 the band renderer, 4 the matrix pairs, 5 and 6 the outline's vertices and setup, 7 and 8 the shadow's
    // (run_frame.py's program addresses). MONT: the same sums every 8192 cycles. tools/mon.py prints the lines
    integer mc[0:8][0:69]; integer mt[0:9]; integer mtn = 0; integer mx, my, mw, mz; reg [3:0] mo;
    initial begin for (mx = 0; mx < 9; mx = mx + 1) for (my = 0; my < 70; my = my + 1) mc[mx][my] = 0; for (mx = 0; mx < 10; mx = mx + 1) mt[mx] = 0; end
    always @(posedge clk) begin
        mw = sys.l_busy ? ((sys.ctl_start && !sys.h_done) ? (sys.pbase[7:2] == 6'h38 ? 4 : sys.pbase[7:4] == 4'hc ? 5 + sys.pbase[3:2] : sys.pbase[2] ? 1 : 0) : 2) : rbusy ? 3 : -1;
        if (mw >= 0) begin
            mt[0] = mt[0] + sys.\gpu_instance.cores[0].wide.core_instance.tc_iss ; mo = sys.\gpu_instance.cores[0].wide.core_instance.tc_op ;
            mt[1] = mt[1] + (sys.\gpu_instance.cores[0].wide.core_instance.tc_iss && mo >= 10 && mo <= 14);
            mt[2] = mt[2] + (sys.\dmem.tr_st != 0); mt[3] = mt[3] + sys.\arb.busy ;
            for (mx = 0; mx < 4; mx = mx + 1) begin
                my = sys.\gpu_instance.cores[0].wide.core_instance.tc_st >> (4 * mx) & 15;
                mt[4] = mt[4] + (my != 0); mt[5] = mt[5] + (my == 3); mt[6] = mt[6] + (my == 4 || my == 5); mt[7] = mt[7] + (my == 7); mt[8] = mt[8] + (my == 2);
            end
            mtn = mtn + 1;
            if (mtn[12:0] == 0) begin
                $write("KERNEL MONT %0d %0d", mtn, mw); for (mx = 0; mx < 9; mx = mx + 1) begin $write(" %0d", mt[mx]); mt[mx] = 0; end $write("\n");
            end
            mc[mw][0] = mc[mw][0] + 1;
            if (sys.\gpu_instance.cores[0].wide.core_instance.tc_iss ) begin
                mc[mw][1] = mc[mw][1] + 1; mo = sys.\gpu_instance.cores[0].wide.core_instance.tc_op ;
                if (mo >= 10 && mo <= 14) mc[mw][2] = mc[mw][2] + 1;        // FP: 2 cycles of the lanes each
                else if (mo == 7 || mo == 8) mc[mw][3] = mc[mw][3] + 1;
            end
            if (sys.\gpu_instance.cores[0].wide.core_instance.shlsu.q_v ) mc[mw][4] = mc[mw][4] + 1;
            if (sys.\dmem.tr_st != 0) mc[mw][5] = mc[mw][5] + 1;
            if (|sys.d_rready || |sys.d_wready ) mc[mw][6] = mc[mw][6] + 1;
            if (sys.\dmem.tr_st == 3 || sys.\dmem.tr_st == 4) mc[mw][7] = mc[mw][7] + 1;
            if (sys.\arb.busy ) begin
                mc[mw][8] = mc[mw][8] + 1;
                for (my = 0; my < 6; my = my + 1) if (sys.\arb.oh [my]) mc[mw][10 + my] = mc[mw][10 + my] + 1;
            end
            if (sys.m_rd_valid || sys.m_wr_next ) mc[mw][9] = mc[mw][9] + 1;
            if (sys.\gpu_instance.cores[0].rast.raster_instance.scanning ) mc[mw][16] = mc[mw][16] + 1;       // stepping through a triangle's quads
            if (sys.\gpu_instance.cores[0].rast.raster_instance.pl_busy ) mc[mw][17] = mc[mw][17] + 1;        // loading a quad into a warp
            if (sys.\gpu_instance.cores[0].rast.raster_instance.tcache.cache.a_valid ) mc[mw][18] = mc[mw][18] + 1;   // texture cache look-up
            if (sys.\gpu_instance.cores[0].rast.raster_instance.emit_valid ) mc[mw][19] = mc[mw][19] + 1;     // colour / depth write
            if (sys.\gpu_instance.cores[0].rast.raster_instance.scanning ) begin
                if (sys.\gpu_instance.cores[0].rast.raster_instance.prime ) my = 20;                       // first cycle of a triangle
                else if (!sys.\gpu_instance.cores[0].rast.raster_instance.quad_cov ) my = 21;              // an empty quad
                else if (!sys.\gpu_instance.cores[0].rast.raster_instance.q_known ) my = sys.\gpu_instance.cores[0].rast.raster_instance.qfg.full ? 25 : 22;      // the quad queue is full (no warp free) / waits for the Z buffer's answer
                else if (sys.\gpu_instance.cores[0].rast.raster_instance.q_hid ) my = 23;                  // hidden: dropped
                else if (sys.\gpu_instance.cores[0].rast.raster_instance.quad_take ) my = 24;              // given to a warp
                else my = 25;                                 // no warp is free
            end else if (sys.\gpu_instance.cores[0].rast.raster_instance.clearing || sys.\gpu_instance.cores[0].rast.raster_instance.zclearing || sys.\gpu_instance.cores[0].rast.raster_instance.bandc.ctl.fl_clr ) my = 26;
            else if (sys.\gpu_instance.cores[0].rast.raster_instance.bandc.ctl.fl_busy ) my = 27;          // the band goes to SDRAM
            else if (sys.\gpu_instance.cores[0].rast.raster_instance.tri_pend ) my = 28; else my = 29;     // waits for a record
            mz = my - 20;
            mc[mw][my] = mc[mw][my] + 1;
            if (my == 29) begin                               // what the record loader does meanwhile
                case (sys.\gpu_instance.cores[0].rast.raster_instance.bandc.ctl.rs )
                    4'd2: my = !sys.\gpu_instance.cores[0].rast.raster_instance.bandc.ctl.hq_any ? 51 : sys.\gpu_instance.cores[0].rast.raster_instance.bandc.ctl.hq_end ? 52 : !sys.\gpu_instance.cores[0].rast.raster_instance.slot_ok ? 53 : 54;
                    4'd3: my = sys.\gpu_instance.cores[0].rast.raster_instance.bandc.ctl.fk == 0 ? 55 : 56;
                    4'd4, 4'd11, 4'd5: my = 57;
                    4'd1, 4'd7, 4'd12, 4'd6: my = 58;
                    default: my = 59;
                endcase
                mc[mw][my] = mc[mw][my] + 1;
            end
            if (!(|sys.\gpu_instance.cores[0].wide.core_instance.running )) mc[mw][60 + mz] = mc[mw][60 + mz] + 1;
            my = 30; for (mx = 0; mx < 4; mx = mx + 1) if (sys.\gpu_instance.cores[0].wide.core_instance.running [mx]) my = my + 1;
            mc[mw][my] = mc[mw][my] + 1;                      // number of warps running
            for (mx = 0; mx < 4; mx = mx + 1) begin my = 35 + (sys.\gpu_instance.cores[0].wide.core_instance.tc_st >> (4 * mx) & 15); mc[mw][my] = mc[mw][my] + 1; end   // each warp's state
        end
    end
    final for (mx = 0; mx < 9; mx = mx + 1) begin
        $write("KERNEL MON %0d", mx); for (my = 0; my < 70; my = my + 1) $write(" %0d", mc[mx][my]); $write("\n");
    end
`endif
endmodule
