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
// > ROP: an EMIT from a warp hands over the quad's 4 colours and depths. One pixel per
//   cycle: read Z, compare (new < old), write Z and colour. Uncovered lanes are skipped.
// > Memories (BSRAM): colour and Z buffers FB_W x FB_H x 16 bit, texture 2^TEX_AB x 16 bit.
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
module raster #(
    parameter WARPS = 4,
    parameter T = 4,
    parameter D = 16,
    parameter FB_W = 128,          // power of two
    parameter FB_H = 96,
    parameter TEX_AB = 12,
    parameter EW = 26,             // edge function bits (signed)
    parameter TEX_INIT = ""        // optional $readmemh file for the texture (FPGA builds)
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
    input wire [WARPS-1:0] warp_done,
    output reg [WARPS-1:0] preload_we,
    output reg [4:0] preload_ra,
    output reg [D-1:0] preload_d [T-1:0],

    // texture port of the core
    input wire [TEX_AB-1:0] tex_raddr,
    output reg [D-1:0] tex_rdata,

    // EMIT holding register of the core
    input wire emit_valid,
    input wire [((WARPS > 1) ? $clog2(WARPS) : 1)-1:0] emit_w,
    input wire [D-1:0] emit_color [T-1:0],
    input wire [D-1:0] emit_z [T-1:0],
    output wire emit_release,

    // colour buffer read-back
    input wire [$clog2(FB_W*FB_H)-1:0] fb_raddr,
    output reg [15:0] fb_rdata
);
    localparam WB = (WARPS > 1) ? $clog2(WARPS) : 1;
    localparam XB = $clog2(FB_W);
    localparam YB = $clog2(FB_H);
    localparam N = FB_W * FB_H;
    localparam AB = $clog2(N);

    // ------------------------------------------------------------------
    // Host registers
    // ------------------------------------------------------------------
    reg mode;
    reg [2:0] pl_last;                 // index of the last preloaded register (0..4)
    reg [7:0] bx0, bx1, by0, by1;
    reg signed [EW-1:0] e0 [0:2];
    reg signed [EW-1:0] edx [0:2];
    reg signed [EW-1:0] edy [0:2];
    reg [31:0] a0 [0:2];
    reg [31:0] adx [0:2];
    reg [31:0] ady [0:2];
    reg [TEX_AB-1:0] tex_waddr;
    reg [15:0] clear_color;
    assign raster_mode = mode;

    reg draw_go, clear_go;
    always @(posedge clk) begin
        draw_go <= 1'b0;
        clear_go <= 1'b0;
        if (reset) begin
            mode <= 1'b0;
            pl_last <= 3'd4;
            tex_waddr <= 0;
            clear_color <= 16'h0000;
        end else if (reg_we) begin
            case (reg_addr)
                5'd0: begin
                    mode <= reg_wdata[0];
                    pl_last <= (reg_wdata[3:1] == 3'd0 || reg_wdata[3:1] > 3'd5) ? 3'd4 : reg_wdata[3:1] - 3'd1;
                end
                5'd1: begin draw_go <= reg_wdata[0]; clear_go <= reg_wdata[1]; end
                5'd2: begin bx0 <= reg_wdata[7:0]; bx1 <= reg_wdata[15:8]; by0 <= reg_wdata[23:16]; by1 <= reg_wdata[31:24]; end
                5'd3, 5'd4, 5'd5: e0[reg_addr - 5'd3] <= reg_wdata[EW-1:0];
                5'd6, 5'd7, 5'd8: edx[reg_addr - 5'd6] <= reg_wdata[EW-1:0];
                5'd9, 5'd10, 5'd11: edy[reg_addr - 5'd9] <= reg_wdata[EW-1:0];
                5'd12, 5'd13, 5'd14: a0[reg_addr - 5'd12] <= reg_wdata;
                5'd15, 5'd16, 5'd17: adx[reg_addr - 5'd15] <= reg_wdata;
                5'd18, 5'd19, 5'd20: ady[reg_addr - 5'd18] <= reg_wdata;
                5'd21: tex_waddr <= reg_wdata[TEX_AB-1:0];
                5'd22: tex_waddr <= tex_waddr + 1'b1;
                5'd23: clear_color <= reg_wdata[15:0];
                default: ;
            endcase
        end
    end

    // texture memory (BSRAM): host writes, core reads
    reg [15:0] tex_mem [0:(1 << TEX_AB) - 1];
    initial if (TEX_INIT != "") $readmemh(TEX_INIT, tex_mem);
    always @(posedge clk) begin
        if (reg_we && reg_addr == 5'd22) tex_mem[tex_waddr] <= reg_wdata[15:0];
        tex_rdata <= tex_mem[tex_raddr];
    end

    // ------------------------------------------------------------------
    // Scanner
    // ------------------------------------------------------------------
    reg scanning;
    reg [7:0] qx, qy;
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
            wire [7:0] px = qx + (gl & 1);
            wire [7:0] py = qy + (gl >> 1);
            assign covq[gl] = !el[gl][0][EW-1] && !el[gl][1][EW-1] && !el[gl][2][EW-1] &&
                               (px <= bx1) && (py <= by1);
        end
    endgenerate

    wire quad_valid = scanning && (|covq);
    wire quad_take;                    // launcher takes the quad this cycle
    wire advance = scanning && (!(|covq) || quad_take);
    wire last_x = (qx + 8'd2 > bx1);
    wire last_y = (qy + 8'd2 > by1);

    always @(posedge clk) begin
        if (reset) begin
            scanning <= 1'b0;
        end else if (draw_go) begin
            scanning <= 1'b1;
            qx <= bx0; qy <= by0;
            for (int i = 0; i < 3; i = i + 1) begin
                ec[i] <= e0[i]; er[i] <= e0[i];
                ac[i] <= a0[i]; ar[i] <= a0[i];
            end
        end else if (advance) begin
            if (!last_x) begin
                qx <= qx + 8'd2;
                for (int i = 0; i < 3; i = i + 1) begin
                    ec[i] <= ec[i] + (edx[i] <<< 1);
                    ac[i] <= ac[i] + (adx[i] << 1);
                end
            end else if (!last_y) begin
                qx <= bx0;
                qy <= qy + 8'd2;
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
    assign scan_busy = scanning || draw_go;

    // ------------------------------------------------------------------
    // Launcher: preload a free warp with the quad, then start it
    // ------------------------------------------------------------------
    reg [WARPS-1:0] running;
    reg pl_busy;
    reg [2:0] pl_k;                    // register being written (0..pl_last -> R1..)
    reg [WB-1:0] pl_w;
    reg [XB-1:0] wt_x [WARPS-1:0];     // per warp: quad origin and coverage, for the ROP
    reg [YB-1:0] wt_y [WARPS-1:0];
    reg [T-1:0] wt_mask [WARPS-1:0];

    reg free_any;
    reg [WB-1:0] free_w;
    always @(*) begin
        free_any = 1'b0;
        free_w = 0;
        for (int w = WARPS - 1; w >= 0; w = w - 1)
            if (!running[w] && !(pl_busy && pl_w == w)) begin free_any = 1'b1; free_w = w[WB-1:0]; end
    end
    assign quad_take = pl_busy && (pl_k == pl_last);

    always @(*) begin
        preload_we = {WARPS{1'b0}};
        if (pl_busy) preload_we[pl_w] = 1'b1;
        preload_ra = {2'b00, pl_k} + 5'd1;
        for (int l = 0; l < T; l = l + 1) begin
            case (pl_k)
                3'd0: preload_d[l] = al[l][0][31:16];
                3'd1: preload_d[l] = al[l][1][23:8];
                3'd2: preload_d[l] = al[l][2][23:8];
                3'd3: preload_d[l] = qx + (l & 1);
                default: preload_d[l] = qy + (l >> 1);
            endcase
        end
    end

    always @(posedge clk) begin
        if (reset || !mode) begin
            running <= {WARPS{1'b0}};
            warp_reset <= {WARPS{1'b1}};
            warp_start <= {WARPS{1'b0}};
            pl_busy <= 1'b0;
            pl_k <= 3'd0;
        end else begin
            if (!pl_busy) begin
                if (quad_valid && free_any) begin
                    pl_busy <= 1'b1;
                    pl_k <= 3'd0;
                    pl_w <= free_w;
                end
            end else begin
                pl_k <= pl_k + 3'd1;
                if (pl_k == pl_last) begin
                    pl_busy <= 1'b0;
                    running[pl_w] <= 1'b1;
                    warp_reset[pl_w] <= 1'b0;
                    warp_start[pl_w] <= 1'b1;
                    wt_x[pl_w] <= qx[XB-1:0];
                    wt_y[pl_w] <= qy[YB-1:0];
                    wt_mask[pl_w] <= covq;
                end
            end
            for (int w = 0; w < WARPS; w = w + 1)
                if (running[w] && warp_start[w] && warp_done[w]) begin
                    running[w] <= 1'b0;
                    warp_reset[w] <= 1'b1;
                    warp_start[w] <= 1'b0;
                end
        end
    end

    // ------------------------------------------------------------------
    // ROP and the colour / Z buffers
    // ------------------------------------------------------------------
    reg [15:0] zbuf [0:N-1];
    reg [15:0] cbuf [0:N-1];

    reg clearing;
    reg [AB-1:0] c_addr;
    reg [1:0] rl;                      // lane being read
    wire [XB-1:0] ox = wt_x[emit_w];
    wire [YB-1:0] oy = wt_y[emit_w];
    wire [T-1:0] omask = wt_mask[emit_w];
    wire [AB-1:0] r_addr = {oy + rl[1], {XB{1'b0}}} + (ox + rl[0]);
    assign emit_release = emit_valid && !clearing && (rl == 2'd3);

    // W stage
    reg w_valid;
    reg [AB-1:0] w_addr;
    reg [15:0] w_z, w_color;
    reg [15:0] z_rd;
    reg lw_valid;                      // last cycle's write, for a read of the same pixel
    reg [AB-1:0] lw_addr;
    reg [15:0] lw_z;
    wire [15:0] z_old = (lw_valid && lw_addr == w_addr) ? lw_z : z_rd;
    wire w_pass = w_valid && (w_z < z_old);


    wire zwe = clearing || w_pass;
    wire [AB-1:0] zwa = clearing ? c_addr : w_addr;
    wire [15:0] zwd = clearing ? 16'hFFFF : w_z;
    wire [15:0] cwd = clearing ? clear_color : w_color;

    always @(posedge clk) begin
        z_rd <= zbuf[r_addr];
        if (zwe) begin
            zbuf[zwa] <= zwd;
            cbuf[zwa] <= cwd;
        end
        fb_rdata <= cbuf[fb_raddr];
    end

    always @(posedge clk) begin
        if (reset) begin
            rl <= 2'd0;
            w_valid <= 1'b0;
            lw_valid <= 1'b0;
            clearing <= 1'b0;
        end else begin
            lw_valid <= w_pass;
            lw_addr <= w_addr;
            lw_z <= w_z;
            w_valid <= 1'b0;
            if (clear_go) begin
                clearing <= 1'b1;
                c_addr <= 0;
            end else if (clearing) begin
                c_addr <= c_addr + 1'b1;
                if (c_addr == N - 1) clearing <= 1'b0;
            end else if (emit_valid) begin
                rl <= rl + 2'd1;
                w_valid <= omask[rl];
                w_addr <= r_addr;
                w_z <= emit_z[rl];
                w_color <= emit_color[rl];
            end
        end
    end

    assign busy = scan_busy || pl_busy || (|running) || emit_valid || w_valid || clearing || clear_go;
endmodule
