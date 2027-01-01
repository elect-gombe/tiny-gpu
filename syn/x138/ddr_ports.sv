`default_nettype none
// The core's memory ports (clk, 50 MHz) on the user side of Gowin's DDR3 controller (ck = its clk_out, 100 MHz; 32 bits at 400 MHz, 1:4: 8 words a command).
// > A port asks for nb times 8 words from an address that is a multiple of 8. Reads come back in the order in which they went out: one path of 4 words
//   a cycle for all wide ports; the narrow ones (a word a beat) share a queue of 8 bursts, which has room for all that they asked for, so they never hold up the wide ones.
// > Writes: up to four wide ports, and two gatherers of three beats for the narrow ones (the last such port has its own); a write is done when its command is in the queue in front of the controller,
//   which works in order: a read that starts after `done` finds the new words.
// > Between the clocks: three queues of 16 in LUT RAMs (commands, 128 bits to write, 256 bits read), pointers in Gray code.
module ddr_ports #(
    parameter XN = 14,
    parameter [XN-1:0] WIDE = 14'b11011010001110,       // 4 words a beat
    parameter [XN-1:0] RD   = 14'b00001111101111,       // ports that read
    parameter [XN-1:0] WR   = 14'b00110011010000,       // ports that write
    parameter [XN-1:0] WG   = '0                        // the narrow writers of the second gatherer (none: the last one)
    , parameter SNP = 0                                 // the port of the CPU (sn_own)
    , parameter AW = 21                                 // an address: 2^AW words (28: the whole 1 GB)
    , parameter [XN-1:0] RLY = (SNP != 0) ? XN'(1) << SNP : XN'(0)      // ports whose requests are taken into registers here first, and acknowledged then: a cycle more for a request that comes alone (timing: the CPU is far away)
) (
    input wire clk, input wire rst,
    input wire [XN-1:0] req, input wire [XN-1:0] we, input wire [XN*AW-1:0] addr, input wire [XN*6-1:0] nb, input wire [XN*128-1:0] wdata, input wire [XN*8-1:0] wskip,      // wskip: half words of wdata that are not written (the wide ports)
    output wire [XN-1:0] ack, output wire [XN-1:0] wr_next, output reg [XN-1:0] rd_valid, output wire rd_v2, output reg [XN-1:0] done, output reg [XN-1:0] wdone, output wire [XN*128-1:0] rdata,
    output reg sn_v, sn_w, sn_own, output reg [AW-4:0] sn_a,          // the commands in their order, a cycle late: a write, port SNP's, address / 8
    input wire ck, input wire crst,                     // crst: until the controller is calibrated
    input wire cmd_ready, output wire cmd_en, output wire [2:0] cmd, output wire [28:0] c_addr,
    input wire wr_rdy, output wire wr_en, output wire [255:0] wr_data, output wire [31:0] wr_mask, input wire rd_v, input wire [255:0] rd_data
);
    localparam PB = $clog2(XN);
    function automatic [XN-1:0] first(input [XN-1:0] v); first = v & (~v + 1'b1); endfunction
    function automatic [XN-1:0] pick(input [XN-1:0] v, input [XN-1:0] m); pick = |(v & m) ? first(v & m) : first(v); endfunction      // m: those behind the last one
    function automatic [PB-1:0] num(input [XN-1:0] v); num = '0; for (int i = 0; i < XN; i = i + 1) if (v[i]) num = num | PB'(i); endfunction
    function automatic [4:0] gray(input [4:0] b); gray = b ^ (b >> 1); endfunction
    function automatic [4:0] bin(input [4:0] g); for (int i = 0; i < 5; i = i + 1) bin[i] = ^(g >> i); endfunction

    // ---- requests as the engines see them: who, a write, address, bursts; qk: taken, in the cycle after
    wire [XN-1:0] qr, qw; wire [XN*AW-1:0] qa; wire [XN*6-1:0] qn; reg [XN-1:0] qk;
    for (genvar i = 0; i < XN; i = i + 1) begin : rl
        if (RLY[i]) begin : r
            reg v, w, a; reg [AW-1:0] ad; reg [5:0] n;      // one request waits here; the acknowledgement to the port
            wire t = req[i] && !a && (!v || qk[i]);
            always @(posedge clk) begin
                if (qk[i]) v <= 1'b0;
                if (t) begin v <= 1'b1; w <= we[i]; ad <= addr[AW*i +: AW]; n <= nb[6*i +: 6]; end
                a <= t; if (rst) begin v <= 1'b0; a <= 1'b0; end
            end
            assign qr[i] = v, qw[i] = w, qa[AW*i +: AW] = ad, qn[6*i +: 6] = n, ack[i] = a;
        end else begin : d assign qr[i] = req[i], qw[i] = we[i], qa[AW*i +: AW] = addr[AW*i +: AW], qn[6*i +: 6] = nb[6*i +: 6], ack[i] = qk[i]; end
    end

    // ---- requests: five engines (0 wide reads, 1 narrow reads, 2 wide writes, 3, 4 narrow writes), each works on one
    function automatic integer lowest(input [XN-1:0] v); lowest = 0; for (int i = XN - 1; i >= 0; i = i - 1) if (v[i]) lowest = i; endfunction
    function automatic integer highest(input [XN-1:0] v); highest = 0; for (int i = 0; i < XN; i = i + 1) if (v[i]) highest = i; endfunction
    localparam [XN-1:0] WN = WR & ~WIDE, WB = (WG != '0) ? WG : XN'(1) << highest(WN);
    localparam [5*XN-1:0] CL = {WB, WN & ~WB, WR & WIDE, RD & ~WIDE, RD & WIDE};
    reg [4:0] eb; reg [PB-1:0] ep [4:0]; reg [AW-4:0] ea [4:0]; reg [5:0] en [4:0]; wire [4:0] step;       // busy, port, address / 8, bursts left; one goes
    wire [4:0] elast; wire [XN-1:0] take [4:0];
    for (genvar e = 0; e < 5; e = e + 1) begin : eng
        reg [XN-1:0] m; wire [XN-1:0] rq = qr & ~qk & CL[e*XN +: XN] & ((e < 2) ? ~qw : qw); wire [XN-1:0] g = pick(rq, m);
        assign elast[e] = en[e] == 6'd1; wire fr = !eb[e] || (step[e] && elast[e]); assign take[e] = fr ? g : '0;
        reg [AW-4:0] a; reg [5:0] n; always @(*) begin a = '0; n = '0; for (int i = 0; i < XN; i = i + 1) if (CL[e*XN + i] && g[i]) begin a = a | qa[AW*i + 3 +: AW-3]; n = n | qn[6*i +: 6]; end end
        always @(posedge clk) begin
            if (step[e]) begin ea[e] <= ea[e] + 1'b1; en[e] <= en[e] - 1'b1; end
            if (fr) begin eb[e] <= |rq; ep[e] <= num(g); ea[e] <= a; en[e] <= n; if (|rq) m <= ~(g | (g - 1'b1)); end
            if (rst) begin eb[e] <= 1'b0; m <= '0; end
        end
    end
    always @(posedge clk) qk <= rst ? '0 : take[0] | take[1] | take[2] | take[3] | take[4];

    // ---- commands
    (* ram_style = "distributed" *) reg [AW-3:0] cq [0:15];
    reg [4:0] cw, cwg; reg [4:0] crg, crg1, crg2;       // write pointer; the read pointer, as it comes over
    wire [4:0] cn = cw - bin(crg2); reg croom; always @(posedge clk) croom <= cn < 5'd11 && !rst;      // (of the cycle before: one more may have gone since; and what is under way needs four)
    reg w2; reg [AW-4:0] w2a; reg [3:0] nout; wire nend; reg [4:0] rout; wire rpop;                          // a write's second half goes; narrow bursts asked for and not yet handed on; bursts asked for and not yet handed on
    wire rroom = croom && !w2 && rout < 5'd16;
    assign step[1] = eb[1] && rroom && !nout[3]; assign step[0] = eb[0] && rroom && !step[1];
    wire rgo = step[0] || step[1]; wire cp = rgo || w2;
    reg w2o;
    always @(posedge clk) begin
        sn_v <= cp && !rst; sn_w <= w2; sn_own <= w2 ? w2o : step[0] && ep[0] == PB'(SNP); sn_a <= w2 ? w2a : step[1] ? ea[1] : ea[0];
        if (cp) cq[cw[3:0]] <= w2 ? {1'b1, w2a} : {1'b0, step[1] ? ea[1] : ea[0]};
        if (cp) begin cw <= cw + 1'b1; cwg <= gray(cw + 1'b1); end
        crg1 <= crg; crg2 <= crg1; rout <= rout + 5'(rgo) - 5'(rpop);
        if (rst) begin cw <= '0; cwg <= '0; crg1 <= '0; crg2 <= '0; rout <= '0; end
    end

    // ---- what is read
    (* ram_style = "distributed" *) reg [PB:0] tq [0:15];            // whose burst comes next {last of its request, port}
    reg [3:0] tw, tr;
    (* ram_style = "distributed" *) reg [255:0] rf [0:15];
    reg [4:0] rw, rwg, rwg1, rwg2, rr; reg half;
    wire rany = rwg2 != gray(rr); wire [PB:0] th = tq[tr]; wire twide = WIDE[th[PB-1:0]];
    assign rpop = rany && half;
    wire [255:0] rq0 = rf[rr[3:0]]; reg [127:0] q; reg [31:0] nq; reg nl; reg [XN-1:0] rdn;
    (* ram_style = "distributed" *) reg [127:0] nd [0:15]; (* ram_style = "distributed" *) reg [PB:0] nt [0:7]; reg [3:0] nw, nr; reg [4:0] nn; reg [2:0] nk;      // the narrow ports' beats, whose they are
    wire [127:0] no = nd[nr]; wire [PB:0] nh = nt[nr[3:1]]; wire ns = nn != 5'd0; assign nend = ns && nk == 3'd7; reg [2:0] ntw;
    for (genvar i = 0; i < XN; i = i + 1) begin : ro assign rdata[128*i +: 128] = !RD[i] ? 128'd0 : WIDE[i] ? q : {96'd0, nq}; end
    // rd_v2: rd_valid[SNP] again, from a register of its own, for the one way that is late there (the CPU's ready); the other has 300 loads
    reg rv2 /* synthesis syn_preserve = 1 */; assign rd_v2 = rv2; always @(posedge clk) rv2 <= !rst && ((rany && twide && th[PB-1:0] == PB'(SNP)) || (ns && nh[PB-1:0] == PB'(SNP)));
`ifdef SB_SIM
    always @(posedge clk) if (!rst && rv2 !== rd_valid[SNP]) begin $display("FAIL ddr_ports: rd_v2"); $finish; end
