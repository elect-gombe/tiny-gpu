`default_nettype none
`timescale 1ns/1ns
// dcache_dp: random loads and stores of 16 lanes, through the bases and by whole-memory addresses, against a plain memory
module tb_dc;
    localparam CH = 16, AW = 23, N = 1 << 21;
    reg clk = 0, reset = 1; always #5 clk = ~clk;
    reg [31:0] sd [0:N-1], rf [0:N-1];
    reg [20:0] b0, b1, b2, b3;
    reg [CH-1:0] rv = '0, wv = '0, ww = '0; reg [AW-1:0] a [CH-1:0]; wire [CH-1:0] rr, wr; wire [15:0] rd [CH-1:0], rh [CH-1:0]; reg [15:0] wd [CH-1:0], wh [CH-1:0];
    wire mq, mw; reg ma = 0, wn = 0, rdv = 0, md = 0; wire [20:0] mad; wire [5:0] nb; wire [31:0] mwd; reg [31:0] mrd; reg flush = 0; wire busy;
    dcache_dp #(.CH(CH), .IX(4), .AW(AW)) d (.clk(clk), .reset(reset), .inv(1'b0), .flush(flush), .busy(busy), .lbusy(), .base(b0), .base1(b1), .base2(b2), .base3(b3), .rv(rv), .ra(a), .rr(rr), .rd(rd), .rd_hi(rh),
        .wv(wv), .wa(a), .wd(wd), .ww(ww), .wd_hi(wh), .wr(wr), .m_req(mq), .m_we(mw), .m_addr(mad), .m_nb(nb), .m_ack(ma), .m_wr_next(wn), .m_wdata(mwd), .m_rd_valid(rdv), .m_rdata(mrd), .m_done(md));
    function automatic [21:0] f(input [AW-1:0] x);       // the half word meant
        reg [20:0] b; begin
        case (x[17:15]) 3'd0: b = b0; 3'd1: b = b1; 3'd2, 3'd3: b = b1; 3'd4, 3'd5: b = b2; default: b = b3; endcase
        f = x[22] ? x[21:0] : {b + 21'(x[17:16] == 0 ? {2'b0, x[14:1]} : {1'b0, x[15:1]}), x[0]}; end
    endfunction
    // the memory: a burst of nb * 8 words
    int st = 0, k; reg [20:0] ba; reg we;
    always @(posedge clk) begin
        ma <= 0; wn <= 0; rdv <= 0; md <= 0;
        case (st)
            0: if (mq && !ma) begin ma <= 1; ba <= mad; we <= mw; k <= 0; st <= mw ? 2 : 1; end
            1: begin if ($urandom_range(3) != 0) begin rdv <= 1; mrd <= sd[ba + 21'(k)]; k <= k + 1; if (k == nb * 8 - 1) st <= 4; end end
            2: st <= 3;
            3: begin wn <= 1; st <= 5; end
            5: st <= 6;
            6: begin sd[ba + 21'(k)] <= mwd; k <= k + 1; if (k == nb * 8 - 1) st <= 4; else begin wn <= 1; st <= 5; end end
            4: begin md <= 1; st <= 0; end
        endcase
    end
    int n = 0, bad = 0, fl = 0; reg [CH-1:0] left;
    wire [CH-1:0] ans = rr | wr;
    always @(posedge clk) if (!reset) begin
        for (int l = 0; l < CH; l++) if (ans[l]) begin
            automatic reg [21:0] h = f(a[l]);
            if (rr[l]) begin
                if (rd[l] !== (h[0] ? rf[h[21:1]][31:16] : rf[h[21:1]][15:0]) || (!h[0] && rh[l] !== rf[h[21:1]][31:16])) begin bad++; if (bad < 6) $display("lane %0d %h: %h%h, %h", l, a[l], rh[l], rd[l], rf[h[21:1]]); end
            end else begin if (ww[l]) rf[h[21:1]] = {wh[l], wd[l]}; else if (h[0]) rf[h[21:1]][31:16] = wd[l]; else rf[h[21:1]][15:0] = wd[l]; end
        end
        rv <= rv & ~ans; wv <= wv & ~ans; fl <= 0;
        if (((rv | wv) & ~ans) == 0) begin
            n++;
            if (n == 8000) flush <= 1;
            else if (n > 8000) begin flush <= 0; n <= 8001; if (!busy && !flush && fl == 0 && n > 8000) begin
                for (int i = 0; i < N; i++) if (sd[i] !== rf[i]) bad++;
                $display("DC %s bad %0d", bad == 0 ? "PASS" : "FAIL", bad); $finish; end end
            else if ($urandom_range(2) != 0) begin
                automatic reg s = $urandom_range(2) == 0; automatic reg w = 1'($urandom);
                for (int l = 0; l < CH; l++) begin
                    // few places, by both ways: region r's word x, or the same half word by its whole address; region 3 is not mixed in (its lines are not read)
                    automatic reg [17:0] x = {2'($urandom_range(2)), 1'($urandom), 6'd0, 1'($urandom), 1'b0, 7'($urandom)};
                    if (s) x[5:2] = 4'(l); if (w) x[0] = 0;
                    a[l] <= ($urandom_range(1) == 1) ? {1'b1, f({5'd0, x})} : {1'b0, 4'($urandom), x};
                    wd[l] <= 16'($urandom); wh[l] <= 16'($urandom);
                end
                ww <= {CH{w}}; if (s) wv <= CH'($urandom); else rv <= CH'($urandom);
            end
        end
    end
    initial begin
        b0 = 21'h1F0000; b1 = 21'h012340; b2 = 21'h0ABCC0; b3 = 21'h150000;
        for (int i = 0; i < N; i++) begin sd[i] = $urandom; rf[i] = sd[i]; end
        repeat (5) @(posedge clk); reset <= 0;
        repeat (3000000) @(posedge clk); $display("DC TIMEOUT %b %b n %0d", rv, wv, n); $finish;
    end
endmodule
