# special_functions.py [DIR]: behind reciprocal_goes_on.py 16 (one unit) or 8 (two): FRCP's unit becomes sfu.sv (1 / x, 1 / sqrt, sqrt, 2 ^ x, log2, sin, cos of turns): FRCP:n.32 rd, rs, n = ins[34:32]; the parameter SFU (gpu.sv), 0 = as before. Three cycles more.
# wants sfu.sv and sfu_tab.sv among the sources
import sys,os
d=sys.argv[1] if len(sys.argv)>1 else '.'
def ed(f,R):
    p=os.path.join(d,f); t=open(p,newline='').read(); crlf='\r\n' in t; t=t.replace('\r\n','\n')
    for a,b in R: assert t.count(a)==1,(f,t.count(a),a[:90]); t=t.replace(a,b)
    open(p,'w',newline='').write(t.replace('\n','\r\n') if crlf else t); print(f,'ok')
ed('core_pipe_wide.sv',[
("    parameter RCN = 0, ","    parameter SFU = 0,              // (RCN) 1: the unit knows more than 1 / x (sfu.sv): FRCP's ins[34:32] say what; 3 cycles more\n    parameter RCN = 0, "),
("RK = RN ? RCN : 4;","RK = RN ? RCN + (SFU != 0 ? 3 : 0) : 4;"),
(".RCN(RCN), .FAST(DSP1),",".RCN(RCN), .SFU(SFU), .FAST(DSP1),"),
])
ed('fp_exec.sv',[
("    parameter RCN = 0, ","    parameter SFU = 0,         // (RCN) 1: sfu.sv instead of frcp.sv, which function: fk_p; 3 cycles more\n    parameter RCN = 0, "),
("    localparam RL = (RCN != 0) ? RCN : 4;\n`else\n    localparam RL = 4, RCN = 0;\n`endif\n    reg [RL-1:0] rcq; ","    localparam RL = (RCN != 0) ? RCN : 4, RQ = RL + (SFU != 0 ? 3 : 0);\n`else\n    localparam RL = 4, RCN = 0, RQ = 4;\n`endif\n    reg [RQ-1:0] rcq; "),
("rcq[RL-1];\n    always @(posedge clk) rcq <= reset ? '0 : RL'({rcq, rcps});","rcq[RQ-1];\n    always @(posedge clk) rcq <= reset ? '0 : RQ'({rcq, rcps});"),
("reg rc_fmt; ","reg rc_fmt; reg [2:0] rc_fn; "),
("rc_fmt <= f_fmt0; end","rc_fmt <= f_fmt0; rc_fn <= fk_s; end"),
("for (genvar u = 0; u < NFP / RL; u = u + 2)","if (SFU == 0) for (genvar u = 0; u < NFP / RL; u = u + 2)"),
("            frcp #(.TABREG(1), .XREG(1)) u_rcp (.clk(clk), .fmt(1'b1), .x({sx[0], 6'd0}), .r0_in(r0[u]), .y(y));\n            for (genvar l = 0; l < RL;","            if (SFU != 0) begin : sf sfu u_sfu (.clk(clk), .fn(rc_fn), .x({sx[0], 6'd0}), .y(y)); end\n            else begin : rc frcp #(.TABREG(1), .XREG(1)) u_rcp (.clk(clk), .fmt(1'b1), .x({sx[0], 6'd0}), .r0_in(r0[u]), .y(y)); end\n            for (genvar l = 0; l < RL;"),
])
import re
N=re.search(r'\.RCN\((\d+)\),',open(os.path.join(d,'gpu.sv')).read())[1]      # a unit every N lanes: 8 or 16
ed('gpu.sv',[(".RCN(%s),"%N,".RCN(%s), .SFU(1),"%N)])
