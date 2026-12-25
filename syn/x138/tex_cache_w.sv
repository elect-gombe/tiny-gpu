`default_nettype none
// TEXTURE CACHE of one quad's lanes: 64 tiles of 8 x 8 texels, direct mapped. A look-up of four lanes a cycle; several misses on their way
// at once, other requests go on meanwhile. A tile comes in 8 rows of 8 texels (128 bits a cycle).
// > The data: 8 banks by the texel's column, twice (two ports each: four lanes). A row that arrives takes the ports for its cycle.
module tex_cache_w #(
    parameter WB = 3,
    parameter RB = 5,
    parameter NS = 8,                  // requests at once (the core's TEX credits)
    parameter NM = 4                   // tiles on their way
) (
    input wire clk, input wire reset,
    input wire [3:0] tw, input wire [3:0] th, input wire [20:0] tbase, input wire inval,
    output wire busy, output wire q_free,
    input wire q_valid, input wire [WB-1:0] q_w, input wire [RB-1:0] q_rd, input wire [15:0] q_a [3:0], input wire [3:0] q_en,     // {v, u}; lanes that count
    output reg r_valid, output reg [WB-1:0] r_w, output reg [RB-1:0] r_rd, output reg [15:0] r_d [3:0],
    output reg m_req, output reg [20:0] m_addr, output wire [5:0] m_nb, input wire m_ack, input wire m_rd_valid, input wire [127:0] m_rdata,
    (* keep *) output reg [31:0] n_look, (* keep *) output reg [31:0] n_fill
);
    localparam SB = $clog2(NS), MB = $clog2(NM);
    assign m_nb = 6'd4;
    wire [7:0] um = (tw >= 4'd8) ? 8'hFF : (8'd1 << tw) - 1'b1, vm = (th >= 4'd8) ? 8'hFF : (8'd1 << th) - 1'b1;
    // slots
    reg [NS-1:0] sv, sf, sw, sc;       // used, in a look-up, waiting for a tile, complete
    reg [WB-1:0] s_w [0:NS-1]; reg [RB-1:0] s_rd [0:NS-1]; reg [15:0] s_a [0:NS-1][3:0]; reg [3:0] s_n [0:NS-1]; reg [15:0] s_r [0:NS-1][3:0];   // s_n: lanes still needed
    function automatic [5:0] set_of(input [15:0] a); set_of = {a[13:11], a[5:3]}; endfunction
    function automatic [3:0] tag_of(input [15:0] a); tag_of = {a[15:14], a[7:6]}; endfunction
    reg [4:0] tag [0:63];              // {valid, tag}
    // tiles on their way, in order
    reg [NM-1:0] mv; reg [9:0] m_t [0:NM-1]; reg [MB-1:0] mw, mr; reg [2:0] mk;
    reg clearing; reg [5:0] ci;
    // S: choose
    reg st; reg [SB-1:0] si; reg free_any; reg [SB-1:0] fi; reg oc; reg [SB-1:0] oi;
    always @(*) begin
        st = 1'b0; si = '0; free_any = 1'b0; fi = '0; oc = 1'b0; oi = '0;
        for (int i = NS - 1; i >= 0; i = i - 1) begin
            if (sv[i] && !sf[i] && !sw[i] && !sc[i]) begin st = 1'b1; si = SB'(i); end
            if (!sv[i]) begin free_any = 1'b1; fi = SB'(i); end
            if (sc[i]) begin oc = 1'b1; oi = SB'(i); end
        end
        if (m_rd_valid || clearing) st = 1'b0;
    end
    // A: tags against the lanes
    reg av; reg [SB-1:0] ai; reg [4:0] at [3:0];
    wire [15:0] dq [3:0];
    reg [3:0] hit, miss; reg al; reg [15:0] ma; reg more;
    reg [3:0] inm;                     // the lane's tile is on its way
    wire [3:0] teq; wire [NM-1:0] tm [3:0];       // the tag read is the lane's; the lane's tile is this one of those on their way
    for (genvar l = 0; l < 4; l = l + 1) begin : cmp
        wire [15:0] a = s_a[ai][l]; wire [9:0] ts = {tag_of(a), set_of(a)};
        eq_l #(.N(5)) h (.a(at[l]), .b({1'b1, tag_of(a)}), .y(teq[l]));
        for (genvar m = 0; m < NM; m = m + 1) begin : w eq_l #(.N(10)) i (.a(m_t[m]), .b(ts), .y(tm[l][m])); end
    end
    always @(*) begin
        al = 1'b0; ma = '0; more = 1'b0;
        for (int l = 0; l < 4; l = l + 1) begin
            hit[l] = s_n[ai][l] && teq[l];
            miss[l] = s_n[ai][l] && !hit[l];
            inm[l] = |(mv & tm[l]);
        end
        for (int l = 3; l >= 0; l = l - 1) if (miss[l] && !inm[l]) begin al = 1'b1; ma = s_a[ai][l]; end
        // (a tile that takes the place of one still on its way waits)
        for (int m = 0; m < NM; m = m + 1) if (mv[m] && m_t[m][5:0] == set_of(ma)) al = 1'b0;
        if (mv[mw] || (m_req && !m_ack) || !av || clearing) al = 1'b0;
        for (int l = 0; l < 4; l = l + 1) if (al && miss[l] && !inm[l] && {tag_of(s_a[ai][l]), set_of(s_a[ai][l])} != {tag_of(ma), set_of(ma)}) more = 1'b1;
    end
    wire fdone = m_rd_valid && mk == 3'd7;
    wire [5:0] f_set = m_t[mr][5:0];
    genvar g, h;
    generate for (g = 0; g < 2; g = g + 1) begin : cp
        wire [15:0] a0 = s_a[si][2*g], a1 = s_a[si][2*g+1];
        reg [2:0] c0, c1; wire [15:0] q0 [0:7], q1 [0:7];
        always @(posedge clk) begin c0 <= a0[2:0]; c1 <= a1[2:0]; end
        for (h = 0; h < 8; h = h + 1) begin : bk
            smb_ram #(.AB(9)) r (.clk(clk), .wa(m_rd_valid), .a(m_rd_valid ? {f_set, mk} : {set_of(a0), a0[10:8]}), .da(m_rdata[16*h +: 16]), .qa(q0[h]),
                .wb(1'b0), .b({set_of(a1), a1[10:8]}), .db(16'd0), .qb(q1[h]));
        end
        assign dq[2*g] = q0[c0]; assign dq[2*g+1] = q1[c1];
    end endgenerate
    always @(posedge clk) begin
        r_valid <= !reset && oc;
        r_w <= s_w[oi]; r_rd <= s_rd[oi];
        for (int l = 0; l < 4; l = l + 1) r_d[l] <= s_r[oi][l];
        for (int l = 0; l < 4; l = l + 1) at[l] <= tag[set_of(s_a[si][l])];
        if (reset) begin
            sv <= '0; sf <= '0; sw <= '0; sc <= '0; mv <= '0; mw <= '0; mr <= '0; mk <= '0; m_req <= 1'b0; av <= 1'b0; clearing <= 1'b1; ci <= '0; n_look <= 0; n_fill <= 0;
        end else begin
            if (q_valid) begin
                sv[fi] <= 1'b1; s_w[fi] <= q_w; s_rd[fi] <= q_rd; s_n[fi] <= q_en; sc[fi] <= q_en == 4'd0; sw[fi] <= 1'b0; sf[fi] <= 1'b0;
                for (int l = 0; l < 4; l = l + 1) s_a[fi][l] <= {q_a[l][15:8] & vm, q_a[l][7:0] & um};
            end
            if (oc) begin sc[oi] <= 1'b0; sv[oi] <= 1'b0; end
            av <= st; ai <= si;
            if (st) begin sf[si] <= 1'b1;
`ifdef TINYGPU_STATS
                n_look <= n_look + 1;
