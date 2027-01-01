t=open('raster_x.sv',newline='').read().replace('\r',''); a="    // constant memory: 2 banks"; assert t.count(a)==1
t=t.replace(a,"""    integer qdf; initial qdf = $fopen("quads.txt", "w");
    always @(posedge clk) if (!reset) for (int p = 0; p < 2; p = p + 1) if (qt[p]) $fwrite(qdf, "%0d %0d %0d %0d %0d\\n", q_slot_d, 32'(qi_d[p][2*CB + 4 +: SLB]), 32'(qi_d[p][CB-1:0]), 32'(qi_d[p][CB +: CB]), 32'(qi_d[p][2*CB +: 4]));
    integer q_slot_d; always @(posedge clk) q_slot_d <= reset ? 0 : (bw_we && bw_k == 4'd0) ? q_slot_d + 1 : q_slot_d;
"""+a); open('raster_x.sv','w',newline='').write(t)
