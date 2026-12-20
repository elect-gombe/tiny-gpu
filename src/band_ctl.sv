`default_nettype none
`timescale 1ns/1ns

// BAND CONTROL (flat scan): band-by-band rendering and write-out of finished bands
// (raster.sv with BAND = 1). Only a band of BH lines of colour and Z is in BSRAM; the frame
// is in SDRAM.
//
// There are no bins, no active lists and no scanner carry: at the start of every band the
// renderer walks all submitted triangle records (ids 0..next_id-1) and keeps those whose
// bbox y range overlaps the band.  The record of a hit is loaded into the scanner's shadow
// registers, with its E/A start values advanced (multiplied by the dy to the band start)
// and its y bounds clipped to the band.  This trades the bin/active-list/carry bookkeeping
// for one bbox-y test per (triangle, band).
//
// Submit (CMD bit 0 after writing a triangle's setup): the setup goes to SDRAM as a 24-word
// record at RBASE + id * 32 (same layout as before: word 0 id, 1 bbox y, 2..4 E at (x0,y0),
// 5..7 Z U V there, 8 bbox x, 9..11 E per x, 12..14 E per y, 16..18 Z U V per x,
// 19..21 Z U V per y).  Ids count up from 0 in submission order; CMD bit 2 starts a new frame
// (ids back to empty).  Render (CMD bit 3): bands top to bottom; a finished band is written
// to the frame (FBBASE + y * 256 words, 2 pixels a word) and its buffers cleared.  With PP
// the raster unit has two band buffers and draws the next band while the last one is written
// out.
module band_ctl #(
    parameter CB = 10,              // coordinate bits
    parameter BHB = 3,              // log2 band height
    parameter FB_W = 320,
    parameter FB_H = 240,
    parameter PP = 1,
    parameter EW = 28
) (
    input wire clk,
    input wire reset,

    input wire [20:0] fb_base,
    input wire [20:0] r_base,
    input wire [20:0] b_base,       // unused (kept for the host register map)
    input wire [20:0] a_base,       // unused
    input wire cmd_bin,
    input wire cmd_frame,
    input wire cmd_render,
    output wire bin_busy,           // the shadow registers are being written to SDRAM
    output wire render_busy,

    // the raster unit's record copy (word 0 is supplied here, padded words are 0)
    input wire [31:0] rec_word,
    output wire [4:0] rec_addr,                  // record word being serialised (rk)
    input wire [CB-1:0] h_by0,                   // unused (kept for the old interface)
    output reg hw_we,                            // write h register hw_addr (render phase)
    output reg [4:0] hw_addr,
    output reg [31:0] hw_data,
    output reg [15:0] cur_id,                    // id of the triangle in the shadow registers
    output reg tri_go,                           // like the host's CMD draw
    input wire tri_pend,
    input wire pipe_idle,                        // scanner, warps and ROP have nothing left

    output reg [CB-1:0] band_y0,
    output reg band_set,                         // band buffer being drawn (PP)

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

    (* keep *) output reg [31:0] n_tri_bands,    // statistics: triangle-band loads
    (* keep *) output reg [31:0] n_carry         // statistics: always 0 now
);
    localparam BH = 1 << BHB;
    localparam NB = (FB_H + BH - 1) / BH;
    localparam NBB = $clog2(NB + 1);
    localparam FWB = FB_W / 16;                  // bursts per line

    // ------------------------------------------------------------------
    // SDRAM clients: 0 unused (old carry write), 1 record fetch, 2 write-out, 3 record write
    // ------------------------------------------------------------------
    reg [3:0] c_req, c_we;
    reg [20:0] c_addr [3:0];
    reg [5:0] c_nb [3:0];
    reg [31:0] c_wdata [3:0];
    wire [3:0] c_ack, c_wr_next, c_rd_valid, c_done;
    // client 0 (the old carry writer) is gone: only clients 1..3 exist
    wire [2:0] a_req, a_we, a_ack, a_wr_next, a_rd_valid, a_done;
    wire [20:0] a_addr [2:0];
    wire [5:0] a_nb [2:0];
    wire [31:0] a_wdata [2:0];
    assign a_req = c_req[3:1];
    assign a_we = c_we[3:1];
    for (genvar ak = 0; ak < 3; ak = ak + 1) begin : amap
        assign a_addr[ak] = c_addr[ak + 1];
        assign a_nb[ak] = c_nb[ak + 1];
        assign a_wdata[ak] = c_wdata[ak + 1];
    end
    assign c_ack[0] = 1'b0; assign c_ack[3:1] = a_ack;
    assign c_wr_next[0] = 1'b0; assign c_wr_next[3:1] = a_wr_next;
    assign c_rd_valid[0] = 1'b0; assign c_rd_valid[3:1] = a_rd_valid;
    assign c_done[0] = 1'b0; assign c_done[3:1] = a_done;
    sd_arb #(.N(3)) arb (.clk(clk), .reset(reset), .c_req(a_req), .c_we(a_we), .c_addr(a_addr), .c_nb(a_nb),
        .c_wdata(a_wdata), .c_ack(a_ack), .c_wr_next(a_wr_next), .c_rd_valid(a_rd_valid), .c_done(a_done),
        .m_req(m_req), .m_we(m_we), .m_addr(m_addr), .m_nb(m_nb), .m_wdata(m_wdata), .m_ack(m_ack),
        .m_wr_next(m_wr_next), .m_rd_valid(m_rd_valid), .m_done(m_done));

    // ------------------------------------------------------------------
    // submit phase: serialise the shadow record to SDRAM (no bins)
    // ------------------------------------------------------------------
    reg [15:0] next_id;
    localparam B_IDLE = 1'b0, B_REC = 1'b1;
    reg bs;
    reg [4:0] rk;
    assign rec_addr = rk;
    reg c3_req;
    reg [31:0] c3_wd;
    assign bin_busy = (bs != B_IDLE);

    // write-out (client 2)
    reg fl_busy, fl_req;
    reg [CB-1:0] fl_y0;
    reg fl_clr;

    always @(*) begin
        c_req[0] = 1'b0; c_we[0] = 1'b0; c_addr[0] = 21'd0; c_nb[0] = 6'd1; c_wdata[0] = 32'd0;
        // 2: write-out of a band line
        c_req[2] = fl_req;
        c_we[2] = 1'b1;
        c_addr[2] = fb_base + {fl_y0 + fl_line, 8'd0};
        c_nb[2] = FWB[5:0];
        c_wdata[2] = fl_rdata;
        // 3: submit phase: record
        c_req[3] = c3_req;
        c_we[3] = 1'b1;
        c_addr[3] = r_base + {next_id, 5'd0};
        c_nb[3] = 6'd3;
        c_wdata[3] = c3_wd;
    end
    always @(posedge clk)
        if (c_wr_next[3]) c3_wd <= (rk == 5'd0) ? {16'd0, next_id} :
                                  ((rk == 5'd15 || rk == 5'd22 || rk == 5'd23) ? 32'd0 : rec_word);

    // 1: record fetch
    reg c2_req;
    reg [20:0] c2_addr;
    reg [5:0] c2_nb;
    always @(*) begin
        c_req[1] = c2_req; c_we[1] = 1'b0; c_addr[1] = c2_addr; c_nb[1] = c2_nb; c_wdata[1] = 32'd0;
    end

    // record word -> shadow register (address 0: none)
    function automatic [4:0] wreg(input [4:0] k);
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
    localparam R_IDLE = 4'd0, R_CLR = 4'd1, R_BAND = 4'd2, R_FETCH = 4'd3,
               R_CHK = 4'd4, R_WR = 4'd5, R_END = 4'd6, R_NEXT = 4'd7, R_DONE = 4'd8,
               R_WAITNOPP = 4'd9;
    reg [3:0] rs;
    reg [NBB-1:0] band;
    reg go_render;
    reg [15:0] cur_tri;                         // record id being examined this band
    reg [4:0] fk;                              // record word (fetch)
    reg [2:0] wk;                              // word 1..7 (corrected fields to write back)

    // fields captured from the current record
    reg [CB-1:0] t_by0, t_by1;
    reg signed [EW-1:0] t_e0 [0:2];
    reg signed [EW-1:0] t_edy [0:2];
    reg [31:0] t_a0 [0:2];
    reg [31:0] t_ady [0:2];

    wire [CB:0] band_last = {1'b0, band_y0} + (1 << BHB) - 1;
    wire rec_hit = ({1'b0, t_by0} <= band_last) && ({1'b0, t_by1} >= band_y0);
    wire [CB-1:0] shift = (band_y0 > t_by0) ? (band_y0 - t_by0) : {CB{1'b0}};
    wire [CB-1:0] new_by0 = (band_y0 > t_by0) ? band_y0 : t_by0;
    wire [CB-1:0] new_by1 = ({1'b0, t_by1} > band_last) ? band_last[CB-1:0] : t_by1;

    wire signed [EW-1:0] new_e0 [0:2];
    wire [31:0] new_a0 [0:2];
    genvar gi;
    generate
        for (gi = 0; gi < 3; gi = gi + 1) begin : adj
            // the low EW bits of the edge and the low 32 bits of an attribute are what the
            // scanner uses; low bits of a product are unaffected by the product's high bits
            assign new_e0[gi] = t_e0[gi] + t_edy[gi] * $signed({1'b0, shift});
            assign new_a0[gi] = t_a0[gi] + t_ady[gi] * shift;
        end
    endgenerate

    // corrected words 1..7 which are written back over the streamed record
    reg [31:0] adj_w;
    always @(*) begin
        case (wk)
            3'd1: adj_w = {{(16-CB){1'b0}}, new_by1, {(16-CB){1'b0}}, new_by0};
            3'd2: adj_w = {{(32-EW){new_e0[0][EW-1]}}, new_e0[0]};
            3'd3: adj_w = {{(32-EW){new_e0[1][EW-1]}}, new_e0[1]};
            3'd4: adj_w = {{(32-EW){new_e0[2][EW-1]}}, new_e0[2]};
            3'd5: adj_w = new_a0[0];
            3'd6: adj_w = new_a0[1];
            3'd7: adj_w = new_a0[2];
            default: adj_w = 32'd0;
        endcase
    end

    assign render_busy = (rs != R_IDLE) || go_render;

    always @(posedge clk) begin
        tri_go <= 1'b0;
        hw_we <= 1'b0;
        clr_go <= 1'b0;
        if (reset) begin
            bs <= B_IDLE; rs <= R_IDLE; next_id <= 16'd0; go_render <= 1'b0;
            c3_req <= 1'b0; c2_req <= 1'b0; fl_req <= 1'b0; fl_busy <= 1'b0; fl_clr <= 1'b0;
            band_set <= 1'b0; band <= 0; band_y0 <= 0;
            n_tri_bands <= 0; n_carry <= 0;
            rk <= 5'd0; fk <= 5'd0; wk <= 3'd0; cur_tri <= 16'd0;
        end else begin
            // ---------------- submit phase: one record per cmd_bin ----------------
            case (bs)
                B_IDLE: begin
                    if (cmd_frame) next_id <= 16'd0;
                    else if (cmd_bin) begin
                        c3_req <= 1'b1; rk <= 5'd0; bs <= B_REC;
                    end else if (cmd_render) go_render <= 1'b1;
                end
                B_REC: begin
                    if (c_ack[3]) c3_req <= 1'b0;
                    if (c_wr_next[3]) rk <= rk + 5'd1;
                    if (c_done[3]) begin
                        next_id <= next_id + 16'd1;
                        bs <= B_IDLE;
                    end
                end
                default: bs <= B_IDLE;
            endcase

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
            if (c2_req && c_ack[1]) c2_req <= 1'b0;

            // stream the record into the shadow registers and capture the fields needed for
            // the band-start correction
            if (rs == R_FETCH && c_rd_valid[1]) begin
                fk <= fk + 5'd1;
                if (wreg(fk) != 5'd0) begin
                    hw_we <= 1'b1; hw_addr <= wreg(fk); hw_data <= m_rdata;
                end
                case (fk)
                    5'd1: begin t_by0 <= m_rdata[CB-1:0]; t_by1 <= m_rdata[16+CB-1:16]; end
                    5'd2: t_e0[0] <= m_rdata[EW-1:0];
                    5'd3: t_e0[1] <= m_rdata[EW-1:0];
                    5'd4: t_e0[2] <= m_rdata[EW-1:0];
                    5'd5: t_a0[0] <= m_rdata;
                    5'd6: t_a0[1] <= m_rdata;
                    5'd7: t_a0[2] <= m_rdata;
                    5'd12: t_edy[0] <= m_rdata[EW-1:0];
                    5'd13: t_edy[1] <= m_rdata[EW-1:0];
                    5'd14: t_edy[2] <= m_rdata[EW-1:0];
                    5'd19: t_ady[0] <= m_rdata;
                    5'd20: t_ady[1] <= m_rdata;
                    5'd21: t_ady[2] <= m_rdata;
                    default: ;
                endcase
            end
            if (rs == R_FETCH && c_done[1]) rs <= R_CHK;

            case (rs)
                R_IDLE: if (go_render) begin
                    go_render <= 1'b0;
                    band <= 0; band_y0 <= 0; band_set <= 1'b0;
                    clr_go <= 1'b1; clr_set <= 1'b0;
                    rs <= R_CLR;
                end
                R_CLR: if (!clr_go && !clr_busy) begin
                    if (PP && !clr_set) begin clr_go <= 1'b1; clr_set <= 1'b1; end
                    else rs <= R_NEXT;
                end
                R_NEXT: begin
                    cur_tri <= 16'd0;
                    rs <= R_BAND;
                end
                R_BAND: begin
                    if (cur_tri == next_id) begin
                        if (!tri_pend && !tri_go && pipe_idle) rs <= R_END;
                    end else if (!c2_req && !tri_pend && !tri_go) begin
                        fk <= 5'd0;
                        c2_req <= 1'b1;
                        c2_addr <= r_base + {cur_tri, 5'd0};
                        c2_nb <= 6'd3;
                        rs <= R_FETCH;
                    end
                end
                R_FETCH: ;                       // streamed above
                R_CHK: begin
                    if (rec_hit) begin wk <= 3'd1; rs <= R_WR; end
                    else begin cur_tri <= cur_tri + 16'd1; rs <= R_BAND; end
                end
                R_WR: begin
                    hw_we <= 1'b1;
                    hw_addr <= wreg({2'b00, wk});
                    hw_data <= adj_w;
                    if (wk == 3'd7) begin
                        tri_go <= 1'b1;
                        cur_id <= cur_tri;
                        n_tri_bands <= n_tri_bands + 1;
                        cur_tri <= cur_tri + 16'd1;
                        rs <= R_BAND;
                    end else wk <= wk + 3'd1;
                end
                R_END: if (!fl_busy) begin
                    fl_busy <= 1'b1; fl_req <= 1'b1; fl_set <= band_set; fl_y0 <= band_y0; fl_line <= 0; fl_k <= 0;
                    if ({1'b0, band} == NB - 1) rs <= R_DONE;
                    else begin
                        band <= band + 1'b1; band_y0 <= band_y0 + BH;
                        if (PP) begin band_set <= !band_set; rs <= R_NEXT; end
                        else rs <= R_WAITNOPP;
                    end
                end
                R_WAITNOPP: if (!fl_busy && !fl_req) rs <= R_NEXT;
                R_DONE: if (!fl_busy && !fl_req) rs <= R_IDLE;
                default: rs <= R_IDLE;
            endcase
        end
    end
endmodule
