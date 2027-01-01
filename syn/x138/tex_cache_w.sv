`default_nettype none
// TEXTURE CACHE of one half of the lanes: 64 tiles of 8 x 8 texels, direct mapped. A look-up of four texels a cycle; several misses on their
// way at once, other requests go on meanwhile; the answers leave in the order the requests came. A tile comes in 8 rows of 8 texels (128 bits a cycle).
// > The data: 8 banks by the texel's column, twice (two ports each: four texels). A row that arrives takes the ports for its cycle.
// > The requests' addresses, texels and the caller's bits, and the tiles' tags are in LUT RAMs (as registers they were 2300 LUTs of choosing).
module tex_cache_w #(
    parameter MA = 21,             // bits of a memory address (32-bit words): 21: 8 MB, 26: 256 MB
    parameter TB = 8,                  // the caller's bits
    parameter NS = 8,                  // requests at once
    parameter NM = 4                   // tiles on their way
) (
    input wire clk, input wire reset,
    input wire [3:0] tw, input wire [3:0] th, input wire [MA-1:0] tbase, input wire inval,
    output wire busy, input wire [1:0] q_n, output wire q_free,      // q_n: requests that are on their way here (a slot is free for one more)
    input wire q_valid, input wire [TB-1:0] q_t, input wire [19:0] q_a [3:0], input wire [3:0] q_en,     // {v, u}, 10 bits each: up to 1024 x 1024; texels that count
    output reg r_valid, output reg [TB-1:0] r_t, output reg [15:0] r_d [3:0],
    output reg m_req, output reg [MA-1:0] m_addr, output wire [5:0] m_nb, input wire m_ack, input wire m_rd_valid, input wire [127:0] m_rdata,
    (* keep *) output reg [31:0] n_look, (* keep *) output reg [31:0] n_fill
);
    localparam SB = $clog2(NS), MB = $clog2(NM);
    assign m_nb = 6'd4;
    wire [9:0] um = (tw >= 4'd10) ? 10'h3FF : (10'd1 << tw) - 1'b1, vm = (th >= 4'd10) ? 10'h3FF : (10'd1 << th) - 1'b1;
    // slots, a ring: from ro on, wo is the next free one
    reg [NS-1:0] sv, sf, sw, sc;       // used, in a look-up, waiting for a tile, complete
    reg [3:0] s_n [0:NS-1];            // texels still needed
    reg [SB-1:0] wo, ro;
    (* ram_style = "distributed" *) reg [TB-1:0] s_t [0:NS-1];
    function automatic [5:0] set_of(input [19:0] a); set_of = {a[15:13], a[5:3]}; endfunction
    function automatic [7:0] tag_of(input [19:0] a); tag_of = {a[19:16], a[9:6]}; endfunction
    // tiles on their way, in order
    reg [NM-1:0] mv; reg [13:0] m_t [0:NM-1]; reg [MB-1:0] mw, mr; reg [2:0] mk;
    reg clearing; reg [5:0] ci;
    wire fdone = m_rd_valid && mk == 3'd7;
    wire [5:0] f_set = m_t[mr][5:0];
    wire clr = clearing && mv == '0;   // (the tiles on their way land first)
    // S: choose
    reg st; reg [SB-1:0] si; wire oc = sc[ro];
    always @(*) begin
        st = 1'b0; si = '0;
        for (int i = NS - 1; i >= 0; i = i - 1) if (sv[i] && !sf[i] && !sw[i] && !sc[i]) begin st = 1'b1; si = SB'(i); end
        if (m_rd_valid || clearing) st = 1'b0;
    end
    // A: tags against the texels
    reg av; reg [SB-1:0] ai;
    wire [19:0] sa [3:0]; reg [19:0] a [3:0];     // the chosen slot's addresses; those in A
    wire [15:0] dq [3:0], rq [3:0];
    reg [3:0] hit, miss; reg al; reg [19:0] ma;
    reg [3:0] inm, bar;                // the texel's tile is on its way; its place belongs to one on its way
    wire [3:0] teq; wire [NM-1:0] ts [3:0], tg [3:0];      // the tag read is the texel's; its tile has the place, the tag of this one of those on their way
    reg al_q; reg [5:0] al_s;      // the place that a tile gives up is marked a cycle later (timing); its words stay until the new ones come
    wire tag_we = al_q || fdone || clr; wire [5:0] tag_a = fdone ? f_set : clr ? ci : al_s;
    always @(posedge clk) begin al_q <= !reset && (al || (al_q && (fdone || clr))); if (al) al_s <= set_of(ma); end
    for (genvar l = 0; l < 4; l = l + 1) begin : lane
        (* ram_style = "distributed" *) reg [19:0] s_a [0:NS-1];
        (* ram_style = "distributed" *) reg [15:0] s_r [0:NS-1];
        (* ram_style = "distributed" *) reg [8:0] tag [0:63];       // {valid, tag}
        reg [8:0] at;
        assign sa[l] = s_a[si]; assign rq[l] = s_r[ro];
        always @(posedge clk) begin
            if (q_valid) s_a[wo] <= {q_a[l][19:10] & vm, q_a[l][9:0] & um};
            if (av && hit[l]) s_r[ai] <= dq[l];
            if (tag_we) tag[tag_a] <= {fdone, m_t[mr][13:6]};
            a[l] <= sa[l]; at <= tag[set_of(sa[l])];
        end
        eq_l #(.N(9)) h (.a(at), .b({1'b1, tag_of(a[l])}), .y(teq[l]));
        for (genvar m = 0; m < NM; m = m + 1) begin : w
            eq_l #(.N(6)) i (.a(m_t[m][5:0]), .b(set_of(a[l])), .y(ts[l][m]));
            eq_l #(.N(8)) j (.a(m_t[m][13:6]), .b(tag_of(a[l])), .y(tg[l][m]));
        end
    end
    reg mq_v; reg [19:0] mq_m; wire [MA-1:0] mq_a = MA'({({7'd0, mq_m[19:13]} << (tw - 4'd3)) | {7'd0, mq_m[9:3]}, 5'd0});       // a tile to ask for: its texel is there first, its address and the sum a cycle later (timing)
    wire [3:0] ask = miss & ~inm; wire [1:0] as /* synthesis syn_keep = 1 */ = {!ask[0] && !ask[1], !ask[0] && (ask[1] || !ask[2])};      // the first lane that asks (none: 3, al is 0 then)
    always @(*) ma = as[1] ? (as[0] ? a[3] : a[2]) : (as[0] ? a[1] : a[0]);
    always @(*) begin
        al = 1'b0;
        for (int l = 0; l < 4; l = l + 1) begin
            hit[l] = s_n[ai][l] && teq[l];
            miss[l] = s_n[ai][l] && !hit[l];
            inm[l] = |(mv & ts[l] & tg[l]); bar[l] = |(mv & ts[l]);
        end
        // (a tile that takes the place of one still on its way waits)
        for (int l = 3; l >= 0; l = l - 1) if (miss[l] && !inm[l]) al = !bar[l];
        if (mv[mw] || (m_req && !m_ack) || mq_v || al_q || !av || clearing || fdone) al = 1'b0;
    end
    genvar g, h;
    generate for (g = 0; g < 2; g = g + 1) begin : cp
        wire [19:0] a0 = sa[2*g], a1 = sa[2*g+1];
        reg [2:0] c0, c1; wire [15:0] q0 [0:7], q1 [0:7];
        always @(posedge clk) begin c0 <= a0[2:0]; c1 <= a1[2:0]; end
        for (h = 0; h < 8; h = h + 1) begin : bk
            smb_ram #(.AB(9)) r (.clk(clk), .wa(m_rd_valid), .a(m_rd_valid ? {f_set, mk} : {set_of(a0), a0[12:10]}), .da(m_rdata[16*h +: 16]), .qa(q0[h]),
                .wb(1'b0), .b({set_of(a1), a1[12:10]}), .db(16'd0), .qb(q1[h]));
        end
        assign dq[2*g] = q0[c0]; assign dq[2*g+1] = q1[c1];
    end endgenerate
    always @(posedge clk) begin
        r_valid <= !reset && oc; r_t <= s_t[ro];
        for (int l = 0; l < 4; l = l + 1) r_d[l] <= rq[l];
        if (q_valid) s_t[wo] <= q_t;
        ai <= si;
        if (reset) begin
            sv <= '0; sf <= '0; sw <= '0; sc <= '0; mv <= '0; mw <= '0; mr <= '0; mk <= '0; m_req <= 1'b0; mq_v <= 1'b0; av <= 1'b0; clearing <= 1'b1; ci <= '0; n_look <= 0; n_fill <= 0;
            wo <= '0; ro <= '0;
        end else begin
            if (q_valid) begin sv[wo] <= 1'b1; s_n[wo] <= q_en; sc[wo] <= q_en == 4'd0; sw[wo] <= 1'b0; sf[wo] <= 1'b0; wo <= wo + 1'b1; end
            if (oc) begin sc[ro] <= 1'b0; sv[ro] <= 1'b0; ro <= ro + 1'b1; end
            av <= st;
            if (st) begin sf[si] <= 1'b1;
`ifdef TINYGPU_STATS
                n_look <= n_look + 1;
