create_clock -name clk_in -period 20 -waveform {0 10} [get_ports {clk}]
create_generated_clock -name clk_gpu -source [get_ports {clk}] -master_clock clk_in -divide_by 1 [get_pins {pll/CLKOUT0}]
create_generated_clock -name clk_rf -source [get_ports {clk}] -master_clock clk_in -multiply_by 2 [get_pins {pll/CLKOUT1}]
// rf_2x: what goes to or from the logic on clk is taken / changes at the shared edge only
set_multicycle_path -setup -end 2 -from [get_clocks {clk_gpu}] -to [get_clocks {clk_rf}]
set_multicycle_path -hold -end 1 -from [get_clocks {clk_gpu}] -to [get_clocks {clk_rf}]
set_multicycle_path -setup -start 2 -from [get_clocks {clk_rf}] -to [get_clocks {clk_gpu}]
set_multicycle_path -hold -start 1 -from [get_clocks {clk_rf}] -to [get_clocks {clk_gpu}]
report_timing -setup -from_clock [get_clocks {clk_gpu}] -to_clock [get_clocks {clk_gpu}] -max_paths 100 -max_common_paths 1
report_timing -setup -from_clock [get_clocks {clk_rf}] -to_clock [get_clocks {clk_rf}] -max_paths 20 -max_common_paths 1
