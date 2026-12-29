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
//             bit 4 (PAIRS, LIT): records of 56 words, three planes more a triangle (constants 16 .. 24); 0: constants 16 .. 31 are
//             the frame's: register 12 writes them one after the other, from 16 on after a write to CTRL, while nothing is drawn
//   1 CMD     1: draw the triangle set up in 2..20, 2: clear colour (reg 23) and Z (to FFFF)
//             BAND: bit 2 a new frame, bit 4 the count (31:16), bit 3 render (20:16: the last band, 0: all) (band_ctl)
//   2 BBOX    x0[7:0] x1[15:8] y0[23:16] y1[31:24] (inclusive, x0 and y0 even)
//   3..5   E0..E2 at (x0, y0)       6..8 E per pixel in x      9..11 E per pixel in y
//   12..14 Z, U, V at (x0, y0) (16.16)   15..17 per pixel in x   18..20 per pixel in y
//   21 TEXADDR   22 TEXDATA (writes a texel, address increments)   23 CLEAR colour
//   24 ENTRY  PC where a warp starts from its second quad on (the first starts at 0), so a
//             shader can load its constants once per warp; registers stay between quads
module raster #(
`ifndef TG_BIG
    parameter HQB = 5, parameter SKIP = 1, parameter SREC = 0,     // band_ctl
    parameter PF1 = 0,             // FPIN: one converter to FP32 instead of two, a quad's start takes a cycle more
`endif
    parameter QF = 2,              // quads waiting for a warp (ATTR = 0; a power of two; 0: none)
    parameter FPIN = 0,            // 1 (ATTR = 0, FPRF core): x, y also as FP32 to F0, F1; a second read port on the constants (one BSRAM)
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
`ifndef TG_BIG
    parameter TILE = 0,            // 1 (BAND, BHB = 3): tiles of 64 x 64 pixels, the picture's size is register 2 (band_ctl.sv); FB_W, FB_H: only what it is after a reset
`endif
    parameter BAND = 0,            // 1: band rendering (band_ctl.sv): frame in SDRAM, FB_W x FB_H up to 1023
    parameter PAIRS = 0,           // band_ctl: a record is two triangles (two constant slots)
    parameter T28 = 0,             // LIT: CTRL bit 5 (with bit 4): records of 28 numbers a triangle (band_ctl), numbers 16 .. 27 where c_t16 is high; and still the 16 constants of all triangles
    parameter LIT = 0,             // PAIRS: 12 constants a triangle, the last three the light's plane
    parameter SLB = PAIRS ? 4 : 3, // log2 constant slots (up to 5, a block RAM of 512 words)
`ifndef TG_BIG
    parameter CM2X = 0,            // 1 (FPIN): the constants in one block RAM read twice a cycle (cmem_2r in rf_u2x.sv): c_q is there for the first half, c2_q for the second
`endif
    parameter SLW = LIT ? 5 : 4,   // log2 words of a slot (LIT: constants 16 .. 24 with CTRL bit 4; SLB + SLW: at most 9)
    parameter RQ = 2,              // band_ctl: triangle records read ahead (2 or 4)
    parameter BANDS12 = 1,         // with BAND, BHB = 3, 320 wide: 12 lines a band instead of 8, in the same block RAMs
    parameter BHB = 3,             // with BAND: log2 band height
    parameter PP = 1,              // with BAND: two band buffers (draw one while the other is written out)
    parameter ZS = 1,              // with BAND and PP: one Z buffer (half the Z BSRAMs), cleared before each band
    parameter TCTS = 2,            // with TEXC: log2 texture tile side (2: 4 x 4, 3: 8 x 8)
    parameter TCWAYS = 1,          // with TEXC: cache ways
    parameter TEXQ = 1,            // with TEXC: texture requests at once
    parameter HALF = 0,            // the SDRAM runs at half of clk
    parameter TEXUP = 1,           // TEXC: 0 no texture upload through TEXDATA (the host writes the texture to SDRAM)
    parameter SUBMIT = 1,          // BAND: 0 no host triangle submit (a GPU program writes the records)
    parameter ATTR = 1             // 1: z / u / v interpolated here and preloaded; 0: the shader computes
                                   // them from the triangle's constants: preload R1 their base (LDC), R2 x, R3 y
) (
    input wire clk,
`ifndef TG_BIG
    input wire clk2,                   // CM2X: twice clk
`endif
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
    output wire [9:0] warp_pc [WARPS-1:0],
    input wire [WARPS-1:0] warp_done,
    output reg [WARPS-1:0] preload_we,
    output reg [4:0] preload_ra,
    output reg [D-1:0] preload_d [T-1:0],
    output reg preload_wide,                   // also write preload_d_hi to register preload_ra + 1
    output reg [D-1:0] preload_d_hi [T-1:0],
    input wire preload_ok,                     // the core writes the preload this cycle (else hold it)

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
    input wire tr_ready,                       // the core takes tr_* this cycle

    // SDRAM client port (TEXC = 1): see sdram_ctrl.sv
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
    output wire reg_ready,          // the host may write a register this cycle

    // TEXC: outside raster mode the texture cache's data memory serves as dmem_sd's vertex memory
    input wire vm_we, input wire [11:0] vm_a, input wire [15:0] vm_d, output wire [15:0] vm_q,
    input wire vm_we2, input wire [11:0] vm_a2, input wire [15:0] vm_d2, output wire [15:0] vm_q2,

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
    input wire [8:0] c_raddr, input wire c_t16,
    output reg [31:0] c_q,
    output reg [31:0] c2_q,                    // the word before c_q's
    output wire preload_f_we,                  // FPIN: the pixel's x, y as FP32 for F0, F1, beside the first two steps
    output wire [4:0] preload_fa,
    output wire [31:0] preload_fd [T-1:0]
);
    localparam WB = (WARPS > 1) ? $clog2(WARPS) : 1;
    localparam CB = BAND ? 10 : 8;     // coordinate bits
    localparam XB = $clog2(FB_W);
    // BANDS12: bands of 12 lines (BHB = 3). A bank then holds its 6 x 160 pixels without gaps, in the 1024 words that 8 lines of 256 took
`ifdef TG_BIG
    localparam H12 = BAND && BANDS12 && (BHB == 3) && (FB_W == 320);
    localparam YB = BAND ? (H12 ? 4 : BHB) : $clog2(FB_H);
`else
    localparam H12 = BAND && BANDS12 && (BHB == 3) && (FB_W == 320) && !TILE;
    localparam YB = BAND ? (TILE ? 6 : H12 ? 4 : BHB) : $clog2(FB_H);
    localparam XL = TILE ? 6 : XB;     // columns in the buffer
    localparam HX = H12 || TILE, CELLS = TILE ? 1024 : 960;           // a bank's words without gaps
`endif
    localparam N = FB_W * FB_H;
    localparam AB = $clog2(N);

    // ------------------------------------------------------------------
    // Host registers
    // ------------------------------------------------------------------
    reg mode;
    reg full;                          // T28: CTRL bit 5
    reg ext;                           // CTRL bit 4: records with three planes more (band_ctl)
    reg [2:0] npre;                    // registers to preload (1..5)
    // The triangle registers are written into a shadow set (h_*). CMD draw marks it pending;
    // the scanner copies it into its own set when it starts the triangle, which can be the
    // same cycle it finishes the one before. So the host can write triangle n + 1 while
    // triangle n is scanned; scan_busy (pending) tells it when the shadow set is free again.
    reg [CB-1:0] h_bx0, h_bx1, h_by0, h_by1;
`ifdef TG_BIG
    reg signed [EW-1:0] h_e0 [0:2];
    reg signed [EW-1:0] h_edx [0:2];
    reg signed [EW-1:0] h_edy [0:2];
    reg [31:0] h_a0 [0:2];
    reg [31:0] h_adx [0:2];
    reg [31:0] h_ady [0:2];
`else
    wire signed [EW-1:0] h_e0 [0:2];
    wire signed [EW-1:0] h_edx [0:2];
    wire signed [EW-1:0] h_edy [0:2];
    wire [31:0] h_a0 [0:2];
    wire [31:0] h_adx [0:2];
    wire [31:0] h_ady [0:2];
`endif
    reg [CB-1:0] bx0, bx1, by1;        // the scanner's copy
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
    reg [9:0] entry;
`ifndef TG_BIG
    reg [17:0] size;                   // TILE
`endif
    assign raster_mode = mode;

    // BAND: while rendering, band_ctl loads triangles into the shadow registers through the
    // same decode (hw_*); the host only writes them while binning
    wire [31:0] bc_org; reg [31:0] h_org, s_org;     // the first vertex {y, x} (12.4) of the triangle waiting, being scanned
    wire box_we, eg_we; wire [4*CB-1:0] box; wire [1:0] eg_i; wire [15:0] eg_a, eg_b; wire [EW-1:0] eg_e;
    wire hw_we; wire [4:0] hw_addr; wire [31:0] hw_data;
    wire rw_we = reg_we || hw_we;
    wire [4:0] rw_addr = hw_we ? hw_addr : reg_addr;
    wire [31:0] rw_wdata = hw_we ? hw_data : reg_wdata;
    reg [20:0] fb_base, r_base, b_base, a_base;
    reg clear_go;
