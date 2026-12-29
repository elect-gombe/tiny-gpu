`timescale 1ns/1ns
// ddr_ports with every port busy at random: each port has a region of its own that it writes and reads back (a port that only writes or only reads shares it
// with another: the reader follows the writer's `done`). Every word is compared with what was written last; at the end the rate of the wide ports alone.
module memarr; reg [31:0] mem [0:(1<<21)-1]; endmodule
module tb;
    parameter integer SEED = 1, NREQ = 1500, DL = 22, RATE = 0; localparam XN = 14, NP = 12; localparam [XN-1:0] WIDE = 14'b11011010001110;
    reg clk = 0, rst = 1; always #5 clk = ~clk; memarr mem ();
    reg [XN-1:0] req = 0, we = 0; wire [XN-1:0] ack, wn, rv, dn; reg [XN*21-1:0] ad = 0; reg [XN*6-1:0] nb = 0; reg [XN*128-1:0] wd = 0; wire [XN*128-1:0] rd;
    ddr_dut #(.XN(XN), .WIDE(WIDE), .RD(14'b00001111101111), .WR(14'b00110011010000), .DL(DL)) dut (.clk(clk), .rst(rst), .req(req), .we(we), .addr(ad), .nb(nb), .wdata(wd), .ack(ack), .wr_next(wn), .rd_valid(rv), .done(dn), .rdata(rd));
    integer wrong = 0, words = 0, fin = 0, cyc = 0, reads = 0; wire rate = RATE != 0; always @(posedge clk) cyc <= cyc + 1;
    // pairs {writer, reader}: 4>5 6>6 7>7 10>9 11>8 13>12, readers only: 0 1 2 3 (what the testbench put there)
    function automatic integer partner(input integer p); case (p) 5: partner = 4; 9: partner = 10; 8: partner = 11; 12: partner = 13; default: partner = p; endcase endfunction
    reg [31:0] sh [0:XN*1024-1]; reg [XN-1:0] turn = 0;     // what each region (1,024 words, in steps of 5,000 so rows and banks differ) holds; turn[w]: the reader's
    function automatic [20:0] base(input integer p); base = 21'(p * 40000 + 8 * p) & ~21'd7; endfunction
    initial begin for (int p = 0; p < XN; p++) for (int i = 0; i < 1024; i++) begin sh[p*1024+i] = 32'h5A000000 ^ (p << 16) ^ i; mem.mem[base(p) + i] = sh[p*1024+i]; end repeat (20) @(posedge clk); rst <= 0; end
    for (genvar g = 0; g < NP; g = g + 1) begin : port
        localparam W = WIDE[g] ? 4 : 1; localparam CW = g == 4 || g == 6 || g == 7 || g == 10 || g == 11 || g == 13, CR = !CW || g == 6 || g == 7;
        integer r = SEED * 7919 + g * 104729, k, n, a, q, o, left; integer qa [0:15], qn [0:15], qh = 0, qt = 0, rk = 0;
        function automatic integer rnd(input integer x); rnd = (x * 1103515245 + 12345) & 32'h7fffffff; endfunction
        initial begin
            @(negedge rst); left = NREQ;
            while (left > 0) begin
                r = rnd(r); repeat (rate ? 0 : (r >> 12) % 12) @(posedge clk);
                r = rnd(r); n = 1 + (r >> 9) % ((r >> 20) % 8 == 0 ? 40 : 8); r = rnd(r); a = ((r >> 10) % (128 - n + 1)) * 8; r = rnd(r);
                if (CW && (!CR || r[15])) begin                                    // write: nothing of its own under way
                    while (qh != qt || (!CR && turn[g])) @(posedge clk);
                    req[g] <= 1; we[g] <= 1; ad[21*g +: 21] <= base(g) + 21'(a); nb[6*g +: 6] <= 6'(n); k = 0; q = 0;
                    while (q == 0) begin
                        @(posedge clk); if (ack[g]) req[g] <= 0;
                        if (wn[g]) begin for (o = 0; o < W; o++) begin r = rnd(r); wd[128*g + 32*o +: 32] <= r ^ (r << 13); sh[g*1024 + a + k + o] = r ^ (r << 13); end k = k + W; end
                        if (dn[g]) q = 1;
                    end
                    if (k != 8 * n) begin wrong = wrong + 1; $display("port %0d: %0d words taken, not %0d", g, k, 8 * n); end
                    words = words + 8 * n; if (!CR) begin turn[g] <= 1; @(posedge clk); @(posedge clk); end
                end else begin                                                      // read: up to 8 under way
                    if (CR && !CW && partner(g) != g) begin while (!turn[partner(g)]) @(posedge clk); end
                    while (qt - qh >= 8) @(posedge clk);
                    qa[qt % 16] = a; qn[qt % 16] = n; qt = qt + 1; req[g] <= 1; we[g] <= 0; ad[21*g +: 21] <= base(partner(g)) + 21'(a); nb[6*g +: 6] <= 6'(n);
                    @(posedge clk); while (!ack[g]) @(posedge clk); req[g] <= 0; words = words + 8 * n;
                    if (partner(g) != g) begin while (qh != qt) @(posedge clk); turn[partner(g)] <= 0; @(posedge clk); end
                    @(posedge clk);
                end
                left = left - 1;
            end
            while (qh != qt) @(posedge clk); fin = fin + 1;
        end
        initial begin #39900000 if (left > 0 || qh != qt) $display("port %0d stuck: %0d left, reads %0d of %0d, turn %b", g, left, qh, qt, turn); end
        always @(posedge clk) if (!rst) begin
            if (dn[g] && CR && !(we[g])) begin if (rk != 0) begin wrong = wrong + 1; $display("port %0d: done early", g); end qh = qh + 1; end
            if (rv[g]) begin
                reads = reads + W;
                for (int o = 0; o < W; o++) if (rd[128*g + 32*o +: 32] !== sh[partner(g)*1024 + qa[(qh + (rk == 0 && dn[g] ? 0 : 0)) % 16] + rk + o]) begin wrong = wrong + 1; if (wrong < 20) $display("%0t port %0d word %0d+%0d: %h", $time, g, qa[qh % 16], rk + o, rd[128*g + 32*o +: 32]); end
                rk = rk + W; if (rk >= 8 * qn[qh % 16]) rk = 0;
            end
        end
    end
    initial begin
        #40000000 $display("TIMEOUT fin=%0d wrong=%0d req=%b", fin, wrong, req); $finish;
    end
    always @(posedge clk) if (fin == NP) begin $display("RESULT seed=%0d words=%0d read=%0d cycles=%0d wrong=%0d hits=%0d misses=%0d", SEED, words, reads, cyc, wrong, dut.u.n_hit, dut.u.n_miss); $finish; end
endmodule