`endif
    always @(posedge clk) begin
        rwg1 <= rwg; rwg2 <= rwg1;
        if (rgo) begin tq[tw] <= step[1] ? {elast[1], ep[1]} : {elast[0], ep[0]}; tw <= tw + 1'b1; end
        q <= half ? rq0[255:128] : rq0[127:0]; rd_valid <= '0; rdn <= '0; nl <= rany && !twide;
        if (rany) begin
            half <= !half; if (half) begin rr <= rr + 1'b1; tr <= tr + 1'b1; end
            if (twide) begin rd_valid[th[PB-1:0]] <= 1'b1; rdn[th[PB-1:0]] <= half && th[PB]; end
            else if (half) begin nt[ntw] <= th; ntw <= ntw + 1'b1; end
        end
        if (nl) begin nd[nw] <= q; nw <= nw + 1'b1; end
        nn <= nn + 5'(nl) - 5'(ns && nk[1:0] == 2'd3); nout <= nout + 4'(step[1]) - 4'(nend);
        nq <= no[32*nk[1:0] +: 32];
        if (ns) begin nk <= nk + 1'b1; if (nk[1:0] == 2'd3) nr <= nr + 1'b1; rd_valid[nh[PB-1:0]] <= 1'b1; rdn[nh[PB-1:0]] <= nend && nh[PB]; end
        if (rst) begin rwg1 <= '0; rwg2 <= '0; rr <= '0; half <= 1'b0; tw <= '0; tr <= '0; nk <= '0; nn <= '0; nw <= '0; nr <= '0; ntw <= '0; nout <= '0; nl <= 1'b0; rd_valid <= '0; rdn <= '0; end
    end

    // ---- what is written: a burst takes two cycles, the words come a cycle after wr_next
    (* ram_style = "distributed" *) reg [135:0] wf [0:15];
    reg [4:0] ww, wwg, wrg, wrg1, wrg2; wire [4:0] wn = ww - bin(wrg2); reg wroom; always @(posedge clk) wroom <= wn < 5'd11;      // (a burst before may still have both beats to come, this one's two: 14)
    reg s1, d1, d2; reg [1:0] ds; reg [PB-1:0] dp; reg dl; reg [AW-4:0] da;       // second cycle of a burst; its first / second beat is here; from where (0, 1 a wide port, 2, 3 a gatherer), whose, the request's last, address
    wire wok = !s1 && croom && wroom;      // (no rst here nor in rroom, ga: croom has it, and what a first cycle of reset starts is reset with the rest; timing: it is a slow net)
    wire [1:0] gr, ga; wire [127:0] gd [1:0];                          // gatherers: a burst is here, ask the port for a word, the beat to go
    wire [1:0] goN = {gr[1] && !gr[0], gr[0]} & {2{wok}}; wire [1:0] gb; wire goW = wok && eb[2] && gb == 2'd0; wire s0 = goW || (|goN);
    assign step[2] = goW, step[4:3] = goN;
    wire [XN-1:0] one = 1;
    assign wr_next = (goW ? one << ep[2] : '0) | (s1 && !ds[1] ? one << dp : '0) | (ga[0] ? one << ep[3] : '0) | (ga[1] ? one << ep[4] : '0);
    reg [XN-1:0] dh; reg [135:0] ww_d; always @(*) begin ww_d = '0; for (int i = 0; i < XN; i = i + 1) if (WR[i] && WIDE[i]) ww_d = ww_d | ({136{dh[i]}} & {wskip[8*i +: 8], wdata[128*i +: 128]}); end      // (dh: whose, one bit a port)
    wire [135:0] wm = ds[1] ? {8'd0, ds[0] ? gd[1] : gd[0]} : ww_d;
    for (genvar k = 0; k < 2; k = k + 1) begin : gt
        localparam E = 3 + k; localparam [XN-1:0] M = CL[E*XN +: XN];
        reg [127:0] g, h1, h0; reg gf, v1, v0; reg [1:0] gi, gk; reg gv; reg [1:0] bc; reg [8:0] gl;       // the beat that fills, two before it; words asked for / here; beats begun; words still to ask for
        reg hx; always @(posedge clk) hx <= !rst && (s0 ? goN[k] : d1 && ds == 2'(2 + k));                     // ds == 2 + k && (d1 || d2)
        wire m1 = v1 && (!v0 || hx), m2 = gf && (!v1 || m1);              // the beat in h0 goes; they move up
        // gb: gr, or it was so a cycle ago: a wide port's burst waits for these, asked from a register (timing: wr_next goes on to the shared memory)
        reg gbq; always @(posedge clk) gbq <= !rst && (m2 || v1) && (m1 || v0); assign gb[k] = gbq;
`ifdef SB_SIM
        always @(posedge clk) if (!rst && gr[k] && !gbq) begin $display("FAIL ddr_ports: gb"); $finish; end
