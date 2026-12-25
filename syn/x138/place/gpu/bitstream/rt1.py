# usage rt1.py FILE.fs : reads the switches Gowin set in a bitstream and follows every used cell
# input back to its driver
# with the Apicula wire model. Every path must end at a block output (or VCC/VSS/clock); a path that
# breaks off = a hole in the data.
import os, sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))) + '/lib')
from switches import follow_inputs, read_switches

follow_inputs(read_switches(sys.argv[1]))
