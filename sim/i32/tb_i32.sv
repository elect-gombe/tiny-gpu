`default_nettype none
`timescale 1ns/1ns
// The 32-bit integer mode of core_pipe_wide (I32 = 1, set up like syn/x138): runs prog.hex on NB blocks of T threads against a memory of 2^17 words (mem.hex; 2^17 more words at the whole memory's half word 0x280000),
// a lane's answers 1 .. 8 cycles late at random; the memory goes to out.hex. sim/i32/run_i32.py makes the program and checks the memory.
`ifdef TG_BIG
module tb_i32 #(parameter T = 4, parameter W = 4, parameter RF = 1, parameter DUAL = 0, LEAN = 0);
`else
module tb_i32 #(parameter T = 4, parameter W = 4, parameter RF = 1, parameter LAST = T);      // LAST: threads of the last block
`endif
    localparam NL = T * W, NB = 12, TG = T / 4;
    reg clk = 0, clk2 = 0, reset = 1;
    initial forever begin #5 clk2 = 1; clk = ~clk; #5 clk2 = 0; end      // (edges in one step: the register file's block RAMs are on clk2)
    reg [63:0] prog [0:1023]; reg [31:0] mem [0:262143];
    reg [W-1:0] wrst = '1, start = '0; wire [W-1:0] done; reg [W-1:0] busy = '0;
`ifdef TG_BIG
    wire [9:0] rpc [W-1:0]; reg [7:0] bid [W-1:0]; wire [$clog2(T):0] tc [W-1:0];
