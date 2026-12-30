// tex_cache_w.sv: the cache against its memory, random requests (answers in order, every texel that counts), and bilerp against the sum with whole weights
`timescale 1ns/1ps
module tb;
    reg clk = 0; always #5 clk = !clk;
    reg reset = 1; integer n = 0, bad = 0, na = 0, nb = 0;
    reg [3:0] tw = 8, th = 8; reg inval = 0; wire busy, q_free; reg q_valid = 0; reg [15:0] q_t = 0; reg [19:0] q_a [3:0]; reg [3:0] q_en = 0;
    wire r_valid; wire [15:0] r_t; wire [15:0] r_d [3:0]; wire m_req; wire [20:0] m_addr; wire [5:0] m_nb; reg m_ack = 0, m_rd_valid = 0; reg [127:0] m_rdata = 0; wire [31:0] nl, nf;
    tex_cache_w #(.TB(16)) c (.clk(clk), .reset(reset), .tw(tw), .th(th), .tbase(21'h4000), .inval(inval), .busy(busy), .q_free(q_free), .q_valid(q_valid && q_free), .q_t(q_t), .q_a(q_a), .q_en(q_en),
        .r_valid(r_valid), .r_t(r_t), .r_d(r_d), .m_req(m_req), .m_addr(m_addr), .m_nb(m_nb), .m_ack(m_ack), .m_rd_valid(m_rd_valid), .m_rdata(m_rdata), .n_look(nl), .n_fill(nf));
    reg [7:0] epoch = 0;                                            // (another picture after each inval)
    function automatic [15:0] mem(input [20:0] w32, input h); reg [31:0] x; x = ({10'd0, w32, h} ^ {24'd0, epoch} * 32'd77777) * 32'h9E3779B1; mem = x[31:16]; endfunction
    // the place of a texel: tiles of 8 x 8, 32 words of 32 bits each
    function automatic [15:0] texel(input [19:0] a); reg [9:0] u, v; reg [20:0] w;
        u = a[9:0] & ((1 << tw) - 1); v = a[19:10] & ((1 << th) - 1); w = 21'h4000 + (((v >> 3) * ((1 << tw) >> 3) + (u >> 3)) << 5) + (v[2:0] << 2) + (u[2:0] >> 1); texel = mem(w, u[0]); endfunction
    reg [19:0] wa [0:63][3:0]; reg [3:0] we [0:63]; reg [15:0] wt [0:63]; integer iw = 0, ir = 0;
    reg [20:0] fq [0:15]; integer fw = 0, fr = 0, fk = 0, wait_ = 0, phase = 0;
    // bilerp
    reg [15:0] bt [3:0]; reg [3:0] fu = 0, fv = 0; wire [15:0] by; reg [15:0] e0 = 0, e1 = 0; bilerp b (.clk(clk), .t(bt), .fu(fu), .fv(fv), .y(by));
    function automatic [5:0] ch(input integer s, input integer m); ch = 6'((((bt[0] >> s) & m) * (16 - fu) * (16 - fv) + ((bt[1] >> s) & m) * fu * (16 - fv) + ((bt[2] >> s) & m) * (16 - fu) * fv + ((bt[3] >> s) & m) * fu * fv + 128) >> 8); endfunction
    initial for (int i = 0; i < 4; i++) begin q_a[i] = 0; bt[i] = 0; end
    always @(posedge clk) begin
        n <= n + 1;
        if (r_valid) begin
            na++; if (r_t !== wt[ir % 64]) bad++;
            for (int l = 0; l < 4; l++) if (we[ir % 64][l] && r_d[l] !== texel(wa[ir % 64][l])) bad++;
            ir++;
        end
        if (q_valid && q_free) begin wt[iw % 64] = q_t; we[iw % 64] = q_en; for (int l = 0; l < 4; l++) wa[iw % 64][l] = q_a[l]; iw++; end
        if (m_req && m_ack) begin fq[fw % 16] = m_addr; fw++; end
        if (n > 8) begin nb++; if (by !== e1) bad++; end
        e1 = e0; e0 = {5'(ch(11, 31)), 6'(ch(5, 63)), 5'(ch(0, 31))};
        #1; reset = n < 5; m_ack = $urandom % 3 == 0;
        m_rd_valid = 0; inval = 0;
        if (fr != fw) begin if (wait_ < 20) wait_++; else if ($urandom % 4 != 0) begin
            m_rd_valid = 1; for (int i = 0; i < 8; i++) m_rdata[16 * i +: 16] = mem(fq[fr % 16] + 4 * fk + i / 2, i[0]);
            fk++; if (fk == 8) begin fk = 0; fr++; wait_ = 10; end end
        end else wait_ = 0;
        if (n % 5000 == 4000) phase = 1;
        if (phase == 1 && !busy && !q_valid && iw == ir) begin phase = 2; inval = 1; epoch = epoch + 1; tw = 4'(5 + $urandom % 6); th = 4'(5 + $urandom % 6); end
        else if (phase == 2) phase = 0;
        if (!q_valid || q_free) begin
            q_valid = phase == 0 && n > 10 && !inval && $urandom % 4 != 0; q_t = $urandom; q_en = ($urandom % 4 != 0) ? 4'hF : $urandom;
            // half of them near one another, half anywhere in a part of the picture
            q_a[0] = (n / 512 % 2 == 1) ? $urandom : {10'(n / 64 + $urandom % 6), 10'(n / 32 + $urandom % 12)};
            for (int l = 1; l < 4; l++) q_a[l] = ($urandom % 5 == 0) ? $urandom : q_a[0] + {10'(l / 2), 10'(l % 2)};
        end
        for (int l = 0; l < 4; l++) bt[l] = ($urandom % 4 == 0) ? {16{1'($urandom)}} : $urandom; fu = $urandom; fv = $urandom;
        if (n == 60000) begin $display("TEX answers=%0d fills=%0d blends=%0d wrong=%0d left=%0d", na, nf, nb, bad, iw - ir); $finish; end
    end
endmodule
