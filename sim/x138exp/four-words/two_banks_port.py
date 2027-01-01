# two_banks_port.py TWO-BANKS.diff BK : in a folder with the sources side by side: two-banks.diff on the newer source (two hunks by hand), one_core.sv's BK set
import sys,subprocess,os,re,shutil
d,bk=os.path.abspath(sys.argv[1]),sys.argv[2]; T=open(d,newline='').read().replace('\r',''); P=re.split(r'(?m)^(?=diff --git )',T)[1:]
def sub(f,l):
    t=open(f,newline='').read().replace('\r','')
    for a,b in l: assert t.count(a)==1,(f,t.count(a),a); t=t.replace(a,b)
    open(f,'w',newline='').write(t)
for p in P:
    f=os.path.basename(re.match(r'diff --git a/(\S+)',p).group(1))
    if not os.path.exists(f): print('not here:',f); continue
    t=open(f,newline='').read().replace('\r',''); open(f,'w',newline='').write(t)
    r=subprocess.run(['patch','--no-backup-if-mismatch','-r','-',f],input=p,text=True,capture_output=True).stdout; print(f,len(re.findall('FAILED at',r)),'by hand')
sub('gpu.sv',[("parameter P2L = 0, parameter P2S = 0, parameter AHD","parameter P2W = 1, parameter P2L = 0, parameter P2S = 0, parameter AHD")])
t=open('band_host_system.sv').read(); n=t.count('gpu #(.PXG(PXG), .CVG(CVG), .AHD(AHD),') ; i=t.index('.AHD(AHD)',t.index('    gpu #(')); t=t[:i]+'.P2W(P2W), '+t[i:]; a='.dm_q2(dm_q2), .dm_sl(dm_sl)'; i=t.index(a,t.index(') gpu_instance (')); t=t[:i]+'.dm_qs(dm_qs), '+t[i:]; open('band_host_system.sv','w',newline='').write(t)
sub('one_core.sv',[('.BK(1)','.BK(%s)'%bk)])
