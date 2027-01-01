# dropcopy.py IN.vg OUT.vg REGEX [PREFIX] : takes single copies (by the name of the copy) out again: their loads go back to the first driver
import re,sys
t=open(sys.argv[1],newline='').read(); nl='\r\n' if '\r\n' in t[:400] else '\n'; t=t.replace('\r\n','\n'); pre=sys.argv[4] if len(sys.argv)>4 else 'kc'; n=0
for m in list(re.finditer(r'(?m)^  (\w+) (%s\d+_\w+) \(\n((?:    \..*\n)+?)\);\n((?:defparam \2\..*\n)*)'%pre,t)):
    if not re.search(sys.argv[3],m[2]): continue
    new=re.search(r'\.[QF]\((%s\d+_\w+)\)'%pre,m[3])[1]; s=t.rfind('\nmodule ',0,t.index(m[0])); e=t.index('\nendmodule',s); b=t[s:e]
    old=m[2].split('_',1)[1]; rest=m[3].replace(new,'@'); c=[x for x in re.finditer(r'(?m)^  %s (\\\S+ |\w+) *\(\n((?:    \..*\n)+?)\);'%m[1],b) if re.sub(r'\W','_',x[1].strip().lstrip('\\'))==old and x[1].strip()!=m[2]]
    c=[x for x in c if re.sub(r'(\.[QF]\().*?(\))',r'\1@\2',x[2],count=1)==re.sub(r'(\.[QF]\().*?(\))',r'\1@\2',m[3],count=1)]; assert len(c)==1,(m[2],len(c))
    net=re.search(r'\.[QF]\((.*?)\)',c[0][2])[1]; b=b.replace(m[0],'').replace('wire %s;\n'%new,''); b=b.replace('(%s)'%new,'(%s)'%net); assert new not in b; t=t[:s]+b+t[e:]; n+=1; print('taken out',m[2],'->',net)
open(sys.argv[2],'w',newline='').write(t.replace('\n',nl)); print(n)
