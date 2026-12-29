// ae350_mem.sv with random AHB transfers against a model of the CPU's memory port: iverilog -g2012 syn/x138/ae350_mem.sv syn/x138/tb_ae350_mem.v
`timescale 1ns/1ns
module tb;
    reg clk = 0, reset = 1; always #5 clk = !clk;
    reg [31:0] haddr = 0; reg [1:0] htrans = 0; reg hwrite = 0; reg [2:0] hsize = 0; reg [63:0] hwdata = 0; wire [63:0] hrdata; wire hready;
    reg sync = 0; wire clean, m_req, m_we; wire [20:0] m_addr; wire [31:0] m_wdata;
    reg m_ack = 0, m_wr_next = 0, m_rd_valid = 0, m_done = 0; reg [31:0] m_rdata = 0; wire [31:0] rom_q; wire rom_r;
    ae350_mem dut (.clk(clk), .reset(reset), .haddr(haddr), .htrans(htrans), .hwrite(hwrite), .hsize(hsize), .hwdata(hwdata), .hrdata(hrdata), .hready(hready),
        .rom_haddr(32'd0), .rom_htrans(2'd0), .rom_hrdata(rom_q), .rom_hready(rom_r), .sync(sync), .clean(clean),
        .m_req(m_req), .m_we(m_we), .m_addr(m_addr), .m_ack(m_ack), .m_wr_next(m_wr_next), .m_wdata(m_wdata), .m_rd_valid(m_rd_valid), .m_rdata(m_rdata), .m_done(m_done));
    reg [31:0] mem [0:1023]; reg [7:0] ref_ [0:4095];
    // the memory: accepts after a while, then 8 words with gaps
    integer i, a, w;
    initial forever begin
        @(negedge clk);
        if (m_req) begin
            repeat ({$random} % 4) @(negedge clk);
            a = m_addr; w = m_we; m_ack = 1; @(negedge clk) m_ack = 0;
            for (i = 0; i < 8; i = i + 1) begin
                repeat ({$random} % 2) @(negedge clk);
                if (w) begin m_wr_next = 1; @(negedge clk); m_wr_next = 0; mem[a + i] = m_wdata; end
                else begin m_rd_valid = 1; m_rdata = mem[a + i]; @(negedge clk); m_rd_valid = 0; end
            end
            m_done = 1; @(negedge clk) m_done = 0;
        end
    end
    integer bad = 0, n, sz, ad, b, syncs = 0; reg wr; reg [63:0] wd;
    task xfer(input w_, input [31:0] ad_, input [2:0] s, input [63:0] d, output [63:0] q);
        begin
            @(negedge clk) haddr = ad_; htrans = 2'b10; hwrite = w_; hsize = s;
            #4; while (!hready) begin @(negedge clk); #4; end
            @(negedge clk) htrans = 0; hwdata = d;
            #4; while (!hready) begin @(negedge clk); #4; end
            q = hrdata;
        end
    endtask
    reg [63:0] q;
    initial begin
        for (i = 0; i < 1024; i = i + 1) begin mem[i] = $random; for (b = 0; b < 4; b = b + 1) ref_[4*i+b] = mem[i] >> (8*b); end
        repeat (3) @(negedge clk); reset = 0;
        for (n = 0; n < 20000; n = n + 1) begin
            sz = {$random} % 4; ad = (({$random} % ({$random} % 4 == 0 ? 4096 : 96)) >> sz) << sz; wr = {$random} % 2; wd = {$random, $random};
            xfer(wr, ad, sz, wd, q);
            for (b = 0; b < (1 << sz); b = b + 1)
                if (wr) ref_[ad + b] = wd >> (8 * ((ad + b) % 8));
                else if (q[8*((ad + b) % 8) +: 8] !== ref_[ad + b]) bad = bad + 1;
            if ({$random} % 50 == 0) begin           // a command to the GPU: the memory is to hold what was written
                @(negedge clk) sync = 1; while (!clean) @(negedge clk); sync = 0; syncs = syncs + 1;
                for (i = 0; i < 4096; i = i + 1) if (mem[i/4][8*(i%4) +: 8] !== ref_[i]) bad = bad + 1;
            end
        end
        $display("transfers %0d syncs %0d wrong %0d", n, syncs, bad);
        if (bad != 0) $display("FAIL"); else $display("PASS");
        $finish;
    end
    initial begin #20000000 $display("FAIL timeout"); $finish; end
endmodule
