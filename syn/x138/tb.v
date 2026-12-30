`timescale 1ns/1ns
// band_system (SPI host version) as the host drives it: replays cmds.txt over SPI (mode 0,
// SCLK = clk / 8): register writes as REG frames, "w" / "i" as STATUS polls, the TEXDATA
// stream as MEMWR bursts straight into SDRAM at the TEXADDR address, the shader through PROG.
// Then reads back 8 frame words with MEMRD + RDBUF and dumps the frame from the SDRAM model
// into fb.hex.
// TEST = 1: loads kmatmul.hex, writes A / B into the compute data memory with MEMWR, sets
// 16 threads, starts the kernel, waits for done and reads C back with MEMRD + RDBUF.
`ifndef SYSP
`define SYSP            // (the netlist of sim.sh has no parameters; vsim.sh puts them here)
`endif
module tb;
    parameter integer FBW = 320, NPIX = 320 * 240;
    parameter integer TEST = 0;        // 1: compute kernel (kmatmul.hex) on data in SDRAM, see ktest below
                                       // 2: prog.hex on din.hex (run_vtx.py), see vtest below
    parameter integer KTHR = 16, KOUT = 0, KOUTN = 0;   // TEST 2: threads, output data word range
                                       // 3: kprog.hex (run_setup.py triangle setup) on din.hex / din1.hex,
                                       //    records -> drec.txt, then the normal replay of cmds.txt
    parameter integer KMIX = 0, KMIXN = 0;    // TEST 4: words to write to dmix.hex after the launches (the blended matrices)
    parameter integer KREC = 0, KRECN = 0, KY = 0, KRS = 16;    // TEST 3: record base, count, y table base
    parameter integer KMAP = 0;        // a frame whose first 64 lines go to map.hex (run_frame.py SELF=1)
    parameter integer KONLY = 0;       // TEST 3: stop after the kernel
    parameter integer LISTM = 0, LLIST = 0;   // TEST 4: launch list (SDRAM word address)
    parameter integer KL = 1, KBLK = 0, KCH = 1024;
    parameter integer MA = 21;         // bits of a memory address of the GPU's (32-bit words)
    parameter integer DUMP = 0;        // 1: all of the SDRAM to mem.hex at the end
    parameter integer FASTM = 1;       // 1: textures skip the SPI upload (most of a run's cycles; TEST 1 and the programs still use it)
    parameter integer SIMT = 400000000;   // ns until TIMEOUT
    parameter integer LAUNCHT = 0, TRACE = 0, TRC0 = 0, TRC1 = 2000000000;   // trace.txt for cycles TRC0..TRC1 (TRACE = 1; 2: while the band renderer runs, with R / T lines)   // TEST 3: launches, triangle-list block (SDRAM words), triangles a launch
    localparam [20:0] DBASE = 21'h0A0008;   // compute data base written with CTRL A = 2 (not the reset value)
    localparam [20:0] DBASE1 = 21'h100000;  // region 1 (data words 0x8000..), CTRL A = 3; 2^14-aligned for dmem_sd's DMA
    localparam [31:0] UNSET = 32'hDEADBEEF;   // unused program words (Verilator has no x)
    localparam [20:0] PBASE = 21'h0BF000;   // program (up to 1024 words, 1024-aligned), CTRL A = 6
    reg clk = 0; reg rst = 1;
    parameter integer HALF = 0;        // 1: clk 8 ns (126 MHz), SDRAM 16 ns; 0: 10 ns, the SDRAM too
    localparam HP = 5;
    always #(HP) clk = ~clk;
    reg sclk = 0, mosi = 0, cs_n = 1; wire miso;
    wire [15:0] fb_d; wire led_done, led_x;
    parameter integer LAT = 24, BW = 4, CRW = 0;
    localparam XN = 14;
    wire [XN-1:0] xq, xw, xa, xn, xv, xd; wire [XN*MA-1:0] xad; wire [XN*6-1:0] xnb; wire [XN*128-1:0] xwd, xrd;
    wire sq, sw, bk, bn, bf, bv; wire [27:0] sa; wire [127:0] sd, bq;      // the CPU's own port (CPU_BIG)
    band_host_system `SYSP sys (.clk(clk), .btn_reset(rst), .led_done(led_done), .led_x(led_x),
        .spi_sclk(sclk), .spi_mosi(mosi), .spi_cs_n(cs_n), .spi_miso(miso),
        .pclk(clk), .preset(rst), .fb_x(10'd0), .fb_y(10'd0), .row_start(1'b0), .frame_start(1'b0), .fb_d(fb_d),
        .x_req(xq), .x_we(xw), .x_addr(xad), .x_nb(xnb), .x_wdata(xwd), .x_ack(xa), .x_wr_next(xn), .x_rd_valid(xv), .x_done(xd), .x_rdata(xrd),
        .b_req(sq), .b_we(sw), .b_addr(sa), .b_wdata(sd), .b_ack(bk), .b_wr_next(bn), .b_wdone(bf), .b_rd_valid(bv), .b_rdata(bq));
    parameter integer LOAD = 0;        // 1: (DDRP = 1) a CPU busy above the GPU's memory (tb_cpu_load.sv)
    wire lq, lw; wire [27:0] la; wire [127:0] ld;
    generate if (LOAD) begin : lo cpu_load u (.clk(clk), .rst(rst), .b_req(lq), .b_we(lw), .b_addr(la), .b_wdata(ld), .b_ack(bk), .b_wr_next(bn), .b_wdone(bf), .b_rd_valid(bv), .b_rdata(bq)); end
    else begin : lo assign lq = sq, lw = sw, la = sa, ld = sd; end endgenerate
    parameter integer DDRP = 0;        // 1: ddr_ports.sv and a model of the DDR3 controller in place of ddr_model, DL: its wait (cycles of 100 MHz)
    parameter integer DL = 22;
    generate if (DDRP) begin : dp
        ddr_dut #(.MA(MA), .XN(XN), .DL(DL), .RD(14'b00001111101111), .WR(14'b00110011010000), .WIDE(14'b11011000001110 | (CRW == 2 ? 14'h0080 : 14'h0000))) ddr (.clk(clk), .rst(rst), .req(xq), .we(xw), .addr(xad), .nb(xnb), .wdata(xwd),
            .ack(xa), .wr_next(xn), .rd_valid(xv), .done(xd), .rdata(xrd),
            .b_req(lq), .b_we(lw), .b_addr(la), .b_wdata(ld), .b_ack(bk), .b_wr_next(bn), .b_wdone(bf), .b_rd_valid(bv), .b_rdata(bq));
    end else begin : dm
        assign bk = 1'b0, bn = 1'b0, bf = 1'b0, bv = 1'b0, bq = 128'd0;
        ddr_model #(.MA(MA), .XN(XN), .LAT(LAT), .BW(BW), .WIDE(14'b11011000001110 | (CRW == 2 ? 14'h0080 : 14'h0000))) ddr (.clk(clk), .rst(rst), .req(xq), .we(xw), .addr(xad), .nb(xnb), .wdata(xwd),
        .ack(xa), .wr_next(xn), .rd_valid(xv), .done(xd), .rdata(xrd));
    end endgenerate
    memarr #(MA) mem ();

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
    reg [31:0] prog [0:2047]; integer np;
    reg [31:0] kprog [0:2047];
    // the program goes to SDRAM at PBASE with MEMWR bursts (8 words each), then CTRL A = 6 (GPU held in reset)
    task loadprog(input integer which);
        integer b, j;
        reg [31:0] w;
        begin
            np = 0;
            while (np < 2048 && (which ? kprog[np] : prog[np]) !== UNSET) np = np + 1;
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
            for (j = 0; j < 2048; j = j + 1) kprog[j] = UNSET;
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
                frame_begin(8'h07, 24'd7); word(LLIST); frame_end;
                status; while (!st[5]) status;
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
        for (i = 0; i < 2048; i = i + 1) prog[i] = UNSET;
        $readmemh("prog.hex", prog);
        repeat (20) @(posedge clk); #1 rst = 0;
        repeat (200) @(posedge clk);
        if (TEST == 1) begin ktest; $finish; end
        if (TEST == 2) begin vtest; $finish; end
        if (TEST == 3) begin stest; if (KONLY) $finish; end
        if (TEST == 5) $readmemh("frame.hex", mem.mem);      // (run_spv.py: records, textures and numbers as the SDRAM has them)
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
                else if (tok == "k") begin       // a launch list, then another shader (prog2.hex)
                    r = $fscanf(f, "%h", d); tex_flush;
                    frame_begin(8'h07, 24'd0); word(32'd1); frame_end;
                    frame_begin(8'h07, 24'd7); word(d); frame_end;
                    status; while (!st[5]) status;
                    frame_begin(8'h07, 24'd0); word(32'd1); frame_end;
                    for (i = 0; i < 2048; i = i + 1) prog[i] = UNSET;
                    $readmemh("prog2.hex", prog);
                    loadprog(0);
                    frame_begin(8'h07, 24'd0); word(32'd0); frame_end;
                end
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
                else if (tok == "c") begin r = $fscanf(f, "%d", a); $display("MARK cycle=%0d tag=%0d", cycles, a); end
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
        if (TEST == 5) begin
            $display("KERNEL warp-cycles cyc=%0d iss=%0d fetch=%0d memw=%0d fpw=%0d op=%0d oth=%0d lost=%0d lw=%0d lfp=%0d lmul=%0d lmem=%0d mops=%0d mc=%0d",
                sys.\gpu_instance.cores[0].wide.core_instance.n_cyc , sys.\gpu_instance.cores[0].wide.core_instance.n_iss , sys.\gpu_instance.cores[0].wide.core_instance.n_fetch , sys.\gpu_instance.cores[0].wide.core_instance.n_memw , sys.\gpu_instance.cores[0].wide.core_instance.n_fpw , sys.\gpu_instance.cores[0].wide.core_instance.n_op , sys.\gpu_instance.cores[0].wide.core_instance.n_oth , sys.\gpu_instance.cores[0].wide.core_instance.n_lost , sys.\gpu_instance.cores[0].wide.core_instance.n_lw , sys.\gpu_instance.cores[0].wide.core_instance.n_lfp , sys.\gpu_instance.cores[0].wide.core_instance.n_lmul , sys.\gpu_instance.cores[0].wide.core_instance.n_lmem , sys.\gpu_instance.cores[0].wide.core_instance.n_mops , sys.\gpu_instance.cores[0].wide.core_instance.n_mc );
            $display("KERNEL dmem accesses=%0d misses=%0d writebacks=%0d busy=%0d fill_cycles=%0d", sys.\dmem.n_acc , sys.\dmem.n_miss , sys.\dmem.n_wb , sys.\dmem.n_busy , sys.\dmem.n_cfill );
        end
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
        if (DUMP && MA <= 21) $writememh("mem.hex", mem.mem);
        else if (DUMP) begin               // (what is left out is 0)
            f = $fopen("mem.hex", "w");
            for (i = 0; i < (1 << MA); i = i + 64) begin
                d = 0; for (k = 0; k < 64; k = k + 1) d = d | mem.mem[i + k];
                if (d != 0) begin $fdisplay(f, "@%h", i); for (k = 0; k < 64; k = k + 1) $fdisplay(f, "%h", mem.mem[i + k]); end
            end
            $fclose(f);
        end
        f = $fopen("fb.hex", "w");
        for (i = 0; i < NPIX; i = i + 1) begin
            d = mem.mem[(i / FBW) * (FBW > 320 ? 512 : 256) + (i % FBW) / 2];
            $fdisplay(f, "%h", (i % 2) ? d[31:16] : d[15:0]);
        end
        $fclose(f);
        $finish;
    end
    initial begin
        #(SIMT); $display("TIMEOUT");
`ifdef SBDBG
        $display("ERROR state: list ls=%0d l_c=%0d, dmem k_md=%b k_p=%0d rq_p=%0d in_p=%0d wq_p=%0d op=%0d o_left=%0d o_lag=%0d wo=%0d n_ent=%0d, dispatch blocks=%0d busy=%b hold=%0d", sys.\host.ls , sys.\host.l_c , sys.\dmem.k_md , sys.\dmem.k_p , sys.\dmem.rq_p , sys.\dmem.in_p , sys.\dmem.wq_p , sys.\dmem.op , sys.\dmem.o_left , sys.\dmem.o_lag , sys.\dmem.wo , sys.n_ent, sys.\gpu_instance.dispatch_instance.blocks_dispatched , sys.\gpu_instance.dispatch_instance.core_busy , sys.\gpu_instance.dispatch_instance.hold );
