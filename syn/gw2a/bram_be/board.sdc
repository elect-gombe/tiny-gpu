create_clock -name clk27 -period 37.037 [get_ports {clk}]
create_generated_clock -name c63 -source [get_ports {clk}] -master_clock clk27 -divide_by 3 -multiply_by 7 [get_pins {pll/CLKOUTD}]
report_timing -hold -from_clock [get_clocks {c63}] -to_clock [get_clocks {c63}] -max_paths 25 -max_common_paths 1
