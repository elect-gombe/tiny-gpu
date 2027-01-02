`default_nettype none
// a colour over what is there (rgb565): a = 31: all of it. (s w + d (32 - w) + 16) / 32, w = a + (a >> 4); add: d + (s w + 16) / 32, at most full.
// One product a colour, d 32 + (s - d) w, in LUTs (five and six bits: a DSP would only make the wires longer)
// blend's sum in two cycles: q + (p - q) w = p w + q (32 - w), and p w + 1/2 (pw) does not wait for the old colour q (timing: the last pixel's result is the next one's q)
module blend_a (input wire clk, input wire [15:0] s, input wire [4:0] a, input wire add, output reg [32:0] pw, output reg [5:0] wq);
    wire [5:0] w = {1'b0, a} + 6'(a[4]); wire [17:0] sc = {1'b0, s[15:11], s[10:5], 1'b0, s[4:0]};
    for (genvar i = 0; i < 3; i = i + 1) begin : c
        (* syn_dspstyle = "logic" *) wire [11:0] m = sc[6*i +: 6] * w; always @(posedge clk) pw[11*i +: 11] <= 11'(m + 12'd16);
    end
    always @(posedge clk) wq <= add ? 6'd32 : 6'd32 - w;
endmodule
module blend_b (input wire [15:0] s, input wire [15:0] d, input wire [32:0] pw, input wire [5:0] wq, input wire on, output wire [15:0] y);
    wire [17:0] dc = {1'b0, d[15:11], d[10:5], 1'b0, d[4:0]}; wire [17:0] r;
    for (genvar i = 0; i < 3; i = i + 1) begin : c
        localparam [5:0] TOP = i == 1 ? 6'd63 : 6'd31;
        (* syn_dspstyle = "logic" *) wire [11:0] m = dc[6*i +: 6] * wq; wire [11:0] t = m + 12'(pw[11*i +: 11]);
        assign r[6*i +: 6] = t[11:5] > 7'(TOP) ? TOP : t[10:5];
    end
    assign y = on ? {r[16:12], r[11:6], r[4:0]} : s;
endmodule
module blend (input wire [15:0] s, input wire [15:0] d, input wire [4:0] a, input wire add, input wire on, output wire [15:0] y);
    wire [5:0] w = {1'b0, a} + 6'(a[4]);
    wire [17:0] sc = {1'b0, s[15:11], s[10:5], 1'b0, s[4:0]}, dc = {1'b0, d[15:11], d[10:5], 1'b0, d[4:0]}; wire [17:0] r;
    for (genvar i = 0; i < 3; i = i + 1) begin : c
        wire [5:0] p = sc[6*i +: 6], q = dc[6*i +: 6]; localparam [5:0] TOP = i == 1 ? 6'd63 : 6'd31;
        wire signed [6:0] e = $signed({1'b0, p}) - $signed({1'b0, add ? 6'd0 : q});
        (* syn_dspstyle = "logic" *) wire signed [13:0] m = e * $signed({1'b0, w});
        wire signed [13:0] t = $signed({3'b000, q, 5'd16}) + m;             // 0 .. 4048 and a half
        assign r[6*i +: 6] = t[12:5] > 8'(TOP) ? TOP : t[10:5];
    end
    assign y = on ? {r[16:12], r[11:6], r[4:0]} : s;
endmodule

// raster.sv for a warp of 8 lanes: two quads a warp (of one triangle or two), DDR3 ports, wide records, a texture cache a quad.
// Made from raster.sv (BAND = 1, ATTR = 0, PAIRS = 1, BANDS12, FPIN, no host submit); comments that are not here are there.
module raster_x #(
    parameter MA = 21,             // bits of a memory address (32-bit words): 21: 8 MB, 26: 256 MB
    parameter CORES = 1, parameter CORE = 0,
    parameter QF = 8,              // quads waiting for a warp (ATTR = 0; a power of two; 0: none)
    parameter FPIN = 0,            // 1 (ATTR = 0, FPRF core): x, y also as FP32 to F0, F1; a second read port on the constants (one BSRAM)
    parameter WARPS = 4,
    parameter T = 8,
    parameter NQ = (T > 8) ? 12 : 3,              // cycles a lone quad waits for a second one to share its warp
    parameter D = 16,
    parameter FB_W = 128,          // power of two
    parameter FB_H = 96,
    parameter TEX_AB = 12,
    parameter EW = 26,             // edge function bits (signed)
    parameter TEX_INIT = "",       // optional $readmemh file for the texture (FPGA builds)
    parameter PAIR = 0,            // 1: register files take a pair write (preload 2 registers a cycle)
    parameter QSKIP = 0,           // 1: look at the next quad too and step over two empty quads at once
    parameter TEXC = 0,            // 1: texture in SDRAM behind tex_cache.sv (up to 256 x 256)
    parameter TILE = 0,            // 1 (BAND, BHB = 3, T = 32): tiles of 64 x 64 pixels (band_ctl.sv), FB_W x FB_H up to 1024 x 1024
    parameter BAND = 0,            // 1: band rendering (band_ctl.sv): frame in SDRAM, FB_W x FB_H up to 1023
    parameter PAIRS = 0,           // band_ctl: a record is two triangles (two constant slots)
    parameter SREC = 0,            // band_ctl: shorter records (2; 3: kind 2 is as short as kind 3)
    parameter RNB = 5,
    parameter SLB = (T > 16) ? 6 : 5, // log2 constant slots (16 words each; up to 5, a block RAM of 512 words)
    parameter BLD = 0,             // 1: see-through triangles: a record whose word 12 has bit 29 is mixed with what is there, and leaves the depth alone.
                                   // The colour register's bits 31:27 say how much of the colour goes in (0 .. 31; 31 is all of it), bit 16: it is added.
                                   // Such records come last in the list, in the order to draw them, with the depth class 15 (their y word's bits 19:16)
    parameter WQ = 8,              // quads of a row the walker looks at in a cycle (8 or 4): 42 or 21 multipliers
    parameter RQ = 4,              // band_ctl: triangle records read ahead (2 or 4)
    parameter BANDS12 = 1,         // with BAND, BHB = 3, 320 wide: 12 lines a band instead of 8, in the same block RAMs
    parameter BHB = 3,             // with BAND: log2 band height
    parameter PP = 1,              // with BAND: two band buffers (draw one while the other is written out)
    parameter ZS = 1,              // with BAND and PP: one Z buffer (half the Z BSRAMs), cleared before each band
    parameter TCTS = 2,            // with TEXC: log2 texture tile side (2: 4 x 4, 3: 8 x 8)
    parameter TCWAYS = 1,          // with TEXC: cache ways
    parameter HALF = 0,            // the SDRAM runs at half of clk
    parameter TEXUP = 1,           // TEXC: 0 no texture upload through TEXDATA (the host writes the texture to SDRAM)
    parameter SUBMIT = 1,          // BAND: 0 no host triangle submit (a GPU program writes the records)
    parameter QMG = 0,             // 1 (TILE, T = 16, FPIN): two quads of one triangle that leave each other room share their four lanes, behind the early depth test. Lanes beside each other may then be
                                   // pixels far apart: CTRL bit 6 stops it for a program that looks at its neighbours (fwidth, dFdx, dFdy)
    parameter ATTR = 1             // 1: z / u / v interpolated here and preloaded; 0: the shader computes
                                   // them from the triangle's constants: preload R1 their base (LDC), R2 x, R3 y
) (
    input wire clk,
    input wire clk2,                // twice clk, rising edges together: the constants are written on it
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
    output reg [$clog2(T):0] warp_threads [WARPS-1:0],      // four a quad: a warp may start with fewer than T / 4. The other lanes' registers have what an older quad left, of another drawing even: they must not load (from an address of the shared memory that nobody fills the load never ended), store, vote or branch
    output wire [9:0] warp_pc [WARPS-1:0],
    input wire [WARPS-1:0] warp_done,
    output reg [WARPS-1:0] preload_we,
    output reg [RNB-1:0] preload_ra,
    output reg [D-1:0] preload_d [T-1:0],
    output reg preload_wide,                   // also write preload_d_hi to register preload_ra + 1
    output reg [D-1:0] preload_d_hi [T-1:0],
    output wire [1:0] preload_nx,              // there is something to write in the next cycle; [1]: F registers too
    input wire preload_ok,                     // the core writes the preload this cycle (else hold it)

    // texture port of the core
    input wire [TEX_AB-1:0] tex_raddr_a,
    input wire [TEX_AB-1:0] tex_raddr_b,
    output reg [D-1:0] tex_rdata_a,
    output reg [D-1:0] tex_rdata_b,

    // texture requests of the core (TEXC = 1)
    input wire tq_valid,
    input wire [((WARPS > 1) ? $clog2(WARPS) : 1)-1:0] tq_w,
    input wire [RNB-1:0] tq_rd,
    input wire [15:0] tq_a [T-1:0],
    input wire tq_l,                           // TEX.L: between the four texels around the place
    input wire [7:0] tq_f [T-1:0],             // where between them, 16ths: {v, u}
    input wire [(T+3)/4-1:0] tq_lf, input wire [31:0] tq_x [T-1:0],      // (tq_lf: with tq_valid in it, a copy for every four lanes) TEX.LF: u, v are FP32, 1.0 the whole side; the upper halves of v, u
    output wire tq_pop,
    output wire tr_valid, output wire [(T+3)/4-1:0] tr_v2,       // tr_v2: the same from registers of their own, one for four lanes (timing)
    output wire [((WARPS > 1) ? $clog2(WARPS) : 1)-1:0] tr_w,
    output wire [RNB-1:0] tr_rd,
    output wire [D-1:0] tr_d [T-1:0],
    input wire tr_ready,                       // the core takes tr_* this cycle

    // DDR3 ports: 0, 1 textures (128 bits), 2 records (128), 3 write-out (32), 4 y table (32), 5 write-out of the odd lines (32)
    output wire [5:0] x_req, output wire [5:0] x_we, output wire [MA-1:0] x_addr [5:0], output wire [5:0] x_nb [5:0], output wire [31:0] x_wdata, output wire [31:0] x_wdata2,
    input wire [5:0] x_ack, input wire x_wr_next, input wire x_wr_next2, input wire [5:0] x_rd_valid, input wire [127:0] x_rdata [5:0], input wire [5:0] x_done,
    output wire reg_ready,          // the host may write a register this cycle
    // groups of passes (band_ctl.sv GRP); sw_rdy: nothing is drawn, the next pass may be put in
    input wire [3:0] grp, input wire pt_we, input wire [1:0] pt_f, input wire [3:0] pt_i, input wire [31:0] pt_d, output wire sw_req, output reg sw_rdy, output wire [3:0] sw_p, input wire sw_done,

    // EMIT holding register of the core
    input wire emit_pre,                       // EMIT in EXEC: latch its quad's origin and coverage
    input wire [((WARPS > 1) ? $clog2(WARPS) : 1)-1:0] emit_pre_w,
    input wire emit_valid,
    input wire [((WARPS > 1) ? $clog2(WARPS) : 1)-1:0] emit_w,
    input wire [D-1:0] emit_color [T-1:0],
    input wire [D-1:0] emit_z [T-1:0],
    output wire emit_ok, output wire [WARPS-1:0] emit_okw, input wire [5:0] emit_a [T-1:0],

    // colour buffer read-back, on its own clock (the video clock on the board)
    input wire fb_clk,
    input wire [$clog2(FB_W*FB_H)-1:0] fb_raddr,
    output wire [15:0] fb_rdata,

    // constant memory (ATTR = 0): 8 slots of 16 32-bit words, one slot per triangle in flight.
    // The host (or band_ctl) writes the next triangle's words to CDATA (12) in order; CMD draw
    // closes the slot. The core reads with LDC (address a cycle before the data).
    input wire [10:0] c_raddr [T/4-1:0], input wire c_t16,      // c_t16: number 16 .. 27 of the triangle (CTRL bit 5)
    input wire [1:0] c_ty [T/4-1:0],                             // SREC: the kind of its record (what R1 got in bits 11:10)
    output wire [31:0] c_q [T/4-1:0],
    output wire [31:0] c2_q [T/4-1:0],                    // the word before c_q's
    output wire preload_f_we,                  // FPIN: the pixel's x, y as FP32 for F0, F1, beside the first two steps
    output wire [RNB-1:0] preload_fa,
    output wire [31:0] preload_fd [T-1:0]
);
    localparam WB = (WARPS > 1) ? $clog2(WARPS) : 1;
    localparam CB = BAND ? 10 : 8;     // coordinate bits
    localparam XB = $clog2(FB_W);
    // BANDS12: bands of 12 lines (BHB = 3). A bank then holds its 6 x 160 pixels without gaps, in the 1024 words that 8 lines of 256 took
    localparam H12 = BAND && BANDS12 && (BHB == 3) && (FB_W == 320) && !TILE;
    localparam YB = BAND ? (TILE ? 6 : H12 ? 4 : BHB) : $clog2(FB_H);
    localparam XL = TILE ? 6 : XB;                             // columns in the buffer
    localparam HX = H12 || TILE, CELLS = TILE ? 1024 : 960;    // a bank's words without gaps
    localparam RW = TILE ? 5 : 3;                              // the walker's row in the band
    localparam N = FB_W * FB_H;
    localparam AB = $clog2(N);

    // ------------------------------------------------------------------
    // Host registers
    // ------------------------------------------------------------------
    reg mode;
    reg r28;                           // CTRL bit 5: records of 64 words, 28 numbers a triangle (band_ctl)
    reg mno;                           // CTRL bit 6: quads stay by themselves (QMG)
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
    reg signed [EW-1:0] edx [0:2];
    reg signed [EW-1:0] edy [0:2];
    reg [31:0] adx [0:2];
    reg [31:0] ady [0:2];
    reg [TEX_AB-1:0] tex_waddr;
    reg [MA-1:0] up_addr;                // TEXC: SDRAM word address of the next upload chunk
    reg [MA-1:0] tex_base;
    reg [3:0] tex_lw, tex_lh;
    reg tex_inval;
    reg [15:0] clear_color;
    reg [9:0] entry;
    assign raster_mode = mode;

    // BAND: while rendering, band_ctl loads triangles into the shadow registers through the
    // same decode (hw_*); the host only writes them while binning
    wire [31:0] bc_org; reg [31:0] h_org;     // the first vertex {y, x} (12.4) of the triangle waiting, being scanned
    wire box_we, eg_we; wire [4*CB-1:0] box; wire [1:0] eg_i; wire [15:0] eg_a, eg_b; wire [EW-1:0] eg_e;
    wire hw_we; wire [4:0] hw_addr; wire [31:0] hw_data;
    wire rw_we = reg_we || hw_we;
    wire [4:0] rw_addr = hw_we ? hw_addr : reg_addr;
    wire [31:0] rw_wdata = hw_we ? hw_data : reg_wdata;
    reg [MA-1:0] fb_base, r_base, b_base, a_base;
    reg [18:0] size;                   // TILE: the picture, register 2: keep << 18 (the old colours stay: band_ctl.sv) | 1 << 17 | 1 << 16 | ((lines - 1) & 63) << 8 | (tiles down - 1) << 4 | (tiles across - 1); after a reset FB_W x FB_H
    reg clear_go;
    always @(posedge clk) begin
        clear_go <= 1'b0;
        tex_inval <= 1'b0;
        if (reset) begin
            size <= {3'b011, 2'b00, 6'(FB_H - 1), 4'((FB_H - 1) / 64), 4'((FB_W - 1) / 64)};
            tex_base <= MA'(0);
            tex_lw <= 4'd6; tex_lh <= 4'd6;
            mode <= 1'b0; r28 <= 1'b0; mno <= 1'b0;
            npre <= 3'd5;
            tex_waddr <= 0;
            clear_color <= 16'h0000;
            entry <= 10'd0;
        end else if (rw_we) begin
            case (rw_addr)
                5'd0: begin
                    mode <= reg_wdata[0]; r28 <= reg_wdata[5]; mno <= reg_wdata[6];
                    npre <= (reg_wdata[3:1] == 3'd0 || reg_wdata[3:1] > 3'd5) ? 3'd5 : reg_wdata[3:1];
                end
                5'd1: clear_go <= rw_wdata[1] && !BAND;
                5'd2: if (TILE) size <= rw_wdata[18:0]; else if (BAND) begin h_bx0 <= rw_wdata[CB-1:0]; h_bx1 <= rw_wdata[16+CB-1:16]; end
                      else begin h_bx0 <= rw_wdata[7:0]; h_bx1 <= rw_wdata[15:8]; h_by0 <= rw_wdata[23:16]; h_by1 <= rw_wdata[31:24]; end
                5'd25: if (BAND) begin h_by0 <= rw_wdata[CB-1:0]; h_by1 <= rw_wdata[16+CB-1:16]; end
                5'd28: fb_base <= rw_wdata[MA-1:0];
                5'd29: r_base <= rw_wdata[MA-1:0];
                5'd30: b_base <= rw_wdata[MA-1:0];
                5'd31: a_base <= rw_wdata[MA-1:0];
                5'd3, 5'd4, 5'd5: h_e0[rw_addr - 5'd3] <= rw_wdata[EW-1:0];
                5'd6, 5'd7, 5'd8: h_edx[rw_addr - 5'd6] <= rw_wdata[EW-1:0];
                5'd9, 5'd10, 5'd11: h_edy[rw_addr - 5'd9] <= rw_wdata[EW-1:0];
                5'd12, 5'd13, 5'd14: h_a0[rw_addr - 5'd12] <= rw_wdata;      // (ATTR = 0: 12: the frame's constants)
                5'd15, 5'd16, 5'd17: h_adx[rw_addr - 5'd15] <= rw_wdata;
                5'd18, 5'd19, 5'd20: h_ady[rw_addr - 5'd18] <= rw_wdata;
                5'd21: begin tex_waddr <= reg_wdata[TEX_AB-1:0]; tex_inval <= 1'b1; end
                5'd26: begin tex_base <= reg_wdata[MA-1:0]; tex_inval <= 1'b1; end
                5'd27: begin tex_lw <= reg_wdata[3:0]; tex_lh <= reg_wdata[7:4]; tex_inval <= 1'b1; end
                5'd22: tex_waddr <= tex_waddr + 1'b1;
                5'd23: clear_color <= reg_wdata[15:0];
                5'd24: entry <= reg_wdata[9:0];
                default: ;
            endcase
        end
        if (box_we) begin {h_by1, h_by0, h_bx1, h_bx0} <= box; h_org <= bc_org; end
        if (eg_we) begin
            h_e0[eg_i] <= eg_e; h_edx[eg_i] <= {{(EW-16){eg_a[15]}}, eg_a}; h_edy[eg_i] <= {{(EW-16){eg_b[15]}}, eg_b};
        end
    end

    // ATTR = 0, BAND: band_ctl's edge unit writes them
    // (the last write wins over the case above; the host does not write while it renders)
    wire tex_we = reg_we && reg_addr == 5'd22;
    wire tc_busy;

    // ---- textures: two caches (up to 16 lanes: one), each looks up its half of the warp's lanes: a quad a cycle, or (TEX.L) the four texels around one lane's place, blended.
    // One TEX waits in registers (in LUT RAMs, eight of them were 770 LUTs); the warp gets its texels when both caches have sent their last.
    localparam G = T / 4, NTC = (T > 24) ? 2 : 1, KQ = (G + NTC - 1) / NTC, KW = (KQ > 4) ? 3 : 2;     // quads; of them in one cache
    (* ram_style = "distributed" *) reg [T-1:0] wt_mask [WARPS-1:0];
    reg sg_v, sg_l, sg_pl; reg [WB-1:0] sg_w; reg [T-1:0] sg_m; reg [15:0] sg_a [T-1:0]; reg [7:0] sg_f [T-1:0]; reg [31:0] sg_x [T-1:0]; reg sg_lf; reg [KW+1:0] tk;     // sg_pl: the kind of the last ones
    wire [1:0] c_busy, c_free, c_dv, c_dl; wire [WB-1:0] c_dw [1:0]; wire [KW-1:0] c_dq [1:0]; wire [3:0] c_de [1:0]; wire [15:0] c_dd [1:0][3:0];    // answers: last one, warp, quad, lanes, texels
    wire tk_go = sg_v && (&c_free) && (sg_l == sg_pl || !(|c_busy));                     // (the two kinds take turns: they come out at different times)
    wire tk_last = tk == (sg_l ? (KW+2)'(4 * KQ - 1) : (KW+2)'(KQ - 1));
    wire [KW-1:0] tk_q = sg_l ? tk[KW+1:2] : tk[KW-1:0];
    assign x_we[1:0] = 2'b00; assign x_we[5] = 1'b1; assign x_nb[5] = TILE ? 6'd4 : 6'(FB_W / 16);
    assign tq_pop = tk_go && tk_last;
    always @(posedge clk) begin
        if (tq_valid) begin
            sg_w <= tq_w; sg_m <= wt_mask[tq_w]; sg_l <= tq_l; sg_lf <= tq_lf[0];
            for (int l = 0; l < T; l = l + 1) begin sg_a[l] <= tq_a[l]; sg_f[l] <= tq_f[l]; end
        end
        for (int l = 0; l < T; l = l + 1) if (tq_lf[l / 4]) sg_x[l] <= tq_x[l];
        if (tk_go) sg_pl <= sg_l;
        if (reset) begin sg_v <= 1'b0; tk <= '0; sg_pl <= 1'b0; end
        else begin
            if (tq_pop) sg_v <= 1'b0;
            if (tq_valid) sg_v <= 1'b1;
            if (tk_go) tk <= tk_last ? '0 : tk + 1'b1;
        end
    end
    for (genvar c = 0; c < 2; c = c + 1) begin : tc
        if (c < NTC) begin : on
            (* keep *) wire [31:0] n_look, n_fill;
            wire [23:0] qa [3:0]; wire [3:0] qm;                     // the quad: {fractions, v, u}, lanes that count
            for (genvar l = 0; l < 4; l = l + 1) begin : la
                wire [23:0] m [0:(1<<KW)-1]; wire [(1<<KW)-1:0] n;
                for (genvar q = 0; q < (1 << KW); q = q + 1) begin : qu localparam I = 4 * (c * KQ + q % KQ) + l; assign m[q] = {sg_f[I], sg_a[I]}; assign n[q] = sg_m[I]; end
                assign qa[l] = m[tk_q]; assign qm[l] = n[tk_q];
            end
            wire [23:0] ln = qa[tk[1:0]];
            // a bilinear one: the lane's place in a register, then two steps to 16ths of a texel (or as it came), then the four texels; one lane a cycle, and
            // because the lanes go one after the other one pair of converters serves all of them
            wire [31:0] xm [0:(4<<KW)-1]; for (genvar q = 0; q < (4 << KW); q = q + 1) begin : qx assign xm[q] = sg_x[4 * (c * KQ + (q / 4) % KQ) + q % 4]; end
            localparam MB = 4 + KW + WB;                                 // {last, quad, lane, warp, the lane counts}
            wire [31:0] xh = xm[tk]; reg [25:0] pu, pv; reg [11:0] iu, iv; reg pf; reg [2:0] pp; reg [MB-1:0] pm [2:0]; wire [13:0] ku, kv12;
            always @(posedge clk) begin
                pu <= {xh[15:0], ln[7:0], ln[19:18]}; pv <= {xh[31:16], ln[15:8], ln[23:22]}; iu <= {ln[7:0], ln[19:16]}; iv <= {ln[15:8], ln[23:20]}; pf <= sg_lf;
                pp <= reset ? 3'd0 : {pp[1:0], tk_go && sg_l}; pm[0] <= {tk_last, tk_q, tk[1:0], sg_w, qm[tk[1:0]]}; pm[1] <= pm[0]; pm[2] <= pm[1];
            end
            uv_fix xu (.clk(clk), .x(pu), .lw(tex_lw), .raw(!pf), .i(iu), .y(ku)), xv (.clk(clk), .x(pv), .lw(tex_lh), .raw(!pf), .i(iv), .y(kv12));
            wire [9:0] u0 = ku[13:4], v0 = kv12[13:4], u1 = u0 + 10'd1, v1 = v0 + 10'd1; wire bl = pp[2]; wire [MB-1:0] bm = pm[2];
            wire [19:0] ca [3:0]; for (genvar l = 0; l < 4; l = l + 1) begin : cc assign ca[l] = !bl ? {2'd0, qa[l][15:8], 2'd0, qa[l][7:0]} : {(l >= 2) ? v1 : v0, (l % 2 == 1) ? u1 : u0}; end
            localparam TB = 12 + KW + WB;                                // {last, kind, quad, lane, warp, fractions}
            wire rv, cb; wire [TB-1:0] rt; wire [15:0] rd [3:0];
            tex_cache_w #(.MA(MA), .TB(TB), .NS(8)) cache (.clk(clk), .reset(reset), .tw(tex_lw), .th(tex_lh), .tbase(tex_base), .inval(tex_inval), .busy(cb), .q_n(2'(pp[0]) + 2'(pp[1]) + 2'(pp[2])), .q_free(c_free[c]),
                .q_valid(bl || (tk_go && !sg_l)), .q_t(bl ? {bm[MB-1], 1'b1, bm[1 +: WB + KW + 2], kv12[3:0], ku[3:0]} : {tk_last, 1'b0, tk_q, 2'd0, sg_w, 8'd0}), .q_a(ca), .q_en(bl ? {4{bm[0]}} : qm), .r_valid(rv), .r_t(rt), .r_d(rd),
                .m_req(x_req[c]), .m_addr(x_addr[c]), .m_nb(x_nb[c]), .m_ack(x_ack[c]), .m_rd_valid(x_rd_valid[c]), .m_rdata(x_rdata[c]), .n_look(n_look), .n_fill(n_fill));
            // the blend and what goes with it
            wire [15:0] by; bilerp mix (.clk(clk), .t(rd), .fu(rt[3:0]), .fv(rt[7:4]), .y(by));
            reg [1:0] bv; reg [WB+KW+2:0] b0, b1;                      // {last, quad, lane, warp}
            always @(posedge clk) begin bv <= reset ? 2'b00 : {bv[0], rv && rt[TB-2]}; b0 <= {rt[TB-1], rt[8 +: WB + KW + 2]}; b1 <= b0; end
            wire kv = rv && !rt[TB-2];
            // (the answer in registers: from the cache to the lanes it is half the chip; timing)
            reg av, al; reg [WB-1:0] aw; reg [KW-1:0] aq; reg [3:0] ae; reg [15:0] ad [3:0];
            always @(posedge clk) begin
                av <= !reset && (bv[1] || kv); al <= o[WB+KW+2]; aw <= o[WB-1:0]; aq <= o[WB+2 +: KW];
                for (int l = 0; l < 4; l = l + 1) begin ad[l] <= bv[1] ? by : rd[l]; ae[l] <= !reset && (bv[1] ? o[WB +: 2] == 2'(l) : kv); end
            end
            assign c_dv[c] = av;
            wire [WB+KW+2:0] o = bv[1] ? b1 : {rt[TB-1], rt[8 +: WB + KW + 2]};
            assign c_dl[c] = al; assign c_dw[c] = aw; assign c_dq[c] = aq;
            for (genvar l = 0; l < 4; l = l + 1) begin : dd assign c_dd[c][l] = ad[l]; assign c_de[c][l] = ae[l]; end
            assign c_busy[c] = cb || rv || (|bv) || (|pp) || av;
        end else begin : off
            assign c_busy[c] = 1'b0; assign c_free[c] = 1'b1; assign c_dv[c] = 1'b0; assign c_dl[c] = 1'b0; assign c_dw[c] = '0; assign c_dq[c] = '0; assign c_de[c] = '0;
            for (genvar l = 0; l < 4; l = l + 1) begin : z assign c_dd[c][l] = 16'd0; end
            assign x_req[c] = 1'b0; assign x_addr[c] = MA'(0); assign x_nb[c] = 6'd1;
        end
    end
    reg [1:0] jv [WARPS-1:0]; (* ram_style = "distributed" *) reg [RNB-1:0] jrd [WARPS-1:0];
    localparam [1:0] JA = (NTC > 1) ? 2'b11 : 2'b01;
    reg jo; reg [(T+3)/4-1:0] jo2 /* synthesis syn_preserve = 1 */; reg [WB-1:0] jw; reg [WB-1:0] jwq [0:(T+3)/4-1] /* synthesis syn_preserve = 1 */; wire jp = jo && tr_ready;
    always @(posedge clk) begin              // (a register: from here it goes through the write port's choice to every lane; timing)
        if (tq_valid) jrd[tq_w] <= tq_rd;
        jo <= 1'b0; jo2 <= '0;
        for (int w = WARPS - 1; w >= 0; w = w - 1) if (jv[w] == JA && !(jp && jw == WB'(w)) && !reset) begin jo <= 1'b1; jo2 <= '1; jw <= WB'(w); for (int q = 0; q < (T+3)/4; q = q + 1) jwq[q] <= WB'(w); end
    end
    assign tr_valid = jo; assign tr_v2 = jo2; assign tr_w = jw; assign tr_rd = jrd[jw];
    // (a lane is always looked up by the same cache: one small RAM a lane, one write port)
    for (genvar l = 0; l < T; l = l + 1) begin : jl
        localparam C = l / 4 / KQ;
        (* ram_style = "distributed" *) reg [15:0] jd [0:WARPS-1];
        always @(posedge clk) if (c_de[C][l % 4] && c_dq[C] == KW'(l / 4 - C * KQ)) jd[c_dw[C]] <= c_dd[C][l % 4];
        assign tr_d[l] = jd[jwq[l / 4]];
    end
    always @(posedge clk) begin
        if (jp) jv[jw] <= '0;
        for (int c = 0; c < 2; c = c + 1) if (c_dv[c] && c_dl[c]) jv[c_dw[c]][c] <= 1'b1;
        if (reset) for (int w = 0; w < WARPS; w = w + 1) jv[w] <= '0;
    end
`ifdef TINYGPU_STATS
    reg [WARPS-1:0] jt;
    always @(posedge clk) if (reset) jt <= '0;
    else begin
        if (jp) jt[jw] <= 1'b0;
        if (tq_valid) begin jt[tq_w] <= 1'b1; if (jt[tq_w] || (sg_v && !tq_pop)) $display("ERROR raster_x: a TEX too many, t=%0t warp %0d waits %b held %b of %0d, step %0d", $time, tq_w, jt, sg_v, sg_w, tk); end
    end
