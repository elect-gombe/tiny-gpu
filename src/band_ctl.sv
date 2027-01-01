`default_nettype none
`timescale 1ns/1ns

// BAND CONTROL (flat scan): band-by-band rendering and write-out of finished bands
// (raster.sv with BAND = 1). Only a band of BH lines of colour and Z is in BSRAM; the frame
// is in SDRAM.
//
// There are no bins, no active lists and no scanner carry: at the start of every band the
// renderer walks all submitted triangles (ids 0..next_id-1) and keeps those whose bbox y
// range overlaps the band. The y ranges come from a y table in SDRAM at ABASE (32-word aligned;
// one word {by1, by0} per triangle, written in 8-word bursts while submitting). The walker reads
// it 32 triangles a burst beside the drawing, tests each word as it comes, and queues the hits
// (HQ of them; it goes on into the next band meanwhile); only a hit's record is fetched.  The record of a hit is loaded into the scanner's shadow
// registers, with its E/A start values advanced (multiplied by the dy to the band start)
// and its y bounds clipped to the band.  This trades the bin/active-list/carry bookkeeping
// for one bbox-y test per (triangle, band).
//
// ATTR = 0 (vertex-form edges, 16-word records at RBASE + id * 16): words 0..8 are the
// triangle's constants (to the constant memory), words 9..11 hold {ya, xa} (12.4) of edge i's
// first vertex, words 12..14 {B, A}, word 15 bits 15:0 the least vertex depth (early Z in
// raster.sv; a host submit writes 0: none) (the y range is in the y table only) (A = ya - yb, B = xb - xa in 1/16 px); the edge's start value at
// the band is computed here, e = A (cx - xa) + B (cy - ya) - (top-left ? 0 : 1) at the pixel
// centre (bx0, first row), and its steps A * 16, B * 16. A GPU program can then write records
// and the y table straight to SDRAM (no 32-bit integer math) and set the count (CMD bit 4:
// next_id = data[31:16]; the render then skips the y-burst flush).
// Submit (CMD bit 0 after writing a triangle's setup): the setup goes to SDRAM as a 24-word
// record at RBASE + id * 32 (same layout as before: word 0 id, 1 bbox y, 2..4 E at (x0,y0),
// 5..7 Z U V there, 8 bbox x, 9..11 E per x, 12..14 E per y, 16..18 Z U V per x,
// 19..21 Z U V per y).  Ids count up from 0 in submission order; CMD bit 2 starts a new frame
// (ids back to empty).  Render (CMD bit 3): bands top to bottom; a finished band is written
// to the frame (FBBASE + y * 256 words, 2 pixels a word) and its buffers cleared.  With PP
// the raster unit has two band buffers and draws the next band while the last one is written
// out.
//
// TILE = 1 (XM, PAIRS): tiles of 64 x 64 pixels instead of bands, a picture of FB_W x FB_H up to 1024 x 1024, 512 words of the memory a
// line. The table's word is {max y - 8 (bits 15:10), max x - 8 (15:10), depth class (4), min y (15:10), min x (15:10), 0000}, the one of
// the 20K's circuit with tiles. Every tile is drawn and written out, one without a triangle too (it only comes out clear).
// XM, size bit 18 (the host's register 2): the picture stays: a tile with triangles starts from the colours the memory has (R_LD reads them through the records' port),
// one without is left alone. The depth starts afresh either way.
// GRP, grp != 0: a group of grp + 1 passes into one picture: every tile takes the passes one after the other and is read and written once. pt_*: each pass's number of pairs,
// y table, tiles {last row, first row, last column, first column} and whether its depth starts afresh. The other pass's program, constants, texture and records are
// put in by the host's side while nothing is drawn (R_SW: sw_req, sw_p, then sw_done). A pass with no triangle in a tile costs a cycle or two there.
module band_ctl #(
    parameter MA = 21,             // bits of a memory address (32-bit words): 21: 8 MB, 26: 256 MB
    parameter XM = 0,               // 1: DDR3, a memory port for every client (x_*: 0 records, 128 bits, 1 write-out, 2 y table)
    parameter CORES = 1, parameter CORE = 0,    // this unit draws the bands CORE, CORE + CORES, ..
    parameter CB = 10,              // coordinate bits
    parameter BHB = 3,              // log2 band height
`ifndef TG_BIG
    parameter HQB = 5,              // log2 entries of the hit queue
    parameter SKIP = 1,             // 0: every band's walk reads the whole y table (no notes of what the chunks reach)
`endif
    parameter RQ = 2,               // ATTR = 0: records on their way or waiting (2 or 4)
    parameter PAIRS = 0,            // 1 (ATTR = 0, SUBMIT = 0): a record is two triangles, v0 v1 v2 and v0 v2 v3 (24 words, 32 apart):
                                    // 0..8 the first one's constants, 9..11, 13 the vertices, 12 {bit 31, 30: the areas' signs, depth},
                                    // 14..22 the second one's constants. v3 = v0: no second one. The y table has a word a pair
    parameter SREC = 0,            // LIT and TILE: a pair's kind in bits 1:0 of its y word: 1, 2: 24 words, no light (1: light, 2: dark all over): 9, 10 are the second one's
                                    // numbers 7, 8; 3: 16 words, only the depth: 9 .. 11 the second one's, 3 v0, 13 v3, 14 v1, 15 v2
                                    // SREC = 2: 3: 8 words, 8 .. 15: 8 the depth at v0, 9 the first one's slopes, 10 the second one's (the upper halves of the numbers: x << 16 | y), 11 v0, 12 .. 15 the same
                                    // XM (138K): only SREC = 2, and SREC = 3: kind 2 has 8 words like 3, with numbers of its own (raster_x.sv: outlines and shadows have each a colour)
    parameter LIT = 0,              // PAIRS: 1: a fourth plane a triangle (the light at the vertices), 32 words: 0 .. 11 the first one's constants,
                                    // 12 the signs and the depth, 13 .. 16 the vertices v0 .. v3, 17 .. 27 and 29 the second one's constants.
                                    // ext (host register 0, bit 4): 24 words more are read, three planes more a triangle: the record after it (its own
                                    // y word: no lines) has them, 0 .. 8 the first one's constants 16 .. 24, 13 .. 21 the second one's
    parameter H12 = 0,              // 1: 12 lines instead (BHB = 3)
    parameter TILE = 0,             // 1: 64 x 64 tiles
    parameter GRP = 0,              // XM, TILE: groups of passes
    parameter FB_W = 320,
    parameter FB_H = 240,
    parameter PP = 1,
    parameter ZS = 1,               // with PP: one Z buffer (only the drawn band needs Z), cleared before each band
    parameter EW = 28,              // edge value bits (ATTR = 0: in units of 16, see hw_data)
    parameter HALF = 0,             // the SDRAM runs at half of clk: the first word takes 14 cycles or more, not 10
    parameter SUBMIT = 1,           // 0: no host submit (records come from a GPU program, CMD bit 4)
    parameter ATTR = 1              // 0: no Z U V words; record words 16..31 are the triangle's
                                    // constants (CDATA, register 12), 4 bursts a record
) (
    input wire clk,
    input wire reset,

    input wire ext, input wire full,                       // full (host register 0, bits 4 and 5): 64 words, 28 numbers a triangle: words 32 .. 47 the first one's 12 .. 27, 48 .. 63 the second one's
    input wire [MA-1:0] fb_base,
    input wire [MA-1:0] r_base,
    input wire [MA-1:0] b_base,       // unused (kept for the host register map)
    input wire [MA-1:0] a_base,       // y table
    input wire [18:0] size,         // TILE
    input wire cmd_bin,
    input wire cmd_frame,
    input wire cmd_render,
    input wire [4:0] cmd_last,      // with cmd_render: the last band to draw (0: all); the rest of the frame stays as it is
    input wire [3:0] grp, input wire pt_we, input wire [1:0] pt_f, input wire [3:0] pt_i, input wire [31:0] pt_d,      // GRP (pt_f: 0 {pairs, 0}, 1 {depth afresh, tiles}, 2 the y table)
    output wire sw_req, output wire [3:0] sw_p, input wire sw_done, output reg clr_z,       // GRP: pass sw_p is wanted; it is there; the clear is the depth's only
    input wire cmd_count,           // next_id <= count (records and y table written by a program)
    input wire [15:0] count,
    output wire bin_busy,           // the shadow registers are being written to SDRAM
    output wire render_busy,

    // the raster unit's record copy (word 0 is supplied here, padded words are 0)
    input wire [31:0] rec_word,                  // the word at rec_addr of the last rec_re cycle
    output wire [4:0] rec_addr,                  // record word being serialised (rk)
    output wire rec_re,
    input wire [CB-1:0] h_by0,                   // unused (kept for the old interface)
    output reg hw_we,                            // write h register hw_addr (render phase)
    output reg [4:0] hw_addr,
    output reg [31:0] hw_data,
    output reg [15:0] cur_id,                    // id of the triangle in the shadow registers
    output reg [15:0] zmin,                      // ATTR = 0: of the triangle tri_go announces
    output wire rec_start,                       // a record's words 0.. come next
    // ATTR = 0: a record's constants (words 0 .. 8), its end (word 12), the edge unit takes it: raster.sv moves its slot numbers
    output reg bc_we, output reg [4:0] bc_k, output reg bc_n, output reg [31:0] bc_d,
    output reg rec_got, output reg rec_got2, output wire rec_take, output wire ty_we, output wire [1:0] ty_d,
    // ATTR = 0: the drawn box and an edge a cycle, straight to the shadow registers
    output wire box_we, output wire [4*CB-1:0] box,
    output wire [31:0] org,                      // ... and its first vertex {y, x}
    output wire eg_we, output wire [1:0] eg_i, output wire [15:0] eg_a, output wire [15:0] eg_b, output wire [EW-1:0] eg_e,
    input wire slot_ok,                          // ATTR = 0: the constant slot they go to is free
    output reg tri_go,                           // like the host's CMD draw
    input wire tri_pend,
    input wire [1:0] back_busy,                  // XM: warps, EMITs or the ROP still have quads for band buffer 0, 1
    output wire band_fin,                        // XM: no more triangles for this band
    input wire pipe_idle,                        // scanner, warps and ROP have nothing left

    output reg [CB-1:0] band_y0,
    output reg band_set,                         // band buffer being drawn (PP)
    output reg band_set2 /* synthesis syn_preserve = 1 */,      // the same, for back_busy (timing)

    // band buffers: write-out read port (data a cycle after the address) and clear
    output reg fl_set,
    output reg [(TILE ? 6 : H12 ? 4 : BHB)-1:0] fl_line,
    output wire [CB-1:0] band_x0,                 // TILE: the drawn tile's first column
    output reg [7:0] fl_k,
    input wire [31:0] fl_rdata,
    output reg clr_go,
    output reg clr_set,
    input wire clr_busy,
    output reg zclr_go,                          // ZS: clear the Z buffer
    input wire zclr_busy,

    // SDRAM client port
    output wire m_req,
    output wire m_we,
    output wire [MA-1:0] m_addr,
    output wire [5:0] m_nb,
    input wire m_ack,
    input wire m_wr_next,
    output wire [31:0] m_wdata,
    input wire m_rd_valid,
    input wire [31:0] m_rdata,
    input wire m_done,

    output wire [2:0] x_req, output wire [2:0] x_we, output wire [MA-1:0] x_addr [2:0], output wire [5:0] x_nb [2:0], output wire [31:0] x_wdata,
    input wire [2:0] x_ack, input wire x_wr_next, input wire [2:0] x_rd_valid, input wire [127:0] x_rec, input wire [31:0] x_y, input wire [2:0] x_done,
    // XM: triangles for tri_setup.sv, the second line of the write-out
    output wire rt_v, input wire rt_ready, output wire [31:0] rt_p0, output wire [31:0] rt_p1, output wire [31:0] rt_p2, output wire rt_neg, output wire [15:0] rt_z,
    output wire o_req, output wire [MA-1:0] o_addr, input wire o_ack, input wire o_wr_next, input wire o_done, output reg [7:0] o_k,
    output reg ld_we, output reg [5:0] ld_line, output reg [3:0] ld_x, output wire [63:0] ld_d,      // XM: the tile's old colours, four pixels a cycle, to the buffer band_set
    output reg bw_we, output reg [3:0] bw_k, output reg [127:0] bw_d, output reg [1:0] bw_ty,       // XM: a record's words 4 k .. 4 k + 3, its kind

    (* keep *) output reg [31:0] n_tri_bands,    // statistics: triangle-band loads
    (* keep *) output reg [31:0] n_carry         // statistics: always 0 now
);
    localparam BH = H12 ? 12 : 1 << BHB;
    localparam NB = (FB_H + BH - 1) / BH;
    localparam NBB = $clog2(NB + 1);
    localparam FWB = TILE ? 4 : FB_W / 16;       // bursts per line
    localparam QB = TILE ? 1 : CB;               // the queue's line numbers (TILE: not needed)
    localparam CSW = TILE ? 16 : 2 * NBB;        // a chunk's note
    // TILE: column and row of the tile that is drawn, written out, looked for
    reg [3:0] b_tx, b_ty, f_tx, f_ty, w_tx, w_ty;
    reg [7:0] te_m [0:15]; reg [4:0] te_w, te_r;                      // tiles without a triangle, to be written
    wire te_any = te_w != te_r, te_full = te_w[3:0] == te_r[3:0] && te_w[4] != te_r[4];
    reg fl_e;                                    // such a one is written: nothing to clear behind it
    wire te_put;
