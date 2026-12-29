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
    parameter integer TEST = 0;        // 1: compute kernel (kmatmul.hex) on data in SDRAM, see ktest below
                                       // 2: prog.hex on din.hex (run_vtx.py), see vtest below
    parameter integer KTHR = 16, KOUT = 0, KOUTN = 0;   // TEST 2: threads, output data word range
                                       // 3: kprog.hex (run_setup.py triangle setup) on din.hex / din1.hex,
                                       //    records -> drec.txt, then the normal replay of cmds.txt
    parameter integer KREC = 0, KRECN = 0, KY = 0, KRS = 16;    // TEST 3: record base, count, y table base
    parameter integer KONLY = 0;       // TEST 3: stop after the kernel
    parameter integer KMAP = 0;        // a frame whose first 64 lines go to map.hex (run_frame.py SELF=1)
    parameter integer KMIX = 0, KMIXN = 0;    // TEST 4: SDRAM words to write to dmix.hex after the launches (the blended matrices)
`ifdef TG_BIG
    parameter integer LISTM = 0, LLIST = 0;   // TEST 4: launch list (SDRAM word address)
    parameter integer KL = 1, KBLK = 0, KCH = 1024;
`else
    parameter integer KREP = 1;        // TEST 4: the launch list so many times
    parameter integer LISTM = 0, LLIST = 0;   // TEST 4: launch list (SDRAM word address)
    parameter integer KL = 1, KBLK = 0, KCH = 1024;
    parameter integer DUMP = 0;        // 1: all of the SDRAM to mem.hex at the end
