# mut.py K: a fault put into the reciprocals' control, to see that the tests find it
import sys
M={'warp':[('ib_rcp[gw] || (rc_w[gw] && ib_fp[gw])','ib_rcp[gw]'),('n_rf[RSVN-1-CVD] || (rc_w[gw] && n_fp)','n_rf[RSVN-1-CVD]')],'v2':[('(rc_i || rcp_hist[0] || (!RN','(rc_i || (!RN')],'v4':[('(RN && rcp_hist[2])',"1'b0")],
'port':[('if (RK > 4) iss_rf[RSVN-1-CVD] = rc_v;',"if (RK > 4) iss_rf[RSVN-1-CVD] = 1'b0;")],'next':[('rc_busy && (ib_rcp[gw] || (rc_w[gw] && ib_fp[gw]))','rc_busy && rc_w[gw] && ib_fp[gw]'),('rc_busy && (n_rf[RSVN-1-CVD] || (rc_w[gw] && n_fp))','rc_busy && rc_w[gw] && n_fp')]}
t=open('core_pipe_wide.sv',newline='').read()
for a,b in M[sys.argv[1]]: assert t.count(a)==1,(t.count(a),a); t=t.replace(a,b)
open('core_pipe_wide.sv','w',newline='').write(t)
