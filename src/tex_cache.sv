`default_nettype none
`timescale 1ns/1ns

// TEXTURE CACHE: texels live in SDRAM, the cache holds 4096 of them in BSRAM.
// > Texture up to 256 x 256 RGB565, stored in SDRAM as 4 x 4 texel tiles (8 words, one burst;
//   word k = row k / 2, texels (k & 1) * 2 + {0 lo, 1 hi}), tiles in rows of 2^(tw - 2).
// > 256 lines of one tile each, mapped by position: line = {tile_v[3:0], tile_u[3:0]}, so any
//   64 x 64 texel window fits without conflicts; tag = {tile_v[5:4], tile_u[5:4]}.
// > A TEX request carries the 4 lanes' texel coordinates (integer parts, wrapped here by the
//   texture size). Look-up: cycle A reads the data of lanes 0, 1 and all four tags (two tag
//   copies, two ports each); cycle B checks the tags and reads lanes 2, 3; cycle C answers.
//   A new look-up can start every 2 cycles.
// > A miss loads the tile of the first missing lane (one SDRAM burst), then the request looks
//   up again; requests wait in NS slots (the core keeps NS credits).
// > inval clears every line (256 cycles); the host starts it by writing the texture registers.
module tex_cache #(
    parameter WB = 2,
    parameter T = 4,
    parameter D = 16,
    parameter NS = 3                   // request slots (the core's TEX credits)
) (
    input wire clk,
    input wire reset,
    input wire [3:0] tw,               // log2 texture width (2..8)
    input wire [3:0] th,               // log2 texture height (2..8)
    input wire [20:0] tbase,           // SDRAM word address of tile (0, 0)
    input wire inval,
    output wire busy,

    input wire q_valid,
    input wire [WB-1:0] q_w,
    input wire [4:0] q_rd,
    input wire [15:0] q_a [T-1:0],     // {v[7:0], u[7:0]}
    output wire q_pop,

    output reg r_valid,
    output reg [WB-1:0] r_w,
    output reg [4:0] r_rd,
    output wire [D-1:0] r_d [T-1:0],

    // SDRAM (read bursts of 8 words)
    output reg m_req,
    output wire [20:0] m_addr,
    input wire m_ack,
    input wire m_rd_valid,
    input wire [31:0] m_rdata,
    input wire m_done,

    (* keep *) output reg [31:0] n_look,   // statistics: look-ups, fills
    (* keep *) output reg [31:0] n_fill
);
    // ------------------------------------------------------------------
    // request slots
    // ------------------------------------------------------------------
    localparam SB = (NS > 2) ? 2 : 1;
    reg s_valid [0:NS-1];
    reg s_busy [0:NS-1];               // in a look-up
    reg [WB-1:0] s_w [0:NS-1];
    reg [4:0] s_rd [0:NS-1];
    reg [15:0] s_a [0:NS-1][T-1:0];
    reg [T-1:0] s_done [0:NS-1];       // lanes already looked up (kept from an earlier try)
    reg [D-1:0] s_res [0:NS-1][T-1:0];

    wire [7:0] umask = (tw >= 4'd8) ? 8'hFF : (8'd1 << tw) - 1'b1;
    wire [7:0] vmask = (th >= 4'd8) ? 8'hFF : (8'd1 << th) - 1'b1;

    // ------------------------------------------------------------------
    // memories
    // ------------------------------------------------------------------
    (* no_rw_check *) reg [D-1:0] dmem [0:4095];
    (* no_rw_check *) reg [4:0] tag0 [0:255];      // lanes 0 (port A), 1 (port B)
    (* no_rw_check *) reg [4:0] tag1 [0:255];      // lanes 2 (port A), 3 (port B)
    reg [11:0] da_a, da_b;
    reg [D-1:0] dq_a, dq_b;
    reg [D-1:0] dw_a, dw_b;
    reg dwe;
    reg [7:0] ta [0:3];
    reg [4:0] tq [0:3];
    reg [4:0] tw_d;
    reg [7:0] tw_a;
    reg twe;
    always @(posedge clk) begin
        if (dwe) dmem[da_a] <= dw_a;
        dq_a <= dmem[da_a];
    end
    always @(posedge clk) begin
        if (dwe) dmem[da_b] <= dw_b;
        dq_b <= dmem[da_b];
    end
    wire [7:0] t0a = twe ? tw_a : ta[0];
    wire [7:0] t1a = twe ? tw_a : ta[2];
    always @(posedge clk) begin
        if (twe) tag0[t0a] <= tw_d;
        tq[0] <= tag0[t0a];
    end
    always @(posedge clk) tq[1] <= tag0[ta[1]];
    always @(posedge clk) begin
        if (twe) tag1[t1a] <= tw_d;
        tq[2] <= tag1[t1a];
    end
    always @(posedge clk) tq[3] <= tag1[ta[3]];

    // ------------------------------------------------------------------
    // look-up pipeline
    // ------------------------------------------------------------------
    // cycle S: start (addresses of lanes 0, 1 and of all 4 tags); cycle A: tags and lanes
    // 0, 1 out, tag check, addresses of lanes 2, 3; cycle B: lanes 2, 3 out, answer
    reg a_valid, b_valid;
    reg [SB-1:0] a_s, b_s;             // slot
    reg [1:0] b_take;                  // lanes 2, 3: take the data in B
    reg filling, clearing;
    reg [7:0] clr_i;
    reg [7:0] f_line;
    reg [3:0] f_tag;
    reg [11:0] f_tile;                 // tile number in the texture
    reg [2:0] f_k;

    function automatic [7:0] line_of(input [15:0] a);  // {tv[3:0], tu[3:0]}
        line_of = {a[13:10], a[5:2]};
    endfunction
    function automatic [3:0] tag_of(input [15:0] a);   // {tv[5:4], tu[5:4]}
        tag_of = {a[15:14], a[7:6]};
    endfunction
    function automatic [11:0] daddr(input [15:0] a);   // {line, row, col}
        daddr = {line_of(a), a[9:8], a[1:0]};
    endfunction

    // wrapped coordinates of both slots
    wire [15:0] w_a [0:NS-1][T-1:0];
    genvar gs, gl;
    for (gs = 0; gs < NS; gs = gs + 1) begin : wsl
        for (gl = 0; gl < T; gl = gl + 1) begin : wln
            assign w_a[gs][gl] = {s_a[gs][gl][15:8] & vmask, s_a[gs][gl][7:0] & umask};
        end
    end

    // tag check in A
    reg [T-1:0] a_hit;
    always @(*) for (int l = 0; l < T; l = l + 1) a_hit[l] = tq[l][4] && (tq[l][3:0] == tag_of(w_a[a_s][l]));
    // a lane is done once it hit in some try, so a fill always lets the request move on
    // (lanes in tiles that evict each other cannot loop)
    wire [T-1:0] a_need = ~s_done[a_s];
    wire a_miss = a_valid && |(a_need & ~a_hit);
    reg [1:0] a_ml;                    // first missing lane
    always @(*) begin
        a_ml = 2'd3;
        for (int l = T - 1; l >= 0; l = l - 1) if (a_need[l] && !a_hit[l]) a_ml = l[1:0];
    end
    wire [15:0] m_a = w_a[a_s][a_ml];

    // start a look-up: a slot waiting, the data ports free (not in A), no fill or clear
    // a new request goes to a free slot; a slot is given back as its answer leaves
    reg [SB-1:0] wr_s;
    always @(*) begin
        wr_s = 0;
        for (int k = NS - 1; k >= 0; k = k - 1) if (!s_valid[k]) wr_s = k[SB-1:0];
    end
    reg pick_any;
    reg [SB-1:0] start_s;
    always @(*) begin
        pick_any = 1'b0; start_s = 0;
        for (int k = NS - 1; k >= 0; k = k - 1)
            if (s_valid[k] && !s_busy[k]) begin pick_any = 1'b1; start_s = k[SB-1:0]; end
    end
    // a request arriving now can start at once (its slot is written in the same cycle)
    wire can_start = !a_valid && !filling && !clearing;
    wire start = can_start && (pick_any || q_valid);
    wire start_new = can_start && !pick_any && q_valid;
    wire [15:0] w_q [T-1:0];
    for (gl = 0; gl < T; gl = gl + 1) begin : wq
        assign w_q[gl] = {q_a[gl][15:8] & vmask, q_a[gl][7:0] & umask};
    end
    wire [15:0] st_a [T-1:0];
    for (gl = 0; gl < T; gl = gl + 1) begin : sta
        assign st_a[gl] = start_new ? w_q[gl] : w_a[start_s][gl];
    end
    wire [SB-1:0] st_s = start_new ? wr_s : start_s;

    // data and tag port addresses
    always @(*) begin
        dwe = filling && m_rd_valid;
        da_a = filling ? {f_line, f_k[2:1], f_k[0], 1'b0} : (a_valid ? daddr(w_a[a_s][2]) : daddr(st_a[0]));
        da_b = filling ? {f_line, f_k[2:1], f_k[0], 1'b1} : (a_valid ? daddr(w_a[a_s][3]) : daddr(st_a[1]));
        dw_a = m_rdata[15:0];
        dw_b = m_rdata[31:16];
        for (int l = 0; l < T; l = l + 1) ta[l] = line_of(st_a[l]);
        twe = clearing || (filling && m_done);
        tw_a = clearing ? clr_i : f_line;
        tw_d = clearing ? 5'd0 : {1'b1, f_tag};
    end

    assign r_d[0] = s_res[b_s][0];
    assign r_d[1] = s_res[b_s][1];
    assign r_d[2] = b_take[0] ? dq_a : s_res[b_s][2];
    assign r_d[3] = b_take[1] ? dq_b : s_res[b_s][3];
    always @(*) begin
        r_valid = b_valid;
        r_w = s_w[b_s];
        r_rd = s_rd[b_s];
    end

    // SDRAM address of the tile being filled: tbase + tile * 8
    assign m_addr = tbase + {6'd0, f_tile, 3'b000};

    assign q_pop = b_valid;

    always @(posedge clk) begin
        if (reset) begin
            for (int k = 0; k < NS; k = k + 1) begin s_valid[k] <= 1'b0; s_busy[k] <= 1'b0; end
            a_valid <= 1'b0; b_valid <= 1'b0;
            filling <= 1'b0;
            clearing <= 1'b1; clr_i <= 8'd0;
            m_req <= 1'b0;
            n_look <= 0; n_fill <= 0;
        end else begin
            if (q_valid) begin
                s_valid[wr_s] <= 1'b1;
                s_busy[wr_s] <= 1'b0;
                s_done[wr_s] <= {T{1'b0}};
                s_w[wr_s] <= q_w;
                s_rd[wr_s] <= q_rd;
                for (int l = 0; l < T; l = l + 1) s_a[wr_s][l] <= q_a[l];
            end
            a_valid <= start;
            if (start) begin
                a_s <= st_s;
                s_busy[st_s] <= 1'b1;
                n_look <= n_look + 1;
            end
            b_valid <= a_valid && !a_miss;
            b_s <= a_s;
            b_take <= a_need[3:2] & a_hit[3:2];
            if (a_valid) begin
                for (int l = 0; l < 2; l = l + 1)
                    if (a_need[l] && a_hit[l]) begin
                        s_res[a_s][l] <= (l == 0) ? dq_a : dq_b;
                        s_done[a_s][l] <= 1'b1;
                    end
                for (int l = 2; l < 4; l = l + 1)
                    if (a_need[l] && a_hit[l]) s_done[a_s][l] <= 1'b1;
            end
            // lanes 2, 3 data (B); kept for a later try when the request missed
            if (b_take[0]) s_res[b_s][2] <= dq_a;
            if (b_take[1]) s_res[b_s][3] <= dq_b;
            if (a_miss) begin
                // load the tile of the first missing lane, then look up again
                s_busy[a_s] <= 1'b0;
                filling <= 1'b1;
                m_req <= 1'b1;
                f_k <= 3'd0;
                f_line <= line_of(m_a);
                f_tag <= tag_of(m_a);
                f_tile <= ({6'd0, m_a[15:10]} << (tw - 4'd2)) | {6'd0, m_a[7:2]};
                n_fill <= n_fill + 1;
            end
            if (b_valid) s_valid[b_s] <= 1'b0;
            if (m_ack) m_req <= 1'b0;
            if (filling && m_rd_valid) f_k <= f_k + 3'd1;
            if (filling && m_done) filling <= 1'b0;
            if (inval) begin clearing <= 1'b1; clr_i <= 8'd0; end
            else if (clearing) begin
                clr_i <= clr_i + 8'd1;
                if (clr_i == 8'd255) clearing <= 1'b0;
            end
        end
    end
    reg any_s;
    always @(*) begin any_s = 1'b0; for (int k = 0; k < NS; k = k + 1) any_s = any_s | s_valid[k]; end
    assign busy = clearing || filling || any_s;
endmodule
