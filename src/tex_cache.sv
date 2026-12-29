`default_nettype none
`timescale 1ns/1ns

// TEXTURE CACHE: texels live in SDRAM, the cache holds 4096 of them in BSRAM.
// > Texture up to 256 x 256 RGB565, stored in SDRAM as square tiles of 2^TS texels a side
//   (TS = 2: 4 x 4, 8 words, one burst; TS = 3: 8 x 8, 32 words, 4 bursts in one SDRAM row),
//   tiles in rows of 2^(tw - TS); in a tile, word k holds row k / 2^(TS-1), texels
//   (k mod 2^(TS-1)) * 2 (low half) and + 1 (high half).
// > A line holds one tile; WAYS (1 or 2) lines per set, sets picked by tile position (low bits of
//   tile u, then of tile v), so with 1 way any 64 x 64 texel window fits without conflicts.
//   A miss fills the way named by the set's round-robin bit.
// > A TEX request carries the 4 lanes' texel coordinates (integer parts, wrapped here by the
//   texture size). WAYS = 1: cycle S reads the data of lanes 0, 1 and all four tag words (two
//   tag copies, two ports each); cycle A checks the tags and reads lanes 2, 3; cycle B answers.
//   WAYS = 2: the data address needs the hitting way, so cycle S reads the tags only, A checks
//   them and reads lanes 0, 1, B reads lanes 2, 3, C answers. A new look-up can start every
//   2 cycles either way.
// > A miss loads the tile of the first missing lane (one SDRAM request), then the request looks
//   up again; lanes that already hit keep their texel, so tiles that evict each other cannot
//   loop. Requests wait in NS slots (the core keeps NS credits).
// > vm_sel = 1 (the raster unit is off: compute kernels run): the data memory is a 4096-word memory of the data
//   memory's (dmem_sd's vertex memory), one read or write a cycle on port A. The GPU reset before a kernel has
//   cleared every line, and none is filled without a TEX, so the shaders never see what a kernel left there.
// > inval clears every line; the host starts it by writing the texture registers.
module tex_cache #(
    parameter WB = 2,
    parameter T = 4,
    parameter D = 16,
    parameter NS = 1,                  // request slots (the core's TEX credits, its TEXQ)
    parameter TS = 2,                  // log2 tile side
    parameter WAYS = 1
) (
    input wire clk,
    input wire reset,
    input wire [3:0] tw,               // log2 texture width (TS..8)
    input wire [3:0] th,               // log2 texture height (TS..8)
    input wire [20:0] tbase,           // SDRAM word address of tile (0, 0)
    input wire inval,
    output wire busy,

    input wire q_valid,
    input wire [WB-1:0] q_w,
    input wire [4:0] q_rd,
    input wire [15:0] q_a [T-1:0],     // {v[7:0], u[7:0]}
    output wire q_pop,

    output reg r_valid,
    input wire r_ready,                // the core takes the answer (WAYS = 1; else tie to 1)
    output reg [WB-1:0] r_w,
    output reg [4:0] r_rd,
    output wire [D-1:0] r_d [T-1:0],

    // SDRAM (one read request of a whole tile per fill)
    output reg m_req,
    output wire [20:0] m_addr,
    output wire [5:0] m_nb,
    input wire m_ack,
    input wire m_rd_valid,
    input wire [31:0] m_rdata,
    input wire m_done,

    input wire vm_sel, input wire vm_we, input wire [11:0] vm_a, input wire [15:0] vm_d,
    output wire [15:0] vm_q,           // a cycle after vm_a
    input wire vm_we2, input wire [11:0] vm_a2, input wire [15:0] vm_d2, output wire [15:0] vm_q2,      // its second port

    (* keep *) output reg [31:0] n_look,   // statistics: look-ups, fills
    (* keep *) output reg [31:0] n_fill
);
    localparam LATE = (WAYS > 1);
    localparam LB = 12 - 2 * TS;               // log2 lines
    localparam WYB = (WAYS > 1) ? 1 : 0;
    localparam SB = LB - WYB;                  // set index bits
    localparam SUB = (SB + 1) / 2;             // ... from tile u
    localparam SVB = SB / 2;                   // ... from tile v
    localparam TUB = 8 - TS - SUB;             // tag bits from tile u
    localparam TVB = 8 - TS - SVB;
    localparam TGB = TUB + TVB;
    localparam WW = TGB + 1;                   // one way's tag entry {valid, tag}
    localparam TWB = WAYS * WW + WYB;          // tag word {rr, way 1, way 0}
    localparam LWB = 2 * TS - 1;               // log2 words per tile
    localparam QB = (NS > 2) ? 2 : 1;

    // ------------------------------------------------------------------
    // request slots
    // ------------------------------------------------------------------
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
    // address pieces
    // ------------------------------------------------------------------
    function automatic [SB-1:0] set_of(input [15:0] a);
        reg [7:0] tu, tv;
        begin
            tu = a[7:0] >> TS; tv = a[15:8] >> TS;
            set_of = {tv[SVB-1:0], tu[SUB-1:0]};
        end
    endfunction
    function automatic [TGB-1:0] tag_of(input [15:0] a);
        reg [7:0] tu, tv;
        begin
            tu = a[7:0] >> (TS + SUB); tv = a[15:8] >> (TS + SVB);
            tag_of = {tv[TVB-1:0], tu[TUB-1:0]};
        end
    endfunction
    function automatic [2*TS-1:0] off_of(input [15:0] a);     // {row, col} in the tile
        off_of = {a[8+TS-1:8], a[TS-1:0]};
    endfunction
    function automatic [11:0] dad(input [15:0] a, input way);
        if (WAYS > 1) dad = {way, set_of(a), off_of(a)};
        else dad = {set_of(a), off_of(a)};
    endfunction

    // ------------------------------------------------------------------
    // memories
    // ------------------------------------------------------------------