`endif
    assign reg_ready = 1'b1;
    assign tc_busy = (|c_busy) || sg_v;
    always @(*) begin tex_rdata_a = '0; tex_rdata_b = '0; end

    // ------------------------------------------------------------------
    // Scanner
    // ------------------------------------------------------------------
    // Triangles come from tri_setup.sv. The walker looks at WQ quads (2 WQ x 2 pixels) of a row a cycle; windows with a covered pixel wait in
    // a queue; the covered quads are taken from it one by one, a cycle each, and meet the early Z test on their way to the launcher's queue.
    localparam WF = 4;
    localparam EZ = 1;
    wire tz_near; wire tri_busy;
    wire ts_v, ts_ready; wire [CB-1:0] ts_x0, ts_x1, ts_y0, ts_y1; wire signed [EW-1:0] ts_e [0:2]; wire signed [15:0] ts_a [0:2], ts_b [0:2];
    wire [31:0] ts_org; wire [15:0] ts_z; wire [SLB-1:0] ts_slot;
    wire rt_v, rt_ready, rt_neg; wire [31:0] rt_p0, rt_p1, rt_p2; wire [15:0] rt_z;
    wire [CB-1:0] band_y0, band_x0;
    wire band_set, band_set2;                     // the band buffer of the band being walked
    wire slot_ok;                      // no warp holds the constant slot the next record goes to
    wire rec_got, rec_take;
    reg [SLB-1:0] pslot, n_slot;       // slot of the record being read; of the next triangle taken
    tri_setup #(.CB(CB), .EW(EW), .SLB(SLB), .FB_W(TILE ? 1024 : FB_W), .FB_H(TILE ? 1024 : FB_H), .TILE(TILE), .BH(TILE ? 64 : 12)) setup (.clk(clk), .reset(reset), .band_y0(band_y0), .band_x0(band_x0),
        .i_v(rt_v), .i_ready(rt_ready), .i_p0(rt_p0), .i_p1(rt_p1), .i_p2(rt_p2), .i_neg(rt_neg), .i_z(rt_z), .i_slot(n_slot),
        .o_v(ts_v), .o_ready(ts_ready), .o_x0(ts_x0), .o_x1(ts_x1), .o_y0(ts_y0), .o_y1(ts_y1), .o_e(ts_e), .o_a(ts_a), .o_b(ts_b), .o_org(ts_org), .o_z(ts_z), .o_slot(ts_slot),
        .busy(tri_busy), .near_s(pslot), .near_n(SLB'(2 * RQ + 1)), .near(tz_near));
    always @(posedge clk)
        if (reset) begin pslot <= '0; n_slot <= '0; end
        else begin
            if (rec_got) pslot <= pslot + SLB'(2);
            if (rec_take) n_slot <= n_slot + 1'b1;
        end
    // the walker
    reg scanning; wire tri_pend = ts_v;
    reg [CB-1:0] wx, wy, sx0, sx1, sy1; reg [RW-1:0] w_row;
    reg signed [EW-1:0] sd4 [0:2];     // sdy + 4 sdx, added up as they come (timing)
    reg signed [EW-1:0] ec [0:2], er [0:2], sdx [0:2], sdy [0:2];     // edge values at the window's first pixel, at the next row's start; steps
    reg [31:0] s_org; reg [15:0] s_z; reg [SLB-1:0] s_slot;
    wire [4*WQ-1:0] wcov;
    genvar gl, gi;
    // The signs of the three edges at the window's pixels, upper row (nu) and lower (nd). A multiplier's 48-bit adder does a pixel of either row at
    // once: {base of the lower row, ec} + sdx * {column - base's column, column}. The upper row's half is 2^(EW-1) higher, so it never borrows.
    wire [2*WQ-1:0] nu [2:0], nd [2:0];
    for (gi = 0; gi < 3; gi = gi + 1) begin : eg
        wire signed [EW-1:0] dx4 = sdx[gi] <<< 2, dx8 = sdx[gi] <<< 3; wire signed [EW-1:0] b0 = ec[gi] + sdy[gi], b4 = ec[gi] + sd4[gi], b8 = b0 + dx8, b12 = b8 + dx4, u8 = ec[gi] + dx8;
        assign nu[gi][0] = ec[gi][EW-1]; assign nd[gi][0] = b0[EW-1];
        if (WQ == 8) begin : mid assign nu[gi][8] = u8[EW-1]; assign nd[gi][8] = b8[EW-1]; end
        for (gl = 1; gl < 2 * WQ; gl = gl + 1) if (gl != 8) begin : px
            edge2 #(.K0(gl), .K1(gl < 8 ? gl - 4 : gl - 12)) u (.d(sdx[gi][15:0]), .b0(24'(ec[gi])), .b1(24'(gl < 8 ? b4 : b12)), .n0(nu[gi][gl]), .n1(nd[gi][gl]));
        end
    end
    if (EW > 24 || (WQ != 8 && WQ != 4)) begin : bad initial $error("the walker is made for 24 bits and 8 or 4 quads"); end
    for (gl = 0; gl < 2 * WQ; gl = gl + 1) begin : wc
        wire [CB:0] px = {1'b0, wx} + gl;
        wire [2:0] n0 = {nu[2][gl], nu[1][gl], nu[0][gl]}, n1 = {nd[2][gl], nd[1][gl], nd[0][gl]};
        wire in = px <= {1'b0, sx1};
        assign wcov[4*(gl/2) + gl%2] = in && n0 == 3'd0;
        assign wcov[4*(gl/2) + 2 + gl%2] = in && n1 == 3'd0 && wy != sy1;
    end
    localparam WE = 16 + 32 + SLB + RW + 2 * CB + 4 * WQ;
    reg wh_v;                                       // there is a window at the head
    reg [2:0] wf_w, wf_r; wire [2:0] wf_n = wf_w - wf_r; wire wf_any = wf_n != 3'd0 || wh_v;
    reg wp_v; reg [WE-1:0] wp;                      // a window on its way into wf, a cycle after the walk (timing: coverage first, then whether any)
    wire wp_go = wp_v && (|wp[4*WQ-1:0]);
    wire wf_full = wf_n[2] || (wf_n == 3'd3 && wp_v);
    reg [WE-1:0] wf [0:WF-1];
    wire w_adv = scanning && !wf_full;             // (timing: an empty window waits for room too, so the walk does not depend on the coverage)
    reg w_lastx, w_lasty, w_onex;                  // the row's, the triangle's last window; a row is one window wide. (Worked out as wx, wy change: their way leads through the setup back to the list; timing)
    wire t_onex = {1'b0, ts_x0} + 2 * WQ > {1'b0, ts_x1};
    always @(posedge clk) begin
        if (ts_ready) begin w_onex <= t_onex; w_lastx <= t_onex; w_lasty <= {1'b0, ts_y0} + 2 > {1'b0, ts_y1}; end
        else if (w_adv) begin
            if (w_lastx) begin w_lastx <= w_onex; w_lasty <= {1'b0, wy} + 4 > {1'b0, sy1}; end
            else w_lastx <= {1'b0, wx} + 4 * WQ > {1'b0, sx1};
        end
    end
    wire w_end = w_adv && w_lastx && w_lasty;
    assign ts_ready = !scanning || w_end;
    always @(posedge clk) begin
        if (reset) begin scanning <= 1'b0; wf_w <= '0; wp_v <= 1'b0; end
        else begin
            wp_v <= w_adv;
            if (wp_go) wf_w <= wf_w + 3'd1;
            if (ts_ready) scanning <= ts_v;
        end
        wp <= {s_z, s_org, s_slot, w_row, wy, wx, wcov};
        if (wp_go) wf[wf_w[1:0]] <= wp;
        if (ts_ready) begin
            wx <= ts_x0; wy <= ts_y0; sx0 <= ts_x0; sx1 <= ts_x1; sy1 <= ts_y1; w_row <= RW'((ts_y0[RW:0] - band_y0[RW:0]) >> 1); s_org <= ts_org; s_z <= ts_z; s_slot <= ts_slot;
            for (int i = 0; i < 3; i = i + 1) begin
                sdx[i] <= EW'(ts_a[i]); sdy[i] <= EW'(ts_b[i]); sd4[i] <= EW'(ts_b[i]) + (EW'(ts_a[i]) <<< 2); ec[i] <= ts_e[i]; er[i] <= ts_e[i] + EW'(ts_b[i]) + EW'(ts_b[i]);
            end
        end else if (w_adv) begin
            if (w_lastx) begin
                wx <= sx0; wy <= wy + 2; w_row <= w_row + 1'b1;
                for (int i = 0; i < 3; i = i + 1) begin ec[i] <= er[i]; er[i] <= er[i] + (sdy[i] <<< 1); end
            end else begin
                wx <= wx + 2 * WQ;
                for (int i = 0; i < 3; i = i + 1) ec[i] <= ec[i] + sdx[i] * (2 * WQ);
            end
        end
    end
    // quads out of the windows
    // (the window at the head has registers of its own, and which of its quads are left is worked out as it moves there; timing)
    reg [WE-1:0] wh; wire [WE-1:0] wh_n = wf[wf_r[1:0]]; wire w_pop; wire wh_ld = wf_n != 3'd0 && (!wh_v || w_pop);
    wire [4*WQ-1:0] wh_c = wh[4*WQ-1:0]; wire [CB-1:0] wh_x = wh[4*WQ +: CB], wh_y = wh[4*WQ+CB +: CB]; wire [RW-1:0] wh_row = wh[4*WQ+2*CB +: RW];
    wire [SLB-1:0] wh_slot = wh[4*WQ+2*CB+RW +: SLB];
    // two quads a cycle: one of an even and one of an odd quad column (x[1]), whose depths lie in different memories
    reg [WQ-1:0] w_left, w_tk; reg [2:0] w_sel [1:0]; reg [1:0] w_av;
    wire z_room; wire [1:0] z_hazard;
    wire [1:0] z_go2 = {2{wh_v && z_room}} & w_av & ~z_hazard;
    always @(*) begin
        w_av = 2'b00; w_sel[0] = '0; w_sel[1] = '0;
        for (int q = WQ - 1; q >= 0; q = q - 1) if (w_left[q]) begin w_av[wh_x[1] ^ q[0]] = 1'b1; w_sel[wh_x[1] ^ q[0]] = 3'(q); end
        w_tk = '0;
        for (int p = 0; p < 2; p = p + 1) if (z_go2[p]) w_tk[w_sel[p]] = 1'b1;
    end
    (* keep *) wire z_go = |z_go2;
    assign w_pop = z_go && (w_left & ~w_tk) == '0;
    reg [1:0] zq_v2; wire zq_v = |zq_v2; reg [3:0] covq [1:0]; reg [CB-1:0] qx [1:0]; reg [CB-1:0] qy; reg [31:0] q_org; reg [15:0] q_z; reg [SLB-1:0] q_slot;
    reg [CB-1:0] wh_qx [WQ-1:0]; always @(posedge clk) if (wh_ld) for (int q = 0; q < WQ; q = q + 1) wh_qx[q] <= wh_n[4*WQ +: CB] + CB'(2 * q);      // (each quad's column, as the window is taken over: no sum behind the choice; timing)
    wire [CB-1:0] w_qx [1:0]; for (genvar p = 0; p < 2; p = p + 1) begin : wqx assign w_qx[p] = wh_qx[w_sel[p] % WQ]; end
    always @(posedge clk) begin
        if (wh_ld) wh <= wh_n;
        if (reset) begin wf_r <= '0; wh_v <= 1'b0; zq_v2 <= 2'b00; end
        else begin
            zq_v2 <= z_go2;
            if (wh_ld) begin wf_r <= wf_r + 3'd1; wh_v <= 1'b1; for (int q = 0; q < WQ; q = q + 1) w_left[q] <= |wh_n[4*q +: 4]; end
            else begin if (w_pop) wh_v <= 1'b0; w_left <= w_left & ~w_tk; end
        end
        for (int p = 0; p < 2; p = p + 1) begin covq[p] <= wh_c[4*w_sel[p] +: 4]; qx[p] <= w_qx[p]; end
        qy <= wh_y; {q_z, q_org} <= wh[WE-1 -: 48]; q_slot <= wh_slot;
    end
    wire [1:0] q_hid; reg [1:0] qt; always @(posedge clk) qt <= reset ? 2'b00 : zq_v2 & ~q_hid;      // (seen, a cycle later: timing)
    (* keep *) wire quad_take = |qt; (* keep *) wire quad_two = &qt; (* keep *) wire z_two = &z_go2;
    // constant memory: 2 banks, the even words and the odd ones, filled 4 words at a time (a record's words 0 .. 11 and 17 .. 27, 29: slot, slot + 1), two in each half
    // of the cycle (cm_ram); every two quads of a warp have a copy, and a quad reads its word and the one before it from different banks
    wire bw_we; wire [3:0] bw_k; wire [127:0] bw_d; wire [1:0] bw_ty;
    wire cm_we = bw_we;
    // the frame's constants 16 .. 31, the same for all triangles: host register 12 writes them one after the other, from 16 on after a write to CTRL,
    // while nothing is drawn. Behind the slots (the block RAMs were half empty) each slot has 16 words more: the triangle's numbers 16 .. 27 (CTRL bit 5:
    // a record's words 32 .. 47: numbers 12 .. 27 of the first triangle, 48 .. 63: of the second); the last four of slots 0 .. 3 are the frame's constants
    function automatic [SLB+4:0] uw(input [3:0] j); uw = {1'b1, SLB'(j[3:2]), 2'b11, j[1:0]}; endfunction
    // SREC: the numbers that a shorter record does not have (kind 1, 2: 9 .. 11, 8 words: 3 .. 11) come from a table for each kind, 16 words after the 16
    // of the frame: behind slots 1 .. 3, numbers 0 .. 11 (12 .. 15 are the frame's). It stays until a picture with CTRL bit 5 is drawn
    wire cf_we = rw_we && rw_addr == 5'd12; reg [5:0] cfk; wire cf_t = SREC != 0 && (|cfk[5:4]);
    always @(posedge clk) if (reset || (reg_we && reg_addr == 5'd0)) cfk <= 6'd0; else if (cf_we) cfk <= cfk + 6'd1;
    function automatic shrt(input [1:0] ty); shrt = ty[1] && (SREC >= 3 || ty[0]); endfunction
    // the second triangle's part of words 8 .. 11 of such a record is written with the next words, which are no numbers
    wire bs = SREC != 0 && !r28 && bw_ty != 2'd0 && bw_k[2:1] == 2'b01, bs8 = shrt(bw_ty); reg [31:0] h8, h10;
    always @(posedge clk) if (bw_we && !bw_k[0]) begin h8 <= bw_d[31:0]; h10 <= bw_d[95:64]; end
    wire [31:0] bsl = !bw_k[0] ? bw_d[63:32] : h10;       // (two slopes, or number 7 or 8 of the second triangle)
    for (genvar b = 0; b < 4; b = b + 1) begin : cmw
        // the word of this beat that belongs to bank b: constant k (first triangle), or word k + 1 as constant k (second; its last one is word 29)
        wire w1 = bw_k <= 4'd2, wl = bw_k == 4'd7;
        wire [4:0] kk = w1 ? {bw_k[2:0], 2'(b)} : wl ? 5'd27 : {bw_k[2:0], 2'(b + 1)} - 5'd1;
        wire [2:0] kf = 3'd3 + {1'b0, bw_k[1:0]};       // (number / 4 of words 32 .. 63)
        wire [SLB+4:0] wa;  wire we; wire [31:0] wd;         // (bit 0 of wa is b's)
        wire [4:0] ks = bs8 ? {bw_k[0], 2'b00, 2'(b)} : b == 0 ? {bw_k[0], 4'd8} : 5'd23;      // (bs)
        assign wa = cf_we ? (cf_t ? {1'b1, SLB'(cfk[5:4]), cfk[3:0]} : uw(cfk[3:0])) : bw_k[3] ? {kf[2], pslot[SLB-1:1], bw_k[2], kf[1:0], 2'(b)} : {1'b0, pslot, 4'd0} + (SLB+5)'(bs ? ks : kk);
        assign we = (cf_we && cfk[1:0] == 2'(b) && !(cf_t && (&cfk[3:2]))) || (bw_we && (bs ? (bs8 ? b != 3 : b == 0 || (b == 3 && !bw_k[0])) : w1 || bw_k[3] || (wl ? b == 3 : bw_k >= 4'd4 && !(bw_k == 4'd4 && b == 3))));
        assign wd = cf_we ? rw_wdata : bs ? (b == 0 && !bw_k[0] ? bw_d[31:0] : !bs8 ? bsl : b == 0 ? h8 : {b == 1 ? bsl[31:16] : bsl[15:0], 16'h8000}) : (w1 || bw_k[3]) ? bw_d[32*b +: 32] : wl ? bw_d[63:32] : bw_d[32*((b + 1) % 4) +: 32];
    end
    for (genvar b = 0; b < 2; b = b + 1) begin : cmb
        wire [SLB+3:0] ca [G-1:0]; wire [31:0] o [G-1:0];
        for (genvar q = 0; q < G; q = q + 1) begin : cq
            wire fc = c_raddr[q][10] && !c_t16; wire [3:0] km = c_raddr[q][3:0] - 4'd1;
            wire [1:0] ty = SREC != 0 && !c_t16 ? c_ty[q] : 2'd0; wire ts = shrt(ty);
            wire tk = ty != 2'd0 && (c_raddr[q][3:0] >= 4'd9 || (ts && c_raddr[q][3:0] >= 4'd3)), tp = ty != 2'd0 && (km >= 4'd9 || (ts && km >= 4'd3));
            wire [SLB+4:0] ra = fc ? uw(c_raddr[q][3:0]) : tk ? {1'b1, SLB'(ty), c_raddr[q][3:0]} : {c_t16, c_raddr[q][SLB+3:0]}, rp = fc ? uw(km) : tp ? {1'b1, SLB'(ty), km} : {c_t16 && c_raddr[q][3:0] != 4'd0, c_raddr[q][SLB+3:4], km};
            assign ca[q] = ra[0] == 1'(b) ? ra[SLB+4:1] : rp[SLB+4:1];
        end
        cm_ram #(.AB(SLB + 4), .G(G)) m (.clk(clk), .clk2(clk2), .we0(cmw[b].we), .wa0(cmw[b].wa[SLB+4:1]), .wd0(cmw[b].wd), .we1(cmw[b+2].we), .wa1(cmw[b+2].wa[SLB+4:1]), .wd1(cmw[b+2].wd), .ra(ca), .q(o));
    end
    for (genvar q = 0; q < G; q = q + 1) begin : cqo
        reg s; always @(posedge clk) s <= c_raddr[q][0];
        assign c_q[q] = s ? cmb[1].o[q] : cmb[0].o[q]; assign c2_q[q] = s ? cmb[0].o[q] : cmb[1].o[q];
    end
    wire bin_busy;
    assign scan_busy = bin_busy;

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
    for (gwp = 0; gwp < WARPS; gwp = gwp + 1) begin : wpc
        assign warp_pc[gwp] = warm[gwp] ? entry : 10'd0;
    end
    reg pl_busy;
    reg [2:0] pl_k;                    // preload step
    reg [G-1:0] pl_a /* synthesis syn_preserve = 1 */;       // its bit 0, a copy for each quad (timing)
    reg [WB-1:0] pl_w;
    reg [CB-1:0] b_x [G-1:0], b_y [G-1:0];             // buffered quads
    reg [T-1:0] b_mask; reg [SLB-1:0] b_slot [G-1:0]; reg [15:0] b_fx [G-1:0], b_fy [G-1:0];
    // per warp: quad origins, for the ROP
    wire [XL+YB-1:0] wt_xy [G-1:0]; wire wt_we;
    for (genvar q = 0; q < G; q = q + 1) begin : wtr
        (* ram_style = "distributed" *) reg [XL+YB-1:0] m [0:WARPS-1];
        assign wt_xy[q] = m[emit_pre_w];
        always @(posedge clk) if (wt_we) m[pl_w] <= {b_x[q][XL-1:0], YB'(b_y[q][YB-1:0] - band_y0[YB-1:0])};
    end
    reg [WARPS-1:0] wt_set;            // the band buffer its quads go to
    reg [$clog2(T)-2:0] b_n;           // the buffered quads
    wire [2:0] pl_last = (npre == 3'd2 && PF1) ? 3'd1 : 3'd2;     // (G < 8: F1 goes in step 2)
    // (8 quads: a converter to FP32 for two quads, not two a quad: pl_n counts four conversions in steps 0 and 1, F0 and F1, written the cycle after)
    localparam PF1 = G == 8; reg [2:0] pl_n; reg pl_c; reg [1:0] pl_m;        // pl_c, pl_m: the place chosen a cycle ago is converted now (timing)
    reg pl_e;        // QMG: 0: a cycle in which nothing is written: the second quads' places are converted
    wire pl_wr = pl_busy && (!PF1 || pl_k >= 3'd2 || (pl_n[2] && !pl_c)) && (QMG == 0 || pl_e);
    always @(posedge clk) begin pl_c <= PF1 && !reset && pl_busy && !pl_n[2]; pl_m <= pl_n[1:0]; end
    (* syn_preserve = 1 *) reg rst_r; always @(posedge clk) rst_r <= reset;      // (see below, where the warps' state is cleared)
    wire b_two;      // (QMG: the warp that is filled has a second quad somewhere)
    // pl_la: this is the last step; pl_ib: no warp is being filled. Registers of their own, worked out with what makes the steps go (timing: they go to the taking of the next warp)
    reg pl_la /* synthesis syn_preserve = 1 */, pl_ib /* synthesis syn_preserve = 1 */; wire accept /* synthesis syn_keep = 1 */;
    wire pl_end = (PF1 ? pl_wr && pl_k == pl_last : pl_la) && preload_ok;      // (G < 8: steps 0, 1, 2 while pl_busy)
    always @(posedge clk) begin
        pl_la <= !(rst_r || !mode || sw_rdy) && pl_busy && !pl_end && !(pl_wr && preload_ok && b_two) && ((pl_wr && preload_ok) ? pl_k[1:0] == 2'd1 : pl_k[1]);      // (accept comes with pl_end while pl_busy)
        pl_ib <= rst_r || !mode || sw_rdy || !(accept || (pl_busy && !pl_end));
    end
`ifdef SB_SIM
    always @(posedge clk) if (!reset && mode && (pl_ib !== !pl_busy || (!PF1 && pl_la !== (pl_wr && pl_k == pl_last)))) $display("SB_ERROR t=%0t pl_ib %b, pl_la %b, not %b, %b", $time, pl_ib, pl_la, !pl_busy, pl_wr && pl_k == pl_last);
