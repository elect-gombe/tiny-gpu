`default_nettype none
// SD card host: 1 or 4 data lines, card clock 390 kHz, 12.5, 25 or 50 MHz ("high speed", 3.3 V), made from ck (100 MHz). Registers: dma/regs.md; both sides' interfaces: dma/iface.md.
// > On ck: pin registers, shifters, CRCs, bit counters. On clk: registers, the buffer's CPU / DMA side, the interrupt.
// > The card's clock always runs while the unit is on; it stops (low) only when a stream read has no free block left in the buffer. A write never stops it: a block starts when all of it is here.
// > Everything the unit sends changes when the card's clock falls (10 ns of setup and of hold at 50 MHz).
// > What the card sends is taken CTRL[8:4] x 5 ns after the card's clock rises at the pin. Each rising edge gives one strobe, delayed by that much, so the clock may stop anywhere.
// > Buffer: two simple dual-port block RAMs of 512 x 32 (one a direction, each one write port and one registered read port), used as rings of 4 blocks.
//   Blocks cross between the clocks as toggles, one a block: a block that was read is handed on only after its CRC was right, so the DMA never gets a wrong word.
// CTRL also has bit 9 (give up the data part or the busy wait, clears itself) and bit 10 (test: the card's clock stops for 320 ns in every 640; for finding the sampling time)

// Two registers into another clock; each bit by itself, so what crosses is a toggle, a level, or stays still for long
module sd_sync #(parameter W = 1) (input wire c, input wire [W-1:0] d, output reg [W-1:0] q);
    reg [W-1:0] m;
`ifdef SD_JIT
    // simulation: a bit that changes may be seen a cycle late, each bit by itself
    reg [W-1:0] late; reg [W-1:0] r;
    always @(posedge c) begin
        r = W'($urandom);
        for (int i = 0; i < W; i = i + 1) if (d[i] != m[i] && !late[i] && r[i]) late[i] <= 1'b1; else begin m[i] <= d[i]; late[i] <= 1'b0; end
        q <= m;
    end
`else
    always @(posedge c) begin m <= d; q <= m; end
`endif
endmodule

// The pin registers. Out: two registers, then the pin changes at the third rising edge (ODDR; the model and the plain registers do the same).
// DDRO = 1: Gowin's ODDR, whose output can only go straight to the pin's buffer (UG304: Q0 to OBUF / IOBUF). DDRO = 0: plain registers, whose outputs may pass a LUT (a selection behind this unit).
// In: IDDR; q0 is what the pin had at a rising edge, q1 at the falling edge after it, both here after the third rising edge
module sd_pins #(parameter DDRO = 1) (
    input wire ck, input wire [5:0] o, output wire [5:0] po, input wire [1:0] oe, output reg [1:0] poe, input wire [4:0] pi, output wire [4:0] q0, output wire [4:0] q1
);
    reg [1:0] e1, e2; always @(posedge ck) begin e1 <= oe; e2 <= e1; poe <= e2; end
    generate if (DDRO == 0) begin : plain
        reg [5:0] o1, o2, o3; always @(posedge ck) begin o1 <= o; o2 <= o1; o3 <= o2; end
        assign po = o3;
    end else begin : ddr
        for (genvar i = 0; i < 6; i = i + 1) begin : b
`ifndef VERILATOR
            wire nc; ODDR u (.Q0(po[i]), .Q1(nc), .D0(o[i]), .D1(o[i]), .TX(1'b0), .CLK(ck));
`else
            reg o1, o2, o3; always @(posedge ck) begin o1 <= o[i]; o2 <= o1; o3 <= o2; end
            assign po[i] = o3;
`endif
        end
    end endgenerate
    for (genvar i = 0; i < 5; i = i + 1) begin : in
`ifndef VERILATOR
        IDDR u (.Q0(q0[i]), .Q1(q1[i]), .D(pi[i]), .CLK(ck));
`else
        reg p1, p2, p3, n1, n2, n3;
        always @(posedge ck) begin p1 <= pi[i]; p2 <= p1; p3 <= p2; n2 <= n1; n3 <= n2; end
        always @(negedge ck) n1 <= pi[i];
        assign q0[i] = p3;
        assign q1[i] = n3;
`endif
    end