`endif
        assign gd[k] = h0; assign gr[k] = v0 && v1 && !hx; assign ga[k] = eb[E] && gl != 9'd0 && (gi != 2'd0 || bc != 2'd3);
        reg [31:0] nm; reg [5:0] n; always @(*) begin nm = '0; n = '0; for (int i = 0; i < XN; i = i + 1) if (M[i]) begin if (ep[E] == PB'(i)) nm = nm | wdata[128*i +: 32]; if (take[E][i]) n = n | qn[6*i +: 6]; end end
        always @(posedge clk) begin
            gv <= ga[k]; if (ga[k]) begin gi <= gi + 1'b1; gl <= gl - 1'b1; end
            if (take[E] != '0) gl <= {n, 3'b000};
            if (gv) begin g <= {nm, g[127:32]}; gk <= gk + 1'b1; end
            gf <= (gv && gk == 2'd3) || (gf && !m2);
            if (m2) h1 <= g; if (m1) h0 <= h1; v1 <= m2 || (v1 && !m1); v0 <= m1 || (v0 && !hx);
            bc <= bc + 2'(ga[k] && gi == 2'd0) - 2'(hx);
            if (rst) begin gv <= 1'b0; gi <= '0; gk <= '0; gf <= 1'b0; v1 <= 1'b0; v0 <= 1'b0; bc <= '0; gl <= '0; end
        end
    end
    reg [XN-1:0] wdn;
    always @(posedge clk) begin
        s1 <= s0; if (s0) begin
            ds <= goN[0] ? 2'd2 : goN[1] ? 2'd3 : 2'd0; dh <= one << ep[2];
            dp <= goN[0] ? ep[3] : goN[1] ? ep[4] : ep[2]; dl <= goN[0] ? elast[3] : goN[1] ? elast[4] : elast[2]; da <= goN[0] ? ea[3] : goN[1] ? ea[4] : ea[2];
        end
        d1 <= s0; d2 <= d1; w2 <= d1; w2a <= da; w2o <= dp == PB'(SNP);
        if (d1 || d2) begin wf[ww[3:0]] <= wm; ww <= ww + 1'b1; wwg <= gray(ww + 1'b1); end
        wrg1 <= wrg; wrg2 <= wrg1;
        wdn <= '0; if (d1 && dl) wdn[dp] <= 1'b1;
        done <= rst ? '0 : rdn | wdn; wdone <= rst ? '0 : wdn;
        if (rst) begin s1 <= 1'b0; d1 <= 1'b0; d2 <= 1'b0; w2 <= 1'b0; ww <= '0; wwg <= '0; wrg1 <= '0; wrg2 <= '0; wdn <= '0; end
    end

    // ---- the controller's side
    reg [4:0] cr, cwg1, cwg2, wr, wwg1, wwg2; reg hv; reg [135:0] h1; reg ov, od; reg [AW-3:0] oc; reg [271:0] owd;
    reg cany, wany;       // a command, a beat is there; not known in the cycle after one was taken (ck is twice as fast as clk, so nothing is lost)
    wire [AW-3:0] ch = cq[cr[3:0]]; wire [135:0] wq = wf[wr[3:0]];
    wire ofree = (!ov || cmd_ready) && (!od || wr_rdy);
    wire w_1 = wany && !hv, w_2 = wany && hv && cany && ch[AW-3] && ofree, cgo = cany && ofree && (!ch[AW-3] || w_2);
    assign cmd_en = ov && cmd_ready, cmd = {2'b00, !oc[AW-3]}, wr_en = od && wr_rdy, wr_data = {owd[263:136], owd[127:0]};      // only together with the readies: an enable that waits for its ready locks up the controller (seen on the board)
    for (genvar i = 0; i < 16; i = i + 1) begin : mk assign wr_mask[2*i +: 2] = {2{i < 8 ? owd[128 + i] : owd[256 + i]}}; end
    assign c_addr = {1'b0, oc[9:7], 15'(oc[AW-4:10]), oc[6:0], 3'b000};          // rank, bank, row, column: the next 1,024 words are in the next bank
    always @(posedge ck) begin
        cwg1 <= cwg; cwg2 <= cwg1; wwg1 <= wwg; wwg2 <= wwg1;
        cany <= cwg2 != gray(cr) && !cgo; wany <= wwg2 != gray(wr) && !w_1 && !w_2;
        if (cmd_ready) ov <= 1'b0; if (wr_rdy) od <= 1'b0;
        if (cgo) begin ov <= 1'b1; od <= ch[AW-3]; oc <= ch; owd <= {wq, h1}; cr <= cr + 1'b1; crg <= gray(cr + 1'b1); end
        if (w_1) begin h1 <= wq; hv <= 1'b1; end
        if (w_2) hv <= 1'b0;
        if (w_1 || w_2) begin wr <= wr + 1'b1; wrg <= gray(wr + 1'b1); end
        if (rd_v) begin rf[rw[3:0]] <= rd_data; rw <= rw + 1'b1; rwg <= gray(rw + 1'b1); end
        if (crst) begin cwg1 <= '0; cwg2 <= '0; wwg1 <= '0; wwg2 <= '0; cany <= 1'b0; wany <= 1'b0; cr <= '0; crg <= '0; wr <= '0; wrg <= '0; rw <= '0; rwg <= '0; ov <= 1'b0; od <= 1'b0; hv <= 1'b0; end
    end
`ifdef SB_SIM
    integer st [0:15]; integer pw [0:XN-1]; initial begin for (int i = 0; i < 16; i = i + 1) st[i] = 0; for (int i = 0; i < XN; i = i + 1) pw[i] = 0; end
    always @(posedge clk) if (!rst) begin
        if (|(req & ~ack)) st[0] <= st[0] + 1;                                           // somebody waits to be taken
        if (eb[0] || eb[1]) begin st[1] <= st[1] + 1; if (rgo) st[2] <= st[2] + 1; else if (w2) st[3] <= st[3] + 1; else if (rout >= 5'd16) st[4] <= st[4] + 1; else if (!croom) st[5] <= st[5] + 1; else st[6] <= st[6] + 1; end
        if (rany) st[7] <= st[7] + 1; else if (rout != 5'd0) st[8] <= st[8] + 1;                  // the way back is busy; waits for the memory
        if (eb[2]) begin st[9] <= st[9] + 1; if (goW) st[10] <= st[10] + 1; else if (s1) st[11] <= st[11] + 1; else st[12] <= st[12] + 1; end if (|goN) st[13] <= st[13] + 1;
        for (int i = 0; i < XN; i = i + 1) if (|take[0][i] || |take[1][i] || |take[2][i] || |take[3][i] || |take[4][i]) pw[i] <= pw[i] + nb[6*i +: 6];
    end
    final begin
        $display("DT ports: waiting %0d; reads wanted %0d: gone %0d, a write's turn %0d, 16 out %0d, queue full %0d, other %0d; way back busy %0d, empty %0d; wide writes wanted %0d: gone %0d, second half %0d, held %0d; narrow writes %0d",
            st[0], st[1], st[2], st[3], st[4], st[5], st[6], st[7], st[8], st[9], st[10], st[11], st[12], st[13]);
        for (int i = 0; i < XN; i = i + 1) $display("DT port %0d: %0d bursts", i, pw[i]);
    end
    always @(posedge clk) if (!rst) for (int i = 0; i < XN; i = i + 1) if (req[i] && !ack[i] && (!(we[i] ? WR[i] : RD[i]) || addr[AW*i +: 3] != 3'd0 || nb[6*i +: 6] == 6'd0))
        begin $display("SB_ERROR ddr_ports: port %0d asks for %0d x 8 words at %h", i, nb[6*i +: 6], addr[AW*i +: AW]); $finish; end
`endif
endmodule
`default_nettype wire