`endif
            end
            if (fdone) sw <= '0;
            if (av) begin
                sf[ai] <= 1'b0;
                s_n[ai] <= miss;
                for (int l = 0; l < 4; l = l + 1) if (hit[l]) s_r[ai][l] <= dq[l];
                if (miss == 4'd0) sc[ai] <= 1'b1;
                else if (!more && !fdone && (al || mv != '0)) sw[ai] <= 1'b1;       // (a tile that comes now: look again)
            end
            if (m_req && m_ack) m_req <= 1'b0;
            if (al) begin
                mv[mw] <= 1'b1; m_t[mw] <= {tag_of(ma), set_of(ma)}; mw <= mw + 1'b1;
                m_req <= 1'b1; m_addr <= tbase + ({8'd0, ({5'd0, ma[15:11]} << (tw - 4'd3)) | {5'd0, ma[7:3]}, 5'd0});
                tag[set_of(ma)][4] <= 1'b0;
`ifdef TINYGPU_STATS
                n_fill <= n_fill + 1;
`endif
            end
            if (m_rd_valid) mk <= mk + 3'd1;
            if (fdone) begin mv[mr] <= 1'b0; mr <= mr + 1'b1; tag[f_set] <= {1'b1, m_t[mr][9:6]}; end
            if (inval) begin clearing <= 1'b1; ci <= '0; end
            else if (clearing) begin tag[ci][4] <= 1'b0; ci <= ci + 6'd1; if (&ci) clearing <= 1'b0; end
        end
    end
`ifdef TINYGPU_STATS
    always @(posedge clk) if (!reset && q_valid && !free_any) $display("ERROR tex_cache_w: no slot, t=%0t", $time);
`endif
    assign q_free = free_any;
    assign busy = clearing || (|sv) || (|mv);
endmodule