endmodule

module sd_host #(
    parameter DDRO = 1,         // see sd_pins
    parameter TB = 16,          // the time limits count in 2^TB ck (655 us); at least 6
    parameter RT = 382,         // a block to read must begin within RT of these (250 ms)
    parameter WT = 1526         // busy after a written block or a command: at most WT (1.0 s); both below 2048
) (
    input wire clk, input wire rst, input wire ck, input wire crst,
    input wire r_we, input wire r_re, input wire [11:2] r_a, input wire [31:0] r_d, output reg [31:0] r_q, output reg r_ack, output reg irq,
    output reg rx_v, output reg [31:0] rx_d, input wire rx_r, input wire tx_v, input wire [31:0] tx_d, output reg tx_r, output reg sd_err,
    output wire on,
    output wire sd_ck_o, input wire cmd_i, output wire cmd_o, output wire cmd_oe, input wire [3:0] dat_i, output wire [3:0] dat_o, output wire dat_oe
);
    function automatic [6:0] crc7(input [6:0] c, input b); reg f; begin f = c[6] ^ b; crc7 = {c[5:3], c[2] ^ f, c[1:0], f}; end endfunction
    // f: the bit that goes in; the CRC's own 16 bits leave by bit 15
    function automatic [15:0] crc16(input [15:0] c, input f); crc16 = {c[14:12], c[11] ^ f, c[10:5], c[4] ^ f, c[3:0], f}; endfunction

    // ======== clk: registers
    reg [9:0] ctrl;                                     // {test, sampling time, 4 lines, clock, on}
    reg [31:0] arg, cmd;                                // still while a command runs: ck reads them
    reg cb, db, cd;                                     // the command, a data part is running; the last command has data
    reg [5:2] st; reg s7;                               // STAT 5:2 and 7
    reg v1, v2, nz, big;                                // a new CMD is looked at
    reg stt = 1'b0;                                     // toggles to ck: start, give up (never reset, so that a reset is no event)
    reg gvt = 1'b0;
    reg tbt = 1'b0;                                     // a whole block to write is in the buffer
    reg rft = 1'b0;                                     // a block that was read has left the buffer
    reg run, gu, gq;                                    // the data part was handed to ck; it is to be given up; ck must still be told
    reg strm, dwr; reg [1:0] bln;                       // the data part's own copy: to / from the DMA, a write, block length
    assign on = ctrl[0];
    wire rw = r_we && !r_a[11] && !r_a[4];
    wire wct = rw && r_a[3:2] == 2'd0;
    wire wst = rw && r_a[3:2] == 2'd3;
    wire dnew = r_d[10:9] != 2'd0;
    wire cwr = rw && r_a[3:2] == 2'd2 && !cb && !(dnew && db);      // else the write is ignored: something of the kind still runs
    wire hd = cmd[10:9] != 2'd0;
    wire [6:0] lm = bln == 2'd0 ? 7'd127 : bln == 2'd1 ? 7'd15 : bln == 2'd2 ? 7'd1 : 7'd0;      // words of a block - 1
    wire bad = v2 && (!on || (hd && (!nz || (big && !cmd[11]) || (&cmd[10:9]))));
    wire go = v2 && !bad;
    // from ck
    wire cdt_s, ddt_s, rbt_s, tft_s, ryt_s, d0_s; wire [5:0] es;    // es: {given up, no data, data CRC, busy time-out, answer CRC, no answer}
    reg cd3, dd3, rb3, tf3, ry3, cdev, ddev, ryev;
    wire rbev = rbt_s ^ rb3;
    wire tfev = tft_s ^ tf3;
    reg dds, abd;                                       // ck has finished the data part; gave it up for a CMD12
    reg [2:0] rbn; reg f0, f1;                          // blocks read and not yet handed on; a word is on its way out of the RAM
    wire dry = rbn == 3'd0 && !f0 && !f1 && !rx_v;
    // the data part is over: ck is done, so is the command itself, and the DMA has all words (after an error or when given up they are dropped)
    wire fin = db && run && dds && !(cb && cd) && !cdev && (dwr || !strm || dry || sd_err || gu || abd);
    always @(posedge clk) begin
        cd3 <= cdt_s; dd3 <= ddt_s; rb3 <= rbt_s; tf3 <= tft_s; ry3 <= ryt_s;
        cdev <= cdt_s ^ cd3; ddev <= ddt_s ^ dd3; ryev <= ryt_s ^ ry3;           // a cycle later: the error bits that left together with the toggle are here
        irq <= fin || (cdev && cb && !cd) || bad; sd_err <= (|st) || s7;
        if (wct) ctrl <= {r_d[10], r_d[8:0]};
        if (rw && r_a[3:2] == 2'd1) arg <= r_d;
        v1 <= cwr; v2 <= v1; nz <= |cmd[31:16];
        case (cmd[13:12])                                              // more than 2 KB
            2'd0: big <= (|cmd[31:19]) || (cmd[18] && (|cmd[17:16]));
            2'd1: big <= (|cmd[31:22]) || (cmd[21] && (|cmd[20:16]));
            2'd2: big <= (|cmd[31:25]) || (cmd[24] && (|cmd[23:16]));
            default: big <= (|cmd[31:26]) || (cmd[25] && (|cmd[24:16]));
        endcase
        if (wst) begin st <= '0; s7 <= 1'b0; end
        if (cdev && cb) begin cb <= 1'b0; st[3:2] <= st[3:2] | es[1:0]; st[5] <= st[5] | es[2]; end
        if (ddev && db) begin dds <= 1'b1; abd <= es[5]; st[5:4] <= st[5:4] | es[4:3]; end
        if (gq && !v1 && !v2) begin gvt <= !gvt; gq <= 1'b0; end       // (after the start)
        if (wct && r_d[9]) begin gu <= db; gq <= db || cb; end
        if (fin) begin db <= 1'b0; run <= 1'b0; gu <= 1'b0; end
        if (cwr) begin
            cmd <= r_d; cb <= 1'b1; st <= '0; s7 <= 1'b0; cd <= dnew;
            if (dnew) begin db <= 1'b1; dds <= 1'b0; abd <= 1'b0; gu <= 1'b0; strm <= r_d[11]; dwr <= r_d[10]; bln <= r_d[13:12]; end
        end
        if (go) begin stt <= !stt; if (hd) run <= 1'b1; end
        if (!on || bad) begin cb <= 1'b0; gq <= 1'b0; if (!on || hd) begin db <= 1'b0; run <= 1'b0; gu <= 1'b0; end end
        if (bad) s7 <= 1'b1;
        if (rst) begin ctrl <= '0; cb <= 1'b0; db <= 1'b0; run <= 1'b0; st <= '0; s7 <= 1'b0; v1 <= 1'b0; v2 <= 1'b0; gu <= 1'b0; gq <= 1'b0; irq <= 1'b0; sd_err <= 1'b0; end
    end

    // the answer comes a byte at a time. 48 bits: RESP0 is its 32 bits, RESP1[7:0] its first byte; 136 bits: all 128, the CRC in RESP0[7:0]
    reg [127:0] resp; reg [7:0] ryb;
    always @(posedge clk) if (ryev) resp <= {resp[119:0], ryb};

    // ======== the buffer
    // read from the card: ck writes, clk reads
    (* ram_style = "block", no_rw_check *) reg [31:0] rbuf [0:511];
    reg [31:0] rq; reg [8:0] ra, rp; reg p1, p2; reg [11:2] a1;
    wire rlast = &(rp[6:0] | ~lm);
    wire fgo = run && strm && !dwr && rbn != 3'd0 && !rx_v && !f0 && !f1 && !r_re;
    always @(posedge clk) rq <= rbuf[ra];
    always @(posedge clk) begin
        ra <= r_re ? r_a[10:2] : rp; f0 <= fgo; f1 <= f0;
        if (rx_r) rx_v <= 1'b0;
        if (f1) begin rx_d <= rq; rx_v <= 1'b1; rp <= rp + 1'b1; if (rlast) rft <= !rft; end
        rbn <= rbn + 3'(rbev) - 3'(f1 && rlast);
        if (fin || !run) begin rx_v <= 1'b0; f0 <= 1'b0; f1 <= 1'b0; rbn <= '0; rp <= '0; end
        // the CPU's reads: address, RAM, r_q
        if (r_re) a1 <= r_a;
        p1 <= r_re; p2 <= p1; r_ack <= p2 || r_we;
        r_q <= a1[11] ? rq : a1[4] ? resp[32*a1[3:2] +: 32] : a1[3:2] == 2'd0 ? {21'd0, ctrl[9], 1'b0, ctrl[8:0]} : a1[3:2] == 2'd3 ? {24'd0, s7, !d0_s, st, db, cb} : 32'd0;
        if (rst) begin p1 <= 1'b0; p2 <= 1'b0; r_ack <= 1'b0; end
    end
    // written to the card: clk writes, ck reads
    (* ram_style = "block", no_rw_check *) reg [31:0] tbuf [0:511];
    reg [31:0] twd; reg [8:0] twa, wp; reg twe, tl; reg [2:0] ubn;            // ubn: whole blocks that ck has not finished
    wire acc = tx_v && tx_r;
    wire tlast = acc && (&(wp[6:0] | ~lm));
    always @(posedge clk) if (twe) tbuf[twa] <= twd;
    always @(posedge clk) begin
        twe <= acc || (r_we && r_a[11] && !tx_r); twa <= tx_r ? wp : r_a[10:2]; twd <= tx_r ? tx_d : r_d;
        tl <= tlast; if (tl) tbt <= !tbt;                                // together with the RAM's write
        if (acc) wp <= wp + 1'b1;
        ubn <= ubn + 3'(tlast) - 3'(tfev);
        tx_r <= run && strm && dwr && !dds && !gu && !ubn[2] && !acc;
        if (!run) begin wp <= '0; ubn <= '0; end
        if (rst) begin tx_r <= 1'b0; tl <= 1'b0; twe <= 1'b0; end
    end

    // ======== ck
    wire [9:0] cf; sd_sync #(10) u_cf (.c(ck), .d(ctrl), .q(cf));
    wire stt_s, gvt_s, tbt_s, rft_s;
    sd_sync #(4) u_t (.c(ck), .d({stt, gvt, tbt, rft}), .q({stt_s, gvt_s, tbt_s, rft_s}));
    reg crs; always @(posedge ck) crs <= crst || !cf[0];
    reg st3, gv3, gv4, gv5, tb3, rf3, sev, a12; reg [31:0] mc, ma;           // mc, ma: CMD and ARG, still since before the start came
    wire gev = gv4 ^ gv5;                               // (later than a start that left just before it)
    wire tbev = tbt_s ^ tb3;
    wire rfev = rft_s ^ rf3;
    always @(posedge ck) begin st3 <= stt_s; sev <= stt_s ^ st3; gv3 <= gvt_s; gv4 <= gv3; gv5 <= gv4; tb3 <= tbt_s; rf3 <= rft_s; mc <= cmd; ma <= arg; a12 <= mc[5:0] == 6'd12; end
    wire md = mc[10:9] != 2'd0;
    wire w4 = cf[3];

    // ---- the card's clock: cn counts c0 .. 7 in each period. tk: one cycle a period, at its end the clock falls and what is sent changes; rka: a cycle before the clock rises
    reg [TB-1:0] ps; reg ptk; reg [2:0] cn; reg [1:0] sel; reg en, tke, tk, sa, sb, rka, hold;
    wire [2:0] c0 = {sel[1], &sel, 1'b0};
    wire cm = (&sel) ? cn[0] : sel[1] ? cn[1] : cn[2];
    wire adv = en && !(cn == c0 && hold);
    always @(posedge ck) begin
        ps <= ps + 1'b1; ptk <= &ps; en <= sel != 2'd0 || (&ps[4:0]);
        if (adv) cn <= (&cn) ? c0 : cn + 1'b1;
        tke <= adv && (&cn); tk <= tke; sa <= cm; sb <= sa; rka <= cm && !sa;
        if (tke) sel <= cf[2:1];
        if (crs) begin cn <= '0; sel <= 2'd0; tke <= 1'b0; tk <= 1'b0; sa <= 1'b0; sb <= 1'b0; rka <= 1'b0; ps <= '0; end
    end

    // ---- what the card sends: strobes, delayed like the samples. One line of them for CMD, one for DAT, each only while we listen, so our own bits are never taken for the card's
    reg cq, coe, doe; reg [3:0] dq;
    wire [4:0] i0, i1; reg sc; reg [3:0] sd;
    sd_pins #(.DDRO(DDRO)) u_pin (.ck(ck), .o({sb, cq, dq}), .po({sd_ck_o, cmd_o, dat_o}), .oe({coe, doe}), .poe({cmd_oe, dat_oe}), .pi({cmd_i, dat_i}), .q0(i0), .q1(i1));
    reg [18:0] lc, ld; reg [3:0] lc1, ld1; reg cse, dse, cstb, rstb, dstb; wire clis, dlis, txp;
    always @(posedge ck) begin
        {sc, sd} <= cf[4] ? i1 : i0;
        lc <= {lc[17:0], rka && clis}; ld <= {ld[17:0], rka && dlis};
        for (int i = 0; i < 4; i = i + 1) begin lc1[i] <= lc[3 + 4*i + 32'(cf[6:5])]; ld1[i] <= ld[3 + 4*i + 32'(cf[6:5])]; end
        cse <= lc1[cf[8:7]]; dse <= ld1[cf[8:7]];
        cstb <= cse; rstb <= dse; dstb <= txp ? tke : dse;               // dstb: the data part's step: the clock's fall when we send (= tk), a sample when the card does (= rstb)
        if (crs) begin lc <= '0; ld <= '0; cstb <= 1'b0; rstb <= 1'b0; dstb <= 1'b0; end
    end

    // ---- commands
    reg pend, c_idle, c_send, c_wait, c_recv, c_busy, c_gap;
    reg [7:0] cc, csh, nby; reg [6:0] tc7, rc7, rsh; reg rz7, lst;
    reg r_no, r_long, r_nc, c_bz, c_oth;                // no answer, 136 bits, its CRC does not count, busy wait; no data of its own (they may be another command's)
    reg cdt = 1'b0;                                     // toggles to clk: the command, the data part is over, a byte of the answer is here
    reg ddt = 1'b0;
    reg ryt = 1'b0;
    reg e_no, e_c7, e_bz, e_dc, e_dt, e_ab;
    reg csent, cok, cbad, bdone;                        // to the data part, a cycle each: the command is out; its answer was right; it failed. Back: the busy wait is over
    assign clis = c_wait || c_recv;
    wire cph = cc[5] && cc[3];                          // bits 40 .. 47: the CRC and the 1 at the end
    wire cend = cc[5] && cc[4];                         // the bit after them
    always @(posedge ck) begin
        csent <= 1'b0; cok <= 1'b0; cbad <= 1'b0; rz7 <= rc7 == 7'd0; lst <= r_long ? cc == 8'd135 : cc == 8'd47;
        nby <= cc[4] ? (cc[3] ? ma[7:0] : ma[15:8]) : cc[3] ? ma[23:16] : ma[31:24];
        if (sev) begin pend <= 1'b1; e_no <= 1'b0; e_c7 <= 1'b0; end
        if (c_idle && pend && tk) begin
            pend <= 1'b0; c_idle <= 1'b0; c_send <= 1'b1; coe <= 1'b1; csh <= {2'b01, mc[5:0]}; cc <= '0; tc7 <= '0; c_oth <= !md;
            r_no <= mc[7:6] == 2'd0; r_long <= mc[7:6] == 2'd2; r_nc <= mc[7:6] == 2'd3; c_bz <= mc[8] && !md && mc[7:6] != 2'd0;
        end
        if (c_send && tk) begin
            cc <= cc + 1'b1; csh <= (&cc[2:0]) ? nby : {csh[6:0], 1'b1};
            cq <= cend || (cph ? tc7[6] : csh[7]); tc7 <= cph ? {tc7[5:0], 1'b1} : crc7(tc7, csh[7]);
            if (cend) begin coe <= 1'b0; cc <= '0; c_send <= 1'b0; csent <= 1'b1; c_wait <= !r_no; c_gap <= r_no; cok <= r_no; if (r_no) cdt <= !cdt; end
        end
        if (c_wait) begin rc7 <= '0; rsh <= '0; end
        if (c_wait && cstb) begin
            cc <= sc ? cc + 1'b1 : 8'd1;
            if (!sc) begin c_wait <= 1'b0; c_recv <= 1'b1; end
            else if (cc[7]) begin c_wait <= 1'b0; c_gap <= 1'b1; cc <= '0; cbad <= 1'b1; e_no <= 1'b1; cdt <= !cdt; end
        end
        if (c_recv && cstb) begin
            cc <= cc + 1'b1; rsh <= {rsh[5:0], sc}; if (!(r_long && cc[7:3] == 5'd0)) rc7 <= crc7(rc7, sc);         // (the long answer's CRC leaves out its first byte)
            if ((&cc[2:0]) && !(lst && !r_long)) begin ryb <= {rsh, sc}; ryt <= !ryt; end
            if (lst) begin
                c_recv <= 1'b0; cc <= '0;
                if (!r_nc && !(rz7 && sc)) begin c_gap <= 1'b1; cbad <= 1'b1; e_c7 <= 1'b1; cdt <= !cdt; end
                else begin cok <= 1'b1; c_busy <= c_bz; c_gap <= !c_bz; if (!c_bz) cdt <= !cdt; end
            end
        end
        if (c_busy && bdone) begin c_busy <= 1'b0; c_gap <= 1'b1; cdt <= !cdt; end
        if (c_gap && tk) begin cc <= cc + 1'b1; if (cc[3]) begin c_gap <= 1'b0; c_idle <= 1'b1; end end         // 8 clocks before the next command
        if (crs) begin pend <= 1'b0; c_idle <= 1'b1; c_send <= 1'b0; c_wait <= 1'b0; c_recv <= 1'b0; c_busy <= 1'b0; c_gap <= 1'b0; coe <= 1'b0; cq <= 1'b1; end
    end

    // ---- the data part. dact: from the start of a command with data to the end of its data
    reg dact, d_w, d_s, nl; reg [1:0] d_l; reg [15:0] nb;                     // a write, to / from the DMA, block length; blocks left, the last one
    reg r_wait, r_data, r_crc, r_end, t_wait, t_strt, t_data, t_crc, t_end, t_rel, k_wait, k_bits, b_skip, b_wait;
    reg [1:0] tw;                                       // clocks before a block goes out (Nwr is at least 2)
    reg bc, nbz;                                        // the busy wait is a command's; it is given up
    assign dlis = r_wait || r_data || r_crc || r_end || k_wait || k_bits || b_skip || b_wait;
    assign txp = t_wait || t_strt || t_data || t_crc || t_end || t_rel;
    reg [11:0] cnt, dm; reg z;                          // steps in this state; z: this is its last one
    wire xcr = r_crc || t_crc || k_wait;
    wire [11:0] zm = (r_data || t_data) ? dm : {6'd0, {2{k_wait}}, xcr, xcr || b_skip, 2'b11};         // 16 for a CRC, 64 for the token's start, 8 before the busy is looked at, 4 for the token
    wire crun = r_data || r_crc || t_data || t_crc || k_wait || k_bits || b_skip;
    reg [10:0] tmr; reg to;
    reg [3:0] nib, nx, bl; reg nv, wv, we, blz, tok; reg [31:0] sh, tq; reg [8:0] wa, ta; reg [2:0] ti; reg [1:0] tb4;
    reg [63:0] rcr, tcr;                                 // each line's CRC16 of what comes, of what goes (plain registers: all four change at once)
    reg [1:0] rob; reg [2:0] tav; reg avl;              // blocks read that the other side has not finished; blocks to write that are here
    reg rbt = 1'b0;                                     // toggles to clk: a block was read, was written
    reg tft = 1'b0;
    reg xdc, xdt, xok, xab, xcb;                        // why the data part ends: CRC or token, time limit, all done, given up, the command failed
    wire stop = dact && (xdc || xdt || xok || xab || xcb);
    wire [3:0] tn = tq[{ti[2:1], !ti[0], 2'b00} +: 4];  // the next four bits: byte 0 first, its upper half first
    wire [3:0] tl4 = w4 ? nx : {3'b111, nx[3]};
    wire nld = t_strt || (t_data && !z && (w4 || (&tb4)));
    wire rok = r_end && dstb && blz && sd[0];
    wire bfin = b_wait && dstb && sd[0] && !bc;
    always @(posedge ck) tq <= tbuf[ta];
    always @(posedge ck) if (we) rbuf[wa] <= {sh[7:0], sh[15:8], sh[23:16], sh[31:24]};       // the first byte is bits 7:0
    // from the card: four bits, a word, the RAM; each line's CRC
    always @(posedge ck) begin
        if (rstb) nib <= (w4 && !k_bits) ? sd : {nib[2:0], sd[0]};
        nv <= rstb && r_data && (w4 || (&cnt[1:0])); wv <= rstb && r_data && (&cnt[2:0]) && (w4 || (&cnt[4:3])); we <= wv;
        if (nv) sh <= {sh[27:0], nib};
        for (int i = 0; i < 4; i = i + 1) begin
            if (rstb) rcr[16*i +: 16] <= crc16(rcr[16*i +: 16], (rcr[16*i + 15] ^ sd[i]) && !r_crc);
            if (rstb && r_crc && (rcr[16*i + 15] ^ sd[i]) && (w4 || i == 0)) bl[i] <= 1'b1;
        end
        if (r_wait) begin rcr <= '0; bl <= '0; end
        blz <= bl == 4'd0; tok <= nib[2:0] == 3'b010;
        if (crs) begin nv <= 1'b0; wv <= 1'b0; we <= 1'b0; end
    end
    // to the card
    always @(posedge ck) begin
        if (tk) begin
            tb4 <= t_data ? tb4 + 1'b1 : 2'd0;
            if (nld) nx <= tn; else if (t_data) nx <= {nx[2:0], 1'b1};
            dq <= t_strt ? {{3{!w4}}, 1'b0} : t_data ? tl4 : t_crc ? {tcr[63] || !w4, tcr[47] || !w4, tcr[31] || !w4, tcr[15]} : 4'hF;
            for (int i = 0; i < 4; i = i + 1) tcr[16*i +: 16] <= crc16(tcr[16*i +: 16], (tcr[16*i + 15] ^ (i == 0 ? tl4[0] : nx[i])) && !t_crc);
        end
        if (t_strt) tcr <= '0;
        if (crs) dq <= 4'hF;                                          // (given up: the lines go to 1 and are released with the clock, like all else)
    end
    // the states
    always @(posedge ck) begin
        nl <= nb == 16'd1;
        case (d_l)                                                      // steps of a block - 1
            2'd0: dm <= {{2{!w4}}, 10'h3FF};
            2'd1: dm <= {3'd0, {2{!w4}}, 7'h7F};
            2'd2: dm <= {6'd0, {2{!w4}}, 4'hF};
            default: dm <= {7'd0, {2{!w4}}, 3'h7};
        endcase
        z <= &(cnt | ~zm);
        if (dstb) cnt <= cnt + 1'b1;
        if (!crun || (dstb && (z || (k_wait && !sd[0])))) cnt <= '0;
        if (ptk) tmr <= tmr + 1'b1;
        if (!(r_wait || b_wait)) tmr <= '0;
        to <= (r_wait && tmr >= 11'(RT)) || (b_wait && tmr >= 11'(WT));
        hold <= (r_crc && d_s && (&rob)) || (cf[9] && ps[5]);              // no room for the block after this one. The 16 clocks of the CRC are enough to stop in, with all that is still on its way
        rob <= rob + 2'(rok && d_s) - 2'(rfev);
        tav <= tav + 3'(tbev) - 3'(t_wait && dstb && avl && tw[1] && d_s); avl <= !d_s || tav != 3'd0;
        if (we) wa <= wa + 1'b1;
        if (!t_wait) tw <= 2'd0; else if (dstb) tw <= {tw[0], 1'b1};
        if (tk && nld) begin ti <= ti + 1'b1; if (&ti) ta <= ta + 1'b1; end
        if (rok && d_s) rbt <= !rbt;
        if (bfin && d_s) tft <= !tft;
        if (rok || bfin) nb <= nb - 1'b1;
        if (dstb) begin
            if (r_wait && !sd[0]) begin r_wait <= 1'b0; r_data <= 1'b1; end
            if (r_data && z) begin r_data <= 1'b0; r_crc <= 1'b1; end
            if (r_crc && z) begin r_crc <= 1'b0; r_end <= 1'b1; end
            if (r_end) begin r_end <= 1'b0; r_wait <= 1'b1; end
            if (t_wait && avl && tw[1]) begin t_wait <= 1'b0; t_strt <= 1'b1; doe <= 1'b1; end
            if (t_strt) begin t_strt <= 1'b0; t_data <= 1'b1; end
            if (t_data && z) begin t_data <= 1'b0; t_crc <= 1'b1; end
            if (t_crc && z) begin t_crc <= 1'b0; t_end <= 1'b1; end
            if (t_end) begin t_end <= 1'b0; t_rel <= 1'b1; end
            if (t_rel) begin t_rel <= 1'b0; k_wait <= 1'b1; doe <= 1'b0; end
            if (k_wait && !sd[0]) begin k_wait <= 1'b0; k_bits <= 1'b1; end
            if (k_bits && z) begin k_bits <= 1'b0; b_skip <= 1'b1; end
            if (b_skip && z) begin b_skip <= 1'b0; b_wait <= 1'b1; end                  // (8 clocks: the busy has surely begun)
            if (b_wait && sd[0]) begin b_wait <= 1'b0; t_wait <= !bc; end
        end
        if (tk && !txp) doe <= 1'b0;
        // a command's end
        bdone <= 1'b0;
        if (csent && dact && !d_w && !c_oth) r_wait <= 1'b1;                    // the block may come before the answer
        if (cok && dact && d_w && !c_oth) t_wait <= 1'b1;
        if (cok && c_bz) begin if (dact) bdone <= 1'b1; else begin b_skip <= 1'b1; bc <= 1'b1; end end
        if (gev) nbz <= 1'b1;
        if (sev) begin nbz <= 1'b0; e_bz <= 1'b0; end
        if (bc && (nbz || (b_wait && ((dstb && sd[0]) || to)))) begin bdone <= 1'b1; bc <= 1'b0; b_skip <= 1'b0; b_wait <= 1'b0; e_bz <= !nbz && !(dstb && sd[0]); end
        // the end, a cycle after its reason (steps are at least two cycles apart)
        xdc <= dstb && ((r_end && !(blz && sd[0])) || (k_bits && z && !(tok && sd[0])));
        xdt <= (dstb && k_wait && z && sd[0]) || (to && (r_wait || (b_wait && !bc)));
        xok <= nl && (rok || bfin); xab <= gev || (sev && a12); xcb <= cbad && !c_oth;
        if (stop) begin
            {r_wait, r_data, r_crc, r_end, t_wait, t_strt, t_data, t_crc, t_end, t_rel, k_wait, k_bits, b_skip, b_wait} <= '0;
            dact <= 1'b0; ddt <= !ddt; e_dc <= xdc; e_dt <= xdt; e_ab <= xab && !xok;
        end
        if (sev && md) begin
            dact <= 1'b1; d_w <= mc[10]; d_s <= mc[11]; d_l <= mc[13:12]; nb <= mc[31:16]; wa <= '0; ta <= '0; ti <= '0; rob <= '0; tav <= '0; e_dc <= 1'b0; e_dt <= 1'b0; e_ab <= 1'b0;
        end
        if (crs) begin
            {r_wait, r_data, r_crc, r_end, t_wait, t_strt, t_data, t_crc, t_end, t_rel, k_wait, k_bits, b_skip, b_wait} <= '0;
            doe <= 1'b0; dact <= 1'b0; bc <= 1'b0; bdone <= 1'b0; hold <= 1'b0;
        end
    end

    // ======== back to clk
    sd_sync #(12) u_b (.c(clk), .d({cdt, ddt, rbt, tft, ryt, e_ab, e_dt, e_dc, e_bz, e_c7, e_no, sd[0]}), .q({cdt_s, ddt_s, rbt_s, tft_s, ryt_s, es, d0_s}));
endmodule
`default_nettype wire
