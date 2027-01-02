`default_nettype none
`timescale 1ns/1ns

// FP EXECUTION UNIT (one per core)
// > NFP lanes of alu32f (FP16 + FP32-18) serve the T threads of one warp
//   instruction in T / NFP passes, one pass per cycle.
// > The core hands an FP instruction over in its EXEC cycle (start), the same way it hands
//   LDR / STR to the LSUs, and the warp waits. The first NFP lanes enter at once; the rest
//   wait in a small operand buffer. The core must not hand over a new FP instruction
//   while busy is high (with T = 4 and NFP = 2: not in the cycle right after a start).
// > IREG = 1 registers every input first, so results come one cycle later (LAT + 1 after
//   start_p); the issue spacing stays the same.
// > All threads' results come out together, LAT = T/NFP + 1 cycles after start,
//   with the warp number and destination register, so the core can write them back.
module fp_exec #(
    parameter T = 4,
    parameter NFP = 2,
    parameter WB = 2,
    parameter HAS32 = 1,
    parameter RW = 5,          // register-number bits
    parameter RCP = 1,         // 1: FRCP (FCVT sub 3), a reciprocal unit next to each lane
`ifndef TG_BIG
    parameter RCP1 = 0,        // 1 (one pass, FMA, FPIPE = 3, ONLY32): one reciprocal unit takes the threads one after another: FRCP comes 4 cycles
                               //    later than from a unit a lane, and nothing may start in the 4 cycles after it
`endif
    parameter IREG = 1,        // 1: register the inputs (one more cycle of latency, shorter paths)
    parameter HASCMP = 1,
    parameter U16 = 0,         // alu32f's
`ifdef TG_BIG
    parameter RCP1 = 0,        // 1 (one pass, FMA, FPIPE = 3, ONLY32): a reciprocal unit every four lanes takes their threads one after another: FRCP comes 4 cycles
                               //    later than from a unit a lane, and nothing may start in the 4 cycles after it
    parameter SFU = 0,         // (RCN) 1: sfu.sv instead of frcp.sv, which function: fk_p; 3 cycles more
    parameter RCN = 0,         // (RCP1) 4, 8, 16: a unit every so many lanes, FRCP comes RCN cycles later; multiplies and others may start in between, but for what would enter the lanes with its result
    parameter FAST = 0,        // alu32f's
    parameter DSP1 = 0,        // alu32f's
    parameter XIN = 0,               // XF2I: rt_p is the constant already for such an FCVT (timing)
    parameter XF2I = 0,        // 1 (ONLY32): FCVT kind 1 goes through the lane as rs + -0 with done_op 9, like FMAI: the core converts it
    parameter FPIPE = 2,       // alu32f PIPE: 2 splits its first stage (one more cycle of latency)
    parameter GOP = 0,               // 1 (one pass, no input register, FMA): gop_p: the operation again, a copy for every eight lanes, near them (timing)
    parameter ONLY32 = 0,      // 1: no FP16 format (all FP32-18)
`else
    parameter XF2I = 0,        // 1 (ONLY32): FCVT kind 1 goes through the lane as rs + -0 with done_op 9, like FMAI: the core converts it
    parameter FPIPE = 2,       // alu32f PIPE: 2 splits its first stage (one more cycle of latency)
    parameter ONLY32 = 0,      // 1: no FP16 format (all FP32-18)
    parameter FAST = 0,        // alu32f's
    parameter CM2X = 0,        // 1 (IREG = 0, NFP = T): cst_p is there for the first half of a cycle only, cst2_p for the second
    parameter RCPX = 0,        // 1 (RCP1): the reciprocals' table is outside, read at the edge between (video_dvi.sv)