`endif
            end
            if (fdone) sw <= '0;
            if (av) begin
                sf[ai] <= 1'b0;
                s_n[ai] <= miss;
                if (miss == 4'd0) sc[ai] <= 1'b1;
                else if (!al && !fdone && mv != '0) sw[ai] <= 1'b1;       // (after a request of its own, or a tile that comes now: look again)
            end
            if (m_req && m_ack) m_req <= 1'b0;
            mq_v <= al; mq_m <= ma; if (mq_v) begin m_req <= 1'b1; m_addr <= tbase + mq_a; end
            if (al) begin
                mv[mw] <= 1'b1; m_t[mw] <= {tag_of(ma), set_of(ma)}; mw <= mw + 1'b1;
`ifdef TINYGPU_STATS
                n_fill <= n_fill + 1;
`endif
            end
            if (m_rd_valid) mk <= mk + 3'd1;
            if (fdone) begin mv[mr] <= 1'b0; mr <= mr + 1'b1; end
            if (inval) begin clearing <= 1'b1; ci <= '0; end
            else if (clr) begin ci <= ci + 6'd1; if (&ci) clearing <= 1'b0; end
        end
    end
`ifdef TINYGPU_STATS
    always @(posedge clk) if (!reset && q_valid && sv[wo]) $display("ERROR tex_cache_w: no slot, t=%0t", $time);
