"""One path of Gowin's timing report, a line a cell. Usage: path.py DIR N"""
import re, sys
t = open(sys.argv[1] + '/prj/impl/pnr/prj.tr').read()
t = t[t.rindex('3.3.1 Setup Analysis Report'):]
p = re.split(r'\n\s*Path\d+\s*\n', t)[int(sys.argv[2])]
print(re.search(r'Slack\s*: \S+', p)[0])
a = p[p.index('Data Arrival Path'):p.index('Data Required Path')]
net = 0
for m in re.finditer(r'^\s*([\d.]+)\s+([\d.]+)\s+(t\w+)\s+\S+\s+(\d+)\s+(\S+)\s+(\S+)', a, re.M):
    if m[3] == 'tNET': net = float(m[2]); continue
    print('%7s cell %5s net %5.2f fan %-4s %-14s %s' % (m[1], m[2], net, m[4], m[5], m[6].replace('sys/gpu_instance/', '').replace('wide.core_instance/', '').replace('rast.raster_instance/', '')))
