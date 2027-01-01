import sys,os
N=['answers','waits for registers','line is there','miss, nobody behind','miss, goes aside','miss, no place','miss, order','','R cannot take','before 1st','between','idle, others wait','idle']
for d in sys.argv[1:]:
    print(d)
    for l in open(os.path.expanduser(d)+'/log.txt',errors='replace'):
        if l.startswith('LSU '):
            a,b,c=l[4:].split('|'); s,k=a.split(); v=list(map(int,b.split())); o=list(map(int,c.split()))
            if o[0]<100: continue
            print(f"stage {s} {'ST' if k=='1' else 'LD'}: {o[0]} ops, {sum(v)} cycles, {sum(v)/o[0]:.1f} an op, answers {o[1]/o[0]:.1f} cycles {o[2]/o[0]:.1f} lanes, aside {o[3]}: "+', '.join(f'{N[i]} {v[i]/o[0]:.1f}' for i in range(13) if v[i]/o[0]>.05))
