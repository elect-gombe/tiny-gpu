# counts, in core_pipe_wide.sv (FP32 pipe with RCS): the cycles in which nothing issues and a warp is held only by the stop after an FRCP
t=open('core_pipe_wide.sv',newline='').read(); nl='\r\n' if '\r\n' in t else '\n'
k=t.index('    integer nw_c;'); assert t.count('    integer nw_c;')==1
add='''    reg [WARPS-1:0] zf; reg [WB-1:0] zw; reg [63:0] z_run = 0, z_iss = 0, z_rcp = 0, z_fp = 0, z_any = 0, z_idle = 0, z_idf = 0, z_ido = 0; wire [WARPS-1:0] zb, zo;
    always @(posedge clk) begin zf <= {WARPS{!rst_q && (sh_n || ((FPP > 1) && (|fph_n[(FPP > 1 ? FPP - 2 : 0):0])))}} | ((CVD != 0 && !rst_q && issue_fire) ? iss_oh & ib_cvs : WARPS'(0)); if (issue_fire && iss_rcp) zw <= issue_w; end
    for (genvar z = 0; z < WARPS; z = z + 1) begin : zz
        assign zb[z] = can_issue[z] && !(SWAP && s1_b) && ib_fp[z] && fpw[z] && !zf[z] && !(!ib_fmul[z] && muw[z]) && !(CVD != 0 && ib_cvs[z] && cvw[z]);      // held by nothing but the stop
        assign zo[z] = zb[z] && !ib_rcp[z] && WB'(z) != zw;      // .. it is no reciprocal, and another warp's
    end
    always @(posedge clk) if (!rst_q && (|running)) begin
        z_run <= z_run + 1; z_iss <= z_iss + 64'(issue_fire); z_rcp <= z_rcp + 64'(issue_fire && iss_rcp); z_fp <= z_fp + 64'(issue_fire && iss_fp); z_any <= z_any + 64'(|zb);
        z_idle <= z_idle + 64'(!issue_fire && (|zb)); z_idf <= z_idf + 64'(!issue_fire && (|(zb & ~ib_rcp))); z_ido <= z_ido + 64'(!issue_fire && (|zo)); end
    final $display("RCPSTOP run %0d issued %0d fp %0d frcp %0d held %0d idle_held %0d not_frcp %0d other_warp %0d", z_run, z_iss, z_fp, z_rcp, z_any, z_idle, z_idf, z_ido);
'''.replace('\n',nl)
open('core_pipe_wide.sv','w',newline='').write(t[:k]+add+t[k:]); print('counter in')
