# rexport2.py NETLIST.vg PLACED.db TOP GRAPH.bin OUT.net : every connection that needs the general
# wires, as nodes of the graph
# line per net: source node, then per sink a list of nodes any one of which will do ("|" = or);
# several entries when a pin sits on more wires
import sys, os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))) + '/lib')
from connections import export_nets

export_nets(*sys.argv[1:6])
