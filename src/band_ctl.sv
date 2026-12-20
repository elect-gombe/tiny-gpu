`default_nettype none
`timescale 1ns/1ns

// BAND CONTROL: binning, band-by-band rendering and write-out of finished bands (raster.sv
// with BAND = 1). Only a band of BH lines of colour and Z is in BSRAM; the frame is in SDRAM.
//
// Bin phase (host CMD bit 0 after writing a triangle's setup):
// > The triangle's setup goes to SDRAM as a 24-word record at RBASE + id * 32
//   (word 0 id, 1 bbox y, 2..4 E at (x0, y0), 5..7 Z U V there; 8 bbox x, 9..11 E per x,
//   12..14 E per y; 16..18 Z U V per x, 19..21 per y; the rest unused), and its id goes into
//   the bin of the band holding its first line. Bins collect 16 ids in BSRAM, then go to SDRAM
//   as one burst (bin of band b at BBASE + b * 2048 words). Ids count up from 0 in submission
//   order; CMD bit 2 starts a new frame (ids and bins back to empty).
// Render phase (CMD bit 3):
// > Bands top to bottom. A band draws, in id order, the merge of two lists: its bin (the
//   triangles starting in it) and the active list (triangles carried over from the band above,
//   8 words each: word 0 id, 1 bbox y from this band's first line, 2..7 the edge and attribute
//   values at the first pixel of that line). The raster unit stops a triangle at the band's
//   last line and, if it goes on, hands back such an entry (carry), which goes to the active
//   list of the next band (two lists in SDRAM at ABASE, by band parity). So every triangle is
//   set up once and each band only sees the triangles that touch it.
// > To load a triangle into the scanner's shadow registers: from the bin, the whole record
//   (3 bursts); from the active list, the entry (kept from the look-ahead) plus words 8..23 of
//   the record (2 bursts).
// > A finished band is written to the frame (FBBASE + y * 256 words, 2 pixels a word) and its
//   buffers cleared. With PP the raster unit has two band buffers and draws the next band
//   while the last one is written out.
module band_ctl #(
    parameter CB = 10,              // coordinate bits
    parameter BHB = 3,              // log2 band height
    parameter FB_W = 320,
    parameter FB_H = 240,
    parameter PP = 1,
    parameter EW = 28,
    parameter ATTR = 1              // 0: no attribute words; record words 16..31 are the triangle's
                                    // constants (CDATA, register 12), 4 bursts a record
) (
    input wire clk,
    input wire reset,

    input wire [20:0] fb_base,
    input wire [20:0] r_base,
    input wire [20:0] b_base,
    input wire [20:0] a_base,
    input wire cmd_bin,
    input wire cmd_frame,
    input wire cmd_render,
    output wire bin_busy,           // the shadow registers are being written to SDRAM
    output wire render_busy,

    // the raster unit's shadow registers
    output wire [4:0] h_k,                       // record word to read (word 0 unused) ...
    input wire [31:0] h_rword,                   // ... the record view of them
    input wire [CB-1:0] h_by0,
    output reg hw_we,                            // write h register hw_addr (render phase)
    output reg [4:0] hw_addr,
    output reg [31:0] hw_data,
    output reg [15:0] cur_id,                    // id of the triangle in the shadow registers
    output reg tri_go,                           // like the host's CMD draw
    input wire tri_pend,
    input wire pipe_idle,                        // scanner, warps and ROP have nothing left

    output reg [CB-1:0] band_y0,
    output reg band_set,                         // band buffer being drawn (PP)

    // carry entries from the scanner
    input wire cf_valid,
    output wire [2:0] cf_k,                      // word of the oldest entry to read
    input wire [31:0] cf_rword,
    output reg cf_pop,

    // band buffers: write-out read port (data a cycle after the address) and clear
    output reg fl_set,
    output reg [BHB-1:0] fl_line,
    output reg [7:0] fl_k,
    input wire [31:0] fl_rdata,
    output reg clr_go,
    output reg clr_set,
    input wire clr_busy,

    // SDRAM client port
    output wire m_req,
    output wire m_we,
    output wire [20:0] m_addr,
    output wire [5:0] m_nb,
    input wire m_ack,
    input wire m_wr_next,
    output wire [31:0] m_wdata,
    input wire m_rd_valid,
    input wire [31:0] m_rdata,
    input wire m_done,

    (* keep *) output reg [31:0] n_tri_bands,    // statistics: triangle loads, carries
    (* keep *) output reg [31:0] n_carry
);
    localparam BH = 1 << BHB;
    localparam NB = (FB_H + BH - 1) / BH;
    localparam NBB = $clog2(NB + 1);
    localparam FWB = FB_W / 16;                  // bursts per line
    localparam ACAP = 21'h20000;                 // words per active list

    // ------------------------------------------------------------------
    // SDRAM clients: 0 carry write, 1 render fetch, 2 write-out, 3 bin writes
    // ------------------------------------------------------------------
    reg [3:0] c_req, c_we;
    reg [20:0] c_addr [3:0];
    reg [5:0] c_nb [3:0];
    reg [31:0] c_wdata [3:0];
    wire [3:0] c_ack, c_wr_next, c_rd_valid, c_done;
    sd_arb #(.N(4)) arb (.clk(clk), .reset(reset), .c_req(c_req), .c_we(c_we), .c_wide(4'b0000), .m_wide(), .c_addr(c_addr), .c_nb(c_nb),
        .c_wdata(c_wdata), .c_ack(c_ack), .c_wr_next(c_wr_next), .c_rd_valid(c_rd_valid), .c_done(c_done),
        .m_req(m_req), .m_we(m_we), .m_addr(m_addr), .m_nb(m_nb), .m_wdata(m_wdata), .m_ack(m_ack),
        .m_wr_next(m_wr_next), .m_rd_valid(m_rd_valid), .m_done(m_done));

    // ------------------------------------------------------------------
    // bins
    // ------------------------------------------------------------------
    reg [15:0] next_id;
    reg [12:0] bcount [0:NB-1];                  // ids in each bin (LUT RAM: one write port)
    (* no_rw_check *) reg [15:0] binbuf [0:(1 << (NBB + 4)) - 1];   // the open chunk of each bin
    reg [NBB+3:0] bb_wa, bb_ra;
    reg [15:0] bb_wd, bb_rd;
    reg bb_we;
    always @(posedge clk) begin
        if (bb_we) binbuf[bb_wa] <= bb_wd;
        bb_rd <= binbuf[bb_ra];
    end
    // chunk staging (bin write-out, render read-in): ids 2k and 2k + 1 of a chunk in LUT RAM
    reg [15:0] stg_lo [0:7], stg_hi [0:7];

    localparam B_IDLE = 3'd0, B_REC = 3'd1, B_CRD = 3'd2, B_CWR = 3'd3, B_ZERO = 3'd4, B_ALL = 3'd5;
    reg [2:0] bs;
    reg [NBB-1:0] bb;                            // band being binned / flushed
    reg [12:0] bcnt;                             // its count before this triangle
    reg [4:0] bk;                                // record word / chunk entry counter
    reg [4:0] rk;
    reg all_mode;                                // B_ALL: writing the open chunks before rendering
    reg go_render;

    wire [NBB-1:0] band_of_y0 = ((h_by0 >> BHB) > NB - 1) ? NB - 1 : (h_by0 >> BHB);
    assign bin_busy = (bs != B_IDLE);
    wire bc_we = !reset && ((bs == B_IDLE && !cmd_frame && cmd_bin) || bs == B_ZERO);
    wire [NBB-1:0] bc_wa = (bs == B_ZERO) ? bb : band_of_y0;
    wire [12:0] bc_wd = (bs == B_ZERO) ? 13'd0 : bcount[band_of_y0] + 1'b1;
    always @(posedge clk) if (bc_we) bcount[bc_wa] <= bc_wd;

    // ------------------------------------------------------------------
    // render state
    // ------------------------------------------------------------------
    localparam R_IDLE = 3'd0, R_CLR = 3'd1, R_BAND = 3'd2, R_END = 3'd3, R_NEXT = 3'd4, R_DONE = 3'd5;
    reg [2:0] rs;
    reg [NBB-1:0] band;
    reg [12:0] nN, nI;                           // bin ids in this band, taken so far
    reg [15:0] nA, aI;                           // active entries, taken so far
    reg [15:0] acnt_next;                        // entries written for the next band
    reg [4:0] stg_n;                             // ids in the staging buffer
    reg [3:0] stg_p;                             // next id there
    reg [12:0] chunk_next;                       // next chunk of the bin to read
    reg [31:0] ahd [0:7];                        // active list head (LUT RAM)
    reg [15:0] ahd_id;                           // its word 0
    reg ahd_v;
    // fetch (client 1)
    localparam F_NONE = 2'd0, F_CHUNK = 2'd1, F_AENT = 2'd2, F_REC = 2'd3;
    reg [1:0] ft;                                // fetch in flight
    reg [4:0] fk;                                // word of it
    reg f_fromA;                                 // F_REC loads an active entry's triangle
    reg [15:0] f_id;
    reg copying;                                 // copying ahd into the shadow registers
    reg [2:0] cpk;
    reg loading;                                 // a triangle is being put into the shadow registers
    wire n_have = (stg_n != 0);
    wire [15:0] n_id = stg_p[0] ? stg_hi[stg_p[3:1]] : stg_lo[stg_p[3:1]];
    wire n_more = (nI != nN);
    wire a_more = (aI != nA);
    wire n_known = n_have || !n_more;
    wire a_known = ahd_v || !a_more;
    wire take_a = ahd_v && (!n_have || ahd_id < n_id);
    wire take_n = n_have && !take_a;
    wire band_empty = !n_more && !a_more && !ahd_v && !n_have;

    // staging and active-head write ports (bin phase and render phase never overlap)
    wire chunk_in = c_rd_valid[1] && ft == F_CHUNK;
    wire crd_in = bs == B_CRD && bk >= 5'd2 && bk <= 5'd17;
    wire [4:0] crd_e = bk - 5'd2;
    always @(posedge clk) begin
        if (chunk_in || (crd_in && !crd_e[0])) stg_lo[chunk_in ? fk[2:0] : crd_e[3:1]] <= chunk_in ? m_rdata[15:0] : bb_rd;
        if (chunk_in || (crd_in && crd_e[0])) stg_hi[chunk_in ? fk[2:0] : crd_e[3:1]] <= chunk_in ? m_rdata[31:16] : bb_rd;
        if (c_rd_valid[1] && ft == F_AENT) ahd[fk[2:0]] <= m_rdata;
    end

    // write-out (client 2)
    reg fl_busy, fl_req;
    reg [CB-1:0] fl_y0;
    reg fl_clr;                                  // clearing after the write-out
    reg [5:0] fl_bursts;

    // record word -> shadow register (address 0: none)
    function automatic [4:0] wreg(input [4:0] k);
        if (!ATTR) begin
            case (k)
                5'd1: wreg = 5'd25;
                5'd2: wreg = 5'd3;  5'd3: wreg = 5'd4;  5'd4: wreg = 5'd5;
                5'd8: wreg = 5'd2;
                5'd9: wreg = 5'd6;  5'd10: wreg = 5'd7; 5'd11: wreg = 5'd8;
                5'd12: wreg = 5'd9; 5'd13: wreg = 5'd10; 5'd14: wreg = 5'd11;
                default: wreg = (k >= 5'd16) ? 5'd12 : 5'd0;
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

    assign render_busy = (rs != R_IDLE) || go_render || (bs == B_ALL);

    // client requests (combinational from state)
    reg [31:0] c3_wd;
    reg cw_busy;                                 // carry writer
    reg [2:0] cwk;
    always @(*) begin
        // 0: carry entry to the next band's active list
        c_req[0] = cf_valid && !cw_busy && !cf_pop;
        c_we[0] = 1'b1;
        c_addr[0] = a_base + (band[0] ? 21'd0 : ACAP) + {acnt_next[13:0], 3'b000};
        c_nb[0] = 6'd1;
        // 2: write-out of a band line
        c_req[2] = fl_req;
        c_we[2] = 1'b1;
        c_addr[2] = fb_base + {fl_y0 + fl_line, 8'd0};
        c_nb[2] = FWB[5:0];
        c_wdata[2] = fl_rdata;
        // 3: bin phase: record (B_REC) or chunk (B_CWR)
        c_we[3] = 1'b1;
        c_addr[3] = (bs == B_REC) ? (r_base + {next_id, 5'd0}) : (b_base + {bb, 11'd0} + {bcnt[12:4], 3'b000});
        c_nb[3] = (bs == B_REC) ? (ATTR ? 6'd3 : 6'd4) : 6'd1;
        c_wdata[3] = c3_wd;
    end
    always @(posedge clk)
        if (c_wr_next[3]) c3_wd <= (bs == B_REC) ? ((rk == 5'd0) ? {16'd0, next_id} : h_rword) : {stg_hi[rk[2:0]], stg_lo[rk[2:0]]};
    reg [31:0] cw_wd;
    assign h_k = rk;
    assign cf_k = cwk;
    always @(*) c_wdata[0] = cw_wd;
    reg c3_req;
    always @(*) c_req[3] = c3_req;
    // 1: fetch
    reg c2_req;
    reg [20:0] c2_addr;
    reg [5:0] c2_nb;
    always @(*) begin
        c_req[1] = c2_req; c_we[1] = 1'b0; c_addr[1] = c2_addr; c_nb[1] = c2_nb; c_wdata[1] = 32'd0;
    end

    always @(posedge clk) begin
        bb_we <= 1'b0;
        tri_go <= 1'b0;
        hw_we <= 1'b0;
        cf_pop <= 1'b0;
        clr_go <= 1'b0;
        if (reset) begin
            bs <= B_IDLE; rs <= R_IDLE; next_id <= 16'd0; go_render <= 1'b0;
            c3_req <= 1'b0; c2_req <= 1'b0; fl_req <= 1'b0; fl_busy <= 1'b0; fl_clr <= 1'b0;
            cw_busy <= 1'b0; ft <= F_NONE; copying <= 1'b0; loading <= 1'b0;
            band_set <= 1'b0; band <= 0; band_y0 <= 0;
            n_tri_bands <= 0; n_carry <= 0;
            bk <= 5'd0; bb <= 0;
            bs <= B_ZERO;
        end else begin
            // ---------------- bin phase ----------------
            case (bs)
                B_IDLE: begin
                    if (cmd_frame) begin bs <= B_ZERO; bb <= 0; next_id <= 16'd0; end
                    else if (cmd_bin) begin
                        bb <= band_of_y0;
                        bcnt <= bcount[band_of_y0];
                        bb_we <= 1'b1; bb_wa <= {band_of_y0, bcount[band_of_y0][3:0]}; bb_wd <= next_id;
                        c3_req <= 1'b1; rk <= 5'd0;
                        bs <= B_REC;
                    end else if (cmd_render) begin
                        bs <= B_ALL; bb <= 0;
                    end
                end
                B_REC: begin
                    if (c_ack[3]) c3_req <= 1'b0;
                    if (c_wr_next[3]) rk <= rk + 5'd1;
                    if (c_done[3]) begin
                        next_id <= next_id + 16'd1;
                        if (bcnt[3:0] == 4'hF) begin bs <= B_CRD; bk <= 5'd0; all_mode <= 1'b0; end
                        else bs <= B_IDLE;
                    end
                end
                B_CRD: begin
                    // read the 16 ids of chunk bb into the staging buffer (one a cycle)
                    bb_ra <= {bb, bk[3:0]};
                    bk <= bk + 5'd1;
                    // entry e comes out of the BSRAM when bk = e + 2
                    if (bk >= 5'd2) begin
                    end
                    if (bk == 5'd17) begin bs <= B_CWR; c3_req <= 1'b1; rk <= 5'd0; end
                end
                B_CWR: begin
                    if (c_ack[3]) c3_req <= 1'b0;
                    if (c_wr_next[3]) rk <= rk + 5'd1;
                    if (c_done[3]) begin
                        if (all_mode) begin bs <= B_ALL; bb <= bb + 1'b1; end
                        else bs <= B_IDLE;
                    end
                end
                B_ZERO: begin
                    bb <= bb + 1'b1;
                    if (bb == NB - 1) bs <= B_IDLE;
                end
                B_ALL: begin
                    // write out every bin's open chunk, then render
                    if ({1'b0, bb} == NB) begin bs <= B_IDLE; go_render <= 1'b1; end
                    else if (bcount[bb][3:0] != 4'd0) begin
                        bcnt <= bcount[bb]; bs <= B_CRD; bk <= 5'd0; all_mode <= 1'b1;
                    end else bb <= bb + 1'b1;
                end
                default: bs <= B_IDLE;
            endcase

            // ---------------- carry writer (client 0) ----------------
            if (c_ack[0]) begin cw_busy <= 1'b1; cwk <= 3'd0; end
            if (cw_busy && c_wr_next[0]) begin cw_wd <= cf_rword; cwk <= cwk + 3'd1; end
            if (cw_busy && c_done[0]) begin cw_busy <= 1'b0; cf_pop <= 1'b1; acnt_next <= acnt_next + 16'd1; n_carry <= n_carry + 1; end

            // ---------------- write-out (client 2) ----------------
            if (fl_req && c_ack[2]) fl_req <= 1'b0;
            if (c_wr_next[2]) fl_k <= fl_k + 8'd1;
            if (fl_busy && !fl_clr && c_done[2]) begin
                fl_k <= 8'd0;
                if (fl_line == BH - 1 || fl_y0 + fl_line == FB_H - 1) begin
                    fl_clr <= 1'b1; clr_go <= 1'b1; clr_set <= fl_set;
                end else begin
                    fl_line <= fl_line + 1'b1; fl_req <= 1'b1;
                end
            end
            if (fl_busy && fl_clr && !clr_go && !clr_busy) begin fl_busy <= 1'b0; fl_clr <= 1'b0; end

            // ---------------- render ----------------
            // fetch completion
            if (c2_req && c_ack[1]) c2_req <= 1'b0;
            if (c_rd_valid[1]) begin
                fk <= fk + 5'd1;
                case (ft)
                    F_AENT: if (fk == 5'd0) ahd_id <= m_rdata[15:0];
                    F_REC: begin
                        // record words straight into the shadow registers
                        if (wreg(fk + (f_fromA ? 5'd8 : 5'd0)) != 5'd0) begin
                            hw_we <= 1'b1; hw_addr <= wreg(fk + (f_fromA ? 5'd8 : 5'd0)); hw_data <= m_rdata;
                        end
                    end
                    default: ;
                endcase
            end
            if (c_done[1]) begin
                case (ft)
                    F_CHUNK: begin stg_n <= ((nN - nI) > 13'd16) ? 5'd16 : (nN - nI); stg_p <= 4'd0; chunk_next <= chunk_next + 1'b1; end
                    F_AENT: ahd_v <= 1'b1;
                    F_REC: begin
                        loading <= 1'b0;
                        tri_go <= 1'b1;
                        cur_id <= f_id;
                        n_tri_bands <= n_tri_bands + 1;
                    end
                    default: ;
                endcase
                ft <= F_NONE;
            end
            // active entry -> shadow registers (words 1..7)
            if (copying) begin
                if (wreg({2'b00, cpk}) != 5'd0) begin hw_we <= 1'b1; hw_addr <= wreg({2'b00, cpk}); hw_data <= ahd[cpk]; end
                cpk <= cpk + 3'd1;
                if (cpk == 3'd7) begin
                    copying <= 1'b0;
                    // then words 8..23 of its record
                    ft <= F_REC; fk <= 5'd0; f_fromA <= 1'b1;
                    c2_req <= 1'b1; c2_addr <= r_base + {f_id, 5'd8}; c2_nb <= ATTR ? 6'd2 : 6'd3;
                end
            end

            case (rs)
                R_IDLE: if (go_render) begin
                    go_render <= 1'b0;
                    band <= 0; band_y0 <= 0; band_set <= 1'b0;
                    acnt_next <= 16'd0; nA <= 16'd0;
                    clr_go <= 1'b1; clr_set <= 1'b0;
                    rs <= R_CLR;
                end
                R_CLR: if (!clr_go && !clr_busy) begin
                    if (PP && !clr_set) begin clr_go <= 1'b1; clr_set <= 1'b1; end
                    else rs <= R_NEXT;
                end
                R_NEXT: begin
                    // start band `band`
                    nN <= bcount[band]; nI <= 13'd0;
                    aI <= 16'd0;
                    stg_n <= 5'd0; stg_p <= 4'd0; chunk_next <= 13'd0;
                    ahd_v <= 1'b0;
                    rs <= R_BAND;
                end
                R_BAND: begin
                    if (ft == F_NONE && !c2_req && !copying && !loading) begin
                        if (!tri_pend && !tri_go && n_known && a_known && (take_a || take_n)) begin
                            // load the next triangle in id order
                            loading <= 1'b1;
                            if (take_a) begin
                                f_id <= ahd_id;
                                ahd_v <= 1'b0; aI <= aI + 16'd1;
                                copying <= 1'b1; cpk <= 3'd1;
                            end else begin
                                f_id <= n_id;
                                stg_p <= stg_p + 4'd1; stg_n <= stg_n - 5'd1; nI <= nI + 13'd1;
                                ft <= F_REC; fk <= 5'd0; f_fromA <= 1'b0;
                                c2_req <= 1'b1; c2_addr <= r_base + {n_id, 5'd0}; c2_nb <= ATTR ? 6'd3 : 6'd4;
                            end
                        end else if (!ahd_v && a_more) begin
                            ft <= F_AENT; fk <= 5'd0;
                            c2_req <= 1'b1; c2_addr <= a_base + (band[0] ? ACAP : 21'd0) + {aI[13:0], 3'b000}; c2_nb <= 6'd1;
                        end else if (!n_have && n_more) begin
                            ft <= F_CHUNK; fk <= 5'd0;
                            c2_req <= 1'b1; c2_addr <= b_base + {band, 11'd0} + {chunk_next[8:0], 3'b000}; c2_nb <= 6'd1;
                        end else if (band_empty && !tri_pend && !tri_go && pipe_idle && !cf_valid && !cw_busy) begin
                            rs <= R_END;
                        end
                    end
                end
                R_END: if (!fl_busy) begin
                    // hand the band to the write-out
                    fl_busy <= 1'b1; fl_req <= 1'b1; fl_set <= band_set; fl_y0 <= band_y0; fl_line <= 0; fl_k <= 8'd0;
                    if ({1'b0, band} == NB - 1) rs <= R_DONE;
                    else begin
                        band <= band + 1'b1; band_y0 <= band_y0 + BH;
                        nA <= acnt_next; acnt_next <= 16'd0;
                        if (PP) begin band_set <= !band_set; rs <= R_NEXT; end
                        else rs <= R_DONE + 3'd1;          // wait for the write-out first
                    end
                end
                R_DONE: if (!fl_busy && !fl_req) rs <= R_IDLE;
                default: if (!fl_busy && !fl_req) rs <= R_NEXT;   // no PP: band buffer free again
            endcase
        end
    end
endmodule
