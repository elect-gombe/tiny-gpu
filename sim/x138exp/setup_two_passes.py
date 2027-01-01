# ap.py SRC OUT: mmd_sh.cpp with the setup in two passes: mmd_cull (what is seen, and a list of it) and mmd_heavy (the records of those in the list)
import sys
t=open(sys.argv[1],newline='').read().replace('\r\n','\n')
i=t.index('#define PAIR(at, LINE, SIDES)'); j=t.index('    if (VOTED(seen - 1)) return;',i); p=t[i:j]; k=p.index('    int v1_ =')
a=p[:k]; box=p[k:].rstrip().rstrip('\\').rstrip()
a=a.replace('#define PAIR(at, LINE, SIDES)','#define PAIR_OF(Q_, at, LINE, SIDES)').replace('int q = index() + framei(2);','int q = Q_;'); assert 'Q_;' in a
a=a.rstrip().rstrip('\\').rstrip()
s=t.index('KERNEL(mmd_setup)() {'); e=t.index('\n}\n',s)+3; m=t[s:e]
m=m.replace('KERNEL(mmd_setup)','KERNEL(mmd_heavy)'); l=[x for x in m.split('\n') if 'PAIR(PAIRS' in x]; assert len(l)==1
m=m.replace(l[0],'    int in_list = get(0x1E0000, (index() + framei(2)) * 2), seen = in_list >= 0; PAIR_OF(seen ? in_list : 0, PAIRS, a & 0x8000 ? NVERT * 2 : 0, 1)')
new=a+'\n#define BOX \\\n'+box+'\n'+m+'''KERNEL(mmd_cull)() {
    PAIR_OF(index() + framei(2), PAIRS, a & 0x8000 ? NVERT * 2 : 0, 1)
    BOX
    if (seen) put(0x1E4000, q, q);                                     // (APPEND would give the place: as many words, no further apart than these)
}
'''
open(sys.argv[2],'w').write(t+'\n'+new)