`ifdef TG_BIG
    // CORES = 2: the tiles in a checkerboard: this unit draws those whose column + row is CORE (mod 2)
    localparam [3:0] TST = 4'((CORES > 1) ? 2 : 1), TX0 = 4'((CORES > 1) ? CORE : 0);
    function automatic [3:0] nrow(input [3:0] ty); nrow = (CORES > 1) ? {3'd0, ~ty[0] ^ TX0[0]} : 4'd0; endfunction      // the first column of the row after ty
    wire b_lx = 5'(b_tx) + 5'(TST) > 5'(size[3:0]), b_ly = b_ty == size[7:4], w_lx = 5'(w_tx) + 5'(TST) > 5'(size[3:0]), w_ly = w_ty == size[7:4];
    assign band_x0 = TILE ? CB'({b_tx, 6'd0}) : '0;
`else
    localparam [3:0] TST = 4'd1, TX0 = 4'd0; function automatic [3:0] nrow(input [3:0] ty); nrow = 4'd0; endfunction
    wire b_lx = b_tx == size[3:0], b_ly = b_ty == size[7:4], w_lx = w_tx == size[3:0], w_ly = w_ty == size[7:4];
`endif

    // ------------------------------------------------------------------
    // SDRAM clients: 0 unused (old carry write), 1 record fetch, 2 write-out, 3 record write, 4 y table walk
    // ------------------------------------------------------------------
    reg [4:0] c_req, c_we;
    reg [MA-1:0] c_addr [4:0];
    reg [5:0] c_nb [4:0];
    reg [31:0] c_wdata [4:0];
    wire [4:0] c_ack, c_wr_next, c_rd_valid, c_done;
    // client 0 (the old carry writer) is gone: only clients 1..4 exist
    wire [3:0] a_req, a_we, a_ack, a_wr_next, a_rd_valid, a_done;
    wire [MA-1:0] a_addr [3:0];
    wire [5:0] a_nb [3:0];
    wire [31:0] a_wdata [3:0];
    assign a_req = c_req[4:1];
    assign a_we = c_we[4:1];
    for (genvar ak = 0; ak < 4; ak = ak + 1) begin : amap
        assign a_addr[ak] = c_addr[ak + 1];
        assign a_nb[ak] = c_nb[ak + 1];
        assign a_wdata[ak] = c_wdata[ak + 1];
    end
    assign c_ack[0] = 1'b0; assign c_ack[4:1] = a_ack;
    assign c_wr_next[0] = 1'b0; assign c_wr_next[4:1] = a_wr_next;
    assign c_rd_valid[0] = 1'b0; assign c_rd_valid[4:1] = a_rd_valid;
    assign c_done[0] = 1'b0; assign c_done[4:1] = a_done;
    wire [31:0] yr = XM ? x_y : m_rdata;
    wire ld_on, ld_end; reg ld_rq; wire [MA-1:0] ld_a;    // the tile's old colours come through the records' port (no record is on its way then)
    wire nt_on; wire nt_rq; wire [MA-1:0] nt_ad; wire r_own = !ld_on && !nt_on;      // (nt_*: the notes' pass, below)
    assign x_req = {a_req[3], a_req[1], nt_on ? nt_rq : ld_on ? ld_rq : a_req[0]}; assign x_we = 3'b010; assign x_addr[0] = nt_on ? nt_ad : ld_on ? ld_a : a_addr[0]; assign x_addr[1] = a_addr[1]; assign x_addr[2] = a_addr[3];
    assign x_nb[0] = (ld_on || nt_on) ? 6'd4 : a_nb[0]; assign x_nb[1] = a_nb[1]; assign x_nb[2] = a_nb[3]; assign x_wdata = a_wdata[1];
    generate if (XM) begin : xarb
        reg r_ownq /* synthesis syn_preserve = 1 */; always @(posedge clk) r_ownq <= r_own;      // (for the words alone: none comes in the cycle after the port changes hands; timing)
`ifdef SB_SIM
        always @(posedge clk) if (!reset && x_rd_valid[0] && r_ownq != r_own) $display("SB_ERROR t=%0t band_ctl: a word as the port changes hands", $time);