`endif
    parameter integer FASTM = 1;       // 1: textures skip the SPI upload (most of a run's cycles; TEST 1 and the programs still use it)
    parameter integer SIMT = 400000000;   // ns until TIMEOUT
    parameter integer LAUNCHT = 0, TRACE = 0, TRC0 = 0, TRC1 = 2000000000;   // trace.txt for cycles TRC0..TRC1 (TRACE = 1; 2: while the band renderer runs, with R / T lines)   // TEST 3: launches, triangle-list block (SDRAM words), triangles a launch
    localparam [20:0] DBASE = 21'h0A0008;   // compute data base written with CTRL A = 2 (not the reset value)
    localparam [20:0] DBASE1 = 21'h100000;  // region 1 (data words 0x8000..), CTRL A = 3; 2^14-aligned for dmem_sd's DMA
    localparam [31:0] UNSET = 32'hDEADBEEF;   // unused program words (Verilator has no x)
    localparam [20:0] PBASE = 21'h0BF000;   // program (up to 1024 words, 1024-aligned), CTRL A = 6
`ifndef TG_BIG
    parameter integer MCU = 0;         // 1: the CPU on the chip gives the commands (mcu/frame.c) instead of cmds.txt over SPI, until it writes to its word 192 (above 1, for a netlist: for so many cycles)
    parameter integer FLASH = 0;       // 1: nothing over SPI, the SDRAM starts with rubbish: a system with MCU = 2 takes everything from flash.hex (mcu/image.py) and draws, until it says so on its serial line (byte 4); 2: but rest.hex is in the SDRAM already (a netlist: a short flash.hex)
    wire f_sck, f_mosi, f_cs_n; reg f_miso = 1; reg [31:0] fmem [0:262143]; reg [31:0] f_in; reg [23:0] f_n; reg [31:0] f_ad;
    always @(negedge f_cs_n) f_n = 0;
    always @(posedge f_sck) if (!f_cs_n) begin f_in = {f_in[30:0], f_mosi}; f_n = f_n + 1; if (f_n == 32) begin f_ad = f_in[23:0] - 24'h100000; if (f_in[31:24] != 8'h03) $display("ERROR flash command %h", f_in); end end
    always @(negedge f_sck) if (!f_cs_n && f_n >= 32) f_miso <= #13 fmem[((f_ad * 8 + 32'(f_n) - 32) >> 5) & 262143][31 - ((f_ad * 8 + 32'(f_n)) & 31)];      // (13 of the 20 ns of a bit: about 20 of 32 ns on the board)
    wire uart_tx; reg [7:0] u_b; reg u_end = 0; integer ui; reg [8*64-1:0] u_l = 0; parameter integer UBIT = 38;      // (mcu/uart.h with UN = 1)
    parameter integer SERIAL = 0;      // FLASH: cycles of a bit in which ser.hex (mcu/serial_image.py) goes to uart_rx: the loader is bootser.S
    reg u_rx = 1; reg [7:0] u_m [0:4194303]; integer uk, uj;
    initial if (SERIAL != 0) begin
        $readmemh("ser.hex", u_m); @(negedge rst); #5000;
        for (uk = 0; ^u_m[uk] !== 1'bx && uk < SERN; uk = uk + 1) begin u_rx = 0; #(SERIAL * 10); for (uj = 0; uj < 8; uj = uj + 1) begin u_rx = u_m[uk][uj]; #(SERIAL * 10); end u_rx = 1; #(SERIAL * 10); end
        $display("MARK cycle=%0d tag=200", cycles);
    end
    parameter integer SERN = 4194304;  // its bytes
    initial if (FLASH) begin
        @(negedge rst); #100;
        while (!u_end) begin
            @(negedge uart_tx); #(UBIT * 15); for (ui = 0; ui < 8; ui = ui + 1) begin u_b[ui] = uart_tx; #(UBIT * 10); end
            if (u_b == 4) u_end = 1; else if (u_b == 10) begin $display("MARK uart %0s", u_l); u_l = 0; end else if (u_b != 13) u_l = {u_l[8*63-1:0], u_b};
        end
    end
`endif
    reg clk = 0; reg rst = 1;
    parameter integer HALF = 0;        // 1: clk 8 ns (126 MHz), SDRAM 16 ns; 0: 10 ns, the SDRAM too
    localparam HP = HALF ? 4 : 5;
    always #(HP) clk = ~clk;
    reg sclk = 0, mosi = 0, cs_n = 1; wire miso;
    wire sd_clk, sd_cke, sd_cs_n, sd_ras_n, sd_cas_n, sd_we_n; wire [10:0] sd_addr; wire [1:0] sd_ba; wire [3:0] sd_dqm;
    wire [31:0] dq_o, dq; wire dq_oe;
    assign dq = dq_oe ? dq_o : 32'hzzzzzzzz;
`ifdef TG_BIG
    wire led_done, led_x; wire [15:0] fb_d;
    band_host_system sys (.clk(clk), .btn_reset(rst), .led_done(led_done), .led_x(led_x),
        .spi_sclk(sclk), .spi_mosi(mosi), .spi_cs_n(cs_n), .spi_miso(miso),
        .pclk(clk), .preset(rst), .fb_x(10'd0), .fb_y(10'd0), .row_start(1'b0), .frame_start(1'b0), .fb_d(fb_d),
`else
    // SCAN = 1: the picture is sent out all the while (fb_scan.sv: 20 bursts of the SDRAM a row), 800 x 525 pixels of 25 ns to a clk of 10 ns, as on the board; >1: from that line on
    parameter integer SCAN = 0, TILE = 0; reg pclk = 0; reg [10:0] s_h = 0, s_v = 0;
    wire [10:0] s_x = s_h < 640 ? s_h : 11'd0, s_y = s_v < 480 ? s_v : 11'd0; wire s_row = SCAN != 0 && s_h == 0 && s_v < 480 && !s_v[0];
    wire [9:0] sc_x = TILE != 0 ? (s_h < 640 ? s_h : 11'd640) : s_x[10:1], sc_y = TILE != 0 ? (s_v < 480 ? s_v : 11'd480) : s_y[10:1];
    initial if (SCAN != 0) begin s_v = SCAN - 1; forever #12.5 pclk = ~pclk; end
    always @(posedge pclk) if (s_h == 799) begin s_h <= 0; s_v <= s_v == 524 ? 0 : s_v + 1; end else s_h <= s_h + 1;
    wire led_done, led_x; wire [15:0] fb_d;
    band_host_system sys (.clk(clk), .clk2(clk), .btn_reset(rst), .f_sck(f_sck), .f_mosi(f_mosi), .f_cs_n(f_cs_n), .f_miso(f_miso), .uart_tx(uart_tx), .uart_rx(u_rx), .mcu_led(), .sd_clk_o(), .sd_mosi(), .sd_cs(), .sd_miso(1'b1), .btn_s2(1'b0), .led_done(led_done), .led_x(led_x),
        .spi_sclk(sclk), .spi_mosi(mosi), .spi_cs_n(cs_n), .spi_miso(miso),
        .pclk(SCAN ? pclk : clk), .preset(rst), .fb_x(sc_x), .fb_y(sc_y), .row_start(s_row), .frame_start(1'b0), .fb_d(fb_d),
`endif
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
`ifdef TG_BIG
    reg [31:0] prog [0:1023]; integer np;
    reg [31:0] kprog [0:1023];
`else
    reg [31:0] prog [0:2047]; integer np;
    reg [31:0] kprog [0:2047];
`endif
    // the program goes to SDRAM at PBASE with MEMWR bursts (8 words each), then CTRL A = 6 (GPU held in reset)
    task loadprog(input integer which);
        integer b, j;
        reg [31:0] w;
        begin
            np = 0;
`ifdef TG_BIG
            while (np < 1024 && (which ? kprog[np] : prog[np]) !== UNSET) np = np + 1;
`else
            while (np < 2048 && (which ? kprog[np] : prog[np]) !== UNSET) np = np + 1;
`endif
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
                sys.\arb.busy , sys.\arb.oh , sys.\gpu_instance.cores[0].rast.raster_instance.sarb.oh , sys.\gpu_instance.cores[0].rast.raster_instance.bandc.ctl.sarb.arb.oh , sys.\gpu_instance.cores[0].rast.raster_instance.w_mask , sys.\gpu_instance.cores[0].rast.raster_instance.w_pass );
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
`ifdef TG_BIG
            for (j = 0; j < 1024; j = j + 1) kprog[j] = UNSET;
`else
            for (j = 0; j < 2048; j = j + 1) kprog[j] = UNSET;
`endif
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
    task ftest;
        integer j, q, n; reg [20:0] a0; reg [31:0] w1;
        begin
            $readmemh("frame.hex", mem.mem);
            frame_begin(8'h07, 24'd0); word(32'd1); frame_end;
            t0 = cycles; n = 0;
            if (LISTM) begin
`ifdef TG_BIG
                frame_begin(8'h07, 24'd7); word(LLIST); frame_end;
                status; while (!st[5]) status;
`else
                for (q = 0; q < KREP; q = q + 1) begin
                    frame_begin(8'h07, 24'd7); word(LLIST); frame_end;
                    status; while (!st[5]) status;
                    $display("KERNEL list %0d done, cycle %0d", q, cycles - t0);
                end
`endif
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
`ifdef TG_BIG
        for (i = 0; i < 1024; i = i + 1) prog[i] = UNSET;
        $readmemh("prog.hex", prog);
`else
        for (i = 0; i < 2048; i = i + 1) prog[i] = UNSET;
        $readmemh("prog.hex", prog);
        if (FLASH) begin for (i = 0; i < (1 << 21); i = i + 1) mem.mem[i] = i * 32'h9E3779B1 ^ UNSET; for (i = 0; i < 262144; i = i + 1) fmem[i] = 32'hFFFFFFFF; $readmemh("flash.hex", fmem); if (FLASH == 2) $readmemh("rest.hex", mem.mem); end
`endif
        repeat (20) @(posedge clk); #1 rst = 0;
        repeat (200) @(posedge clk);
        if (TEST == 1) begin ktest; $finish; end
        if (TEST == 2) begin vtest; $finish; end
        if (TEST == 3) begin stest; if (KONLY) $finish; end
`ifdef TG_BIG
        if (TEST == 4) begin ftest; if (KONLY) $finish; end
        // shader: hold the GPU in reset, write the program, release
`else
        if (TEST == 5 && !FLASH) $readmemh("frame.hex", mem.mem);      // (run_spv.py: records, textures and numbers as the SDRAM has them)
        if (TEST == 4) begin ftest; if (KONLY) begin if (DUMP) $writememh("mem.hex", mem.mem); $finish; end end
        // shader: hold the GPU in reset, write the program, release
        if (!FLASH) begin
`endif
        frame_begin(8'h07, 24'd0); word(32'd1); frame_end;
        loadprog(0);
        frame_begin(8'h07, 24'd0); word(32'd0); frame_end;
`ifdef TG_BIG
        $display("PROG words=%0d", np);
        tn = 0; taddr = 0; nreg = 0; nmem = 0;
        f = $fopen("cmds.txt", "r");
        while (!$feof(f)) begin
`else
        end
        $display("PROG words=%0d", np);
        tn = 0; taddr = 0; nreg = 0; nmem = 0;
        if (FLASH) begin
            wait (u_end); $display("MARK cycle=%0d tag=1", cycles);
        end else if (MCU != 0) begin
            $display("MARK cycle=%0d tag=200", cycles); frame_begin(8'h07, 24'd0); word(32'd4); frame_end;
            if (MCU > 1) repeat (MCU) @(posedge clk);
            else while (!(sys.x_we && sys.x_a == 8'd192)) @(posedge clk);
            $display("MARK cycle=%0d tag=1", cycles);
        end
        f = $fopen("cmds.txt", "r");
        while (MCU == 0 && !FLASH && !$feof(f)) begin
`endif
            r = $fscanf(f, "%s", tok);
            if (r == 1) begin
                if (tok == "w") begin tex_flush; status; while (st[0]) status; end
                else if (tok == "i") begin tex_flush; status; while (st[1] || st[4]) status; end
                else if (tok == "k") begin       // a launch list, then another shader (prog2.hex)
                    r = $fscanf(f, "%h", d); tex_flush;
                    frame_begin(8'h07, 24'd0); word(32'd1); frame_end;
                    frame_begin(8'h07, 24'd7); word(d); frame_end;
                    status; while (!st[5]) status;
                    frame_begin(8'h07, 24'd0); word(32'd1); frame_end;
`ifdef TG_BIG
                    for (i = 0; i < 1024; i = i + 1) prog[i] = UNSET;
`else
                    for (i = 0; i < 2048; i = i + 1) prog[i] = UNSET;
`endif
                    $readmemh("prog2.hex", prog);
                    loadprog(0);
                    frame_begin(8'h07, 24'd0); word(32'd0); frame_end;
                end
`ifdef TG_BIG
                else if (tok == "c") begin r = $fscanf(f, "%d", a); $display("MARK cycle=%0d tag=%0d", cycles, a); end
`else
                else if (tok == "l") begin       // a launch list, run to its end
                    r = $fscanf(f, "%h", d); tex_flush; frame_begin(8'h07, 24'd7); word(d); frame_end; status; while (!st[5]) status;
                end
                else if (tok == "g") begin       // a launch: SDRAM words d + 1 .. 6: host registers 1 .. 6 (as in a launch list), 8 .. 23: the constants 16 .. 31 (I32)
                    r = $fscanf(f, "%h", d); tex_flush;
                    frame_begin(8'h07, 24'd0); word(32'd1); frame_end;
                    for (i = 2; i < 7; i = i + 1) begin frame_begin(8'h07, 24'(i)); word(mem.mem[d + i]); frame_end; end
                    frame_begin(8'h07, 24'd0); word(32'd0); frame_end;
                    reg_wr(5'd0, 32'd4); for (i = 0; i < 16; i = i + 1) reg_wr(5'd12, mem.mem[d + 8 + i]);
                    frame_begin(8'h07, 24'd1); word(mem.mem[d + 1]); frame_end;
                    a = cycles; frame_begin(8'h07, 24'd0); word(32'd2); frame_end;
                    status; while (!st[5]) status;
                    $display("MARK launch %h cycles=%0d", d, cycles - a);
                end
                else if (tok == "p") begin       // the program is at SDRAM word d from now on
                    r = $fscanf(f, "%h", d); tex_flush;
                    frame_begin(8'h07, 24'd0); word(32'd1); frame_end;
                    frame_begin(8'h07, 24'd6); word(d); frame_end;
                    frame_begin(8'h07, 24'd0); word(32'd0); frame_end;
                end
                else if (tok == "c") begin r = $fscanf(f, "%d", a);
`ifdef BW
                    bwp = a == 200 ? 1 : a == 201 ? 2 : a == 100 ? 3 : 0;
`endif
                     $display("MARK cycle=%0d tag=%0d", cycles, a); end
`endif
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
`ifndef TG_BIG
        if (TEST == 5) begin
            $display("KERNEL warp-cycles cyc=%0d iss=%0d fetch=%0d memw=%0d fpw=%0d op=%0d oth=%0d lost=%0d lw=%0d lfp=%0d lmul=%0d lmem=%0d mops=%0d mc=%0d",
                sys.\gpu_instance.cores[0].wide.core_instance.n_cyc , sys.\gpu_instance.cores[0].wide.core_instance.n_iss , sys.\gpu_instance.cores[0].wide.core_instance.n_fetch , sys.\gpu_instance.cores[0].wide.core_instance.n_memw , sys.\gpu_instance.cores[0].wide.core_instance.n_fpw , sys.\gpu_instance.cores[0].wide.core_instance.n_op , sys.\gpu_instance.cores[0].wide.core_instance.n_oth , sys.\gpu_instance.cores[0].wide.core_instance.n_lost , sys.\gpu_instance.cores[0].wide.core_instance.n_lw , sys.\gpu_instance.cores[0].wide.core_instance.n_lfp , sys.\gpu_instance.cores[0].wide.core_instance.n_lmul , sys.\gpu_instance.cores[0].wide.core_instance.n_lmem , sys.\gpu_instance.cores[0].wide.core_instance.n_mops , sys.\gpu_instance.cores[0].wide.core_instance.n_mc );
            $display("KERNEL dmem accesses=%0d misses=%0d writebacks=%0d busy=%0d fill_cycles=%0d", sys.\dmem.n_acc , sys.\dmem.n_miss , sys.\dmem.n_wb , sys.\dmem.n_busy , sys.\dmem.n_cfill );
        end
`endif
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
`ifdef TG_BIG
        f = $fopen("fb.hex", "w");
        for (i = 0; i < NPIX; i = i + 1) begin
            d = mem.mem[(i / FBW) * 256 + (i % FBW) / 2];
`else
        if (DUMP) $writememh("mem.hex", mem.mem);
        f = $fopen("fb.hex", "w");
        for (i = 0; i < NPIX; i = i + 1) begin
            d = mem.mem[(i / FBW) * (FBW > 512 ? 512 : 256) + (i % FBW) / 2];
`endif
            $fdisplay(f, "%h", (i % 2) ? d[31:16] : d[15:0]);
        end
        $fclose(f);
        $finish;
    end
`ifdef DBG
    always @(posedge clk) if (cycles % 50000 == 0)
`ifdef TG_BIG
        $display("DBG c=%0d rs=%0d bs=%0d tri=%0d n=%0d band=%0d ywr=%0d go=%0d kset=%0d st=%h", cycles,
`else
        $display("DBG c=%0d rs=%0d bs=%0d tri=%0d n=%0d band=%0d ywr=%0d go=%0d st=%h", cycles,
`endif
            sys.\gpu_instance.cores[0].rast.raster_instance.bandc.ctl.rs ,
            sys.\gpu_instance.cores[0].rast.raster_instance.bandc.ctl.bs ,
            sys.\gpu_instance.cores[0].rast.raster_instance.bandc.ctl.cur_tri ,
            sys.\gpu_instance.cores[0].rast.raster_instance.bandc.ctl.next_id ,
            sys.\gpu_instance.cores[0].rast.raster_instance.bandc.ctl.band ,
            sys.\gpu_instance.cores[0].rast.raster_instance.bandc.ctl.ywr ,
            sys.\gpu_instance.cores[0].rast.raster_instance.bandc.ctl.go_render ,
`ifdef TG_BIG
            sys.\gpu_instance.cores[0].rast.raster_instance.bandc.ctl.kset , st);
`else
            st);
`endif
    always @(posedge clk) if (cycles % 50000 == 1 && cycles > 900000)
        $display("DBG2 arb=%b/%0d/%b/%b barb=%b/%0d/%b sarb=%b/%0d/%b dmem st=%0d mreq=%b sdc req=%b nb=%0d", sys.\arb.busy , sys.\arb.oh , sys.\arb.reqing , sys.\arb.c_req ,
            sys.\gpu_instance.cores[0].rast.raster_instance.bandc.ctl.sarb.arb.busy , sys.\gpu_instance.cores[0].rast.raster_instance.bandc.ctl.sarb.arb.oh ,
            sys.\gpu_instance.cores[0].rast.raster_instance.bandc.ctl.sarb.arb.c_req ,
            sys.\gpu_instance.cores[0].rast.raster_instance.sarb.busy , sys.\gpu_instance.cores[0].rast.raster_instance.sarb.oh ,
            sys.\gpu_instance.cores[0].rast.raster_instance.sarb.c_req , sys.\dmem.st , sys.\dmem.m_req , sys.\sdc.req , sys.\sdc.nb );
`endif
`ifdef DBGSB
    always @(posedge clk) if (cycles % 20000 == 0)
`ifdef TG_BIG
        $display("DBGSB c=%0d pc=%0d,%0d,%0d done=%b run=%b ibv=%b fet=%b br=%b mem=%b claim=%b mu=%b busy=%h,%h,%h", cycles,
`else
        $display("DBGSB c=%0d pc=%0d,%0d,%0d done=%b run=%b ibv=%b fet=%b br=%b mem=%b claim=%b", cycles,
`endif
            sys.\gpu_instance.cores[0].wide.core_instance.pc [0], sys.\gpu_instance.cores[0].wide.core_instance.pc [1],
            sys.\gpu_instance.cores[0].wide.core_instance.pc [2], sys.\gpu_instance.cores[0].wide.core_instance.done ,
            sys.\gpu_instance.cores[0].wide.core_instance.running , sys.\gpu_instance.cores[0].wide.core_instance.ibuf_valid ,
            sys.\gpu_instance.cores[0].wide.core_instance.fetching , sys.\gpu_instance.cores[0].wide.core_instance.sb_br ,
`ifdef TG_BIG
            sys.\gpu_instance.cores[0].wide.core_instance.sb_mem , sys.\gpu_instance.cores[0].wide.core_instance.mem_claim ,
            sys.\gpu_instance.cores[0].wide.core_instance.shlsu.mu_busy ,
            sys.\gpu_instance.cores[0].wide.core_instance.sb_busy [0], sys.\gpu_instance.cores[0].wide.core_instance.sb_busy [1],
            sys.\gpu_instance.cores[0].wide.core_instance.sb_busy [2]);
`else
            sys.\gpu_instance.cores[0].wide.core_instance.sb_mem , sys.\gpu_instance.cores[0].wide.core_instance.mem_claim );
`endif
`endif
    initial begin
        #(SIMT); $display("TIMEOUT");
`ifndef TG_BIG
        if (DUMP) $writememh("mem.hex", mem.mem);
`endif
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
`ifndef TG_BIG
`ifdef BW
    // XPX=-DBW (run_spvf.py): the SDRAM port in the phases between the marks 200 (vertices), 201 (setup), 100 (drawing), else 0: a line for each:
    // (US: cycles, instructions issued: FP, LDR / STR (I32's LD / ST are among the others), others; cycles of the data memory at work; warp-cycles by state, core_pipe_wide.sv tc_st 0 .. 11)
    // cycles, cycles with a request of anyone, then for each client of sd_arb (scan-out, raster unit, host, data cache, instructions, slot DMA): words read, words written, cycles it has the port
    integer bwp = 0; integer bc[0:3][0:19]; integer bx, by; integer us[0:3][0:20]; integer bz, bzq = 4; integer ds[0:3][0:31]; integer rh[0:1][0:19]; initial for (by = 0; by < 20; by = by + 1) begin rh[0][by] = 0; rh[1][by] = 0; end reg [3:0] uo;
    initial for (bx = 0; bx < 4; bx = bx + 1) begin for (by = 0; by < 20; by = by + 1) bc[bx][by] = 0; for (by = 0; by < 21; by = by + 1) us[bx][by] = 0; for (by = 0; by < 32; by = by + 1) ds[bx][by] = 0; end
    always @(posedge clk) begin
        us[bwp][0] = us[bwp][0] + 1;
        if (sys.\gpu_instance.cores[0].wide.core_instance.tc_iss ) begin
            uo = sys.\gpu_instance.cores[0].wide.core_instance.tc_op ; us[bwp][uo >= 10 && uo <= 14 ? 1 : uo == 7 || uo == 8 ? 2 : 3] = us[bwp][uo >= 10 && uo <= 14 ? 1 : uo == 7 || uo == 8 ? 2 : 3] + 1;
        end
        us[bwp][4] = us[bwp][4] + (sys.\dmem.tr_st != 0);
        by = {sys.\dmem.tr_k , sys.\dmem.tr_st }; ds[bwp][by] = ds[bwp][by] + 1;
        // warp-cycles without a warp: 17: of cycles in which none runs; 18: the launch has no more blocks; 19: it has; 20: launches
        bz = 4 - sys.\gpu_instance.cores[0].wide.core_instance.running [0] - sys.\gpu_instance.cores[0].wide.core_instance.running [1] - sys.\gpu_instance.cores[0].wide.core_instance.running [2] - sys.\gpu_instance.cores[0].wide.core_instance.running [3];
        bx = bz == 4 ? 17 : sys.\gpu_instance.dispatch_instance.all_out ? 18 : 19; us[bwp][bx] = us[bwp][bx] + bz;
        us[bwp][20] = us[bwp][20] + (bz != 4 && bzq == 4); bzq = bz;
        for (by = 0; by < 4; by = by + 1) begin bx = 5 + (sys.\gpu_instance.cores[0].wide.core_instance.tc_st >> (4 * by) & 15); us[bwp][bx] = us[bwp][bx] + 1; end
        // drawing: cycles by band_ctl's state (rs), all and those without a warp; 16 .. : by {a hit is chosen, the write-out is busy}, without a warp
        if (bwp == 3) begin by = sys.\gpu_instance.cores[0].rast.raster_instance.bandc.ctl.rs ; rh[0][by] = rh[0][by] + 1; if (bz == 4) begin rh[1][by] = rh[1][by] + 1; by = 16 + {sys.\gpu_instance.cores[0].rast.raster_instance.bandc.ctl.sel_v , sys.\gpu_instance.cores[0].rast.raster_instance.bandc.ctl.fl_busy }; rh[1][by] = rh[1][by] + 1; end end
        bc[bwp][0] = bc[bwp][0] + 1; bc[bwp][1] = bc[bwp][1] + sys.\arb.busy ;
        if (sys.\arb.busy ) for (bx = 0; bx < 6; bx = bx + 1) if (sys.\arb.oh [bx]) begin
            bc[bwp][2 + 3 * bx] = bc[bwp][2 + 3 * bx] + sys.m_rd_valid ; bc[bwp][3 + 3 * bx] = bc[bwp][3 + 3 * bx] + sys.m_wr_next ; bc[bwp][4 + 3 * bx] = bc[bwp][4 + 3 * bx] + 1;
        end
    end
    final for (bx = 0; bx < 4; bx = bx + 1) begin $write("KERNEL BW %0d", bx); for (by = 0; by < 20; by = by + 1) $write(" %0d", bc[bx][by]); $write("\nKERNEL US %0d", bx); for (by = 0; by < 21; by = by + 1) $write(" %0d", us[bx][by]); $write("\nKERNEL DS %0d", bx); for (by = 0; by < 32; by = by + 1) $write(" %0d", ds[bx][by]); $write("\n"); end
    final for (bx = 0; bx < 2; bx = bx + 1) begin $write("KERNEL RS %0d", bx); for (by = 0; by < 20; by = by + 1) $write(" %0d", rh[bx][by]); $write("\n"); end
`endif
`endif
endmodule
