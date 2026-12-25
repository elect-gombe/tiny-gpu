# gnet.py OUT DESIGN.pickle NETLIST.vg TR.pickle [ROUTE NAMES] : the circuit for the simulator.
# every input pin twice: its source by the synthesized netlist, and the source found by following
# OUR wires back from the pin (or by the fixed neighbour links); with slow and fast delays
import os, sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))) + '/lib')
import circuit

circuit.load(sys.argv[2:], sdf=os.environ.get('SDF'))
circuit.write(sys.argv[1])