`endif
    parameter FM3 = 0,         // 1 (GOP, IREG = 1, NFP = T): FMUL can add a third operand, r3. gop_p[6] then says: the addend is not rt
    parameter FMA = 0          // 1: multiplies go through a multiplier in front of each lane, so
                               //    FMA (rd = rs * cst + rt) takes one lane slot; FMUL is FMA with
                               //    addend -0. Multiplies come out FMD cycles later, and the core
                               //    must not start a non-multiply in the FMD + P - 1 cycles after one.
) (
    input  wire clk,
`ifdef TG_BIG
    input  wire reset,

    input  wire [2:0] f3_p, input wire [31:0] r3 [T-1:0],      // FM3: {minus the product, minus r3, it is one} with start_p; r3: the third register, in the cycle after start_p's, 0 for all others
    input  wire [8:0] gop_p [(T+3)/4-1:0],   // {-, fma_p, fmac_p, op_p (FCVT to an integer: FADD), sub_p}
    input  wire [T-1:0] gz_p,                // FCVT to an integer, a copy for each lane
`else
    input  wire clk2, input wire mid,        // CM2X: twice clk; its next edge is the one between
    input  wire reset,
    output wire [6:0] rcp_a, input wire [9:0] rcp_q,       // RCPX: the table's index; its word is taken at the next edge

`endif
    input  wire start_p,
    input  wire [WB-1:0] w_p,
    input  wire [3:0] op_p,
    input  wire fmt_p,
    input  wire [1:0] sub_p,
    input  wire [RW-1:0] rd_p,
    input  wire [31:0] rs_p [T-1:0],
    input  wire [31:0] rt_p [T-1:0],
    input  wire mul_p,               // FMA = 1: FMUL / FMA (op_p = FMUL)
    input  wire fma_p,               // FMA: rs * cst_p + rt
    input  wire [31:0] cst_p [(T+3)/4-1:0],        // FMA's constant (the same for all threads)
    input  wire fmai_p,              // FMAI: the core turns the result into an integer; done_op is 9 for it
    input  wire bg_p, output wire pre_bg, output wire pre_n, output wire [WB-1:0] pre_w,      // FRCP beside its warp's others; its result comes in the next cycle; any other (no integer) does; whose
    input  wire [2:0] fk_p,          // ... the field it becomes; pre_fk: that of the result a cycle before done
    output wire [2:0] pre_fk,
    input  wire fmac_p,              // FMAC: rs * cst_p + cst2_p
    input  wire [31:0] cst2_p [(T+3)/4-1:0],
    input  wire [6:0] ridx_e [T-1:0],// TABX: each thread's FRCP table index, the cycle before start_p
    output wire busy,

    output wire done,
    output wire [WB-1:0] done_w,
    output wire [3:0] done_op,
    output wire [RW-1:0] done_rd,
    output wire done_wide,           // result is FP32-18 (register pair)
    output wire [31:0] res [T-1:0],
    output wire [31:0] lane_out [NFP-1:0],     // the lanes' results as they come, pass after pass; the last pass's with done
    output wire [2:0] done_nzp       // lane 0's compare result (branches use lane 0)
);
    localparam P = T / NFP;          // passes per instruction
    localparam LAT = P + FPIPE;
    // TABX: with no input register and FPIPE = 1, frcp has no stage to read its table in, so
    // the table (a block ROM per lane) is read from ridx_e: pass 0's threads the cycle before
    // start, pass 1's at start (FP instructions are 2 cycles apart, so these never meet)
    localparam TABX = (RCP != 0) && (IREG == 0) && (FPIPE < 2) && (P == 2) && (FMA == 0);
    reg [6:0] ridx_q [T-1:0];
    always @(posedge clk) for (int l = 0; l < T; l = l + 1) ridx_q[l] <= ridx_e[l];      // start -> done (one more with IREG, counted from start_p)

    // ---- optional input register: the core's decode and operand muxes end here
    reg start; reg [WB-1:0] w; reg [3:0] op; reg fmt; reg [1:0] sub; reg [RW-1:0] rd;
    reg [31:0] rs [T-1:0];
    reg [31:0] rt [T-1:0];
    // (GOP with IREG: the copies near the lanes wait a cycle, too)
    wire [8:0] gop_i [(T+3)/4-1:0]; wire [T-1:0] gz_i;
    localparam TG = (T + 3) / 4;       // a constant for every four threads 
    reg mul, fma, fmac, fmai; reg [31:0] cst [TG-1:0], cst2 [TG-1:0];
    generate
        if (IREG) begin : ireg
            for (genvar q = 0; q < (T + 3) / 4; q = q + 1) begin : gq reg [8:0] r /* synthesis syn_preserve = 1 */; always @(posedge clk) r <= gop_p[q]; assign gop_i[q] = r; end
            reg [T-1:0] z /* synthesis syn_preserve = 1 */; always @(posedge clk) z <= gz_p; assign gz_i = z;
            always @(posedge clk) begin
                start <= reset ? 1'b0 : start_p;
                w <= w_p; op <= op_p; fmt <= fmt_p; sub <= sub_p; rd <= rd_p;
                mul <= (FMA != 0) && mul_p; fma <= (FMA != 0) && fma_p; for (int q = 0; q < TG; q = q + 1) begin
                    cst[q] <= cst_p[q];
                    if (FM3 == 0) cst2[q] <= cst2_p[q];
                    else begin      // FMAC's constant, FMUL's -0, or 0: the addend's parts are then or-ed
                        if (!(gop_p[q][7] && gop_p[q][6])) cst2[q][30:0] <= '0; else cst2[q][30:0] <= cst2_p[q][30:0];
                        cst2[q][31] <= gop_p[q][7] ? gop_p[q][6] && cst2_p[q][31] : !f3_p[0];
                    end
                end fmac <= (FMA != 0) && fmac_p; fmai <= (FMA != 0) && fmai_p;
                for (int l = 0; l < T; l = l + 1) begin rs[l] <= rs_p[l]; rt[l] <= rt_p[l]; end
            end
        end else begin : noireg
            assign gop_i = gop_p; assign gz_i = gz_p;
            always @(*) begin
                start = start_p; w = w_p; op = op_p; fmt = fmt_p; sub = sub_p; rd = rd_p;
                mul = (FMA != 0) && mul_p; fma = (FMA != 0) && fma_p; for (int q = 0; q < TG; q = q + 1) begin cst[q] = cst_p[q]; cst2[q] = cst2_p[q]; end fmac = (FMA != 0) && fmac_p; fmai = (FMA != 0) && fmai_p;
                for (int l = 0; l < T; l = l + 1) begin rs[l] = rs_p[l]; rt[l] = rt_p[l]; end
            end
        end
    endgenerate

    // ---- operand buffer for passes 1..P-1
    // lanes 0..NFP-1 enter at start, so only the threads of passes 1..P-1 are kept
    reg [31:0] buf_rs [T-1:NFP];
    reg [31:0] buf_rt [T-1:NFP];
    reg [3:0] cur_op; reg cur_fmt; reg [1:0] cur_sub;
    reg cur_mul, cur_fma, cur_fmac; reg [31:0] cur_cst [TG-1:0], cur_cst2 [TG-1:0];
    reg [$clog2(P+1)-1:0] pass;      // pass being fed this cycle (0 = idle or start)
    always @(posedge clk) begin
        if (reset) pass <= 0;
        else if (start) pass <= (P > 1) ? 1 : 0;
        else if (pass != 0) pass <= (pass == P - 1) ? 0 : pass + 1;
        if (start) begin
            cur_op <= op; cur_fmt <= fmt; cur_sub <= sub;
            cur_mul <= mul; cur_fma <= fma; cur_fmac <= fmac; for (int q = 0; q < TG; q = q + 1) begin cur_cst[q] <= cst[q]; cur_cst2[q] <= cst2[q]; end
            for (int l = NFP; l < T; l = l + 1) begin buf_rs[l] <= rs[l]; buf_rt[l] <= rt[l]; end
        end
    end
    assign busy = IREG ? (start || (pass != 0 && pass != P - 1)) : (pass != 0);   // a start_p now would collide

    // ---- the NFP lanes
    // With one pass there is nothing to feed but what starts, and without a start nobody looks at the
    // result: then the operands go in unselected (start has no say in the lanes' long paths)
    wire st = (P == 1) || start;
    wire f_x0 = XF2I && (st ? (op == 4'hE && sub == 2'd1) : (cur_op == 4'hE && cur_sub == 2'd1));
    wire [3:0] f_op0 = f_x0 ? 4'hA : st ? op : cur_op;
    wire f_fmt0 = st ? fmt : cur_fmt;
    wire [1:0] f_sub0 = st ? sub : cur_sub;
    // FMA: this cycle feeds a multiply pass into the multipliers, and FMD cycles later the
    // products enter the lanes as FADD (product, addend)
    localparam FMD = 2;
    wire mfeed = (FMA != 0) && (start ? mul : (pass != 0 && cur_mul));
    wire mfma = st ? fma : cur_fma;
    wire mfmac = st ? fmac : cur_fmac;
    reg [FMD-1:0] mi_d;              // FMAI
    reg [2:0] fk_r, mk_d [FMD-1:0], fk_sh [LAT-1:0]; wire [2:0] fk_s = IREG ? fk_r : fk_p; assign pre_fk = fk_sh[LAT-2];
    always @(posedge clk) begin
        fk_r <= fk_p; mk_d[0] <= fk_s; for (int i = 1; i < FMD; i = i + 1) mk_d[i] <= mk_d[i-1];
        fk_sh[0] <= mstart && m0_d[FMD-1] ? mk_d[FMD-1] : (RCN != 0 && rcl) ? 3'd0 : fk_s; for (int i = 1; i < LAT; i = i + 1) fk_sh[i] <= fk_sh[i-1];
    end
    reg [FMD-1:0] mf_d, m0_d;        // a multiply pass / its pass 0, FMD-1 .. 0 cycles ago
    reg mfmt_d [FMD-1:0];
    reg [WB-1:0] mw_d [FMD-1:0];
    reg [RW-1:0] mrd_d [FMD-1:0];
    always @(posedge clk) begin
        if (reset) begin mf_d <= 0; m0_d <= 0; end
        else begin mf_d <= {mf_d[FMD-2:0], mfeed}; m0_d <= {m0_d[FMD-2:0], mfeed && start}; end
        mi_d <= {mi_d[FMD-2:0], fmai && mul};        // (w, rd too: those of the instruction starting, pass 0)
        if (!RCP1 || start) begin mfmt_d[0] <= f_fmt0; mw_d[0] <= w; mrd_d[0] <= rd; end     // (RCP1: kept while the reciprocals are made)
        for (int i = 1; i < FMD; i = i + 1) begin mfmt_d[i] <= mfmt_d[i-1]; mw_d[i] <= mw_d[i-1]; mrd_d[i] <= mrd_d[i-1]; end
    end
    wire mmain = (FMA != 0) && mf_d[FMD-1];                // products enter the lanes now
    // RCP1: the threads' x wait in sx, their results in sy (the last one comes straight from the unit)
    wire rcps = (RCP1 != 0) && start && !mul && op == 4'hE && sub == 2'd3;
