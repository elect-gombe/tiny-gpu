create_clock -name clk_in -period 20 -waveform {0 10} [get_ports {clk}]
create_generated_clock -name clk_gpu -source [get_ports {clk}] -master_clock clk_in -divide_by 1 [get_pins {pll/CLKOUT0}]
create_generated_clock -name clk_rf -source [get_ports {clk}] -master_clock clk_in -multiply_by 2 [get_pins {pll/CLKOUT1}]
// rf_2x with SWAP (DUAL = 3): no exceptions, half a cycle between the clocks both ways
report_timing -setup -from_clock [get_clocks {clk_gpu}] -to_clock [get_clocks {clk_gpu}] -max_paths 100 -max_common_paths 1
report_timing -setup -from_clock [get_clocks {clk_rf}] -to_clock [get_clocks {clk_rf}] -max_paths 20 -max_common_paths 1

report_timing -setup -from_clock [get_clocks {clk_gpu}] -to_clock [get_clocks {clk_rf}] -max_paths 20 -max_common_paths 1
report_timing -setup -from_clock [get_clocks {clk_rf}] -to_clock [get_clocks {clk_gpu}] -max_paths 40 -max_common_paths 1