`endif
    assign q_free = !sv[SB'(wo + SB'(q_n))];
    assign busy = clearing || (|sv) || (|mv);
endmodule

// BILINEAR: four texels of 5-6-5 (u0 v0, u1 v0, u0 v1, u1 v1), the place between them in 16ths -> the colour, rounded to the nearest; two cycles.
// The three channels stay packed in one number: a + (b - a) f is one multiplier for all of them, the half that rounds is in the zeros below 16 a.
// (b - a) * f + c, a register at the output: one DSP, its pre-adder takes the difference (inferred, Gowin puts that into ALUs)
module lerp_dsp (input wire clk, input wire signed [25:0] a, input wire signed [25:0] b, input wire [3:0] f, input wire signed [30:0] c, output wire signed [30:0] y);
`ifdef TG_GW5A
    wire [47:0] d; assign y = d[30:0];
    MULTALU27X18 #(.OREG_CLK("CLK0"), .C_SEL(1'b1), .ADD_SUB_0(1'b0), .ADD_SUB_1(1'b0), .CASI_SEL(1'b0), .ACC_SEL(1'b0), .A_SEL(1'b0), .P_SEL(1'b1), .P_ADDSUB(1'b1)) m (
        .DOUT(d), .CASO(), .SOA(), .A({b[25], b}), .B({14'd0, f}), .C({{17{c[30]}}, c}), .D(a), .SIA(27'd0), .CASI(48'd0),
        .ACCSEL(1'b0), .PSEL(1'b0), .ASEL(1'b0), .PADDSUB(1'b0), .CSEL(1'b0), .CASISEL(1'b0), .ADDSUB(2'b00), .CLK({1'b0, clk}), .CE(2'b11), .RESET(2'b00));
`else
    reg signed [30:0] q; always @(posedge clk) q <= (b - a) * $signed({1'b0, f}) + c; assign y = q;
`endif
endmodule