`ifdef TG_BIG
    localparam RL = (RCN != 0) ? RCN : 4, RQ = RL + (SFU != 0 ? 3 : 0);
`else
    localparam RL = 4, RCN = 0, RQ = 4;
`endif
    reg [RQ-1:0] rcq;                // 1 << k: thread k of each four (RL) is in the unit's first stage
    wire rcl = (RCP1 != 0) && rcq[RQ-1];
    always @(posedge clk) rcq <= reset ? '0 : RQ'({rcq, rcps});
    reg [WB-1:0] rc_w; reg [RW-1:0] rc_rd; reg rc_fmt; reg [2:0] rc_fn; reg bg_r, rc_bg; reg [LAT-1:0] bg_sh; assign pre_bg = bg_sh[LAT-2]; assign pre_n = !reset && v_sh[LAT-2] && !bg_sh[LAT-2] && op_sh[LAT-2] != 4'h9; assign pre_w = w_sh[LAT-2];
    always @(posedge clk) begin bg_r <= bg_p; if (rcps) rc_bg <= IREG ? bg_r : bg_p; bg_sh <= reset ? '0 : LAT'({bg_sh, rcl && rc_bg}); end
         // RCN: FRCP's own, others start behind it
    always @(posedge clk) if (rcps) begin rc_w <= w; rc_rd <= rd; rc_fmt <= f_fmt0; rc_fn <= fk_s; end
`ifdef SB_SIM
    always @(posedge clk) if (!reset && RCN != 0 && rcl && (mmain || start && !mul)) $display("SB_ERROR t=%0t RCN: two instructions enter the lanes", $time);
    always @(posedge clk) if (!reset && RCN != 0 && rcps && (|rcq)) $display("SB_ERROR t=%0t RCN: FRCP while the unit works", $time);
