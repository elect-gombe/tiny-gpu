`default_nettype none
// A PIPELINED RISC-V that runs from the SDRAM: RV32I and the multiplications (rv32i_zmmul; no division, CSRs or traps), four stages.
// > One block RAM of 2 KB is the cache for code and data together: 64 lines of 32 bytes, direct mapped, write-back. Its one read port takes a fetch or a load / store
//   a cycle, so a load or a store costs two cycles, everything else one, a taken branch or a jump two. What is stored can be run without a fence.i,
//   but not by the two instructions right behind the store.
// > Shifts go through the multiplier (a times a power of two). A load's, a product's or a shift's number is there an instruction later: who needs it at once waits a cycle.
// > Addresses: bit 31: outside (io_*, words, waits for io_ready; io_q may be a cycle late). Else the SDRAM's 8 MB (bits 22:0). A store to an address with bit 30 as well writes nothing: it sends the
//   line back to the SDRAM if it was written to, and drops it: before the GPU reads what the CPU wrote, and before the CPU reads what the GPU wrote.
// > It starts at START. The cache comes up with INIT ($readmemh, 512 words) in its lines BOOT and after, as if it had been written at START: so the loader gets into the SDRAM by itself when its place is wanted.
// > FPU = 1: single floats (RV32F with registers of their own, without FDIV, FSQRT, FMIN, FMAX, FCLASS and the CSRs). FADD, FSUB, FMUL, FMADD .., FCVT go down a pipeline of their own behind X (F1 .. F4),
//   one a cycle, and share the integer multiplier; an instruction that reads (or, from M, writes) a register that is still on its way there waits in D. All are a * b + c: FADD is a * 1 + b.
//   Rounded to nearest, even; FMADD's product is cut to 32 bits before the sum (FMUL and FADD are right to the last bit). Below the smallest normal number: 0. An exponent of 255 counts as a
//   number (no NaN); too large: infinity. FCVT.W cuts, whatever the rounding mode says, and does not saturate. Moves, comparisons, FLW, FSW go the integers' way.
// Stages: F (the cache's address: pc, or the address of the load in X), D (the word, registers, what is not yet written), X (sum, comparison, jump), M (load, product, write-back).
module rv_pipe #(
    parameter INIT = "",
    parameter FPU = 1,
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
    reg x_fw, x_fa, x_fc, x_a, x_lg, x_cp, x_sg, x_np, x_nc, x_fm, x_fi, x_if; reg [4:0] x_fd;      // writes an f register; goes down F1 .. F4; a float comparison; the result is a, logic, a bit; ..
    // ---------------- F1 .. F4
    reg f1_v, f1_w, f1_sp, f1_sc, f1_z, f1_fi, f1_if, f1_mu; reg [4:0] f1_d; reg [9:0] f1_e; reg [30:0] f1_c;
    reg f2_v, f2_w, f2_s, f2_sub, f2_fi, f2_z; reg [4:0] f2_d; reg [9:0] f2_e, f2_n; reg [31:0] f2_x, f2_y;
    reg f3_v, f3_w, f3_s, f3_sub, f3_fi; reg [4:0] f3_d; reg [9:0] f3_e; reg [32:0] f3_m;
    reg f4_w, f4_s, f4_z; reg [4:0] f4_d; reg [9:0] f4_e; reg [31:0] f4_m;
    reg m_fw, m_fi; reg [4:0] m_fd;
    // ---------------- M
    reg m_v, m_ld, m_st, m_mul, m_hi; reg [2:0] m_f3; reg [4:0] m_rd; reg [31:0] m_r, m_sd; reg signed [71:0] p;
    wire f_en = !(m_v && m_fw && f4_w);                  // the f registers have one write port: M goes first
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
    wire m_ok = m_fi ? !m_v || (f3_v && f3_fi) : !m_mem || (st == S_RUN && (m_io ? io_ready && (m_st || m_2) : m_fl ? !hit : hit));
    assign io_we = m_mem && m_st && m_io && st == S_RUN, io_re = m_mem && m_ld && m_io && st == S_RUN, io_a = aq[9:0], io_d = m_sd;
    // ---------------- D
    wire [31:0] in = h_v ? h : q;
    wire f_miss = r_i && !hit;
    wire d_v = h_v || (r_i && hit);
    wire [4:0] op = in[6:2];
    wire LUI = op == 5'b01101, AUIPC = op == 5'b00101, JAL = op == 5'b11011, JALR = op == 5'b11001, BR = op == 5'b11000, LD = op == 5'b00000, ST = op == 5'b01000, ALUI = op == 5'b00100, ALUR = op == 5'b01100;
    wire FL = FPU != 0 && op == 5'b00001, FS = FPU != 0 && op == 5'b01001, FMA = FPU != 0 && op[4:2] == 3'b100, FOP = FPU != 0 && op == 5'b10100;
    wire [4:0] f5 = in[31:27];
    wire F_AS = FOP && f5[4:1] == 4'd0, F_MUL = FOP && f5 == 5'd2, F_SM = FOP && f5 == 5'd4, F_CMP = FOP && f5 == 5'b10100, F_FI = FOP && f5 == 5'b11000, F_IF = FOP && f5 == 5'b11010,
        F_XW = FOP && f5 == 5'b11100, F_WX = FOP && f5 == 5'b11110;
    wire [31:0] imm = {in[31], (LUI || AUIPC) ? in[30:20] : {11{in[31]}},
        (LUI || AUIPC || JAL) ? in[19:12] : {8{in[31]}},
        (LUI || AUIPC) ? 1'b0 : JAL ? in[20] : BR ? in[7] : in[31],
        (LUI || AUIPC) ? 6'd0 : in[30:25],
        (LUI || AUIPC) ? 4'd0 : (BR || ST || FS) ? in[11:8] : in[24:21],
        (LUI || AUIPC || JAL || BR) ? 1'b0 : (ST || FS) ? in[7] : in[20]};
    wire [4:0] r1 = in[19:15], r2 = in[24:20];
    wire uf1 = FMA || FOP && !(F_IF || F_WX), uf2 = FS || FMA || F_AS || F_MUL || F_SM || F_CMP;
    wire u1 = !(LUI || AUIPC || JAL || uf1), u2 = BR || ST || ALUR;
    (* ram_style = "distributed" *) reg [31:0] rf1 [0:31];
    (* ram_style = "distributed" *) reg [31:0] rf2 [0:31];
    initial for (int i = 0; i < 32; i = i + 1) begin rf1[i] = 32'd0; rf2[i] = 32'd0; end
    (* ram_style = "distributed" *) reg [31:0] ff1 [0:31];
    (* ram_style = "distributed" *) reg [31:0] ff2 [0:31];
    (* ram_style = "distributed" *) reg [31:0] ff3 [0:31];
    initial for (int i = 0; i < 32; i = i + 1) begin ff1[i] = 32'd0; ff2[i] = 32'd0; ff3[i] = 32'd0; end
    // which f registers are still to be written. The third number looked for: FMADD's, else the register that a load or a move writes past the pipeline
    wire [4:0] r3 = FMA ? in[31:27] : in[11:7], rc = FMA ? in[31:27] : r2;
    wire uf3 = FMA || FL || F_SM || F_WX;
    wire [5:0] pv = {x_v && x_fw, m_v && m_fw, f1_w, f2_w, f3_w, f4_w};
    wire [2:0] pend;
    assign pend[0] = |(pv & {x_fd == r1, m_fd == r1, f1_d == r1, f2_d == r1, f3_d == r1, f4_d == r1});
    assign pend[1] = |(pv & {x_fd == r2, m_fd == r2, f1_d == r2, f2_d == r2, f3_d == r2, f4_d == r2});
    assign pend[2] = |(pv & {x_fd == r3, m_fd == r3, f1_d == r3, f2_d == r3, f3_d == r3, f4_d == r3});
    wire f_haz = FPU != 0 && |(pend & {uf3, uf2, uf1});
    wire x_late = x_fi || x_ld || x_mul || x_sh;
    wire x1 = x_v && x_rd != 5'd0 && x_rd == r1, x2 = x_v && x_rd != 5'd0 && x_rd == r2;      // (x_rd is 0 where nothing is written)
    wire m1 = m_v && m_rd != 5'd0 && m_rd == r1, m2 = m_v && m_rd != 5'd0 && m_rd == r2;
    wire [31:0] x_r, m_w;
    wire [31:0] v1 = x1 ? x_r : m1 ? m_w : rf1[r1], v2 = x2 ? x_r : m2 ? m_w : rf2[r2];
    // (a number that is still on its way in M: the load waits for the SDRAM)
    wire d_haz = f_haz || (x_late && (x1 && u1 || x2 && u2)) || (!m_ok && (m1 && u1 || m2 && u2));
    // ---------------- X
    wire [32:0] sum = {1'b0, a} + {1'b0, b ^ {32{x_sub}}} + {32'd0, x_sub};
    wire ltu = !sum[32], lt = (a[31] != b[31]) ? a[31] : sum[31];
    wire eq = a == b;
    wire take = (f3[2] ? (f3[1] ? ltu : lt) : eq) ^ f3[0];
    // floats: the integers' comparison of sign and magnitude
    wire zz = FPU != 0 && x_fc && !(|a[30:0]) && !(|b[30:0]), fl = !zz && (a[31] && b[31] ? !ltu && !eq : lt);
    // the logic: f3's XOR, OR, AND; a; 0 (comparisons, whose bit comes last)
    wire [31:0] lg = x_a ? a : x_lg ? (f3[1] ? (f3[0] ? a & b : a | b) : a ^ b) : 32'd0;
    wire l0 = x_fc ? (f3[1] ? eq || zz : fl || !f3[0] && (eq || zz)) : f3[0] ? ltu : lt;
    assign x_r = x_jalr ? {9'd0, x_t} : x_sum ? sum[31:0] : {x_sg ? b[31] ^ (f3[1] ? a[31] : f3[0]) : lg[31], lg[30:1], lg[0] || x_cp && l0};
    wire x_mem = x_ld || x_st;
    wire x_go = !x_v || (m_ok && (f_en || !(x_fa || x_mul || x_sh)) && (!x_mem || (st == S_RUN && !((x_ld || x_st && !f3[1]) && m_v && m_st))));      // (a load, or an sb / sh, beside a store's write could get either word)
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
    assign m_w = m_ld ? ld : m_mul ? (m_hi ? p[63:32] : p[31:0]) : m_fi ? f3_m[31:0] : m_r;
    wire rf_we = m_v && m_ok && m_rd != 5'd0;
    wire [31:0] f4_r; wire mf_we = m_v && m_ok && m_fw; wire [4:0] f_wa = m_v && m_fw ? m_fd : f4_d; wire [31:0] f_wd = m_v && m_fw ? m_w : f4_r;
    always @(posedge clk) if (FPU != 0 && (mf_we || f4_w && f_en)) begin ff1[f_wa] <= f_wd; ff2[f_wa] <= f_wd; ff3[f_wa] <= f_wd; end
    always @(posedge clk) if (rf_we) begin rf1[m_rd] <= m_w; rf2[m_rd] <= m_w; end
    // a product; a shift: a * 2^n, its lower half (left), a * 2^(32 - n), its upper half (right)
    wire [5:0] n = f3[2] ? 6'd32 - {1'b0, b[4:0]} : {1'b0, b[4:0]};
    // (a float: its 24 bits; FCVT.S: the number times 2^15, so that its 32 bits are where a product's are)
    wire xm = x_fa && !x_if;
    wire signed [35:0] pa = {{4{!xm && a[31] && (x_if ? !x_alt : x_sh ? x_alt : f3[1:0] != 2'd3)}}, xm ? 9'd1 : a[31:23], a[22:0]};
    wire signed [35:0] pb = x_sh ? 36'd1 << n : {{4{!xm && b[31] && !f3[1]}}, xm ? 9'd1 : b[31:23], b[22:0]};
    always @(posedge clk) if (f_en) p <= pa * pb;
    // ---------------- F1: the product's 32 bits (the last: whether anything is behind them), the larger of it and c.
    // > A zero (exponent 0) keeps its mantissa here: only the smaller one is ever added to something, and f2_z takes it out there
    wire [9:0] pe = f1_e + 10'(p[47]);
    wire pz = f1_z || pe[9] || pe == 10'd0, cz = f1_mu || f1_c[30:23] == 8'd0;
    wire [9:0] ke = pz ? 10'd0 : pe, ce = (f1_fi || f1_if) ? 10'd158 : {2'd0, f1_mu ? 8'd0 : f1_c[30:23]};
    wire [31:0] pm = p[47] && !f1_if ? {p[47:17], |p[16:0]} : {p[46:16], |p[15:0]}, cm = {!f1_fi, f1_c[22:0], 8'd0};
    wire [42:0] kd = {1'b0, ce, cm} - {1'b0, ke, pm};               // (a carry chain)
    wire f_sw = kd[42] && !f1_if && !pz || cz && !f1_fi && !f1_if;
    wire x0 = f1_if || f1_fi && !f_sw || pz && cz && !f1_fi;                              // 0 + or - the number
    // ---------------- F2: the smaller one moved into place, the sum
    wire far = |f2_n[9:5];
    wire [31:0] aln1 = f2_n[4] ? {16'd0, f2_y[31:16]} : f2_y, aln2 = f2_n[3] ? {8'd0, aln1[31:8]} : aln1, aln3 = f2_n[2] ? {4'd0, aln2[31:4]} : aln2, aln4 = f2_n[1] ? {2'd0, aln3[31:2]} : aln3, aln5 = f2_n[0] ? {1'd0, aln4[31:1]} : aln4;
    wire lost = f2_n[4] && |f2_y[15:0] || f2_n[3] && |aln1[7:0] || f2_n[2] && |aln2[3:0] || f2_n[1] && |aln3[1:0] || f2_n[0] && aln4[0];
    wire [31:0] y1 = f2_z ? 32'd0 : far ? {31'd0, !f2_fi} : {aln5[31:1], aln5[0] || lost && !f2_fi};
    wire [32:0] s2 = {1'b0, f2_x} + {1'b0, y1 ^ {32{f2_sub}}} + 33'(f2_sub);
    // ---------------- F3: the first one to the top
    wire [32:0] nrm0 = f3_m;
    wire z4 = !(|nrm0[32:17]); wire [32:0] nrm1 = z4 ? {nrm0[16:0], 16'd0} : nrm0;
    wire z3 = !(|nrm1[32:25]); wire [32:0] nrm2 = z3 ? {nrm1[24:0], 8'd0} : nrm1;
    wire z2 = !(|nrm2[32:29]); wire [32:0] nrm3 = z2 ? {nrm2[28:0], 4'd0} : nrm2;
    wire z1 = !(|nrm3[32:31]); wire [32:0] nrm4 = z1 ? {nrm3[30:0], 2'd0} : nrm3;
    wire z0 = !nrm4[32]; wire [32:0] nm = z0 ? {nrm4[31:0], 1'b0} : nrm4;
    wire [9:0] ne = f3_e - {5'd0, z4, z3, z2, z1, z0} + 10'(nm[32]);         // (31 places at most: a lone 1 in the last bit ends at nm[31])
    // ---------------- F4: rounded
    wire f_up = f4_m[7] && (f4_m[8] || |f4_m[6:0]);
    wire f_hi = !f4_e[9] && f4_e[8:0] >= 9'd255;
    wire fz = f4_z || f4_e[9] || f4_e == 10'd0;
    assign f4_r = {f4_s, fz ? 31'd0 : f_hi ? {8'd255, 23'd0} : {f4_e[7:0], f4_m[30:8]} + 31'(f_up)};
    always @(posedge clk) if (FPU != 0) begin
        if (f_en) begin
            f1_v <= x_v && x_go && x_fa; f1_w <= x_v && x_go && x_fa && !x_fi; f1_d <= x_fd; f1_fi <= x_fi; f1_if <= x_if; f1_mu <= x_fm;
            f1_e <= {2'd0, a[30:23]} + {2'd0, b[30:23]} - 10'd127; f1_z <= a[30:23] == 8'd0 || b[30:23] == 8'd0;
            f1_sp <= a[31] ^ b[31] ^ x_np; f1_sc <= x_fm ? a[31] ^ b[31] : sd[31] ^ x_nc; f1_c <= sd[30:0];
            f2_v <= f1_v; f2_w <= f1_w; f2_d <= f1_d; f2_fi <= f1_fi; f2_e <= f_sw ? ke : ce; f2_n <= f1_if ? 10'd0 : f_sw ? ke - ce : ce - ke;
            f2_x <= f_sw ? pm : cm; if (x0) f2_x <= 32'd0;
            f2_y <= f_sw ? cm : pm; f2_z <= !f1_if && (f_sw ? cz || f1_fi : pz);
            f2_s <= f1_if ? p[63] : f_sw ? f1_sp : f1_sc; f2_sub <= f1_if ? p[63] : f1_fi ? f1_sp && !f_sw : f1_sp ^ f1_sc;
            f3_v <= f2_v; f3_w <= f2_w; f3_d <= f2_d; f3_fi <= f2_fi; f3_e <= f2_e; f3_s <= f2_s; f3_sub <= f2_sub; f3_m <= {s2[32] && !f2_sub, s2[31:0]};
            f4_w <= f3_w; f4_d <= f3_d; f4_e <= ne; f4_m <= {1'b1, nm[31] && nm[32], nm[30:2], nm[1] || nm[0]}; f4_z <= !nm[32] && !nm[31]; f4_s <= f3_s && !(f3_sub && !(|f3_m));
        end
        if (reset) begin f1_v <= 1'b0; f1_w <= 1'b0; f2_v <= 1'b0; f2_w <= 1'b0; f3_v <= 1'b0; f3_w <= 1'b0; f4_w <= 1'b0; end
    end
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
            a <= LUI ? 32'd0 : (AUIPC || JAL) ? {9'd0, r_pc, 2'd0} : uf1 ? ff1[r1] : v1;
            b <= (BR || ALUR) ? v2 : JAL ? 32'd4 : F_AS || F_FI ? 32'h3F800000 : F_IF ? 32'd32768 : FMA || FOP ? ff2[r2] : imm; sd <= uf2 ? ff3[rc] : v2;
            x_t <= {r_pc, 2'd0} + (JALR ? 23'd4 : imm[22:0]);
            x_rd <= (BR || ST || FL || FS || FMA || FOP && !(F_CMP || F_FI || F_XW)) ? 5'd0 : in[11:7]; f3 <= in[14:12];
            x_br <= BR; x_jal <= JAL; x_jalr <= JALR; x_ld <= LD || FL; x_st <= ST || FS; x_alt <= F_IF ? in[20] : in[30];
            x_fd <= in[11:7]; x_fw <= FL || FMA || F_AS || F_MUL || F_SM || F_IF || F_WX; x_fa <= FMA || F_AS || F_MUL || F_FI || F_IF; x_a <= FOP && !F_CMP; x_lg <= (ALUI || ALUR) && in[14]; x_cp <= (ALUI || ALUR) && in[14:13] == 2'b01 || F_CMP; x_sg <= F_SM;
            x_fc <= F_CMP; x_fm <= F_MUL; x_fi <= F_FI; x_if <= F_IF; x_np <= FMA && in[3]; x_nc <= FMA ? in[2] : F_AS && in[27];
            x_mul <= ALUR && in[25]; x_sh <= (ALUI || ALUR && !in[25]) && in[13:12] == 2'b01;
            x_sub <= BR || FOP || (ALUI || ALUR) && in[14:13] == 2'b01 || ALUR && in[30] && in[14:12] == 3'd0;
            x_sum <= !(ALUI || ALUR || FOP) || (ALUI || ALUR) && in[14:12] == 3'd0;
        end
        // M
        m_2 <= m_mem && !m_ok;
        if (x_v && x_go) begin
            m_v <= !(x_fa && !x_fi); m_fw <= x_fw && !x_fa; m_fd <= x_fd; m_fi <= x_fi; m_ld <= x_ld; m_st <= x_st; m_mul <= x_mul || x_sh; m_hi <= x_sh ? f3[2] : f3[1:0] != 2'd0; m_f3 <= f3; m_rd <= x_rd; m_r <= x_r;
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
