// Simulation only: a CPU that works in the memory above the GPU's 8 MB all the time (lines and words, written and read back), through ae350_ddr.sv; for tb.v's LOAD = 1
module cpu_load (input wire clk, rst, output wire b_req, b_we, output wire [27:0] b_addr, output wire [127:0] b_wdata, input wire b_ack, b_wr_next, b_wdone, b_rd_valid, input wire [127:0] b_rdata);
    reg [31:0] a = 0; reg [1:0] tr = 0; reg w = 0; reg [63:0] wd = 0; wire [63:0] q; wire rdy, clean; reg sync = 0;
    ae350_ddr d (.clk(clk), .reset(rst), .haddr(a), .htrans(tr), .hwrite(w), .hsize(3'd3), .hwdata(wd), .hrdata(q), .hready(rdy), .sync(sync), .clean(clean),
        .m_req(b_req), .m_we(b_we), .m_addr(b_addr), .m_ack(b_ack), .m_wr_next(b_wr_next), .m_wdone(b_wdone), .m_wdata(b_wdata), .m_rd_valid(b_rd_valid), .m_rv2(b_rd_valid), .m_rdata(b_rdata));
    // passes over 64 KB somewhere in the 1 GB: written with numbers made from the address and the pass, then read; a sync now and then
    int unsigned base = 32'h00800000, i = 0, pass = 0, bad = 0, n = 0; reg rd = 0, dv = 0, dw; reg [31:0] da; reg [7:0] sc = 0;
    function automatic [63:0] f(input [31:0] x, input int unsigned p); f = {x * 32'h9E3779B1 + p, x ^ (p * 32'h01000193)}; endfunction
    always @(posedge clk) if (rst) begin tr <= 0; dv <= 0; end else begin
        sc <= sc + 1'b1; if (sync && clean) sync <= 0; else if (sc == 8'hff && $urandom_range(7) == 0) sync <= 1;
        if (rdy) begin
            if (dv && !dw) begin n++; if (q !== f(da, pass)) begin bad++; if (bad < 5) $display("SB_ERROR cpu_load: %h is %h, not %h", da, q, f(da, pass)); end end
            dv <= tr[1]; dw <= w; da <= a; wd <= w ? f(a, pass) : 64'd0;
            if (i < 8192) begin tr <= 2; a <= base + 8 * i; w <= !rd; i <= i + 1; end
            else begin tr <= 0; if (!dv && !tr[1]) begin i <= 0; rd <= !rd; if (rd) begin pass <= pass + 1; base <= 32'h00800000 + ($urandom_range(16000) << 16); end end end
        end
    end
    final $display("DT cpu_load: %0d passes, %0d double words read, %0d wrong", pass, n, bad);
endmodule