`ifdef TG_BIG
    (* no_rw_check *) reg [D-1:0] dmem [0:4095];
    (* ram_style = "block", no_rw_check *) reg [TWB-1:0] tag0 [0:(1 << SB) - 1];      // lanes 0 (port A), 1 (port B)
    (* ram_style = "block", no_rw_check *) reg [TWB-1:0] tag1 [0:(1 << SB) - 1];      // lanes 2 (port A), 3 (port B)
    reg [11:0] da_a, da_b;
    reg [D-1:0] dq_a, dq_b;
    reg [D-1:0] dw_a, dw_b;
    reg dwe, dwe_a;
    assign vm_q = dq_a; assign vm_q2 = dq_b;
`else
    (* ram_style = "distributed", no_rw_check *) reg [TWB-1:0] tag0 [0:(1 << SB) - 1];      // lanes 0 (port A), 1 (port B)
    (* ram_style = "distributed", no_rw_check *) reg [TWB-1:0] tag1 [0:(1 << SB) - 1];      // lanes 2 (port A), 3 (port B)
    reg [11:0] da_a, da_b;
    reg [D-1:0] dw_a, dw_b;
    reg dwe, dwe_a;
`endif
    wire dwe_b = vm_sel ? vm_we2 : dwe;
    reg [SB-1:0] ta [0:3];
    reg [TWB-1:0] tq0, tq1, tq2, tq3;      // the block RAMs' output registers
    wire [TWB-1:0] tq [0:3];
    assign tq[0] = tq0; assign tq[1] = tq1; assign tq[2] = tq2; assign tq[3] = tq3;
    reg [TWB-1:0] tw_d;
    reg [SB-1:0] tw_a;
    reg twe;
`ifdef TG_BIG
    always @(posedge clk) begin
        if (dwe_a) dmem[da_a] <= dw_a;
        dq_a <= dmem[da_a];
    end
    always @(posedge clk) begin
        if (dwe_b) dmem[da_b] <= dw_b;
        dq_b <= dmem[da_b];
    end
