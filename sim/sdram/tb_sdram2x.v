`timescale 1ns/1ps
// Random bursts through src/sdram_ctrl.sv into the SDRAM model; reads are checked against a
// copy of what was written.
module tb2x;
    reg clk = 0, reset = 1;
    reg clk2 = 1;                     // so its rising edges fall on clk's
    always #4.166 clk2 = ~clk2;      // 120 MHz
    always #8.332 clk = ~clk;         // 60 MHz, rising edges on clk2's
    reg req = 0, we = 0; reg [20:0] addr = 0; reg [5:0] nb = 1;
    wire ack, wr_next, rd_valid, done, ready;
    reg [31:0] wdata = 0; wire [31:0] rdata, rdata2; reg wide = 0;
    wire cke, cs_n, ras_n, cas_n, we_n; wire [10:0] sa; wire [1:0] sba; wire [3:0] dqm;
    wire [31:0] dq_o; wire dq_oe; wire [31:0] dq;
    assign dq = dq_oe ? dq_o : 32'hzzzzzzzz;
    sdram_2x #(.INIT_CYC(40)) ctrl (.clk(clk), .clk2(clk2), .reset(reset), .req(req), .we(we), .addr(addr), .nb(nb),
        .ack(ack), .wr_next(wr_next), .wdata(wdata), .rd_valid(rd_valid), .rdata(rdata), .rdata2(rdata2), .wide(wide), .done(done), .ready(ready),
        .sd_cke(cke), .sd_cs_n(cs_n), .sd_ras_n(ras_n), .sd_cas_n(cas_n), .sd_we_n(we_n),
        .sd_addr(sa), .sd_ba(sba), .sd_dqm(dqm), .sd_dq_out(dq_o), .sd_dq_oe(dq_oe), .sd_dq_in(dq));
    sdram_model #(.MEMW(14), .TCK(8.332), .TAC(5.4)) sd (.clk(clk2), .cke(cke), .cs_n(cs_n), .ras_n(ras_n), .cas_n(cas_n), .we_n(we_n),
        .addr(sa), .ba(sba), .dqm(dqm), .dq(dq));
    reg [31:0] shadow [0:(1<<14)-1];
    integer i, n, w, bad = 0, nreq = 0, nwords = 0, cyc = 0, busy_cyc = 0;
    reg [13:0] a14;
    always @(posedge clk) cyc = cyc + 1;
    // write data source: word w of the current request
    always @(posedge clk) if (wr_next) begin wdata <= shadow[{addr[13:0]} + w]; w = w + 1; end
    integer rk;
    always @(posedge clk) if (rd_valid) begin
        if (rdata !== shadow[addr[13:0] + rk]) begin bad = bad + 1; if (bad < 10) $display("BAD a=%h got %h want %h", addr[13:0]+rk, rdata, shadow[addr[13:0]+rk]); end
        rk = rk + 1;
        if (wide) begin
            if (rdata2 !== shadow[addr[13:0] + rk]) begin bad = bad + 1; if (bad < 10) $display("BAD2 a=%h got %h want %h", addr[13:0]+rk, rdata2, shadow[addr[13:0]+rk]); end
            rk = rk + 1;
        end
    end
    initial begin
        for (i = 0; i < (1<<14); i = i + 1) begin shadow[i] = 32'hdeadbeef; sd.mem[i] = 32'hdeadbeef; end
        repeat (3) @(posedge clk); reset = 0;
        wait (ready);
        // fill everything with writes first
        for (n = 0; n < 2000; n = n + 1) begin
            @(posedge clk);
            nb = 1 + ($random & 3); if ($random & 1) nb = nb + ($random & 15);
            a14 = $random; a14[2:0] = 0;
            if (a14[7:0] + nb * 8 > 256) nb = (256 - a14[7:0]) / 8;
            we = (n < 300) || ($random & 1);
            wide = !we && ($random & 1);
            if (we) for (i = 0; i < nb * 8; i = i + 1) shadow[a14 + i] = $random;
            addr = {7'd0, a14}; w = 0; rk = 0; req = 1;
            @(posedge clk); while (!ack) @(posedge clk);
            req = 0;
            while (!done) @(posedge clk);
            @(posedge clk);
            nreq = nreq + 1; nwords = nwords + nb * 8;
            if (!we && rk != nb * 8) begin bad = bad + 1; $display("short read %0d of %0d", rk, nb*8); end
        end
        begin : chk
            integer mm, q; mm = 0;
            for (q = 0; q < (1<<14); q = q + 1) if (sd.mem[q] !== shadow[q]) begin mm = mm + 1; if (mm < 4) $display("MEM a=%h mem=%h want=%h prev_want=%h next_want=%h", q, sd.mem[q], shadow[q], shadow[q-1], shadow[q+1]); end
            $display("memory mismatches=%0d", mm);
        end
        $display("SDRAM TEST requests=%0d words=%0d cycles=%0d bad=%0d model_errors=%0d refs=%0d words_per_cycle=%0.2f",
                 nreq, nwords, cyc, bad, sd.errors, sd.refs, nwords * 1.0 / cyc);
        $finish;
    end
endmodule
