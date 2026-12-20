`timescale 1ns/1ps
// tiny-gpu with the raster unit: loads prog.hex (fragment shader) into program memory,
// replays cmds.txt (host register writes and waits), then reads the colour buffer
// back into fb.hex. Command lines: "<addr> <data>" hex register write,
// "w" wait until the scanner is free, "i" wait until everything is idle.
module tb;
    parameter integer MAXCYC = 4000000;
    parameter integer NPIX = 128 * 96;
    parameter integer WR1 = 1;          // 1: one register write a cycle, 0: one every 2 cycles
    parameter integer TEXC = 0;         // 1: SDRAM (controller + model) on the gfx port
    parameter integer SD2X = 0;         // 1: the SDRAM at twice the GPU clock
    parameter integer BAND = 0;         // 1: the frame is in SDRAM: read it from there at the end
    parameter integer FBW = 128;
    parameter integer FBB = 0;          // BAND: SDRAM word address of the frame (256 words a line)
    reg clk = 0, reset = 1;
    reg clk2 = 1;                       // SD2X: its rising edges fall on clk's
    wire done;
    wire p_valid; wire [7:0] p_addr; reg [31:0] p_data;
    wire [3:0] d_rvalid; wire [31:0] d_raddr; wire [3:0] d_wvalid; wire [31:0] d_waddr; wire [63:0] d_wdata;
    reg reg_we = 0; reg [4:0] reg_addr = 0; reg [31:0] reg_wdata = 0;
    wire scan_busy, busy;
    reg [16:0] fb_raddr = 0; wire [15:0] fb_rdata;
    gpu dut (.clk(clk), .reset(reset), .start(1'b0), .done(done),
        .device_control_write_enable(1'b0), .device_control_data(8'd0),
        .program_mem_read_valid(p_valid), .program_mem_read_address(p_addr),
        .program_mem_read_ready(p_valid), .program_mem_read_data(p_data),
        .data_mem_read_valid(d_rvalid), .data_mem_read_address(d_raddr),
        .data_mem_read_ready(d_rvalid), .data_mem_read_data(64'd0),
        .data_mem_write_valid(d_wvalid), .data_mem_write_address(d_waddr),
        .data_mem_write_data(d_wdata), .data_mem_write_ready(d_wvalid),
        .reg_we(reg_we), .reg_addr(reg_addr), .reg_wdata(reg_wdata),
        .raster_scan_busy(scan_busy), .raster_busy(busy),
        .fb_clk(clk), .fb_raddr(fb_raddr), .fb_rdata(fb_rdata), .reg_ready(reg_ready),
        .gfx_req(g_req), .gfx_we(g_we), .gfx_wide(g_wide), .gfx_rdata2(g_rdata2), .gfx_addr(g_addr), .gfx_nb(g_nb), .gfx_ack(g_ack),
        .gfx_wr_next(g_wr_next), .gfx_wdata(g_wdata), .gfx_rd_valid(g_rv), .gfx_rdata(g_rdata), .gfx_done(g_done));
    wire reg_ready;
    wire g_req, g_we; wire [20:0] g_addr; wire [5:0] g_nb; wire [31:0] g_wdata;
    wire g_ack, g_wr_next, g_rv, g_done; wire [31:0] g_rdata, g_rdata2; wire g_wide;
    integer sd_busy = 0;
    generate if (TEXC || BAND) begin : sd
        wire cke, cs_n, ras_n, cas_n, we_n; wire [10:0] sa; wire [1:0] sba; wire [3:0] dqm;
        wire [31:0] dq_o; wire dq_oe; wire [31:0] dq;
        assign dq = dq_oe ? dq_o : 32'hzzzzzzzz;
        wire [3:0] cst;
        if (SD2X) begin : x2
            sdram_2x #(.INIT_CYC(40)) ctrl (.clk(clk), .clk2(clk2), .reset(reset), .req(g_req), .we(g_we), .wide(g_wide), .addr(g_addr), .nb(g_nb),
                .ack(g_ack), .wr_next(g_wr_next), .wdata(g_wdata), .rd_valid(g_rv), .rdata(g_rdata), .rdata2(g_rdata2), .done(g_done), .ready(),
                .sd_cke(cke), .sd_cs_n(cs_n), .sd_ras_n(ras_n), .sd_cas_n(cas_n), .sd_we_n(we_n),
                .sd_addr(sa), .sd_ba(sba), .sd_dqm(dqm), .sd_dq_out(dq_o), .sd_dq_oe(dq_oe), .sd_dq_in(dq));
            assign cst = ctrl.ctrl.st;
        end else begin : x1
            sdram_ctrl #(.INIT_CYC(20)) ctrl (.clk(clk), .reset(reset), .req(g_req), .we(g_we), .addr(g_addr), .nb(g_nb),
                .ack(g_ack), .wr_next(g_wr_next), .wdata(g_wdata), .rd_valid(g_rv), .rdata(g_rdata), .done(g_done), .ready(), .go_burst(1'b1), .wr_take(),
                .sd_cke(cke), .sd_cs_n(cs_n), .sd_ras_n(ras_n), .sd_cas_n(cas_n), .sd_we_n(we_n),
                .sd_addr(sa), .sd_ba(sba), .sd_dqm(dqm), .sd_dq_out(dq_o), .sd_dq_oe(dq_oe), .sd_dq_in(dq));
            assign cst = ctrl.st;
            assign g_rdata2 = 32'd0;
        end
        sdram_model #(.MEMW(21), .TCK(SD2X ? 8.332 : 10.0), .TAC(SD2X ? 5.4 : 2.0)) mem (.clk(SD2X ? clk2 : ~clk),
            .cke(cke), .cs_n(cs_n), .ras_n(ras_n), .cas_n(cas_n), .we_n(we_n), .addr(sa), .ba(sba), .dqm(dqm), .dq(dq));
        always @(posedge clk) if (cst != 4'd5) sd_busy = sd_busy + 1;
        // per kind of traffic (by address): requests, words, controller cycles from ACTIVE to idle
        // 0 frame write-out, 1 records, 2 bins, 3 active lists, 4 texture fills, 5 texture upload
        integer k_req [0:5]; integer k_wd [0:5]; integer k_cyc [0:5];
        integer cat, kk;
        initial for (kk = 0; kk < 6; kk = kk + 1) begin k_req[kk] = 0; k_wd[kk] = 0; k_cyc[kk] = 0; end
        always @(posedge clk) begin
            if (g_req && g_ack) begin
                cat = (g_addr >= 21'h180000) ? (g_we ? 5 : 4) : (g_addr >= 21'h0E0000) ? 3 : (g_addr >= 21'h0C0000) ? 2 : (g_addr >= 21'h040000) ? 1 : 0;
                k_req[cat] = k_req[cat] + 1; k_wd[cat] = k_wd[cat] + g_nb * 8;
            end
            if (cst > 4'd6) k_cyc[cat] = k_cyc[cat] + 1;
        end
        task report;
            for (kk = 0; kk < 6; kk = kk + 1)
                $display("SDRAM kind=%0d reqs=%0d words=%0d cycles=%0d eff=%0.2f", kk, k_req[kk], k_wd[kk], k_cyc[kk],
                         k_cyc[kk] ? k_wd[kk] * 1.0 / k_cyc[kk] : 0.0);
        endtask
    end else begin : nosd
        assign g_ack = 1'b0; assign g_wr_next = 1'b0; assign g_rv = 1'b0; assign g_done = 1'b0; assign g_rdata = 32'd0; assign g_rdata2 = 32'd0;
    end endgenerate
    reg [31:0] pmem [0:255];
    // SD2X: GPU at 60 MHz, SDRAM at 120 MHz (sdram_2x.sv), rising edges lined up
    generate if (SD2X) begin : c2
        always #8.332 clk = ~clk;
        always #4.166 clk2 = ~clk2;
    end else begin : c1
        always #5 clk = ~clk;
    end endgenerate
    always @* p_data = pmem[p_addr];
    integer f, r, i, cycles, quads, emits, issued, texs;
    reg [8*8-1:0] tok; reg [31:0] a, d;
    generate if (BAND) begin : bdbg
        always @(posedge clk) if (!reset && $test$plusargs("bdbg") && (cycles % 1000 == 0))
            $display("BDBG c=%0d rs=%0d bs=%0d band=%0d nN=%0d nI=%0d nA=%0d aI=%0d ft=%0d ld=%0d cp=%0d ahd_v=%0d stg_n=%0d fl_busy=%0d fl_clr=%0d clr=%0d tri_pend=%0d idle=%0d",
                cycles, dut.\cores[0].rast.raster_instance.bandc.ctl.rs , dut.\cores[0].rast.raster_instance.bandc.ctl.bs , dut.\cores[0].rast.raster_instance.bandc.ctl.band , dut.\cores[0].rast.raster_instance.bandc.ctl.nN , dut.\cores[0].rast.raster_instance.bandc.ctl.nI , dut.\cores[0].rast.raster_instance.bandc.ctl.nA , dut.\cores[0].rast.raster_instance.bandc.ctl.aI , dut.\cores[0].rast.raster_instance.bandc.ctl.ft , dut.\cores[0].rast.raster_instance.bandc.ctl.loading , dut.\cores[0].rast.raster_instance.bandc.ctl.copying ,
                dut.\cores[0].rast.raster_instance.bandc.ctl.ahd_v , dut.\cores[0].rast.raster_instance.bandc.ctl.stg_n , dut.\cores[0].rast.raster_instance.bandc.ctl.fl_busy , dut.\cores[0].rast.raster_instance.bandc.ctl.fl_clr , dut.\cores[0].rast.raster_instance.bandc.ctl.clr_busy , dut.\cores[0].rast.raster_instance.bandc.ctl.tri_pend , dut.\cores[0].rast.raster_instance.bandc.ctl.pipe_idle );
    end endgenerate
    always @(posedge clk) if (!reset) begin
        cycles = cycles + 1;
        quads = quads + dut.\cores[0].rast.raster_instance.quad_take ;
        emits = emits + dut.\cores[0].rast.raster_instance.emit_valid ;
        issued = issued + dut.\cores[0].wide.core_instance.issue_fire ;
    end
    task wr(input [4:0] ad, input [31:0] da);
        begin
            @(negedge clk); reg_we = 0;
            while (!reg_ready) @(negedge clk);
            reg_we = 1; reg_addr = ad; reg_wdata = da;
            if (!WR1) begin @(negedge clk); reg_we = 0; end
        end
    endtask
    initial begin
        cycles = 0; quads = 0; emits = 0; issued = 0;
        for (i = 0; i < 256; i = i + 1) pmem[i] = 0;
        $readmemh("prog.hex", pmem);
        repeat (4) @(posedge clk); #1 reset = 0;
        f = $fopen("cmds.txt", "r");
        while (!$feof(f)) begin
            r = $fscanf(f, "%s", tok);
            if (r == 1) begin
                if (tok != "w" && tok != "i" && tok != "c") ;
                else begin @(negedge clk); reg_we = 0; end
                if (tok == "w") begin
                    while (scan_busy) @(negedge clk);
                end else if (tok == "i") begin
                    while (busy) @(negedge clk);
                end else if (tok == "c") begin
                    r = $fscanf(f, "%d", a);
                    $display("MARK cycle=%0d tag=%0d quads=%0d emits=%0d issued=%0d", cycles, a, quads, emits, issued);
                end else begin
                    r = $sscanf(tok, "%h", a);
                    r = $fscanf(f, "%h", d);
                    wr(a[4:0], d);
                end
            end
            if (cycles > MAXCYC) begin $display("TIMEOUT"); $finish; end
        end
        $fclose(f);
        @(negedge clk); reg_we = 0;
        f = $fopen("fb.hex", "w");
        if (BAND) begin
            for (i = 0; i < NPIX; i = i + 1) begin
                d = sd.mem.mem[FBB + (i / FBW) * 256 + (i % FBW) / 2];
                $fdisplay(f, "%h", (i % 2) ? d[31:16] : d[15:0]);
            end
        end else
        for (i = 0; i < NPIX; i = i + 1) begin
            @(negedge clk); fb_raddr = i; @(negedge clk); @(posedge clk); #1 $fdisplay(f, "%h", fb_rdata);
        end
        $fclose(f);
        $display("RESULT cycles=%0d quads=%0d emits=%0d issued=%0d", cycles, quads, emits, issued);
        if (BAND) $display("BAND loads=%0d carries=%0d", dut.\cores[0].rast.raster_instance.bandc.ctl.n_tri_bands ,
                           dut.\cores[0].rast.raster_instance.bandc.ctl.n_carry );
        if (TEXC || BAND) sd.report;
        if (TEXC) $display("TEXC looks=%0d fills=%0d sdram_busy=%0d model_errors=%0d", dut.\cores[0].rast.raster_instance.tcache.n_look ,
                           dut.\cores[0].rast.raster_instance.tcache.n_fill , sd_busy, sd.mem.errors);
        $finish;
    end
endmodule