`else
    // Even addresses in dm0, odd ones in dm1, the ports the other way round there: a word of 32 bits (a fill, a vertex's store) goes in through both memories' first port.
    // The second port of a 4096 x 4 block RAM wrote single bits wrong, in some words of 10^4, while the first one wrote (Tang Nano 20K, at 45 MHz as well, 10 ns of slack; with the
    // ports exchanged the errors moved to the other half)
    wire [D-1:0] q0a, q0b, q1a, q1b; reg oa, ob;
    tc_bank dm0 (.clk(clk), .wa(dwe_a && !da_a[0]), .a(da_a[11:1]), .da(dw_a), .qa(q0a), .wb(dwe_b && !da_b[0]), .b(da_b[11:1]), .db(dw_b), .qb(q0b));
    tc_bank dm1 (.clk(clk), .wa(dwe_b && da_b[0]), .a(da_b[11:1]), .da(dw_b), .qa(q1a), .wb(dwe_a && da_a[0]), .b(da_a[11:1]), .db(dw_a), .qb(q1b));
    always @(posedge clk) begin oa <= da_a[0]; ob <= da_b[0]; end
    wire [D-1:0] dq_a = oa ? q1b : q0a, dq_b = ob ? q1a : q0b;
    assign vm_q = dq_a; assign vm_q2 = dq_b;
`endif
    wire [SB-1:0] t0a = twe ? tw_a : ta[0];
    wire [SB-1:0] t1a = twe ? tw_a : ta[2];
    always @(posedge clk) begin
        if (twe) tag0[t0a] <= tw_d;
        tq0 <= tag0[t0a];
    end
    always @(posedge clk) tq1 <= tag0[ta[1]];
    always @(posedge clk) begin
        if (twe) tag1[t1a] <= tw_d;
        tq2 <= tag1[t1a];
    end
    always @(posedge clk) tq3 <= tag1[ta[3]];

    // ------------------------------------------------------------------
    // look-up pipeline
    // ------------------------------------------------------------------
    reg a_valid, b_valid, b_valid_l, c_valid;
    reg [QB-1:0] a_s, b_s, c_s;        // slot
    reg [1:0] b_take, c_take;          // lanes 2, 3: take the data in the answer cycle
    reg [1:0] b_take01;                // LATE: lanes 0, 1 data come in B
    reg [T-1:0] hway_r;
    reg filling, clearing;
    reg [SB-1:0] clr_i;
    reg [SB-1:0] f_set;
    reg [TWB-1:0] f_tw;                // the set's tag word at the miss
    reg [TGB-1:0] f_tag;
    reg f_way;
    reg [11:0] f_tile;                 // tile number in the texture
    reg [LWB-1:0] f_k;

    // wrapped coordinates of the slots
    wire [15:0] w_a [0:NS-1][T-1:0];
    genvar gs, gl;
    for (gs = 0; gs < NS; gs = gs + 1) begin : wsl
        for (gl = 0; gl < T; gl = gl + 1) begin : wln
            assign w_a[gs][gl] = {s_a[gs][gl][15:8] & vmask, s_a[gs][gl][7:0] & umask};
        end
    end

    // tag check in A
    reg [T-1:0] a_hit;
    reg [T-1:0] hway;
    always @(*) begin
        for (int l = 0; l < T; l = l + 1) begin
            // (declared apart from the assignment: Gowin's own parser wants constants in an initialiser)
            automatic logic [WW-1:0] e0;
            automatic logic [WW-1:0] e1;
            automatic logic h0, h1;
            e0 = tq[l][WW-1:0];
            e1 = (WAYS > 1) ? tq[l][TWB-WYB-1:TWB-WYB-WW] : '0;
            h0 = e0[WW-1] && (e0[TGB-1:0] == tag_of(w_a[a_s][l]));
            h1 = (WAYS > 1) && e1[WW-1] && (e1[TGB-1:0] == tag_of(w_a[a_s][l]));
            a_hit[l] = h0 || h1;
            hway[l] = h1;
        end
    end
    wire [T-1:0] a_need = ~s_done[a_s];
    wire a_miss = a_valid && |(a_need & ~a_hit);
    reg [1:0] a_ml;                    // first missing lane
    always @(*) begin
        a_ml = 2'd3;
        for (int l = T - 1; l >= 0; l = l - 1) if (a_need[l] && !a_hit[l]) a_ml = l[1:0];
    end
    wire [15:0] m_a = w_a[a_s][a_ml];
    // lanes whose texel this try keeps (LATE: lanes 2, 3 are read after a miss started the
    // fill, which takes the ports, so they wait for the next try)
    wire [T-1:0] a_keep = a_need & a_hit & ((LATE && a_miss) ? 4'b0011 : 4'b1111);

    // a new request goes to a free slot; a slot is given back as its answer leaves
    reg [QB-1:0] wr_s;
    always @(*) begin
        wr_s = 0;
        for (int k = NS - 1; k >= 0; k = k - 1) if (!s_valid[k]) wr_s = k[QB-1:0];
    end
    reg pick_any;
    reg [QB-1:0] start_s;
    always @(*) begin
        pick_any = 1'b0; start_s = 0;
        for (int k = NS - 1; k >= 0; k = k - 1)
            if (s_valid[k] && !s_busy[k]) begin pick_any = 1'b1; start_s = k[QB-1:0]; end
    end
    // a request arriving now can start at once (its slot is written in the same cycle)
    // an answer the core cannot take yet stays in B (no new look-up meanwhile, and lanes 2, 3
    // are read again from the same addresses so the data outputs hold)
    wire stall = !LATE && b_valid && !r_ready;
    wire can_start = !a_valid && !filling && !clearing && !stall;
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
    wire [QB-1:0] st_s = start_new ? wr_s : start_s;

    // data and tag port addresses
    always @(*) begin
        dwe = filling && m_rd_valid;
        if (filling) begin
            da_a = (WAYS > 1) ? {f_way, f_set, f_k, 1'b0} : {f_set, f_k, 1'b0};
            da_b = (WAYS > 1) ? {f_way, f_set, f_k, 1'b1} : {f_set, f_k, 1'b1};
        end else if (LATE) begin
            // A reads lanes 0, 1 of its request, B lanes 2, 3 of its request
            da_a = b_valid_l ? dad(w_a[b_s][2], hway_r[2]) : dad(w_a[a_s][0], hway[0]);
            da_b = b_valid_l ? dad(w_a[b_s][3], hway_r[3]) : dad(w_a[a_s][1], hway[1]);
        end else begin
            da_a = a_valid ? dad(w_a[a_s][2], 1'b0) : stall ? dad(w_a[b_s][2], 1'b0) : dad(st_a[0], 1'b0);
            da_b = a_valid ? dad(w_a[a_s][3], 1'b0) : stall ? dad(w_a[b_s][3], 1'b0) : dad(st_a[1], 1'b0);
        end
        dw_a = vm_sel ? vm_d : m_rdata[15:0];
        dwe_a = vm_sel ? vm_we : dwe;
        if (vm_sel) begin da_a = vm_a; da_b = vm_a2; end
        dw_b = vm_sel ? vm_d2 : m_rdata[31:16];
        for (int l = 0; l < T; l = l + 1) ta[l] = set_of(st_a[l]);
        twe = clearing || (filling && m_done);
        tw_a = clearing ? clr_i : f_set;
        if (clearing) tw_d = '0;
        else if (WAYS > 1) begin
            tw_d = f_tw;
            if (f_way) tw_d[TWB-WYB-1:TWB-WYB-WW] = {1'b1, f_tag};
            else tw_d[WW-1:0] = {1'b1, f_tag};
            tw_d[TWB-1] = !f_way;                  // next fill of this set goes to the other way
        end else tw_d = {1'b1, f_tag};
    end

    // answer
    wire ans = LATE ? c_valid : b_valid;
    wire [QB-1:0] ans_s = LATE ? c_s : b_s;
    wire [1:0] ans_take = LATE ? c_take : b_take;
    assign r_d[0] = s_res[ans_s][0];
    assign r_d[1] = s_res[ans_s][1];
    assign r_d[2] = ans_take[0] ? dq_a : s_res[ans_s][2];
    assign r_d[3] = ans_take[1] ? dq_b : s_res[ans_s][3];
    always @(*) begin
        r_valid = ans;
        r_w = s_w[ans_s];
        r_rd = s_rd[ans_s];
    end
    assign q_pop = ans && r_ready;

    // SDRAM address of the tile being filled
    assign m_addr = tbase + ({9'd0, f_tile} << LWB);
    assign m_nb = (TS == 2) ? 6'd1 : 6'd4;

    always @(posedge clk) begin
        if (reset) begin
            for (int k = 0; k < NS; k = k + 1) begin s_valid[k] <= 1'b0; s_busy[k] <= 1'b0; end
            a_valid <= 1'b0; b_valid <= 1'b0; c_valid <= 1'b0; b_valid_l <= 1'b0;
            filling <= 1'b0;
            clearing <= 1'b1; clr_i <= '0;
            m_req <= 1'b0;
            n_look <= 0; n_fill <= 0;          // statistics: counted only with TINYGPU_STATS (simulation)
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
`ifdef TINYGPU_STATS
                n_look <= n_look + 1;
`endif
            end
            if (!stall) begin
                b_s <= a_s;
                b_valid <= a_valid && !a_miss;
                b_take <= a_keep[3:2];
            end
            hway_r <= hway;
            if (!LATE) begin
                // lanes 0, 1 came out in A, lanes 2, 3 come out in B (the answer)
                if (a_valid)
                    for (int l = 0; l < 2; l = l + 1)
                        if (a_keep[l]) s_res[a_s][l] <= (l == 0) ? dq_a : dq_b;
                if (b_take[0]) s_res[b_s][2] <= dq_a;
                if (b_take[1]) s_res[b_s][3] <= dq_b;
            end else begin
                // lanes 0, 1 come out in B, lanes 2, 3 in C (the answer)
                b_valid_l <= a_valid && !a_miss;
                b_take01 <= a_keep[1:0];
                c_valid <= b_valid;
                c_s <= b_s;
                c_take <= b_take;
                if (b_take01[0]) s_res[b_s][0] <= dq_a;
                if (b_take01[1]) s_res[b_s][1] <= dq_b;
                if (c_take[0]) s_res[c_s][2] <= dq_a;
                if (c_take[1]) s_res[c_s][3] <= dq_b;
            end
            if (a_valid)
                for (int l = 0; l < T; l = l + 1)
                    if (a_keep[l]) s_done[a_s][l] <= 1'b1;
            if (a_miss) begin
                // load the tile of the first missing lane, then look up again
                s_busy[a_s] <= 1'b0;
                filling <= 1'b1;
                m_req <= 1'b1;
                f_k <= '0;
                f_set <= set_of(m_a);
                f_tag <= tag_of(m_a);
                f_tw <= tq[a_ml];
                f_way <= (WAYS > 1) ? tq[a_ml][TWB-1] : 1'b0;
                f_tile <= ({4'd0, m_a[15:8] >> TS} << (tw - TS)) | {4'd0, m_a[7:0] >> TS};
`ifdef TINYGPU_STATS
                n_fill <= n_fill + 1;
`endif
            end
            if (ans && r_ready) s_valid[ans_s] <= 1'b0;
            if (m_ack) m_req <= 1'b0;
            if (filling && m_rd_valid) f_k <= f_k + 1'b1;
            if (filling && m_done) filling <= 1'b0;
            if (inval) begin clearing <= 1'b1; clr_i <= '0; end
            else if (clearing) begin
                clr_i <= clr_i + 1'b1;
                if (clr_i == {SB{1'b1}}) clearing <= 1'b0;
            end
        end
    end
    reg any_s;
    always @(*) begin any_s = 1'b0; for (int k = 0; k < NS; k = k + 1) any_s = any_s | s_valid[k]; end
    assign busy = clearing || filling || any_s;
endmodule

`ifndef TG_BIG
// 2048 x 16 with two ports, two block RAMs. Nobody reads what the other port writes in the same cycle, or what a port itself writes (written like this for syn/gowin/rtl_src.py)
module tc_bank (
    input wire clk,
    input wire wa, input wire [10:0] a, input wire [15:0] da, output reg [15:0] qa,
    input wire wb, input wire [10:0] b, input wire [15:0] db, output reg [15:0] qb
);
    (* ram_style = "block", no_rw_check *) reg [15:0] m [0:2047];
    always @(posedge clk) begin
        if (wa) m[a] <= da;
        qa <= m[a];
    end
    always @(posedge clk) begin
        if (wb) m[b] <= db;
        qb <= m[b];
    end
endmodule

`endif