create_clock -name clk_in -period 17.6 -waveform {0 8.8} [get_ports {clk}]
create_generated_clock -name clk_gpu -source [get_ports {clk}] -master_clock clk_in -divide_by 1 [get_pins {pll/CLKOUT0 pll/CLKOUT1}]
set_max_delay -from [get_regs {*frf.rf_mid_s* *frf.lane*.?rfx.?rf/wd_r_* *frf.lane*.?rfx.?rf/wa_r_* *frf.lane*.?rfx.?rf/we_r_* *frf.tg*}] 8.8
report_timing -setup -from [get_regs {*frf.rf_mid_s* *frf.lane*.?rfx.?rf/wd_r_* *frf.lane*.?rfx.?rf/wa_r_* *frf.lane*.?rfx.?rf/we_r_* *frf.tg*}] -max_paths 100 -max_common_paths 1
report_timing -setup -from_clock [get_clocks {clk_gpu}] -to_clock [get_clocks {clk_gpu}] -max_paths 200 -max_common_paths 1
report_timing -hold -from [get_regs {*frf.rf_mid_s* *frf.lane*.?rfx.?rf/wd_r_* *frf.lane*.?rfx.?rf/wa_r_* *frf.lane*.?rfx.?rf/we_r_* *frf.tg*}] -max_paths 25 -max_common_paths 1
report_timing -hold -from_clock [get_clocks {clk_gpu}] -to_clock [get_clocks {clk_gpu}] -max_paths 50 -max_common_paths 1
