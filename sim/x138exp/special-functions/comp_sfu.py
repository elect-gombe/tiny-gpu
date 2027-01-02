# comp_sfu.py DIR UNIT : what the core stored (o<k>.hex) against the unit alone (UNIT: a program that reads "fn x" lines, writes the results)
import sys,subprocess,collections
d,u=sys.argv[1:3]; bad=n=0; c=collections.Counter()
for k in range(4):
    X=open(f'{d}/x{k}.txt').read(); Y=subprocess.run([u],input=X,capture_output=True,text=True).stdout.split(); O=[w for w in open(f'{d}/o{k}.hex').read().split() if w[0] not in '/@']; X=X.split('\n')
    for i in range(16):
        for t in range(256):
            f=X[256*i+t][0]; n+=1; c[f]+=1; a,b=O[512*i+t],Y[256*i+t]      # (1024 bytes a row of 16-bit words: 512 words apart where the program says so)
            if a!=b:
                bad+=1
                if bad<6: print('unlike',k,i,t,X[256*i+t],'core',a,'unit',b)
print('numbers',n,'unlike',bad,dict(c))
