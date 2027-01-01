# blk24.py IN.s OUT.s : the block's first thread is 24 * its number, not 16
import sys,re
t=open(sys.argv[1]).read().replace('\r',''); n=re.sub(r'SHL (R\d+), R29, #4\b',r'MUL \1, R29, #24',t); assert t!=n and n.count('R29')==1,(sys.argv[1],n.count('R29')); open(sys.argv[2],'w').write(n)
