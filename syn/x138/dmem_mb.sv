`default_nettype none
// DATA MEMORY FOR 8, 16 OR 32 LANES (Tang Console 138K, DDR3): dmem_sd's regions and rules, but the two on-chip memories are split into
// NS = NB = 4 banks, and the list / record DMA has one port (PN = 2: two) of 4 SDRAM words a cycle each way.
// > Region 2, the shared memory: 2^SLW slots of 32 words. The kernels read and write it in one pattern only: lane i uses slot s + i (a list of
//   vertices) or s + 2 i, s + 2 i + 1 (pairs of triangles), the same word in all lanes. So bank = lane % NS : slot bits LS-1:0, or for a pairs
//   launch bits LS:1 (the row then has bit 0). There is no crossbar: NS lanes a cycle, one row address, one word number for all.
//   A launch's first slot is a multiple of 2 NS. Port a: the lanes, port b: the DMA (a whole row of 8 words = 4 SDRAM words).
//   nx_md[0]: a list of vertices whose records are written out too, the first 8 SDRAM words of the slot (base2 + 8 j): finished by a 32-bit store of half word 24, bit 16 set.
//   nx_md[1]: records of 64 words (28 numbers a triangle), no list. A warp's first halves come first, then the second ones: record r = 32 w + i is slots
//   128 w + 2 i, + 1 and 128 w + 64 + 2 i, + 1, so the lanes keep the pattern of the pairs; it goes to base2 + 64 r. Finished by the 32-bit store of half word 24 of the first
//   half, bit 16 set, the warp's last store. There is nothing to load that would wait, so the stores wait for their slots; dispatch.sv keeps warps that are too far ahead back.
//   Kernels address slot j as (j % 2^(SLW + 1)) * 32; a load waits until the DMA has filled the slots of its NS lanes.
// > Region 0's upper half, the vertex memory: 1024 vertices of 8 words, any lane any vertex: bank = the vertex's low bits, NB lanes a cycle,
//   two of them a bank (both ports).
// > All else (headers, matrices) goes through a cache (dcache_dp.sv).
// > A lane asks in cycle t, is answered in t + 1.
module dmem_mb #(
    parameter MA = 21,             // bits of a memory address (32-bit words): 21: 8 MB, 26: 256 MB
    parameter CH = 8,
    parameter AW = 18,          // address bits; MA + 2: with the top one set it is one of the whole memory (dcache_dp)
    parameter IX = 9,           // log2 of the data cache's lines (128 bytes each)
    parameter SLW = 9,
    parameter CRW = 0,          // the data cache's RW
    parameter PAIRS = 1,
    parameter PN = 1,           // DMA ports used (2: the shared memory needs 8 banks)
    parameter SLS = 2,          // log2 of the shared memory's banks
    parameter VLB = 2,          // log2 of the vertex memory's banks
    parameter VP = 2,           // lanes a bank of it serves a cycle (2 or 1)
    parameter VD = 0,           // 1: the y table (512 words, only written by the kernels) has RAMs of its own, and the unused rows are left out
    parameter NR = 2,           // the data cache's
    parameter BK = 1,             // banks of the data cache with an address each: 1 or 4 (dcache_bk in dcache_dp.sv)
    parameter P2L = 0,             // the data cache gives two words (dm_q2)
    parameter AHD = 2,
    parameter P4 = 0,              // with P2L, P2S (one bank, CRW = 2): LD4, ST4: four words (docs/pair-memory-ops.md)
    parameter P2S = 0,             // it stores two (dm_p2, dm_w2)
    parameter DNB = 0, parameter DNV = 2,        // the data cache's NB and NV (dcache_dp.sv)
    parameter SREC = 0          // 2, 3: shorter records (band_ctl.sv). The last store's bits 3:2 (word 12's bits 19:18) are the record's kind; NS records of a cycle go out with
                                // as many words as the longest of them needs: 8 (words 8 .. 15), 24 or 32. And nx_h: a pair's input has 8 words, the second slot is not filled (PN = 1)
) (
    input wire clk, input wire reset, input wire inv, input wire flush,
    input wire [12:0] n_ent,
    output wire busy, output wire idle_l,      // idle_l: not busy, for the start of a launch: without the word that a kernel may write in this cycle (none runs then; timing)
    // launches follow each other in one ring of slots: the next one's list comes in while the current kernel runs, the last one's records go out
    input wire nx_new, input wire nx_pr, input wire [1:0] nx_md, input wire nx_h, output wire k_rec4, input wire [12:0] nx_ent, input wire [MA-1:0] nx_b1, output wire nx_take, input wire l_go, output wire l_ok, output wire l_ybusy,
    input wire [MA-1:0] base, input wire [MA-1:0] base1, input wire [MA-1:0] base2, input wire [MA-1:0] base3,
    input wire [CH-1:0] rv, input wire [AW-1:0] ra [CH-1:0], input wire [AW-1:0] raq [CH-1:0], input wire [3*CH-1:0] pre,      // pre: core_pipe_wide.sv's data_mem_pre
    output wire [CH-1:0] rr, output wire [15:0] rd [CH-1:0], output wire [15:0] rd_hi [CH-1:0],
    input wire [CH-1:0] wv, input wire [AW-1:0] wa [CH-1:0], input wire [15:0] wd [CH-1:0],
    input wire [CH-1:0] ww, input wire [15:0] wd_hi [CH-1:0], output wire [CH-1:0] wr,
    output wire [((P4 % 2 != 0) ? 96 : 32)-1:0] dm_q2, output wire [CH-1:0] dm_sl, input wire [((P4 % 4 != 0 && P4 < 4) ? 96 : 32)-1:0] dm_w2, input wire [((P4 != 0) ? 4 : 1)-1:0] dm_p2,
    input wire dm_hv, input wire [5:0] dm_h, input wire [AW+21:0] dm_nx,      // the first lane of an op, in the first cycle it asks
    output wire [CH-1:0] dm_rm, output wire [((DNB > 0) ? DNB : 1)-1:0] dm_rm_id, output wire dm_rm_sp, output wire [((DNB > 0) ? DNB : 1)-1:0] dm_busy,      // dcache_dp's rm, rm_id, rm_sp, mbusy
    output reg [2:0] sm_out,        // the oldest slot in use, as the kernel counts (mod 2^(SLW + 1)), / 2^(SLW - 2)
    // the cache's port (32 bits, CRW = 2: 128)
    output wire m_req, output wire m_we, output wire [MA-1:0] m_addr, output wire [5:0] m_nb, input wire m_ack, input wire m_wr_next, output wire [(32<<CRW)-1:0] m_wdata, output wire [(2<<CRW)-1:0] m_wskip,
    input wire m_rd_valid, input wire [(32<<CRW)-1:0] m_rdata, input wire m_done,
    // the DMA's ports (128 bits), requests may follow each other before the data has come
    // PN = 2, two of each: a port takes every other burst of 32 words of the list, every other record
    output reg [1:0] r_req, output reg [MA-1:0] r_addr [1:0], output reg [5:0] r_nb [1:0], input wire [1:0] r_ack, input wire [1:0] r_rd_valid, input wire [127:0] r_rdata [1:0],
    output reg [1:0] w_req, output reg [MA-1:0] w_addr [1:0], output wire [5:0] w_nb [1:0], input wire [1:0] w_ack, input wire [1:0] w_wr_next, output wire [127:0] w_wdata [1:0], input wire [1:0] w_done
);
    // (each block has a register of its own for the reset, a cycle later: one for all of them was a net over the whole chip; timing)
    reg rst_q /* synthesis syn_preserve = 1 */; always @(posedge clk) rst_q <= reset;
    localparam LB = VLB, NB = 1 << LB, RV = 13 - LB;     // the vertex memory's banks (4 or more), their row's bits below the y table's
    localparam LS = SLS, NS = 1 << LS;            // the shared memory's (4 half words a row, a block RAM each)
    localparam CB = $clog2(CH);
    localparam BT = CH / NB, TB = (BT > 1) ? $clog2(BT) : 1;     // beats a warp's vertex access takes, a shared one
    localparam BS = CH / NS, TS = (BS > 1) ? $clog2(BS) : 1;
    localparam SRB = SLW - LS + 2;               // a shared bank's row: {slot's other bits, a slot's quarter}
    function automatic [LS-1:0] sbank(input m, input [SLW-1:0] s); sbank = m ? s[LS:1] : s[LS-1:0]; endfunction
    function automatic [SLW-LS-1:0] srow(input m, input [SLW-1:0] s); srow = m ? {s[SLW-1:LS+1], s[0]} : s[SLW-1:LS]; endfunction

    // A bank keeps 4 half words a row: the 8 of a slot's quarter lie in two banks, the slot's own (half words 0 .. 3) and the one
    // sfl away (4 .. 7; the row's last bit). sfl is a bank bit in which two bursts under way at a time do not differ:
    // records that go out differ in slot bit 1, bursts that come in in slot bit 2
    function automatic [LS-1:0] sfl(input m); sfl = m ? LS'(1 << (LS - 1)) : LS'(1); endfunction
    // (with one port nothing else is under way; a row that comes in waits for one that goes out)
    localparam [1:0] PM = (PN > 1) ? 2'b11 : 2'b01;
    wire [1:0] rrv = r_rd_valid & PM, wnx = w_wr_next & PM, wdn = w_done & PM;

    reg [CH-1:0] ansd;                          // answered in this cycle: its valid drops in the next one
    wire [17:0] a [CH-1:0]; wire [CH-1:0] fl;
    reg [12:0] k_p; reg k_m; reg [1:0] k_md;    // the current launch's first slot; its slots lie as a pairs launch's; nx_md
    assign k_rec4 = k_md[1];
    wire [NB-1:0] y_use;                        // vertex banks the y table's write-out reads now
    wire [NB-1:0] y_blk;                        // ... or may read in this cycle: no lane is let in there (does not ask the memory port whether it takes a beat: timing)
    wire [CH-1:0] act, is_s, is_v;
    reg [SLW:0] in_d, in_lk, kil;      // (kil: k_p - in_lk, kept beside them: timing)
    // a load of a slot that nothing fills (a wild address: a launch without a list has none) was never answered, and the GPU stood still. Now, after 2^GVB cycles in which
    // nobody got an answer and no row came in, the ring looks turned by half (in_lk, in_d otherwise) until they have one: whatever lies there
    localparam GVB = 14;
    reg [GVB-1:0] gup; reg gu_w, gu_a;
    always @(posedge clk) begin
        gu_w <= |(s_any & ~s_ok); gu_a <= rst_q || (|ansd) || in_p[SLW:0] != in_d;
        gup <= gu_a || !(gu_w || (&gup)) ? '0 : (&gup) ? gup : gup + 1'b1;
        in_lk <= {in_p[SLW] ^ (&gup), in_p[SLW-1:0]}; kil <= ((l_go && !rst_q) ? nx_p[SLW:0] : rst_q ? '0 : k_p[SLW:0]) - {in_p[SLW] ^ (&gup), in_p[SLW-1:0]};
    end
`ifdef SB_SIM
    always @(posedge clk) if (!rst_q && (&gup) && !gu_a) $display("SB_NOTE t=%0t dmem: a load of a slot that nothing fills", $time);