`endif
    assign wt_we = pl_end && !reset && mode;
    // (free_any, free_w: from the cycle before; only a warp's taking makes it less free, and none is free in the cycle after one: timing)
    reg free_any, free_c; reg [WB-1:0] free_w, free_cw;
    always @(*) begin
        free_c = 1'b0;
        free_cw = 0;
        for (int w = WARPS - 1; w >= 0; w = w - 1)
            if ((!running[w] || (warp_start[w] && warp_done[w])) && !(pl_busy && pl_w == w)) begin
                free_c = 1'b1; free_cw = w[WB-1:0];
            end
    end
    // covered quads wait here; a warp takes G of them. A lone one waits a little for company
    localparam QE = 32 + 4 + SLB + 2 * CB, QA = $clog2(QF);
    wire [15:0] q_fy = 16'({qy, 4'b1000}) - q_org[31:16];
    reg [QE-1:0] qi_d [1:0];
    for (genvar p = 0; p < 2; p = p + 1) begin : qid
        wire [15:0] fx = 16'({qx[p], 4'b1000}) - q_org[15:0];
        always @(posedge clk) qi_d[p] <= {q_fy, fx, q_slot, covq[p], qy, qx[p]};
    end
    // the next warp's quads are gathered here; it starts when they are G, or nothing has come for NQ cycles, or the band has no more.
    // QX places more: quads that come while no warp is free, moved down when one takes the first G
    localparam QX = 4;
    // (one plain vector, not an array: Gowin's synthesis takes an array with several writes a cycle for a memory and gets
    // the writes of the entries from 4 on wrong)
    reg [(G+QX)*QE-1:0] qh_r;
    wire [QE-1:0] qh [G+QX-1:0];
    generate for (genvar e = 0; e < G + QX; e = e + 1) begin : qhe assign qh[e] = qh_r[e*QE +: QE]; end endgenerate
    reg [3:0] qn; reg [4:0] q_age;
    (* keep *) wire full = qn >= 4'(G);
    wire qf_any = qn != '0;
    wire band_fin;
    // QMG: the quads of a cycle (qi_d, qt) and one that waits (oq) are looked at: two that fit go on as one (mt, mi; mx: what the second one brings: its column and row of quads in the tile, the
    // lanes it has, and the way its pixels are turned over in the quad: lane = place ^ v). The last one waits for the next ones. The order stays as it is.
    // (who fits whom is worked out a cycle before, from the masks beside covq, for all that oq may be then: timing)
    localparam MB = 16; wire [1:0] mt; wire [QE-1:0] mi [1:0]; wire [MB-1:0] mx [1:0]; wire mg_any, mg_near; wire [2:0] mg_w; wire [1:0] mg_in; wire [3:0] qo;      // mg_w: how many are in here; mg_in: how many more; qo: qn and mg_w, from a register
    if (QMG != 0) begin : mg
        function automatic [3:0] mir(input [3:0] m, input [1:0] v); mir = v == 2'd0 ? m : v == 2'd1 ? {m[2], m[3], m[0], m[1]} : v == 2'd2 ? {m[1:0], m[3:2]} : {m[0], m[1], m[2], m[3]}; endfunction
        function automatic [2:0] fit(input [3:0] a, input [3:0] b); begin fit = 3'd0; for (int v = 3; v >= 0; v = v - 1) if ((a & mir(b, 2'(v))) == 4'd0) fit = {1'b1, 2'(v)}; end endfunction
        localparam MK = 2 * CB; wire [SLB-1:0] so = oq[QE-33 -: SLB], si = qi_d[0][QE-33 -: SLB];      // (both of a cycle are of one triangle)
        reg [QE-1:0] oq; reg o_v; reg [1:0] os; reg [2:0] age; reg eop;
        reg [2:0] fo [1:0], fa [1:0], fb [1:0], fab; reg eo_, ei_;
        always @(posedge clk) begin
            for (int p = 0; p < 2; p = p + 1) begin fo[p] <= fit(oq[MK +: 4], covq[p]); fa[p] <= fit(qi_d[0][MK +: 4], covq[p]); fb[p] <= fit(qi_d[1][MK +: 4], covq[p]); end
            fab <= fit(covq[0], covq[1]); eo_ <= !mno && so == q_slot; ei_ <= !mno && si == q_slot;
        end
        wire se = os == 2'd0 ? eo_ : ei_; wire [2:0] m0 = os == 2'd0 ? fo[0] : os[0] ? fa[0] : fb[0], m1 = os == 2'd0 ? fo[1] : os[0] ? fa[1] : fb[1];
        wire a = qt[0], b = qt[1], ma = o_v && a && se && m0[2], mb = o_v && b && se && m1[2] && !ma, mab = a && b && fab[2] && !mno && !ma && !mb;
        wire fl = !a && !b && (age == 3'(QMG) || eop || mno);
        wire [1:0] v0 = ma ? m0[1:0] : m1[1:0]; wire [3:0] r0 = (ma || mb) ? mir(ma ? qi_d[0][MK +: 4] : qi_d[1][MK +: 4], v0) : 4'd0, r1 = mab ? mir(qi_d[1][MK +: 4], fab[1:0]) : 4'd0;
        wire ob = b && !ma && !mb && !mab || ma && b, oa_ = a && !ma && !mab && !ob;      // the one that waits then: b, a
        reg [1:0] mt_r; reg [QE-1:0] mi_r [1:0]; reg [MB-1:0] mx_r [1:0];
        always @(posedge clk) begin
            eop <= band_fin && !tri_busy && !wp_v && !wf_any && !zq_v && !scanning && qt == 2'b00;
            mt_r[0] <= !reset && o_v && (a || b || fl); mt_r[1] <= !reset && a && b && !ma && !mb;
            mi_r[0] <= oq; mi_r[0][MK +: 4] <= oq[MK +: 4] | r0; mx_r[0] <= {v0, r0, ma ? {qi_d[0][CB+1 +: 5], qi_d[0][1 +: 5]} : {qi_d[1][CB+1 +: 5], qi_d[1][1 +: 5]}};
            mi_r[1] <= qi_d[0]; mi_r[1][MK +: 4] <= qi_d[0][MK +: 4] | r1; mx_r[1] <= {fab[1:0], r1, qi_d[1][CB+1 +: 5], qi_d[1][1 +: 5]};
            if (a || b) oq <= ob ? qi_d[1] : qi_d[0];
            os <= (a || b) ? {ob, !ob} : 2'd0;
            o_v <= !reset && ((a || b) ? ob || oa_ : o_v && !fl); age <= (a || b) ? 3'd0 : (&age) ? age : age + 3'd1;
        end
        assign mt = mt_r; for (genvar p = 0; p < 2; p = p + 1) begin : o assign mi[p] = mi_r[p], mx[p] = mx_r[p]; end
        assign mg_any = o_v || (|mt_r), mg_near = (o_v && near(so)) || (mt_r[0] && near(mi_r[0][QE-33 -: SLB])) || (mt_r[1] && near(mi_r[1][QE-33 -: SLB])), mg_w = 3'(mt_r[0]) + 3'(mt_r[1]) + 3'(o_v), mg_in = {a && b && !(ma || mb || mab), a ^ b ^ (ma || mb || mab)};
`ifdef SB_SIM
        always @(posedge clk) if (!reset && mode && (band_y0[5:0] != 6'd0 || !TILE || (G != 4 && G != 6) || !FPIN)) $display("SB_ERROR t=%0t QMG", $time);
        integer n_in = 0, n_two = 0; always @(posedge clk) if (!reset) begin n_in = n_in + int'(a) + int'(b); n_two = n_two + int'(ma) + int'(mb) + int'(mab); end
        final $display("QMG: %0d quads, %0d put into others", n_in, n_two);
`endif
    end else begin : nmg assign mt = qt, mg_any = 1'b0, mg_near = 1'b0, mg_w = 3'd0, mg_in = 2'd0; for (genvar p = 0; p < 2; p = p + 1) begin : o assign mi[p] = qi_d[p], mx[p] = '0; end end
    reg q_last; always @(posedge clk) q_last <= band_fin && !tri_busy && !wp_v && !wf_any && !zq_v && !scanning && qt == 2'b00 && !mg_any;      // (a cycle late: timing)
    // A warp is taken when there are quads, a warp is free, and there are G of them, or the oldest has waited, or no more come. All but the last is known a cycle before, as if none
    // were taken in that cycle: after one is taken none is free for a cycle, so it does not count then (timing: preload_ok comes late, and accept goes to all the places)
    wire [3:0] qn_n /* synthesis syn_keep = 1 */, qn_a /* synthesis syn_keep = 1 */;      // qn of the next cycle when none is taken, when one is
    wire [4:0] age_n = (!qf_any || (QMG != 0 ? |mt : quad_take)) ? 5'd0 : (&q_age) ? q_age : q_age + 5'd1;
    reg rd_r, rq_r; always @(posedge clk) begin rd_r <= free_c && !accept && !reset && (qn_n >= 4'(G) || (qn_n != 4'd0 && age_n >= 5'(NQ))); rq_r <= free_c && !accept && !reset && qn_n != 4'd0; end
    wire pl_go /* synthesis syn_keep = 1 */; assign pl_go = pl_ib || pl_end;
    assign accept = (rd_r || (rq_r && q_last)) && pl_go;
`ifdef SB_SIM
    wire acc_s = qf_any && free_any && (!pl_busy || (pl_wr && pl_k == pl_last && preload_ok)) && (full || q_age >= 5'(NQ) || q_last);
    always @(posedge clk) if (!reset && mode && acc_s !== accept) $display("SB_ERROR t=%0t a warp taken: %b, not %b", $time, accept, acc_s);
`endif
    always @(posedge clk) begin free_any <= free_c && !accept && !reset; free_w <= free_cw; end
    wire [3:0] q_tk = full ? 4'(G) : qn;
    // (the places worked out for both answers of accept, which comes late: timing)
    // (as one register a place, ohr: qn == q. ps0, ps1: where the first and the second new quad go; pwe: the places that are written)
    assign qn_n = qn + 4'(mt[0]) + 4'(mt[1]), qn_a = (full ? qn - 4'(G) : 4'd0) + 4'(mt[0]) + 4'(mt[1]);
    reg [G+QX:0] ohr /* synthesis syn_preserve = 1 */; wire [G+QX:0] ohs; wire [G+QX-1:0] ps0, ps1, pwe;
    for (genvar q = 0; q <= G + QX; q = q + 1) begin : ohg
        if (q == 0) begin : z assign ohs[q] = !full || ohr[G]; end else if (q <= QX) begin : a assign ohs[q] = ohr[q+G]; end else begin : n assign ohs[q] = 1'b0; end
        always @(posedge clk) ohr[q] <= reset ? q == 0 : accept ? qn_a == 4'(q) : qn_n == 4'(q);
        if (q < G + QX) begin : p
            wire n1, a1; wire n0 = mt[0] && ohr[q], a0 = mt[0] && ohs[q];
            if (q == 0) begin : f assign n1 = mt[1] && !mt[0] && ohr[q], a1 = mt[1] && !mt[0] && ohs[q]; end
            else begin : f assign n1 = mt[1] && (mt[0] ? ohr[q-1] : ohr[q]), a1 = mt[1] && (mt[0] ? ohs[q-1] : ohs[q]); end
            wire cn /* synthesis syn_keep = 1 */, ca /* synthesis syn_keep = 1 */; assign cn = n0 || n1, ca = a0 || a1 || q < QX;
            assign ps0[q] = accept ? a0 : n0, ps1[q] = accept ? a1 : n1, pwe[q] = accept ? ca : cn;
        end
    end
`ifdef SB_SIM
    always @(posedge clk) if (!reset && mode) for (int q = 0; q <= G + QX; q = q + 1) if (ohr[q] !== (qn == 4'(q))) $display("SB_ERROR t=%0t ohr %b, qn %0d", $time, ohr, qn);
`endif
    wire [SLB-1:0] qh_slot = qh[0][QE-33 -: SLB];
    assign z_room = 5'(QMG != 0 ? qo : qn) + 5'(zq_v2[0]) + 5'(zq_v2[1]) + 5'(qt[0]) + 5'(qt[1]) + 5'd2 <= 5'(G + QX);
    always @(posedge clk) begin
        if (reset) begin qn <= '0; q_age <= '0; end
        else begin
            qn <= accept ? qn_a : qn_n;
            q_age <= accept ? 5'd0 : age_n;
        end
        for (int q = 0; q < G + QX; q = q + 1) begin
            if (pwe[q]) qh_r[q*QE +: QE] <= ps1[q] ? mi[1] : (ps0[q] || q >= QX) ? mi[0] : qh_r[((q + G) % (G + QX))*QE +: QE];
        end
    end
    // QMG: the same for what the second quads bring; then, for the warp that is filled (b_), and a place for each warp
    wire [MB-1:0] b_m [G-1:0], wt_m [G-1:0];
    if (QMG != 0) begin : mgq
        reg [3:0] qo_r; assign qo = qo_r; always @(posedge clk) qo_r <= reset ? 4'd0 : (!accept ? qo_r : full ? qo_r - 4'(G) : 4'(mg_w)) + 4'(mg_in);
`ifdef SB_SIM
        always @(posedge clk) if (!reset && mode && qo_r != qn + 4'(mg_w)) $display("SB_ERROR t=%0t QMG: %0d and %0d waiting, not %0d", $time, qn, mg_w, qo_r);
`endif
        reg [(G+QX)*MB-1:0] qm_r; reg [G*MB-1:0] bm; reg two; assign b_two = two; wire [G-1:0] any;
        always @(posedge clk) begin
            for (int q = 0; q < G + QX; q = q + 1) begin
                if (pwe[q]) qm_r[q*MB +: MB] <= ps1[q] ? mx[1] : (ps0[q] || q >= QX) ? mx[0] : qm_r[((q + G) % (G + QX))*MB +: MB];
            end
            if (accept) begin bm <= qm_r[G*MB-1:0]; two <= |any; end
        end
        for (genvar q = 0; q < G; q = q + 1) begin : w
            (* ram_style = "distributed" *) reg [MB-1:0] m [0:WARPS-1]; always @(posedge clk) if (wt_we) m[pl_w] <= b_m[q];
            assign any[q] = |qm_r[q*MB+10 +: 4], b_m[q] = bm[q*MB +: MB], wt_m[q] = m[emit_pre_w];      // (any: of a quad that is not there too: then two cycles go by)
        end
    end else begin : nmgq assign b_two = 1'b0, qo = qn; for (genvar q = 0; q < G; q = q + 1) begin : w assign b_m[q] = '0, wt_m[q] = '0; end end
    // The slot of each quad of each warp, and whether there is one. Plain vectors written with constant indices, not arrays: Gowin's synthesis (V1.9.12.04) made one
    // table of the two arrays that were here, written as rows of {slots, valid} a warp and read as if all the valid bits came first; so "held" looked at other bits
    // and a slot got new constants while a warp still drew with the old ones (a few wrong pixels a picture, never in a simulation of the source).
    reg [WARPS*G*SLB-1:0] wt_slot; reg [WARPS*G-1:0] wt_sv;
    // BLD: a warp with see-through quads gives its colours out only when every warp that started before it has: so they are mixed in the order of the list.
    // (Inside a warp and in the ROP's queue the quads are in order anyway.)
    wire [G-1:0] eb_w;                 // of the warp in emit_pre
    if (BLD != 0) begin : bld
        (* ram_style = "distributed" *) reg s_bl [0:(1 << (SLB - 1))-1]; reg [G-1:0] wt_bl [WARPS-1:0]; reg [WARPS-1:0] old [WARPS-1:0], okw;       // old[w]: the warps w waits for
        wire [G-1:0] nb; for (genvar q = 0; q < G; q = q + 1) begin : n assign nb[q] = 4'(q) < q_tk && s_bl[qh[q][QE-33 -: SLB-1]]; end
        wire [WARPS-1:0] fin; for (genvar w = 0; w < WARPS; w = w + 1) begin : f assign fin[w] = running[w] && warp_start[w] && warp_done[w]; end
        always @(posedge clk) begin
            if (bw_we && bw_k[3:0] == 4'd3) s_bl[pslot[SLB-1:1]] <= bw_d[29];
            for (int w = 0; w < WARPS; w = w + 1) begin
                old[w] <= old[w] & ~fin; okw[w] <= (old[w] & ~fin) == '0;
                if (accept && free_w == WB'(w)) begin wt_bl[w] <= nb; old[w] <= (|nb) ? (running | (pl_busy ? WARPS'(1) << pl_w : '0)) & ~fin & ~(WARPS'(1) << w) : '0; okw[w] <= !(|nb); end
                if (reset || !mode) begin old[w] <= '0; okw[w] <= 1'b1; end
            end
        end
        assign emit_okw = okw; assign eb_w = wt_bl[emit_pre_w];
    end else begin : nbld assign emit_okw = '1; assign eb_w = '0; end
    reg held, wr_held;
    reg slot_ok_r;
    function automatic near(input [SLB-1:0] s);
        near = SLB'(s - pslot) <= SLB'(2 * RQ + 1);
    endfunction
    always @(*) begin
        held = 1'b0; wr_held = 1'b0;
        for (int w = 0; w < WARPS; w = w + 1)
            for (int q = 0; q < G; q = q + 1)
            if ((running[w] || (pl_busy && pl_w == w)) && wt_sv[w*G+q]) begin
                if (near(wt_slot[(w*G+q)*SLB +: SLB])) held = 1'b1;
                if (wt_slot[(w*G+q)*SLB +: SLB] == pslot || wt_slot[(w*G+q)*SLB +: SLB] == SLB'(pslot + 1)) wr_held = 1'b1;
            end
        if (scanning && near(s_slot)) held = 1'b1;
        if (tz_near) held = 1'b1;
        if (wp_v && near(wp[4*WQ+2*CB+RW +: SLB])) held = 1'b1;
        if (wh_v && near(wh_slot)) held = 1'b1;
        if (wf_n != 3'd0 && !wh_v && near(wh_n[4*WQ+2*CB+RW +: SLB])) held = 1'b1;     // (the oldest window)
        if (zq_v && near(q_slot)) held = 1'b1;
        if (qt[0] && near(qi_d[0][QE-33 -: SLB])) held = 1'b1;
        if (qt[1] && near(qi_d[1][QE-33 -: SLB])) held = 1'b1;
        if (mg_near) held = 1'b1;
        if (qf_any && near(qh_slot)) held = 1'b1;     // (the oldest quad waiting)
        if (scanning && s_slot == pslot) wr_held = 1'b1;
        if (wp_v && wp[4*WQ+2*CB+RW +: SLB] == pslot) wr_held = 1'b1;
    end
    always @(posedge clk) begin
        for (int w = 0; w < WARPS; w = w + 1) if (accept && free_w == WB'(w))
            for (int q = 0; q < G; q = q + 1) begin wt_slot[(w*G+q)*SLB +: SLB] <= qh[q][QE-33 -: SLB]; wt_sv[w*G+q] <= 4'(q) < q_tk; end
        slot_ok_r <= !held;
    end
    assign slot_ok = slot_ok_r;
`ifdef TINYGPU_STATS
    // the testbench's trace: a warp starts: which, its quads, its covered pixels
    (* keep *) reg tc_acc; (* keep *) reg [7:0] tc_aw, tc_aq, tc_ap;
    always @(posedge clk) begin
        tc_acc <= accept && !reset; tc_aw <= 8'(free_w); tc_aq <= 8'(q_tk); tc_ap = 8'd0;
        for (int q = 0; q < G; q = q + 1) if (4'(q) < q_tk) tc_ap = tc_ap + 8'($countones(qh[q][2*CB +: 4]));
    end
`endif
`ifdef TINYGPU_STATS
    always @(posedge clk) if (!reset && cm_we && bw_k == 4'd0 && wr_held) $display("ERROR raster_x: constants of slot %0d written while a warp holds it", pslot);
`endif

    // FPIN: F0, F1 get the pixel centres' distance from the triangle's first vertex in 1/16 pixel, as FP32 (exact): the shader's planes
    // start there, so the setup kernel has nothing to move to the screen's corner
    function automatic [31:0] s2f(input [15:0] v);
        reg [15:0] n; reg [3:0] lz;
        n = v[15] ? -v : v; lz = 4'd0;
        if (n[15:8] == 8'd0) begin n = {n[7:0], 8'd0}; lz = 4'd8; end
        if (n[15:12] == 4'd0) begin n = {n[11:0], 4'd0}; lz = lz + 4'd4; end
        if (n[15:14] == 2'd0) begin n = {n[13:0], 2'd0}; lz = lz + 4'd2; end
        if (!n[15]) begin n = {n[14:0], 1'b0}; lz = lz + 4'd1; end
        s2f = !n[15] ? 32'd0 : {v[15], 8'd142 - {4'd0, lz}, n[14:0], 8'd0};
    endfunction
    // (timing: worked out the cycle before: F0 as the quads are taken, F1 in step 0)
    // (G < 8: in steps 1 and 2, converted from b_fx in step 0 and from b_fy in step 1)
    assign preload_nx = {PF1 || !accept, accept || (pl_busy && !pl_end)};
    assign preload_f_we = pl_wr && (PF1 ? pl_k < 3'd2 : pl_k != 3'd0);
    assign preload_fa = PF1 ? RNB'(pl_k[0]) : RNB'(pl_k[1]);
    wire pf_1 = pl_busy && (pl_k == 3'd0);
    // the warps' state is cleared while rst_r || !mode || sw_rdy. rst_r: reset a cycle later, from here (timing: reset comes from far away). It lasts two cycles at least, mode is 0 from its second one on
`ifdef SB_SIM
    reg rst_r2; always @(posedge clk) begin rst_r2 <= rst_r; if (rst_r && !rst_r2 && !reset) $display("SB_ERROR t=%0t raster_x: a reset of one cycle", $time); end
`endif
    (* syn_preserve = 1 *) reg pf_s; always @(posedge clk) pf_s <= !(rst_r || !mode || sw_rdy) && (accept || (pf_s && !preload_ok));      // (the same beside accept, where it counts, from a register: timing)
    for (genvar h = 0; h < G / 2; h = h + 1) begin : pc
        wire [15:0] c = pl_a[2 * h] ? (pl_n[0] ? b_fy[2 * h + 1] : b_fy[2 * h]) : (pl_n[0] ? b_fx[2 * h + 1] : b_fx[2 * h]);
        reg [15:0] cq; always @(posedge clk) cq <= {c[15:4] + 12'(pl_n[1]), c[3:0]};
        wire [31:0] f; if (PF1) begin : y assign f = s2f(cq); end else begin : n assign f = '0; end
    end
    wire [31:0] pfm [T-1:0];
    for (genvar q = 0; q < G; q = q + 1) begin : pfl
        reg [31:0] pf0, pf1;
        if (PF1) begin : one
            always @(posedge clk) if (pl_c && pl_m[0] == 1'(q)) begin if (pl_m[1])       // (not by preload_ok: timing)
                pf1 <= pc[q / 2].f; else pf0 <= pc[q / 2].f; end
        end else if (QMG != 0) begin : mgf
            // step 0: x; step 1 as it is written: y; the cycle before steps 1, 2 are written: the second quads' x, y, from the distance to the first one's place. A register for each lane
            wire [15:0] pf_b = pl_k[0] ? b_fy[q] : b_fx[q]; wire [4:0] pb = pl_k[0] ? b_y[q][5:1] : b_x[q][5:1], ps = pl_k[0] ? b_m[q][9:5] : b_m[q][4:0];
            reg [15:0] d2; wire sc = !pl_e, go = pl_k == 3'd0 || (pl_k[0] && pl_wr && preload_ok), ph = pl_k[0] ^ sc; wire [15:0] ci = sc ? d2 : pf_b; wire [31:0] f0 = s2f(ci), f1 = s2f(ci + 16'd16);
            always @(posedge clk) if (go) d2 <= {pf_b[15:5] + 11'(ps) - 11'(pb), pf_b[4:0]};
            for (genvar l = 0; l < 4; l = l + 1) begin : ln
                reg [31:0] f; wire s = b_m[q][10+l], hi = (ph ? (l >> 1) & 1 : l & 1) ^ (sc && (ph ? b_m[q][15] : b_m[q][14]));
                always @(posedge clk) if (sc ? s : go) f <= hi ? f1 : f0;
                assign pfm[4*q+l] = f;
            end
        end else begin : two
            wire [15:0] pf_b = pl_k[0] ? b_fy[q] : b_fx[q];
            always @(posedge clk) if (pl_k == 3'd0 || (pl_k[0] && preload_ok)) begin /* (step 2 may have to wait: then it stays) */ pf0 <= s2f(pf_b); pf1 <= s2f(pf_b + 16'd16); end
        end
        for (genvar gp = 0; gp < 4; gp = gp + 1) begin : l
            if (QMG != 0) begin : m assign preload_fd[4*q+gp] = pfm[4*q+gp]; end else assign preload_fd[4*q+gp] = ((pl_a[q] ^ !PF1) ? (gp >> 1) & 1 : gp & 1) ? pf1 : pf0;
        end
    end
    // what the step that comes now writes into R1 .. R3, chosen as the step before it ends: R1 (the constants' place) while no quad is there or in the last step, whether a warp starts or not
    wire [1:0] ty_n [G-1:0]; reg [D-2:0] pd_h [G-1:0]; reg [3:0] pd_l [G-1:0];
    wire [5:0] pdm [T-1:0];
    wire pd_f = !pl_busy || pl_k == pl_last, pd_e = !pl_busy || (pl_wr && preload_ok);
    for (genvar q = 0; q < G; q = q + 1) begin : pdg
        wire [D-1:0] r1 = D'({ty_n[q], 6'(SLB'(qh[q][QE-33 -: SLB])), 4'b0000}), xy = pl_k == 3'd0 ? D'(b_x[q]) : D'(b_y[q]), v = pd_f ? r1 : xy;
        always @(posedge clk) if (pd_e) begin pd_h[q] <= v[D-1:1]; pd_l[q] <= {4{v[0]}} | (pd_f ? 4'b0000 : pl_k == 3'd0 ? 4'b1010 : 4'b1100); end      // (a quad's corner is even)
        if (QMG != 0) begin : m for (genvar l = 0; l < 4; l = l + 1) begin : ln
            wire s = b_m[q][10+l]; reg [5:0] p; assign pdm[4*q+l] = p;
            always @(posedge clk) if (pd_e) p <= pd_f ? v[5:0] : pl_k == 3'd0 ? {s ? b_m[q][4:0] : b_x[q][5:1], 1'(l & 1) ^ (s && b_m[q][14])} : {s ? b_m[q][9:5] : b_y[q][5:1], 1'(l >> 1) ^ (s && b_m[q][15])};
        end end
    end
    always @(*) begin
        preload_we = {WARPS{1'b0}};
        if (pl_wr) preload_we[pl_w] = 1'b1;
        preload_wide = 1'b0;
        preload_ra = RNB'(pl_k) + RNB'(1);
        for (int l = 0; l < T; l = l + 1) begin
            preload_d_hi[l] = '0;
            preload_d[l] = {pd_h[l / 4], pd_l[l / 4][l % 4]}; if (QMG != 0) preload_d[l][5:0] = pdm[l];
        end
    end

    generate if (SREC != 0) begin : srec      // the kind of each pair of slots
        (* ram_style = "distributed" *) reg [1:0] s_ty [0:(1 << (SLB - 1))-1];
        always @(posedge clk) if (bw_we && bw_k[2:0] == 3'd2) s_ty[pslot[SLB-1:1]] <= r28 ? 2'd0 : bw_ty;
        for (genvar q = 0; q < G; q = q + 1) assign ty_n[q] = s_ty[qh[q][QE-33 -: SLB-1]];
    end else begin : nsrec for (genvar q = 0; q < G; q = q + 1) assign ty_n[q] = 2'd0; end endgenerate
    always @(posedge clk) begin
        if (accept) b_n <= ($clog2(T)-1)'(q_tk);
        if (pl_end) warp_threads[pl_w] <= {b_n, 2'b00};
        if (accept) for (int q = 0; q < G; q = q + 1) begin
            b_x[q] <= qh[q][CB-1:0]; b_y[q] <= qh[q][2*CB-1:CB]; b_mask[4*q +: 4] <= 4'(q) < q_tk ? qh[q][2*CB +: 4] : 4'd0;
            b_slot[q] <= qh[q][QE-33 -: SLB]; {b_fy[q], b_fx[q]} <= qh[q][QE-1 -: 32];
        end
        if (rst_r || !mode || sw_rdy) begin      // (another pass: its warps start with its program's first instruction)
            running <= {WARPS{1'b0}};
            warm <= {WARPS{1'b0}};
            warp_reset <= {WARPS{1'b1}};
            warp_start <= {WARPS{1'b0}};
            pl_busy <= 1'b0;
            pl_k <= 3'd0; pl_a <= '0;
        end else begin
            pl_e <= !(pl_wr && preload_ok && b_two);
            if (pl_wr && preload_ok) begin pl_k <= pl_k + 3'd1; pl_a <= ~pl_a; end
            if (pl_busy && !pl_n[2]) pl_n <= pl_n + 3'd1; else if (pl_wr && preload_ok) pl_n <= 3'd0;
            // a warp that has run is reset for one cycle only, so that it fetches its next run's first instructions while it waits
            // (not before its first run: the program may not be there yet)
            for (int w = 0; w < WARPS; w = w + 1)
                if (warp_reset[w] && warm[w] && !running[w]) warp_reset[w] <= 1'b0;
            if (pl_end) begin
                pl_busy <= 1'b0;
                running[pl_w] <= 1'b1;
                warp_reset[pl_w] <= 1'b0;
                warp_start[pl_w] <= 1'b1;
                wt_mask[pl_w] <= b_mask; wt_set[pl_w] <= band_set;
            end
            if (accept) begin
                pl_busy <= 1'b1;
                pl_k <= 3'd0; pl_a <= '0; pl_n <= 3'd0; pl_e <= 1'b1;
                pl_w <= free_w;
            end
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
    localparam BA = BAND ? ((PP ? 1 : 0) + (TILE ? 10 : (BHB - 1) + 8)) : AB - 2;   // bank address bits
    localparam BN = BAND ? (1 << BA) : N / 4;                         // entries per bank
    // a quad's word in its band: row r (of two lines), x / 2
    localparam RB = TILE ? 5 : H12 ? 3 : BAND ? BHB - 1 : 1;
    localparam CLB = HX ? 10 : RB + 8;
    function automatic [CLB-1:0] cell_a(input [RB-1:0] r, input [7:0] x);
        if (H12) cell_a = CLB'({5'(r * 3'd5) + {2'b00, x[7:5]}, x[4:0]});      // 160 r + x
        else if (TILE) cell_a = CLB'({r, x[4:0]});
        else cell_a = CLB'({r, x});
    endfunction
    reg clearing;
    reg [BA-1:0] c_addr;
    // Z: a memory for each band buffer (ZBA address bits), so one is cleared through both ports while the other is drawn
    localparam ZBA = BA - 1;
    localparam ZBN = 1 << ZBA;
    wire clr_go, clr_set;              // BAND: clear one band buffer (band_ctl)
    wire eq_room;                      // the queue in front of the ROP takes the emits already on their way and one more
    assign emit_ok = BAND ? eq_room : (!clearing && !clear_go);

    // R stage: the EMITs wait in a queue (a warp has one at a time); a quad a cycle goes on, empty ones are left out
    localparam EX = BLD != 0 ? 25 : 0;         // {see-through, how much and the way of each pixel}
    localparam EB = EX + XL + YB + 4 + 128;
    reg [G-1:0] ebl; wire [24:0] ea_ [G-1:0]; for (genvar q = 0; q < G; q = q + 1) begin : eaq assign ea_[q] = {ebl[q], emit_a[4*q+3], emit_a[4*q+2], emit_a[4*q+1], emit_a[4*q]}; end
    reg [XL-1:0] ex [G-1:0]; reg [YB-1:0] ey [G-1:0]; reg [T-1:0] em;
    localparam EA = $clog2(2 * WARPS);
    localparam EV = QMG != 0 ? 2 * G : G;      // QMG: bit 2 q: quad q's own pixels, 2 q + 1: the second one's
    localparam EH = QMG != 0 ? $clog2(EV) - 1 : 2;      // the quad's number: egi[EH:1]
    reg [EV-1:0] eqv [0:(1<<EA)-1];
    reg [EA:0] ew, er_; wire [EA-1:0] eh = er_[EA-1:0];
    wire [EA-1:0] ehq [G-1:0];      // (a copy of eh for each quad's RAM: one net to all was 6 ns)
    reg [EV-1:0] eg_done;
    reg e_set; reg [(1<<EA)-1:0] eqs; reg [EA:0] e_ns [1:0];      // the EMITs' band buffers; how many wait for each
    wire [EV-1:0] eleft = eqv[eh] & ~eg_done;
    reg [$clog2(EV+1)-1:0] egi;
    always @(*) begin egi = '0; for (int q = EV - 1; q >= 0; q = q - 1) if (eleft[q]) egi = ($clog2(EV+1))'(q); end
    wire e_any = ew != er_;
    wire [EA:0] e_n = ew - er_; reg eq_r, eq_q; always @(posedge clk) begin eq_r <= !reset && e_n < (EA+1)'((1 << EA) - 6); eq_q <= eq_r && !reset; end assign eq_room = eq_q;     // (timing: two cycles old, so room for two more; the second register is for the way to the core)
    wire rop_v = e_any && (|eleft);
    wire e_last = e_any && ((eleft & (eleft - 1'b1)) == '0);
    // (one small RAM a quad: all are written together, one is read)
    // (8 quads: in block RAMs, 32 bits wide to write and 4 to read, so nothing has to choose the quad; what is read comes a cycle later: r_v, r_set)
    localparam EQB = BAND && G == 8;
    wire [EB-1:0] eqo [G-1:0]; wire [EB-1:0] eo; reg r_vq, r_setq, r_lastq; wire r_v = EQB ? r_vq : rop_v, r_set = EQB ? r_setq : eqs[eh], r_last = EQB ? r_lastq : e_last;
    always @(posedge clk) begin r_vq <= rop_v && !reset; r_setq <= eqs[eh]; r_lastq <= e_last && !reset; end
    if (EQB) begin : eqb
        wire [G*EB-1:0] ed;
        for (genvar q = 0; q < G; q = q + 1) begin : d
            assign ed[q*EB +: EB] = EB'({ea_[q], ex[q], ey[q], em[4*q +: 4], emit_z[4*q+3], emit_z[4*q+2], emit_z[4*q+1], emit_z[4*q], emit_color[4*q+3], emit_color[4*q+2], emit_color[4*q+1], emit_color[4*q]});
        end
        eq_ram #(.EB(EB), .EA(EA)) m (.clk(clk), .clk2(clk2), .we(emit_valid), .wa(ew[EA-1:0]), .d(ed), .ra(eh), .rq(3'(egi)), .q(eo));
    end else begin : eql assign eo = eqo[QMG != 0 ? egi[EH:1] : egi]; end
    for (genvar q = 0; q < G; q = q + 1) if (!EQB) begin : eqr
        (* ram_style = "distributed" *) reg [EB-1:0] eq [0:(1<<EA)-1];
        reg [EA-1:0] rq /* synthesis syn_preserve = 1 */; always @(posedge clk) if (reset) rq <= '0; else if (e_last) rq <= rq + 1'b1;
        assign ehq[q] = rq; assign eqo[q] = eq[ehq[q]];
`ifdef SB_SIM
        always @(posedge clk) if (!reset && rq != eh) $display("SB_ERROR t=%0t ehq", $time);
`endif
        always @(posedge clk) if (emit_valid)
            eq[ew[EA-1:0]] <= EB'({ea_[q], ex[q], ey[q], em[4*q +: 4], emit_z[4*q+3], emit_z[4*q+2], emit_z[4*q+1], emit_z[4*q], emit_color[4*q+3], emit_color[4*q+2], emit_color[4*q+1], emit_color[4*q]});
    end
    wire [24:0] oa; if (BLD != 0) begin : oab assign oa = eo[EB-1 -: 25]; end else begin : oan assign oa = '0; end
    wire [XL-1:0] ox; wire [YB-1:0] oy; wire [3:0] omask; wire [63:0] o_z, o_c; wire [23:0] o_a;
    reg [G*MB-1:0] e2;
    if (QMG != 0) begin : mgo      // the second quad has a place of its own, and its pixels go back to theirs
        wire [MB-1:0] o2 [G-1:0]; for (genvar q = 0; q < G; q = q + 1) begin : w (* ram_style = "distributed" *) reg [MB-1:0] m [0:(1<<EA)-1]; always @(posedge clk) if (emit_valid) m[ew[EA-1:0]] <= e2[q*MB +: MB]; assign o2[q] = m[ehq[q]]; end
        wire [MB-1:0] o = o2[egi[EH:1]]; wire k = egi[0]; wire [1:0] v = k ? o[15:14] : 2'd0; wire [3:0] ml = eo[131:128] & (k ? o[13:10] : ~o[13:10]);
        assign ox = k ? {o[4:0], 1'b0} : eo[EB-EX-1 -: XL], oy = k ? {o[9:5], 1'b0} : eo[131+YB:132];
        for (genvar b = 0; b < 4; b = b + 1) begin : l wire [1:0] f = 2'(b) ^ v; assign omask[b] = ml[f], o_z[16*b +: 16] = eo[64 + 16*f +: 16], o_c[16*b +: 16] = eo[16*f +: 16], o_a[6*b +: 6] = oa[6*f +: 6]; end
    end else begin : nmgo assign ox = eo[EB-EX-1 -: XL], oy = eo[131+YB:132], omask = eo[131:128], o_z = eo[127:64], o_c = eo[63:0], o_a = oa[23:0]; end
    always @(posedge clk) begin
        if (emit_pre) begin ebl <= eb_w; em <= wt_mask[emit_pre_w]; e_set <= wt_set[emit_pre_w]; for (int q = 0; q < G; q = q + 1) {ex[q], ey[q]} <= wt_xy[q]; end
        if (QMG != 0 && emit_pre) for (int q = 0; q < G; q = q + 1) e2[q*MB +: MB] <= wt_m[q];
        if (emit_valid) for (int q = 0; q < EV; q = q + 1) eqv[ew[EA-1:0]][q] <= QMG == 0 ? |em[4*(q % G) +: 4] : q % 2 != 0 ? |(em[4*(q/2) +: 4] & e2[(q/2)*MB+10 +: 4]) : |(em[4*(q/2) +: 4] & ~e2[(q/2)*MB+10 +: 4]);
        if (emit_valid) eqs[ew[EA-1:0]] <= e_set;
        if (reset) begin ew <= '0; er_ <= '0; eg_done <= '0; e_ns[0] <= '0; e_ns[1] <= '0; end
        else begin
            if (emit_valid) ew <= ew + 1'b1;
            for (int s = 0; s < 2; s = s + 1) e_ns[s] <= e_ns[s] + (EA+1)'(emit_valid && e_set == s[0]) - (EA+1)'(r_last && r_set == s[0]);
            if (e_last) begin er_ <= er_ + 1'b1; eg_done <= '0; end
            else if (rop_v) eg_done[egi] <= 1'b1;
        end
    end
    wire [BA-1:0] r_addr;
    if (BAND) begin : rab
        if (PP) assign r_addr = {r_set, cell_a(oy[YB-1:1], 8'(ox[XL-1:1]))};
        else assign r_addr = cell_a(oy[YB-1:1], 8'(ox[XL-1:1]));
    end else begin : ran
        assign r_addr = {oy[YB-1:1], ox[XB-1:1]};
    end

    reg [3:0] w_mask;
    wire [15:0] z_rd [0:3];
    // the Z banks' read port: the ROP's quad, else (EZ) the scanner's
    wire [ZBA-1:0] zr_addr;
    // the early Z test reads a copy of the Z banks, so it does not wait for the ROP (only for a word being written)
    // (a memory for the even, one for the odd quad columns: 80 r + x / 4)
    wire [15:0] ez_rd [1:0][0:3];
    localparam EZA = 9;
    function automatic [EZA-1:0] cell_e(input [RB-1:0] r, input [6:0] x);       // x: a pixel's column / 4
        if (TILE) cell_e = EZA'({r, x[3:0]});
        else cell_e = {5'(r[2:0] * 3'd5) + {2'b00, x[6:4]}, x[3:0]};
    endfunction
    wire [EZA:0] ez_addr [1:0]; reg [EZA:0] w_ea; reg w_ep;     // of the quads tested; of the ROP's quad and its column's parity
    assign zr_addr = r_addr[ZBA-1:0];
    for (genvar p = 0; p < 2; p = p + 1) begin : ezp
        wire [3:0] q_far;
        assign ez_addr[p] = {band_set, cell_e(RB'(wh_row), 7'(w_qx[p][XL-1:2]))};
        for (genvar b = 0; b < 4; b = b + 1) begin : ezb assign q_far[b] = q_z >= ez_rd[p][b]; end
        assign q_hid[p] = &(~covq[p] | q_far);
        assign z_hazard[p] = (|w_mask) && w_ep == 1'(p) && w_ea == ez_addr[p];
    end

    // W stage
    reg [BA-1:0] w_addr;
    (* syn_ramstyle = "registers", syn_preserve = 1 *) reg [3:0][15:0] w_z, w_color;
    // A quad's way (timing: one step a cycle): R: its places are read. A: the old words come (a_*). B: depth compared, colour mixed (b_*). W: written (w_*). L: a cycle after that.
    // An older quad of the same place that is in A, B or W while this one is in R has not written what this one reads: seen in R (n1, n2, n3), taken over in B, A, A
    reg w_bl; reg [3:0] w_pass, lw_valid, lwc_valid; (* syn_ramstyle = "registers", syn_preserve = 1 *) reg [3:0][15:0] lw_z, lw_c;       // w_pass: these are written; lw_: the last ones that were: depths, colours
    reg [3:0] a_msk, b_msk; reg [BA-1:0] a_addr, b_addr; reg a_bl, b_bl;
    // (plain vectors kept as registers: as arrays Gowin's synthesis made block RAMs of the chain a, b, in a mode the chip does not have: PA2122)
    (* syn_ramstyle = "registers", syn_preserve = 1 *) reg [3:0][15:0] a_z, b_z, a_color, b_color; (* syn_ramstyle = "registers", syn_preserve = 1 *) reg [3:0][5:0] a_a, b_a;
    reg [EZA:0] a_ea, b_ea; reg a_ep, b_ep;
    // the clear writes in cycles the ROP does not (BAND: it runs beside the drawing)
    wire clr_step = clearing && (!BAND || w_mask == 4'd0);

    // read port of the colour banks: scan-out (all banks at the same bank address, pick one a
    // cycle later) or, with BAND, the write-out of a band line (two banks make a word)
    wire fl_set; wire [YB-1:0] fl_line; wire [7:0] fl_k, o_k;
    wire [BA-1:0] f_addr, f_addr2;            // the even line's banks, the odd line's
    if (BAND) begin : fab
        assign f_addr2 = {fl_set, cell_a(fl_line[YB-1:1], o_k)};
        if (PP) assign f_addr = {fl_set, cell_a(fl_line[YB-1:1], fl_k)};
        else assign f_addr = cell_a(fl_line[YB-1:1], fl_k);
    end else begin : fan
        assign f_addr = {fb_raddr[AB-1:XB+1], fb_raddr[XB-1:1]};
    end
    reg [1:0] f_bank;
    wire clr_z; wire ld_we; wire [5:0] ld_line; wire [3:0] ld_x; wire [63:0] ld_d;      // a tile's old colours (band_ctl.sv, R_LD)
    wire [15:0] f_rd [0:3];
    assign fb_rdata = f_rd[f_bank];
    wire [31:0] fl_rdata = {f_rd[1], f_rd[0]};
    assign x_wdata2 = {f_rd[3], f_rd[2]};

    genvar gb;
    generate
        for (gb = 0; gb < 4; gb = gb + 1) begin : bank
            // no_rw_check: a Z read that meets the write of the same quad takes lw_z instead (z_old);
            // the colour read port reads the band buffer that is not drawn or cleared
            reg [15:0] fr;
            wire [15:0] zrs [1:0]; reg zrs_s; always @(posedge clk) zrs_s <= r_addr[BA-1];
            assign z_rd[gb] = zrs[zrs_s];
            assign f_rd[gb] = fr;
            reg wpc /* synthesis syn_preserve = 1 */;      // w_pass[gb] again, for the colour that is taken over (timing)
            reg n1 /* synthesis syn_preserve = 1 */, n2 /* synthesis syn_preserve = 1 */, n3 /* synthesis syn_preserve = 1 */, n1b /* synthesis syn_preserve = 1 */;
            reg [15:0] zo;                     // the old depth in B
            wire [15:0] zo_b = (n1b && w_pass[gb] && !w_bl) ? w_z[gb] : zo;
            always @(posedge clk) begin
                n1 <= r_addr == a_addr; n2 <= r_addr == b_addr; n3 <= r_addr == w_addr; n1b <= n1;
                zo <= (n2 && w_pass[gb] && !w_bl) ? w_z[gb] : (n3 && lw_valid[gb]) ? lw_z[gb] : z_rd[gb];
                w_pass[gb] <= !reset && b_msk[gb] && (b_z[gb] < zo_b); wpc <= !reset && b_msk[gb] && (b_z[gb] < zo_b);
            end
            wire we = clr_step || w_pass[gb];
            wire [BA-1:0] wa = clr_step ? c_addr : w_addr;
            reg [15:0] w_mix;
            if (BLD == 0) begin : cb1
                (* no_rw_check *) reg [15:0] cbuf [0:BN-1];
                always @(posedge clk) if (we) cbuf[wa] <= clr_step ? clear_color : w_color[gb];
                if (BAND) begin : fc
                    // (the clear writes its second half of the lines through this port: nothing is read then)
                    wire [BA-1:0] fa = clr_step ? c_addr + BA'(CELLS / 2) : gb >= 2 ? f_addr2 : f_addr;
                    always @(posedge clk) begin
                        if (clr_step) cbuf[fa] <= clear_color;
                        fr <= cbuf[fa];
                    end
                end else begin : fv
                    always @(posedge fb_clk) fr <= cbuf[f_addr];
                end
                always @(*) w_mix = '0;
            end else begin : cb2
                wire [15:0] cr [1:0]; reg fs, ds; always @(posedge clk) begin fs <= fl_set; ds <= r_addr[BA-1]; end
                always @(*) fr = cr[fs];
                for (genvar s = 0; s < 2; s = s + 1) begin : cs
                    (* no_rw_check *) reg [15:0] cbuf [0:BN/2-1]; reg [15:0] q; assign cr[s] = q;
                    wire cc = clr_step && !clr_z && c_addr[BA-1] == 1'(s), rd = r_v && oa[24] && r_addr[BA-1] == 1'(s);
                    wire lb = ld_we && band_set == 1'(s) && ld_line[0] == 1'(gb >> 1);       // (nothing is drawn or read in this half then)
                    wire [BA-2:0] ca = lb ? (BA-1)'({ld_line[5:1], ld_x, 1'b0}) : wa[BA-2:0];
                    wire [BA-2:0] fa = lb ? (BA-1)'({ld_line[5:1], ld_x, 1'b1}) : cc ? c_addr[BA-2:0] + (BA-1)'(CELLS / 2) : rd ? r_addr[BA-2:0] : gb >= 2 ? f_addr2[BA-2:0] : f_addr[BA-2:0];
                    always @(posedge clk) if (lb || cc || (w_pass[gb] && w_addr[BA-1] == 1'(s))) cbuf[ca] <= lb ? ld_d[16*(gb & 1) +: 16] : cc ? clear_color : w_mix;
                    always @(posedge clk) if (cc || lb) cbuf[fa] <= lb ? ld_d[32 + 16*(gb & 1) +: 16] : clear_color; else q <= cbuf[fa];        // (no read in a write's cycle: this chip has no read-before-write)
                end
                reg c1b /* synthesis syn_preserve = 1 */; reg [15:0] co; wire [15:0] mx; wire [15:0] co_b = (c1b && wpc) ? w_mix : co;
                wire [32:0] pw; wire [5:0] wq; blend_a mixa (.clk(clk), .s(a_color[gb]), .a(a_a[gb][5:1]), .add(a_a[gb][0]), .pw(pw), .wq(wq));
                blend_b mix (.s(b_color[gb]), .d(co_b), .pw(pw), .wq(wq), .on(b_bl), .y(mx));
`ifdef SB_SIM
                wire [15:0] mx0; blend mix0 (.s(b_color[gb]), .d(co_b), .a(b_a[gb][5:1]), .add(b_a[gb][0]), .on(b_bl), .y(mx0));
                always @(posedge clk) if (!reset && b_msk[gb] && mx != mx0) $display("SB_ERROR t=%0t blend", $time);
`endif
                always @(posedge clk) begin c1b <= n1; co <= (n2 && wpc) ? w_mix : (n3 && lwc_valid[gb]) ? lw_c[gb] : cr[ds]; w_mix <= mx; lw_c[gb] <= w_mix; end
            end
            for (genvar s = 0; s < 2; s = s + 1) begin : zs
                (* no_rw_check *) reg [15:0] zbuf [0:ZBN-1]; reg [15:0] zr;
                wire zc = clr_step && c_addr[BA-1] == 1'(s);        // lines 0 .. 5 here, 6 .. 11 through the read port
                wire zw = zc || (w_pass[gb] && !w_bl && w_addr[BA-1] == 1'(s));
                wire [ZBA-1:0] zwa = zc ? c_addr[ZBA-1:0] : w_addr[ZBA-1:0], zra = zc ? c_addr[ZBA-1:0] + ZBA'(CELLS / 2) : zr_addr;
                always @(posedge clk) if (zw) zbuf[zwa] <= zc ? 16'hFFFF : w_z[gb];
                always @(posedge clk) begin
                    if (zc) zbuf[zra] <= 16'hFFFF;
                    zr <= zbuf[zra];
                end
                assign zrs[s] = zr;
            end
            for (genvar p = 0; p < 2; p = p + 1) begin : zp
                (* no_rw_check *) reg [15:0] zcpy [0:(2<<EZA)-1]; reg [15:0] er_q;
                wire zw = clr_step || (w_pass[gb] && !w_bl && w_ep == 1'(p));
                always @(posedge clk) begin
                    if (zw) zcpy[clr_step ? {c_addr[BA-1], c_addr[EZA-1:0]} : w_ea] <= clr_step ? 16'hFFFF : w_z[gb];
                    er_q <= zcpy[ez_addr[p]];
                end
                assign ez_rd[p][gb] = er_q;
            end
        end
    endgenerate

    always @(posedge fb_clk) f_bank <= {fb_raddr[XB], fb_raddr[0]};
    // BAND clear: rows of the band buffer, the columns that are on screen
    localparam CW = BAND ? (FB_W / 2) : 1;
    wire c_last = HX ? (c_addr[CLB-1:0] == CLB'(CELLS / 2 - 1)) : BAND ? (c_addr[BA-(PP ? 2 : 1):8] == {(BHB - 1){1'b1}} && c_addr[7:0] == CW - 1) : (c_addr == BN - 1);
    always @(posedge clk) begin
        if (reset) begin
            w_mask <= 4'd0; a_msk <= 4'd0; b_msk <= 4'd0;
            lw_valid <= 4'd0; lwc_valid <= 4'd0; w_bl <= 1'b0; a_bl <= 1'b0; b_bl <= 1'b0;
            clearing <= 1'b0;
        end else begin
            lw_valid <= w_bl ? 4'd0 : w_pass; lwc_valid <= w_pass;
            a_msk <= r_v ? omask : 4'd0; a_addr <= r_addr; a_ea <= {r_set, cell_e(oy[YB-1:1], 7'(ox[XL-1:2]))}; a_ep <= ox[1]; a_bl <= oa[24];
            b_msk <= a_msk; b_addr <= a_addr; b_ea <= a_ea; b_ep <= a_ep; b_bl <= a_bl;
            w_mask <= b_msk; w_addr <= b_addr; w_ea <= b_ea; w_ep <= b_ep; w_bl <= b_bl;
            for (int l = 0; l < 4; l = l + 1) begin
                lw_z[l] <= w_z[l]; w_z[l] <= b_z[l]; b_z[l] <= a_z[l]; a_z[l] <= o_z[16*l +: 16];
                w_color[l] <= b_color[l]; b_color[l] <= a_color[l]; a_color[l] <= o_c[16*l +: 16]; b_a[l] <= a_a[l]; a_a[l] <= o_a[6*l +: 6];
            end
            if (!BAND && clear_go) begin
                clearing <= 1'b1;
                c_addr <= 0;
            end else if (BAND && clr_go) begin
                clearing <= 1'b1;
                c_addr <= PP ? {clr_set, {(BA - 1){1'b0}}} : 0;
            end else if (clr_step) begin
                if (BAND && !HX && c_addr[7:0] == CW - 1) c_addr <= {c_addr[BA-1:8] + 1'b1, 8'd0};
                else c_addr <= c_addr + 1'b1;
                if (c_last) clearing <= 1'b0;
            end
        end
    end

    // ------------------------------------------------------------------
    // BAND: binning, band order, write-out
    // ------------------------------------------------------------------
    // the walk has nothing left of this band (the warps may still draw it): band_ctl goes on to the next one
    wire pipe_idle = !qf_any && !tri_busy && !wp_v && !wf_any && !zq_v && qt == 2'b00 && !scanning && !pl_busy && !mg_any;
    reg [1:0] back_busy;
    always @(*) for (int s = 0; s < 2; s = s + 1)
        back_busy[s] = (|(running & (s[0] ? wt_set : ~wt_set))) || (pl_busy && band_set2 == s[0]) || (emit_pre && wt_set[emit_pre_w] == s[0]) || (emit_valid && e_set == s[0]) ||
                       e_ns[s] != '0 || ((|w_mask) && w_addr[BA-1] == s[0]) || ((|b_msk) && b_addr[BA-1] == s[0]) || ((|a_msk) && a_addr[BA-1] == s[0]);
    wire render_busy;
    always @(posedge clk) sw_rdy <= !reset && sw_req && !sw_done && pipe_idle && back_busy == 2'b00 && !(|running) && !tc_busy && {a_msk, b_msk, w_mask} == 12'd0;
    generate if (BAND) begin : bandc
        wire [4:0] rec_addr; wire rec_re; wire [31:0] rec_word = 32'd0;
        wire cmd = reg_we && reg_addr == 5'd1;
        (* keep *) wire [31:0] n_tri_bands, n_carry;
        wire tri_go_nc, rec_start, bc_we; wire [4:0] bc_k; wire [31:0] bc_d; wire [15:0] cur_id, b_zmin;
        wire [MA-1:0] ba [2:0]; wire [5:0] bn [2:0];
        for (genvar q = 0; q < 3; q = q + 1) begin : bx assign x_addr[2+q] = ba[q]; assign x_nb[2+q] = bn[q]; end
        band_ctl #(.MA(MA), .XM(1), .GRP(TILE), .LIT(1), .SREC(SREC), .CORES(CORES), .CORE(CORE), .CB(CB), .BHB(BHB), .H12(H12), .TILE(TILE), .RQ(RQ), .PAIRS(PAIRS), .FB_W(FB_W), .FB_H(FB_H), .PP(PP), .ZS(0), .EW(EW), .ATTR(ATTR), .SUBMIT(SUBMIT), .HALF(HALF)) ctl (
            .clk(clk), .reset(reset), .ext(1'b0), .full(r28), .fb_base(fb_base), .r_base(r_base), .b_base(b_base), .a_base(a_base), .size(size),
            .cmd_bin(cmd && reg_wdata[0]), .cmd_frame(cmd && reg_wdata[2]), .cmd_render(cmd && reg_wdata[3]), .cmd_last(reg_wdata[20:16]),
            .grp(grp), .pt_we(pt_we), .pt_f(pt_f), .pt_i(pt_i), .pt_d(pt_d), .sw_req(sw_req), .sw_p(sw_p), .sw_done(sw_done), .clr_z(clr_z),
            .cmd_count(cmd && reg_wdata[4]), .count(reg_wdata[31:16]),
            .bin_busy(bin_busy), .render_busy(render_busy),
            .rec_word(rec_word), .rec_addr(rec_addr), .rec_re(rec_re),
            .h_by0(h_by0), .hw_we(hw_we), .hw_addr(hw_addr), .hw_data(hw_data),
            .cur_id(cur_id), .zmin(b_zmin), .rec_start(rec_start), .bc_we(bc_we), .bc_k(bc_k), .bc_n(), .bc_d(bc_d), .rec_got(rec_got), .rec_take(rec_take), .box_we(box_we), .box(box), .org(bc_org), .eg_we(eg_we), .eg_i(eg_i), .eg_a(eg_a), .eg_b(eg_b), .eg_e(eg_e), .slot_ok(slot_ok), .tri_go(tri_go_nc), .tri_pend(1'b0), .back_busy(back_busy), .band_fin(band_fin), .pipe_idle(pipe_idle),
            .band_y0(band_y0), .band_x0(band_x0), .band_set(band_set), .band_set2(band_set2),
            .fl_set(fl_set), .fl_line(fl_line), .fl_k(fl_k), .fl_rdata(fl_rdata),
            .clr_go(clr_go), .clr_set(clr_set), .clr_busy(clearing), .zclr_go(), .zclr_busy(1'b0),
            .m_req(), .m_we(), .m_addr(), .m_nb(), .m_ack(1'b0), .m_wr_next(1'b0), .m_wdata(), .m_rd_valid(1'b0), .m_rdata(32'd0), .m_done(1'b0),
            .x_req(x_req[4:2]), .x_we(x_we[4:2]), .x_addr(ba), .x_nb(bn), .x_wdata(x_wdata), .x_ack(x_ack[4:2]), .x_wr_next(x_wr_next), .x_rd_valid(x_rd_valid[4:2]),
            .rt_v(rt_v), .rt_ready(rt_ready), .rt_p0(rt_p0), .rt_p1(rt_p1), .rt_p2(rt_p2), .rt_neg(rt_neg), .rt_z(rt_z),
            .o_req(x_req[5]), .o_addr(x_addr[5]), .o_ack(x_ack[5]), .o_wr_next(x_wr_next2), .o_done(x_done[5]), .o_k(o_k), .x_rec(x_rdata[2]), .x_y(x_rdata[4][31:0]), .x_done(x_done[4:2]), .ld_we(ld_we), .ld_line(ld_line), .ld_x(ld_x), .ld_d(ld_d), .bw_we(bw_we), .bw_k(bw_k), .bw_d(bw_d), .bw_ty(bw_ty), .n_tri_bands(n_tri_bands), .n_carry(n_carry));
    end endgenerate

    assign busy = qf_any || mg_any || e_any || (EQB && r_vq) || tc_busy || scan_busy || scanning || wp_v || pl_busy || (|running) || emit_valid || (|w_mask) || (|b_msk) || (|a_msk) || clearing || clear_go || render_busy;
endmodule

// 8 words of EB bits written together, one read (a cycle later): a block RAM for every 4 bits, 32 bits wide at its write port
module eq_ram #(parameter EB = 144, parameter EA = 4, parameter NL = 16) (
    input wire clk, input wire clk2, input wire we, input wire [EA-1:0] wa, input wire [8*EB-1:0] d, input wire [EA-1:0] ra, input wire [2:0] rq, output wire [EB-1:0] q
);
`ifdef TG_GOWIN
    // (16 bits to write, 4 to read: Gowin's P&R makes two block RAMs of one that is 32 wide, and says so only there)
    // (written twice in a cycle of clk, on clk2: quads 0 .. 3 at the edge between, 4 .. 7 at the common edge; half the block RAMs)
    // (the top NL bits in LUT RAMs, one for each word, 8 block RAMs less for 16 bits: the DDR3 controller has its own)
    localparam EM = EB - NL, N = (EM + 3) / 4; wire [4*N-1:0] o; assign q[EM-1:0] = o[EM-1:0];
    wire [NL-1:0] lo [7:0]; reg [NL-1:0] lq; assign q[EB-1:EM] = lq; always @(posedge clk) lq <= lo[rq];
    reg tg = 1'b0, tg2 = 1'b0, mid = 1'b0; always @(posedge clk) tg <= !tg; always @(posedge clk2) begin tg2 <= tg; mid <= tg == tg2; end      // mid: the next clk2 edge is the one between
    // (at the common edge we and wa change on clk while clk2 takes them, and the timing report knows no skew between the two: so that write uses copies)
    reg weh = 1'b0; reg [EA-1:0] wah; always @(posedge clk2) if (mid) begin weh <= we; wah <= wa; end
    wire wen = mid ? we : weh; wire [EA-1:0] wan = mid ? wa : wah;
    for (genvar w = 0; w < 8; w = w + 1) begin : l
        (* ram_style = "distributed" *) reg [NL-1:0] m [0:(1<<EA)-1]; assign lo[w] = m[ra];
        always @(posedge clk) if (we) m[wa] <= d[w*EB + EM +: NL];
    end
    for (genvar i = 0; i < N; i = i + 1) begin : b
        wire [15:0] di0, di1; wire [31:0] dn; assign o[4*i +: 4] = dn[3:0];
        for (genvar w = 0; w < 4; w = w + 1) begin : n
            for (genvar k = 0; k < 4; k = k + 1) begin : t
                if (4 * i + k < EM) begin : u assign di0[4*w+k] = d[w*EB + 4*i + k], di1[4*w+k] = d[(w+4)*EB + 4*i + k]; end
                else begin : z assign di0[4*w+k] = 1'b0, di1[4*w+k] = 1'b0; end
            end
        end
        SDPB #(.READ_MODE(1'b0), .BIT_WIDTH_0(16), .BIT_WIDTH_1(4), .BLK_SEL_0(3'b000), .BLK_SEL_1(3'b000), .RESET_MODE("SYNC")) r (
            .DO(dn), .CLKA(clk2), .CEA(wen), .CLKB(clk), .CEB(1'b1), .OCE(1'b1), .RESET(1'b0), .BLKSELA(3'b000), .BLKSELB(3'b000),
            .ADA({9'(wan), !mid, 4'b0011}), .DI({16'd0, mid ? di0 : di1}), .ADB({12'({ra, rq}), 2'b00}));
    end
`else
    reg [8*EB-1:0] m [0:(1<<EA)-1]; reg [EB-1:0] r; assign q = r;
    always @(posedge clk) begin r <= m[ra][rq * EB +: EB]; if (we) m[wa] <= d; end
`endif
endmodule

// One bank of the constants, a copy for every two quads: two words written in one cycle of clk (one on each edge of clk2, twice clk), two read a copy:
// the even quad's at the common edge (cap keeps it from the edge between to the next one), the odd quad's at the edge between. Both are there for registers on
// clk to take at the next common edge, as from a block RAM of their own on clk.
// ra has the whole cycle: rbq and the block RAM's address are taken at common edges only (x138_cmb.sdc)
module cm_ram #(parameter AB = 10, parameter G = 8) (
    input wire clk, input wire clk2,
    input wire we0, input wire [AB-1:0] wa0, input wire [31:0] wd0, input wire we1, input wire [AB-1:0] wa1, input wire [31:0] wd1,
    input wire [AB-1:0] ra [G-1:0], output wire [31:0] q [G-1:0]
);
`ifdef TG_GOWIN
    if (G <= 6) begin : sm      // up to 24 lanes: a memory a quad, read with a whole cycle to go (shared by two quads, what is read had half a cycle: the slowest path of the 32 lanes' circuit)
        reg tg = 1'b0, tg2 = 1'b0, mid /* synthesis syn_preserve = 1 */ = 1'b0; always @(posedge clk) tg <= !tg; always @(posedge clk2) begin tg2 <= tg; mid <= tg == tg2; end
        for (genvar g = 0; g < G; g = g + 1) begin : c
            wire [AB-1:0] rg = ra[g];
            reg v0 /* synthesis syn_preserve = 1 */, v1 /* synthesis syn_preserve = 1 */; reg [AB-1:0] a0 /* synthesis syn_preserve = 1 */, a1 /* synthesis syn_preserve = 1 */; reg [31:0] d0 /* synthesis syn_preserve = 1 */, d1 /* synthesis syn_preserve = 1 */;
            always @(posedge clk) begin v0 <= we0; v1 <= we1; a0 <= wa0; a1 <= wa1; d0 <= wd0; d1 <= wd1; end
            // (what is written, once a memory: they lie all over the chip and there is half a cycle to get there)
            reg w /* synthesis syn_preserve = 1 */; reg [AB-1:0] a /* synthesis syn_preserve = 1 */; reg [31:0] d /* synthesis syn_preserve = 1 */;
            always @(posedge clk2) begin w <= mid ? v0 : v1; a <= mid ? a0 : a1; d <= mid ? d0 : d1; end
            if (AB <= 9) begin : n
                wire [31:0] o; assign q[g] = o;
                SDPB #(.READ_MODE(1'b0), .BIT_WIDTH_0(32), .BIT_WIDTH_1(32), .BLK_SEL_0(3'b000), .BLK_SEL_1(3'b000), .RESET_MODE("SYNC")) r (
                    .DO(o), .CLKA(clk2), .CEA(w), .CLKB(clk), .CEB(1'b1), .OCE(1'b1), .RESET(1'b0), .BLKSELA(3'b000), .BLKSELB(3'b000),
                    .ADA({9'(a), 5'b01111}), .DI(d), .ADB({9'(rg), 5'b00000}));
            end else for (genvar h = 0; h < 2; h = h + 1) begin : n
                wire [31:0] o; assign q[g][16*h +: 16] = o[15:0];
                SDPB #(.READ_MODE(1'b0), .BIT_WIDTH_0(16), .BIT_WIDTH_1(16), .BLK_SEL_0(3'b000), .BLK_SEL_1(3'b000), .RESET_MODE("SYNC")) r (
                    .DO(o), .CLKA(clk2), .CEA(w), .CLKB(clk), .CEB(1'b1), .OCE(1'b1), .RESET(1'b0), .BLKSELA(3'b000), .BLKSELB(3'b000),
                    .ADA({10'(a), 4'b0011}), .DI({16'd0, d[16*h +: 16]}), .ADB({10'(rg), 4'b0000}));
            end
        end
    end else begin : sh
    reg tg = 1'b0, tg2 = 1'b0; always @(posedge clk) tg <= !tg; always @(posedge clk2) tg2 <= tg;
    reg v0, v1; reg [AB-1:0] a0, a1; reg [31:0] d0, d1;
    always @(posedge clk) begin v0 <= we0; v1 <= we1; a0 <= wa0; a1 <= wa1; d0 <= wd0; d1 <= wd1; end
    // (what is written, and mid, once for every two quads' block RAMs: they lie all over the chip and there is half a cycle)
    localparam GC = (G + 1) / 2;
    for (genvar g = 0; g < GC; g = g + 1) begin : cc
        reg mid /* synthesis syn_preserve = 1 */ = 1'b0; always @(posedge clk2) mid <= tg == tg2;      // mid: the next clk2 edge is the one between
        reg w /* synthesis syn_preserve = 1 */; reg [AB-1:0] a /* synthesis syn_preserve = 1 */; reg [31:0] d /* synthesis syn_preserve = 1 */;
        always @(posedge clk2) begin w <= mid ? v0 : v1; a <= mid ? a0 : a1; d <= mid ? d0 : d1; end
        wire [AB-1:0] rae = ra[2*g]; reg [AB-1:0] rbq; reg [31:0] cap; wire [31:0] o;
        if (2 * g + 1 < G) begin : odd
            wire [AB-1:0] rao = ra[2*g+1]; always @(posedge clk2) if (!mid) rbq <= rao;
            assign q[2*g+1] = o;
        end else begin : one always @(posedge clk2) rbq <= '0; end
        always @(posedge clk2) if (mid) cap <= o;
        assign q[2*g] = cap;
        wire [AB-1:0] rg = mid ? rbq : rae;
        for (genvar h = 0; h < 2; h = h + 1) begin : n
            wire [31:0] oh; assign o[16*h +: 16] = oh[15:0];
            SDPB #(.READ_MODE(1'b0), .BIT_WIDTH_0(16), .BIT_WIDTH_1(16), .BLK_SEL_0(3'b000), .BLK_SEL_1(3'b000), .RESET_MODE("SYNC")) r (
                .DO(oh), .CLKA(clk2), .CEA(w), .CLKB(clk2), .CEB(1'b1), .OCE(1'b1), .RESET(1'b0), .BLKSELA(3'b000), .BLKSELB(3'b000),
                .ADA({10'(a), 4'b0011}), .DI({16'd0, d[16*h +: 16]}), .ADB({10'(rg), 4'b0000}));
        end
    end
    end
`else
    for (genvar g = 0; g < G; g = g + 1) begin : c
        (* ram_style = "block", no_rw_check *) reg [31:0] m [0:(1<<AB)-1]; reg [31:0] o; assign q[g] = o;
        always @(posedge clk) begin
            if (we0) m[wa0] <= wd0;
            if (we1) m[wa1] <= wd1;
            o <= m[ra[g]];
        end
    end
`endif
endmodule

// the signs of b0 + K0 d and b1 + K1 d (24 bits each, K1 -3 .. 3) in one multiplier with its adder
module edge2 #(parameter integer K0 = 1, parameter integer K1 = 1) (input wire signed [15:0] d, input wire [23:0] b0, input wire [23:0] b1, output wire n0, output wire n1);
    localparam signed [26:0] K = K1 * (1 << 24) + K0; wire [47:0] v; wire [47:0] c = {b1, ~b0[23], b0[22:0]};
    assign n0 = !v[23]; assign n1 = v[47];
`ifdef TG_GW5A
    MULTALU27X18 #(.C_SEL(1'b1), .ADD_SUB_0(1'b0), .ADD_SUB_1(1'b0), .CASI_SEL(1'b0), .ACC_SEL(1'b0), .A_SEL(1'b0), .P_SEL(1'b0)) m (
        .DOUT(v), .CASO(), .SOA(), .A(K), .B({{2{d[15]}}, d}), .C(c), .D(26'd0), .SIA(27'd0), .CASI(48'd0),
        .ACCSEL(1'b0), .PSEL(1'b0), .ASEL(1'b0), .PADDSUB(1'b0), .CSEL(1'b0), .CASISEL(1'b0), .ADDSUB(2'b00), .CLK(2'b00), .CE(2'b11), .RESET(2'b00));
`else
    assign v = c + 48'(d * K);
`endif
endmodule
