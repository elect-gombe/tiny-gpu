# path.py NET.tr[.gz] SLACK [REGEX] : the paths of a run below SLACK, one line for each step
import re,sys,gzip
f=sys.argv[1]; t=(gzip.open(f,'rt',errors='replace') if f.endswith('gz') else open(f,errors='replace')).read(); n=0; x=re.compile(sys.argv[3] if len(sys.argv)>3 else '.')
for p in t.split('Path Summary:')[1:]:
    m=re.search(r'Slack\s*: (\S+)[\s\S]*?From\s*: (\S+)\s*\nTo\s*: (\S+)\s*\nLaunch Clk\s*: (\S+?):',p[:900])
    if not m or float(m[1])>=float(sys.argv[2]) or m[4] in('clk_ddr','clk_pix','clk_in') or not x.search(m[2]+' '+m[3]): continue
    print('==',m[1],m[2].split('/')[-1],'->',m[3].split('/')[-1]); n+=1
    for q in re.finditer(r'(\d+\.\d+)\s+(t\w+)\s+\S+\s+(\d*)\s*(\S+)\s+(sys\S+)',p[:p.find('Data Required Path')]): print('  ',q[1],q[2],q[3],q[4],q[5][-70:])
    if n>=6: break
