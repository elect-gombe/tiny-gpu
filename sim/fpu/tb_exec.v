`timescale 1ns/1ns
// fp_exec test: one instruction every GAP cycles; vec line = {op, 000 fmt, 00 sub, rs0..3, rt0..3}
module tb;
    parameter N = 1000; parameter GAP = 2; parameter NFP = 2;
    reg clk = 0, reset = 1;
    reg [267:0] vec [0:N-1];
    reg start = 0; reg [3:0] op; reg fmt; reg [1:0] sub; reg [1:0] w; reg [3:0] rd;
    reg [127:0] rs, rt;
    wire busy, done, wide; wire [1:0] dw; wire [3:0] dop, drd; wire [127:0] res; wire [2:0] nzp;
    fp_exec dut (.clk(clk), .reset(reset), .start_p(start), .w_p(w), .op_p(op),
        .fmt_p(fmt), .sub_p(sub), .rd_p(rd), .rs_p(rs), .rt_p(rt), .busy(busy), .done(done), .done_w(dw), .done_op(dop),
        .done_rd(drd), .done_wide(wide), .res(res), .done_nzp(nzp));
    integer i, k, f, sent, got, cyc;
    initial begin
        $readmemh("vec.hex", vec);
        f = $fopen("out.txt", "w");
        #1 clk = 1; #1 clk = 0; reset = 0;
        sent = 0; got = 0; cyc = 0;
        while (got < N && cyc < N * (GAP + 8)) begin
            start = 0;
            if (sent < N && cyc % GAP == 0) begin
                if (busy) $display("ERROR start while busy");
                start = 1;
                {op, fmt, sub} = {vec[sent][267:264], vec[sent][260], vec[sent][257:256]};
                for (k = 0; k < 4; k = k + 1) begin
                    rs[32*k +: 32] = vec[sent][255 - 32*k -: 32];
                    rt[32*k +: 32] = vec[sent][127 - 32*k -: 32];
                end
                w = sent[1:0]; rd = sent[5:2];
                sent = sent + 1;
            end
            #1;
            if (done) begin
                if (dw != got[1:0] || drd != got[5:2]) $display("ERROR tag %0d", got);
                $fdisplay(f, "%h %h %h %h %b %b", res[31:0], res[63:32], res[95:64], res[127:96], nzp, wide);
                got = got + 1;
            end
            clk = 1; #1 clk = 0; cyc = cyc + 1;
        end
        $fclose(f);
        $display("got %0d", got);
        $finish;
    end
endmodule
