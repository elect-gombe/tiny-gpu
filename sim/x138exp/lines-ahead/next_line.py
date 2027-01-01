# next_line.py (where the sources lie, simulation only): a read that misses in the data cache asks for the line behind it too. +PFM=0: off, 1: at a miss, 2: also when a line that was fetched that way is used first;
# +PFF=n: only with n places of the miss queue free (of NB). One wish is kept (the newest). The tags are looked at in the copy that the sweep has (nobody else reads it while the programs run)
f='dcache_dp.sv'; t=open(f,newline='').read().replace('\r','')
i=t.index('module dcache_dp #('); j=t.index('endmodule',i); m=t[i:j]
def r(a,c):
    global m
    assert m.count(a)==1,(a,m.count(a)); m=m.replace(a,c)
r("        assign als = swc && !act && !qv[ha] && !kp[ha]; wire alc = al2 || als, swp = st == S_SWEEP;","""        assign als = swc && !act && !qv[ha] && !kp[ha]; wire alc = al2 || als || pfa, swp = st == S_SWEEP;
        integer pfm = 0, pff = 4, pn = 0, pu = 0, pd = 0, pe = 0, pb_ = 0; initial begin if ($value$plusargs("PFM=%d", pfm)) ; if ($value$plusargs("PFF=%d", pff)) ; end
        reg pw; reg [MA-LW-1:0] pl; reg [(1<<IX)-1:0] pp; wire [IX-1:0] px = pl[IX-1:0], ax = a2[0][LW+1 +: IX]; wire [TW+2:0] pt = tags[px];
        wire pq; reg [NB-1:0] pqe; always @(*) for (int q = 0; q < NB; q = q + 1) pqe[q] = (qv[q] || kp[q]) && qi[q] == px; assign pq = |pqe;
        wire phit = pt[TW] && pt[TW-1:0] == pl[MA-LW-1:IX] && !pt[TW+2];
        wire pok = pw && st == S_RUN && !pin && !pfl && !qv[ha] && !kp[ha] && (NB - $countones(qv | kp)) >= pff && !put && !twe && !(v2 && ax == px);      // (not beside anything that changes a tag or looks at this line)
        wire pfa = pok && !phit && !pq; wire puse = run2 && any2 && !w2 && pp[ax] && (hit[0] || im);
        always @(posedge clk) if (rst_q || st == S_CLR) begin pw <= 1'b0; pp <= '0; end else begin
            if (pok || pin) pw <= 1'b0; if (pok && (phit || pq)) pd <= pd + 1;
            if (pfa) begin pp[px] <= 1'b1; pn <= pn + 1; if (pp[px]) pe <= pe + 1; if (pt[TW+1] && pt[TW]) pb_ <= pb_ + 1; end
            if (al2) begin if (pp[ax]) pe <= pe + 1; pp[ax] <= 1'b0; end
            if (puse) begin pp[ax] <= 1'b0; pu <= pu + 1; end
            if (pfm > 0 && ((al2 && !w2) || (pfm > 1 && puse)) && !pin) begin pw <= 1'b1; pl <= a2[0][MA:LW+1] + 1'b1; end
        end
        final $display("NEXT lines asked for ahead %0d, used %0d, pushed out unused %0d, there already %0d, a changed line had to go %0d", pn, pu, pe, pd, pb_);""")
r("qd[ha] <= swp || old_d[0]; ql[ha] <= !swp && !w2; qs[ha] <= swp; qi[ha] <= swp ? li : a2[0][LW+1 +: IX];","qd[ha] <= pfa ? pt[TW+1] && pt[TW] : swp || old_d[0]; ql[ha] <= pfa || (!swp && !w2); qs[ha] <= pfa || swp; qi[ha] <= pfa ? px : swp ? li : a2[0][LW+1 +: IX];")
r("qo[ha] <= swp ? old_t0 : old_t[0]; qn[ha] <= swp ?","qo[ha] <= pfa ? pt[TW-1:0] : swp ? old_t0 : old_t[0]; qn[ha] <= pfa ? {1'b0, pl[MA-LW-1:IX]} : swp ?")
open(f,'w',newline='').write(t[:i]+m+t[j:])
