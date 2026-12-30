`timescale 1ns/1ps
// Simulation only: the user side of Gowin's DDR3 controller (1:4, 256 bits a command, in order) with two 16-bit chips at 400 MHz behind it.
// DL: cycles of ck (10 ns) from a command to its data when its row is open and nothing waits (not from a data sheet: Gowin gives none; to be varied).
// Rows stay open; another row of the same bank: precharge + activate 30 ns, two activates of a bank 55 ns apart; every 7.8 us a refresh, 260 ns.
module ddr3_user_model #(parameter MA = 21, DL = 22, QD = 16) (
    input ck, input crst, output cmd_ready, input cmd_en, input [2:0] cmd, input [28:0] addr, output wr_rdy, input wr_en, input [255:0] wr_data, input [31:0] wr_mask,
    output reg rd_v, output reg [255:0] rd_data);
    integer now = 0, bus = 0, qh = 0, qt = 0, act [0:7], row [0:7], b, t, w, n_hit = 0, n_miss = 0, n_cmd = 0; reg lastw = 0; integer ref_ = 780;
    integer due [0:QD-1]; reg [255:0] dat [0:QD-1]; reg isw [0:QD-1]; wire [27:0] wa = {addr[24:10], addr[27:25], addr[9:0]};
    reg [31:0] hi [int unsigned];         // what lies above the GPU's memory (tb.mem)
    final $display("DT ddr3: %0d commands, %0d rows hit, %0d missed", n_cmd, n_hit, n_miss);
    integer jit = 1; reg rdy = 0;
    assign cmd_ready = rdy && qt - qh < QD, wr_rdy = cmd_ready;
    initial for (b = 0; b < 8; b = b + 1) begin act[b] = -100; row[b] = -1; end
    always @(posedge ck) begin
        now <= now + 1; rd_v <= 0; jit = (jit * 1103515245 + 12345) & 32'h7fffffff; rdy <= !crst && (jit[20:16] != 0);        // (now and then not ready, as the real one may be)
        if (now >= ref_) begin ref_ = ref_ + 780; for (b = 0; b < 8; b = b + 1) begin row[b] = -1; act[b] = now + 26 - 6; end if (bus < now + 26) bus = now + 26; end
        if (cmd_en && cmd_ready) begin
            if ((cmd == 0) != wr_en || cmd > 1) begin $display("SB_ERROR ddr3_user_model: command %0d, data %0d", cmd, wr_en); $finish; end
            if (addr[2:0] != 0 || addr[28]) begin $display("SB_ERROR ddr3_user_model: address %h", addr); $finish; end
            n_cmd = n_cmd + 1; b = addr[27:25]; t = now > bus ? now : bus; if (lastw && cmd == 1) t = t + 4; else if (!lastw && cmd == 0) t = t + 2;
            if (row[b] != addr[24:10]) begin n_miss = n_miss + 1; if (t < act[b] + 6 - 3) t = act[b] + 6 - 3; act[b] = t + 2; t = t + 3; row[b] = addr[24:10]; end else n_hit = n_hit + 1;
            bus = t + 1; lastw = cmd == 0; isw[qt % QD] = cmd == 0; due[qt % QD] = t + (cmd == 0 ? 2 : DL);
            if (wa >= (28'd1 << MA)) begin for (w = 0; w < 8; w = w + 1) if (cmd == 0) begin for (int y = 0; y < 4; y = y + 1) if (wr_mask[4*w + y] !== 1'b1) hi[wa + w][8*y +: 8] = wr_data[32*w + 8*y +: 8]; end else dat[qt % QD][32*w +: 32] = hi.exists(wa + w) ? hi[wa + w] : 32'hDEADBEEF; end
            else for (w = 0; w < 8; w = w + 1) if (cmd == 0) begin for (int y = 0; y < 4; y = y + 1) if (wr_mask[4*w + y] !== 1'b1) tb.mem.mem[wa + w][8*y +: 8] = wr_data[32*w + 8*y +: 8]; end else dat[qt % QD][32*w +: 32] = tb.mem.mem[wa + w];
            qt = qt + 1;
        end
        if (qh != qt && now >= due[qh % QD]) begin if (!isw[qh % QD]) begin rd_v <= 1; rd_data <= dat[qh % QD]; end qh = qh + 1; end
    end
endmodule
// the ports (the GPU's XN with their MA bits of address, and the CPU's b_ with all 28, as in top_ddr.sv), the controller's model and its clock (not in step with clk) in the place of ddr_model
module ddr_dut #(parameter MA = 21, parameter XN = 14, DL = 22, parameter [XN-1:0] WIDE = 0, RD = 14'b01001111101111, WR = 14'b10110011010000, WG = 0) (
    input clk, input rst, input [XN-1:0] req, we, input [XN*MA-1:0] addr, input [XN*6-1:0] nb, input [XN*128-1:0] wdata, input [XN*8-1:0] wskip,
    output [XN-1:0] ack, wr_next, rd_valid, done, output [XN*128-1:0] rdata,
    input b_req, b_we, input [27:0] b_addr, input [127:0] b_wdata, output b_ack, b_wr_next, b_wdone, b_rd_valid, output [127:0] b_rdata);
    wire [(XN+1)*28-1:0] adx; wire [XN:0] wdn; genvar g; generate for (g = 0; g < XN; g = g + 1) begin : ax assign adx[28*g +: 28] = 28'(addr[MA*g +: MA]); end endgenerate
    assign adx[28*XN +: 28] = b_addr, b_wdone = wdn[XN]; wire b_done;
    reg ck = 0; initial begin #1.3; forever #2.497 ck = ~ck; end        // (clk: 10 ns here, 20 in truth)
    reg [2:0] cr = 7; always @(posedge ck) cr <= {cr[1:0], rst};
    wire a, b, c, d, e; wire [2:0] m; wire [28:0] ad; wire [255:0] wd, q; wire [31:0] wk;
    ddr_ports #(.XN(XN+1), .AW(28), .WIDE({1'b1, WIDE}), .RD({1'b1, RD}), .WR({1'b1, WR}), .WG({1'b0, WG})) p (.clk(clk), .rst(rst), .req({b_req, req}), .we({b_we, we}), .addr(adx), .nb({6'd1, nb}), .wdata({b_wdata, wdata}), .wskip({8'd0, wskip}), .ack({b_ack, ack}), .wr_next({b_wr_next, wr_next}),
        .rd_valid({b_rd_valid, rd_valid}), .done({b_done, done}), .wdone(wdn), .rdata({b_rdata, rdata}),
        .ck(ck), .crst(cr[2]), .cmd_ready(a), .cmd_en(b), .cmd(m), .c_addr(ad), .wr_rdy(c), .wr_en(d), .wr_data(wd), .wr_mask(wk), .rd_v(e), .rd_data(q));
    ddr3_user_model #(.MA(MA), .DL(DL)) u (.ck(ck), .crst(cr[2]), .cmd_ready(a), .cmd_en(b), .cmd(m), .addr(ad), .wr_rdy(c), .wr_en(d), .wr_data(wd), .wr_mask(wk), .rd_v(e), .rd_data(q));
endmodule