`endif
    wire [31:0] sy [NFP-1:0]; wire sy_v;
    generate if (RCP1) begin : rc1
`ifdef TG_BIG
        reg [3:0] lst; always @(posedge clk) lst <= {lst[2:0], rcl};
        assign sy_v = lst[3];
        wire [6:0] ta [NFP/RL-1:0]; wire [9:0] r0 [NFP/RL-1:0];
        if (SFU == 0) for (genvar u = 0; u < NFP / RL; u = u + 2) begin : tab      // (two units a table)
            if (u + 1 < NFP / RL) begin : two frcp_tab u_tab (.clk(clk), .a(ta[u]), .q(r0[u]), .b(ta[u + 1]), .qb(r0[u + 1]));
            end else begin : alone frcp_tab u_tab (.clk(clk), .a(ta[u]), .q(r0[u]), .b(7'd0), .qb()); end
        end
        for (genvar u = 0; u < NFP / RL; u = u + 1) begin : un
            reg [25:0] sx [RL-1:0]; reg [25:0] sh [RL-2:0]; wire [31:0] y;
            always @(posedge clk) begin
                for (int l = 0; l < RL; l = l + 1) if (rcps) sx[l] <= rs[RL*u + l][31:6]; else if (l < RL - 1) sx[l] <= sx[l + 1];
                sh[RL-2] <= y[31:6]; for (int l = 0; l < RL - 2; l = l + 1) sh[l] <= sh[l + 1];
            end
            assign ta[u] = sx[0][16:10];
            if (SFU != 0) begin : sf sfu u_sfu (.clk(clk), .fn(rc_fn), .x({sx[0], 6'd0}), .y(y)); end
            else begin : rc frcp #(.TABREG(1), .XREG(1)) u_rcp (.clk(clk), .fmt(1'b1), .x({sx[0], 6'd0}), .r0_in(r0[u]), .y(y)); end
            for (genvar l = 0; l < RL; l = l + 1) begin : o assign sy[RL*u + l] = l == RL - 1 ? {y[31:6], 6'd0} : {sh[l % (RL - 1)], 6'd0}; end
        end
    end else begin : nrc1
`else
        reg [25:0] sx [3:0]; reg [25:0] sh [2:0]; wire [31:0] y; wire [9:0] r0; reg [3:0] lst;
        always @(posedge clk) begin
            for (int l = 0; l < 4; l = l + 1) if (rcps) sx[l] <= rs[l][31:6]; else if (l < 3) sx[l] <= sx[l + 1];
            sh[2] <= y[31:6]; sh[1] <= sh[2]; sh[0] <= sh[1];
            lst <= {lst[2:0], rcl};
        end
        assign rcp_a = sx[0][16:10];
        if (RCPX) begin : x reg [9:0] rq; always @(posedge clk) rq <= rcp_q; assign r0 = rq; end
        else begin : n frcp_tab u_tab (.clk(clk), .a(sx[0][16:10]), .q(r0), .b(7'd0), .qb()); end
        frcp #(.TABREG(1), .XREG(1)) u_rcp (.clk(clk), .fmt(1'b1), .x({sx[0], 6'd0}), .r0_in(r0), .y(y));
        for (genvar l = 0; l < 4; l = l + 1) begin : o assign sy[l] = l == 3 ? {y[31:6], 6'd0} : {sh[l % 3], 6'd0}; end
        assign sy_v = lst[3];
    end else begin : nrc1
        assign rcp_a = 7'd0;
`endif
        for (genvar l = 0; l < NFP; l = l + 1) begin : o assign sy[l] = 32'd0; end
        assign sy_v = 1'b0;
    end endgenerate
    wire mstart = (start && !mul && !rcps) || (mmain && m0_d[FMD-1]) || rcl;
    wire [3:0] f_op = mmain ? 4'hA : f_op0;
    wire f_fmt = mmain ? mfmt_d[FMD-1] : f_fmt0;
    wire [1:0] f_sub = mmain ? 2'd0 : f_sub0;
    wire [31:0] f_out [NFP-1:0], c_out [NFP-1:0];
    wire [2:0] f_nzp [NFP-1:0];
    // FRCP's table: one block ROM with two ports for every two lanes
    localparam TABR = (RCP != 0) && !RCP1 && (FPIPE >= 2 || TABX);
    wire [6:0] rt_a [NFP-1:0]; wire [9:0] rt_q [NFP-1:0];
    genvar g; wire [3:0] gop [(T+7)/8-1:0]; wire [1:0] gsub [(T+7)/8-1:0];
    generate
        for (g = 0; g < NFP; g = g + 2) begin : rtab
            if (TABR && g + 1 < NFP) begin : two
                frcp_tab u_tab (.clk(clk), .a(rt_a[g]), .q(rt_q[g]), .b(rt_a[g + 1]), .qb(rt_q[g + 1]));
            end else if (TABR) begin : one
                frcp_tab u_tab (.clk(clk), .a(rt_a[g]), .q(rt_q[g]), .b(7'd0), .qb());
            end else begin : none
                assign rt_q[g] = 10'd0;
                if (g + 1 < NFP) assign rt_q[g + 1] = 10'd0;
            end
        end
`ifdef TG_BIG
        wire [1:0] f3s [TG-1:0]; for (g = 0; g < TG; g = g + 1) begin : f3g if (FM3 != 0) begin : y reg [1:0] r /* synthesis syn_preserve = 1 */; always @(posedge clk) r <= f3_p[2:1]; assign f3s[g] = r; end else begin : n assign f3s[g] = 2'd0; end end
        for (g = 0; g < (T + 7) / 8; g = g + 1) begin : grp       // GOP: what eight lanes share
            reg mg /* synthesis syn_preserve = 1 */; always @(posedge clk) mg <= mf_d[FMD-2];
            assign gop[g] = mg ? 4'hA : gop_i[g][5:2]; assign gsub[g] = mg ? 2'd0 : gop_i[g][1:0];
        end
`endif
        for (g = 0; g < NFP; g = g + 1) begin : lane
            // pass 0 only comes with start: outside a start the buffered pass (>= 1) is fed
            // (with pass = 0 nobody uses the lane's result, so its input does not matter)
            wire [$clog2(P+1)-1:0] bp = (P > 2) ? ((pass == 0) ? 1 : pass) : 1;
            wire [31:0] a = st ? rs[g] : buf_rs[bp * NFP + g];
            wire [31:0] b = st ? rt[g] : buf_rt[bp * NFP + g];
            wire [31:0] la, lb;
`ifdef TG_BIG
            wire l_x0 = GOP ? XF2I && gz_i[g] : f_x0, l_fma = GOP ? gop_i[g / 4][7] : mfma, l_fmac = GOP ? gop_i[g / 4][6] : mfmac;
            wire [3:0] l_op = GOP ? gop[g / 8] : f_op; wire [1:0] l_sub = GOP ? gsub[g / 8] : f_sub;
`endif
            if (FMA) begin : fm
                wire [31:0] pm_out;
                reg mm /* synthesis syn_preserve = 1 */;   // mmain, one for each lane: near it, and off the slow lines nets with 1000 loads are put on
                always @(posedge clk) mm <= mf_d[FMD-2];      // (no reset: it only chooses operands, mf_d is cleared, and the reset came from far away: timing)
                wire [31:0] mcst = st ? cst[g / 4] : cur_cst[(TG > 1) ? (bp * NFP + g) / 4 : 0], mcst2 = st ? cst2[g / 4] : cur_cst2[(TG > 1) ? (bp * NFP + g) / 4 : 0];
                reg [31:0] ad_d [FMD-1:0];             // the addend travels beside the product
                always @(posedge clk) begin
`ifdef TG_BIG
                    ad_d[0] <= (FM3 != 0) ? (b & {32{!l_fmac}}) | mcst2 | {r3[g][31] ^ f3s[g / 4][0], r3[g][30:0]} : l_fma ? (l_fmac ? mcst2 : b) : (f_fmt0 ? 32'h80000000 : 32'h00008000);
                    for (int i = 1; i < FMD; i = i + 1) ad_d[i] <= ad_d[i-1];
                end
                alu32f #(.HAS32(HAS32), .RNE(1), .PIPE(1), .INTDIV(0), .INTOPS(0), .HASADD(0), .ONLY32(ONLY32), .DSP1(DSP1)) u_m (
                    .clk(clk), .en(1'b1), .op(4'hC), .fmt(f_fmt0), .sub(2'd0),
                    .rs({a[31] ^ (FM3 != 0 && f3s[g / 4][1]), a[30:0]}), .rt(l_fma ? mcst : b), .out(pm_out), .nzp());
                assign la = mm ? pm_out : a;
                assign lb = mm ? ad_d[FMD-1] : (l_x0 && !XIN) ? 32'h80000000 : b;
`else
                    ad_d[0] <= mfma ? (mfmac ? mcst2 : b) : (f_fmt0 ? 32'h80000000 : 32'h00008000);
                    for (int i = 1; i < FMD; i = i + 1) ad_d[i] <= ad_d[i-1];
                end
                wire [31:0] mb;
                if (CM2X) begin : m2 cap_mid u (.clk2(clk2), .mid(mid), .d(mfma ? mcst : b), .q(mb)); end else begin : m1 assign mb = mfma ? mcst : b; end
                alu32f #(.HAS32(HAS32), .RNE(1), .PIPE(1), .INTDIV(0), .INTOPS(0), .ONLY32(ONLY32)) u_m (
                    .clk(clk), .en(1'b1), .op(4'hC), .fmt(f_fmt0), .sub(2'd0),
                    .rs(a), .rt(mb), .out(pm_out), .nzp());
                assign la = mm ? pm_out : a;
                assign lb = mm ? ad_d[FMD-1] : f_x0 ? 32'h80000000 : b;
`endif
            end else begin : nofm
                assign la = a;
                assign lb = b;
            end
            wire [31:0] a_out;
`ifdef TG_BIG
            alu32f #(.HAS32(HAS32), .RNE(1), .PIPE(FPIPE), .INTDIV(0), .INTOPS(0), .HASMUL(FMA == 0), .HASCMP(HASCMP), .HASF2I(!XF2I), .U16(U16), .ONLY32(ONLY32), .FAST(FAST), .DSP1(DSP1)) u (
                .clk(clk), .en(1'b1), .op(l_op), .fmt(f_fmt), .sub(l_sub),
`else
            alu32f #(.HAS32(HAS32), .RNE(1), .PIPE(FPIPE), .INTDIV(0), .INTOPS(0), .HASMUL(FMA == 0), .HASCMP(HASCMP), .HASF2I(!XF2I), .U16(U16), .ONLY32(ONLY32), .FAST(FAST)) u (
                .clk(clk), .en(1'b1), .op(f_op), .fmt(f_fmt), .sub(f_sub),
`endif
                .rs(la), .rt(lb), .out(a_out), .nzp(f_nzp[g]));
            if (RCP && RCP1) begin : rcp1
                assign rt_a[g] = 7'd0;
                assign f_out[g] = sy_v ? sy[g] : a_out; assign c_out[g] = a_out;      // (the converter behind, c_out, takes no reciprocal: timing)
            end else if (RCP) begin : rcp
                wire [31:0] r_out;
                // frcp takes 2 cycles; with FPIPE = 2 it reads its table from a block ROM in
                // an extra first stage (3 cycles, like the lane)
                reg [FPIPE:0] is_rcp;
                always @(posedge clk) begin
                    is_rcp <= {is_rcp[FPIPE-1:0], (f_op == 4'hE) && (f_sub == 2'd3)};
                end
                wire rfmt = (f_fmt || ONLY32) && (HAS32 != 0);
                assign rt_a[g] = TABX ? (start ? ridx_q[NFP + g] : ridx_e[g]) : (rfmt ? a[22:16] : a[9:3]);
                frcp #(.TABREG(FPIPE >= 2), .XREG(FPIPE >= 3), .TABIN(TABX)) u_rcp (.clk(clk), .fmt(rfmt), .x(a), .r0_in(rt_q[g]), .y(r_out));
                assign f_out[g] = is_rcp[FPIPE] ? r_out : a_out; assign c_out[g] = f_out[g];
            end else begin : norcp
                assign rt_a[g] = 7'd0;
                assign f_out[g] = a_out; assign c_out[g] = a_out;
            end
        end
    endgenerate

    // ---- instruction info travels alongside: one slot per cycle of latency
    reg [LAT-1:0] v_sh;
    reg [WB-1:0] w_sh [LAT-1:0];
    reg [3:0] op_sh [LAT-1:0];
    reg [RW-1:0] rd_sh [LAT-1:0];
    reg wide_sh [LAT-1:0];
    always @(posedge clk) begin
        if (reset) v_sh <= 0;
        else v_sh <= {v_sh[LAT-2:0], mstart};
        if (RCN != 0 && rcl) begin w_sh[0] <= rc_w; op_sh[0] <= 4'hC; rd_sh[0] <= rc_rd; wide_sh[0] <= rc_fmt; end else if (mmain || rcl) begin
            w_sh[0] <= mw_d[FMD-1]; op_sh[0] <= (mi_d[FMD-1] && !rcl) ? 4'h9 : 4'hC; rd_sh[0] <= mrd_d[FMD-1]; wide_sh[0] <= mfmt_d[FMD-1];
        end else begin
            w_sh[0] <= w; op_sh[0] <= (XF2I && op == 4'hE && sub == 2'd1) ? 4'h9 : op; rd_sh[0] <= rd;
            wide_sh[0] <= (op == 4'hE) ? ((sub == 2'd2) ? (!fmt && !ONLY32) : ((sub == 2'd0 || sub == 2'd3) ? fmt : 1'b0)) : (fmt && op != 4'hD);
        end
        for (int i = 1; i < LAT; i = i + 1) begin
            w_sh[i] <= w_sh[i-1]; op_sh[i] <= op_sh[i-1]; rd_sh[i] <= rd_sh[i-1]; wide_sh[i] <= wide_sh[i-1];
        end
    end

    genvar lo;
    generate for (lo = 0; lo < NFP; lo = lo + 1) begin : lout assign lane_out[lo] = c_out[lo]; end endgenerate
    // ---- collect each pass's results; the last pass comes straight from the lanes
    reg [31:0] r_buf [T-1:0];
    reg [2:0] nzp0;
    reg [$clog2(P+1)-1:0] opass;     // pass whose results are on f_out this cycle
    always @(posedge clk) begin
        if (reset) opass <= 0;
        else if (v_sh[FPIPE]) opass <= (P > 2) ? 1 : 0;  // pass 1 results come the cycle after pass 0's
        else if (opass != 0) opass <= (opass == P - 2) ? 0 : opass + 1;
    end
    wire out_pass0 = v_sh[FPIPE];                        // pass 0 results valid now
    always @(posedge clk) begin
        for (int gg = 0; gg < NFP; gg = gg + 1) begin
            if (out_pass0) r_buf[gg] <= f_out[gg];
            else if (opass != 0) r_buf[opass * NFP + gg] <= f_out[gg];
        end
        if (out_pass0) nzp0 <= f_nzp[0];
    end
    generate
        for (g = 0; g < T; g = g + 1) begin : outs
            if (g >= (P - 1) * NFP) begin : direct
                assign res[g] = f_out[g - (P - 1) * NFP];
            end else begin : buffered
                assign res[g] = r_buf[g];
            end
        end
    endgenerate
    assign done = v_sh[LAT-1];
    assign done_w = w_sh[LAT-1];
    assign done_op = op_sh[LAT-1];
    assign done_rd = rd_sh[LAT-1];
    assign done_wide = wide_sh[LAT-1];
    assign done_nzp = (P > 1) ? nzp0 : f_nzp[0];
endmodule