`ifndef TG_BIG
    localparam HTRI = !BAND || ATTR || SUBMIT;         // triangles from register writes (0: band_ctl's edge unit alone has these registers)
`endif
    always @(posedge clk) begin
        clear_go <= 1'b0;
        tex_inval <= 1'b0;
        if (reset) begin
            tex_base <= 21'd0;
            tex_lw <= 4'd6; tex_lh <= 4'd6;
            mode <= 1'b0; ext <= 1'b0; full <= 1'b0;
            npre <= 3'd5;
            tex_waddr <= 0;
            clear_color <= 16'h0000;
            entry <= 10'd0;
`ifndef TG_BIG
            size <= {1'b0, FB_W > 512, 2'b00, 6'(FB_H - 1), 4'((FB_H - 1) / 64), 4'((FB_W - 1) / 64)};
`endif
        end else if (rw_we) begin
            case (rw_addr)
                5'd0: begin
                    mode <= reg_wdata[0]; ext <= LIT && reg_wdata[4]; full <= T28 && reg_wdata[5];
                    npre <= (reg_wdata[3:1] == 3'd0 || reg_wdata[3:1] > 3'd5) ? 3'd5 : reg_wdata[3:1];
                end
                5'd1: clear_go <= rw_wdata[1] && !BAND;
`ifdef TG_BIG
                5'd2: if (BAND) begin h_bx0 <= rw_wdata[CB-1:0]; h_bx1 <= rw_wdata[16+CB-1:16]; end
                      else begin h_bx0 <= rw_wdata[7:0]; h_bx1 <= rw_wdata[15:8]; h_by0 <= rw_wdata[23:16]; h_by1 <= rw_wdata[31:24]; end
                5'd25: if (BAND) begin h_by0 <= rw_wdata[CB-1:0]; h_by1 <= rw_wdata[16+CB-1:16]; end
`else
                5'd2: if (!HTRI) size <= reg_wdata[17:0]; else if (BAND) begin h_bx0 <= rw_wdata[CB-1:0]; h_bx1 <= rw_wdata[16+CB-1:16]; end
                      else begin h_bx0 <= rw_wdata[7:0]; h_bx1 <= rw_wdata[15:8]; h_by0 <= rw_wdata[23:16]; h_by1 <= rw_wdata[31:24]; end
                5'd25: if (BAND && HTRI) begin h_by0 <= rw_wdata[CB-1:0]; h_by1 <= rw_wdata[16+CB-1:16]; end
`endif
                5'd28: fb_base <= rw_wdata[20:0];
                5'd29: r_base <= rw_wdata[20:0];
                5'd30: b_base <= rw_wdata[20:0];
                5'd31: a_base <= rw_wdata[20:0];
`ifdef TG_BIG
                5'd3, 5'd4, 5'd5: h_e0[rw_addr - 5'd3] <= rw_wdata[EW-1:0];
                5'd6, 5'd7, 5'd8: h_edx[rw_addr - 5'd6] <= rw_wdata[EW-1:0];
                5'd9, 5'd10, 5'd11: h_edy[rw_addr - 5'd9] <= rw_wdata[EW-1:0];
                5'd12, 5'd13, 5'd14: h_a0[rw_addr - 5'd12] <= rw_wdata;
                5'd15, 5'd16, 5'd17: h_adx[rw_addr - 5'd15] <= rw_wdata;
                5'd18, 5'd19, 5'd20: h_ady[rw_addr - 5'd18] <= rw_wdata;
`endif
                5'd21: begin tex_waddr <= reg_wdata[TEX_AB-1:0]; tex_inval <= 1'b1; end
                5'd26: begin tex_base <= reg_wdata[20:0]; tex_inval <= 1'b1; end
                5'd27: begin tex_lw <= reg_wdata[3:0]; tex_lh <= reg_wdata[7:4]; tex_inval <= 1'b1; end
                5'd22: tex_waddr <= tex_waddr + 1'b1;
                5'd23: clear_color <= reg_wdata[15:0];
                5'd24: entry <= reg_wdata[9:0];
                default: ;
            endcase
        end
        if (box_we) begin {h_by1, h_by0, h_bx1, h_bx0} <= box; h_org <= bc_org; end
`ifdef TG_BIG
        if (eg_we) begin
            h_e0[eg_i] <= eg_e; h_edx[eg_i] <= {{(EW-16){eg_a[15]}}, eg_a}; h_edy[eg_i] <= {{(EW-16){eg_b[15]}}, eg_b};
        end
    end
