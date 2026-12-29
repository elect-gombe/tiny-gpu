`default_nettype none
// A PIPELINED RISC-V that runs from the SDRAM: RV32I and the multiplications (rv32i_zmmul; no division, CSRs or traps), four stages.
// > One block RAM of 2 KB is the cache for code and data together: 64 lines of 32 bytes, direct mapped, write-back. Its one read port takes a fetch or a load / store
//   a cycle, so a load or a store costs two cycles, everything else one, a taken branch or a jump two. What is stored can be run without a fence.i,
//   but not by the two instructions right behind the store.
// > Shifts go through the multiplier (a times a power of two). A load's, a product's or a shift's number is there an instruction later: who needs it at once waits a cycle.
// > Addresses: bit 31: outside (io_*, words, waits for io_ready; io_q may be a cycle late). Else the SDRAM's 8 MB (bits 22:0). A store to an address with bit 30 as well writes nothing: it sends the
//   line back to the SDRAM if it was written to, and drops it: before the GPU reads what the CPU wrote, and before the CPU reads what the GPU wrote.
// > It starts at START. The cache comes up with INIT ($readmemh, 512 words) in its lines BOOT and after, as if it had been written at START: so the loader gets into the SDRAM by itself when its place is wanted.
// Stages: F (the cache's address: pc, or the address of the load in X), D (the word, registers, what is not yet written), X (sum, comparison, jump), M (load, product, write-back).
module rv_pipe #(
    parameter INIT = "",
    parameter [1151:0] BOOTW = 1152'd0,          // Gowin: the last 32 words of INIT, 36 bits each, the first lowest (rtl_src.py)
    parameter [22:0] START = 23'h7FFF80,        // the last 128 bytes: lines 60 .. 63
    parameter BOOT = 60
) (
    input wire clk,
    input wire reset,
    output wire io_we, output wire io_re, output wire [9:0] io_a, output wire [31:0] io_d,
    input wire [31:0] io_q, input wire io_ready,
    // sd_arb client, bursts of 8 words
    output reg m_req, output reg m_we, output wire [20:0] m_addr, input wire m_ack, input wire m_wr_next, output wire [31:0] m_wdata,
    input wire m_rd_valid, input wire [31:0] m_rdata, input wire m_done
);
    localparam S_RUN = 2'd0, S_WB = 2'd1, S_FILL = 2'd2, S_AGAIN = 2'd3;
    reg [1:0] st;
    reg [2:0] k; reg fl_only;
    // ---------------- X
    reg x_v; reg [31:0] a, b, sd; reg [22:0] x_t; reg [4:0] x_rd; reg [2:0] f3;
    reg x_br, x_jal, x_jalr, x_ld, x_st, x_mul, x_sh, x_sub, x_alt, x_sum;
    // ---------------- M
    reg m_v, m_ld, m_st, m_mul, m_hi; reg [2:0] m_f3; reg [4:0] m_rd; reg [31:0] m_r, m_sd; reg signed [71:0] p;
    // ---------------- the cache: the access whose word is there now
    reg [31:0] aq; reg r_i;                              // its address; it is a fetch
    reg [22:2] r_pc; reg r_n;                            // of the instruction in D; r_n: the next to fetch is the one behind it, else r_pc itself
    reg [31:0] h; reg h_v;                               // an instruction that waits in D
    wire [31:0] q;
    // tags {valid, bits 22:11}, twice: read a cycle early with the block RAM, one copy at a taken branch's target, one at the address it would be otherwise
    (* ram_style = "distributed" *) reg [12:0] tag_a [0:63];
    (* ram_style = "distributed" *) reg [12:0] tag_b [0:63];
    (* ram_style = "distributed" *) reg [0:0] dt [0:63];                                      // written to
    initial for (int i = 0; i < 64; i = i + 1) begin tag_a[i] = i >= BOOT ? {1'b1, START[22:11]} : 13'd0; tag_b[i] = i >= BOOT ? {1'b1, START[22:11]} : 13'd0; dt[i] = i >= BOOT; end
    reg [12:0] te; wire te_d = te[12] && dt[aq[10:5]][0];
    wire hit = te[12] && te[11:0] == aq[22:11];
    reg m_2;                                             // a load from outside takes two cycles at least: what is there may come a cycle behind its address
    wire m_mem = m_v && (m_ld || m_st), m_io = aq[31], m_fl = m_st && aq[30];
    wire m_ok = !m_mem || (st == S_RUN && (m_io ? io_ready && (m_st || m_2) : m_fl ? !hit : hit));
    assign io_we = m_mem && m_st && m_io && st == S_RUN, io_re = m_mem && m_ld && m_io && st == S_RUN, io_a = aq[9:0], io_d = m_sd;
    // ---------------- D
    wire [31:0] in = h_v ? h : q;
    wire f_miss = r_i && !hit;
    wire d_v = h_v || (r_i && hit);
    wire [4:0] op = in[6:2];
    wire LUI = op == 5'b01101, AUIPC = op == 5'b00101, JAL = op == 5'b11011, JALR = op == 5'b11001, BR = op == 5'b11000, LD = op == 5'b00000, ST = op == 5'b01000, ALUI = op == 5'b00100, ALUR = op == 5'b01100;
    wire [31:0] imm = {in[31], (LUI || AUIPC) ? in[30:20] : {11{in[31]}},
        (LUI || AUIPC || JAL) ? in[19:12] : {8{in[31]}},
        (LUI || AUIPC) ? 1'b0 : JAL ? in[20] : BR ? in[7] : in[31],
        (LUI || AUIPC) ? 6'd0 : in[30:25],
        (LUI || AUIPC) ? 4'd0 : (BR || ST) ? in[11:8] : in[24:21],
        (LUI || AUIPC || JAL || BR) ? 1'b0 : ST ? in[7] : in[20]};
    wire [4:0] r1 = in[19:15], r2 = in[24:20];
    wire u1 = !(LUI || AUIPC || JAL), u2 = BR || ST || ALUR;
    (* ram_style = "distributed" *) reg [31:0] rf1 [0:31];
    (* ram_style = "distributed" *) reg [31:0] rf2 [0:31];
    initial for (int i = 0; i < 32; i = i + 1) begin rf1[i] = 32'd0; rf2[i] = 32'd0; end
    wire x_late = x_ld || x_mul || x_sh;
    wire x1 = x_v && x_rd != 5'd0 && x_rd == r1, x2 = x_v && x_rd != 5'd0 && x_rd == r2;      // (x_rd is 0 where nothing is written)
    wire m1 = m_v && m_rd != 5'd0 && m_rd == r1, m2 = m_v && m_rd != 5'd0 && m_rd == r2;
    wire [31:0] x_r, m_w;
    wire [31:0] v1 = x1 ? x_r : m1 ? m_w : rf1[r1], v2 = x2 ? x_r : m2 ? m_w : rf2[r2];
    // (a number that is still on its way in M: the load waits for the SDRAM)
    wire d_haz = (x_late && (x1 && u1 || x2 && u2)) || (!m_ok && (m1 && u1 || m2 && u2));
    // ---------------- X
    wire [32:0] sum = {1'b0, a} + {1'b0, b ^ {32{x_sub}}} + {32'd0, x_sub};
    wire ltu = !sum[32], lt = (a[31] != b[31]) ? a[31] : sum[31];
    wire take = (f3[2] ? (f3[1] ? ltu : lt) : a == b) ^ f3[0];
    assign x_r = x_jalr ? {9'd0, x_t} : x_sum ? sum[31:0] : f3[2] ? (f3[1] ? (f3[0] ? a & b : a | b) : a ^ b) : {31'd0, f3[0] ? ltu : lt};
    wire x_mem = x_ld || x_st;
    wire x_go = !x_v || (m_ok && (!x_mem || (st == S_RUN && !((x_ld || x_st && !f3[1]) && m_v && m_st))));      // (a load, or an sb / sh, beside a store's write could get either word)
    wire tk = x_v && (x_jal || x_br && take), jump = x_go && (tk || x_v && x_jalr);
    // ---------------- F
    wire d_go = d_v && !d_haz && x_go;
    wire s_d = x_v && x_mem && x_go, s_f = st == S_RUN && !(x_v && x_mem) && m_ok && (jump || (!f_miss && !(d_v && !d_go)));
    wire s_x = x_v && (x_mem || x_jalr);                 // the address comes from X's sum
    wire [22:2] ea = s_x ? sum[22:2] : r_pc + 21'(r_n), fa = tk ? x_t[22:2] : ea;
    wire start_m = st == S_RUN && m_mem && !m_io && (m_fl ? hit : !hit);
    wire start_f = st == S_RUN && f_miss && !jump && !(x_v && x_mem);
    // ---------------- the block RAM: 512 words, a write of a word, a read
    // > No byte enables: on the GW2AR a write with byte 2 or 3 disabled changed bits of those bytes all the same (issue 19, syn/gw2a/bram_be). sb and sh read their word as a load does (q, the cycle
    //   before the write) and write all of it, the new bytes put in.
    wire [8:0] rb = st == S_WB ? {aq[10:5], k} : st == S_AGAIN ? aq[10:2] : ea[10:2], ra = (st == S_RUN && tk) ? x_t[10:2] : rb;
    wire w_st = m_mem && m_st && !m_io && !m_fl && m_ok, w_fi = st == S_FILL && m_rd_valid;
    wire [3:0] be = m_f3[1] ? 4'hF : m_f3[0] ? (aq[1] ? 4'hC : 4'h3) : 4'd1 << aq[1:0];
    wire [31:0] mg = {be[3] ? m_sd[31:24] : q[31:24], be[2] ? m_sd[23:16] : q[23:16], be[1] ? m_sd[15:8] : q[15:8], be[0] ? m_sd[7:0] : q[7:0]};
    rv_ram #(.INIT(INIT), .BOOTW(BOOTW)) m (.clk(clk), .we(w_fi || w_st), .wa({aq[10:5], w_fi ? k : aq[4:2]}), .wd(w_fi ? m_rdata : mg), .ra(ra), .q(q));
    assign m_addr = {(m_we ? te[11:0] : aq[22:11]), aq[10:5], 3'd0};
    assign m_wdata = q;
    // ---------------- M
    wire [31:0] lq = m_io ? io_q : q;
    wire [15:0] lh = aq[1] ? lq[31:16] : lq[15:0]; wire [7:0] lb = aq[0] ? lh[15:8] : lh[7:0];
    wire sx = !m_f3[2] && (m_f3[0] ? lh[15] : lb[7]);
    wire [31:0] ld = m_f3[1] ? lq : {{16{sx}}, m_f3[0] ? lh[15:8] : {8{sx}}, lb[7:0]};
    assign m_w = m_ld ? ld : m_mul ? (m_hi ? p[63:32] : p[31:0]) : m_r;
    wire rf_we = m_v && m_ok && m_rd != 5'd0;
    always @(posedge clk) if (rf_we) begin rf1[m_rd] <= m_w; rf2[m_rd] <= m_w; end
    // a product; a shift: a * 2^n, its lower half (left), a * 2^(32 - n), its upper half (right)
    wire [5:0] n = f3[2] ? 6'd32 - {1'b0, b[4:0]} : {1'b0, b[4:0]};
    wire signed [35:0] pa = {{4{a[31] && (x_sh ? x_alt : f3[1:0] != 2'd3)}}, a};
    wire signed [35:0] pb = x_sh ? 36'd1 << n : {{4{b[31] && !f3[1]}}, b};
    always @(posedge clk) p <= pa * pb;
    // ----------------
    always @(posedge clk) begin
        if (st == S_FILL && m_done || st == S_WB && m_done || start_m && m_fl) begin tag_a[aq[10:5]] <= {st == S_FILL, aq[22:11]}; tag_b[aq[10:5]] <= {st == S_FILL, aq[22:11]}; end
        if (st == S_FILL && m_done || w_st) dt[aq[10:5]] <= st == S_RUN;
        if (s_f || s_d || st == S_AGAIN) te <= (st == S_RUN && tk) ? tag_b[x_t[10:5]] : tag_a[rb[8:3]];
        if (st == S_FILL ? m_rd_valid : m_wr_next) k <= k + 3'd1;
        if (st == S_RUN) k <= 3'd0;
        if (m_ack) m_req <= 1'b0;
        case (st)
            S_RUN: if (start_m || start_f) begin
                fl_only <= start_m && m_fl;
                if (te_d) begin st <= S_WB; m_req <= 1'b1; m_we <= 1'b1; end
                else if (start_m && m_fl) st <= S_AGAIN;
                else begin st <= S_FILL; m_req <= 1'b1; m_we <= 1'b0; end
            end
            S_WB: if (m_done) begin if (fl_only) st <= S_AGAIN; else begin st <= S_FILL; m_req <= 1'b1; m_we <= 1'b0; k <= 3'd0; end end
            S_FILL: if (m_done) st <= S_AGAIN;
            S_AGAIN: st <= S_RUN;
        endcase
        // F, D
        r_i <= s_f;
        if (s_f || jump) begin r_pc <= fa; r_n <= s_f; end
        else if (f_miss) r_n <= 1'b0;
        if (s_f) aq <= {9'd0, fa, 2'd0}; else if (s_d) aq <= sum[31:0];
        h_v <= d_v && !d_go && !jump; if (!h_v) h <= q;
        // X
        if (x_go) begin
            x_v <= d_go && !jump;
            a <= LUI ? 32'd0 : (AUIPC || JAL) ? {9'd0, r_pc, 2'd0} : v1; b <= (BR || ALUR) ? v2 : JAL ? 32'd4 : imm; sd <= v2;
            x_t <= {r_pc, 2'd0} + (JALR ? 23'd4 : imm[22:0]);
            x_rd <= (BR || ST) ? 5'd0 : in[11:7]; f3 <= in[14:12];
            x_br <= BR; x_jal <= JAL; x_jalr <= JALR; x_ld <= LD; x_st <= ST; x_alt <= in[30];
            x_mul <= ALUR && in[25]; x_sh <= (ALUI || ALUR && !in[25]) && in[13:12] == 2'b01;
            x_sub <= BR || (ALUI || ALUR) && in[14:13] == 2'b01 || ALUR && in[30] && in[14:12] == 3'd0;
            x_sum <= !(ALUI || ALUR) || in[14:12] == 3'd0;
        end
        // M
        m_2 <= m_mem && !m_ok;
        if (x_v && x_go) begin
            m_v <= 1'b1; m_ld <= x_ld; m_st <= x_st; m_mul <= x_mul || x_sh; m_hi <= x_sh ? f3[2] : f3[1:0] != 2'd0; m_f3 <= f3; m_rd <= x_rd; m_r <= x_r;
            m_sd <= f3[1] ? sd : f3[0] ? {2{sd[15:0]}} : {4{sd[7:0]}};
        end else if (m_ok) m_v <= 1'b0;
        if (reset) begin st <= S_RUN; m_req <= 1'b0; m_we <= 1'b0; r_i <= 1'b0; h_v <= 1'b0; x_v <= 1'b0; m_v <= 1'b0; r_pc <= START[22:2]; r_n <= 1'b0; end
    end
endmodule
// 512 words: one block RAM (without a read of the word being written)
module rv_ram #(parameter INIT = "", parameter [1151:0] BOOTW = 1152'd0) (input wire clk, input wire we, input wire [8:0] wa, input wire [31:0] wd, input wire [8:0] ra, output wire [31:0] q);
`ifdef TG_GOWIN
    wire [35:0] o; assign q = {o[34:27], o[25:18], o[16:9], o[7:0]};
    SDPX9B #(.READ_MODE(1'b0), .BIT_WIDTH_0(36), .BIT_WIDTH_1(36), .BLK_SEL_0(3'b000), .BLK_SEL_1(3'b000), .RESET_MODE("SYNC"),
        .INIT_RAM_3C(BOOTW[287:0]), .INIT_RAM_3D(BOOTW[575:288]), .INIT_RAM_3E(BOOTW[863:576]), .INIT_RAM_3F(BOOTW[1151:864])) r (
        .DO(o), .DI({1'b0, wd[31:24], 1'b0, wd[23:16], 1'b0, wd[15:8], 1'b0, wd[7:0]}), .BLKSELA(3'b000), .BLKSELB(3'b000), .ADA({wa, 1'b0, 4'hF}), .ADB({ra, 5'b00000}),
        .CLKA(clk), .CLKB(clk), .CEA(we), .CEB(1'b1), .OCE(1'b1), .RESETA(1'b0), .RESETB(1'b0));
`else
    reg [31:0] m [0:511], qr; assign q = qr;
    initial if (INIT != "") $readmemh(INIT, m);
    always @(posedge clk) begin
        if (we) m[wa] <= wd;
        qr <= m[ra];
    end
`endif
endmodule
