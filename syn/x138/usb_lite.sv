// SPDX-License-Identifier: MIT
// A small USB 1.1 host (12 and 1.5 Mbit/s, one port, hubs allowed) with one block RAM, on the CPU's APB, written for tiny-gpu. It goes through a table of 16 transfers by itself, packet by packet:
// tokens, data, handshakes, toggles, repeats, short packets, start of frame. The CPU is needed once for each transfer. No isochronous transfers. It never touches the DDR3.
//   paddr[16] = 1: the memory, 2 KB, whole words. The first 128 bytes are the table, 4 half-words for each entry; the rest is for data
//      0: [10:0] token (address 7, endpoint 4) [11] slow device [13:12] 0 SETUP, 1 OUT, 2 IN
//      1: [6:0] packet size [8:7] 0 any time, 1 once a frame, 2 once in 8 frames
//      2: [10:0] bytes left [11] toggle of the next packet [13:12] while it runs: errors in a row; at the end: 0 good, 1 stall, 2 three errors, 3 too much data [15] it runs
//      3: [9:0] the data's next half-word. (Packets of a transfer with several have an even size; IN needs room for whole packets and 2 bytes more)
//      To start an entry write half-words 0 and 1, then 2 and 3 with [15] set; the controller clears it at the end. To change a running one: pause first.
//   register 0: [0] run [1] reset on the wires [2] a slow device is at the port [3] interrupt [4] pause
//   register 1: [0] D+ [1] D- [2] nobody there for 2.6 us [3] a transfer ended (the interrupt) [4] paused; writing ones clears 2 and 3
module usb_lite (
    input  wire clk, input wire rst, input wire clk48, input wire psel, input wire penable, input wire pwrite, input wire [16:0] paddr, input wire [31:0] pwdata, output reg [31:0] prdata, output reg pready,
    output wire irq, input wire dp_i, output reg dp_o, input wire dm_i, output reg dm_o, output reg oe
);
    // ==== the CPU's side: two half-words for a word
    reg [4:0] ctl; reg done, none; reg [2:0] s_d, s_n; reg [1:0] l1, l2, s_p; reg [2:0] k; reg t_done, t_none, paused; wire [15:0] qa; reg [15:0] lo;
    wire acc = psel & penable & ~pready, mem = acc & paddr[16]; assign irq = done & ctl[3];
    always @(posedge clk) begin
        l1 <= {dm_i, dp_i}; l2 <= l1; s_d <= {s_d[1:0], t_done}; s_n <= {s_n[1:0], t_none}; s_p <= {s_p[0], paused};
        k <= acc ? k + 3'd1 : 3'd0; pready <= acc & k == 2; if (k == 1) lo <= qa; if (k == 2) prdata <= paddr[16] ? {qa, lo} : {27'd0, paddr[2] ? {s_p[1], done, none, l2} : ctl};
        if (acc & pwrite & ~paddr[16] & k == 0) begin if (paddr[2]) {done, none} <= {done, none} & ~pwdata[3:2]; else ctl <= pwdata[4:0]; end
        if (s_d[2] ^ s_d[1]) done <= 1; if (s_n[2] ^ s_n[1]) none <= 1;
        if (rst) begin ctl <= 0; done <= 0; none <= 0; pready <= 0; k <= 0; end
    end
    // ==== the controller, 48 MHz
    localparam [3:0] OFF = 0, NEXT = 1, LOOK = 2, SEND = 3, GAP = 4, WAIT = 5, FIX = 6, PASS = 7, SAVE = 8, SAVE2 = 9, SKIP = 10;
    localparam [2:0] SYNC = 0, PID = 1, TOK = 2, CR5 = 3, DAT = 4, CR16 = 5, ZERO = 6, IDLE = 7;
    reg [3:0] c1, c2; always @(posedge clk48) begin c1 <= rst ? 4'd0 : {ctl[4], ctl[2:0]}; c2 <= c1; end wire run = c2[0], lsroot = c2[2];
    reg [1:0] p1, p2; reg was; wire se0 = p2 == 0, lvl = p2[lsroot]; always @(posedge clk48) begin p1 <= {dm_i, dp_i}; p2 <= p1; was <= lvl; end      // lvl: 1 = the idle state J
    reg [3:0] st, slot, n, pid, rpid; reg [2:0] fld, ones; reg [10:0] frame, rem; reg [15:0] fc; reg [9:0] ptr; reg [6:0] mps, bc, nz; reg [4:0] ps, wt; reg [1:0] kind, err; reg [4:0] c5; reg [15:0] c16; reg [7:0] sh, pk;
    reg due, first, slow, slowslot, pre, tog, runs, moved, lv, z, last, act, hav, bad, cool;
    wire [15:0] q; reg [9:0] ab; reg web; reg [15:0] db;
    usb_lite_ram ram (.clka(clk), .aa({paddr[10:2], k[0]}), .wea(mem & pwrite & ~k[1] & ~k[2]), .da(k[0] ? pwdata[31:16] : pwdata[15:0]), .qa(qa), .clkb(clk48), .ab(ab), .web(web), .db(db), .qb(q));
    wire [9:0] at = ptr + {4'd0, bc[6:1]}; wire tick = ps == (slow ? 5'd31 : 5'd3), mid = ps == (slow ? 5'd15 : 5'd1); wire [11:0] left = {1'b0, rem} - {5'd0, bc}; wire [6:0] size = rem < {4'd0, mps} ? rem[6:0] : mps;
    wire [3:0] pp = pre ? 4'hc : pid; wire [7:0] pid8 = {~pp, pp}; wire stuff = ones == 6, sof = pid == 5;
    wire b = fld == SYNC ? n == 7 : fld == PID ? pid8[n[2:0]] : fld == TOK ? (sof ? frame[n] : q[n]) : fld == CR5 ? ~c5[4] : fld == DAT ? q[{bc[0], n[2:0]}] : ~c16[15];
    wire bitin = lvl == last; wire [7:0] rb = {bitin, sh[7:1]}; wire rbit = mid & ~se0 & ~(stuff & act), rbyte = rbit & act & n == 7, rend = mid & se0 & act, room = bc <= {mps[6:1], 1'b1};
    wire late = due | fc[15:8] > (slowslot ? 8'd146 : 8'd170);                // (a slow packet of 8 bytes with everything around it takes up to 0.2 ms, one of 64 at full speed 0.06 ms)
    wire cbit = st == SEND ? b : bitin, cgo = st == SEND ? tick & ~stuff & fld == DAT : rbit & act & hav;
    always @* begin                                                     // the memory's port
        ab = at; web = 0; db = {rb, pk};
        case (st)
        LOOK: ab = {4'd0, slot, n == 1 ? 2'd1 : n == 2 ? 2'd3 : n == 3 ? 2'd0 : 2'd2};
        SEND, GAP: if (fld <= CR5 && pid[1:0] == 2'b01) ab = {4'd0, slot, 2'd0};
        WAIT: begin web = room & (rbyte & hav & bc[0] | rend & bc[0]); if (rend) db = {8'd0, pk}; end
        SAVE: begin ab = {4'd0, slot, 2'd3}; web = 1; db = {6'd0, ptr}; end
        SAVE2: begin ab = {4'd0, slot, 2'd2}; web = 1; db = {runs, 1'b0, err, tog, rem}; end
        default: ;
        endcase
    end
    task send(input [3:0] p); begin st <= SEND; pid <= p; fld <= SYNC; n <= 0; ps <= 0; ones <= 0; lv <= 1; z <= 0; pre <= slowslot & ~lsroot; slow <= lsroot; end endtask
    always @(posedge clk48) begin
        ps <= tick ? 5'd0 : ps + 5'd1; dp_o <= ~z & (lv ^ lsroot); dm_o <= ~z & (~lv ^ lsroot);
        if (fc == 47999) begin fc <= 0; due <= 1; frame <= frame + 11'd1; end else fc <= fc + 16'd1;
        if (~se0 | oe) nz <= 0; else if (~&nz) begin nz <= nz + 7'd1; if (nz == 126) t_none <= ~t_none; end
        if (cgo) c16 <= {c16[14:0], 1'b0} ^ (cbit ^ c16[15] ? 16'h8005 : 16'h0);
        case (st)
        OFF: begin oe <= c2[1]; z <= 1; fc <= 0; due <= 0; slot <= 0; if (run) begin st <= NEXT; oe <= 0; end end
        NEXT: begin n <= 0; bc <= 0; paused <= c2[3] & ~cool; slowslot <= 0; runs <= 1; moved <= 0;
            if (!run) st <= OFF; else if (cool) begin if (tick & n == 3) cool <= 0; else n <= n + {3'd0, tick}; end   // (at least 3 bits between packets)
            else if (due) begin due <= 0; first <= 1; slot <= 0; send(5); if (lsroot) fld <= ZERO; end else if (~c2[3]) st <= LOOK; end
        SKIP: begin st <= NEXT; slot <= slot + 4'd1; if (slot == 15) first <= 0; end
        LOOK: begin n <= n + 4'd1;                                      // the entry, a half-word a clock; the last one again, because the CPU may just have written it
            case (n)
            1: if (~q[15]) st <= SKIP;
            2: begin mps <= q[6:0]; if (q[8:7] != 0 && (~first || (q[8] && frame[2:0] != slot[2:0]))) st <= SKIP; end
            3: ptr <= q[9:0];
            4: begin kind <= q[13:12]; slowslot <= q[11]; end
            5: begin rem <= q[10:0]; tog <= q[11]; err <= q[13:12]; if (~q[15] | late) st <= SKIP; else send(kind[1] ? 4'd9 : kind[0] ? 4'd1 : 4'd13); end
            default: ;
            endcase
        end
        SEND: begin oe <= 1; c5 <= fld == PID ? 5'd31 : c5; if (fld == PID) c16 <= 16'hffff;
            if (tick) if (stuff && fld <= ZERO) begin ones <= 0; lv <= ~lv; end
            else begin
                n <= n + 4'd1; if (fld < ZERO) begin if (b) ones <= ones + 3'd1; else begin ones <= 0; lv <= ~lv; end end
                case (fld)
                SYNC: if (n == 7) begin fld <= PID; n <= 0; end
                PID: if (n == 7) begin n <= 0; fld <= pre ? IDLE : pid[1:0] == 2'b01 ? TOK : pid[1:0] == 2'b11 ? (size == 0 ? CR16 : DAT) : ZERO; end
                TOK: begin c5 <= {c5[3:0], 1'b0} ^ (b ^ c5[4] ? 5'h05 : 5'h0); if (n == 10) begin fld <= CR5; n <= 0; end end
                CR5: begin c5 <= {c5[3:0], 1'b0}; if (n == 4) begin fld <= ZERO; n <= 0; end end
                DAT: if (n == 7) begin n <= 0; bc <= bc + 7'd1; if (bc + 7'd1 == size) fld <= CR16; end
                CR16: begin c16 <= {c16[14:0], 1'b0}; if (n == 15) begin fld <= ZERO; n <= 0; end end
                ZERO: begin z <= 1; if (n == 1) begin fld <= IDLE; n <= 0; end end
                IDLE: begin z <= 0; lv <= 1;
                    if (pre) begin if (n == 6) begin pre <= 0; slow <= 1; fld <= SYNC; n <= 0; ones <= 0; end end   // the hubs open their slow ports
                    else if (n == 1) begin oe <= 0; n <= 0; last <= 1; act <= 0; hav <= 0; ones <= 0; sh <= 8'hff; bad <= 0; wt <= 0; st <= sof ? NEXT : pid == 2 ? (moved ? SAVE : SKIP) : pid[1:0] == 2'b01 && ~kind[1] ? GAP : WAIT; end end
                endcase
            end
        end
        GAP: if (tick) begin n <= n + 4'd1; if (n == 2) send(kind[1] ? 4'd2 : {tog, 3'b011}); end
        WAIT: begin cool <= 1;
            if (lvl != was && ~se0) ps <= 0;                           // follow the sender's clock
            if (tick & ~act) wt <= wt + 5'd1;
            if (mid & ~se0) last <= lvl;
            if (mid & ~se0 & act & stuff) begin ones <= 0; if (bitin) bad <= 1; end
            if (rbit) begin ones <= bitin ? ones + (ones != 7) : 3'd0; sh <= rb; n <= n + 4'd1; if (~act & rb[7:2] == 6'b100000) begin act <= 1; n <= 0; bc <= 0; ones <= 1; end end
            if (rbyte) begin n <= 0; hav <= 1; if (~hav) begin rpid <= rb[3:0]; bad <= rb[7:4] != ~rb[3:0]; c16 <= 16'hffff; end else begin bc <= bc + (bc != 127); if (~bc[0]) pk <= rb; end end
            if (rend) begin st <= FIX; if (n != 0 || ~hav) bad <= 1; end
            if (due | wt == 28) begin st <= FIX; bad <= 1; end
        end
        FIX: begin st <= PASS; bc <= kind[1] ? bc - 7'd2 : size;        // (without the CRC)
            if (~bad & rpid == 4'd10) st <= SKIP;                       // NAK: later
            else if (~bad & rpid == 4'd14) begin err <= 1; runs <= 0; st <= SAVE2; end
            else if (bad | (kind[1] ? rpid[2:0] != 3'b011 | c16 != 16'h800D : rpid != 4'd2)) begin err <= err == 2 ? 2'd2 : err + 2'd1; runs <= err != 2; st <= SAVE2; end
            else if (kind[1] & rpid[3] != tog) begin st <= GAP; ps <= 0; n <= 0; end                       // seen before: only our handshake was lost
        end
        PASS: begin moved <= 1; ps <= 0; n <= 0; st <= kind[1] ? GAP : SAVE;    // a packet went through
            tog <= ~tog; ptr <= at; rem <= left[11] ? 11'd0 : left[10:0]; err <= left[11] ? 2'd3 : 2'd0; runs <= ~(left[11] | left == 0 | (kind[1] & bc < mps)); end
        SAVE: st <= SAVE2;
        SAVE2: begin st <= SKIP; if (~runs) t_done <= ~t_done; end
        default: st <= OFF;
        endcase
        if (rst) begin st <= OFF; oe <= 0; t_done <= 0; t_none <= 0; frame <= 0; paused <= 0; cool <= 0; end
    end
endmodule
// 1024 x 16, both sides read and write. (One DPB; never the same half-word from both sides at a time, but for the one with "it runs", which is read twice)
module usb_lite_ram (input wire clka, input wire [9:0] aa, input wire wea, input wire [15:0] da, output reg [15:0] qa, input wire clkb, input wire [9:0] ab, input wire web, input wire [15:0] db, output reg [15:0] qb);
    (* syn_ramstyle = "block_ram" *) reg [15:0] m [0:1023];
    always @(posedge clka) if (wea) m[aa] <= da; else qa <= m[aa];
    always @(posedge clkb) if (web) m[ab] <= db; else qb <= m[ab];
endmodule
