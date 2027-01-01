# dq.py FOLDER : prints what the data cache asks the DDR3 for, and why lanes are sent back
import sys
f=sys.argv[1]+'/dcache_dp.sv'; t=open(f,newline='').read().replace('\r',''); a="        reg [NB-1:0] sl; always @(posedge clk) begin      // (sl: asked for, not here yet)\n"; assert t.count(a)==1
t=t.replace(a,"""        integer ti [0:NB-1], ta [0:NB-1]; integer cy = 0, c_hit = 0, c_im = 0, c_km = 0, c_ful = 0, c_fk = 0, c_ml = 0, c_ms = 0, c_cm = 0, c_oc = 0, c_hl = 0; always @(posedge clk) begin cy = cy + 1; if (!rst_q) begin
            if (run2 && any2) begin if (im) c_im = c_im + 1; else if (hit[0] || nof0) c_hit = c_hit + 1; else if (km) c_km = c_km + 1; else if (ful) begin if (qv[ha]) c_ful = c_ful + 1; else c_fk = c_fk + 1; end else if (w2) c_ms = c_ms + 1; else c_ml = c_ml + 1; end
            if (v2 && s2h) c_cm = c_cm + 1; c_oc = c_oc + $countones(qv); if (v2 && !(run2)) c_hl = c_hl + 1;
            if (al2) ta[ha] = cy; if (rok) begin $display("DQ %0d R %0d %0d", cy, rad, cy - ta[hr]); ti[hr] = cy; end if (wok && !rok) $display("DQ %0d W %0d 0", cy, vad[vw]); if (fe) $display("DF %0d %0d %0d", cy, {qn[hf][TW-1:0], qi[hf]}, cy - ti[hf]); end end
        final $display("DC hits %0d sent back: under way %0d kept %0d full %0d full-kept %0d; misses: loads %0d stores %0d; stage 2 held %0d; misses under way (sum) %0d", c_hit, c_im, c_km, c_ful, c_fk, c_ml, c_ms, c_hl, c_oc);
"""+a)
open(f,'w',newline='').write(t)
