// ae350_ddr.sv on ddr_ports.sv and a model of Gowin's DDR3 controller with all of its 1 GB: pipelined AHB transfers against a model byte by byte, while the GPU's ports are busy.
//   run: verilator --binary --timing -Wno-fatal -DSB_SIM --top-module tb ae350_ddr.sv ddr_ports.sv tb_ae350_ddr.sv && obj_dir/Vtb +seed=1 +n=200000 [+speed] (-DL2=0: without the second level; -DL2=3: a tiny one, whose lines change all the time)
`timescale 1ns/1ps
`default_nettype none
package mm;                                                     // the memory: words that nobody wrote have a value made from their address
    int unsigned mem [int unsigned];
    function automatic int unsigned init(int unsigned a); init = (a * 32'h9E3779B1) ^ (a >> 7) ^ 32'h5bd1e995; endfunction
    function automatic int unsigned rd(int unsigned a); rd = mem.exists(a) ? mem[a] : init(a); endfunction
endpackage
module ctl_model #(parameter DL = 22, QD = 16) (input wire ck, crst, output wire cmd_ready, input wire cmd_en, input wire [2:0] cmd, input wire [28:0] addr, output wire wr_rdy, input wire wr_en, input wire [255:0] wr_data, output reg rd_v, output reg [255:0] rd_data);
    import mm::*;                                               // (the times as in ddr3_user_model.sv)
    int now = 0, bus = 0, qh = 0, qt = 0, act [0:7], row [0:7], ref_ = 780, jit = 1, t; int unsigned wa; reg lastw = 0, rdy = 0; int due [0:QD-1]; reg [255:0] dat [0:QD-1]; reg isw [0:QD-1]; reg [2:0] b;
    assign cmd_ready = rdy && qt - qh < QD, wr_rdy = cmd_ready; initial for (int i = 0; i < 8; i++) begin act[i] = -100; row[i] = -1; end
    always @(posedge ck) begin
        now <= now + 1; rd_v <= 0; jit = (jit * 1103515245 + 12345) & 32'h7fffffff; rdy <= !crst && jit[20:16] != 0;
        if (now >= ref_) begin ref_ = ref_ + 780; for (int i = 0; i < 8; i++) begin row[i] = -1; act[i] = now + 20; end if (bus < now + 26) bus = now + 26; end
        if (cmd_en && cmd_ready) begin
            if ((cmd == 0) != wr_en || cmd > 1 || addr[2:0] != 0 || addr[28]) begin $display("FAIL controller: command %0d, data %0d, address %h", cmd, wr_en, addr); $finish; end
            b = addr[27:25]; t = now > bus ? now : bus; if (lastw && cmd == 1) t += 4; else if (!lastw && cmd == 0) t += 2;
            if (row[b] != int'(addr[24:10])) begin if (t < act[b] + 3) t = act[b] + 3; act[b] = t + 2; t += 3; row[b] = int'(addr[24:10]); end
            bus = t + 1; lastw = cmd == 0; isw[qt % QD] = cmd == 0; due[qt % QD] = t + (cmd == 0 ? 2 : DL); wa = 32'({addr[24:10], addr[27:25], addr[9:0]});
            for (int w = 0; w < 8; w++) if (cmd == 0) mem[wa + w] = wr_data[32*w +: 32]; else dat[qt % QD][32*w +: 32] = rd(wa + w);
            qt++;
        end
        if (qh != qt && now >= due[qh % QD]) begin if (!isw[qh % QD]) begin rd_v <= 1; rd_data <= dat[qh % QD]; end qh++; end
    end
endmodule
`ifndef STR
`define STR 3
`endif
`ifndef AHD
`define AHD 3
`endif
`ifndef AHT
`define AHT 5
`endif
`ifndef L2
`define L2 11
`endif
module tb;
    import mm::*;
    localparam XN = 14, AW = 28;
    reg clk = 0, ck = 0, rst = 1; always #10 clk = !clk; initial begin #1.3; forever #4.997 ck = !ck; end
    reg [2:0] cr = 7; always @(posedge ck) cr <= {cr[1:0], rst};
    reg [XN-1:0] req = 0, we = 0; reg [XN*AW-1:0] addr = 0; reg [XN*6-1:0] nb = 0; reg [XN*128-1:0] wdata = 0; wire [XN-1:0] ack, wn, rv, dn, wdn; wire [XN*128-1:0] rdata;
    wire sv, sw, so; wire [AW-4:0] sa;
    wire a, b, c, d, e; wire [2:0] m; wire [28:0] ad; wire [255:0] wd, q;
    wire cq_, cw_; wire [AW-1:0] ca_; wire [127:0] cd_; wire [XN-1:0] rq = {req[13:7], cq_, req[5:0]}, wq = {we[13:7], cw_, we[5:0]};
    wire [XN*AW-1:0] aq = {addr[XN*AW-1:7*AW], ca_, addr[6*AW-1:0]}; wire [XN*6-1:0] nq = {nb[83:42], 6'd1, nb[35:0]}; wire [XN*128-1:0] dq = {wdata[XN*128-1:7*128], cd_, wdata[6*128-1:0]};
    ddr_ports #(.XN(XN), .AW(AW), .WIDE(14'b11011011001110), .RD(14'b00001111101111), .WR(14'b00110011010000), .SNP(6)) p (.sn_v(sv), .sn_w(sw), .sn_own(so), .sn_a(sa), .clk(clk), .rst(rst), .req(rq), .we(wq), .addr(aq), .nb(nq), .wdata(dq), .ack(ack), .wr_next(wn), .rd_valid(rv), .done(dn), .wdone(wdn), .rdata(rdata),
        .ck(ck), .crst(cr[2]), .cmd_ready(a), .cmd_en(b), .cmd(m), .c_addr(ad), .wr_rdy(c), .wr_en(d), .wr_data(wd), .rd_v(e), .rd_data(q));
    int dl; ctl_model u (.ck(ck), .crst(cr[2]), .cmd_ready(a), .cmd_en(b), .cmd(m), .addr(ad), .wr_rdy(c), .wr_en(d), .wr_data(wd), .rd_v(e), .rd_data(q));
    reg [31:0] haddr = 0; reg [1:0] htrans = 0; reg hwrite = 0; reg [2:0] hsize = 0; reg [63:0] hwdata = 0; wire [63:0] hrdata; wire hready; reg sync = 0; wire clean;
    ae350_ddr #(.AW(AW), .L2(`L2), .STR(`STR), .AHEAD(`AHD), .AHT(`AHT)) dut (.sn_v(sv), .sn_w(sw), .sn_own(so), .sn_a(sa), .clk(clk), .reset(rst), .haddr(haddr), .htrans(htrans), .hwrite(hwrite), .hsize(hsize), .hwdata(hwdata), .hrdata(hrdata), .hready(hready), .sync_i(sync), .clean(clean),
        .m_req(cq_), .m_we(cw_), .m_addr(ca_), .m_ack(ack[6]), .m_wr_next(wn[6]), .m_wdone(wdn[6]), .m_wdata(cd_), .m_rd_valid(rv[6]), .m_rv2(rv[6]), .m_rdata(rdata[6*128 +: 128]));
    int unsigned bad = 0, nt = 0, nsync = 0, ngpu = 0, seed, n; bit speed, gpu;
    // ---- the GPU's ports, in the 8 MB from word GB on: 1, 9 wide reads, 5 a narrow one (nobody writes there: the first values), 4 narrow and 10 wide writes, read back at the end
    localparam int unsigned GB = 32'h0F000000;
    function automatic int unsigned gv(int unsigned x); gv = (x * 32'h2545F491) ^ 32'hABCD1234; endfunction
    for (genvar g = 0; g < 5; g++) begin : gp
        localparam P = g == 0 ? 1 : g == 1 ? 9 : g == 2 ? 5 : g == 3 ? 4 : 10, W = g == 2 || g == 3 ? 1 : 4, WE = g >= 3;
        int unsigned at, k, nn; bit nx = 0;
        always @(posedge clk) begin nx <= wn[P]; if (rv[P] && !WE) begin for (int i = 0; i < W; i++) if (rdata[128*P + 32*i +: 32] !== rd(at + k + i)) begin bad++; if (bad < 9) $display("port %0d word %h: %h", P, at + k + i, rdata[128*P + 32*i +: 32]); end k += W; end
            if (wn[P]) begin for (int i = 0; i < W; i++) wdata[128*P + 32*i +: 32] <= gv(at + k + i); k += W; end end
        initial if (WE || 1) begin wait (!rst); #1; if (gpu) forever begin
            repeat ($urandom_range(speed ? 40 : 12)) @(negedge clk); nn = $urandom_range(WE ? 8 : 4, 1); at = GB + (WE ? 32'h100000 * g : 0) + 8 * $urandom_range(4000); k = 0;
            addr[AW*P +: AW] = AW'(at); nb[6*P +: 6] = 6'(nn); we[P] = WE; req[P] = 1; do @(negedge clk); while (!ack[P]); req[P] = 0; while (!dn[P]) @(negedge clk); ngpu++; if (k != 8 * nn) begin bad++; $display("port %0d: %0d words of %0d", P, k, 8 * nn); end @(negedge clk); end end
    end
    int unsigned area [0:7];
    // ---- the CPU: transfers in a queue, their addresses and data overlap as AHB has it
    typedef struct packed { bit [31:0] a; bit w; bit [2:0] s; bit [63:0] d; bit [3:0] gap; } tr; tr Q [$]; tr cur; bit cv = 0; bit [7:0] rf [int unsigned];
    function automatic bit [7:0] rb(int unsigned x); if (rf.exists(x)) return rf[x]; begin automatic int unsigned y = rd(x >> 2); return y[8*x[1:0] +: 8]; end endfunction
    int gap = 0, cyc = 0;
    always @(posedge clk) begin cyc <= cyc + 1; if (hready && !rst) begin
        if (cv) begin nt++; for (int i = 0; i < (1 << cur.s); i++) begin automatic int unsigned x = cur.a + i;
            if (cur.w) rf[x] = cur.d[8*((x) % 8) +: 8]; else if (hrdata[8*(x % 8) +: 8] !== rb(x)) begin bad++; if (bad < 9) $display("read %h size %0d: byte %0d is %h, not %h", cur.a, cur.s, i, hrdata[8*(x % 8) +: 8], rb(x)); end end end
        cv = htrans[1]; if (cv) begin cur = Q.pop_front(); gap = cur.gap; end
        #1; hwdata = cv && cur.w ? cur.d : {$urandom, $urandom};
        end else #1;
        if (hready || !htrans[1]) begin
            if (Q.size() != 0 && gap == 0) begin htrans = 2; haddr = Q[0].a; hwrite = Q[0].w; hsize = Q[0].s; end else begin htrans = 0; haddr = $urandom; if (gap != 0) gap--; end end
    end
    task automatic one(int unsigned x, bit w, int s, int g); tr t; t.a = x >> s << s; t.w = w; t.s = 3'(s); t.d = {$urandom, $urandom}; t.gap = 4'(g); Q.push_back(t); endtask
    task automatic line(int unsigned x, bit w, int g); for (int i = 0; i < 4; i++) one((x & ~32'd31) | ((x + 8 * i) & 24), w, 3, i == 3 ? g : 0); endtask        // a cache's line, wrapping
    task automatic drain; wait (Q.size() == 0); @(negedge clk); while (cv) @(negedge clk); endtask
    int unsigned ow = 0;
    task automatic dosync; begin if ($urandom_range(1)) drain; else repeat ($urandom_range(40)) @(negedge clk); sync = 1; ow = cv && cur.w ? nt + 1 : 0;      // (the CPU goes on asking)
         do @(negedge clk); while (!clean); nsync++; if (nt < ow) begin bad++; if (bad < 9) $display("after sync: the write that was on the bus when it began waits still"); end
        begin automatic bit [4:0] w = p.cw, df; do begin @(negedge ck); df = p.cr - w; end while (df[4] || p.ov); @(negedge ck); end      // what was in the queue at that moment has reached the memory (nothing newer is waited for)
        foreach (rf[x]) begin automatic int unsigned y = rd(x >> 2); if (y[8*x[1:0] +: 8] !== rf[x]) begin bad++; if (bad < 9) $display("after sync: byte %h is %h, not %h", x, y[8*x[1:0] +: 8], rf[x]); end end
        rf.delete(); for (int i = 0; i < 24; i++) begin automatic int unsigned y = area[$urandom_range(7)] + $urandom_range(511);      // the GPU changes something meanwhile (by port 7), up to the last moment
            automatic int unsigned g = $urandom, k = 0, h = $urandom_range(2, 1); addr[AW*7 +: AW] = AW'(y >> 5 << 3); nb[6*7 +: 6] = 6'(h); we[7] = 1; req[7] = 1;
            while (k < 2 * h) begin @(posedge clk); if (ack[7]) req[7] <= 0; if (wn[7]) begin #1; wdata[128*7 +: 128] = {4{g}} ^ {32'd1, 32'd2, 32'd3, 32'(k)}; k++; end end
            do @(negedge clk); while (!wdn[7]); end
        sync = 0; end endtask
    int t0;
    task automatic rate(string s, int bytes); drain; $display("%s: %0d bytes in %0d cycles, %0d MB/s at 50 MHz", s, bytes, cyc - t0, bytes * 50 / (cyc - t0)); t0 = cyc; endtask
    initial begin
        if (!$value$plusargs("seed=%d", seed)) seed = 1; if (!$value$plusargs("n=%d", n)) n = 100000; speed = $test$plusargs("speed"); gpu = !$test$plusargs("quiet"); void'($urandom(seed));
        repeat (20) @(negedge clk); rst = 0; repeat (8) @(negedge clk);
        for (int i = 0; i < 8; i++) begin do area[i] = i < 4 ? ($urandom & 32'h3BFFFFC0) : area[i - 4] ^ (32'h20000000 >> ($urandom_range(1) ? i - 4 : $urandom_range(7))); while (area[i] >= 32'h3BFFF000); end      // the last four differ from the others in one high bit only
        if (speed) begin
            t0 = cyc; for (int i = 0; i < 2048; i++) line(32'h2000000 + 32 * i, 0, 0); rate("lines read one after the other", 65536);
            for (int i = 0; i < 2048; i++) line(32'h3000000 + 32 * i, 1, 0); rate("lines written one after the other", 65536);
            for (int i = 0; i < 1024; i++) begin line(32'h2000000 + 32 * i, 0, 0); line(32'h4000000 + 32 * i, 1, 0); end rate("copied (read + written)", 65536);
            for (int i = 0; i < 4096; i++) begin line(32'h6000000 + 32 * i, 0, 0); line(32'h6600000 + 32 * i, 0, 0); line(32'h65F8000 + 32 * i, 1, 0); end rate("copied as the CPU's cache does it (the destination is read too)", 131072);
            for (int i = 0; i < 2048; i++) begin line(32'h7000000 + 32 * i, 0, 0); line(32'h7304000 + 32 * i, 0, 0); line(32'h7608000 + 32 * i, 0, 0); line(32'h7600000 + 32 * i, 1, 0); end rate("two read, one written the same way", 65536);
            for (int i = 0; i < 2048; i++) begin line(32'h8000000 + 32 * i, 0, 0); line(32'h8600000 + 32 * i, 0, 0); if (i % 4 == 3) line(32'h9000000 + ($urandom & 32'hFFFFE0), 0, 0); end rate("two read in order, a line from anywhere after every 8th", 65536);
            for (int i = 0; i < 1024; i++) line($urandom & 32'h3BFFFFE0, 0, 0); rate("lines read from anywhere", 32768); 
            for (int i = 0; i < 1024; i++) line(32'h2000000 + 32 * i, 0, 0); drain; t0 = cyc; for (int i = 0; i < 1024; i++) line(32'h2000000 + 32 * (i * 37 % 1024), 0, 0); rate("lines read again, from anywhere in 32 KB", 32768);
            for (int i = 0; i < 2048; i++) one(32'h5000000 + 4 * i, 1, 2, 0); rate("words written one after the other (no cache)", 8192);
        end else while (nt < n) begin
            int unsigned x, k; k = $urandom_range(7); x = area[k];
            case ($urandom_range(9))
                0: for (int i = 0; i < 12; i++) line(x + 32 * i, 0, $urandom_range(3));
                1: for (int i = 0; i < 12; i++) line(x + 32 * i, 1, $urandom_range(3));
                2: if ($urandom_range(1)) for (int i = 0; i < 8; i++) begin line(x + 32 * i, 0, 0); line(area[$urandom_range(7)] + 32 * i, 1, 0); end
                   else begin int unsigned y, z; y = area[$urandom_range(7)] + 32 * $urandom_range(3); z = area[$urandom_range(7)]; for (int i = 0; i < 12; i++) begin line(x + 32 * i, 0, 0); line(y + 32 * i, 0, $urandom_range(2)); if ($urandom_range(3) == 0) line(z + 32 * i, $urandom_range(1), 0); if (i > 1 && $urandom_range(1)) line(y + 32 * (i - 2), 1, 0); end end
                3, 4, 5: for (int i = 0; i < 24; i++) one(area[$urandom_range(7)] + $urandom_range(255), $urandom_range(1), $urandom_range(3), $urandom_range(9) == 0 ? 15 : 0);
                6, 7: for (int i = 0; i < 20; i++) one(x + $urandom_range(127), $urandom_range(3) == 0, $urandom_range(3), $urandom_range(1));
                8: begin one(x, 1, 0, 0); drain; repeat ($urandom_range(120)) @(negedge clk); end
                9: if ($urandom_range(3) == 0) dosync; else line($urandom & 32'h3BFFFFFF, $urandom_range(1), 0);
            endcase
            while (Q.size() > 60) @(negedge clk);
        end
        dosync;
        $display("seed %0d: transfers %0d, syncs %0d, GPU requests %0d, wrong %0d: %s", seed, nt, nsync, ngpu, bad, bad ? "FAIL" : "PASS"); $finish;
    end
    int lt = 0, lc = 0; always @(posedge clk) if (nt != lt) begin lt <= nt; lc <= 0; end else if (lc == 20000) begin $display("FAIL: it stands still (transfers %0d, clean %0d)", nt, clean); $finish; end else lc <= lc + 1;
endmodule
`default_nettype wire