`endif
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
    // per phase (0 vertex, 1 setup, 2 between, 3 drawing): cycles, issued, words of every port
    integer mc [0:3][0:39]; integer mx, my, mw;
    initial for (mx = 0; mx < 4; mx = mx + 1) for (my = 0; my < 40; my = my + 1) mc[mx][my] = 0;
    always @(posedge clk) begin
        mw = sys.l_busy ? ((sys.ctl_start && !sys.g_done) ? (sys.pbase[2] ? 1 : 0) : 2) : rbusy ? 3 : -1;
        if (mw >= 0) begin
            mc[mw][0] = mc[mw][0] + 1;
            if (sys.\gpu_instance.cores[0].wide.core_instance.tc_iss ) mc[mw][1] = mc[mw][1] + 1;
            if (sys.\dmem.n_cwv ) mc[mw][2] = mc[mw][2] + 1;
            if (sys.\dmem.n_swv ) mc[mw][3] = mc[mw][3] + 1;
            for (my = 0; my < XN; my = my + 1) if (xv[my] || xn[my]) begin mx = 4 + (my < 12 ? my : my - 3); mc[mw][mx] = mc[mw][mx] + 1; end
            my = 0; for (mx = 0; mx < WN; mx = mx + 1) if (sys.\gpu_instance.cores[0].wide.core_instance.running [mx]) my = my + 1;
            mc[mw][15] = mc[mw][15] + my;
            if (sys.\gpu_instance.cores[0].rast.raster_instance.scanning ) mc[mw][16] = mc[mw][16] + 1;
            if (sys.\gpu_instance.cores[0].rast.raster_instance.quad_take ) mc[mw][17] = mc[mw][17] + 1;
            if (sys.\gpu_instance.cores[0].rast.raster_instance.accept ) mc[mw][18] = mc[mw][18] + 1;
            if (sys.\gpu_instance.cores[0].rast.raster_instance.full ) mc[mw][19] = mc[mw][19] + 1;
            if (!sys.\gpu_instance.cores[0].rast.raster_instance.scanning && !sys.\gpu_instance.cores[0].rast.raster_instance.tri_pend ) mc[mw][20] = mc[mw][20] + 1;
            if (sys.\gpu_instance.cores[0].rast.raster_instance.bandc.ctl.fl_busy ) mc[mw][21] = mc[mw][21] + 1;
            if (sys.\gpu_instance.cores[0].rast.raster_instance.z_go ) mc[mw][23] = mc[mw][23] + 1;
            if (sys.\gpu_instance.cores[0].rast.raster_instance.z_two ) mc[mw][24] = mc[mw][24] + 1;
            if (sys.\gpu_instance.cores[0].rast.raster_instance.quad_two ) mc[mw][17] = mc[mw][17] + 1;
            if (my == 0) mc[mw][22] = mc[mw][22] + 1;
            for (mx = 0; mx < WN; mx = mx + 1) begin my = 25 + (sys.\gpu_instance.cores[0].wide.core_instance.tc_st >> (4 * mx) & 15); mc[mw][my] = mc[mw][my] + 1; end
        end
    end
    // trace.txt, a line every TRB cycles and at every change of stage: cycle, stage (3: drawing, 2: between launches, else 16 + the program's address / 256),
    // cycles, issued, the 12 states of tc_st over the warps, the 16 opcodes issued, lanes with a thread / with a covered pixel at the issues, the same
    // for FP instructions, memory pipeline full, warps started, their quads, pixels; TEX issued
    parameter integer TRB = 0;
    integer tr [0:47]; integer tp [0:31]; integer trf, ti, tst, tsd, tpx;
    initial if (TRB != 0) begin trf = $fopen("trace.txt", "w"); tsd = -1; for (ti = 0; ti < 48; ti = ti + 1) tr[ti] = 0; for (ti = 0; ti < 32; ti = ti + 1) tp[ti] = 0; end
    always @(posedge clk) if (TRB != 0) begin
        tst = sys.l_busy ? ((sys.ctl_start && !sys.g_done) ? 16 + sys.pbase : 2) : rbusy ? 3 : -1;
        if (tsd >= 0 && (tst != tsd || tr[0] >= TRB)) begin
            $fwrite(trf, "%0d %0d", cycles, tsd); for (ti = 0; ti < 39; ti = ti + 1) begin $fwrite(trf, " %0d", tr[ti]); tr[ti] = 0; end $fwrite(trf, "\n");
        end
        tsd = tst;
        if (sys.\gpu_instance.cores[0].rast.raster_instance.tc_acc ) begin
            tp[sys.\gpu_instance.cores[0].rast.raster_instance.tc_aw ] = sys.\gpu_instance.cores[0].rast.raster_instance.tc_ap ;
            tr[35] = tr[35] + 1; tr[36] = tr[36] + sys.\gpu_instance.cores[0].rast.raster_instance.tc_aq ; tr[37] = tr[37] + sys.\gpu_instance.cores[0].rast.raster_instance.tc_ap ;
        end
        if (tst >= 0) begin
            tr[0] = tr[0] + 1;
            for (ti = 0; ti < WN; ti = ti + 1) begin tpx = 2 + (sys.\gpu_instance.cores[0].wide.core_instance.tc_st >> (4 * ti) & 15); tr[tpx] = tr[tpx] + 1; end
            if (sys.\gpu_instance.cores[0].wide.core_instance.tc_tex ) tr[38] = tr[38] + 1;
            if (sys.\gpu_instance.cores[0].wide.core_instance.tc_mc ) tr[34] = tr[34] + 1;
            if (sys.\gpu_instance.cores[0].wide.core_instance.tc_iss ) begin
                tr[1] = tr[1] + 1; tpx = sys.\gpu_instance.cores[0].wide.core_instance.tc_op ; tr[14 + tpx] = tr[14 + tpx] + 1;
                ti = sys.\gpu_instance.cores[0].wide.core_instance.tc_th ; tr[30] = tr[30] + ti; if (tpx >= 10 && tpx <= 14) tr[32] = tr[32] + ti;
                ti = (tst == 3) ? tp[sys.\gpu_instance.cores[0].wide.core_instance.tc_w ] : ti; tr[31] = tr[31] + ti; if (tpx >= 10 && tpx <= 14) tr[33] = tr[33] + ti;
            end
        end
    end
    final if (TRB != 0) $fclose(trf);
    parameter integer WN = 4;
    final for (mx = 0; mx < 4; mx = mx + 1) begin
        $write("KERNEL MON %0d", mx); for (my = 0; my < 39; my = my + 1) $write(" %0d", mc[mx][my]); $write("\n");
    end
endmodule
module memarr #(parameter MA = 21); reg [31:0] mem [0:(1 << MA) - 1]; endmodule
