`default_nettype none
`timescale 1ns/1ns

// RASTER UNIT (fixed function around the shader cores)
// > The host does triangle setup (like 3dfx Voodoo 1): for each triangle it writes the
//   bounding box, three edge functions and three attribute planes (z, u, v), each as the
//   value at the centre of the box's first pixel plus per-pixel steps in x and y.
// > Scanner: walks the box in 2x2 quads, one quad per cycle. A pixel is covered when all
//   three edge functions are >= 0 (the host biases non-top-left edges by -1).
// > Launcher: a covered quad goes to a free warp. Its four lanes' inputs are written into
//   the warp's registers (R1 z, R2 u, R3 v, R4 x, R5 y; u, v in 8.8 texel units; CTRL picks
//   how many of them, one register per cycle), then the warp starts at PC 0 and runs the
//   fragment shader. Lane order: 0 (x,y) 1 (x+1,y)
//   2 (x,y+1) 3 (x+1,y+1).
// > ROP: an EMIT from a warp hands over the quad's 4 colours and depths, one quad per cycle:
//   read the 4 Z values, compare (new < old), write Z and colour. Uncovered lanes are skipped.
//   The colour and Z buffers are split into 4 banks by pixel parity (x & 1, y & 1), so the
//   4 pixels of a quad (always at even x, y) sit in different banks.
// > Memories (BSRAM): colour and Z buffers FB_W x FB_H x 16 bit (4 banks each), texture
//   2^TEX_AB x 16 bit.
//   The host loads the texture and reads the colour buffer back (fb_raddr / fb_rdata).
//
// Host registers (reg_we, reg_addr, reg_wdata):
//   0 CTRL    bit 0: raster mode (warps are driven by the launcher instead of the dispatcher)
//             bits 3:1: registers to preload (1..5 = R1..Rn; 0 = 5)
//   1 CMD     1: draw the triangle set up in 2..20, 2: clear colour (reg 23) and Z (to FFFF)
//   2 BBOX    x0[7:0] x1[15:8] y0[23:16] y1[31:24] (inclusive, x0 and y0 even)
//   3..5   E0..E2 at (x0, y0)       6..8 E per pixel in x      9..11 E per pixel in y
//   12..14 Z, U, V at (x0, y0) (16.16)   15..17 per pixel in x   18..20 per pixel in y
//   21 TEXADDR   22 TEXDATA (writes a texel, address increments)   23 CLEAR colour
//   24 ENTRY  PC where a warp starts from its second quad on (the first starts at 0), so a
//             shader can load its constants once per warp; registers stay between quads
module raster #(
    parameter WARPS = 4,
    parameter T = 4,
    parameter D = 16,
    parameter FB_W = 128,          // power of two
    parameter FB_H = 96,
    parameter TEX_AB = 12,
    parameter EW = 26,             // edge function bits (signed)
    parameter TEX_INIT = "",       // optional $readmemh file for the texture (FPGA builds)
    parameter PAIR = 0,            // 1: register files take a pair write (preload 2 registers a cycle)
    parameter QSKIP = 0,           // 1: look at the next quad too and step over two empty quads at once
    parameter TEXC = 0,            // 1: texture in SDRAM behind tex_cache.sv (up to 256 x 256)
    parameter BAND = 0,            // 1: band rendering (band_ctl.sv): frame in SDRAM, FB_W x FB_H up to 1023
    parameter BHB = 3,             // with BAND: log2 band height
    parameter PP = 1,              // with BAND: two band buffers (draw one while the other is written out)
    parameter TCTS = 2,            // with TEXC: log2 texture tile side (2: 4 x 4, 3: 8 x 8)
    parameter TCWAYS = 1,          // with TEXC: cache ways
    parameter TCFW = 1,            // with TEXC: fill words a cycle (2: SDRAM through sdram_2x.sv)
    parameter ATTR = 1,            // 1: z / u / v interpolated here and preloaded; 0: the shader computes
    parameter SWBIN = 0,           // with BAND, ATTR = 0, PAIR: binning in a kernel on the core (band_ctl_sw.sv)
    parameter YTB = 10             // with SWBIN: y table entries (2^YTB triangles a frame)
                                   // them: preload R1 the triangle's constant base (LDC), R2 x, R3 y
) (
    input wire clk,
    input wire reset,

    input wire reg_we,
    input wire [4:0] reg_addr,
    input wire [31:0] reg_wdata,
    output wire raster_mode,
    output wire scan_busy,          // the triangle registers are still in use
    output wire busy,               // anything still running (scan, warps, ROP, clear)

    // warp control (raster mode)
    output reg [WARPS-1:0] warp_reset,
    output reg [WARPS-1:0] warp_start,
    output wire [7:0] warp_pc [WARPS-1:0],
    input wire [WARPS-1:0] warp_done,
    output reg [WARPS-1:0] preload_we,
    output reg [4:0] preload_ra,
    output reg [D-1:0] preload_d [T-1:0],
    output reg preload_wide,                   // also write preload_d_hi to register preload_ra + 1
    output reg [D-1:0] preload_d_hi [T-1:0],

    // texture port of the core
    input wire [TEX_AB-1:0] tex_raddr_a,
    input wire [TEX_AB-1:0] tex_raddr_b,
    output reg [D-1:0] tex_rdata_a,
    output reg [D-1:0] tex_rdata_b,

    // texture requests of the core (TEXC = 1)
    input wire tq_valid,
    input wire [((WARPS > 1) ? $clog2(WARPS) : 1)-1:0] tq_w,
    input wire [4:0] tq_rd,
    input wire [15:0] tq_a [T-1:0],
    output wire tq_pop,
    output wire tr_valid,
    output wire [((WARPS > 1) ? $clog2(WARPS) : 1)-1:0] tr_w,
    output wire [4:0] tr_rd,
    output wire [D-1:0] tr_d [T-1:0],

    // SDRAM client port (TEXC = 1): see sdram_ctrl.sv
    output wire m_req,
    output wire m_we,
    output wire m_wide,
    output wire [20:0] m_addr,
    output wire [5:0] m_nb,
    input wire m_ack,
    input wire m_wr_next,
    output wire [31:0] m_wdata,
    input wire m_rd_valid,
    input wire [31:0] m_rdata,
    input wire [31:0] m_rdata2,
    input wire m_done,
    output wire reg_ready,          // the host may write a register this cycle

    // EMIT holding register of the core
    input wire emit_pre,                       // EMIT in EXEC: latch its quad's origin and coverage
    input wire [((WARPS > 1) ? $clog2(WARPS) : 1)-1:0] emit_pre_w,
    input wire emit_valid,
    input wire [((WARPS > 1) ? $clog2(WARPS) : 1)-1:0] emit_w,
    input wire [D-1:0] emit_color [T-1:0],
    input wire [D-1:0] emit_z [T-1:0],
    output wire emit_ok,

    // colour buffer read-back, on its own clock (the video clock on the board)
    input wire fb_clk,
    input wire [$clog2(FB_W*FB_H)-1:0] fb_raddr,
    output wire [15:0] fb_rdata,

    // constant memory (ATTR = 0): 8 slots of 16 32-bit words, one slot per triangle in flight.
    // The host (or band_ctl) writes the next triangle's words to CDATA (12) in order; CMD draw
    // closes the slot. The core reads with LDC (address a cycle before the data).
    // Preload with ATTR = 0: R1 the slot's word base, R2 x, R3 y.
    input wire [6:0] c_raddr,
    output reg [31:0] c_q,

    // SWBIN: the core's loads / stores at addresses 0x8000..0xFFFF, one port per lane.
    // Loads read the y table (address bits YTB-1..0); stores write a list word (bits 14..0
    // give the SDRAM word BBASE + them, data the id; band 31 is dropped).
    input wire [T-1:0] sp_rv,
    input wire [15:0] sp_ra [T-1:0],
    output reg [T-1:0] sp_rr,
    output reg [D-1:0] sp_rd [T-1:0],
    input wire [T-1:0] sp_wv,
    input wire [15:0] sp_wa [T-1:0],
    input wire [D-1:0] sp_wd [T-1:0],
    output reg [T-1:0] sp_wr
);
    localparam WB = (WARPS > 1) ? $clog2(WARPS) : 1;
    localparam CB = BAND ? 10 : 8;     // coordinate bits
    localparam XB = $clog2(FB_W);
    localparam YB = BAND ? BHB : $clog2(FB_H);
    localparam N = FB_W * FB_H;
    localparam AB = $clog2(N);

    // ------------------------------------------------------------------
    // Host registers
    // ------------------------------------------------------------------
    reg mode;
    reg [2:0] npre;                    // registers to preload (1..5)
    // The triangle registers are written into a shadow set (h_*). CMD draw marks it pending;
    // the scanner copies it into its own set when it starts the triangle, which can be the
    // same cycle it finishes the one before. So the host can write triangle n + 1 while
    // triangle n is scanned; scan_busy (pending) tells it when the shadow set is free again.
    reg [CB-1:0] h_bx0, h_bx1, h_by0, h_by1;
    reg signed [EW-1:0] h_e0 [0:2];
    reg signed [EW-1:0] h_edx [0:2];
    reg signed [EW-1:0] h_edy [0:2];
    reg [31:0] h_a0 [0:2];
    reg [31:0] h_adx [0:2];
    reg [31:0] h_ady [0:2];
    reg [CB-1:0] bx0, bx1, by1;        // the scanner's copy
    reg [CB-1:0] by1_full;             // BAND: the triangle's own last line (by1 stops at the band)
    reg s_carry;                       // BAND: the triangle goes on below this band
    reg [15:0] s_id;
    reg signed [EW-1:0] edx [0:2];
    reg signed [EW-1:0] edy [0:2];
    reg [31:0] adx [0:2];
    reg [31:0] ady [0:2];
    reg tri_pend;
    reg [TEX_AB-1:0] tex_waddr;
    reg [20:0] up_addr;                // TEXC: SDRAM word address of the next upload chunk
    reg [20:0] tex_base;
    reg [3:0] tex_lw, tex_lh;
    reg tex_inval;
    reg [15:0] clear_color;
    reg [7:0] entry;
    reg [7:0] kentry;                  // SWBIN: the bin kernel's first instruction (register 13)
    assign raster_mode = mode;

    // BAND: while rendering, band_ctl loads triangles into the shadow registers through the
    // same decode (hw_*); the host only writes them while binning
    wire hw_we; wire [4:0] hw_addr; wire [31:0] hw_data;
    wire rw_we = reg_we || hw_we;
    wire [4:0] rw_addr = hw_we ? hw_addr : reg_addr;
    wire [31:0] rw_wdata = hw_we ? hw_data : reg_wdata;
    reg [20:0] fb_base, r_base, b_base, a_base;
    reg clear_go;
    always @(posedge clk) begin
        clear_go <= 1'b0;
        tex_inval <= 1'b0;
        if (reset) begin
            tex_base <= 21'd0;
            tex_lw <= 4'd6; tex_lh <= 4'd6;
            mode <= 1'b0;
            npre <= 3'd5;
            tex_waddr <= 0;
            clear_color <= 16'h0000;
            entry <= 8'd0;
        end else if (rw_we) begin
            case (rw_addr)
                5'd0: begin
                    mode <= reg_wdata[0];
                    npre <= (reg_wdata[3:1] == 3'd0 || reg_wdata[3:1] > 3'd5) ? 3'd5 : reg_wdata[3:1];
                end
                5'd1: clear_go <= rw_wdata[1] && !BAND;
                5'd2: if (BAND) begin h_bx0 <= rw_wdata[CB-1:0]; h_bx1 <= rw_wdata[16+CB-1:16]; end
                      else begin h_bx0 <= rw_wdata[7:0]; h_bx1 <= rw_wdata[15:8]; h_by0 <= rw_wdata[23:16]; h_by1 <= rw_wdata[31:24]; end
                5'd25: if (BAND) begin h_by0 <= rw_wdata[CB-1:0]; h_by1 <= rw_wdata[16+CB-1:16]; end
                5'd28: fb_base <= rw_wdata[20:0];
                5'd29: r_base <= rw_wdata[20:0];
                5'd30: b_base <= rw_wdata[20:0];
                5'd31: a_base <= rw_wdata[20:0];
                5'd3, 5'd4, 5'd5: h_e0[rw_addr - 5'd3] <= rw_wdata[EW-1:0];
                5'd6, 5'd7, 5'd8: h_edx[rw_addr - 5'd6] <= rw_wdata[EW-1:0];
                5'd9, 5'd10, 5'd11: h_edy[rw_addr - 5'd9] <= rw_wdata[EW-1:0];
                5'd12, 5'd13, 5'd14: h_a0[rw_addr - 5'd12] <= rw_wdata;
                5'd15, 5'd16, 5'd17: h_adx[rw_addr - 5'd15] <= rw_wdata;
                5'd18, 5'd19, 5'd20: h_ady[rw_addr - 5'd18] <= rw_wdata;
                5'd21: begin tex_waddr <= reg_wdata[TEX_AB-1:0]; tex_inval <= 1'b1; end
                5'd26: begin tex_base <= reg_wdata[20:0]; tex_inval <= 1'b1; end
                5'd27: begin tex_lw <= reg_wdata[3:0]; tex_lh <= reg_wdata[7:4]; tex_inval <= 1'b1; end
                5'd22: tex_waddr <= tex_waddr + 1'b1;
                5'd23: clear_color <= reg_wdata[15:0];
                5'd24: entry <= reg_wdata[7:0];
                5'd13: if (SWBIN && reg_we) kentry <= reg_wdata[7:0];
                default: ;
            endcase
        end
    end

    wire tri_go;                       // BAND: band_ctl loaded a triangle
    // ---- constant memory (ATTR = 0)
    reg [2:0] pslot;                   // slot the next triangle's constants go to
    reg [3:0] ck;                      // its next word
    reg [2:0] pend_slot, s_slot, b_slot;
    wire cd_we = !ATTR && rw_we && rw_addr == 5'd12;
    wire draw_cmd = (!BAND && reg_we && reg_addr == 5'd1 && reg_wdata[0]) || (BAND && tri_go);
    wire bin_cmd = BAND && reg_we && reg_addr == 5'd1 && reg_wdata[0];
    always @(posedge clk) begin
        if (reset) begin
            pslot <= 3'd0; ck <= 4'd0;
        end else begin
            if (cd_we) ck <= ck + 4'd1;
            if (draw_cmd) begin pend_slot <= pslot; pslot <= pslot + 3'd1; ck <= 4'd0; end
            if (bin_cmd) ck <= 4'd0;
        end
    end
    generate if (!ATTR) begin : cmemg
        (* ram_style = "block" *) reg [31:0] cmem [0:127];
        always @(posedge clk) begin
            if (cd_we) cmem[{pslot, ck}] <= rw_wdata;
            c_q <= cmem[c_raddr];
        end
    end else begin : nocmem
        always @(posedge clk) c_q <= 32'd0;
    end endgenerate

    wire tex_we = reg_we && reg_addr == 5'd22;
    wire tc_busy;

    // SDRAM clients: 0 texture cache fills, 1 band control, 2 texture upload
    reg [2:0] a_req, a_we;
    reg [20:0] a_addr [2:0];
    reg [5:0] a_nb [2:0];
    reg [31:0] a_wdata [2:0];
    wire [2:0] a_ack, a_wr_next, a_rd_valid, a_done;
    sd_arb #(.N(3)) sarb (.clk(clk), .reset(reset), .c_req(a_req), .c_we(a_we), .c_wide({2'b00, TCFW > 1}), .m_wide(m_wide), .c_addr(a_addr), .c_nb(a_nb),
        .c_wdata(a_wdata), .c_ack(a_ack), .c_wr_next(a_wr_next), .c_rd_valid(a_rd_valid), .c_done(a_done),
        .m_req(m_req), .m_we(m_we), .m_addr(m_addr), .m_nb(m_nb), .m_wdata(m_wdata), .m_ack(m_ack),
        .m_wr_next(m_wr_next), .m_rd_valid(m_rd_valid), .m_done(m_done));
    generate if (!TEXC) begin : tbram
        // texture memory (BSRAM, dual port): host writes through port A, the core reads both.
        // no_rw_check: the host never writes while the core reads, so yosys need not keep
        // read-first order between the ports (without it the memory is built twice)
        (* no_rw_check *) reg [15:0] tex_mem [0:(1 << TEX_AB) - 1];
        initial if (TEX_INIT != "") $readmemh(TEX_INIT, tex_mem);
        wire [TEX_AB-1:0] tex_pa = tex_we ? tex_waddr : tex_raddr_a;
        always @(posedge clk) begin
            if (tex_we) tex_mem[tex_pa] <= reg_wdata[15:0];
            tex_rdata_a <= tex_mem[tex_pa];
        end
        always @(posedge clk) tex_rdata_b <= tex_mem[tex_raddr_b];
        assign tq_pop = 1'b0;
        assign tr_valid = 1'b0;
        assign tr_w = '0;
        assign tr_rd = 5'd0;
        for (genvar l = 0; l < T; l = l + 1) begin : z
            assign tr_d[l] = '0;
        end
        assign tc_busy = 1'b0;
        assign reg_ready = 1'b1;
        always @(*) begin
            a_req[0] = 1'b0; a_we[0] = 1'b0; a_addr[0] = 21'd0; a_nb[0] = 6'd1; a_wdata[0] = 32'd0;
            a_req[2] = 1'b0; a_we[2] = 1'b0; a_addr[2] = 21'd0; a_nb[2] = 6'd1; a_wdata[2] = 32'd0;
        end
    end else begin : tcache
        // ---- texture upload: TEXDATA writes two texels (one SDRAM word); 8 words make a
        //      burst to up_addr (the host sends the texture in the cache's tile order).
        //      Two 8-word chunks in LUT RAM, so the host rarely waits.
        reg [31:0] ubuf [0:15];
        reg [3:0] u_wp;                // next word to write
        reg [3:0] u_rp;                // next word to send
        reg [1:0] u_full;              // chunks ready to send
        always @(posedge clk) if (tex_we) ubuf[u_wp] <= reg_wdata;
        assign reg_ready = (u_full != 2'd2);
        // ---- the cache
        wire c_req, c_busy; wire [20:0] c_addr; wire [5:0] c_nb;
        (* keep *) wire [31:0] n_look, n_fill;
        reg u_busy;                    // a chunk is going out
        tex_cache #(.WB(WB), .T(T), .D(D), .TS(TCTS), .WAYS(TCWAYS), .FW(TCFW)) cache (
            .clk(clk), .reset(reset), .tw(tex_lw), .th(tex_lh), .tbase(tex_base), .inval(tex_inval),
            .busy(c_busy), .q_valid(tq_valid), .q_w(tq_w), .q_rd(tq_rd), .q_a(tq_a), .q_pop(tq_pop),
            .r_valid(tr_valid), .r_w(tr_w), .r_rd(tr_rd), .r_d(tr_d),
            .m_req(c_req), .m_addr(c_addr), .m_nb(c_nb), .m_wide(), .m_ack(a_ack[0]), .m_rdata2(m_rdata2), .m_rd_valid(a_rd_valid[0]), .m_rdata(m_rdata),
            .m_done(a_done[0]), .n_look(n_look), .n_fill(n_fill));
        reg [31:0] u_wd;
        always @(*) begin
            a_req[0] = c_req; a_we[0] = 1'b0; a_addr[0] = c_addr; a_nb[0] = c_nb; a_wdata[0] = 32'd0;
            a_req[2] = (u_full != 2'd0) && !u_busy; a_we[2] = 1'b1; a_addr[2] = up_addr; a_nb[2] = 6'd1; a_wdata[2] = u_wd;
        end
        wire u_chunk = tex_we && u_wp[2:0] == 3'd7;          // this write fills a chunk
        wire u_sent = a_done[2];
        always @(posedge clk) begin
            if (reset) begin
                u_wp <= 4'd0; u_rp <= 4'd0; u_full <= 2'd0; up_addr <= 21'd0; u_busy <= 1'b0;
            end else begin
                if (a_ack[2]) u_busy <= 1'b1;
                if (u_sent) begin u_busy <= 1'b0; up_addr <= up_addr + 21'd8; end
                if (reg_we && reg_addr == 5'd21) begin up_addr <= reg_wdata[20:0]; u_wp <= 4'd0; u_rp <= 4'd0; end
                else if (tex_we) u_wp <= u_wp + 4'd1;
                u_full <= u_full + (u_chunk ? 2'd1 : 2'd0) - (u_sent ? 2'd1 : 2'd0);
                if (a_wr_next[2]) u_rp <= u_rp + 4'd1;
            end
        end
        always @(posedge clk) if (a_wr_next[2]) u_wd <= ubuf[u_rp];
        assign tc_busy = c_busy || u_busy || (u_full != 2'd0);
    end endgenerate

    // ------------------------------------------------------------------
    // Scanner
    // ------------------------------------------------------------------
    reg scanning;
    reg [CB-1:0] qx, qy;
    reg signed [EW-1:0] ec [0:2];      // edge values at the current quad's first pixel
    reg signed [EW-1:0] er [0:2];      // ... at the first quad of the current row
    reg [31:0] ac [0:2];
    reg [31:0] ar [0:2];

    // lane values
    wire signed [EW-1:0] el [0:T-1][0:2];
    wire [31:0] al [0:T-1][0:2];
    wire [T-1:0] covq;
    genvar gl, gi;
    generate
        for (gi = 0; gi < 3; gi = gi + 1) begin : lanev
            assign el[0][gi] = ec[gi];
            assign el[1][gi] = ec[gi] + edx[gi];
            assign el[2][gi] = ec[gi] + edy[gi];
            assign el[3][gi] = el[1][gi] + edy[gi];
            assign al[0][gi] = ac[gi];
            assign al[1][gi] = ac[gi] + adx[gi];
            assign al[2][gi] = ac[gi] + ady[gi];
            assign al[3][gi] = al[1][gi] + ady[gi];
        end
        for (gl = 0; gl < T; gl = gl + 1) begin : cov
            wire [CB:0] px = {1'b0, qx} + (gl & 1);
            wire [CB:0] py = {1'b0, qy} + (gl >> 1);
            assign covq[gl] = !el[gl][0][EW-1] && !el[gl][1][EW-1] && !el[gl][2][EW-1] &&
                               (px <= {1'b0, bx1}) && (py <= {1'b0, by1});
        end
    endgenerate

    // look-ahead: the quad to the right of this one
    wire signed [EW-1:0] nl [0:T-1][0:2];
    wire [T-1:0] covn;
    generate
        for (gi = 0; gi < 3; gi = gi + 1) begin : lanen
            assign nl[0][gi] = ec[gi] + (edx[gi] <<< 1);
            assign nl[1][gi] = nl[0][gi] + edx[gi];
            assign nl[2][gi] = nl[0][gi] + edy[gi];
            assign nl[3][gi] = nl[1][gi] + edy[gi];
        end
        for (gl = 0; gl < T; gl = gl + 1) begin : covnx
            wire [CB:0] px = {1'b0, qx} + 2 + (gl & 1);
            wire [CB:0] py = {1'b0, qy} + (gl >> 1);
            assign covn[gl] = !nl[gl][0][EW-1] && !nl[gl][1][EW-1] && !nl[gl][2][EW-1] &&
                               (px <= {1'b0, bx1}) && (py <= {1'b0, by1});
        end
    endgenerate
    // the rest of the row is empty when both right-hand pixels of a quad fail an edge that
    // does not grow to the right (convexity is not needed: each edge alone rules them out)
    reg [2:0] xnoinc;                  // edx <= 0
    always @(*) for (int i = 0; i < 3; i = i + 1) xnoinc[i] = edx[i][EW-1] || edx[i] == 0;
    wire dead_c = (|(xnoinc & {el[1][2][EW-1], el[1][1][EW-1], el[1][0][EW-1]})) &&
                  (|(xnoinc & {el[3][2][EW-1], el[3][1][EW-1], el[3][0][EW-1]}));
    wire dead_n = (|(xnoinc & {nl[1][2][EW-1], nl[1][1][EW-1], nl[1][0][EW-1]})) &&
                  (|(xnoinc & {nl[3][2][EW-1], nl[3][1][EW-1], nl[3][0][EW-1]}));

    wire last_x = ({1'b0, qx} + 2 > {1'b0, bx1});
    wire last_x2 = ({1'b0, qx} + 4 > {1'b0, bx1});
    wire last_y = ({1'b0, qy} + 2 > {1'b0, by1});
    // BAND: the last quad of a triangle that goes on below the band waits for room in the
    // carry queue
    wire cf_full;
    wire row_end_c;
    wire scan_hold = BAND && s_carry && last_y && row_end_c && cf_full;
    // SWBIN: a triangle that starts above the band steps down to the band's first line
    wire [CB-1:0] band_y0;
    wire skip_row = SWBIN && scanning && (qy < band_y0);
    wire quad_valid = scanning && (|covq) && !scan_hold && !skip_row;
    wire quad_take;                    // launcher takes the quad this cycle
    wire advance = scanning && !scan_hold && !skip_row && (!(|covq) || quad_take);
    // this quad empty and the next one too: step over both (or end the row)
    wire skip2 = (QSKIP != 0) && !(|covq) && !last_x && !(|covn);
    wire row_end = last_x || dead_c || (skip2 && (dead_n || last_x2));
    assign row_end_c = row_end;
    wire scan_last = advance && row_end && last_y;
    wire tri_load = tri_pend && (!scanning || scan_last);
    wire [15:0] cur_id;
    wire [CB:0] band_last = {1'b0, band_y0} + (1 << BHB) - 1;
    // carry entry: the triangle from the line after this band on (to band_ctl)
    reg cq_v [0:1];
    reg [31:0] cq_w [0:1][0:7];
    reg cq_rp, cq_wp;
    wire cf_pop;
    assign cf_full = cq_v[cq_wp];
    wire cf_push = BAND && scan_last && s_carry;

    always @(posedge clk) begin
        if (reset) begin
            scanning <= 1'b0;
            tri_pend <= 1'b0;
        end else begin
            if ((!BAND && reg_we && reg_addr == 5'd1 && reg_wdata[0]) || (BAND && tri_go)) tri_pend <= 1'b1;
            if (tri_load) begin
                tri_pend <= 1'b0;
                scanning <= 1'b1;
                bx0 <= h_bx0; bx1 <= h_bx1;
                // BAND: stop at the band's last line, carry on in the next band
                by1 <= (BAND && {1'b0, h_by1} > band_last) ? band_last[CB-1:0] : h_by1;
                s_carry <= BAND && !SWBIN && ({1'b0, h_by1} > band_last);
                by1_full <= h_by1;
                s_id <= cur_id;
                s_slot <= pend_slot;
                qx <= h_bx0; qy <= h_by0;
                for (int i = 0; i < 3; i = i + 1) begin
                    edx[i] <= h_edx[i]; edy[i] <= h_edy[i];
                    adx[i] <= h_adx[i]; ady[i] <= h_ady[i];
                    ec[i] <= h_e0[i]; er[i] <= h_e0[i];
                    ac[i] <= h_a0[i]; ar[i] <= h_a0[i];
                end
            end else if (skip_row) begin
                qy <= qy + 1'b1;
                for (int i = 0; i < 3; i = i + 1) begin er[i] <= er[i] + edy[i]; ec[i] <= er[i] + edy[i]; end
            end else if (advance) begin
                if (!row_end) begin
                    qx <= qx + (skip2 ? 4 : 2);
                    for (int i = 0; i < 3; i = i + 1) begin
                        ec[i] <= ec[i] + (edx[i] <<< (skip2 ? 2 : 1));
                        ac[i] <= ac[i] + (adx[i] << (skip2 ? 2 : 1));
                    end
                end else if (!last_y) begin
                    qx <= bx0;
                    qy <= qy + 2;
                    for (int i = 0; i < 3; i = i + 1) begin
                        er[i] <= er[i] + (edy[i] <<< 1);
                        ec[i] <= er[i] + (edy[i] <<< 1);
                        ar[i] <= ar[i] + (ady[i] << 1);
                        ac[i] <= ar[i] + (ady[i] << 1);
                    end
                end else begin
                    scanning <= 1'b0;
                end
            end
        end
    end
    wire signed [EW-1:0] er_n [0:2];
    for (gi = 0; gi < 3; gi = gi + 1) begin : ern
        assign er_n[gi] = er[gi] + (edy[gi] <<< 1);
    end
    // carry queue (2 entries)
    always @(posedge clk) begin
        if (reset) begin
            cq_v[0] <= 1'b0; cq_v[1] <= 1'b0; cq_rp <= 1'b0; cq_wp <= 1'b0;
        end else begin
            if (cf_push) begin
                cq_v[cq_wp] <= 1'b1;
                cq_wp <= !cq_wp;
                cq_w[cq_wp][0] <= {16'd0, s_id};
                cq_w[cq_wp][1] <= {{(16 - CB){1'b0}}, by1_full, {(16 - CB){1'b0}}, band_last[CB-1:0] + 1'b1};
                for (int i = 0; i < 3; i = i + 1) begin
                    cq_w[cq_wp][2 + i] <= {{(32 - EW){er_n[i][EW-1]}}, er_n[i]};
`ifdef MEAS_NO_ATTR
                    cq_w[cq_wp][5 + i] <= '0;
`else
                    cq_w[cq_wp][5 + i] <= ATTR ? ar[i] + (ady[i] << 1) : 32'd0;
`endif
                end
            end
            if (cf_pop) begin cq_v[cq_rp] <= 1'b0; cq_rp <= !cq_rp; end
        end
    end
    wire bin_busy;
    assign scan_busy = BAND ? bin_busy : tri_pend;

    // ------------------------------------------------------------------
    // Launcher: preload a free warp with the quad, then start it
    // ------------------------------------------------------------------
    // The launcher copies a covered quad into its buffer and takes it at once, so the
    // scanner walks on (past empty quads too) while the registers are written. With PAIR
    // (register files with even / odd banks) it writes R1 z, then {R3 v, R2 u} in one cycle,
    // then {R5 y, R4 x}: 2 cycles for the usual 3 registers.
    reg [WARPS-1:0] running;
    reg [WARPS-1:0] warm;              // has run a quad since raster mode was set
    genvar gwp;
    reg kmode;                         // SWBIN: the bin kernel is being launched / running
    reg [WB:0] k_left;                 // launches still to do
    reg b_kern;                        // the preload in progress is a kernel launch
    wire k_go;
    wire [15:0] n_tri;
    for (gwp = 0; gwp < WARPS; gwp = gwp + 1) begin : wpc
        assign warp_pc[gwp] = kmode ? kentry : warm[gwp] ? entry : 8'd0;
    end
    reg pl_busy;
    reg [2:0] pl_k;                    // preload step
    reg [WB-1:0] pl_w;
    reg [CB-1:0] b_x, b_y;             // buffered quad
    reg [T-1:0] b_mask;
    reg [D-1:0] b_z [T-1:0];
    reg [D-1:0] b_u [T-1:0];
    reg [D-1:0] b_v [T-1:0];
    reg [XB-1:0] wt_x [WARPS-1:0];     // per warp: quad origin and coverage, for the ROP
    reg [YB-1:0] wt_y [WARPS-1:0];
    reg [T-1:0] wt_mask [WARPS-1:0];
    wire [2:0] pl_last = !ATTR ? (PAIR ? 3'd1 : 3'd2) :
                         PAIR ? ((npre <= 3'd1) ? 3'd0 : (npre <= 3'd3) ? 3'd1 : 3'd2) : npre - 3'd1;
    wire pl_end = pl_busy && (pl_k == pl_last);

    reg free_any;
    reg [WB-1:0] free_w;
    always @(*) begin
        free_any = 1'b0;
        free_w = 0;
        // a warp is free once it is done (RET / EMIT.R issued), a cycle before running drops
        for (int w = WARPS - 1; w >= 0; w = w - 1)
            if ((!running[w] || (warp_start[w] && warp_done[w])) && !(pl_busy && pl_w == w)) begin
                free_any = 1'b1; free_w = w[WB-1:0];
            end
    end
    wire accept = quad_valid && free_any && (!pl_busy || pl_end);
    wire k_accept = SWBIN && kmode && (k_left != 0) && !quad_valid && free_any && (!pl_busy || pl_end);
    wire k_started = SWBIN && kmode && (k_left == 0) && !pl_busy;
    wire [WB+1:0] k_tid0 = {(WB + 1)'(WARPS) - k_left, 2'b00};   // first thread of this launch (T = 4)
    reg [WB+1:0] b_tid0;
    assign quad_take = accept;

    always @(*) begin
        preload_we = {WARPS{1'b0}};
        if (pl_busy) preload_we[pl_w] = 1'b1;
        preload_wide = PAIR && (ATTR ? (pl_k != 3'd0) : (pl_k == 3'd1));
        preload_ra = (!ATTR && PAIR) ? ((pl_k == 3'd0) ? 5'd1 : 5'd2) :
                     PAIR ? ((pl_k == 3'd0) ? 5'd1 : (pl_k == 3'd1) ? 5'd2 : 5'd4) : {2'b00, pl_k} + 5'd1;
        for (int l = 0; l < T; l = l + 1) begin
            preload_d_hi[l] = (pl_k == 3'd1) ? b_v[l] : b_y + (l >> 1);
            if (!ATTR && SWBIN && b_kern) begin
                // bin kernel: R1 number of triangles, R2 thread, R3 number of bands
                preload_d_hi[l] = D'((FB_H + (1 << BHB) - 1) >> BHB);
                preload_d[l] = (pl_k == 3'd0) ? D'(n_tri) : D'(b_tid0 + l);
            end else if (!ATTR) begin
                // R1 constant base (slot * 16 words), R2 x, R3 y ({R3, R2} as a pair)
                preload_d_hi[l] = b_y + (l >> 1);
                case (pl_k)
                    3'd0: preload_d[l] = D'({b_slot, 4'b0000});
                    3'd1: preload_d[l] = b_x + (l & 1);
                    default: preload_d[l] = b_y + (l >> 1);
                endcase
            end else if (PAIR) begin
                case (pl_k)
                    3'd0: preload_d[l] = b_z[l];
                    3'd1: preload_d[l] = b_u[l];
                    default: preload_d[l] = b_x + (l & 1);
                endcase
            end else begin
                case (pl_k)
                    3'd0: preload_d[l] = b_z[l];
                    3'd1: preload_d[l] = b_u[l];
                    3'd2: preload_d[l] = b_v[l];
                    3'd3: preload_d[l] = b_x + (l & 1);
                    default: preload_d[l] = b_y + (l >> 1);
                endcase
            end
        end
    end

    always @(posedge clk) begin
        if (accept) begin
            b_x <= qx; b_y <= qy; b_mask <= covq; b_slot <= s_slot;
            for (int l = 0; l < T; l = l + 1) begin
`ifdef MEAS_NO_ATTR
                b_z[l] <= '0; b_u[l] <= '0; b_v[l] <= '0;      // measurement only: no z / u / v
`else
                b_z[l] <= al[l][0][31:16];
                b_u[l] <= al[l][1][23:8];
                b_v[l] <= al[l][2][23:8];
`endif
            end
        end
        if (reset || !mode) begin
            kmode <= 1'b0;
            k_left <= '0;
            b_kern <= 1'b0;
            running <= {WARPS{1'b0}};
            warm <= {WARPS{1'b0}};
            warp_reset <= {WARPS{1'b1}};
            warp_start <= {WARPS{1'b0}};
            pl_busy <= 1'b0;
            pl_k <= 3'd0;
        end else begin
            if (pl_busy) pl_k <= pl_k + 3'd1;
            if (pl_end) begin
                pl_busy <= 1'b0;
                running[pl_w] <= 1'b1;
                warp_reset[pl_w] <= 1'b0;
                warp_start[pl_w] <= 1'b1;
                wt_x[pl_w] <= b_x[XB-1:0];
                wt_y[pl_w] <= b_y[YB-1:0];
                wt_mask[pl_w] <= b_mask;
            end
            if (accept) begin
                pl_busy <= 1'b1;
                pl_k <= 3'd0;
                pl_w <= free_w;
                b_kern <= 1'b0;
            end else if (k_accept) begin
                pl_busy <= 1'b1;
                pl_k <= 3'd0;
                pl_w <= free_w;
                b_kern <= 1'b1;
                b_tid0 <= k_tid0;
                k_left <= k_left - 1'b1;
            end
            if (SWBIN && k_go) begin kmode <= 1'b1; k_left <= (WB + 1)'(WARPS); end
            // the kernel is over: the shader's set-up code runs again on every warp
            if (SWBIN && kmode && !k_go && k_left == 0 && !pl_busy && !(|running)) begin kmode <= 1'b0; warm <= {WARPS{1'b0}}; end
            for (int w = 0; w < WARPS; w = w + 1)
                if (running[w] && warp_start[w] && warp_done[w]) begin
                    running[w] <= 1'b0;
                    warm[w] <= 1'b1;
                    warp_reset[w] <= 1'b1;
                    warp_start[w] <= 1'b0;
                end
        end
    end

    // ------------------------------------------------------------------
    // ROP and the colour / Z buffers, 4 banks each (bank = lane = {y & 1, x & 1})
    // ------------------------------------------------------------------
    // BAND: a bank holds {set (PP), y_local >> 1, x >> 1} with 256 columns
    localparam BA = BAND ? ((PP ? 1 : 0) + (BHB - 1) + 8) : AB - 2;   // bank address bits
    localparam BN = BAND ? (1 << BA) : N / 4;                         // entries per bank

    reg clearing;
    reg [BA-1:0] c_addr;
    wire clr_go, clr_set;              // BAND: clear one band buffer (band_ctl)
    wire band_set;
    assign emit_ok = BAND ? 1'b1 : (!clearing && !clear_go);

    // R stage: the EMIT's quad (origin and coverage taken while the EMIT was in EXEC, before
    // the launcher can hand its warp a new quad)
    reg [XB-1:0] ox;
    reg [YB-1:0] oy;
    reg [T-1:0] omask;
    always @(posedge clk)
        if (emit_pre) begin ox <= wt_x[emit_pre_w]; oy <= wt_y[emit_pre_w]; omask <= wt_mask[emit_pre_w]; end
    wire [BA-1:0] r_addr;
    if (BAND) begin : rab
        if (PP) assign r_addr = {band_set, oy[YB-1:1], ox[8:1]};
        else assign r_addr = {oy[YB-1:1], ox[8:1]};
    end else begin : ran
        assign r_addr = {oy[YB-1:1], ox[XB-1:1]};
    end

    // W stage
    reg [T-1:0] w_mask;
    reg [BA-1:0] w_addr;
    reg [15:0] w_z [0:3];
    reg [15:0] w_color [0:3];
    wire [15:0] z_rd [0:3];
    reg [3:0] lw_valid;                        // last cycle's writes, for a read of the same quad
    reg [BA-1:0] lw_addr;
    reg [15:0] lw_z [0:3];
    wire [3:0] w_pass;
    // the clear writes in cycles the ROP does not (BAND: it runs beside the drawing)
    wire clr_step = clearing && (!BAND || w_mask == 4'd0);

    // read port of the colour banks: scan-out (all banks at the same bank address, pick one a
    // cycle later) or, with BAND, the write-out of a band line (two banks make a word)
    wire fl_set; wire [BHB-1:0] fl_line; wire [7:0] fl_k;
    wire [BA-1:0] f_addr;
    if (BAND) begin : fab
        if (PP) assign f_addr = {fl_set, fl_line[BHB-1:1], fl_k};
        else assign f_addr = {fl_line[BHB-1:1], fl_k};
    end else begin : fan
        assign f_addr = {fb_raddr[AB-1:XB+1], fb_raddr[XB-1:1]};
    end
    reg [1:0] f_bank;
    wire [15:0] f_rd [0:3];
    assign fb_rdata = f_rd[f_bank];
    wire [31:0] fl_rdata = {f_rd[{fl_line[0], 1'b1}], f_rd[{fl_line[0], 1'b0}]};

    genvar gb;
    generate
        for (gb = 0; gb < 4; gb = gb + 1) begin : bank
            reg [15:0] zbuf [0:BN-1];
            reg [15:0] cbuf [0:BN-1];
            reg [15:0] zr, fr;
            assign z_rd[gb] = zr;
            assign f_rd[gb] = fr;
            wire [15:0] z_old = (lw_valid[gb] && lw_addr == w_addr) ? lw_z[gb] : z_rd[gb];
            assign w_pass[gb] = w_mask[gb] && (w_z[gb] < z_old);
            wire we = clr_step || w_pass[gb];
            wire [BA-1:0] wa = clr_step ? c_addr : w_addr;
            always @(posedge clk) begin
                zr <= zbuf[r_addr];
                if (we) begin
                    zbuf[wa] <= clr_step ? 16'hFFFF : w_z[gb];
                    cbuf[wa] <= clr_step ? clear_color : w_color[gb];
                end
            end
            if (BAND) begin : fc
                always @(posedge clk) fr <= cbuf[f_addr];
            end else begin : fv
                always @(posedge fb_clk) fr <= cbuf[f_addr];
            end
        end
    endgenerate

    always @(posedge fb_clk) f_bank <= {fb_raddr[XB], fb_raddr[0]};
    // BAND clear: rows of the band buffer, the columns that are on screen
    localparam CW = BAND ? (FB_W / 2) : 1;
    wire c_last = BAND ? (c_addr[BA-(PP ? 2 : 1):8] == {(BHB - 1){1'b1}} && c_addr[7:0] == CW - 1) : (c_addr == BN - 1);
    always @(posedge clk) begin
        if (reset) begin
            w_mask <= 4'd0;
            lw_valid <= 4'd0;
            clearing <= 1'b0;
        end else begin
            lw_valid <= w_pass;
            lw_addr <= w_addr;
            for (int l = 0; l < 4; l = l + 1) lw_z[l] <= w_z[l];
            w_mask <= (emit_valid && (BAND || !clearing)) ? omask : 4'd0;
            w_addr <= r_addr;
            for (int l = 0; l < 4; l = l + 1) begin
                w_z[l] <= emit_z[l];
                w_color[l] <= emit_color[l];
            end
            if (!BAND && clear_go) begin
                clearing <= 1'b1;
                c_addr <= 0;
            end else if (BAND && clr_go) begin
                clearing <= 1'b1;
                c_addr <= PP ? {clr_set, {(BA - 1){1'b0}}} : 0;
            end else if (clr_step) begin
                if (BAND && c_addr[7:0] == CW - 1) c_addr <= {c_addr[BA-1:8] + 1'b1, 8'd0};
                else c_addr <= c_addr + 1'b1;
                if (c_last) clearing <= 1'b0;
            end
        end
    end

    // ------------------------------------------------------------------
    // BAND: binning, band order, write-out
    // ------------------------------------------------------------------
    wire pipe_idle = !tri_pend && !scanning && !pl_busy && !(|running) && !emit_valid && !(|w_mask);
    wire render_busy;
    generate if (BAND && SWBIN) begin : bandsw
        // record view of the shadow registers (as below); CDATA words go to record words 16..31
        function automatic [4:0] recw(input [4:0] a);
            case (a)
                5'd25: recw = 5'd1;
                5'd3: recw = 5'd2;  5'd4: recw = 5'd3;  5'd5: recw = 5'd4;
                5'd2: recw = 5'd8;
                5'd6: recw = 5'd9;  5'd7: recw = 5'd10; 5'd8: recw = 5'd11;
                5'd9: recw = 5'd12; 5'd10: recw = 5'd13; 5'd11: recw = 5'd14;
                default: recw = 5'd31;
            endcase
        endfunction
        reg [31:0] rec [0:31];
        wire [4:0] rec_wa = (rw_addr == 5'd12) ? 5'd16 + {1'b0, ck} : recw(rw_addr);
        always @(posedge clk) if (rw_we) rec[rec_wa] <= rw_wdata;
        wire [4:0] h_k;
        wire [31:0] h_rword = rec[h_k];
        wire cmd = reg_we && reg_addr == 5'd1;
        (* keep *) wire [31:0] n_tri_bands;
        // y table (BSRAM): written in the bin phase, read by the kernel's loads
        wire yt_we; wire [YTB-1:0] yt_wa; wire [15:0] yt_wd;
        (* ram_style = "block", no_rw_check *) reg [15:0] ytab [0:(1 << YTB) - 1];
        reg [YTB-1:0] yt_ra;
        reg [15:0] yt_q;
        always @(posedge clk) begin
            if (yt_we) ytab[yt_wa] <= yt_wd;
            yt_q <= ytab[yt_ra];
        end
        // loads: one lane a cycle, data the cycle after
        reg [T-1:0] rd_pend;
        reg r_v; reg [1:0] r_sel;
        reg g_any; reg [1:0] g_sel;
        always @(*) begin
            g_any = 1'b0; g_sel = 2'd0;
            for (int l = T - 1; l >= 0; l = l - 1) if (sp_rv[l] && !rd_pend[l]) begin g_any = 1'b1; g_sel = 2'(l); end
            yt_ra = sp_ra[g_sel][YTB-1:0];
        end
        always @(posedge clk) begin
            if (reset) begin rd_pend <= '0; r_v <= 1'b0; end
            else begin
                for (int l = 0; l < T; l = l + 1) if (sp_rr[l]) rd_pend[l] <= 1'b0;
                r_v <= g_any;
                if (g_any) begin rd_pend[g_sel] <= 1'b1; r_sel <= g_sel; end
            end
        end
        always @(*) begin
            for (int l = 0; l < T; l = l + 1) begin
                sp_rr[l] = r_v && r_sel == l;
                sp_rd[l] = yt_q;
            end
        end
        // stores: one lane a cycle into band_ctl_sw's list queue
        reg lw_v; reg [14:0] lw_a; reg [15:0] lw_d; reg [1:0] lw_s;
        wire lw_rdy;
        always @(*) begin
            lw_v = 1'b0; lw_a = 15'd0; lw_d = 16'd0; lw_s = 2'd0;
            for (int l = T - 1; l >= 0; l = l - 1)
                if (sp_wv[l]) begin lw_v = 1'b1; lw_a = sp_wa[l][14:0]; lw_d = sp_wd[l]; lw_s = 2'(l); end
            for (int l = 0; l < T; l = l + 1) sp_wr[l] = lw_rdy && lw_s == l;
        end
        wire b_req, b_we; wire [20:0] b_addr; wire [5:0] b_nb; wire [31:0] b_wdata;
        band_ctl_sw #(.CB(CB), .BHB(BHB), .FB_W(FB_W), .FB_H(FB_H), .PP(PP), .YTB(YTB)) ctl (
            .clk(clk), .reset(reset), .fb_base(fb_base), .r_base(r_base), .b_base(b_base),
            .cmd_bin(cmd && reg_wdata[0]), .cmd_frame(cmd && reg_wdata[2]), .cmd_render(cmd && reg_wdata[3]),
            .bin_busy(bin_busy), .render_busy(render_busy),
            .h_k(h_k), .h_rword(h_rword), .h_by0(h_by0), .h_by1(h_by1), .hw_we(hw_we), .hw_addr(hw_addr), .hw_data(hw_data),
            .cur_id(cur_id), .tri_go(tri_go), .tri_pend(tri_pend), .pipe_idle(pipe_idle),
            .band_y0(band_y0), .band_set(band_set),
            .yt_we(yt_we), .yt_wa(yt_wa), .yt_wd(yt_wd),
            .k_go(k_go), .k_started(k_started), .n_tri(n_tri),
            .lw_valid(lw_v), .lw_addr(lw_a), .lw_data(lw_d), .lw_ready(lw_rdy),
            .fl_set(fl_set), .fl_line(fl_line), .fl_k(fl_k), .fl_rdata(fl_rdata),
            .clr_go(clr_go), .clr_set(clr_set), .clr_busy(clearing),
            .m_req(b_req), .m_we(b_we), .m_addr(b_addr), .m_nb(b_nb), .m_ack(a_ack[1]),
            .m_wr_next(a_wr_next[1]), .m_wdata(b_wdata), .m_rd_valid(a_rd_valid[1]), .m_rdata(m_rdata),
            .m_done(a_done[1]), .n_tri_bands(n_tri_bands));
        always @(*) begin a_req[1] = b_req; a_we[1] = b_we; a_addr[1] = b_addr; a_nb[1] = b_nb; a_wdata[1] = b_wdata; end
        assign cf_pop = 1'b0;
    end else if (BAND) begin : bandc
        // record view of the shadow registers: every write to one of them also goes into this
        // LUT RAM at its record word (band_ctl writes the record to SDRAM from it)
        function automatic [4:0] recw(input [4:0] a);
            case (a)
                5'd25: recw = 5'd1;
                5'd3: recw = 5'd2;  5'd4: recw = 5'd3;  5'd5: recw = 5'd4;
                5'd12: recw = 5'd5; 5'd13: recw = 5'd6; 5'd14: recw = 5'd7;
                5'd2: recw = 5'd8;
                5'd6: recw = 5'd9;  5'd7: recw = 5'd10; 5'd8: recw = 5'd11;
                5'd9: recw = 5'd12; 5'd10: recw = 5'd13; 5'd11: recw = 5'd14;
                5'd15: recw = 5'd16; 5'd16: recw = 5'd17; 5'd17: recw = 5'd18;
                5'd18: recw = 5'd19; 5'd19: recw = 5'd20; 5'd20: recw = 5'd21;
                default: recw = 5'd31;
            endcase
        endfunction
        reg [31:0] rec [0:31];
        // ATTR = 0: CDATA words go to record words 16..31
        wire [4:0] rec_wa = (!ATTR && rw_addr == 5'd12) ? 5'd16 + {1'b0, ck} : recw(rw_addr);
        always @(posedge clk) if (rw_we) rec[rec_wa] <= rw_wdata;
        wire [4:0] h_k; wire [2:0] cf_k;
        wire [31:0] h_rword = rec[h_k];
        wire [31:0] cf_rword = cq_w[cq_rp][cf_k];
        wire cmd = reg_we && reg_addr == 5'd1;
        (* keep *) wire [31:0] n_tri_bands, n_carry;
        wire b_req, b_we; wire [20:0] b_addr; wire [5:0] b_nb; wire [31:0] b_wdata;
        band_ctl #(.CB(CB), .BHB(BHB), .FB_W(FB_W), .FB_H(FB_H), .PP(PP), .EW(EW), .ATTR(ATTR)) ctl (
            .clk(clk), .reset(reset), .fb_base(fb_base), .r_base(r_base), .b_base(b_base), .a_base(a_base),
            .cmd_bin(cmd && reg_wdata[0]), .cmd_frame(cmd && reg_wdata[2]), .cmd_render(cmd && reg_wdata[3]),
            .bin_busy(bin_busy), .render_busy(render_busy),
            .h_k(h_k), .h_rword(h_rword), .h_by0(h_by0), .hw_we(hw_we), .hw_addr(hw_addr), .hw_data(hw_data),
            .cur_id(cur_id), .tri_go(tri_go), .tri_pend(tri_pend), .pipe_idle(pipe_idle),
            .band_y0(band_y0), .band_set(band_set),
            .cf_valid(cq_v[cq_rp]), .cf_k(cf_k), .cf_rword(cf_rword), .cf_pop(cf_pop),
            .fl_set(fl_set), .fl_line(fl_line), .fl_k(fl_k), .fl_rdata(fl_rdata),
            .clr_go(clr_go), .clr_set(clr_set), .clr_busy(clearing),
            .m_req(b_req), .m_we(b_we), .m_addr(b_addr), .m_nb(b_nb), .m_ack(a_ack[1]),
            .m_wr_next(a_wr_next[1]), .m_wdata(b_wdata), .m_rd_valid(a_rd_valid[1]), .m_rdata(m_rdata),
            .m_done(a_done[1]), .n_tri_bands(n_tri_bands), .n_carry(n_carry));
        always @(*) begin a_req[1] = b_req; a_we[1] = b_we; a_addr[1] = b_addr; a_nb[1] = b_nb; a_wdata[1] = b_wdata; end
    end else begin : noband
        assign bin_busy = 1'b0; assign render_busy = 1'b0;
        assign k_go = 1'b0; assign n_tri = 16'd0;
        assign hw_we = 1'b0; assign hw_addr = 5'd0; assign hw_data = 32'd0;
        assign cur_id = 16'd0; assign tri_go = 1'b0; assign band_y0 = '0; assign band_set = 1'b0;
        assign cf_pop = 1'b0;
        assign fl_set = 1'b0; assign fl_line = '0; assign fl_k = 8'd0;
        assign clr_go = 1'b0; assign clr_set = 1'b0;
        always @(*) begin a_req[1] = 1'b0; a_we[1] = 1'b0; a_addr[1] = 21'd0; a_nb[1] = 6'd1; a_wdata[1] = 32'd0; end
    end endgenerate

    assign busy = tc_busy || scan_busy || scanning || pl_busy || (|running) || emit_valid || (|w_mask) || clearing || clear_go || render_busy;
endmodule