`endif
    reg [CH-1:0] gs, gv;                        // granted now
    genvar g;
    generate for (g = 0; g < CH; g = g + 1) begin : ln
        assign a[g] = 18'(rv[g] ? ra[g] : wa[g]); localparam OB = (AW > 22) ? 22 : 0; assign fl[g] = (AW > 18) && (rv[g] ? ra[g][AW-1] || ra[g][OB] : wa[g][AW-1] || wa[g][OB]);      // (bit 22: programs made for MA = 21, dcache_dp)
        assign act[g] = pre[g] && !ansd[g];
        assign is_s[g] = pre[2*CH+g];
        assign is_v[g] = pre[CH+g];
`ifdef SB_SIM
        always @(posedge clk) if (!rst_q && (pre[g] != (rv[g] || wv[g]) || (pre[g] && (is_s[g] != (a[g][17:16] == 2'd2 && !fl[g]) || is_v[g] != ((a[g][17:15] == 3'd1 || (!rv[g] && a[g][17:15] == 3'd7)) && !fl[g]))))) $display("SB_ERROR t=%0t dmem: pre, lane %0d", $time, g);
`endif      // (7: the y table waits in the vertex memory's free half)
    end endgenerate

    // ---- the shared memory's lanes: NS of them a cycle
    reg [TS-1:0] st; reg s_v;                   // the beat served now
    wire [BS-1:0] s_any, s_ok; wire [SLW:0] s_sl [BS-1:0];
    generate for (g = 0; g < BS; g = g + 1) begin : sb
        assign s_any[g] = |(act[g*NS +: NS] & is_s[g*NS +: NS]);
        assign s_sl[g] = a[g*NS][5 +: SLW + 1] + k_p[SLW:0];           // the kernel's slot j is the ring's k_p + j
        wire [SLW:0] rel = (a[g*NS][5 +: SLW + 1] | (k_m ? (SLW+1)'(2 * NS - 1) : (SLW+1)'(NS - 1))) + kil;      // the last slot these lanes use (k_p is a multiple of 2 * NS)
`ifdef SB_SIM
        always @(posedge clk) if (!rst_q && s_any[g] && rel !== (SLW+1)'((s_sl[g] | (k_m ? (SLW+1)'(2 * NS - 1) : (SLW+1)'(NS - 1))) - in_lk)) $display("SB_ERROR t=%0t dmem kil, k_p %0d", $time, k_p);
`endif
        assign s_ok[g] = s_any[g] && ((!rv[g*NS] && !k_md[1]) || rel[SLW]);
    end endgenerate
    always @(*) begin
        st = '0; s_v = |s_ok; gs = '0;
        for (int b = BS - 1; b >= 0; b = b - 1) if (s_ok[b]) st = TS'(b);
        for (int c = 0; c < CH; c = c + 1) gs[c] = s_v && act[c] && is_s[c] && st == TS'(c / NS);
    end
    // chosen in one cycle, served in the next (timing: the address' decoding, the slot, the choice and the memory were one path); the lanes hold their request until the answer
    reg [TS-1:0] sq; reg sq_v; reg [CH-1:0] sq_g; reg [SLW:0] sq_s [BS-1:0];
    always @(posedge clk) begin sq <= st; sq_v <= !rst_q && s_v; sq_g <= rst_q ? '0 : gs; for (int b = 0; b < BS; b = b + 1) sq_s[b] <= s_sl[b]; end
    wire [17:0] s_a = a[sq * NS]; wire s_w = sq_v && !rv[sq * NS]; wire [2:0] s_k = s_a[2:0]; wire [SLW:0] s_s = sq_s[sq];
    // where in its bank: once for every two banks, each from a register sq of its own (equal gates would be made one again): one net to all 32 block RAMs took 10 ns (timing)
    localparam NA = (NS + 1) / 2; reg [TS-1:0] sqa [NA-1:0] /* synthesis syn_preserve = 1 */; wire [SRB:0] s_ra [NA-1:0] /* synthesis syn_keep = 1 */;
    for (genvar n = 0; n < NA; n = n + 1) begin : sra always @(posedge clk) sqa[n] <= st; assign s_ra[n] = {srow(k_m, sq_s[sqa[n]][SLW-1:0]), a[sqa[n] * NS][4:2]}; end
    // ---- the vertex memory's lanes: NB of them a cycle, two a bank, the lowest first
    reg [TB-1:0] vt; reg [NB-1:0] v_v0, v_v1; reg [LB-1:0] v_c0 [0:NB-1], v_c1 [0:NB-1];
    wire [BT-1:0] v_any; wire [17:0] v_a [NB-1:0]; wire [NB-1:0] v_act, v_rd;
    wire [CH-1:0] v_on /* synthesis syn_keep = 1 */; wire [LB-1:0] v_bk [CH-1:0] /* synthesis syn_keep = 1 */;      // a lane wants it, which bank
    for (g = 0; g < CH; g = g + 1) begin : von assign v_on[g] = pre[g] && !ansd[g] && pre[CH+g] && !(CH >= 24 && sq_v); assign v_bk[g] = a[g][16] ? a[g][1 +: LB] : a[g][3 +: LB]; end wire [15:0] v_d [NB-1:0]; wire [LB-1:0] vbank [NB-1:0]; wire [RV:0] vrow [NB-1:0];
    generate for (g = 0; g < BT; g = g + 1) begin : vb assign v_any[g] = |(act[g*NB +: NB] & is_v[g*NB +: NB]); end
    for (g = 0; g < NB; g = g + 1) begin : vl
        wire [17:0] va = a[vt * NB + g];
        assign v_act[g] = v_on[vt * NB + g]; assign v_rd[g] = rv[vt * NB + g]; assign v_d[g] = wd[vt * NB + g];
        assign vbank[g] = v_bk[vt * NB + g];                           // (va[16]: the y table)
        assign vrow[g] = va[16] ? {1'b1, RV'({va[9:1+LB], va[0]})} : {1'b0, RV'({va[12:3+LB], va[2:0]})};
    end endgenerate
    reg [NB-1:0] v_g;
    always @(*) begin
        vt = '0;
        for (int b = BT - 1; b >= 0; b = b - 1) if (v_any[b]) vt = TB'(b);
    end
    // who gets which bank, worked out for every beat, and the beat chosen last (timing: one after the other it was the slowest way in here)
    reg [NB-1:0] vg_ [BT-1:0], v0_ [BT-1:0], v1_ [BT-1:0]; reg [LB-1:0] c0_ [BT-1:0][NB-1:0], c1_ [BT-1:0][NB-1:0];
    for (g = 0; g < BT; g = g + 1) begin : vch if (NB == 8 && VP == 1) begin : k
        // (put together by hand, every net a LUT of four: left alone the lowest first became a chain of eleven)
        for (genvar b = 0; b < 8; b = b + 1) begin : bk
            wire [7:0] m /* synthesis syn_keep = 1 */; for (genvar c = 0; c < 8; c = c + 1) begin : l assign m[c] = v_on[g * 8 + c] && v_bk[g * 8 + c] == 3'(b); end      // who wants this bank
            wire n0 /* synthesis syn_keep = 1 */, n1 /* synthesis syn_keep = 1 */, x1 /* synthesis syn_keep = 1 */, x0 /* synthesis syn_keep = 1 */;
            assign n0 = !(|m[3:0]), n1 = !(|m[7:4]), x1 = m[2] || m[3] || !(m[4] || m[5]), x0 = m[3] || (!m[4] && (m[5] || !m[6]));
            always @(*) begin v0_[g][b] = !(n0 && n1) && !y_blk[b]; v1_[g][b] = 1'b0; c1_[g][b] = '0; c0_[g][b] = {n0, !m[0] && !m[1] && x1, !m[0] && (m[1] || (!m[2] && x0))}; end      // (nobody: 7, which nothing looks at)
        end
        for (genvar c = 0; c < 8; c = c + 1) begin : w      // a lane gets its bank if no lower one wants the same
            wire [7:0] e /* synthesis syn_keep = 1 */, s /* synthesis syn_keep = 1 */; for (genvar d = 0; d < 8; d = d + 1) begin : l
                assign e[d] = d < c && v_bk[g * 8 + c][1:0] == v_bk[g * 8 + d][1:0], s[d] = e[d] && v_bk[g * 8 + c][2] == v_bk[g * 8 + d][2] && v_on[g * 8 + d]; end
            wire s0 /* synthesis syn_keep = 1 */, s1 /* synthesis syn_keep = 1 */; assign s0 = |s[3:0], s1 = |s[7:4];
            always @(*) vg_[g][c] = v_on[g * 8 + c] && !s0 && !s1 && !y_blk[v_bk[g * 8 + c]];
        end
    end else begin : n always @(*) begin
        vg_[g] = '0;
        for (int b = 0; b < NB; b = b + 1) begin
            v0_[g][b] = 1'b0; c0_[g][b] = '0; v1_[g][b] = 1'b0; c1_[g][b] = '0;
            for (int c = 0; c < NB; c = c + 1) if (v_on[g * NB + c] && v_bk[g * NB + c] == LB'(b) && !y_blk[b]) begin
                if (!v0_[g][b]) begin v0_[g][b] = 1'b1; c0_[g][b] = LB'(c); vg_[g][c] = 1'b1; end
                else if (VP > 1 && !v1_[g][b]) begin v1_[g][b] = 1'b1; c1_[g][b] = LB'(c); vg_[g][c] = 1'b1; end
            end
        end
    end end end
    always @(*) begin
        v_g = vg_[vt]; v_v0 = v0_[vt]; v_v1 = v1_[vt]; for (int b = 0; b < NB; b = b + 1) begin v_c0[b] = c0_[vt][b]; v_c1[b] = c1_[vt][b]; end
        for (int c = 0; c < CH; c = c + 1) gv[c] = vg_[c / NB][c % NB] && vt == TB'(c / NB);
    end
    // VQ: chosen in one cycle, served in the next, as in the shared memory (timing). (The y table's write-out has RAMs of its own then: VD)
    localparam VQ = VD;
    reg [TB-1:0] vq_t; reg [CH-1:0] vq_g; reg [NB-1:0] vq_v0, vq_v1, vq_rd; reg [LB-1:0] vq_c0 [0:NB-1], vq_c1 [0:NB-1], vq_b [NB-1:0]; reg [RV:0] vq_w [NB-1:0];
    // a store to the y table (VQ: looked at a cycle later, from registers: timing)
    reg [NB-1:0] vq_c; always @(posedge clk) vq_c <= rst_q ? '0 : v_g;
    wire y_wr = VQ ? |(vq_c & ~vq_rd) && vq_w[0][RV] : |(v_g & ~v_rd) && a[vt * NB][16];
    always @(posedge clk) begin
        vq_t <= vt; vq_g <= rst_q || !VQ ? '0 : gv; vq_v0 <= rst_q ? '0 : v_v0; vq_v1 <= rst_q ? '0 : v_v1; vq_rd <= v_rd;
        for (int b = 0; b < NB; b = b + 1) begin vq_c0[b] <= v_c0[b]; vq_c1[b] <= v_c1[b]; vq_b[b] <= vbank[b]; vq_w[b] <= vrow[b]; end
    end
`ifdef SB_SIM
    always @(posedge clk) if (VQ && !rst_q) for (int b = 0; b < NB; b = b + 1) if (y_use[b] && ((vq_v0[b] && vq_w[vq_c0[b]][RV]) || (vq_v1[b] && vq_w[vq_c1[b]][RV]))) $display("ERROR dmem_mb: the y table is written while it goes out");
`endif
    reg [CH-1:0] q_s, q_v, q_sh /* synthesis syn_preserve = 1 */;      // (q_sh: q_s for the upper halves)
    reg [NB-1:0] q_p; reg [LB-1:0] q_b [NB-1:0]; reg [CH-1:0] q_r;
    wire [CH-1:0] c_rr, c_wr;
    always @(posedge clk) begin
        ansd <= rst_q ? '0 : (gs | sq_g | gv | vq_g);
        q_r <= rv; q_s <= sq_g; q_sh <= sq_g; q_v <= VQ ? vq_g : gv;
        for (int c = 0; c < NB; c = c + 1) begin
            q_b[c] <= VQ ? vq_b[c] : vbank[c]; q_p[c] <= VP > 1 && (VQ ? !(vq_v0[vq_b[c]] && vq_c0[vq_b[c]] == LB'(c)) : !(v_v0[vbank[c]] && v_c0[vbank[c]] == LB'(c)));
        end
    end

    // the y table goes out after the kernel (yph), four words a cycle from four banks
    wire [15:0] va_q [0:NB-1], vb_q [0:NB-1], ya_q [0:NB-1], yb_q [0:NB-1];      // (y: what the y table's write-out reads)
    reg fset;
    reg yph, y_used, y_wq; wire y_us = y_used || y_wq;        // (y_wq: a store to the table a cycle ago; timing)
    reg [9:0] yk, yq;
    reg [2:0] wk [1:0];                         // row being sent by each port
    // what the ports were asked to write, in order: a record (its first slot) or a burst of the y table
    wire [SLW+3:0] wh [1:0]; reg [4:0] wh_w [1:0], wh_r [1:0]; reg y_d1;
    // ---- the shared memory
    // port b: the write-outs first (two records' banks always differ in slot bit 1), then the arrived rows whose bank is free
    reg [SLW-1:0] o_s [1:0]; reg [1:0] o_r [1:0]; reg [SLW-1:0] fs [1:0]; reg [1:0] fk; reg [1:0] ff_any, ff_go;
    wire [127:0] ff_q [1:0];
    wire [SRB-1:0] o_a [1:0], i_a [1:0]; wire [LS-1:0] o_b [1:0], i_b [1:0]; reg [LS-1:0] b_bk [1:0], b_bk2 [1:0]; reg [NS-1:0] o_bm [1:0], i_bm [1:0];     // the banks of a row: two
    wire [1:0] o_p; wire [LS-1:0] i_f [1:0];
    localparam GB = SLW - LS - 1;               // 2 NS slots are a group: of one launch
    reg [(1<<GB)-1:0] gm;                       // of a pairs launch
    reg gm_v, gm_h, gm_d; reg [12:0] gm_p; always @(posedge clk) begin gm_v <= i_go; gm_h <= i_h; gm_d <= i_m; gm_p <= rq_p; end      // (written a cycle after the request, long before its rows come)
    reg [1:0] im_q /* synthesis syn_preserve = 1 */;      // gm of the slot fs, known a cycle ahead (pbm; timing)
    for (genvar s = 0; s < 2; s = s + 1) begin : pba
        wire im = im_q[s];
        wire om = wh[s][SLW+1];                 // the record's slots lie as a pair's
        assign o_a[s] = {srow(om, o_s[s]), o_r[s]}; assign i_a[s] = {srow(im, fs[s]), 1'b0, fk[s]};
        assign o_b[s] = sbank(om, o_s[s]); assign i_b[s] = sbank(im, fs[s]);
        always @(posedge clk) begin b_bk[s] <= o_b[s]; b_bk2[s] <= o_b[s] ^ sfl(om); end
        // (o_p: a write-out waits: its banks are read all the time and are its own until it has gone; whether the memory takes the beat in this cycle came too late for the arrived rows: timing)
        always @(*) begin o_bm[s] = NS'(o_p[s]) << o_b[s] | NS'(o_p[s]) << (o_b[s] ^ sfl(om)); i_bm[s] = NS'(ff_any[s]) << i_b[s] | NS'(ff_any[s]) << (i_b[s] ^ sfl(im)); end
        assign i_f[s] = sfl(im);
    end
    always @(*) begin
        ff_go[0] = ff_any[0] && !(|(i_bm[0] & (o_bm[0] | o_bm[1])));
        ff_go[1] = ff_any[1] && !(|(i_bm[1] & (o_bm[0] | o_bm[1] | i_bm[0])));
    end
    wire [63:0] sa_q [0:NS-1], sb_q [0:NS-1];
    // what the lanes write: the beat's NS lanes first, then the bank's one of them; the half words 0 and 2 get the low word, 1 and 3 the low or the high one (STR.F: always at an even address). One choice for
    // each pair, not one for each of the four (fewer LUTs and wires around these RAMs: they were the chip's most crowded place)
    wire [15:0] sg_l [NS-1:0] /* synthesis syn_keep = 1 */, sg_h [NS-1:0] /* synthesis syn_keep = 1 */;
    for (g = 0; g < NS; g = g + 1) begin : sgw assign sg_l[g] = wd[sq * NS + g]; assign sg_h[g] = wd_hi[sq * NS + g]; end
    generate for (g = 0; g < NS; g = g + 1) begin : smb
        wire [LS-1:0] l = LS'(g) ^ (s_k[2] ? sfl(k_m) : LS'(0));         // the lane that uses this bank now
        localparam G0 = g ^ (1 << (LS - 1)), G1 = g ^ 1;                    // (the three that it can be: g, G1, G0: sfl)
        wire [15:0] wl /* synthesis syn_keep = 1 */, wo /* synthesis syn_keep = 1 */; wire swd = ww[sq * NS];
        assign wl = s_k[2] ? (k_m ? sg_l[G0] : sg_l[G1]) : sg_l[g]; assign wo = swd ? (s_k[2] ? (k_m ? sg_h[G0] : sg_h[G1]) : sg_h[g]) : wl;
        wire we = s_w && sq_g[sq * NS + l];
        wire w0 = ff_go[0] && i_bm[0][g], w1 = ff_go[1] && i_bm[1][g];
        wire h0 = i_b[0] != LS'(g), h1 = i_b[1] != LS'(g);               // the row's upper half is this bank's
        wire [SRB:0] rb = o_bm[0][g] ? {o_a[0], o_b[0] != LS'(g)} : o_bm[1][g] ? {o_a[1], o_b[1] != LS'(g)} : w0 ? {i_a[0], h0} : {i_a[1], h1};
        wire [63:0] db = w0 ? ff_q[0][64 * h0 +: 64] : ff_q[1][64 * h1 +: 64];
        for (genvar h = 0; h < 4; h = h + 1) begin : col
            wire hi = h[0] && swd && s_k[1:0] == 2'(h ^ 1);              // (STR.F at an odd address, which no program may have: nothing)
            smb_ram #(.AB(SRB + 1)) r (.clk(clk), .wa(we && ((s_k[1:0] == 2'(h) && !(swd && s_k[0])) || hi)), .a(s_ra[g / 2]), .da(h[0] ? wo : wl), .qa(sa_q[g][16*h +: 16]),
                .wb(w0 || w1), .b(rb), .db(db[16*h +: 16]), .qb(sb_q[g][16*h +: 16]));
        end
    end endgenerate
    reg [LB-1:0] y_bk;
    wire [127:0] y_d; for (genvar k = 0; k < 4; k = k + 1) begin : yo assign y_d[32*k +: 32] = {yb_q[LB'(y_bk + k)], ya_q[LB'(y_bk + k)]}; end
    assign w_wdata[0] = y_d1 ? y_d : {sb_q[b_bk2[0]], sb_q[b_bk[0]]}; assign w_wdata[1] = {sb_q[b_bk2[1]], sb_q[b_bk[1]]};

    // ---- the vertex memory
    wire [15:0] vq_d [NB-1:0] /* synthesis syn_keep = 1 */; for (g = 0; g < NB; g = g + 1) begin : vqd assign vq_d[g] = wd[vq_t * NB + g]; end      // (the beat's lanes first, as above)
    generate for (g = 0; g < NB; g = g + 1) begin : vmb
        wire [LB-1:0] c0 = VQ ? vq_c0[g] : v_c0[g], c1 = VQ ? vq_c1[g] : v_c1[g];
        if (VD) begin : two
            wire w0 = vq_v0[g] && !vq_rd[c0], w1 = vq_v1[g] && !vq_rd[c1]; localparam YR = 10 - LB; wire [RV:0] r0 = vq_w[c0], r1 = vq_w[c1];
            wire [15:0] d0 = vq_d[c0], d1 = vq_d[c1];
            smb_ram #(.AB(RV)) r (.clk(clk), .wa(w0 && !r0[RV]), .a(r0[RV-1:0]), .da(d0), .qa(va_q[g]), .wb(w1 && !r1[RV]), .b(r1[RV-1:0]), .db(d1), .qb(vb_q[g]));
            // the table's own RAM: the write-out's place whenever no lane is at the table, whether a beat goes or not (timing: y_use asks the memory's ports, far away)
            wire l0 = vq_v0[g] && r0[RV], l1 = vq_v1[g] && r1[RV];
            smb_ram #(.AB(YR)) y (.clk(clk), .wa(w0 && r0[RV]), .a(!l0 ? {yk[8:LB], 1'b0} : r0[YR-1:0]), .da(d0), .qa(ya_q[g]),
                .wb(w1 && r1[RV]), .b(!l1 ? {yk[8:LB], 1'b1} : r1[YR-1:0]), .db(d1), .qb(yb_q[g]));
        end else begin : one
        assign ya_q[g] = va_q[g]; assign yb_q[g] = vb_q[g];
        smb_ram #(.AB(RV + 1)) r (.clk(clk), .wa(v_v0[g] && !v_rd[c0]), .a(y_use[g] ? {1'b1, RV'({yk[8:LB], 1'b0})} : vrow[c0]), .da(v_d[c0]), .qa(va_q[g]),
            .wb(v_v1[g] && !v_rd[c1]), .b(y_use[g] ? {1'b1, RV'({yk[8:LB], 1'b1})} : vrow[c1]), .db(v_d[c1]), .qb(vb_q[g]));
        end
    end endgenerate

    // ---- the cache for the rest
    wire [15:0] c_rd [CH-1:0], c_rh [CH-1:0]; wire c_busy, c_lbusy;
    wire [CH-1:0] c_rv = rv & ~is_s & ~is_v, c_wv = wv & ~rv & ~is_s & ~is_v;
    dcache_sel #(.AHD(AHD), .P2L(P2L), .P2S(P2S), .P4(P4), .BK(BK), .NB(DNB), .NV(DNV), .MA(MA), .NR(NR), .RW(CRW), .CH(CH), .IX(IX), .AW(AW)) cache (.q2(dm_q2), .sl(dm_sl), .w2i(dm_w2), .p2(dm_p2), .hv(dm_hv), .h(dm_h), .nx(dm_nx), .rm(dm_rm), .rm_id(dm_rm_id), .rm_sp(dm_rm_sp), .mbusy(dm_busy), .clk(clk), .reset(rst_q), .inv(inv), .flush(flush), .busy(c_busy), .lbusy(c_lbusy),
        .base(base), .base1(base1), .base2(base2), .base3(base3), .rv(c_rv), .ra(ra), .rr(c_rr), .rd(c_rd), .rd_hi(c_rh),
        .wv(c_wv), .wa(wa), .wd(wd), .ww(ww), .wd_hi(wd_hi), .wr(c_wr), .m_nb(m_nb),
        .m_req(m_req), .m_we(m_we), .m_addr(m_addr), .m_ack(m_ack), .m_wr_next(m_wr_next), .m_wdata(m_wdata), .m_wskip(m_wskip), .m_rd_valid(m_rd_valid), .m_rdata(m_rdata), .m_done(m_done));
    wire [15:0] s_q [NS-1:0], s_qh [NS-1:0], v_q [NB-1:0]; wire [15:0] sr_o [NS-1:0] /* synthesis syn_keep = 1 */, sr_w [NS-1:0] /* synthesis syn_keep = 1 */;
    generate for (g = 0; g < NS; g = g + 1) begin : an
        localparam G0 = g ^ (1 << (LS - 1)), G1 = g ^ 1;
        // (which word: a register of its own in every bank, and for what goes out to every lane; one for all had 256 loads and the wire went round; timing)
        reg [1:0] k /* synthesis syn_preserve = 1 */; reg ko /* synthesis syn_preserve = 1 */, mo /* synthesis syn_preserve = 1 */; always @(posedge clk) begin k <= s_k[1:0]; ko <= s_k[2]; mo <= k_m; end
        assign sr_o[g] = k[1] ? sa_q[g][63:48] : sa_q[g][31:16]; assign sr_w[g] = k[0] ? sr_o[g] : k[1] ? sa_q[g][47:32] : sa_q[g][15:0];      // (the word first, then the bank: fewer wires)
        assign s_q[g] = ko ? (mo ? sr_w[G0] : sr_w[G1]) : sr_w[g]; assign s_qh[g] = ko ? (mo ? sr_o[G0] : sr_o[G1]) : sr_o[g];
    end
    wire [15:0] sv_q [NS-1:0]; reg q_sb; always @(posedge clk) q_sb <= sq_v;
    for (g = 0; g < NS; g = g + 1) begin : ansv wire [15:0] h /* synthesis syn_keep=1 */; assign h = q_sb ? s_q[g] : v_q[g % NB]; assign sv_q[g] = h; end
    for (g = 0; g < NB; g = g + 1) begin : anv
        assign v_q[g] = q_p[g] ? vb_q[q_b[g]] : va_q[q_b[g]];
    end
    for (g = 0; g < CH; g = g + 1) begin : ans
        assign rr[g] = (q_s[g] || q_v[g]) ? q_r[g] : c_rr[g];
        assign wr[g] = (q_s[g] || q_v[g]) ? !q_r[g] : c_wr[g];
        // (24 and 32 lanes: the two memories do not answer in the same cycle, so their words are chosen once a bank, not once a lane)
        if (CH >= 24 && NS == NB) begin : one
            assign rd[g] = (q_s[g] || q_v[g]) ? sv_q[g % NS] : c_rd[g]; assign rd_hi[g] = (q_s[g] || q_v[g]) ? s_qh[g % NS] : c_rh[g];
        end else begin : two
            assign rd[g] = q_s[g] ? s_q[g % NS] : q_v[g] ? v_q[g % NB] : c_rd[g]; assign rd_hi[g] = q_sh[g] ? s_qh[g % NS] : c_rh[g];
        end
    end endgenerate

    // ---- the DMA. rq_p: slots asked for, in_p: filled, wq_p: write-outs asked for, out_p: free again
    // (PAIRS only: a record is of two slots; lists start at 32 n - 8 words, so bursts of 32 words are slots 4 k .. 4 k + 3)
    reg [12:0] rq_p, in_p, wq_p; reg [11:0] op;       // op: pairs of slots free again
    localparam SLOTS = 1 << SLW;
    always @(posedge clk) sm_out <= 3'((13'({op, 1'b0}) - k_p) >> (SLW - 2));
    // word 25 = odd: write it out (a group of 2 NS slots, NS records); 2: only give it back (NS slots)
    reg [(1<<GB)-1:0] fin; reg [(2<<GB)-1:0] rls; reg [1:0] fr_v; reg [SLW-1:0] fr_s;      // (fr: set a cycle after the store, timing)
    reg [NS-1:0] fr_s8, fr_s24; reg [1:0] fr_k;
    always @(*) for (int c = 0; c < NS; c = c + 1) begin
        fr_s8[c] = !sq_g[sq * NS + c] || (wd[sq * NS + c][3] && (SREC >= 3 || wd[sq * NS + c][2])); fr_s24[c] = !sq_g[sq * NS + c] || (|wd[sq * NS + c][3:2]);
    end
    // the launch whose list comes in
    reg i_run; reg [12:0] i_n; reg [MA-1:0] i_ad; reg i_m; reg [1:0] i_md; reg io_eq; reg nx_tk; reg [12:0] nx_p;
    reg i_h, io_h;                              // its pairs have 8 words; all that is on its way is of such ones
    reg [3:0] hf; reg [2:0] hf_w, hf_r, frw;    // the bursts on their way (4 at most): of this kind; rows come in of the first one
    wire fh = SREC != 0 && hf[hf_r[1:0]];
    // im_q: fs goes on with every second row at most, so what comes behind it is looked up while it stays (gm is written long before the slot's rows come)
    for (genvar s = 0; s < 2; s = s + 1) begin : pbm
        reg im_a; wire [SLW-1:0] fa = fs[s] + (fh ? SLW'(2) : (PN > 1 && fs[s][1:0] == 2'd3) ? SLW'(5) : SLW'(1));
        always @(posedge clk) begin im_a <= gm[fa[SLW-1:LS+1]]; im_q[s] <= (ff_go[s] && fk[s]) ? im_a : gm[fs[s][SLW-1:LS+1]]; end
`ifdef SB_SIM
        always @(posedge clk) if (!rst_q && ff_any[s] && im_q[s] != gm[fs[s][SLW-1:LS+1]]) $display("SB_ERROR t=%0t dmem: im_q", $time);
`endif
    end
    wire in_s = (PN > 1) && rq_p[2];                        // the port of the next burst
    reg [12:0] ahead;                           // rq_p - {op, 1'b0}, kept beside them (as i_dq: timing)
    wire op_n = 12'(wq_p[12:1]) != op && snt[op[4:0]];
    // (a group is filled only when all of it is free: the two kinds of launch place its slots differently)
    wire i_fr = rq_p[LS:0] != '0 || ahead <= 13'(SLOTS - ((SREC != 0 && NS < 4) ? 8 : 2 * NS));
    reg [5:0] i_dq;                             // rq_p - in_p, kept beside them (28 + 8 at most; the subtraction was the slowest way in here: timing)
    wire i_go = i_run && !i_md[1] && !r_req[in_s] && i_fr && i_dq <= (io_h ? 6'd24 : 6'(16 * PN - 4));
`ifdef SB_SIM
    always @(posedge clk) if (!rst_q && 13'(i_dq) != 13'(rq_p - in_p)) $display("SB_ERROR t=%0t dmem i_dq %0d, rq_p - in_p %0d", $time, i_dq, 13'(rq_p - in_p));
    always @(posedge clk) if (!rst_q && ahead != 13'(rq_p - {op, 1'b0})) $display("SB_ERROR t=%0t dmem ahead %0d", $time, ahead);
`endif
    wire i_go4 = i_run && i_md[1] && i_fr && io_eq;          // (records of 64 words: the slots are only taken, once all lists have come; PN = 1)
    assign nx_take = nx_new && !nx_tk && !i_run;
    reg [4:0] wo;                               // write-outs asked for and not done
    reg [9:0] y_n; reg [MA-1:0] y_b3; reg fl_d;
    reg [31:0] snt;                             // pairs sent or given back, from op on (low 5 bits)
    // the launch whose slots leave: o_left pairs more, then what its last burst brought too much, then the current launch (o_lag)
    reg o_nz;                                   // o_left is not 0 (timing)
    reg o_lag; reg [11:0] o_left; reg [MA-1:0] o_ad; reg o_m, o_r4; reg [CB:0] ow;      // (ow: which half record of its warp)
    wire [MA-1:0] o_st = !o_r4 ? (o_m ? MA'(32) : MA'(16)) : !(&ow[CB-1:0]) ? MA'(64) : ow[CB] ? MA'(32) : MA'(32 - 64 * (CH - 1));
    wire [SLW-1:0] oi = wq_p[SLW-1:0];
    wire os = (PN > 1) && wq_p[1];                          // the port of the next record
    wire [1:0] o_k;                             // of its group: {8 words, 24}
    reg o_wn; always @(posedge clk) o_wn <= !rst_q && 12'(wq_p[12:1] - op) < 12'd30;       // (from the cycle before, when it was one less at most: timing)
    wire do_gap = !o_nz && o_lag && wq_p != k_p && o_wn;
    wire do_rl = o_nz && o_wn && rls[oi[SLW-1:LS]];
    wire do_wq = o_nz && o_wn && (fin[oi[SLW-1:LS+1]] || (o_r4 && ow[CB])) && !w_req[os] && wo < 5'd12;
    wire do_yq = yph && !w_req[0] && !(do_wq && !os) && wo < 5'd12 && yq < y_n;
    generate if (SREC != 0) begin : gkm
        (* ram_style = "distributed" *) reg [1:0] gk [0:(1<<GB)-1];
        always @(posedge clk) if (fr_v[0]) gk[fr_s[SLW-1:LS+1]] <= fr_k;
        assign o_k = o_m && !o_r4 ? gk[oi[SLW-1:LS+1]] : 2'b00;
    end else begin : ngk assign o_k = 2'b00; end endgenerate
    // arrived rows wait here while port b is taken
    reg [5:0] ff_w [1:0], ff_r [1:0];
    wire [1:0] w_y;                             // the port sends the y table
    for (genvar s = 0; s < 2; s = s + 1) begin : ffs
        for (genvar k = 0; k < 4; k = k + 1) begin : w      // (a word of the row each, with the read pointer ff_r once more: its way out was the longest)
            (* ram_style = "distributed" *) reg [31:0] ff [0:31]; reg [4:0] r /* synthesis syn_preserve = 1 */;
            always @(posedge clk) begin if (rrv[s]) ff[ff_w[s][4:0]] <= r_rdata[s][32*k +: 32]; if (rst_q) r <= '0; else if (ff_go[s]) r <= r + 5'd1; end
            assign ff_q[s][32*k +: 32] = ff[r];
`ifdef SB_SIM
            always @(posedge clk) if (!rst_q && r != ff_r[s][4:0]) $display("SB_ERROR t=%0t dmem: ff_r", $time);
`endif
        end
        reg [SLW+3:0] wq [0:15];
        // (= ff_w != ff_r, from a register: timing)
        always @(posedge clk) ff_any[s] <= !rst_q && (rrv[s] || (ff_w[s] != ff_r[s] && !(ff_go[s] && ff_w[s] == 6'(ff_r[s] + 6'd1))));
`ifdef SB_SIM
        always @(posedge clk) if (!rst_q && ff_any[s] != (ff_w[s] != ff_r[s])) $display("SB_ERROR t=%0t dmem: ff_any", $time);
`endif
        wire wq_y = (s == 0) && do_yq;
        always @(posedge clk) if (wq_y || (do_wq && os == s[0])) wq[wh_w[s][3:0]] <= wq_y ? {4'b0011, SLW'(0)} : {o_k, o_m, 1'b0, oi};
        reg [SLW+3:0] wh_q; assign wh[s] = wh_q; assign w_y[s] = wh[s][SLW];      // (= wq[wh_r], from registers: timing)
        // (wnz: wh_w != wh_r, from a register: timing)
        reg wnz; assign o_p[s] = wnz && !w_y[s]; wire wpop = wnx[s] && wk[s] == (w_y[s] || wh[s][SLW+3] ? 3'd1 : wh[s][SLW+2] ? 3'd5 : {wh[s][SLW+1], 2'd3});
        wire wq_in = wq_y || (do_wq && os == s[0]); wire [3:0] wh_r1 = wh_r[s][3:0] + 4'd1;
        always @(posedge clk) if (wq_in && (wpop ? wh_w[s][3:0] == wh_r1 : wh_w[s] == wh_r[s])) wh_q <= wq_y ? {4'b0011, SLW'(0)} : {o_k, o_m, 1'b0, oi}; else if (wpop) wh_q <= wq[wh_r1];
`ifdef SB_SIM
        always @(posedge clk) if (!rst_q && wh_w[s] != wh_r[s] && wh_q != wq[wh_r[s][3:0]]) $display("SB_ERROR t=%0t dmem: wh_q", $time);
`endif
        always @(posedge clk) wnz <= !rst_q && (wq_y || (do_wq && os == s[0]) || (wh_w[s] != wh_r[s] && !(wpop && wh_w[s] == 5'(wh_r[s] + 5'd1))));
`ifdef SB_SIM
        always @(posedge clk) if (!rst_q && wnz != (wh_w[s] != wh_r[s])) $display("SB_ERROR t=%0t dmem: wnz", $time);
`endif
`ifdef SB_SIM
        always @(posedge clk) if (!rst_q && wnx[s] && !w_y[s] && (!o_p[s] || (s == 1 && |(o_bm[0] & o_bm[1])))) $display("SB_ERROR t=%0t dmem: a beat goes that was not read", $time);
`endif
        always @(*) begin o_s[s] = {wh[s][SLW-1:1], wh[s][SLW+1] ? wk[s][2] : wk[s][1]}; o_r[s] = {(wh[s][SLW+1] && wk[s][1]) || wh[s][SLW+3], wk[s][0]}; end      // (a vertex: half of its slot)
    end
    wire y_take = wnx[0] && w_y[0];            // (y_blk: only while something is in the queue: what lay in an empty one would hold the banks for ever)
`ifdef SB_SIM
    integer n_yt = 0, n_yb = 0, n_ys = 0; always @(posedge clk) if (!rst_q) begin
        if (VD == 0 && |(y_use & ~y_blk)) $display("SB_ERROR t=%0t dmem y_use without y_blk", $time);
        if (VD != 0 && y_take && y_wr) $display("SB_ERROR t=%0t dmem: a store to the y table while it goes out", $time);      // (the table's RAMs are its own: nothing else has to wait)
        if (y_take) n_yt <= n_yt + 1; if ((|y_blk) && !y_take) n_yb <= n_yb + 1; if (w_y[0] && wh_w[0] == wh_r[0]) n_ys <= n_ys + 1;
    end
    final $display("DT y table: beats %0d, held without a beat %0d, old entry in an empty queue %0d", n_yt, n_yb, n_ys);
`endif
    for (genvar b = 0; b < NB; b = b + 1) begin : yu assign y_blk[b] = VD == 0 && wh_w[0] != wh_r[0] && w_y[0] && ((yk[LB-1:0] ^ LB'(b)) >> 2) == '0; assign y_use[b] = y_take && ((yk[LB-1:0] ^ LB'(b)) >> 2) == '0; end
    reg [31:0] got;                             // slots filled, from in_p on (low 5 bits)
    reg [2:0] in_c;                             // so many of them follow in_p without a gap
    reg [2:0] in_cq; reg [4:0] in_pq;           // in_c and in_p of the cycle before: those marks go now (timing; nobody looks at them in between: in_p is past them, and their slots are not filled again so soon)
`ifdef SB_SIM
    always @(posedge clk) if (!rst_q) for (int i = 0; i < 4; i = i + 1) for (int j = 0; j < 4; j = j + 1) if (3'(i) < in_cq && 5'(in_pq + 5'(i)) == 5'(in_p[4:0] + 5'(j))) $display("SB_ERROR t=%0t dmem got: a mark that goes is looked at", $time);
`endif
    always @(*) begin
        in_c = 3'd0;
        for (int i = 3; i >= 0; i = i - 1) in_c = got[5'(in_p[4:0] + 5'(i))] ? in_c + 3'd1 : 3'd0;
    end
    reg [2:0] w_h [1:0]; assign w_nb[0] = 6'(w_h[0]); assign w_nb[1] = 6'(w_h[1]);
    wire [2:0] o_nb = !o_m ? 3'd2 : o_k[1] ? 3'd1 : o_k[0] ? 3'd3 : 3'd4;
    always @(posedge clk) begin y_bk <= yk[LB-1:0]; y_d1 <= w_y[0]; end
    assign l_ok = !c_lbusy && !o_lag && !fset && !flush && !l_go; assign l_ybusy = y_us || yph || (VQ && (|vq_c));
    always @(posedge clk) begin
        in_d <= in_p[SLW:0];
        if (rst_q) begin
            rq_p <= '0; in_p <= '0; i_dq <= '0; ahead <= '0; wq_p <= '0; op <= '0; r_req <= 2'b00; w_req <= 2'b00; fk <= 2'b00; got <= '0; in_cq <= 3'd0; snt <= '0;
            fl_d <= 1'b0; fin <= '0; rls <= '0; fr_v <= 2'b00; wo <= '0; yph <= 1'b0; y_used <= 1'b0; y_wq <= 1'b0; yk <= '0; yq <= '0; i_run <= 1'b0; nx_tk <= 1'b0; nx_p <= '0; k_p <= '0; k_md <= 2'b00; o_lag <= 1'b0; o_left <= '0; o_nz <= 1'b0; io_h <= 1'b0; hf_w <= '0; hf_r <= '0; frw <= '0;
            for (int s = 0; s < 2; s = s + 1) begin ff_w[s] <= '0; ff_r[s] <= '0; wk[s] <= '0; fs[s] <= SLW'(4 * s); wh_w[s] <= '0; wh_r[s] <= '0; end
        end else begin
            // lists: the next launch's follows as soon as the last one's is asked for
            for (int s = 0; s < 2; s = s + 1) if (r_req[s] && r_ack[s]) r_req[s] <= 1'b0;
            if (nx_take) begin i_run <= nx_ent != 13'd0; i_n <= nx_ent; i_ad <= nx_b1 + MA'(8); nx_p <= rq_p; i_m <= nx_pr && !nx_md[0]; i_md <= nx_md; nx_tk <= 1'b1; i_h <= SREC != 0 && nx_h; end
            io_h <= SREC != 0 && i_run && i_h && !nx_take && 13'(in_p - nx_p) < 13'd4096;
            if (i_go) begin
                r_req[in_s] <= 1'b1; r_addr[in_s] <= i_ad; r_nb[in_s] <= 6'd4; rq_p <= rq_p + (i_h ? 13'd8 : 13'd4); i_ad <= i_ad + MA'(32); i_n <= i_n - (i_h ? 13'd8 : 13'd4);
                if (i_n <= (i_h ? 13'd8 : 13'd4)) i_run <= 1'b0;
                hf[hf_w[1:0]] <= i_h; hf_w <= hf_w + 3'd1;
            end
            if (gm_v) begin gm[gm_p[SLW-1:LS+1]] <= gm_d; if (gm_h) gm[GB'((gm_p + 13'd4) >> (LS + 1))] <= gm_d; end
            io_eq <= in_p == rq_p;
            if (i_go4) begin rq_p <= rq_p + 13'd4; i_n <= i_n - 13'd4; if (i_n <= 13'd4) i_run <= 1'b0; end
            if (l_go) begin k_p <= nx_p; k_m <= i_m; k_md <= i_md; nx_tk <= 1'b0; o_lag <= 1'b1; end
            for (int i = 0; i < 4; i = i + 1) if (3'(i) < in_cq) got[5'(in_pq + 5'(i))] <= 1'b0;
            in_cq <= in_c; in_pq <= in_p[4:0];
            in_p <= in_p + (i_go4 ? 13'd4 : 13'(in_c));
            ahead <= ahead + (i_go ? (i_h ? 13'd8 : 13'd4) : i_go4 ? 13'd4 : 13'd0) - (op_n ? 13'd2 : 13'd0);
            i_dq <= i_dq + (i_go ? (i_h ? 6'd8 : 6'd4) : 6'd0) - (i_go4 ? 6'd0 : 6'(in_c));      // (i_go4: both go on by 4)
            for (int s = 0; s < 2; s = s + 1) begin
                if (rrv[s]) ff_w[s] <= ff_w[s] + 6'd1;
                if (ff_go[s]) begin
                    ff_r[s] <= ff_r[s] + 6'd1; fk[s] <= !fk[s];
                    if (fk[s]) begin got[fs[s][4:0]] <= 1'b1; fs[s] <= fs[s] + (fh ? SLW'(2) : (PN > 1 && fs[s][1:0] == 2'd3) ? SLW'(5) : SLW'(1)); if (fh) got[fs[s][4:0] + 5'd1] <= 1'b1; end
                    if (s == 0) begin frw <= frw + 3'd1; if (&frw) hf_r <= hf_r + 3'd1; end
                end
            end
            if (i_go4) fs[0] <= fs[0] + SLW'(4);
            // finished slots, in order
            // (a pair of triangles is finished by its first slot's word 25, the kernel's last store; the second slot's comes before it)
            fr_v <= (k_md != 2'b00) ? {1'b0, s_w && s_a[4:0] == 5'd24 && ww[sq * NS] && wd_hi[sq * NS][0] && (k_md[0] ? s_s[LS] : !s_s[0] && !s_a[CB+6])}
                                    : {2{s_w && s_a[4:0] == 5'd25 && !s_s[0]}} & {wd[sq * NS][1] && !wd[sq * NS][0], wd[sq * NS][0]}; fr_s <= s_s[SLW-1:0];
            fr_k <= {&fr_s8, &fr_s24} & {2{SREC != 0 && k_md == 2'b00 && k_m}};
            if (fr_v[0]) fin[fr_s[SLW-1:LS+1]] <= 1'b1;
            if (fr_v[1]) rls[fr_s[SLW-1:LS]] <= 1'b1;
            for (int s = 0; s < 2; s = s + 1) if (w_req[s] && w_ack[s]) w_req[s] <= 1'b0;
            if (do_gap || do_rl || do_wq) wq_p <= wq_p + 13'd2;
            if (do_gap || do_rl) snt[wq_p[5:1]] <= 1'b1;
            if (do_rl && (&(oi | ~SLW'(NS - 2)))) rls[oi[SLW-1:LS]] <= 1'b0;        // (a kernel releases or writes out, not both)
            if (do_wq) begin if (&oi[LS:1]) fin[oi[SLW-1:LS+1]] <= 1'b0; w_req[os] <= 1'b1; w_addr[os] <= o_ad | {17'd0, o_k[1], 3'd0}; w_h[os] <= o_nb; end
            if (do_rl || do_wq) begin o_left <= o_left - 12'd1; o_nz <= o_left != 12'd1; o_ad <= o_ad + o_st; ow <= ow + 1'b1; end
            if (o_lag && !l_go && !o_nz && wq_p == k_p) begin o_lag <= 1'b0; o_left <= n_ent[12:1]; o_nz <= n_ent[12:1] != 12'd0; o_ad <= base2; o_m <= k_m; o_r4 <= k_md[1]; ow <= '0; end
            if (op_n) begin snt[op[4:0]] <= 1'b0; op <= op + 12'd1; end
            // the y table, when its kernel is done
            y_wq <= y_wr; if (y_wq) y_used <= 1'b1;
            // (yph: the last kernel's table is still going out; this one, short, has none, or it would not have been started)
            fl_d <= flush;                       // (a cycle later: a store of the flush's own cycle is in y_used by then; timing)
            if (fl_d && y_us && !yph) begin yph <= 1'b1; y_n <= n_ent[10:1]; y_b3 <= base3 + MA'('h4000); yk <= '0; yq <= '0; end
            if (do_yq) begin w_req[0] <= 1'b1; w_h[0] <= 3'd1; w_addr[0] <= y_b3 + MA'(yq); yq <= yq + 10'd8; end
            if (y_take) yk <= yk + 10'd4;
            if (yph && yk >= y_n) begin yph <= 1'b0; y_used <= 1'b0; end
            for (int s = 0; s < 2; s = s + 1) begin
                if (((s == 0) && do_yq) || (do_wq && os == s[0])) wh_w[s] <= wh_w[s] + 5'd1;
                if (wnx[s]) begin
                    if (wk[s] == (w_y[s] || wh[s][SLW+3] ? 3'd1 : wh[s][SLW+2] ? 3'd5 : {wh[s][SLW+1], 2'd3})) begin wk[s] <= '0; wh_r[s] <= wh_r[s] + 5'd1; if (!w_y[s]) snt[wh[s][5:1]] <= 1'b1; end
                    else wk[s] <= wk[s] + 3'd1;
                end
            end
            wo <= wo + 5'(do_yq) + 5'(do_wq) - 5'(wdn[0]) - 5'(wdn[1]);
        end
    end
`ifdef TINYGPU_STATS
    always @(posedge clk) if (!rst_q) begin
        if (nx_take && nx_ent != 13'd0 && !nx_md[1] && nx_b1[4:3] != 2'd3) $display("ERROR dmem_mb: list not at 32 n - 8 words");
        if (l_go && !nx_tk) $display("ERROR dmem_mb: launch without its list");
        if (nx_take && rq_p[LS:0] != '0) $display("ERROR dmem_mb: a launch's first slot is %0d", rq_p);
        // the lanes keep to the pattern
        if (sq_v) for (int c = 0; c < NS; c = c + 1) if (sq_g[sq * NS + c]) begin
            if (!sq_g[sq * NS] || a[sq * NS + c][4:0] != s_a[4:0] || rv[sq * NS + c] != rv[sq * NS] || (SLW+1)'(a[sq * NS + c][5 +: SLW + 1] - s_a[5 +: SLW + 1]) != (SLW+1)'(k_m ? 2 * c : c))
                $display("ERROR dmem_mb: lane %0d address %h, the first lane's %h", sq * NS + c, a[sq * NS + c], s_a);
            if (s_w && k_md == 2'b00 && s_a[4:0] == 5'd25 && !s_s[0] && wd[sq * NS + c][1:0] != wd[sq * NS][1:0] && !(wd[sq * NS + c][0] && wd[sq * NS][0])) $display("ERROR dmem_mb: word 25 differs");
        end
    end
`endif
    always @(posedge clk) fset <= s_w && s_a[4:1] == 4'd12;
    wire bz = c_busy || fset || o_lag || l_go || o_nz || wo != 5'd0 || (|w_req) || y_us || (VQ && (|vq_c)) || yph || flush;
    assign busy = bz || s_w, idle_l = !bz;

`ifdef TINYGPU_STATS
    (* keep *) reg n_cwv, n_swv;
    always @(posedge clk) begin n_cwv <= |(act & ~is_v & ~is_s); n_swv <= |(s_any & ~s_ok); end
    // (the names the testbench prints)
    (* keep *) reg [31:0] n_acc, n_miss, n_wb, n_busy, n_cfill, n_cwb, n_ml0, n_ml1, n_ml2, n_ml3, n_ms0, n_ms1, n_ms2, n_ms3; (* keep *) reg [7:0] n_ahead; (* keep *) reg [14:0] n_stuck;
    (* keep *) reg [31:0] n_req, n_ans, n_swait, n_sconf, n_vconf, n_cw;     // cycles with a lane asking; lanes answered; lanes waiting for a slot; for a bank; for the cache
    reg [31:0] h_acc;
    always @(posedge clk) begin
        n_miss <= 0; n_wb <= 0; n_busy <= 0; n_cfill <= 0; n_cwb <= 0; n_ml0 <= 0; n_ml1 <= 0; n_ml2 <= 0; n_ml3 <= 0; n_ms0 <= 0; n_ms1 <= 0; n_ms2 <= 0; n_ms3 <= 0; n_ahead <= 0;
        if (rst_q) begin n_acc <= 0; n_stuck <= 0; n_req <= 0; n_ans <= 0; n_swait <= 0; n_sconf <= 0; n_vconf <= 0; n_cw <= 0; end
        else begin
            n_acc <= n_acc + $countones(gs | gv);
            if (|act) n_req <= n_req + 1;
            if (|(s_any & ~s_ok)) n_swait <= n_swait + 1;
            if (|(act & is_s & ~gs) && s_v) n_sconf <= n_sconf + 1;
            if (|(act & is_v & ~gv)) n_vconf <= n_vconf + 1;
            if (|(act & ~is_v & ~is_s)) n_cw <= n_cw + 1;
            n_stuck <= (|act) && !(|(gs | gv)) && !(|c_rr) && !(|c_wr) ? (&n_stuck ? n_stuck : n_stuck + 15'd1) : 15'd0;
            if (n_stuck == 15'd20000) $display("ERROR dmem_mb: deadlock, in %0d out %0d n_ent %0d rq %0d", in_p, {op, 1'b0}, n_ent, rq_p);
        end
    end
`endif
endmodule

// a true dual-port block RAM of 16-bit words
module smb_ram #(parameter AB = 9) (
    input wire clk,
    input wire wa, input wire [AB-1:0] a, input wire [15:0] da, output reg [15:0] qa,
    input wire wb, input wire [AB-1:0] b, input wire [15:0] db, output reg [15:0] qb
);
    (* ram_style = "block", no_rw_check *) reg [15:0] m [0:(1 << AB)-1];
    always @(posedge clk) begin
        if (wa) m[a] <= da;
        qa <= m[a];
    end
    always @(posedge clk) begin
        if (wb) m[b] <= db;
        qb <= m[b];
    end
endmodule