`else
    wire [9:0] rpc [W-1:0]; reg [7:0] bid [W-1:0]; reg [$clog2(T):0] tc [W-1:0];
`endif
    wire [W-1:0] pv; wire [9:0] pa [W-1:0]; reg [W-1:0] pr = '0; reg [63:0] pd [W-1:0];
    wire [NL-1:0] rv, wv; reg [NL-1:0] rr = '0, wr = '0; wire [22:0] ra [NL-1:0], wa [NL-1:0], rq [T-1:0];
    function automatic [17:0] at(input [22:0] a); at = {a[22], a[17:1]}; if (a[22] && a[21:18] != 4'hA) $display("ERROR address %h", a); endfunction
    reg [15:0] rd [NL-1:0]; reg [15:0] rh [T-1:0]; wire [15:0] wd [NL-1:0], wh [T-1:0]; wire [T-1:0] ww;
    wire [15:0] z16 [T-1:0]; wire [31:0] z32 [T-1:0], zc [TG-1:0]; for (genvar i = 0; i < T; i++) begin assign z16[i] = '0; assign z32[i] = '0; end
    // constant k of the frame: a value the test can work out
    wire [10:0] cra [TG-1:0];
    for (genvar q = 0; q < TG; q++) begin : c reg [31:0] cq; always @(posedge clk) cq <= {21'd0, cra[q]} * 32'h9E3779B1; assign zc[q] = cq; end
`ifdef TG_BIG
    for (genvar i = 0; i < W; i++) begin assign rpc[i] = '0; assign tc[i] = ($clog2(T)+1)'(T); end
    core_pipe_wide #(.DATA_MEM_ADDR_BITS(23), .DATA_MEM_DATA_BITS(16), .PROGRAM_MEM_ADDR_BITS(10), .PROGRAM_MEM_DATA_BITS(64), .THREADS_PER_BLOCK(T), .WARPS(W),
        .ICACHE(1), .ICACHE_LINES(1024), .HAS_DIV(0), .FP_LANES(T), .FP32(1), .RASTER(1), .LOGIC(1), .RCP(1), .SHLSU(1), .TEXC(1), .CSCALE(0), .FMA(1), .HASCMP(0),
        .FP_IREG(0), .FP_FPIPE(3), .SB(2), .FP16(0), .FPRF(1), .WRD(1), .RF2X(RF), .RCP1(LEAN), .DSP1(LEAN), .DUAL(DUAL), .MEMQ(0), .I32(1)) core (
`else
    for (genvar i = 0; i < W; i++) begin assign rpc[i] = '0; initial tc[i] = ($clog2(T)+1)'(T); end
    core_pipe_wide #(.DATA_MEM_ADDR_BITS(23), .DATA_MEM_DATA_BITS(16), .PROGRAM_MEM_ADDR_BITS(10), .PROGRAM_MEM_DATA_BITS(64), .THREADS_PER_BLOCK(T), .WARPS(W),
        .ICACHE(1), .ICACHE_LINES(1024), .HAS_DIV(0), .FP_LANES(T), .FP32(1), .RASTER(1), .LOGIC(1), .RCP(1), .SHLSU(1), .TEXC(1), .CSCALE(0), .FMA(1), .HASCMP(0),
        .FP_IREG(0), .FP_FPIPE(3), .SB(2), .FP16(0), .FPRF(1), .WRD(1), .RF2X(RF), .MEMQ(0), .I32(1)) core (
`endif
        .clk(clk), .clk2(clk2), .ic_keep(1'b0), .ic_ctx(1'b0), .reset(reset), .r_mode(1'b0), .warp_reset(wrst), .reset_pc(rpc), .start(start), .done(done), .block_id(bid), .thread_count(tc),
        .program_mem_read_valid(pv), .program_mem_read_address(pa), .program_mem_read_ready(pr), .program_mem_read_data(pd),
        .data_mem_read_valid(rv), .data_mem_read_address(ra), .data_mem_read_address_q(rq), .data_mem_read_ready(rr), .data_mem_read_data(rd), .data_mem_read_data_hi(rh),
        .data_mem_write_valid(wv), .data_mem_write_address(wa), .data_mem_write_data(wd), .data_mem_write_wide(ww), .data_mem_write_data_hi(wh), .data_mem_write_ready(wr), .sm_out(3'd0),
        .preload_we('0), .preload_ra('0), .preload_d(z16), .preload_wide(1'b0), .preload_d_hi(z16), .preload_f_we(1'b0), .preload_fa('0), .preload_fd(z32),
        .tex_raddr_a(), .tex_raddr_b(), .tex_rdata_a('0), .tex_rdata_b('0), .tq_valid(), .tq_w(), .tq_rd(), .tq_a(), .tq_pop(1'b0), .tr_valid(1'b0), .tr_w('0), .tr_rd('0), .tr_d(z16),
        .emit_pre(), .emit_pre_w(), .emit_valid(), .emit_w(), .emit_color(), .emit_z(), .emit_ok(1'b1), .c_raddr(cra), .c_q(zc), .c2_q(zc), .tr_ready(), .preload_ok());
    int cnt [T-1:0], next = 0, fin = 0, cyc = 0, bad = 0;
    always @(posedge clk) begin
        pr <= '0; if (pv[0] && !pr[0]) begin pr[0] <= 1'b1; pd[0] <= prog[pa[0]]; end
        rr <= '0; wr <= '0;
        for (int l = 0; l < T; l++) if ((rv[l] && !rr[l]) || (wv[l] && !wr[l])) begin
            if (cnt[l] > 0) cnt[l] <= cnt[l] - 1;
            else begin
                cnt[l] <= $urandom_range(7);
                if (rv[l]) begin rr[l] <= 1'b1; {rh[l], rd[l]} <= ra[l][0] ? {16'hDEAD, mem[at(ra[l])][31:16]} : mem[at(ra[l])]; end
                else begin
                    wr[l] <= 1'b1;
                    if (ww[l]) mem[at(wa[l])] <= {wh[l], wd[l]}; else if (wa[l][0]) mem[at(wa[l])][31:16] <= wd[l]; else mem[at(wa[l])][15:0] <= wd[l];
                end
            end
        end
        cyc <= cyc + 1;
        for (int w = 0; w < W; w++) begin
            if (reset) begin end
            else if (busy[w]) begin
`ifdef TG_BIG
                if (wrst[w]) begin wrst[w] <= 1'b0; start[w] <= 1'b1; end
`else
                if (wrst[w]) begin wrst[w] <= 1'b0; start[w] <= 1'b1; tc[w] <= ($clog2(T)+1)'(bid[w] == 8'(NB - 1) ? LAST : T); end   // (at the start's edge, as dispatch.sv does)
`endif
                else if (done[w] && start[w]) begin busy[w] <= 1'b0; start[w] <= 1'b0; wrst[w] <= 1'b1; fin <= fin + 1; end
            end
        end
        for (int w = 0; w < W; w++) if (!reset && !busy[w] && wrst[w] && next < NB) begin busy[w] <= 1'b1; bid[w] <= 8'(next); next = next + 1; end
        if (fin == NB || cyc > 200000) begin
            $display("I32 %s cycles %0d", fin == NB ? "done" : "TIMEOUT", cyc);
            $writememh("out.hex", mem); $finish;
        end
    end
    initial begin
        $readmemh("prog.hex", prog); $readmemh("mem.hex", mem);
        for (int l = 0; l < T; l++) cnt[l] = 0;
        repeat (6) @(posedge clk); reset <= 1'b0;
    end
endmodule
