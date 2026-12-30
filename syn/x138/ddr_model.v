`timescale 1ns/1ns
// Simulation model of a DDR3 controller with a port for every client: a request is taken at once (up to QD a port), its data starts LAT cycles
// later, in order; all ports together move at most BW words a cycle. Contents: tb.mem.mem. WIDE ports: 4 words a beat, the others 1.
module ddr_model #(parameter MA = 21, parameter XN = 10, LAT = 24, BW = 4, QD = 8, parameter [XN-1:0] WIDE = 0) (
    input clk, input rst, input [XN-1:0] req, we, input [XN*MA-1:0] addr, input [XN*6-1:0] nb, input [XN*128-1:0] wdata, input [XN*8-1:0] wskip,
    output reg [XN-1:0] ack, wr_next, rd_valid, done, output reg [XN*128-1:0] rdata);
    integer qh [0:XN-1], qt [0:XN-1], k [0:XN-1]; integer i, w, left, first, p;
    reg [MA:0] qa [0:XN*QD-1]; reg [8:0] qn [0:XN*QD-1]; reg qw [0:XN*QD-1]; integer qd [0:XN*QD-1];
    reg [XN-1:0] cap, last, d1; reg [MA:0] ca [0:XN-1], ca1 [0:XN-1]; reg [XN-1:0] fin;
    integer now = 0, words = 0, stall = 0, busyc = 0; integer pw [0:XN-1];
    initial for (i = 0; i < XN; i = i + 1) begin qh[i] = 0; qt[i] = 0; k[i] = 0; pw[i] = 0; end
    initial begin left = 0; first = 0; cap = 0; last = 0; d1 = 0; fin = 0; ack = 0; wr_next = 0; rd_valid = 0; done = 0; end
    always @(posedge clk) begin
        now <= now + 1; left = left + BW; if (left > 2 * BW + 4) left = 2 * BW + 4; first = (first + 1) % XN;
        ack <= 0; wr_next <= 0; rd_valid <= 0; done <= fin | d1; fin <= 0; cap <= wr_next; last <= 0; d1 <= last;
        if (rst) begin for (i = 0; i < XN; i = i + 1) begin qh[i] = 0; qt[i] = 0; k[i] = 0; end end
        else begin
        for (i = 0; i < XN; i = i + 1) begin
            ca1[i] <= ca[i];
            // the word asked for a cycle ago is here
            if (cap[i]) for (w = 0; w < (WIDE[i] ? 4 : 1); w = w + 1) begin if (wskip[8*i + 2*w] !== 1'b1) tb.mem.mem[ca1[i] + w][15:0] <= wdata[128*i + 32*w +: 16]; if (wskip[8*i + 2*w + 1] !== 1'b1) tb.mem.mem[ca1[i] + w][31:16] <= wdata[128*i + 32*w + 16 +: 16]; end
            if (req[i] && !ack[i] && qt[i] - qh[i] < QD) begin
                p = i * QD + qt[i] % QD; qa[p] = {1'b0, addr[MA*i +: MA]}; qn[p] = {nb[6*i +: 6], 3'b000}; qw[p] = we[i]; qd[p] = now + (we[i] ? 2 : LAT); qt[i] = qt[i] + 1; ack[i] <= 1;
            end
        end
        for (w = 0; w < XN; w = w + 1) begin
            i = (first + w) % XN; p = i * QD + qh[i] % QD;
            if (qh[i] != qt[i] && now >= qd[p]) begin
                if (left >= (WIDE[i] ? 4 : 1) ) begin
                    left = left - (WIDE[i] ? 4 : 1); pw[i] = pw[i] + (WIDE[i] ? 4 : 1);
                    if (qw[p]) begin wr_next[i] <= 1; ca[i] <= qa[p] + k[i]; end
                    else begin rd_valid[i] <= 1; rdata[128*i +: 128] <= WIDE[i] ? {tb.mem.mem[qa[p]+k[i]+3], tb.mem.mem[qa[p]+k[i]+2], tb.mem.mem[qa[p]+k[i]+1], tb.mem.mem[qa[p]+k[i]]} : {96'd0, tb.mem.mem[qa[p]+k[i]]}; end
                    k[i] = k[i] + (WIDE[i] ? 4 : 1);
                    if (k[i] >= qn[p]) begin k[i] = 0; qh[i] = qh[i] + 1; if (qw[p]) last[i] <= 1; else fin[i] <= 1; end
                end else stall = stall + 1;
            end
        end
        end
    end
endmodule
