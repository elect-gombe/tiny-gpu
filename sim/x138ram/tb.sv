// cm_ram and eq_ram of raster_x.sv as they are synthesized (block RAMs of Gowin's simulation library) against arrays: random writes and reads, no read of a word written in the last 3 cycles
`timescale 1ns/1ps
module tb;
    localparam AB = 10, G = 8, EB = 147;
    reg clk = 0, clk2 = 0;
    GSR GSR (.GSRI(1'b1));
    initial forever begin clk = 1; clk2 = 1; #5 clk2 = 0; #5 clk = 0; clk2 = 1; #5 clk2 = 0; #5; end
    reg we0 = 0, we1 = 0; reg [AB-1:0] wa0 = 0, wa1 = 0; reg [31:0] wd0 = 0, wd1 = 0; reg [AB-1:0] ra [G-1:0]; wire [31:0] q [G-1:0];
    cm_ram #(.AB(AB), .G(G)) c (.clk(clk), .clk2(clk2), .we0(we0), .wa0(wa0), .wd0(wd0), .we1(we1), .wa1(wa1), .wd1(wd1), .ra(ra), .q(q));
    reg ew = 0; reg [3:0] ea = 0, er = 0; reg [8*EB-1:0] ed = 0; reg [2:0] rq = 0; wire [EB-1:0] eq;
    eq_ram #(.EB(EB), .EA(4)) e (.clk(clk), .clk2(clk2), .we(ew), .wa(ea), .d(ed), .ra(er), .rq(rq), .q(eq));
    reg [31:0] m [0:1023]; reg v [0:1023]; integer t [0:1023]; reg [8*EB-1:0] em [0:15]; reg ev [0:15]; integer et [0:15];
    reg [31:0] x [G-1:0]; reg [G-1:0] xv = 0; reg [EB-1:0] ex; reg exv = 0; integer n = 0, bad = 0, nr = 0, ne = 0;
    initial begin for (int i = 0; i < 1024; i++) v[i] = 0; for (int i = 0; i < 16; i++) ev[i] = 0; for (int g = 0; g < G; g++) ra[g] = 0; end
    always @(posedge clk) if (n > 20) begin
        for (int g = 0; g < G; g++) if (xv[g]) begin nr++; if (q[g] !== x[g]) bad++; end
        if (exv) begin ne++; if (eq !== ex) bad++; end
    end
    always @(posedge clk) begin
        n <= n + 1;
        // what this edge reads and writes
        for (int g = 0; g < G; g++) begin xv[g] <= v[ra[g]] && n > t[ra[g]] + 3; x[g] <= m[ra[g]]; end
        exv <= ev[er] && n > et[er] && !(ew && ea == er); ex <= em[er][rq * EB +: EB];
        if (we0) begin m[wa0] = wd0; v[wa0] = 1; t[wa0] = n; end
        if (we1) begin m[wa1] = wd1; v[wa1] = 1; t[wa1] = n; end
        if (ew) begin em[ea] = ed; ev[ea] = 1; et[ea] = n; end
        #1; we0 = n > 10 && $urandom % 2; we1 = n > 10 && $urandom % 2; wa0 = $urandom; wa1 = $urandom; if (wa1 == wa0) wa1 = wa0 + 1; wd0 = $urandom; wd1 = $urandom;
        for (int g = 0; g < G; g++) ra[g] = $urandom;
        ew = n > 10 && $urandom % 3 == 0; ea = $urandom; for (int i = 0; i < 8 * EB; i += 24) ed[i +: 24] = $urandom; er = $urandom; rq = $urandom;
        if (n == 5000) begin $display("RAMS constants read=%0d queue read=%0d wrong=%0d", nr, ne, bad); $finish; end
    end
endmodule
