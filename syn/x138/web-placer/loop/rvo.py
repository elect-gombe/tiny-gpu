# rvo.py CST : the four registers that reset the HDMI serialisers must stay beside their pins (rows 57-61, 100-104, columns 179-180), or one colour starts later than the others
import re,sys
L=dict(re.findall(r'INS_LOC "(rvo_\d_s0)" R(\d+C\d+)',open(sys.argv[1]).read())); bad=[]
for i in range(4):
    r,c=map(int,L.get('rvo_%d_s0'%i,'0C0').split('C')); lo,hi=(57,61) if i==2 else (100,104)
    if not(lo<=r<=hi and c>=179): bad.append((i,r,c))
print('HDMI reset registers', 'right' if not bad else 'TOO FAR %s'%bad); sys.exit(bool(bad))
