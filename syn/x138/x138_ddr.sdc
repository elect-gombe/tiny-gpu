create_clock -name clk_in -period 20 -waveform {0 10} [get_ports {clk}]
create_generated_clock -name clk_gpu -source [get_ports {clk}] -master_clock clk_in -divide_by 1 [get_pins {gc.cpu_pll/CLKOUT0}]
create_generated_clock -name clk_rf -source [get_ports {clk}] -master_clock clk_in -multiply_by 2 [get_pins {gc.cpu_pll/CLKOUT2}]
// rf_2x with SWAP (DUAL = 3): no exceptions, half a cycle between the clocks both ways
create_generated_clock -name clk_mem -source [get_ports {clk}] -master_clock clk_in -multiply_by 8 [get_pins {pll/CLKOUT2}]
create_generated_clock -name clk_ddr -source [get_pins {pll/CLKOUT2}] -master_clock clk_mem -divide_by 4 [get_pins {ddr/gw3_top/u_ddr_phy_top/fclkdiv/CLKOUT}]
create_generated_clock -name clk_ser -source [get_ports {clk}] -master_clock clk_in -multiply_by 101 -divide_by 40 [get_pins {vpll/CLKOUT0}]
create_generated_clock -name clk_pix -source [get_ports {clk}] -master_clock clk_in -multiply_by 101 -divide_by 200 [get_pins {vpll/CLKOUT1}]
// ddr_ports.sv crosses by Gray counters and queues; the controller's own crossing to the memory's clock (the CALIB pins of its input registers) is left
// out as in Sipeed's examples for this board (ddr_memory, cam_dvi)
set_clock_groups -asynchronous -group [get_clocks {clk_gpu clk_rf}] -group [get_clocks {clk_ddr}] -group [get_clocks {clk_mem}] -group [get_clocks {clk_in}] -group [get_clocks {clk_ser clk_pix}]
report_timing -setup -from_clock [get_clocks {clk_gpu}] -to_clock [get_clocks {clk_gpu}] -max_paths 100 -max_common_paths 1
report_timing -setup -from_clock [get_clocks {clk_rf}] -to_clock [get_clocks {clk_rf}] -max_paths 20 -max_common_paths 1

report_timing -setup -from_clock [get_clocks {clk_gpu}] -to_clock [get_clocks {clk_rf}] -max_paths 20 -max_common_paths 1
report_timing -setup -from_clock [get_clocks {clk_rf}] -to_clock [get_clocks {clk_gpu}] -max_paths 40 -max_common_paths 1
report_timing -setup -from_clock [get_clocks {clk_ddr}] -to_clock [get_clocks {clk_ddr}] -max_paths 40 -max_common_paths 1
