# sta.py DESIGN.pickle NETLIST.vg TR.pickle [ROUTE NAMES] : setup timing of the whole chip with
# Gowin's delay tables.
# without ROUTE: Gowin's own routing (in the pickle), and the result is held against its report;
# with ROUTE: rroute's result on the same placement
# env: HOLD=0 no hold, SDF=file and SOAC=ns take Gowin's own wire delays, CRITOUT=file writes the
# urgencies for the router (NAMES, TOPSLACK, FBOUT), W wires per tile
import os, sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))) + '/lib')
import analysis

E = os.environ.get
analysis.run(sys.argv[1:], hold=E('HOLD', '1') == '1', crit=E('CRITOUT'), sdf=E('SDF'))