`else
    end
    // Each edge has registers of its own, no arrays: of h_e0, h_edx and h_edy as arrays written at [eg_i] Gowin's synthesis (V1.9.12) made one RAM, then registers
    // of it, and loaded edx[1] from h_e0[1]: one edge of every triangle wrong, seen only in the simulation of the netlist (syn_ramstyle="registers" does not help)
    generate for (genvar i = 0; i < 3; i = i + 1) begin : hs
        reg signed [EW-1:0] e, dx, dy; reg [31:0] a, ax, ay;
        always @(posedge clk) begin
            if (!reset && rw_we) begin
                if (HTRI && rw_addr == 5'(3 + i)) e <= rw_wdata[EW-1:0];
                if (HTRI && rw_addr == 5'(6 + i)) dx <= rw_wdata[EW-1:0];
                if (HTRI && rw_addr == 5'(9 + i)) dy <= rw_wdata[EW-1:0];
                if (rw_addr == 5'(12 + i)) a <= rw_wdata;
                if (rw_addr == 5'(15 + i)) ax <= rw_wdata;
                if (rw_addr == 5'(18 + i)) ay <= rw_wdata;
            end
            if (eg_we && eg_i == 2'(i)) begin e <= eg_e; dx <= {{(EW-16){eg_a[15]}}, eg_a}; dy <= {{(EW-16){eg_b[15]}}, eg_b}; end
        end
        assign h_e0[i] = e; assign h_edx[i] = dx; assign h_edy[i] = dy; assign h_a0[i] = a; assign h_adx[i] = ax; assign h_ady[i] = ay;
    end endgenerate
`endif

    // ATTR = 0, BAND: band_ctl's edge unit writes them
    // (the last write wins over the case above; the host does not write while it renders)
    wire tex_we = reg_we && reg_addr == 5'd22;
    wire tc_busy;

    // SDRAM clients: 0 texture cache fills, 1 band control, 2 texture upload
    reg [2:0] a_req, a_we;
    reg [20:0] a_addr [2:0];
    reg [5:0] a_nb [2:0];
    reg [31:0] a_wdata [2:0];
    wire [2:0] a_ack, a_wr_next, a_rd_valid, a_done;
    sd_arb #(.N(3)) sarb (.clk(clk), .reset(reset), .c_req(a_req), .c_we(a_we), .c_addr(a_addr), .c_nb(a_nb),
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
        assign vm_q = 16'd0; assign vm_q2 = 16'd0;
        assign reg_ready = 1'b1;
        always @(*) begin
            a_req[0] = 1'b0; a_we[0] = 1'b0; a_addr[0] = 21'd0; a_nb[0] = 6'd1; a_wdata[0] = 32'd0;
            a_req[2] = 1'b0; a_we[2] = 1'b0; a_addr[2] = 21'd0; a_nb[2] = 6'd1; a_wdata[2] = 32'd0;
        end
    end else begin : tcache
        // ---- texture upload: TEXDATA writes two texels (one SDRAM word); 8 words make a
        //      burst to up_addr (the host sends the texture in the cache's tile order).
        //      Two 8-word chunks in LUT RAM, so the host rarely waits.
        reg [3:0] u_wp;                // next word to write
        reg [3:0] u_rp;                // next word to send
        reg [1:0] u_full;              // chunks ready to send
        assign reg_ready = !TEXUP || (u_full != 2'd2);
        // ---- the cache
        wire c_req, c_busy; wire [20:0] c_addr; wire [5:0] c_nb;
        (* keep *) wire [31:0] n_look, n_fill;
        reg u_busy;                    // a chunk is going out
        tex_cache #(.WB(WB), .T(T), .D(D), .TS(TCTS), .WAYS(TCWAYS), .NS(TEXQ)) cache (
            .clk(clk), .reset(reset), .tw(tex_lw), .th(tex_lh), .tbase(tex_base), .inval(tex_inval),
            .busy(c_busy), .q_valid(tq_valid), .q_w(tq_w), .q_rd(tq_rd), .q_a(tq_a), .q_pop(tq_pop),
            .r_valid(tr_valid), .r_ready(tr_ready), .r_w(tr_w), .r_rd(tr_rd), .r_d(tr_d),
            .m_req(c_req), .m_addr(c_addr), .m_nb(c_nb), .m_ack(a_ack[0]), .m_rd_valid(a_rd_valid[0]), .m_rdata(m_rdata),
            .m_done(a_done[0]), .vm_sel(!mode), .vm_we(vm_we), .vm_a(vm_a), .vm_d(vm_d), .vm_q(vm_q), .vm_we2(vm_we2), .vm_a2(vm_a2), .vm_d2(vm_d2), .vm_q2(vm_q2), .n_look(n_look), .n_fill(n_fill));
        wire [31:0] u_wd;
        always @(*) begin
            a_req[0] = c_req; a_we[0] = 1'b0; a_addr[0] = c_addr; a_nb[0] = c_nb; a_wdata[0] = 32'd0;
            a_req[2] = (u_full != 2'd0) && !u_busy; a_we[2] = 1'b1; a_addr[2] = up_addr; a_nb[2] = 6'd1; a_wdata[2] = u_wd;
        end
        wire u_chunk = tex_we && u_wp[2:0] == 3'd7;          // this write fills a chunk
        wire u_sent = a_done[2];
        always @(posedge clk) begin
            if (reset || !TEXUP) begin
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
        if (TEXUP) begin : up
            (* ram_style = "block", no_rw_check *) reg [31:0] ubuf [0:15];
            reg [31:0] wd;
            always @(posedge clk) begin
                if (tex_we) ubuf[u_wp] <= reg_wdata;
                if (a_wr_next[2]) wd <= ubuf[u_rp];
            end
            assign u_wd = wd;
        end else begin : noup
            assign u_wd = 32'd0;
        end
        assign tc_busy = c_busy || u_busy || (u_full != 2'd0);
    end endgenerate

    // ------------------------------------------------------------------
    // Scanner
    // ------------------------------------------------------------------
    reg scanning;
    reg [CB-1:0] qx, qy;
    reg signed [EW-1:0] ec [0:2];      // edge values at the current quad's first pixel
    reg signed [EW-1:0] er [0:2];      // ... at the first quad of the next row (loaded: of the first row)
    reg prime;                         // the cycle after a load: ec <= er, er steps on
    reg [31:0] ac [0:2];
    reg [31:0] ar [0:2];               // like er

    // lane values
    wire signed [EW-1:0] el [0:T-1][0:2];
    wire [31:0] al [0:T-1][0:2];
    wire [T-1:0] covq;
`ifndef TG_BIG
    localparam BOXEQ = !HTRI && !QSKIP;        // boxes from band_ctl: never empty, from an even place on: the walk meets its last quad
    wire last_x, last_y;
`endif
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
`ifdef TG_BIG
                               (px <= {1'b0, bx1}) && (py <= {1'b0, by1});
`else
                               (BOXEQ ? !(gl & 1) || !last_x || bx1[0] : px <= {1'b0, bx1}) && (BOXEQ ? !(gl >> 1) || !last_y || by1[0] : py <= {1'b0, by1});
`endif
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

`ifdef TG_BIG
    wire last_x = ({1'b0, qx} + 2 > {1'b0, bx1});
    wire last_x2 = ({1'b0, qx} + 4 > {1'b0, bx1});
    wire last_y = ({1'b0, qy} + 2 > {1'b0, by1});
`else
    assign last_x = BOXEQ ? qx[CB-1:1] == bx1[CB-1:1] : ({1'b0, qx} + 2 > {1'b0, bx1});
    wire last_x2 = ({1'b0, qx} + 4 > {1'b0, bx1});
    assign last_y = BOXEQ ? qy[CB-1:1] == by1[CB-1:1] : ({1'b0, qy} + 2 > {1'b0, by1});
`endif
    // early Z (EZ): a covered quad reads the Z buffer first; if no covered pixel can be nearer than
    // what is there, even at the triangle's least depth, it is dropped (the ROP's test stays: the
    // quads in the warps have not written yet, so what is read may only be too far)
    localparam EZ = BAND && !ATTR && PP && ZS;
    wire q_hid;                        // the quad is hidden (EZ: known a cycle after it came)
    wire q_known;
    wire quad_cov = scanning && !prime && (|covq);
    wire quad_valid = quad_cov && q_known && !q_hid;
    wire quad_take;                    // launcher takes the quad this cycle
    wire advance = scanning && !prime && (!(|covq) || (q_known && q_hid) || quad_take);
    // this quad empty and the next one too: step over both (or end the row)
    wire skip2 = (QSKIP != 0) && !(|covq) && !last_x && !(|covn);
    wire row_end = last_x || dead_c || (skip2 && (dead_n || last_x2));
    wire scan_last = advance && row_end && last_y;
    // (BAND: a cycle after the last quad, so that 200 registers' enables do not wait for the edges' signs: timing)
    wire tri_load = tri_pend && (!scanning || (!BAND && scan_last));
    wire tri_go;                       // BAND: band_ctl loaded a triangle
    wire [15:0] b_zmin;                // BAND, ATTR = 0: its least depth
    wire slot_ok;                      // BAND: no warp holds the constant slot the next record goes to
    wire rec_start;                    // BAND: ... starts to read the next one's constants
    // ---- constant memory (ATTR = 0)
    reg [SLB-1:0] pslot;                   // slot the next triangle's constants go to
`ifdef TG_BIG
    reg [3:0] ck;                      // its next word
`else
    localparam CKB = SREC ? 6 : 4;
    reg [CKB-1:0] ck;                      // its next word
`endif
    reg [SLB-1:0] pend_slot, s_slot, b_slot;
    // BAND: pslot is the slot of the record being read; it moves on when that record is here, and the number goes along with the
    // triangle: n_slot, t_slot (band_ctl's n_* and t_*), pend_slot, s_slot
    reg [SLB-1:0] n_slot, t_slot; reg take_d;       // (n_slot: the next record taken has it)
`ifdef TG_BIG
    wire bc_we, bc_n, rec_got, rec_take; wire [4:0] bc_k; wire [31:0] bc_d;
`else
    wire bc_we, bc_n, rec_got, rec_got2, rec_take, ty_we; wire [1:0] ty_d; wire [4:0] bc_k; wire [31:0] bc_d;
`endif
    wire cd_we = !ATTR && rw_we && rw_addr == 5'd12;
    wire draw_cmd = (!BAND && reg_we && reg_addr == 5'd1 && reg_wdata[0]) || (BAND && tri_go);
    wire bin_cmd = BAND && reg_we && reg_addr == 5'd1 && reg_wdata[0];
    always @(posedge clk) begin
        if (reset) begin
`ifdef TG_BIG
            pslot <= '0; ck <= 4'd0; n_slot <= '0; take_d <= 1'b0;
        end else begin
            if (cd_we) ck <= ck + 4'd1;
            if (BAND) begin
                if (rec_got) pslot <= pslot + 1'b1;
`else
            pslot <= '0; ck <= '0; n_slot <= '0; take_d <= 1'b0;
        end else begin
            if (cd_we) ck <= ck + 1'b1;
            if (BAND) begin
                if (rec_got) pslot <= pslot + SLB'(SREC && rec_got2 ? 2 : 1);
`endif
                take_d <= rec_take;
                if (take_d) begin t_slot <= n_slot; n_slot <= n_slot + 1'b1; end
                if (draw_cmd) pend_slot <= t_slot;
`ifdef TG_BIG
            end else if (draw_cmd) begin pend_slot <= pslot; pslot <= pslot + 1'b1; ck <= 4'd0; end
            if (bin_cmd || rec_start || (LIT && reg_we && reg_addr == 5'd0)) ck <= 4'd0;
`else
            end else if (draw_cmd) begin pend_slot <= pslot; pslot <= pslot + 1'b1; ck <= '0; end
            if (bin_cmd || rec_start || (LIT && reg_we && reg_addr == 5'd0)) ck <= '0;
`endif
        end
    end
    // BAND, LIT, CTRL bit 4 = 0: constants 16 .. 31 are the same for all triangles: slot 0's upper half, which register 12 writes
    // (a write to CTRL starts at 16 again), while nothing is drawn
    wire cf_we = BAND && LIT && cd_we;
    // full: a slot holds the triangle's numbers 0 .. 27, and the last four words of slots 0 .. 3 the 16 constants of all triangles
    function automatic [8:0] uw(input [3:0] j); uw = {2'b00, j[3:2], 3'b111, j[1:0]}; endfunction
`ifdef TG_BIG
    wire [8:0] c_ra = full ? (c_t16 ? {c_raddr[8:5], 1'b1, c_raddr[3:0]} : c_raddr[4] ? uw(c_raddr[3:0]) : c_raddr) :
                      (LIT && !ext && c_raddr[4]) ? {4'd0, c_raddr[4:0]} : c_raddr;
    wire cm_we = BAND ? bc_we || cf_we : cd_we;
    wire [SLB+SLW-1:0] cm_a = (cf_we && full) ? (SLB+SLW)'(uw(ck)) : cf_we ? (SLB+SLW)'({1'b1, ck}) : {pslot + SLB'(BAND && bc_n), SLW'(BAND ? bc_k : {1'b0, ck})};
    wire [31:0] cm_d = BAND && !cf_we ? bc_d : rw_wdata;
    generate if (!ATTR) begin : cmemg
`else
    // a pair's kind (band_ctl.sv, SREC): the numbers its record does not have come from the upper halves of slots 1 .. 3, which register 12 writes after the 16 of slot 0
    wire [1:0] c_ty;
    generate if (SREC) begin : srec
        (* ram_style = "distributed" *) reg [1:0] s_ty [0:(1 << (SLB - 1))-1];
        always @(posedge clk) if (ty_we) s_ty[pslot[SLB-1:1]] <= ty_d;
        assign c_ty = s_ty[c_raddr[5+SLB-1:6]];
    end else begin : nsrec assign c_ty = 2'd0; end endgenerate
    wire c_tb = SREC && !full && c_ty != 2'd0 && (c_raddr[3:0] >= 4'd9 || (&c_ty && c_raddr[3:0] >= 4'd3));
    wire [8:0] c_ra = full ? (c_t16 ? {c_raddr[8:5], 1'b1, c_raddr[3:0]} : c_raddr[4] ? uw(c_raddr[3:0]) : c_raddr) :
                      (LIT && !ext && (c_raddr[4] || c_tb)) ? {2'd0, c_raddr[4] ? 2'd0 : c_ty, c_raddr[4] || c_tb, c_raddr[3:0]} : c_raddr;
    wire cm_we = BAND ? bc_we || cf_we : cd_we;
    wire [SLB+SLW-1:0] cm_a = (cf_we && full) ? (SLB+SLW)'(uw(ck[3:0])) : cf_we ? (SLB+SLW)'({SREC ? 2'(ck >> 4) : 2'd0, 1'b1, ck[3:0]}) : {pslot + SLB'(BAND && bc_n), SLW'(BAND ? bc_k : {1'b0, ck[3:0]})};
    wire [31:0] cm_d = BAND && !cf_we ? bc_d : rw_wdata;
    generate if (!ATTR && FPIN && CM2X) begin : cmem2
        wire [31:0] q, q2;
        cmem_2r m (.clk(clk), .clk2(clk2), .we(cm_we), .wa(9'(cm_a)), .wd(cm_d), .full(full), .ra(9'(c_ra[SLB+SLW-1:0])), .q(q), .q2(q2));
        always @(*) begin c_q = q; c2_q = q2; end
    end else if (!ATTR) begin : cmemg
`endif
        (* ram_style = "block", no_rw_check *) reg [31:0] cmem [0:(1 << (SLB + SLW))-1];     // (never the slot being written)
        always @(posedge clk) begin
            if (cm_we) cmem[cm_a] <= cm_d;
            c_q <= cmem[c_ra[SLB+SLW-1:0]];
        end
        if (FPIN) begin : c2                   // a second copy, one word on, for a second read port
            (* ram_style = "block", no_rw_check *) reg [31:0] cmem2 [0:(1 << (SLB + SLW))-1];
`ifdef TG_BIG
            wire [SLB+SLW-1:0] ck2 = (cf_we && full) ? (SLB+SLW)'(uw(ck + 4'd1)) : cm_a + 1'b1;
`else
            wire [SLB+SLW-1:0] ck2 = (cf_we && full) ? (SLB+SLW)'(uw(ck[3:0] + 4'd1)) : cm_a + 1'b1;
`endif
            wire cm_we2 = cm_we && !(full && !cf_we && cm_a[4:0] == 5'd27);       // (its next word is a constant's)
            always @(posedge clk) begin
                if (cm_we2) cmem2[ck2] <= cm_d;
                c2_q <= cmem2[c_ra[SLB+SLW-1:0]];
            end
        end else begin : noc2
            always @(posedge clk) c2_q <= 32'd0;
        end
    end else begin : nocmem
        always @(posedge clk) begin c_q <= 32'd0; c2_q <= 32'd0; end
    end endgenerate
    wire [15:0] cur_id;
    wire [CB-1:0] band_y0;

    always @(posedge clk) begin
        if (reset) begin
            scanning <= 1'b0; prime <= 1'b0;
            tri_pend <= 1'b0;
        end else begin
            if ((!BAND && reg_we && reg_addr == 5'd1 && reg_wdata[0]) || (BAND && tri_go)) tri_pend <= 1'b1;
            if (tri_load) begin
                tri_pend <= 1'b0;
                scanning <= 1'b1;
                s_slot <= pend_slot; s_org <= h_org;
                bx0 <= h_bx0; bx1 <= h_bx1;
                by1 <= h_by1;              // band_ctl has already clipped it to the band
                qx <= h_bx0; qy <= h_by0;
                for (int i = 0; i < 3; i = i + 1) begin
                    edx[i] <= h_edx[i]; edy[i] <= h_edy[i];
                    adx[i] <= h_adx[i]; ady[i] <= h_ady[i];
                    er[i] <= h_e0[i]; ar[i] <= h_a0[i];
                end
                prime <= 1'b1;
            end else if (prime) begin
                prime <= 1'b0;
                for (int i = 0; i < 3; i = i + 1) begin
                    er[i] <= er[i] + (edy[i] <<< 1); ec[i] <= er[i];
                    ar[i] <= ar[i] + (ady[i] << 1); ac[i] <= ar[i];
                end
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
                        ec[i] <= er[i];
                        ar[i] <= ar[i] + (ady[i] << 1);
                        ac[i] <= ar[i];
                    end
                end else begin
                    scanning <= 1'b0;
                end
            end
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
    for (gwp = 0; gwp < WARPS; gwp = gwp + 1) begin : wpc
        assign warp_pc[gwp] = warm[gwp] ? entry : 10'd0;
    end
    reg pl_busy;
    reg [2:0] pl_k;                    // preload step
    reg [WB-1:0] pl_w;
    reg [CB-1:0] b_x, b_y;             // buffered quad
    reg [T-1:0] b_mask;
    reg [D-1:0] b_z [T-1:0];
    reg [D-1:0] b_u [T-1:0];
    reg [D-1:0] b_v [T-1:0];
`ifdef TG_BIG
    reg [XB-1:0] wt_x [WARPS-1:0];     // per warp: quad origin and coverage, for the ROP
    reg [YB-1:0] wt_y [WARPS-1:0];
    reg [T-1:0] wt_mask [WARPS-1:0];
    // FPIN and a preload count of 2: a shader that takes x and y from F0, F1 and does not read R3
    wire [2:0] pl_last = !ATTR ? ((PAIR || (FPIN && npre == 3'd2)) ? 3'd1 : 3'd2) :
`else
    reg [XL-1:0] wt_x [WARPS-1:0];     // per warp: quad origin and coverage, for the ROP
    reg [YB-1:0] wt_y [WARPS-1:0];
    reg [T-1:0] wt_mask [WARPS-1:0];
    localparam PFS = PF1 != 0 && FPIN && !ATTR && !PAIR;       // steps 0 .. 3: F0 is written in step 1, F1 in step 3 (R1 .. R3 in 0 .. 2, the last again in 3)
    // FPIN and a preload count of 2: a shader that takes x and y from F0, F1 and does not read R3
    wire [2:0] pl_last = PFS ? 3'd3 : !ATTR ? ((PAIR || (FPIN && npre == 3'd2)) ? 3'd1 : 3'd2) :
`endif
                         PAIR ? ((npre <= 3'd1) ? 3'd0 : (npre <= 3'd3) ? 3'd1 : 3'd2) : npre - 3'd1;
    wire pl_end = pl_busy && (pl_k == pl_last) && preload_ok;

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
    // QF: covered quads wait in a queue for a warp, so the scanner goes on while all are busy and the warps have work while it
    // looks for the next one
    localparam QE = 32 + 4 + SLB + 2 * CB;
    // the quad's first pixel centre from the vertex
    wire [15:0] q_fx = 16'({qx, 4'b1000}) - s_org[15:0], q_fy = 16'({qy, 4'b1000}) - s_org[31:16];
    reg [15:0] b_fy;
    wire qf_any; wire [QE-1:0] qh;
    wire [SLB-1:0] qh_slot = qh[QE-33 -: SLB];
    wire accept = qf_any && free_any && (!pl_busy || pl_end);
    localparam QFE = QF != 0 && !ATTR;
`ifdef TG_BIG
    generate if (QFE) begin : qfg
`else
    generate if (QFE && QF == 1) begin : qf1
        reg [QE-1:0] q; reg v;
        assign qf_any = v; assign qh = q; assign quad_take = quad_valid && (!v || accept);
        always @(posedge clk) begin
            if (reset) v <= 1'b0; else v <= quad_take || (v && !accept);
            if (quad_take) q <= {q_fy, q_fx, s_slot, covq, qy, qx};
        end
    end else if (QFE) begin : qfg
`endif
        reg [QE-1:0] qf [0:QF-1];
        reg [$clog2(QF):0] qw, qr;
        wire full = qw == (qr ^ {1'b1, {$clog2(QF){1'b0}}});
        assign qf_any = qw != qr;
        assign qh = qf[qr[$clog2(QF)-1:0]];
        assign quad_take = quad_valid && !full;
        always @(posedge clk) begin
            if (reset) begin qw <= '0; qr <= '0; end
            else begin
                if (quad_take) qw <= qw + 1'b1;
                if (accept) qr <= qr + 1'b1;
            end
            if (quad_take) qf[qw[$clog2(QF)-1:0]] <= {q_fy, q_fx, s_slot, covq, qy, qx};
        end
    end else begin : noqf
        assign qf_any = quad_valid; assign qh = {q_fy, q_fx, s_slot, covq, qy, qx}; assign quad_take = accept;
    end endgenerate
    // A warp may read its triangle's constants until it is done, while triangles without a quad to
    // draw (empty in the band, hidden) go by and take slots: the next record is not asked for while
    // a warp still holds the slot it goes to. (pslot moves on a cycle after tri_go, and the request
    // may come before that: both slots are looked at. New quads are of older slots than these.)
    generate if (!ATTR && BAND) begin : slotg
        reg [SLB-1:0] wt_slot [WARPS-1:0];
        // (the record asked for next goes to pslot + those on their way, and pslot may still have to move on: RQ + 1 slots)
        reg held, wr_held;
        reg slot_ok_r;
        function automatic near(input [SLB-1:0] s);
            near = SLB'(s - pslot) <= SLB'(PAIRS ? 2 * RQ : RQ);
        endfunction
        always @(*) begin
            held = 1'b0; wr_held = 1'b0;
            for (int w = 0; w < WARPS; w = w + 1)
                if (running[w] || (pl_busy && pl_w == w)) begin
                    if (near(wt_slot[w])) held = 1'b1;
                    if (wt_slot[w] == pslot) wr_held = 1'b1;
                end
            // (a triangle being drawn or waiting to be: records whose x box is empty go past it)
            if (scanning && near(s_slot)) held = 1'b1;
            if (tri_pend && near(pend_slot)) held = 1'b1;
            if (qf_any && near(qh_slot)) held = 1'b1;     // (the oldest quad waiting)
            if (scanning && s_slot == pslot || tri_pend && pend_slot == pslot) wr_held = 1'b1;
        end
        always @(posedge clk) begin
            if (accept) wt_slot[free_w] <= qh_slot;
            slot_ok_r <= !held;
        end
        assign slot_ok = slot_ok_r;
`ifdef TINYGPU_STATS
        // (a warp that is done reads no more)
        reg [31:0] n_over;
        always @(posedge clk)
            if (reset) n_over <= 32'd0;
            else if (cm_we && cm_a == {pslot, {SLW{1'b0}}} && wr_held) begin
                n_over <= n_over + 32'd1;
                $display("ERROR raster: constants of slot %0d written while a warp holds it (%0d)", pslot, n_over);
            end
`endif
    end else begin : noslotg
        assign slot_ok = 1'b1;
    end endgenerate

`ifndef TG_BIG
`ifdef TINYGPU_STATS
    always @(posedge clk) if (!reset && accept && (qh[0] || qh[CB])) $display("ERROR raster: a quad's corner is odd");
`endif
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
`ifdef TG_BIG
    assign preload_f_we = FPIN && pl_busy && (pl_k < 3'd2);
    assign preload_fa = {4'd0, pl_k[0]};
    // (converted a cycle ahead, into registers: x while its quad is taken, y while x is written)
    wire pf_y = pl_busy && (pl_k == 3'd0);
    wire [15:0] pf_b = pf_y ? b_fy : qh[QE-17 -: 16];
    reg [31:0] pf0, pf1;
    always @(posedge clk) if (accept || (pf_y && preload_ok)) begin pf0 <= s2f(pf_b); pf1 <= s2f(pf_b + 16'd16); end
    for (genvar gp = 0; gp < T; gp = gp + 1) begin : pfl
        assign preload_fd[gp] = (pl_k[0] ? (gp >> 1) & 1 : gp & 1) ? pf1 : pf0;
    end

`else
    assign preload_f_we = FPIN && pl_busy && (PFS ? pl_k[0] : pl_k < 3'd2);
    wire pl_y = PFS ? pl_k[1] : pl_k[0];
    assign preload_fa = {4'd0, pl_y};
    // (converted a cycle ahead, into registers: x while its quad is taken, y while x is written)
    wire pf_y = pl_busy && (pl_k == 3'd0);
    reg [31:0] pf0, pf1;
    generate if (PFS) begin : pfs           // x as the quad is taken, x + 1 pixel in step 0, y in step 1, y + 1 in step 2
        reg [15:0] b_fx; always @(posedge clk) if (accept) b_fx <= qh[QE-17 -: 16];
        wire [15:0] v = !pl_busy || pl_end ? qh[QE-17 -: 16] : (pl_k == 3'd0) ? b_fx : b_fy;
        wire one = pl_busy && !pl_k[0];     // (steps 0 and 2)
        wire [31:0] f = s2f({v[15:4] + 12'(one), v[3:0]});
        always @(posedge clk) begin
            if (accept || (pl_busy && pl_k == 3'd1 && preload_ok)) pf0 <= f;
            if (one) pf1 <= f;
        end
    end else begin : pfd
        wire [15:0] pf_b = pf_y ? b_fy : qh[QE-17 -: 16];
        always @(posedge clk) if (accept || (pf_y && preload_ok)) begin pf0 <= s2f(pf_b); pf1 <= s2f(pf_b + 16'd16); end
    end endgenerate
    for (genvar gp = 0; gp < T; gp = gp + 1) begin : pfl
        assign preload_fd[gp] = (pl_y ? (gp >> 1) & 1 : gp & 1) ? pf1 : pf0;
    end

    reg [2:0] pl_i;                    // the integer register of this step
`endif
    always @(*) begin
        preload_we = {WARPS{1'b0}};
        if (pl_busy) preload_we[pl_w] = 1'b1;
        preload_wide = PAIR && (ATTR ? (pl_k != 3'd0) : (pl_k == 3'd1));
`ifdef TG_BIG
        preload_ra = (!ATTR && PAIR) ? ((pl_k == 3'd0) ? 5'd1 : 5'd2) :
                     PAIR ? ((pl_k == 3'd0) ? 5'd1 : (pl_k == 3'd1) ? 5'd2 : 5'd4) : {2'b00, pl_k} + 5'd1;
`else
        pl_i = (pl_k[1] && PFS) ? ((npre == 3'd2) ? 3'd1 : 3'd2) : pl_k;
        preload_ra = (!ATTR && PAIR) ? ((pl_k == 3'd0) ? 5'd1 : 5'd2) :
                     PAIR ? ((pl_k == 3'd0) ? 5'd1 : (pl_k == 3'd1) ? 5'd2 : 5'd4) : {2'b00, pl_i} + 5'd1;
`endif
        for (int l = 0; l < T; l = l + 1) begin
            preload_d_hi[l] = (pl_k == 3'd1) ? b_v[l] : b_y + (l >> 1);
            if (!ATTR) begin
                // R1 constant base (slot << SLW), R2 x, R3 y ({R3, R2} as a pair)
`ifdef TG_BIG
                preload_d_hi[l] = b_y + (l >> 1);
                case (pl_k)
                    3'd0: preload_d[l] = D'({b_slot, {SLW{1'b0}}});
                    3'd1: preload_d[l] = b_x + (l & 1);
                    default: preload_d[l] = b_y + (l >> 1);
`else
                preload_d_hi[l] = b_y | (l >> 1);           // (a quad's corner is even)
                case (pl_i)
                    3'd0: preload_d[l] = D'({b_slot, {SLW{1'b0}}});
                    3'd1: preload_d[l] = b_x | (l & 1);
                    default: preload_d[l] = b_y | (l >> 1);
`endif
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
            b_x <= qh[CB-1:0]; b_y <= qh[2*CB-1:CB]; b_mask <= qh[2*CB +: 4]; b_slot <= qh_slot; b_fy <= qh[QE-1 -: 16];
            for (int l = 0; l < T; l = l + 1) begin
                b_z[l] <= al[l][0][31:16];
                b_u[l] <= al[l][1][23:8];
                b_v[l] <= al[l][2][23:8];
            end
        end
        if (reset || !mode) begin
            running <= {WARPS{1'b0}};
            warm <= {WARPS{1'b0}};
            warp_reset <= {WARPS{1'b1}};
            warp_start <= {WARPS{1'b0}};
            pl_busy <= 1'b0;
            pl_k <= 3'd0;
        end else begin
            if (pl_busy && preload_ok) pl_k <= pl_k + 3'd1;
            // a warp that has run is reset for one cycle only, so that it fetches its next run's first instructions while it waits
            // (not before its first run: the program may not be there yet)
            for (int w = 0; w < WARPS; w = w + 1)
                if (warp_reset[w] && warm[w] && !running[w]) warp_reset[w] <= 1'b0;
            if (pl_end) begin
                pl_busy <= 1'b0;
                running[pl_w] <= 1'b1;
                warp_reset[pl_w] <= 1'b0;
                warp_start[pl_w] <= 1'b1;
`ifdef TG_BIG
                wt_x[pl_w] <= b_x[XB-1:0];
`else
                wt_x[pl_w] <= b_x[XL-1:0];
`endif
                wt_y[pl_w] <= H12 ? b_y[YB-1:0] - band_y0[YB-1:0] : b_y[YB-1:0];       // (12 lines: from the band's first one)
                wt_mask[pl_w] <= b_mask;
            end
            if (accept) begin
                pl_busy <= 1'b1;
                pl_k <= 3'd0;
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
    localparam BA = BAND ? ((PP ? 1 : 0) + (BHB - 1) + 8) : AB - 2;   // bank address bits
    localparam BN = BAND ? (1 << BA) : N / 4;                         // entries per bank
    // a quad's word in its band: row r (of two lines), x / 2
`ifdef TG_BIG
    localparam RB = H12 ? 3 : BAND ? BHB - 1 : 1;
    localparam CLB = H12 ? 10 : RB + 8;
    function automatic [CLB-1:0] cell_a(input [RB-1:0] r, input [7:0] x);
        if (H12) cell_a = CLB'({5'(r * 3'd5) + {2'b00, x[7:5]}, x[4:0]});      // 160 r + x
`else
    localparam RB = TILE ? 5 : H12 ? 3 : BAND ? BHB - 1 : 1;
    localparam CLB = HX ? 10 : RB + 8;
    function automatic [CLB-1:0] cell_a(input [RB-1:0] r, input [7:0] x);
        if (H12) cell_a = CLB'({5'(r * 3'd5) + {2'b00, x[7:5]}, x[4:0]});      // 160 r + x
        else if (TILE) cell_a = CLB'({r, x[4:0]});
`endif
        else cell_a = CLB'({r, x});
    endfunction
    reg [2:0] q_row;                                                  // H12: qy's row in the band
    always @(posedge clk)
        if (tri_load) q_row <= 3'((h_by0[3:0] - band_y0[3:0]) >> 1);
        else if (advance && row_end) q_row <= q_row + 3'd1;

    reg clearing;
    reg [BA-1:0] c_addr;
    // ZS: Z has one band buffer (no set bit): ZBA address bits, cleared by its own walk (zc_*)
    localparam ZSE = BAND && PP && ZS;
`ifndef TG_BIG
    localparam ZW = ZSE ? 18 : 16;     // (a block RAM is 18 bits wide: the two more hold the generation)
`endif
    localparam ZBA = ZSE ? BA - 1 : BA;
    localparam ZBN = 1 << ZBA;
    wire zclr_go;
    reg zclearing;
`ifndef TG_BIG
    // ZS: a word of the Z buffer is {generation, Z}. A word of another generation counts as cleared (16'hFFFF), so a
    // Z clear is one step of z_gen; only when the generation comes round to 0 (every 4th clear) is the buffer written.
    reg [1:0] z_gen;
`endif
    reg [ZBA-1:0] zc_addr, zc_b;          // (H12: words 0 .. 479 and, through the other port, 480 .. 959)
    wire clr_go, clr_set;              // BAND: clear one band buffer (band_ctl)
    wire band_set;
    assign emit_ok = BAND ? 1'b1 : (!clearing && !clear_go);

    // R stage: the EMIT's quad (origin and coverage taken while the EMIT was in EXEC, before
    // the launcher can hand its warp a new quad)
`ifdef TG_BIG
    reg [XB-1:0] ox;
`else
    reg [XL-1:0] ox;
`endif
    reg [YB-1:0] oy;
    reg [T-1:0] omask;
    always @(posedge clk)
        if (emit_pre) begin ox <= wt_x[emit_pre_w]; oy <= wt_y[emit_pre_w]; omask <= wt_mask[emit_pre_w]; end
    wire [BA-1:0] r_addr;
    if (BAND) begin : rab
`ifdef TG_BIG
        if (PP) assign r_addr = {band_set, cell_a(oy[YB-1:1], ox[8:1])};
        else assign r_addr = cell_a(oy[YB-1:1], ox[8:1]);
`else
        if (PP) assign r_addr = {band_set, cell_a(oy[YB-1:1], 8'(ox[XL-1:1]))};
        else assign r_addr = cell_a(oy[YB-1:1], 8'(ox[XL-1:1]));
`endif
    end else begin : ran
        assign r_addr = {oy[YB-1:1], ox[XB-1:1]};
    end

    reg [T-1:0] w_mask;
    wire [15:0] z_rd [0:3];
`ifndef TG_BIG
    wire [3:0] z_stale;                // the word is of an earlier generation: cleared
`endif
    // the Z banks' read port: the ROP's quad, else (EZ) the scanner's
    wire [ZBA-1:0] zr_addr;
    wire [T-1:0] q_far;
    if (EZ) begin : ezg
        reg [15:0] h_zmin, s_zmin;     // of the triangle waiting, being scanned
        reg zq_v;                      // the banks' outputs belong to the scanner's quad
        always @(posedge clk) begin
            if (tri_go) h_zmin <= b_zmin;
            if (tri_load) s_zmin <= h_zmin;
            // (a read in a cycle that writes may meet the same word: not used)
            // While the quad's answer is here the next quad to the right is read already: covered quads side by side take a cycle
            // each. (Not taken after all, the queue being full: read again. Read at the end of a row: not used.)
            zq_v <= (zq_v ? advance && !row_end : quad_cov && !advance) && !emit_valid && !(|w_mask);
        end
        wire [7:0] zx = zq_v ? qx[8:1] + 8'd1 : qx[8:1];
        assign zr_addr = emit_valid ? r_addr[ZBA-1:0] : cell_a(H12 ? RB'(q_row) : RB'(qy >> 1), zx);
        for (genvar b = 0; b < T; b = b + 1) begin : ezb
`ifdef TG_BIG
            assign q_far[b] = s_zmin >= z_rd[b];
`else
            assign q_far[b] = !z_stale[b] && s_zmin >= z_rd[b];     // (a cleared word: nothing is behind it)
`endif
        end
        assign q_known = zq_v;
        assign q_hid = &(~covq | q_far);
    end else begin : noez
        assign zr_addr = r_addr[ZBA-1:0]; assign q_far = '0;
        assign q_known = 1'b1; assign q_hid = 1'b0;
    end

    // W stage
    reg [BA-1:0] w_addr;
    reg [15:0] w_z [0:3];
    reg [15:0] w_color [0:3];
    reg [3:0] lw_valid;                        // last cycle's writes, for a read of the same quad
    reg [BA-1:0] lw_addr;
    reg [15:0] lw_z [0:3];
    wire [3:0] w_pass;
    // the clear writes in cycles the ROP does not (BAND: it runs beside the drawing)
    wire clr_step = clearing && (!BAND || w_mask == 4'd0);
    wire zc_step = ZSE && zclearing && w_mask == 4'd0;

    // read port of the colour banks: scan-out (all banks at the same bank address, pick one a
    // cycle later) or, with BAND, the write-out of a band line (two banks make a word)
    wire fl_set; wire [YB-1:0] fl_line; wire [7:0] fl_k;
    wire [BA-1:0] f_addr;
    if (BAND) begin : fab
        if (PP) assign f_addr = {fl_set, cell_a(fl_line[YB-1:1], fl_k)};
        else assign f_addr = cell_a(fl_line[YB-1:1], fl_k);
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
            // no_rw_check: a Z read that meets the write of the same quad takes lw_z instead (z_old);
            // the colour read port reads the band buffer that is not drawn or cleared
`ifdef TG_BIG
            (* no_rw_check *) reg [15:0] zbuf [0:ZBN-1];
            (* no_rw_check *) reg [15:0] cbuf [0:BN-1];
            reg [15:0] zr, fr;
            assign z_rd[gb] = zr;
            assign f_rd[gb] = fr;
            wire [15:0] z_old = (lw_valid[gb] && lw_addr == w_addr) ? lw_z[gb] : z_rd[gb];
`else
            (* no_rw_check *) reg [ZW-1:0] zbuf [0:ZBN-1];
            (* no_rw_check *) reg [15:0] cbuf [0:BN-1];
            reg [ZW-1:0] zr; reg [15:0] fr;
            assign z_rd[gb] = zr[15:0];
            if (ZSE) begin : zg
                assign z_stale[gb] = zr[ZW-1:16] != z_gen;
            end else begin : zp
                assign z_stale[gb] = 1'b0;
            end
            assign f_rd[gb] = fr;
            wire [15:0] z_old = (lw_valid[gb] && lw_addr == w_addr) ? lw_z[gb] : z_rd[gb] | {16{z_stale[gb]}};
`endif
            assign w_pass[gb] = w_mask[gb] && (w_z[gb] < z_old);
            wire we = clr_step || w_pass[gb];
            wire [BA-1:0] wa = clr_step ? c_addr : w_addr;
            // ZS: Z is written by the ROP or the Z clear (between bands: the ROP is idle)
            wire zwe = ZSE ? (zc_step || w_pass[gb]) : we;
            wire [ZBA-1:0] zwa = ZSE ? (zc_step ? zc_addr : w_addr[ZBA-1:0]) : wa[ZBA-1:0];
            wire zclr = ZSE ? zc_step : clr_step;
            always @(posedge clk) begin
`ifdef TG_BIG
                if (zwe) zbuf[zwa] <= zclr ? 16'hFFFF : w_z[gb];
`else
                if (zwe) zbuf[zwa] <= ZW'({z_gen, zclr ? 16'hFFFF : w_z[gb]});
`endif
                if (we) cbuf[wa] <= clr_step ? clear_color : w_color[gb];
            end
            // the Z clear writes the lower half of the lines here and the upper half through the read port
`ifdef TG_BIG
            wire [ZBA-1:0] zra = (ZSE && zc_step) ? (H12 ? zc_b : {1'b1, zc_addr[ZBA-2:0]}) : zr_addr;
            always @(posedge clk) begin
                if (ZSE && zc_step) zbuf[zra] <= 16'hFFFF;
`else
            wire [ZBA-1:0] zra = (ZSE && zc_step) ? (HX ? zc_b : {1'b1, zc_addr[ZBA-2:0]}) : zr_addr;
            always @(posedge clk) begin
                if (ZSE && zc_step) zbuf[zra] <= ZW'({z_gen, 16'hFFFF});
`endif
                zr <= zbuf[zra];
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
`ifdef TG_BIG
    wire c_last = H12 ? (c_addr[CLB-1:0] == CLB'(959)) : BAND ? (c_addr[BA-(PP ? 2 : 1):8] == {(BHB - 1){1'b1}} && c_addr[7:0] == CW - 1) : (c_addr == BN - 1);
`else
    wire c_last = HX ? (c_addr[CLB-1:0] == CLB'(CELLS - 1)) : BAND ? (c_addr[BA-(PP ? 2 : 1):8] == {(BHB - 1){1'b1}} && c_addr[7:0] == CW - 1) : (c_addr == BN - 1);
`endif
    always @(posedge clk) begin
        if (reset) begin
            w_mask <= 4'd0;
            lw_valid <= 4'd0;
            clearing <= 1'b0;
            zclearing <= 1'b0;
`ifndef TG_BIG
            z_gen <= 2'd3;                 // (the first clear writes the buffer)
`endif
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
            // ZS: the Z walk, like the colour clear's (visible columns of each line pair)
`ifdef TG_BIG
            if (zclr_go) begin zclearing <= 1'b1; zc_addr <= '0; zc_b <= ZBA'(480); end
            else if (zc_step) begin
                zc_b <= zc_b + 1'b1;
                if (H12) begin zc_addr <= zc_addr + 1'b1; if (zc_addr == ZBA'(479)) zclearing <= 1'b0; end
`else
            if (zclr_go) begin z_gen <= z_gen + 2'd1; zclearing <= z_gen == 2'd3; zc_addr <= '0; zc_b <= ZBA'(CELLS / 2); end
            else if (zc_step) begin
                zc_b <= zc_b + 1'b1;
                if (HX) begin zc_addr <= zc_addr + 1'b1; if (zc_addr == ZBA'(CELLS / 2 - 1)) zclearing <= 1'b0; end
`endif
                else begin
                if (zc_addr[7:0] == CW - 1) zc_addr <= {zc_addr[ZBA-1:8] + 1'b1, 8'd0};
                else zc_addr <= zc_addr + 1'b1;
                if (zc_addr[ZBA-1:8] == {(ZBA - 8){1'b1}} >> 1 && zc_addr[7:0] == CW - 1) zclearing <= 1'b0;
                end
            end
            if (!BAND && clear_go) begin
                clearing <= 1'b1;
                c_addr <= 0;
            end else if (BAND && clr_go) begin
                clearing <= 1'b1;
                c_addr <= PP ? {clr_set, {(BA - 1){1'b0}}} : 0;
            end else if (clr_step) begin
`ifdef TG_BIG
                if (BAND && !H12 && c_addr[7:0] == CW - 1) c_addr <= {c_addr[BA-1:8] + 1'b1, 8'd0};
`else
                if (BAND && !HX && c_addr[7:0] == CW - 1) c_addr <= {c_addr[BA-1:8] + 1'b1, 8'd0};
`endif
                else c_addr <= c_addr + 1'b1;
                if (c_last) clearing <= 1'b0;
            end
        end
    end

    // ------------------------------------------------------------------
    // BAND: binning, band order, write-out
    // ------------------------------------------------------------------
    wire pipe_idle = !(QFE && qf_any) && !tri_pend && !scanning && !pl_busy && !(|running) && !emit_pre && !emit_valid && !(|w_mask);
    wire render_busy;
`ifdef TINYGPU_QSTATS
    // Simulation only (run_frame.py STATS=1): how full the quads are. qs_h: covered pixels of the quads the scanner drops (early Z),
    // qs_a: of those a warp takes, qs_w: written ones, by covered pixels (5 x) and pixels that pass the Z test
    reg [31:0] qs_h [0:4], qs_a [0:4], qs_w [0:24]; reg [31:0] qs_cyc, qs_run, qs_all; reg qs_rb;
    function automatic [2:0] qs_n(input [3:0] m); qs_n = {2'd0, m[0]} + {2'd0, m[1]} + {2'd0, m[2]} + {2'd0, m[3]}; endfunction
    wire [3:0] qs_am = qh[2*CB +: 4];
    always @(posedge clk) begin
        qs_rb <= render_busy && !reset;
        if (reset || (render_busy && !qs_rb)) begin
            for (int i = 0; i < 5; i = i + 1) begin qs_h[i] <= 0; qs_a[i] <= 0; end
            for (int i = 0; i < 25; i = i + 1) qs_w[i] <= 0;
            qs_cyc <= 1; qs_run <= 0; qs_all <= 0;
        end else if (render_busy) begin
            qs_cyc <= qs_cyc + 1;
            if (|running) qs_run <= qs_run + 1;
            if (&running) qs_all <= qs_all + 1;
            if (quad_cov && q_known && q_hid) qs_h[qs_n(covq)] <= qs_h[qs_n(covq)] + 1;
            if (accept) qs_a[qs_n(qs_am)] <= qs_a[qs_n(qs_am)] + 1;
            if (|w_mask) qs_w[5'd5 * qs_n(w_mask) + qs_n(w_pass)] <= qs_w[5'd5 * qs_n(w_mask) + qs_n(w_pass)] + 1;
        end
        if (qs_rb && !render_busy) begin
            $display("QUAD cycles %0d %0d %0d", qs_cyc, qs_run, qs_all);
            $display("QUAD hidden %0d %0d %0d %0d", qs_h[1], qs_h[2], qs_h[3], qs_h[4]);
            $display("QUAD warp %0d %0d %0d %0d", qs_a[1], qs_a[2], qs_a[3], qs_a[4]);
            $display("QUAD z1 %0d %0d", qs_w[5], qs_w[6]);
            $display("QUAD z2 %0d %0d %0d", qs_w[10], qs_w[11], qs_w[12]);
            $display("QUAD z3 %0d %0d %0d %0d", qs_w[15], qs_w[16], qs_w[17], qs_w[18]);
            $display("QUAD z4 %0d %0d %0d %0d %0d", qs_w[20], qs_w[21], qs_w[22], qs_w[23], qs_w[24]);
        end
    end
`endif
    generate if (BAND) begin : bandc
        // Record-order copy of the shadow registers, written by the host alongside they
        // write h_*: band_ctl serialises rec_mem[rk] instead of a 24:1 mux over h_*.
        // Words 0, 15, 22, 23 are never read (band_ctl supplies id / zero).
        (* ram_style = "block", no_rw_check *) reg [31:0] rec_mem [0:31];
        wire [4:0] rec_addr;
        wire rec_re;                               // rec_word <= word rec_addr
        reg [31:0] rec_word;
        always @(posedge clk) if (rec_re) rec_word <= SUBMIT ? rec_mem[rec_addr] : 32'd0;
        always @(posedge clk) if (reg_we) begin
            case (reg_addr)
                5'd2: if (ATTR) rec_mem[8] <= {{(16-CB){1'b0}}, reg_wdata[16+CB-1:16], {(16-CB){1'b0}}, reg_wdata[CB-1:0]};
                5'd25: rec_mem[ATTR ? 5'd1 : 5'd15] <= {{(16-CB){1'b0}}, reg_wdata[16+CB-1:16], {(16-CB){1'b0}}, reg_wdata[CB-1:0]};
                // ATTR = 0: {ya, xa} and {B, A} (vertex-form edges, band_ctl.sv), kept whole, at 9..14
                5'd3, 5'd4, 5'd5: rec_mem[(ATTR ? 5'd2 : 5'd9) + (reg_addr - 5'd3)] <= ATTR ? {{(32-EW){reg_wdata[EW-1]}}, reg_wdata[EW-1:0]} : reg_wdata;
                5'd6, 5'd7, 5'd8: rec_mem[(ATTR ? 5'd9 : 5'd12) + (reg_addr - 5'd6)] <= ATTR ? {{(32-EW){reg_wdata[EW-1]}}, reg_wdata[EW-1:0]} : reg_wdata;
                5'd9, 5'd10, 5'd11: if (ATTR) rec_mem[5'd12 + (reg_addr - 5'd9)] <= {{(32-EW){reg_wdata[EW-1]}}, reg_wdata[EW-1:0]};
                // ATTR = 0: CDATA words go to record words 0..8
                5'd12, 5'd13, 5'd14: if (!ATTR) begin if (reg_addr == 5'd12) rec_mem[{1'b0, ck}] <= reg_wdata; end
                                     else rec_mem[5'd5 + (reg_addr - 5'd12)] <= reg_wdata;
                5'd15, 5'd16, 5'd17: if (ATTR) rec_mem[5'd16 + (reg_addr - 5'd15)] <= reg_wdata;
                5'd18, 5'd19, 5'd20: if (ATTR) rec_mem[5'd19 + (reg_addr - 5'd18)] <= reg_wdata;
                default: ;
            endcase
        end
        wire cmd = reg_we && reg_addr == 5'd1;
        (* keep *) wire [31:0] n_tri_bands, n_carry;
        wire b_req, b_we; wire [20:0] b_addr; wire [5:0] b_nb; wire [31:0] b_wdata;
`ifdef TG_BIG
        band_ctl #(.CB(CB), .BHB(BHB), .H12(H12), .RQ(RQ), .PAIRS(PAIRS), .LIT(LIT), .FB_W(FB_W), .FB_H(FB_H), .PP(PP), .ZS(ZS), .EW(EW), .ATTR(ATTR), .SUBMIT(SUBMIT), .HALF(HALF)) ctl (
            .clk(clk), .reset(reset), .ext(ext), .full(full), .fb_base(fb_base), .r_base(r_base), .b_base(b_base), .a_base(a_base),
`else
        band_ctl #(.HQB(HQB), .SKIP(SKIP), .SREC(SREC), .CB(CB), .BHB(BHB), .H12(H12), .TILE(TILE), .RQ(RQ), .PAIRS(PAIRS), .LIT(LIT), .FB_W(FB_W), .FB_H(FB_H), .PP(PP), .ZS(ZS), .EW(EW), .ATTR(ATTR), .SUBMIT(SUBMIT), .HALF(HALF)) ctl (
            .clk(clk), .reset(reset), .ext(ext), .full(full), .fb_base(fb_base), .r_base(r_base), .b_base(b_base), .a_base(a_base), .size(size),
`endif
            .cmd_bin(cmd && reg_wdata[0]), .cmd_frame(cmd && reg_wdata[2]), .cmd_render(cmd && reg_wdata[3]), .cmd_last(reg_wdata[20:16]),
            .cmd_count(cmd && reg_wdata[4]), .count(reg_wdata[31:16]),
            .bin_busy(bin_busy), .render_busy(render_busy),
            .rec_word(rec_word), .rec_addr(rec_addr), .rec_re(rec_re),
            .h_by0(h_by0), .hw_we(hw_we), .hw_addr(hw_addr), .hw_data(hw_data),
`ifdef TG_BIG
            .cur_id(cur_id), .zmin(b_zmin), .rec_start(rec_start), .bc_we(bc_we), .bc_k(bc_k), .bc_n(bc_n), .bc_d(bc_d), .rec_got(rec_got), .rec_take(rec_take), .box_we(box_we), .box(box), .org(bc_org), .eg_we(eg_we), .eg_i(eg_i), .eg_a(eg_a), .eg_b(eg_b), .eg_e(eg_e), .slot_ok(slot_ok), .tri_go(tri_go), .tri_pend(tri_pend), .back_busy(2'b00), .band_fin(), .pipe_idle(pipe_idle),
`else
            .cur_id(cur_id), .zmin(b_zmin), .rec_start(rec_start), .bc_we(bc_we), .bc_k(bc_k), .bc_n(bc_n), .bc_d(bc_d), .rec_got(rec_got), .rec_got2(rec_got2), .ty_we(ty_we), .ty_d(ty_d), .rec_take(rec_take), .box_we(box_we), .box(box), .org(bc_org), .eg_we(eg_we), .eg_i(eg_i), .eg_a(eg_a), .eg_b(eg_b), .eg_e(eg_e), .slot_ok(slot_ok), .tri_go(tri_go), .tri_pend(tri_pend), .back_busy(2'b00), .band_fin(), .pipe_idle(pipe_idle),
`endif
            .band_y0(band_y0), .band_set(band_set),
            .fl_set(fl_set), .fl_line(fl_line), .fl_k(fl_k), .fl_rdata(fl_rdata),
            .clr_go(clr_go), .clr_set(clr_set), .clr_busy(clearing), .zclr_go(zclr_go), .zclr_busy(zclearing),
            .m_req(b_req), .m_we(b_we), .m_addr(b_addr), .m_nb(b_nb), .m_ack(a_ack[1]),
            .m_wr_next(a_wr_next[1]), .m_wdata(b_wdata), .m_rd_valid(a_rd_valid[1]), .m_rdata(m_rdata),
            .m_done(a_done[1]), .n_tri_bands(n_tri_bands), .n_carry(n_carry));
        always @(*) begin a_req[1] = b_req; a_we[1] = b_we; a_addr[1] = b_addr; a_nb[1] = b_nb; a_wdata[1] = b_wdata; end
    end else begin : noband
        assign bin_busy = 1'b0; assign render_busy = 1'b0;
        assign hw_we = 1'b0; assign hw_addr = 5'd0; assign hw_data = 32'd0;
`ifdef TG_BIG
        assign bc_we = 1'b0; assign bc_k = 5'd0; assign bc_n = 1'b0; assign bc_d = 32'd0; assign rec_got = 1'b0; assign rec_take = 1'b0;
`else
        assign bc_we = 1'b0; assign bc_k = 5'd0; assign bc_n = 1'b0; assign bc_d = 32'd0; assign rec_got = 1'b0, rec_got2 = 1'b0, ty_we = 1'b0, ty_d = 2'd0; assign rec_take = 1'b0;
`endif
        assign box_we = 1'b0; assign box = '0; assign bc_org = 32'd0; assign eg_we = 1'b0; assign eg_i = 2'd0; assign eg_a = 16'd0; assign eg_b = 16'd0; assign eg_e = '0;
        assign cur_id = 16'd0; assign tri_go = 1'b0; assign rec_start = 1'b0; assign b_zmin = 16'd0; assign band_y0 = '0; assign band_set = 1'b0;
        assign fl_set = 1'b0; assign fl_line = '0; assign fl_k = 8'd0;
        assign clr_go = 1'b0; assign clr_set = 1'b0; assign zclr_go = 1'b0;
        always @(*) begin a_req[1] = 1'b0; a_we[1] = 1'b0; a_addr[1] = 21'd0; a_nb[1] = 6'd1; a_wdata[1] = 32'd0; end
    end endgenerate

    assign busy = (QFE && qf_any) || tc_busy || scan_busy || scanning || pl_busy || (|running) || emit_valid || (|w_mask) || clearing || clear_go || render_busy;
endmodule