`endif
        assign m_req = 1'b0; assign m_we = 1'b0; assign m_addr = MA'(0); assign m_nb = 6'd1; assign m_wdata = 32'd0;
        assign a_ack = {x_ack[2], 1'b0, x_ack[1], x_ack[0] && r_own}; assign a_wr_next = {2'b00, x_wr_next, 1'b0};
        assign a_rd_valid = {x_rd_valid[2], 2'b00, x_rd_valid[0] && r_ownq}; assign a_done = {x_done[2], 1'b0, x_done[1], x_done[0] && r_own};
    end else begin : sarb
    sd_arb #(.MA(MA), .N(4)) arb (.clk(clk), .reset(reset), .c_req(a_req), .c_we(a_we), .c_addr(a_addr), .c_nb(a_nb),
        .c_wdata(a_wdata), .c_ack(a_ack), .c_wr_next(a_wr_next), .c_rd_valid(a_rd_valid), .c_done(a_done),
        .m_req(m_req), .m_we(m_we), .m_addr(m_addr), .m_nb(m_nb), .m_wdata(m_wdata), .m_ack(m_ack),
        .m_wr_next(m_wr_next), .m_rd_valid(m_rd_valid), .m_done(m_done));
    end endgenerate

    // ------------------------------------------------------------------
    // submit phase: serialise the shadow record to SDRAM (no bins)
    // ------------------------------------------------------------------
    reg [15:0] next_id;
    localparam B_IDLE = 1'b0, B_REC = 1'b1;
    reg bs;
    reg [4:0] rk;
    assign rec_addr = rk;
    reg c3_req;
    reg [31:0] c3_yw;                            // the y table word to send
    reg c3_y, c3_id, c3_0;                       // send that, the id, zeros (else rec_word)
    wire [31:0] c3_wd = c3_y ? c3_yw : (ATTR && c3_id) ? {16'd0, next_id} : c3_0 ? {16'd0, !ATTR, 15'd0} : rec_word;
    assign rec_re = c_wr_next[3];
    reg ywr;                                     // client 3 is writing the y table burst
    reg [2:0] yk;
    reg y_flush;                                 // render waits for the last (partial) y burst
    reg kset;                                    // next_id came from cmd_count: no y flush
    assign bin_busy = (bs != B_IDLE) || ywr;

    // y table walk (client 4): wtri is the next triangle to test, for band wband
    reg y_req, ybusy, yend, wrun;
    reg [15:0] wtri;

    // write-out (client 2)
    reg fl_busy, fl_req;
    reg fl_pend;                                 // XM: a band is walked, its warps are not done: written out when they are
    reg [CB-1:0] fl_y0;
    reg fl_clr;
    reg o_r; reg [1:0] o_dn;
    wire fl_dn = XM ? (&(o_dn | {o_done, c_done[2]})) : c_done[2];
    assign o_req = o_r; assign o_addr = fb_base + (TILE ? MA'({f_ty, 6'(fl_line) | 6'd1, f_tx, 5'd0}) : MA'({fl_y0 + fl_line + 1'b1, 8'd0}));

    always @(*) begin
        c_req[0] = 1'b0; c_we[0] = 1'b0; c_addr[0] = MA'(0); c_nb[0] = 6'd1; c_wdata[0] = 32'd0;
        // 2: write-out of a band line
        c_req[2] = fl_req;
        c_we[2] = 1'b1;
`ifdef TG_BIG
        c_addr[2] = fb_base + (TILE ? MA'({f_ty, 6'(fl_line), f_tx, 5'd0}) : MA'({fl_y0 + fl_line, 8'd0}));
`else
        c_addr[2] = fb_base + (TILE ? (size[16] ? MA'({f_ty, 6'(fl_line), f_tx, 5'd0}) : MA'({f_ty, 6'(fl_line), f_tx[2:0], 5'd0})) : MA'({fl_y0 + fl_line, 8'd0}));
`endif
        c_nb[2] = FWB[5:0];
        c_wdata[2] = fl_rdata;
        // 3: submit phase: record
        c_req[3] = c3_req;
        c_we[3] = 1'b1;
        c_addr[3] = ywr ? (a_base + {next_id[15:3], 3'b000}) : (r_base + (ATTR ? {next_id, 5'd0} : {1'b0, next_id, 4'd0}));
        c_nb[3] = ywr ? 6'd1 : (ATTR ? 6'd3 : 6'd2);
        c_wdata[3] = c3_wd;
        // 4: the y table walk: up to the end of a 32-word chunk
        c_req[4] = y_req; c_we[4] = 1'b0; c_addr[4] = (GRP != 0 ? w_aq : a_base) + {5'd0, wtri[15:3], 3'b000};
        c_nb[4] = 6'd4 - {4'd0, wtri[4:3]}; c_wdata[4] = 32'd0;
    end

    // 1: record fetch
    localparam S8 = SREC >= 2 && TILE != 0;       // (kind 3 has 8 words, 8 .. 15)
    wire [1:0] r_ty;                             // kind of the queue head
    wire r_sh = SREC != 0 && r_ty[1] && (SREC >= 3 || r_ty[0]);      // (XM: it has 8 words)
    wire [15:0] cur_tri;                         // id at the head of the hit queue
    reg c2_req;
    reg rf_ahead;                                // the queue head's record is asked for already
    always @(*) begin
`ifdef TG_BIG
        c_req[1] = c2_req; c_we[1] = 1'b0; c_addr[1] = r_base + ((ATTR || PAIRS) ? {cur_tri, 1'b0, r_sh, 3'd0} : {1'b0, cur_tri, 4'd0}); c_nb[1] = (PAIRS && LIT) ? (full ? 6'd8 : ext ? 6'd7 : r_sh ? 6'd1 : (|r_ty) ? 6'd3 : 6'd4) : (ATTR || PAIRS) ? 6'd3 : 6'd2; c_wdata[1] = 32'd0;
`else
        c_req[1] = c2_req; c_we[1] = 1'b0; c_addr[1] = r_base + ((ATTR || PAIRS) ? {cur_tri, 1'b0, S8 && (&r_ty), 3'd0} : {1'b0, cur_tri, 4'd0}); c_nb[1] = (PAIRS && LIT) ? (full ? 6'd8 : ext ? 6'd7 : 6'd4 - {4'd0, &r_ty, S8 ? |r_ty : ^r_ty}) : (ATTR || PAIRS) ? 6'd3 : 6'd2; c_wdata[1] = 32'd0;
`endif
    end

    // record word -> shadow register (address 0: none)
    function automatic [4:0] wreg(input [4:0] k);
        if (!ATTR) begin
            case (k)
                default: wreg = (k <= 5'd8) ? 5'd12 : 5'd0;    // 9..14 and the x box: R_WR
            endcase
        end else
        case (k)
            5'd1: wreg = 5'd25;
            5'd2: wreg = 5'd3;  5'd3: wreg = 5'd4;  5'd4: wreg = 5'd5;
            5'd5: wreg = 5'd12; 5'd6: wreg = 5'd13; 5'd7: wreg = 5'd14;
            5'd8: wreg = 5'd2;
            5'd9: wreg = 5'd6;  5'd10: wreg = 5'd7; 5'd11: wreg = 5'd8;
            5'd12: wreg = 5'd9; 5'd13: wreg = 5'd10; 5'd14: wreg = 5'd11;
            5'd16: wreg = 5'd15; 5'd17: wreg = 5'd16; 5'd18: wreg = 5'd17;
            5'd19: wreg = 5'd18; 5'd20: wreg = 5'd19; 5'd21: wreg = 5'd20;
            default: wreg = 5'd0;
        endcase
    endfunction

    // ------------------------------------------------------------------
    // render state (flat scan)
    // ------------------------------------------------------------------
    localparam R_SW = 5'd16, R_ZC = 5'd17, R_ZD = 5'd18, R_IDLE = 4'd0, R_CLR = 4'd1, R_BAND = 4'd2, R_FETCH = 4'd3,
               R_CHK = 4'd4, R_WR = 4'd5, R_END = 4'd6, R_NEXT = 4'd7, R_DONE = 4'd8,
               R_WAITNOPP = 4'd9, R_TZ = 4'd10, R_BX = 4'd11, R_ZW = 4'd12, R_CY = 4'd13, R_BY = 4'd14, R_LD = 4'd15;      // (R_CY, R_BY: PAIRS)
    localparam ZSE = ZS && PP;                  // R_NEXT goes through a Z clear (R_ZW)
    localparam [3:0] R_GO = TILE ? R_TZ : (ZSE && !XM) ? R_ZW : R_NEXT;       // (XM: the walker waits for the Z clear, not the records)
`ifdef TG_BIG
    reg [4:0] rs;
    reg [NBB-1:0] band, lastb;
    reg go_render;
    localparam HQB = 5;                         // log2 entries of the hit queue
`else
    reg [4:0] rs;
`ifdef TINYGPU_STATS
    (* keep *)                                   // (tb_host.v looks at it)
`endif
    reg [NBB-1:0] band; reg [NBB-1:0] lastb;
    reg go_render;
`endif
    // hit queue: {depth class, id, by1, by0}; id = next_id ends a band. While submitting, the same memory
    // collects the y words of ids next_id & ~7 .. (written out as a burst)
    // The nearest class in the queue is drawn first (early Z then drops more of what is behind): while
    // a triangle is drawn, the entries up to the end mark are looked at, one a cycle; when the next one is wanted, the
    // best so far goes to sel and the head entry takes its place in the queue.
    localparam HEB = 4 + 16 + 2 * QB;
    reg [HEB-1:0] hq [0:(1 << HQB)-1];
    reg sel_v; reg [HEB-5:0] sel;                // the hit being drawn (or the end mark)
    reg [HQB:0] sc_i;                            // the entry to look at
    reg sc_v; reg [3:0] sc_z; reg [HQB-1:0] sc_b;    // best so far
    reg sc_mv;                                   // the head goes to the place of the taken entry
    reg [HQB:0] hq_w, hq_r;
    wire [HQB:0] hq_n = hq_w - hq_r;
    wire hq_any = sel_v;
    wire hq_full = hq_n[HQB];
    wire hq_pop;
    reg [5:0] fk;                              // record word (fetch)
    reg [3:0] wk;                              // word 1..7 (corrected fields to write back); !ATTR: 1, then 3 per edge

    // fields captured from the current record. The start values (words 2..7: E0..E2, Z U V
    // at the box start) and their y steps (words 12..14, 19..21) go into two 6-word shift
    // registers in the order R_WR writes them back, so one multiply-add serves all six words.
    reg [CB-1:0] t_by0, t_by1;                   // the current triangle's y range (taken in R_CHK)
    localparam NW = ATTR ? 6 : 3;                // corrected start values: E0..E2 (and Z U V)
    reg [31:0] t_base [0:NW-1];
    reg [31:0] t_step [0:NW-1];

    wire [CB:0] band_last = {1'b0, band_y0} + BH - 1;
    wire sc_take = !sel_v && sc_v && !sc_mv;
    wire [HEB-1:0] he = hq[ywr ? {{(HQB-3){1'b0}}, yk} : sc_take ? sc_b : sc_mv ? hq_r[HQB-1:0] : sc_i[HQB-1:0]];
    wire [2*CB-1:0] ye = TILE ? '0 : (2*CB)'(sel[2*QB-1:0]);
    assign cur_tri = sel[16+2*QB-1:2*QB];
    wire he_end = GRP != 0 ? &he[16+2*QB-1:2*QB] : he[16+2*QB-1:2*QB] == next_id;      // (GRP: the passes have different numbers: all ones)
    wire hq_end = GRP != 0 ? &cur_tri : cur_tri == next_id;
    // the group: the pass looked for, drawn, loaded; the tile has something of an earlier pass
    wire [3:0] gl = GRP != 0 ? grp : 4'd0; wire gon = |gl; reg [3:0] w_p, r_p, l_p; reg drawn; wire r_lst = r_p == gl; wire r_ok = GRP == 0 || r_p == l_p;
    (* ram_style = "distributed" *) reg [15:0] pt_n [0:15]; (* ram_style = "distributed" *) reg [15:0] pt_r [0:15]; (* ram_style = "distributed" *) reg [MA-1:0] pt_a [0:15]; reg [15:0] pt_z;
    always @(posedge clk) if (GRP != 0 && pt_we) begin
        if (pt_f == 2'd0) pt_n[pt_i] <= pt_d[31:16]; if (pt_f == 2'd1) begin pt_r[pt_i] <= pt_d[15:0]; pt_z[pt_i] <= pt_d[16]; end if (pt_f == 2'd2) pt_a[pt_i] <= pt_d[MA-1:0];
    end
    (* ram_style = "distributed" *) reg [7:0] pt_c [0:15]; reg [7:0] pt_u;        // where each pass's notes begin, 128 pairs a row; rows taken (the passes come in order, from 0 on)
    wire [16:0] pt_m = {1'b0, pt_d[31:16]} + 17'd127; wire [7:0] pt_b = pt_i == 4'd0 ? 8'd0 : pt_u; wire [10:0] pt_e = {1'b0, pt_m[16:7]} + {3'd0, pt_b}; wire pt_ov = pt_e > 11'd128;
    always @(posedge clk) begin
        if (GRP != 0 && pt_we && pt_f == 2'd0) begin pt_c[pt_i] <= {pt_ov, pt_b[6:0]}; pt_u <= pt_ov ? pt_b : pt_e[7:0]; end
        w_cb <= gon ? pt_c[w_p] : 8'd0;
    end
    reg [15:0] w_nq; reg [MA-1:0] w_aq; reg w_st;      // the looked for one's number and table, a cycle after w_p, w_tx, w_ty (w_st: not there yet)
    wire [15:0] wn = GRP != 0 ? w_nq : next_id; wire [15:0] w_r = pt_r[w_p]; wire w_in = w_r[11:8] <= w_ty && w_r[15:12] >= w_ty && w_r[3:0] <= w_tx && w_r[7:4] >= w_tx;
    always @(posedge clk) begin w_nq <= !gon ? next_id : w_in ? pt_n[w_p] : 16'd0; w_aq <= gon ? pt_a[w_p] : a_base; end
    assign sw_req = GRP != 0 && rs == R_SW; assign sw_p = r_p;
    wire ep_put = GRP != 0 && rs == R_TZ && hq_any && hq_end && nf == '0 && nc == '0 && !r_lst;       // nothing of this pass here
    wire bp_put = GRP != 0 && rs == R_BAND && hq_any && hq_end && nf == '0 && nc == '0 && !p1_v && !tri_pend && !tri_go && pipe_idle && !r_lst;       // the pass is walked, another follows
    wire [CB-1:0] shift = (band_y0 > t_by0) ? (band_y0 - t_by0) : {CB{1'b0}};
    wire [CB-1:0] new_by0 = (!TILE && band_y0 > t_by0) ? band_y0 : t_by0;            // (TILE: R_BY clipped them)
    wire [CB-1:0] new_by1 = (!TILE && {1'b0, t_by1} > band_last) ? band_last[CB-1:0] : t_by1;

    // corrected words 1..7 which are written back over the streamed record. Words 2..7: the
    // head of the shift registers plus step * shift; the low EW bits of an edge and the 32
    // bits of an attribute are what the scanner uses, and the low bits of a product and a sum
    // do not depend on the operands' high bits (the shadow edge registers keep only EW bits).
    wire [31:0] adj_v = t_base[0] + t_step[0] * {{(32-CB){1'b0}}, shift};
    wire [31:0] ybw = {{(16-CB){1'b0}}, new_by1, {(16-CB){1'b0}}, new_by0};
    wire [31:0] adj_w = (wk == 4'd1) ? ybw : adj_v;
    // !ATTR: t_base = {ya, xa} per edge, t_step = {B, A}; edge k is written in wk = 2 + 3k + ph
    reg [CB-1:0] bx0_c, bx1_c;
    reg [1:0] ph, ek;
    reg signed [31:0] eacc;
    wire signed [15:0] e_xa = t_base[0][15:0], e_ya = t_base[0][31:16];
    // edge k runs from vertex k (t_base[0]) to the next one (t_base[1]), A = ya - yb, B = xb - xa; t_neg (the
    // triangle's area is negative): the other way round, B - A = ~(A + ~B)
    reg t_neg;
    wire [15:0] e_yb = t_base[1][31:16], e_xb = t_base[1][15:0];
    wire signed [15:0] e_A = (e_ya + ~e_yb + 16'(!t_neg)) ^ {16{t_neg}};
    wire signed [15:0] e_B = (e_xb + ~e_xa + 16'(!t_neg)) ^ {16{t_neg}};
    wire signed [16:0] e_dx = $signed({3'b000, bx0_c, 4'b1000}) - e_xa;
    reg [CB-1:0] nby0_q;
    always @(posedge clk) nby0_q <= new_by0;
    // ATTR = 0: records come on their own (16 words each, so fk counts on over them all): the constants go straight to the constant
    // memory, the vertices wait in n_* until the edge unit (R_BAND .. R_WR) takes them; the next record is asked for then.
    // Two records may be on their way or waiting (n_*, a queue of two): the second one's words follow the first one's.
    // PAIRS: nf counts pairs asked for and not taken in full, nc triangles waiting; n_2nd: the next one taken is a pair's second one
    localparam RQB = $clog2(RQ);
    reg [RQB:0] nf; reg [RQB+1:0] nc;              // asked for and not here yet; waiting
    reg n_2nd;
    reg [31:0] n_v3 [0:RQ-1]; reg [RQ-1:0] n_neg2, n_no2;
    reg nq_v; reg [RQB-1:0] nq_cw; reg [31:0] nq_d;
    reg [RQB-1:0] n_aw, n_cw, n_ct;                        // entry: next request's, next words', next to be taken
    reg [31:0] n_base [0:RQ-1][0:2]; reg [RQ-1:0] n_neg; reg [15:0] n_zmin [0:RQ-1]; reg [CB-1:0] n_by0 [0:RQ-1], n_by1 [0:RQ-1];
    reg [1:0] n_ty [0:RQ-1]; wire [1:0] k_ty = SREC ? n_ty[n_cw] : 2'd0;
    assign r_ty = SREC != 0 && TILE != 0 && !full ? sel[1:0] : 2'd0;                    // (TILE = 0: those bits are the first line)
`ifdef TG_BIG
    wire f_s = SREC != 0 && k_ty[1] && (SREC >= 3 || k_ty[0]), f_m = SREC != 0 && (|k_ty) && !f_s;      // (8 words: beats 2, 3; no light: beats 0 .. 5)
    wire [3:0] fe = f_s ? {3'b001, fk[0]} : fk[3:0];
    assign ty_we = 1'b0; assign ty_d = 2'd0;
    wire f_x = XM && c_rd_valid[1];               // (four words a beat, fk[2:0] counts beats)
    wire f_xl = full ? fk[3:0] == 4'd15 : f_s ? fk[0] : fk[2:0] == (f_m || !LIT ? 3'd5 : 3'd7);      // (the record's last beat)
    wire f_xe = f_x && f_xl;
    wire f_w = !XM && !ATTR && c_rd_valid[1];
    wire f_fl = f_w && (PAIRS ? fk == 6'd12 : fk[3:0] == 4'd12);      // (the signs and the depth)
    wire f_ext = PAIRS && LIT && ext;             // (a triangle waits for its last constant)
    wire f_end1 = f_w && (PAIRS ? fk == (full ? 6'd47 : f_ext ? 6'd40 : LIT ? 6'd15 : 6'd12) : fk[3:0] == 4'd12);
    wire f_end2 = PAIRS && f_w && fk == (full ? 6'd63 : f_ext ? 6'd53 : LIT ? 6'd29 : 6'd22);
    wire f_end = f_end1 || f_end2;
    wire f_c2 = PAIRS && (LIT ? fk >= 6'd17 && fk <= 6'd29 && fk != 6'd28 : fk >= 6'd14 && fk <= 6'd22);            // the second triangle's constants
    wire f_x1 = PAIRS && LIT && fk[5] && (full ? !fk[4] : fk[4:0] <= 5'd8), f_x2 = PAIRS && LIT && fk[5] && (full ? fk[4] : fk[4:0] >= 5'd13 && fk[4:0] <= 5'd21);
`else
    wire f_s = SREC && (&k_ty), f_m = SREC && (^k_ty);      // (3: short; 1, 2: no light)
    wire [5:0] fe = S8 && f_s ? {fk[5:4], 1'b1, fk[2:0]} : fk;                         // the record's word that comes now
    wire f_x = XM && c_rd_valid[1];               // (four words a beat, fk[2:0] counts beats)
    wire f_xe = f_x && fk[2:0] == (LIT ? 3'd7 : 3'd5);
    wire f_w = !XM && !ATTR && c_rd_valid[1];
    wire f_fl = f_w && (PAIRS ? fe == 6'd12 : fe[3:0] == 4'd12);      // (the signs and the depth)
    assign ty_we = f_fl; assign ty_d = k_ty;
    wire f_ext = PAIRS && LIT && ext;             // (a triangle waits for its last constant)
    wire f_end1 = f_w && (PAIRS ? fe == (full ? 6'd47 : f_ext ? 6'd40 : LIT ? 6'd15 : 6'd12) : fe[3:0] == 4'd12);
    wire f_end2 = PAIRS && f_w && fe == (full ? 6'd63 : f_ext ? 6'd53 : f_s ? 6'd15 : f_m ? 6'd23 : LIT ? 6'd29 : 6'd22);
    wire f_end = f_end1 || f_end2;
    wire f_c2 = PAIRS && (LIT ? fe >= 6'd17 && fe <= 6'd29 && fe != 6'd28 : fe >= 6'd14 && fe <= 6'd22);            // the second triangle's constants
    wire f_x1 = PAIRS && LIT && fe[5] && (full ? !fe[4] : fe[4:0] <= 5'd8), f_x2 = PAIRS && LIT && fe[5] && (full ? fe[4] : fe[4:0] >= 5'd13 && fe[4:0] <= 5'd21);
`endif
    wire p_free = PAIRS ? (rec_take && n_2nd) : f_end;          // (a place in the queue is free; not PAIRS: nc has it then)
    wire skip2nd = PAIRS && n_2nd && n_no2[n_ct];
    assign rec_take = !ATTR && (rs == R_BAND) && (nc != '0) && (!XM || rt_ready || skip2nd);
    assign rt_v = XM && (rs == R_BAND) && (nc != '0) && !skip2nd;
    assign rt_p0 = n_base[n_ct][0]; assign rt_p1 = n_2nd ? n_base[n_ct][2] : n_base[n_ct][1]; assign rt_p2 = n_2nd ? n_v3[n_ct] : n_base[n_ct][2];
    assign rt_neg = n_2nd ? n_neg2[n_ct] : n_neg[n_ct]; assign rt_z = n_zmin[n_ct];
    wire f_go = !ATTR && render_busy && hq_any && !hq_end && ((PAIRS != 0 ? {1'b0, nf} : {1'b0, nf} + nc) < (RQB+2)'(RQ)) && !c2_req && slot_ok && !(XM && rs == R_LD) && r_ok && !(GRP != 0 && rs == R_SW);
    // the tile's old colours: a line is a burst of 32 words, 8 beats; up to two lines are asked for or wait here, and go on at four pixels a cycle
    wire keep = XM != 0 && TILE != 0 && size[18];
    generate if (XM != 0 && TILE != 0) begin : ldg
        reg [2:0] rf; reg on, h; reg [6:0] lq; reg [1:0] lw; reg [3:0] wp; reg [4:0] rp; reg [4:0] bn; reg [127:0] q; reg last;     // records on their way; lines asked for, not gone on yet; beats here
        (* ram_style = "distributed" *) reg [127:0] lb [0:15];
        wire [5:0] le = b_ty == size[7:4] ? {size[13:9], 1'b1} : 6'd63;
        wire go = bn != 5'd0, fin = go && (&rp[3:0]); reg [5:0] dl;
        assign ld_on = on; assign ld_a = fb_base + MA'({b_ty, lq[5:0], b_tx, 5'd0}); assign ld_d = h ? q[127:64] : q[63:0]; assign ld_end = last;
        always @(posedge clk) begin
            if (on && x_rd_valid[0]) lb[wp] <= x_rec;
            q <= lb[rp[4:1]]; h <= rp[0]; ld_we <= on && go; ld_line <= dl; ld_x <= rp[3:0];
            if (reset) begin rf <= '0; on <= 1'b0; ld_rq <= 1'b0; last <= 1'b0; ld_we <= 1'b0; end
            else begin
                rf <= rf + 3'(c2_req && c_ack[1]) - 3'(c_done[1]);
                if (!on) begin
                    lq <= '0; lw <= '0; wp <= '0; rp <= '0; bn <= '0; dl <= '0; last <= 1'b0; on <= rs == R_LD && !c2_req && rf == '0 && !last;
                end else begin
                    if (ld_rq && x_ack[0]) begin ld_rq <= 1'b0; lq <= lq + 7'd1; end
                    else if (!ld_rq && lw != 2'd2 && lq <= {1'b0, le}) ld_rq <= 1'b1;
                    lw <= lw + 2'(!ld_rq && lw != 2'd2 && lq <= {1'b0, le}) - 2'(fin);
                    if (x_rd_valid[0]) wp <= wp + 4'd1;
                    if (go) rp <= rp + 5'd1;
                    bn <= bn + 5'(x_rd_valid[0]) - 5'(go && rp[0]);
                    if (fin) begin dl <= dl + 6'd1; if (dl == le) begin on <= 1'b0; last <= 1'b1; end end
                end
            end
        end
    end else begin : nld assign ld_on = 1'b0; assign ld_a = '0; assign ld_d = '0; assign ld_end = 1'b0; always @(*) begin ld_we = 1'b0; ld_line = '0; ld_x = '0; ld_rq = 1'b0; end end endgenerate
`ifdef TG_BIG
    reg take_d; reg [15:0] t_zmin;
    always @(posedge clk) begin
        bc_we <= f_w && (PAIRS ? (fk <= (LIT ? 6'd11 : 6'd8) || f_c2 || f_x1 || f_x2) : (fk[3:0] <= 4'd8)); bc_d <= m_rdata;
        bc_k <= (full && fk[5]) ? 5'd12 + {1'b0, fk[3:0]} : {PAIRS && LIT && fk[5], f_c2 ? (LIT ? fk[3:0] - (fk[3:0] == 4'd13 ? 4'd2 : 4'd1) : fk[3:0] + 4'd2) : f_x2 ? fk[3:0] + 4'd3 : fk[3:0]};
        bc_n <= f_ext && f_c2;                    // (the slot after pslot: the first triangle is not complete yet)
        rec_got <= f_end || f_xe;                // (XM: both triangles' constants)
        bw_we <= f_x; bw_k <= {full && fe[3], fe[2:0]}; bw_d <= x_rec; bw_ty <= k_ty;
`else
    reg take_d; reg [15:0] t_zmin; reg [47:0] s_q;
    always @(posedge clk) begin
        bc_we <= f_w && (PAIRS ? (fe <= (LIT ? 6'd11 : 6'd8) || f_c2 || f_x1 || f_x2) : (fe[3:0] <= 4'd8)); bc_d <= m_rdata;
        if (f_s && !fe[4] && (fe[3:0] >= 4'd3 && fe[3:0] <= 4'd8) || f_m && fe == 6'd11) bc_we <= 1'b0;
        bc_k <= (full && fe[5]) ? 5'd12 + {1'b0, fe[3:0]} : {PAIRS && LIT && fe[5], f_c2 ? (LIT ? fe[3:0] - (fe[3:0] == 4'd13 ? 4'd2 : 4'd1) : fe[3:0] + 4'd2) : f_x2 ? fe[3:0] + 4'd3 : fe[3:0]};
        if (f_s && fe[3]) bc_k <= {3'd0, fe[1:0] - 2'd1}; else if (f_m && fe == 6'd9) bc_k <= 5'd7; else if (f_m && fe == 6'd10) bc_k <= 5'd8;
        bc_n <= f_ext && f_c2 || (f_s || f_m) && fe[5:3] == 3'd1 && fe[2:0] != 3'd0;                    // (the slot after pslot: the first triangle is not complete yet)
        if (S8 && f_s) begin
            bc_d <= !f_w || fe[2:0] == 3'd1 ? bc_d : fe[2:0] == 3'd0 ? m_rdata : {s_q[47:32], 16'h8000};
            // the depth goes to both triangles, then the four slopes, out of s_q: the upper halves of their numbers
            bc_we <= f_w && fe[5:3] == 3'd1 && fe[2:0] <= 3'd5; bc_n <= fe[2:0] == 3'd1 || fe[2]; bc_k <= fe[2:1] == 2'd0 ? 5'd0 : fe[0] ? 5'd2 : 5'd1;
            if (f_w) s_q <= fe[2:0] == 3'd1 ? {m_rdata, 16'd0} : fe[2:0] == 3'd2 ? {s_q[31:16], m_rdata} : {s_q[31:0], 16'd0};
        end
        rec_got2 <= f_s && f_end1; rec_got <= f_end || f_xe;                // (XM: both triangles' constants)
        bw_we <= f_x; bw_k <= fe[2:0]; bw_d <= x_rec; bw_ty <= 2'd0;
`endif
        take_d <= rec_take;
        if (reset || ATTR || rs == R_IDLE) begin nf <= '0; nc <= '0; n_aw <= '0; n_cw <= '0; n_ct <= '0; n_2nd <= 1'b0; end
        else begin
            nf <= nf + (RQB+1)'(f_go) - (RQB+1)'(p_free);
`ifdef TG_BIG
            nc <= nc + (RQB+2)'(f_end) + (f_xe ? (RQB+2)'(2) : (RQB+2)'(0)) - (RQB+2)'(rec_take);
            if (c2_req && c_ack[1]) begin if (SREC) n_ty[n_aw] <= r_ty; n_by0[n_aw] <= ye[CB-1:0]; n_by1[n_aw] <= ye[2*CB-1:CB]; n_aw <= n_aw + 1'b1; end
            if (f_w && !fk[5] && !fk[4] && (LIT ? fk[3:0] >= 4'd13 : fk[3:0] >= 4'd9 && fk[3:0] <= 4'd11)) n_base[n_cw][fk[1:0] - 2'd1] <= m_rdata;
`else
            nc <= nc + (RQB+2)'(f_end) + (RQB+2)'(f_s && f_end1) + (f_xe ? (RQB+2)'(2) : (RQB+2)'(0)) - (RQB+2)'(rec_take);
            if (c2_req && c_ack[1]) begin if (SREC) n_ty[n_aw] <= r_ty; n_by0[n_aw] <= ye[CB-1:0]; n_by1[n_aw] <= ye[2*CB-1:CB]; n_aw <= n_aw + 1'b1; end
            if (f_w && !fe[5] && !fe[4] && (f_s ? fe[3:0] == (S8 ? 4'd11 : 4'd3) || fe[3:0] >= 4'd14 : LIT ? fe[3:0] >= 4'd13 : fe[3:0] >= 4'd9 && fe[3:0] <= 4'd11)) n_base[n_cw][f_s && (S8 ? !fe[2] : !fe[3]) ? 2'd0 : fe[1:0] - 2'd1] <= m_rdata;
`endif
            nq_v <= 1'b0; nq_cw <= n_cw;          // (n_v3, n_no2 a cycle after the word: the request's first triangle is taken before)
            if (nq_v) begin n_v3[nq_cw] <= nq_d; n_no2[nq_cw] <= nq_d == n_base[nq_cw][0]; end
            if (f_fl) begin
                n_neg[n_cw] <= m_rdata[31]; n_neg2[n_cw] <= m_rdata[30]; n_zmin[n_cw] <= {!m_rdata[15], m_rdata[14:0]};     // (depth - 32768, signed)
            end
`ifdef TG_BIG
            if (PAIRS && f_w && fk == (LIT ? 6'd16 : 6'd13)) begin nq_v <= 1'b1; nq_d <= m_rdata; end
            if (f_x && !LIT && fk[3:0] == 4'd2) begin n_base[n_cw][0] <= x_rec[63:32]; n_base[n_cw][1] <= x_rec[95:64]; n_base[n_cw][2] <= x_rec[127:96]; end
            if (f_x && f_s && !fk[0]) n_base[n_cw][0] <= x_rec[127:96];
            if (f_x && fe == 4'd3) begin
`else
            if (PAIRS && f_w && fe == (f_s ? 6'd13 : LIT ? 6'd16 : 6'd13)) begin nq_v <= 1'b1; nq_d <= m_rdata; end
            if (f_x && !LIT && fk[2:0] == 3'd2) begin n_base[n_cw][0] <= x_rec[63:32]; n_base[n_cw][1] <= x_rec[95:64]; n_base[n_cw][2] <= x_rec[127:96]; end
            if (f_x && fk[2:0] == 3'd3) begin
`endif
                n_neg[n_cw] <= x_rec[31]; n_neg2[n_cw] <= x_rec[30]; n_zmin[n_cw] <= {!x_rec[15], x_rec[14:0]};
                if (LIT) begin if (!f_s) n_base[n_cw][0] <= x_rec[63:32]; n_base[n_cw][1] <= x_rec[95:64]; n_base[n_cw][2] <= x_rec[127:96]; end
                if (!LIT || f_s) begin nq_v <= 1'b1; nq_d <= x_rec[63:32]; end
            end
`ifdef TG_BIG
            if (f_x && LIT && fk[3:0] == 4'd4) begin nq_v <= 1'b1; nq_d <= x_rec[31:0]; end
`else
            if (f_x && LIT && fk[2:0] == 3'd4) begin nq_v <= 1'b1; nq_d <= x_rec[31:0]; end
`endif
            if (XM ? f_xe : PAIRS ? f_end2 : f_end1) n_cw <= n_cw + 1'b1;
            if (rec_take && (!PAIRS || n_2nd)) n_ct <= n_ct + 1'b1;
            if (PAIRS && rec_take) n_2nd <= !n_2nd;
        end
        if (rec_take) begin t_neg <= n_2nd ? n_neg2[n_ct] : n_neg[n_ct]; t_zmin <= n_zmin[n_ct]; end
        if (take_d) zmin <= t_zmin;              // (the last triangle's tri_go still needs the old one in take_d's cycle)
    end
    // the edge unit: an edge a cycle. R_WR: A, B and the distances (p1); then the products (p2); then the sum goes out with A and B
    reg p1_v, p2_v; reg [1:0] p1_i, p2_i; reg signed [15:0] p1_a, p1_b, p2_a, p2_b; reg signed [16:0] p1_dx, p1_dy; reg p1_tl, p2_tl;
    reg signed [32:0] p2_pa, p2_pb;
    wire signed [16:0] f_dy = $signed({3'b000, nby0_q, 4'b1000}) - e_ya;
    wire [32:0] p2_e = p2_pa + p2_pb - {32'd0, !p2_tl};
    assign eg_we = p2_v; assign eg_i = p2_i; assign eg_a = p2_a; assign eg_b = p2_b; assign eg_e = p2_e[EW+3:4];
    assign box_we = !ATTR && (rs == R_WR) && ek == 2'd0;
    assign org = t_base[0];
    assign box = {new_by1, new_by0, bx1_c, bx0_c};
    always @(posedge clk) begin
        p1_v <= !reset && !ATTR && (rs == R_WR); p1_i <= ek;
        p1_a <= e_A; p1_b <= e_B; p1_dx <= e_dx; p1_dy <= f_dy; p1_tl <= (e_A > 0) || (e_A == 0 && e_B > 0);
        p2_v <= !reset && p1_v; p2_i <= p1_i; p2_a <= p1_a; p2_b <= p1_b; p2_tl <= p1_tl;
        p2_pa <= p1_a * p1_dx; p2_pb <= p1_b * p1_dy;
    end
    wire cap_base = ATTR && (rs == R_FETCH) && c_rd_valid[1] && (fk >= 5'd2 && fk <= 5'd7);
    wire cap_step = ATTR && (rs == R_FETCH) && c_rd_valid[1] && ((fk >= 5'd12 && fk <= 5'd14) || (fk >= 5'd19 && fk <= 5'd21));
    wire wr_shift = (rs == R_WR) && (!ATTR || wk != 4'd1);
    // !ATTR: the x box from the three vertices (t_base x halves): R_CHK registers min / max,
    // R_BX the clipped box (skipped if empty), like the host's bx0 = max(0, (min - 8) // 16) & ~1,
    // bx1 = min(W - 1, (max - 8) // 16 + 1)
    reg signed [15:0] xmn, xmx;
    // PAIRS: the triangle's own lines the same way from the y halves, a cycle later (R_CY, R_BY: the y table has the pair's)
    wire do_y = PAIRS && (rs == R_CY);
    wire signed [15:0] vx0 = do_y ? t_base[0][31:16] : t_base[0][15:0], vx1 = do_y ? t_base[1][31:16] : t_base[1][15:0],
                       vx2 = do_y ? t_base[NW-1][31:16] : t_base[NW-1][15:0];
    wire signed [15:0] mn01 = (vx0 < vx1) ? vx0 : vx1, mx01 = (vx0 < vx1) ? vx1 : vx0;
    wire signed [16:0] fx0 = ($signed({xmn[15], xmn}) + 17'sd7) >>> 4;     // the first one
    wire signed [16:0] fx1 = ($signed({xmx[15], xmx}) - 17'sd8) >>> 4;           // the last pixel centre in the box
`ifdef TG_BIG
    wire signed [16:0] bx0_n = fx0[16] ? 17'sd0 : {fx0[16:1], 1'b0};
    localparam XM1 = TILE ? 1023 : FB_W - 1;       // (TILE: past the picture's last tile nothing is drawn)
    wire signed [16:0] bx1_n = (fx1 > XM1) ? XM1 : fx1;
    wire x_empty = fx0 > bx1_n || fx1[16];
`else
    // TILE: clipped to the tile's columns (R_CY) or lines (R_BY)
    wire [3:0] tt = rs == R_BY ? b_ty : b_tx;
    wire signed [6:0] tt_s = {3'b000, tt}, t_0 = fx0[12:6], t_1 = fx1[12:6];
    wire signed [16:0] bx0_n = TILE ? 17'({tt, t_0 == tt_s ? fx0[5:1] : 5'd0, 1'b0}) : fx0[16] ? 17'sd0 : {fx0[16:1], 1'b0};
    wire signed [16:0] bx1_n = TILE ? 17'({tt, t_1 == tt_s ? fx1[5:0] : 6'd63}) : (fx1 > FB_W - 1) ? FB_W - 1 : fx1;
    wire x_empty = TILE ? fx0 > fx1 || t_0 > tt_s || t_1 < tt_s : fx0 > bx1_n || fx1[16];
`endif
    always @(posedge clk) if (!ATTR) begin
        if (rs == R_CHK || rs == R_CY) begin
            xmn <= (vx0 < vx1) ? (vx0 < vx2 ? vx0 : vx2) : (vx1 < vx2 ? vx1 : vx2);      // (side by side: timing)
            xmx <= (vx0 < vx1) ? (vx1 < vx2 ? vx2 : vx1) : (vx0 < vx2 ? vx2 : vx0);
        end
        if (rs == (PAIRS ? R_CY : R_BX)) begin bx0_c <= bx0_n[CB-1:0]; bx1_c <= bx1_n[CB-1:0]; end
    end
    always @(posedge clk) begin
        if (cap_base || wr_shift) begin
            for (int k = 0; k < NW - 1; k = k + 1) t_base[k] <= t_base[k + 1];
            t_base[NW-1] <= ATTR ? m_rdata : t_base[0];     // (ATTR = 0: round, edge 2 ends at vertex 0)
        end
        if (rec_take) begin
            t_base[0] <= n_base[n_ct][0];
            t_base[1] <= n_2nd ? n_base[n_ct][2] : n_base[n_ct][1];
            t_base[2] <= n_2nd ? n_v3[n_ct] : n_base[n_ct][2];
        end
        if (cap_step || wr_shift) begin
            for (int k = 0; k < NW - 1; k = k + 1) t_step[k] <= t_step[k + 1];
            t_step[NW-1] <= m_rdata;
        end
    end

    reg yb_rec;
    always @(posedge clk) begin
        if (c_wr_next[3]) begin
            c3_y <= ywr; c3_id <= (rk == 5'd0); c3_0 <= (ATTR ? (rk == 5'd15 || rk == 5'd22 || rk == 5'd23) : (rk == 5'd12));
            c3_yw <= TILE ? 32'd0 : {{(12-CB){1'b0}}, he[2*QB-1:QB], 4'd0, {(12-CB){1'b0}}, he[QB-1:0], 4'd8};   // (see yq)
        end
        // the record's y word goes to the y table buffer a cycle after it was read
        yb_rec <= SUBMIT && !reset && !ywr && bs == B_REC && c_wr_next[3] && rk == (ATTR ? 5'd1 : 5'd15);
    end
    // ---- the walk: a word a cycle from the burst, registered, then tested. Words before wtri are
    // skipped; a hit that finds the queue full stops wtri, so the burst holding it is read again
    reg [CB-1:0] wy0;                            // first line of the walk's band
    reg [NBB-1:0] wband;
    reg yq_v;
    reg [2*CB-1:0] yq;                           // the word's lines
    // a word is {max y - 8 (the low 4 bits: depth class, 0 the nearest), min y} of the vertices in signed 12.4:
    // the lines whose pixel centres (16 y + 8) are in between, the first one rounded down to an even one, clipped to the frame
    wire signed [12:0] ly0 = ($signed({yr[15], yr[15:0]}) + 17'sd7) >>> 4;
    wire signed [12:0] ly1 = $signed({yr[31], yr[31:20]});
    wire signed [12:0] y0_n = ly0[12] ? 13'sd0 : {ly0[12:1], 1'b0};
    wire signed [12:0] y1_n = (ly1 > FB_H - 1) ? FB_H - 1 : ly1;
    reg [3:0] yq_z; reg [1:0] yq_ty;
    reg yq_ne;                                   // not empty
    reg [4:0] rid, yq_id;                        // low id bits of the word arriving, of yq
    wire [CB:0] wy1 = {1'b0, wy0} + BH - 1;
`ifndef TG_BIG
    // TILE: the pair's tiles {last row, first row, last column, first column}, kept in 0 .. 15; the notes have the same form
    function automatic [3:0] in4(input [5:0] v); in4 = v[5] ? 4'd0 : v[4] ? 4'd15 : v[3:0]; endfunction
    function automatic t_in(input [15:0] r, input [3:0] y, input [3:0] x); t_in = r[11:8] <= y && r[15:12] >= y && r[3:0] <= x && r[7:4] >= x; endfunction
`endif
    // The first band's walk reads the whole table and notes the first and last band of every 32 triangles
    // (cs: one block RAM); the later ones skip the chunks that do not reach their band. (More than 16384
    // triangles: no skipping.)
`ifdef TG_BIG
    // TILE: the notes hold {last row, first row, last column, first column} of the tiles, kept in 0 .. 15, like a pair's (tq)
    function automatic [3:0] in4(input [5:0] v); in4 = v[5] ? 4'd0 : v[4] ? 4'd15 : v[3:0]; endfunction
    function automatic t_in(input [15:0] r, input [3:0] y, input [3:0] x); t_in = r[11:8] <= y && r[15:12] >= y && r[3:0] <= x && r[7:4] >= x; endfunction
`endif
`ifdef TG_BIG
    // (four memories, a chunk's note in the one of its number's last two bits: the four of a row are looked at together)
    wire [CSW-1:0] cs_r [3:0];                   // of the row wtri was in a cycle ago
`else
    (* ram_style = "block", no_rw_check *) reg [CSW-1:0] cs [0:511];
    reg [CSW-1:0] cs_q;                          // of the chunk wtri was in a cycle ago
`endif
    reg [NBB-1:0] cs_lo, cs_hi;                  // so far
    reg cs_we; reg [8:0] cs_wa; reg [CSW-1:0] cs_wd;
    reg sk_v;                                    // the notes' answers (sk_in) belong to row sk_t2
    // rows of notes, one a cycle: sk_go: the row to look up is sk_r, not wtri's; sk_ok: wtri's chunk reaches the tile. sk_f: the answer is for wtri's own row
    reg sk_go, sk_ok, sk_1, sk_f, sk_no; reg [3:0] sk_m; reg [7:0] sk_r, sk_t1; reg [6:0] sk_t2; reg [9:0] sk_wc; wire [7:0] sk_a = sk_go ? sk_r : {1'b0, wtri[13:7]};
    reg sk_p;                                    // ... in the next cycle
    // a group: a pass's notes come at its first walk; they begin at row pt_c of the four memories, behind the earlier passes' (bit 7: no room, it goes without)
    reg [15:0] pt_nd; reg [7:0] w_cb;
    reg nt_u; wire nt_go, nt_end, nt_we; wire [8:0] nt_wa; wire [15:0] nt_wd;
    wire w_first = GRP != 0 && gon ? !pt_nd[w_p] : nt_u ? 1'b0 : TILE ? {w_ty, w_tx} == {4'd0, TX0} : wband == NBB'(CORE);
`ifdef TG_BIG
    wire sk_chk = !w_first && (wtri[4:0] == 5'd0) && (gon ? !w_cb[7] : next_id[15:14] == 2'd0);
`else
    wire sk_chk = SKIP && !w_first && (wtri[4:0] == 5'd0) && (next_id[15:14] == 2'd0);
`endif
`ifdef TG_BIG
    wire [3:0] sk_in, sk_h;                      // reaches the band; and is not before wtri
    for (genvar i = 0; i < 4; i = i + 1) begin : csm
        (* ram_style = "block", no_rw_check *) reg [CSW-1:0] cs [0:127]; reg [CSW-1:0] q;
        always @(posedge clk) begin if (cs_we && cs_wa[1:0] == 2'(i)) cs[cs_wa[8:2]] <= cs_wd; q <= cs[sk_a[6:0] + w_cb[6:0]]; end
        reg in_q; always @(posedge clk) in_q <= TILE ? t_in(16'(q), w_ty, w_tx) : (q[NBB-1:0] <= wband) && (q[2*NBB-1:NBB] >= wband);      // (timing: a cycle for the RAM, one to choose)
        assign cs_r[i] = q; assign sk_in[i] = in_q;
        assign sk_h[i] = sk_in[i] && sk_m[i];
        always @(posedge clk) sk_m[i] <= (!sk_f || 2'(i) >= wtri[6:5]) && (sk_t1 < sk_wc[9:2] || (sk_t1 == sk_wc[9:2] && 2'(i) < sk_wc[1:0]));      // (the list has that chunk; not before wtri's)
    end
    wire sk_out = !sk_in[wtri[6:5]];
    // the next chunk of the row that reaches it (none: the next row)
    wire [15:0] sk_t = {2'd0, sk_t2, sk_h[0] ? 2'd0 : sk_h[1] ? 2'd1 : sk_h[2] ? 2'd2 : 2'd3, 5'd0};
    always @(posedge clk) begin sk_wc <= 10'((15'(wn[13:0]) + 15'd31) >> 5); sk_t1 <= sk_a; sk_f <= !sk_go; sk_t2 <= sk_t1[6:0]; sk_no <= sk_t1 >= sk_wc[9:2]; sk_r <= sk_a + 8'd1; end      // (sk_no: no row behind this one)
`else
    wire sk_out = TILE ? !t_in(16'(cs_q), w_ty, w_tx) : (cs_q[NBB-1:0] > wband) || (cs_q[2*NBB-1:NBB] < wband);
`endif
    reg [15:0] tq, tn;
    wire [15:0] tn_n = !yq_ne ? tn : {tq[15:12] > tn[15:12] ? tq[15:12] : tn[15:12], tq[11:8] < tn[11:8] ? tq[11:8] : tn[11:8], tq[7:4] > tn[7:4] ? tq[7:4] : tn[7:4], tq[3:0] < tn[3:0] ? tq[3:0] : tn[3:0]};
    wire tc = size[17];
    wire yq_t = yq_v && yq_id == wtri[4:0] && wtri != wn;
    wire yq_hit = TILE ? yq_ne && t_in(tq, w_ty, w_tx) : yq_ne && ({1'b0, yq[CB-1:0]} <= wy1) && ({1'b0, yq[2*CB-1:CB]} >= {1'b0, wy0});
    wire w_go = wrun && !ybusy && !(GRP != 0 && w_st), w_lp = w_p == gl; wire w_end = w_go && wtri == wn;                 // this band's walk is over
    wire hq_push = !hq_full && ((yq_t && yq_hit) || w_end);
    // a line's band. 12 lines: y / 4 (0 .. 63) / 3
    function automatic [NBB-1:0] bandof(input [CB-1:0] y);
        if (!H12) bandof = NBB'(y >> BHB);
        else begin
            bandof = '0;
            for (int i = 1; i < NB; i = i + 1) if (y[7:2] >= 6'(3 * i)) bandof = NBB'(i);
        end
    endfunction
    wire [NBB-1:0] yb0 = bandof(yq[CB-1:0]), yb1 = bandof(yq[2*CB-1:CB]);
    wire [NBB-1:0] yl = (yq_ne && yb0 < cs_lo) ? yb0 : cs_lo, yh = (yq_ne && yb1 > cs_hi) ? yb1 : cs_hi;
    always @(posedge clk) begin
        cs_wa <= nt_on ? nt_wa : {wtri[13:7] + w_cb[6:0], wtri[6:5]}; cs_wd <= nt_on ? CSW'(nt_wd) : TILE ? CSW'(tn_n) : CSW'({yh, yl});
`ifndef TG_BIG
        if (SKIP && cs_we) cs[cs_wa] <= cs_wd;
        cs_q <= cs[wtri[13:5]];
`endif
    end
    always @(posedge clk) begin
        yq_v <= ybusy && c_rd_valid[4];
        yq <= {y1_n[CB-1:0], y0_n[CB-1:0]};
`ifdef TG_BIG
        tq <= {in4(yr[31:26]), in4(yr[15:10]), in4(yr[25:20]), in4(yr[9:4])};
        yq_ne <= TILE ? !yr[31] && !yr[25] : ly0 <= y1_n && !ly1[12];     // (ly0 before it is rounded down to a quad: no pixel row between them, never drawn)
        yq_z <= yr[19:16]; yq_ty <= SREC ? yr[1:0] : 2'd0;
`else
        tq <= {in4(yr[31:26]), in4(yr[15:10]), tc ? {in4(yr[25:20]), in4(yr[9:4])} : 8'hF0};
        yq_ne <= TILE ? !yr[31] && yr[15:14] != 2'b01 && !(tc && (yr[25] || yr[9:8] == 2'b01)) : ly0 <= y1_n && !ly1[12];     // (ly0 before it is rounded down to a quad: no pixel row between them, never drawn)
        yq_z <= yr[19:16]; yq_ty <= SREC && tc ? yr[1:0] : 2'd0;
`endif
        yq_id <= rid;
        if (reset || (rs == R_IDLE && !go_render)) begin
            y_req <= 1'b0; ybusy <= 1'b0; yend <= 1'b0; wrun <= 1'b0;
            w_p <= 4'd0; w_st <= 1'b1; sk_go <= 1'b0; sk_1 <= 1'b0; sk_v <= 1'b0; sk_ok <= 1'b0; pt_nd <= 16'd0; wtri <= 16'd0; wband <= NBB'(CORE); wy0 <= CB'(CORE * BH); w_tx <= TX0; w_ty <= 4'd0;
        end else begin
            if (go_render ? !nt_go : nt_end) wrun <= 1'b1;
            if (go_render) nt_u <= nt_go;
            if (c_ack[4]) y_req <= 1'b0;
            if (c_rd_valid[4]) rid <= rid + 5'd1;
            cs_we <= nt_we;
            yend <= c_done[4];
            if (yend) ybusy <= 1'b0;             // (the last word was tested a cycle ago)
            if (yq_t && !(yq_hit && hq_full)) begin
                wtri <= wtri + 16'd1;
                cs_we <= w_first && ((&wtri[4:0]) || wtri + 16'd1 == wn);
                if (&wtri[4:0]) begin cs_lo <= '1; cs_hi <= '0; tn <= 16'h0F0F; end
                else begin cs_lo <= yl; cs_hi <= yh; tn <= tn_n; end
            end
            if (go_render) begin cs_lo <= '1; cs_hi <= '0; tn <= 16'h0F0F; end
`ifdef TG_BIG
            sk_go <= w_go && sk_chk && wtri != wn && !sk_ok; sk_1 <= w_go && sk_chk && wtri != wn && !sk_ok; sk_v <= sk_1;
            if (!w_go) sk_ok <= 1'b0;
`else
            sk_v <= wrun && !ybusy && !sk_v && sk_chk && wtri != next_id;
`endif
            w_st <= 1'b0;
            if (w_go) begin
                if (wtri != wn && sk_chk && !sk_ok) begin
`ifdef TG_BIG
                    if (sk_v && ((|sk_h) || sk_no)) begin wtri <= (|sk_h) ? sk_t : wn; sk_ok <= |sk_h; sk_1 <= 1'b0; sk_v <= 1'b0; sk_go <= 1'b0; end
`else
                    if (sk_v) wtri <= (wtri[15:5] == next_id[15:5]) ? next_id : {wtri[15:5] + 11'd1, 5'd0};
`endif
                end else if (wtri != wn) begin
                    if (hq_n <= (1 << (HQB - 1))) begin
                        y_req <= 1'b1; ybusy <= 1'b1; rid <= {wtri[4:3], 3'b000};
                    end
                end else if (!hq_full) begin
                    wtri <= 16'd0; w_st <= gon; if (w_in) pt_nd[w_p] <= 1'b1; w_p <= w_lp ? 4'd0 : w_p + 4'd1;
                    if (w_lp) begin
                    wband <= wband + NBB'(CORES); wy0 <= wy0 + CB'(CORES * BH);
                    w_tx <= w_lx ? nrow(w_ty) : w_tx + TST; if (w_lx) w_ty <= w_ty + 4'd1;
                    if (TILE ? w_lx && w_ly : 32'(wband) + CORES > 32'(lastb)) wrun <= 1'b0;
                    end
                end
            end
        end
    end
    // The notes' pass: before the first tile's walk (128 pairs or more, no group) the whole table is read through the records' port, which nobody
    // uses then, four words a beat, and each 32 pairs' tiles are noted. {last row, first row, last column, first column}; 0F0F: none
    generate if (XM && TILE != 0) begin : ntg
        function automatic [15:0] both(input [15:0] a, input [15:0] b); both = {a[15:12] > b[15:12] ? a[15:12] : b[15:12], a[11:8] < b[11:8] ? a[11:8] : b[11:8], a[7:4] > b[7:4] ? a[7:4] : b[7:4], a[3:0] < b[3:0] ? a[3:0] : b[3:0]}; endfunction
        reg on, rq; reg [9:0] a, n; reg [11:0] b; reg [2:0] v, l; reg [15:0] r [3:0], p [1:0], s, m; reg [8:0] k [2:0]; reg we; reg [2:0] e;
        wire [3:0] in4v; for (genvar i = 0; i < 4; i = i + 1) begin : q assign in4v[i] = b < next_id[13:2] || (b == next_id[13:2] && 2'(i) < next_id[1:0]); end
        assign nt_go = go_render && !gon && next_id[15:14] == 2'd0 && (|next_id[13:7]);
        assign nt_on = on; assign nt_rq = rq; assign nt_ad = a_base + MA'({a[8:0], 5'd0}); assign nt_we = v[2] && l[2]; assign nt_wa = k[2]; assign nt_end = e[2]; wire [15:0] mn = both(m, s); assign nt_wd = mn;
        always @(posedge clk) begin
            for (int i = 0; i < 4; i = i + 1) begin
                r[i] <= in4v[i] && !x_rec[32*i+31] && !x_rec[32*i+25] ? {in4(x_rec[32*i+26 +: 6]), in4(x_rec[32*i+10 +: 6]), in4(x_rec[32*i+20 +: 6]), in4(x_rec[32*i+4 +: 6])} : 16'h0F0F;
            end
            p[0] <= both(r[0], r[1]); p[1] <= both(r[2], r[3]); s <= both(p[0], p[1]);
            v <= {v[1:0], on && x_rd_valid[0]}; l <= {l[1:0], &b[2:0]}; k[0] <= b[11:3]; for (int i = 1; i < 3; i = i + 1) k[i] <= k[i-1];
            if (v[2]) m <= l[2] ? 16'h0F0F : mn;
            e <= {e[1:0], nt_we && 10'(k[2]) + 10'd1 == n};
            if (reset) begin on <= 1'b0; rq <= 1'b0; v <= '0; e <= '0; end
            else if (nt_go) begin on <= 1'b1; rq <= 1'b1; a <= '0; b <= '0; m <= 16'h0F0F; n <= 10'((next_id[14:0] + 15'd31) >> 5); end
            else if (on) begin
                if (rq && x_ack[0]) begin a <= a + 10'd1; rq <= a + 10'd1 != n; end
                if (x_rd_valid[0]) b <= b + 12'd1;
                if (e[2]) on <= 1'b0;
            end
        end
    end else begin : nnt assign nt_on = 1'b0; assign nt_rq = 1'b0; assign nt_ad = '0; assign nt_go = 1'b0; assign nt_end = 1'b0; assign nt_we = 1'b0; assign nt_wa = '0; assign nt_wd = '0; end endgenerate
    wire sc_mvw = sc_mv && !hq_push;
    wire sc_go = sc_mvw || (sc_take && sc_b == hq_r[HQB-1:0]);      // the head leaves the queue
    always @(posedge clk) begin
        if (reset || (rs == R_IDLE && !go_render)) begin hq_w <= 0; hq_r <= 0; end
        else begin
            if (hq_push) hq_w <= hq_w + 1'b1;
            if (sc_go) hq_r <= hq_r + 1'b1;
        end
    end
    always @(posedge clk) begin
        if (reset || rs == R_IDLE) begin
            sel_v <= 1'b0; sc_v <= 1'b0; sc_mv <= 1'b0; sc_i <= '0;
        end else begin
            if (hq_pop) sel_v <= 1'b0;
            if (sc_take) begin
                sel <= he[HEB-5:0]; sel_v <= 1'b1; sc_v <= 1'b0;
                sc_mv <= sc_b != hq_r[HQB-1:0];
            end else if (sc_mv) begin
                if (!hq_push) sc_mv <= 1'b0;
            end else if (sc_i != hq_w && (!he_end || sc_i == hq_r)) begin
                if (!sc_v || he[HEB-1:HEB-4] < sc_z) begin sc_v <= 1'b1; sc_z <= he[HEB-1:HEB-4]; sc_b <= sc_i[HQB-1:0]; end
                if (!he_end) sc_i <= sc_i + 1'b1;
            end
            if (sc_go) sc_i <= hq_r + 1'b1;
        end
    end
    wire hq_we = hq_push || yb_rec || sc_mv;
    wire [HQB-1:0] hq_wa = yb_rec ? {{(HQB-3){1'b0}}, next_id[2:0]} : hq_push ? hq_w[HQB-1:0] : sc_b;
    wire [2*QB-1:0] hq_wy = TILE ? (2*QB)'(SREC ? yq_ty : 2'd0) : yb_rec ? (2*QB)'({rec_word[16+CB-1:16], rec_word[CB-1:0]}) : (2*QB)'(yq);
    always @(posedge clk) if (hq_we) hq[hq_wa] <= (sc_mv && !hq_push) ? he : {yq_z, GRP != 0 && w_end ? 16'hFFFF : wtri, hq_wy};

    // the queue's head is given back once its record is here, or when its end mark is used
    assign hq_pop = (ATTR ? (rs == R_CHK) : (c2_req && c_ack[1])) || (rs == R_END && !fl_busy && !fl_pend) || te_put || ep_put || bp_put;
    assign te_put = TILE && rs == R_TZ && hq_any && hq_end && nf == '0 && nc == '0 && !te_full && r_lst && !(GRP != 0 && drawn);
    always @(posedge clk) if (te_put) te_m[te_w[3:0]] <= {b_ty, b_tx};
    assign band_fin = XM && rs == R_BAND && hq_any && hq_end && nf == '0 && nc == '0;
    assign rec_start = ATTR && c_ack[1];
`ifdef TINYGPU_STATS
    reg rc_tail = 1'b0;                          // words after the last one needed still come
    always @(posedge clk) begin
        if (c_done[1]) rc_tail <= 1'b0;
        else if (rs == R_FETCH && c_rd_valid[1] && fk == 6'd12) rc_tail <= !ATTR;
        if (ATTR && !reset && c_rd_valid[1] && rs != R_FETCH && !rc_tail) $display("ERROR band_ctl: record word outside R_FETCH");
    end
`endif
    assign render_busy = (rs != R_IDLE) || go_render;

    always @(posedge clk) begin
        tri_go <= !ATTR && p1_v && p1_i == 2'd2;
        hw_we <= 1'b0;
        clr_go <= 1'b0;
        zclr_go <= 1'b0;
        if (reset) begin
            bs <= B_IDLE; rs <= R_IDLE; next_id <= 16'd0; go_render <= 1'b0;
            c3_req <= 1'b0; c2_req <= 1'b0; fl_req <= 1'b0; fl_busy <= 1'b0; fl_clr <= 1'b0; fl_pend <= 1'b0;
            band_set <= 1'b0; band_set2 <= 1'b0; band <= 0; band_y0 <= 0;
            n_tri_bands <= 0; n_carry <= 0;    // statistics: counted only with TINYGPU_STATS (simulation)
            rk <= 5'd0; fk <= 6'd0; wk <= 4'd0; ph <= 2'd0;
            ywr <= 1'b0; y_flush <= 1'b0; kset <= 1'b0; rf_ahead <= 1'b0; te_w <= 5'd0; te_r <= 5'd0; fl_e <= 1'b0;
        end else begin
            // ---------------- submit phase: one record per cmd_bin ----------------
            case (bs)
                B_IDLE: if (!ywr) begin
                    if (cmd_frame) begin next_id <= 16'd0; kset <= 1'b0; end
                    else if (cmd_count) begin next_id <= count; kset <= 1'b1; end
                    else if (SUBMIT && cmd_bin) begin
                        kset <= 1'b0;
                        c3_req <= 1'b1; rk <= 5'd0; bs <= B_REC;
                    end else if (cmd_render) begin
                        lastb <= cmd_last == 5'd0 ? NBB'(NB - 1) : NBB'(cmd_last);
                        // the last y burst (if not full) first
                        if (SUBMIT && next_id[2:0] != 3'd0 && !kset) begin ywr <= 1'b1; c3_req <= 1'b1; yk <= 3'd0; y_flush <= 1'b1; end
                        else go_render <= 1'b1;
                    end
                end
                B_REC: begin
                    if (c_ack[3]) c3_req <= 1'b0;
                    if (c_wr_next[3]) rk <= rk + 5'd1;
                    if (c_done[3]) begin
                        // the 8th triangle of a burst: write the y burst (next_id still the burst's)
                        if (next_id[2:0] == 3'd7) begin ywr <= 1'b1; c3_req <= 1'b1; yk <= 3'd0; end
                        else next_id <= next_id + 16'd1;
                        bs <= B_IDLE;
                    end
                end
                default: bs <= B_IDLE;
            endcase

            // ---------------- y table burst (client 3) ----------------
            if (ywr) begin
                if (c_ack[3]) c3_req <= 1'b0;
                if (c_wr_next[3]) yk <= yk + 3'd1;
                if (c_done[3]) begin
                    ywr <= 1'b0;
                    if (y_flush) begin y_flush <= 1'b0; go_render <= 1'b1; end
                    else next_id <= next_id + 16'd1;
                end
            end

            // ---------------- write-out (client 2) ----------------
            if (fl_req && c_ack[2]) fl_req <= 1'b0;
            if (fl_pend && !back_busy[fl_set]) begin fl_pend <= 1'b0; fl_busy <= 1'b1; fl_req <= 1'b1; o_r <= 1'b1; end
            if (c_wr_next[2]) fl_k <= fl_k + 8'd1;
            if (o_wr_next) o_k <= o_k + 8'd1;
            if (o_ack) o_r <= 1'b0;
            if (reset) begin o_r <= 1'b0; o_dn <= 2'b00; end
            else o_dn <= fl_dn ? 2'b00 : o_dn | {o_done, c_done[2]};
            if (fl_busy && !fl_clr && fl_dn) begin
                fl_k <= 8'd0; o_k <= 8'd0;
`ifdef TG_BIG
                if (TILE ? 6'(fl_line) == (f_ty == size[7:4] ? {size[13:9], 1'b0} : 6'd62) : fl_line == BH - (XM ? 2 : 1) || fl_y0 + fl_line == FB_H - 1) begin
                    fl_clr <= 1'b1; clr_go <= !fl_e; clr_set <= fl_set;
`else
                if (TILE ? 6'(fl_line) == (f_ty == size[7:4] ? size[13:8] : 6'd63) : fl_line == BH - (XM ? 2 : 1) || fl_y0 + fl_line == FB_H - 1) begin
                    fl_clr <= 1'b1; clr_go <= !fl_e; clr_set <= fl_set;
`endif
                end else begin
                    fl_line <= fl_line + (XM ? 2'd2 : 2'd1); fl_req <= 1'b1; o_r <= XM != 0;
                end
            end
            if (fl_busy && fl_clr && !clr_go && !clr_busy) begin fl_busy <= 1'b0; fl_clr <= 1'b0; end

            if (TILE && te_any && !fl_busy && (XM == 0 || !fl_pend) && rs != R_END) begin
                te_r <= te_r + 5'd1; fl_busy <= 1'b1; fl_req <= 1'b1; fl_e <= 1'b1; fl_set <= !band_set;
                {f_ty, f_tx} <= te_m[te_r[3:0]]; fl_line <= 0; fl_k <= 0;
                if (XM != 0) begin o_r <= 1'b1; o_k <= 0; end
            end

            // ---------------- render ----------------
            if (c2_req && c_ack[1]) c2_req <= 1'b0;

            // stream the record into the shadow registers and capture the fields needed for
            // the band-start correction
            if (!ATTR) begin
`ifdef TG_BIG
                if (f_x) fk <= f_xl ? 6'd0 : fk + 6'd1;
                if (f_w) fk <= PAIRS ? (fk == (!LIT ? 6'd23 : full ? 6'd63 : ext ? 6'd55 : 6'd31) ? 6'd0 : fk + 6'd1) : {2'b0, fk[3:0] + 4'd1};
`else
                if (f_x) fk <= fk[2:0] == (LIT ? 3'd7 : 3'd5) ? 6'd0 : fk + 6'd1;
                if (f_w) fk <= PAIRS ? ((fe == (!LIT ? 6'd23 : full ? 6'd63 : ext ? 6'd55 : f_s ? 6'd15 : f_m ? 6'd23 : 6'd31) || (SREC && !ext && (&fk[4:0]))) ? 6'd0 : fk + 6'd1) : {2'b0, fk[3:0] + 4'd1};
`endif
                if (rs == R_IDLE) fk <= 6'd0;
                if (f_go) c2_req <= 1'b1;
            end
            if (ATTR && rs == R_FETCH && c_rd_valid[1]) begin
                fk <= fk + 6'd1;
                if (wreg(fk[4:0]) != 5'd0) begin
                    hw_we <= 1'b1; hw_addr <= wreg(fk[4:0]); hw_data <= m_rdata;
                end
            end
            if (rs == R_FETCH) rf_ahead <= 1'b0;
            if (rs == R_FETCH && c_done[1]) rs <= R_CHK;

            case (rs)
                R_IDLE: if (go_render) begin
                    go_render <= 1'b0;
                    r_p <= 4'd0; l_p <= 4'd0; drawn <= 1'b0; clr_z <= 1'b0; band <= NBB'(CORE); band_y0 <= TILE ? CB'(0) : CB'(CORE * BH); band_set <= 1'b0; band_set2 <= 1'b0; b_tx <= TX0; b_ty <= 4'd0;
                    clr_go <= 1'b1; clr_set <= 1'b0;
                    rs <= R_CLR;
                end
                R_CLR: if (!clr_go && !clr_busy) begin
                    if (PP && !clr_set) begin clr_go <= 1'b1; clr_set <= 1'b1; end
                    else begin rs <= R_GO; zclr_go <= ZSE && !TILE; end
                end
                R_TZ: if (nf != '0 || nc != '0 || hq_any) begin              // TILE: the first pair (or none) is known
                    if (nf != '0 || nc != '0 || !hq_end) begin
                        if (r_ok) begin zclr_go <= 1'b1; rs <= R_ZW; end else rs <= R_SW;
                    end else if (ep_put) r_p <= r_p + 4'd1;
                    else if (GRP != 0 && r_lst && drawn) rs <= R_END;
                    else if (te_put) begin
                        r_p <= 4'd0; te_w <= te_w + 5'(!keep); b_tx <= b_lx ? nrow(b_ty) : b_tx + TST; if (b_lx) b_ty <= b_ty + 4'd1;
`ifdef TG_BIG
                        if (b_lx) band_y0 <= band_y0 + CB'(64);        // (the setup clips by it)
`endif
                        if (b_lx && b_ly) rs <= R_DONE;
                    end
                end
                R_NEXT: rs <= R_BAND;
                R_BAND: if (rec_take) begin
                    if (!PAIRS) begin t_by0 <= n_by0[n_ct]; t_by1 <= n_by1[n_ct]; end
                    if (!skip2nd && !XM) rs <= R_CHK;
                end else if (hq_any && !(!ATTR && (nf != '0 || nc != '0 || p1_v))) begin
                    if (hq_end) begin
                        if (bp_put) begin r_p <= r_p + 4'd1; drawn <= 1'b1; rs <= R_TZ; end
                        else if (!tri_pend && !tri_go && pipe_idle && (GRP == 0 || r_lst)) rs <= R_END;
                    end else if (!ATTR) ;                       // f_go
                    else if (rf_ahead) rs <= R_FETCH;       // asked for in R_WR
                    else if (!c2_req && slot_ok && (!ATTR || (!tri_pend && !tri_go))) begin
                        // (ATTR = 0: the record goes to the constant memory and t_*, so it may come
                        // while the shadow registers still wait for the scanner)
                        fk <= 6'd0; c2_req <= 1'b1; rs <= R_FETCH;
                    end
                end
                R_FETCH: ;                       // streamed above
                R_CHK: begin
                    if (ATTR) begin t_by0 <= ye[CB-1:0]; t_by1 <= ye[2*CB-1:CB]; end    // the queue moves on
                    wk <= 4'd1; ph <= 2'd0; ek <= 2'd0; rs <= ATTR ? R_WR : PAIRS ? R_CY : R_BX;   // a hit (the y table said so)
                end
                R_CY: rs <= x_empty ? R_BAND : R_BY;
                R_BY: begin                          // (bx0_n, bx1_n: lines now)
                    t_by0 <= bx0_n[CB-1:0]; t_by1 <= bx1_n[CB-1:0];
`ifdef TG_BIG
                    rs <= (x_empty || bx0_n > $signed(17'(band_last)) || bx1_n < $signed(17'(band_y0))) ? R_BAND : R_BX;
`else
                    rs <= (x_empty || !TILE && (bx0_n > $signed(17'(band_last)) || bx1_n < $signed(17'(band_y0)))) ? R_BAND : R_BX;
`endif
                end
                R_BX: begin
                    if (!PAIRS && x_empty) rs <= R_BAND;
                    else if (!tri_pend && !tri_go) rs <= R_WR;
                end
                R_WR: if (ATTR) begin
                    hw_we <= 1'b1;
                    hw_addr <= wreg({1'b0, wk});
                    hw_data <= adj_w;
                    if (wk == 4'd7) begin
                        tri_go <= 1'b1;
                        cur_id <= cur_tri;
`ifdef TINYGPU_STATS
                        n_tri_bands <= n_tri_bands + 1;
`endif
                        rs <= R_BAND;
                    end else wk <= wk + 4'd1;
                end else begin
                    ek <= ek + 2'd1;                 // (p1 .. p2 above)
                    if (ek == 2'd2) rs <= R_BAND;
                end
                R_END: if (!fl_busy && !fl_pend) begin
                    fl_e <= 1'b0; r_p <= 4'd0; drawn <= 1'b0;
                    if (XM) fl_pend <= 1'b1; else begin fl_busy <= 1'b1; fl_req <= 1'b1; end
`ifdef TG_BIG
                    fl_set <= band_set; fl_y0 <= band_y0; f_tx <= b_tx; f_ty <= b_ty; fl_line <= 0; fl_k <= 0; o_k <= 0;
                    if (TILE ? b_lx && b_ly : 32'(band) + CORES > 32'(lastb)) rs <= R_DONE;
                    else begin
                        band <= band + NBB'(CORES);
                        band_y0 <= !TILE ? band_y0 + CB'(CORES * BH) : b_lx ? band_y0 + CB'(64) : band_y0;
                        b_tx <= b_lx ? nrow(b_ty) : b_tx + TST; if (b_lx) b_ty <= b_ty + 4'd1;
                        if (PP) begin band_set <= !band_set; band_set2 <= !band_set; rs <= R_GO; zclr_go <= ZSE; end
`else
                    fl_set <= band_set; fl_y0 <= band_y0; f_tx <= b_tx; f_ty <= b_ty; fl_line <= 0; fl_k <= 0; o_k <= 0;
                    if (TILE ? b_lx && b_ly : 32'(band) + CORES > 32'(lastb)) rs <= R_DONE;
                    else begin
                        band <= band + NBB'(CORES); band_y0 <= band_y0 + CB'(CORES * BH);
                        b_tx <= b_lx ? nrow(b_ty) : b_tx + TST; if (b_lx) b_ty <= b_ty + 4'd1;
                        if (PP) begin band_set <= !band_set; band_set2 <= !band_set; rs <= R_GO; zclr_go <= ZSE && !TILE; end
`endif
                        else rs <= R_WAITNOPP;
                    end
                end
                R_WAITNOPP: if (!fl_busy && !fl_req) rs <= R_NEXT;
                R_ZW: if (!zclr_go && !zclr_busy) rs <= keep && !(GRP != 0 && drawn) ? R_LD : R_NEXT;
                R_SW: if (sw_done) begin l_p <= r_p; rs <= drawn && pt_z[r_p] ? R_ZC : R_ZW; end
                R_ZC: if (!fl_busy && !fl_pend) begin clr_go <= 1'b1; clr_set <= band_set; clr_z <= 1'b1; rs <= R_ZD; end       // (the clear is not needed for the other set then)
                R_ZD: if (!clr_go && !clr_busy) begin clr_z <= 1'b0; rs <= R_NEXT; end
                R_LD: if (ld_end) rs <= R_NEXT;
                R_DONE: if (!fl_busy && !fl_req && !fl_pend && !(TILE && te_any)) rs <= R_IDLE;
                default: rs <= R_IDLE;
            endcase
        end
    end
endmodule
