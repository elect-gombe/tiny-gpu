`default_nettype none
`timescale 1ns/1ns

// BAND CONTROL with binning in software (raster.sv BAND = 1, SWBIN = 1, ATTR = 0).
//
// Bin phase (host CMD bit 0 after writing a triangle's setup): the triangle's setup goes to
// SDRAM as a 32-word record at RBASE + id * 32 (word 0 id, 1 bbox y, 2..4 E at (x0, y0), 8 bbox
// x, 9..11 E per x, 12..14 E per y, 16..31 the triangle's constants), and {y1, y0} (8 bits
// each) goes into the y table at id (raster.sv, read by the core). CMD bit 2: ids back to 0.
// Render (CMD bit 3):
// > First the bin kernel runs on all warps (raster.sv launches it at KENTRY with R1 = number
//   of triangles, R2 = thread 0..15, R3 = number of bands). Each thread makes the lists of
//   bands tid, tid + 16, ...: it reads the y table and writes the ids of the triangles that
//   touch the band, in id order, to its list at BBASE + band * 1024 (one id a word), then
//   0xFFFF. Its stores go through the list-write port (lw_*) to SDRAM; a store to band 31 is
//   dropped (the kernel's way to skip a write without a branch).
// > Then bands top to bottom: a band loads the triangles of its list into the scanner's shadow
//   registers in turn (the whole record, 4 bursts); the scanner skips the rows above the band
//   and stops at its last line, so a triangle that crosses bands is simply loaded again.
// > A finished band is written to the frame (FBBASE + y * 256 words, 2 pixels a word) and its
//   buffers cleared. With PP the next band draws while the last one is written out.
module band_ctl_sw #(
    parameter CB = 10,
    parameter BHB = 3,
    parameter FB_W = 320,
    parameter FB_H = 240,
    parameter PP = 1,
    parameter YTB = 10              // y table entries: 2^YTB triangles a frame
) (
    input wire clk,
    input wire reset,

    input wire [20:0] fb_base,
    input wire [20:0] r_base,
    input wire [20:0] b_base,
    input wire cmd_bin,
    input wire cmd_frame,
    input wire cmd_render,
    output wire bin_busy,
    output wire render_busy,

    output wire [4:0] h_k,
    input wire [31:0] h_rword,
    input wire [CB-1:0] h_by0,
    input wire [CB-1:0] h_by1,
    output reg hw_we,
    output reg [4:0] hw_addr,
    output reg [31:0] hw_data,
    output reg [15:0] cur_id,
    output reg tri_go,
    input wire tri_pend,
    input wire pipe_idle,

    output reg [CB-1:0] band_y0,
    output reg band_set,

    // y table write (bin phase)
    output wire yt_we,
    output wire [YTB-1:0] yt_wa,
    output wire [15:0] yt_wd,
    // bin kernel
    output reg k_go,                             // launch it on every warp
    input wire k_started,                        // all warps started
    output wire [15:0] n_tri,
    // list writes from the kernel's stores
    input wire lw_valid,
    input wire [14:0] lw_addr,
    input wire [15:0] lw_data,
    output wire lw_ready,

    output reg fl_set,
    output reg [BHB-1:0] fl_line,
    output reg [7:0] fl_k,
    input wire [31:0] fl_rdata,
    output reg clr_go,
    output reg clr_set,
    input wire clr_busy,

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

    (* keep *) output reg [31:0] n_tri_bands
);
    localparam BH = 1 << BHB;
    localparam NB = (FB_H + BH - 1) / BH;
    localparam NBB = $clog2(NB + 1);
    localparam FWB = FB_W / 16;

    // SDRAM clients: 0 list writes, 1 render fetch, 2 write-out, 3 records
    reg [3:0] c_req, c_we;
    reg [20:0] c_addr [3:0];
    reg [5:0] c_nb [3:0];
    reg [31:0] c_wdata [3:0];
    wire [3:0] c_ack, c_wr_next, c_rd_valid, c_done;
    sd_arb #(.N(4)) arb (.clk(clk), .reset(reset), .c_req(c_req), .c_we(c_we), .c_wide(4'b0000), .m_wide(), .c_addr(c_addr), .c_nb(c_nb),
        .c_wdata(c_wdata), .c_ack(c_ack), .c_wr_next(c_wr_next), .c_rd_valid(c_rd_valid), .c_done(c_done),
        .m_req(m_req), .m_we(m_we), .m_addr(m_addr), .m_nb(m_nb), .m_wdata(m_wdata), .m_ack(m_ack),
        .m_wr_next(m_wr_next), .m_rd_valid(m_rd_valid), .m_done(m_done));

    // ---- list-write FIFO (8 entries, LUT RAM) -> client 0, one word a request
    reg [30:0] lq [0:7];
    reg [3:0] lq_wp, lq_rp;
    wire lq_full = (lq_wp - lq_rp) == 4'd8;
    wire lq_empty = lq_wp == lq_rp;
    wire lw_drop = lw_addr[14:10] == 5'd31;
    assign lw_ready = lw_valid && (lw_drop || !lq_full);
    reg lw_busy;
    reg [30:0] lw_cur;
    always @(posedge clk) begin
        if (lw_valid && !lw_drop && !lq_full) lq[lq_wp[2:0]] <= {lw_addr, lw_data};
        if (reset) begin
            lq_wp <= 4'd0; lq_rp <= 4'd0; lw_busy <= 1'b0;
        end else begin
            if (lw_valid && !lw_drop && !lq_full) lq_wp <= lq_wp + 4'd1;
            if (!lw_busy && !lq_empty) begin lw_cur <= lq[lq_rp[2:0]]; lq_rp <= lq_rp + 4'd1; lw_busy <= 1'b1; end
            if (lw_busy && c_done[0]) lw_busy <= 1'b0;
        end
    end
    reg lw_acked;
    always @(posedge clk)
        if (reset || !lw_busy) lw_acked <= 1'b0;
        else if (c_ack[0]) lw_acked <= 1'b1;
    wire lists_done = lq_empty && !lw_busy;

    // ---- bin phase: record to SDRAM, {y1, y0} to the y table
    reg [15:0] next_id;
    reg brec;                                    // record going out
    reg c3_req;
    reg [4:0] rk;
    reg [31:0] c3_wd;
    assign bin_busy = brec;
    assign h_k = rk;
    assign yt_we = !reset && !brec && cmd_bin && !cmd_frame;
    assign yt_wa = next_id[YTB-1:0];
    assign yt_wd = {h_by1[7:0], h_by0[7:0]};
    assign n_tri = next_id;

    // ---- render state
    localparam R_IDLE = 4'd0, R_KERN = 4'd1, R_KWAIT = 4'd2, R_CLR = 4'd3, R_NEXT = 4'd4, R_BAND = 4'd5, R_END = 4'd6, R_DONE = 4'd7, R_WOUT = 4'd8;
    reg [3:0] rs;
    reg [NBB-1:0] band;
    reg [15:0] stg [0:7];                        // a chunk of the band's list
    reg [3:0] stg_n;                             // ids fetched into it (8 when full)
    reg [2:0] stg_p;                             // next id there
    reg stg_v;                                   // a chunk is there
    reg list_end;                                // the list's 0xFFFF was seen
    reg [6:0] chunk;                             // next chunk to fetch
    localparam F_NONE = 2'd0, F_CHUNK = 2'd1, F_REC = 2'd3;
    reg [1:0] ft;
    reg [4:0] fk;
    reg loading;
    reg c2_req;
    reg [20:0] c2_addr;
    reg [5:0] c2_nb;
    wire [15:0] n_id = stg[stg_p];

    reg fl_busy, fl_req, fl_clr;
    reg [CB-1:0] fl_y0;

    function automatic [4:0] wreg(input [4:0] k);
        case (k)
            5'd1: wreg = 5'd25;
            5'd2: wreg = 5'd3;  5'd3: wreg = 5'd4;  5'd4: wreg = 5'd5;
            5'd8: wreg = 5'd2;
            5'd9: wreg = 5'd6;  5'd10: wreg = 5'd7; 5'd11: wreg = 5'd8;
            5'd12: wreg = 5'd9; 5'd13: wreg = 5'd10; 5'd14: wreg = 5'd11;
            default: wreg = (k >= 5'd16) ? 5'd12 : 5'd0;
        endcase
    endfunction

    assign render_busy = (rs != R_IDLE);

    always @(*) begin
        c_req[0] = lw_busy && !lw_acked; c_we[0] = 1'b1;
        c_addr[0] = b_base + {6'd0, lw_cur[30:16]}; c_nb[0] = 6'd1; c_wdata[0] = {16'd0, lw_cur[15:0]};
        c_req[1] = c2_req; c_we[1] = 1'b0; c_addr[1] = c2_addr; c_nb[1] = c2_nb; c_wdata[1] = 32'd0;
        c_req[2] = fl_req; c_we[2] = 1'b1; c_addr[2] = fb_base + {fl_y0 + fl_line, 8'd0}; c_nb[2] = FWB[5:0]; c_wdata[2] = fl_rdata;
        c_req[3] = c3_req; c_we[3] = 1'b1; c_addr[3] = r_base + {next_id, 5'd0}; c_nb[3] = 6'd4; c_wdata[3] = c3_wd;
    end
    always @(posedge clk)
        if (c_wr_next[3]) c3_wd <= (rk == 5'd0) ? {16'd0, next_id} : h_rword;

    always @(posedge clk) begin
        tri_go <= 1'b0;
        hw_we <= 1'b0;
        clr_go <= 1'b0;
        k_go <= 1'b0;
        if (reset) begin
            brec <= 1'b0; c3_req <= 1'b0; next_id <= 16'd0; rs <= R_IDLE;
            c2_req <= 1'b0; fl_req <= 1'b0; fl_busy <= 1'b0; fl_clr <= 1'b0;
            ft <= F_NONE; loading <= 1'b0;
            band_set <= 1'b0; band <= 0; band_y0 <= 0;
            n_tri_bands <= 0;
        end else begin
            // ---------------- bin phase ----------------
            if (!brec) begin
                if (cmd_frame) next_id <= 16'd0;
                else if (cmd_bin) begin brec <= 1'b1; c3_req <= 1'b1; rk <= 5'd0; end
            end else begin
                if (c_ack[3]) c3_req <= 1'b0;
                if (c_wr_next[3]) rk <= rk + 5'd1;
                if (c_done[3]) begin brec <= 1'b0; next_id <= next_id + 16'd1; end
            end

            // ---------------- write-out ----------------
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

            // ---------------- fetches ----------------
            if (c2_req && c_ack[1]) c2_req <= 1'b0;
            if (c_rd_valid[1]) begin
                fk <= fk + 5'd1;
                if (ft == F_CHUNK) begin
                    stg[fk[2:0]] <= m_rdata[15:0];
                    // ids up to the first 0xFFFF count
                    if (!list_end) begin
                        if (m_rdata[15:0] == 16'hFFFF) list_end <= 1'b1;
                        else stg_n <= stg_n + 4'd1;
                    end
                end else if (ft == F_REC && wreg(fk) != 5'd0) begin
                    hw_we <= 1'b1; hw_addr <= wreg(fk); hw_data <= m_rdata;
                end
            end
            if (c_done[1]) begin
                if (ft == F_CHUNK) begin stg_v <= 1'b1; stg_p <= 3'd0; chunk <= chunk + 7'd1; end
                if (ft == F_REC) begin
                    loading <= 1'b0;
                    tri_go <= 1'b1;
                    cur_id <= n_id;
                    n_tri_bands <= n_tri_bands + 1;
                    stg_p <= stg_p + 3'd1;
                    if ({1'b0, stg_p} + 4'd1 == stg_n) stg_v <= 1'b0;
                end
                ft <= F_NONE;
            end

            case (rs)
                R_IDLE: if (cmd_render && !brec) begin k_go <= 1'b1; rs <= R_KERN; end
                R_KERN: if (k_started) rs <= R_KWAIT;
                R_KWAIT: if (pipe_idle && lists_done) begin
                    band <= 0; band_y0 <= 0; band_set <= 1'b0;
                    clr_go <= 1'b1; clr_set <= 1'b0;
                    rs <= R_CLR;
                end
                R_CLR: if (!clr_go && !clr_busy) begin
                    if (PP && !clr_set) begin clr_go <= 1'b1; clr_set <= 1'b1; end
                    else rs <= R_NEXT;
                end
                R_NEXT: begin
                    stg_v <= 1'b0; stg_n <= 4'd0; list_end <= 1'b0; chunk <= 7'd0;
                    rs <= R_BAND;
                end
                R_BAND: begin
                    if (ft == F_NONE && !c2_req && !loading) begin
                        if (stg_v && stg_n != 4'd0) begin
                            if (!tri_pend && !tri_go) begin
                                loading <= 1'b1;
                                ft <= F_REC; fk <= 5'd0;
                                c2_req <= 1'b1; c2_addr <= r_base + {n_id, 5'd0}; c2_nb <= 6'd4;
                            end
                        end else if (!list_end) begin
                            ft <= F_CHUNK; fk <= 5'd0; stg_n <= 4'd0;
                            c2_req <= 1'b1; c2_addr <= b_base + {6'(band), 10'd0} + {7'd0, chunk, 3'b000}; c2_nb <= 6'd1;
                        end else if (!tri_pend && !tri_go && pipe_idle) begin
                            rs <= R_END;
                        end
                    end
                end
                R_END: if (!fl_busy) begin
                    fl_busy <= 1'b1; fl_req <= 1'b1; fl_set <= band_set; fl_y0 <= band_y0; fl_line <= 0; fl_k <= 8'd0;
                    if ({1'b0, band} == NB - 1) rs <= R_DONE;
                    else begin
                        band <= band + 1'b1; band_y0 <= band_y0 + BH;
                        if (PP) begin band_set <= !band_set; rs <= R_NEXT; end
                        else rs <= R_WOUT;                 // no PP: wait for the write-out first
                    end
                end
                R_DONE: if (!fl_busy && !fl_req) rs <= R_IDLE;
                R_WOUT: if (!fl_busy && !fl_req) rs <= R_NEXT;
                default: ;
            endcase
        end
    end
endmodule