// A TEXTURE COORDINATE (FP32, 17 bits behind the point; 1 is the whole side) -> its place in 16ths of a texel, less half a texel, wrapped at 1024 texels:
// 2^lw * 16 x to the nearest whole number (the even one of two), less 8, the low 14 bits. A side is a power of two, so this is a shift by the exponent and what
// lies above the 14 bits is not even looked at: any x, however far out, is a place in the texture. Two cycles. raw: y = i instead (a place that the program made: 256 texels).
module uv_fix (input wire clk, input wire [25:0] x, input wire [3:0] lw, input wire raw, input wire [11:0] i, output reg [13:0] y);
    // 1.m as a whole number (18 bits) << 13 is 2^lw * 16 x at e + lw = 153; each one less is a place to the right. One more bit below: the half
    wire [31:0] m = {1'b1, x[16:0], 14'd0};
    wire [8:0] r = 9'd153 - {1'b0, x[24:17]} - {5'd0, lw};
    wire none = r[8:5] != 4'd0 || x[24:17] == 8'd0;                       // (too far to the left: whole textures; to the right: less than a half; 0)
    reg [21:0] a; reg [2:0] f; reg st, s, off;
    always @(posedge clk) begin
        f <= raw ? 3'd0 : r[2:0]; s <= x[25] && !raw; off <= !raw;
        case (r[4:3])
            2'd0: begin a <= m[21:0]; st <= 1'b0; end
            2'd1: begin a <= m[29:8]; st <= 1'b0; end                      // (the bits below 14 are 0)
            2'd2: begin a <= {6'd0, m[31:16]}; st <= |m[15:14]; end
            2'd3: begin a <= {14'd0, m[31:24]}; st <= |m[23:14]; end
        endcase
        if (none) begin a <= '0; st <= 1'b0; end
        if (raw) begin a <= {9'd0, i, 1'b0}; st <= 1'b0; end
    end
    wire [14:0] z = 15'(a >> f); wire [6:0] low = a[6:0] & 7'(~(8'hFF << f));
    wire up = z[0] && (z[1] || st || (|low));
    always @(posedge clk) y <= (z[14:1] ^ {14{s}}) + {{11{off}}, 3'd0} + 14'(up ^ s);
endmodule

module bilerp (
    input wire clk, input wire [15:0] t [3:0], input wire [3:0] fu, input wire [3:0] fv, output wire [15:0] y
);
    function automatic signed [25:0] wide(input [15:0] c); wide = {1'b0, c[15:11], 4'd0, c[10:5], 5'd0, c[4:0]}; endfunction       // b: 0, g: 10, r: 20
    localparam signed [30:0] HALF = 31'sd8 | 31'sd8 <<< 10 | 31'sd8 <<< 20;
    wire signed [30:0] h [1:0]; reg [3:0] f;
    for (genvar i = 0; i < 2; i = i + 1) begin : row
        wire signed [25:0] a = wide(t[2*i]), b = wide(t[2*i+1]);
        wire signed [30:0] c = {1'b0, a, 4'd0} | HALF;
        lerp_dsp u (.clk(clk), .a(a), .b(b), .f(fu), .c(c), .y(h[i]));
    end
    always @(posedge clk) f <= fv;
    wire signed [24:0] rb0 = {2'b0, h[0][28:20], 5'd0, h[0][8:0]}, rb1 = {2'b0, h[1][28:20], 5'd0, h[1][8:0]};     // b: 0, r: 14
    wire signed [10:0] g0 = {1'b0, h[0][19:10]}, g1 = {1'b0, h[1][19:10]};
    wire signed [30:0] rb; reg signed [15:0] gg;
    lerp_dsp u_rb (.clk(clk), .a(26'(rb0)), .b(26'(rb1)), .f(f), .c(31'($signed({1'b0, rb0, 4'd0}))), .y(rb));
    always @(posedge clk) begin
        gg <= (g1 - g0) * $signed({1'b0, f}) + $signed({1'b0, g0, 4'd0});
    end
    assign y = {rb[26:22], gg[13:8], rb[12:8]};
endmodule
`default_nettype wire
