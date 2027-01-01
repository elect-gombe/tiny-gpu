#!/usr/bin/env python3
# cardfs.py SECTORS OUT: an empty ext4 for the second part of a card of SECTORS sectors (/sys/block/mmcblk0/size), only its written pieces, for "sdboot DEVICE files OUT" (the board's own mke2fs knows no journal)
import sys,os,struct,subprocess,tempfile
n=(int(sys.argv[1])&~7)-(2048+2*131072); t=tempfile.NamedTemporaryFile(); os.truncate(t.name,n*512)
subprocess.run(['mke2fs','-q','-F','-t','ext4','-L','tang','-m','0','-N',str(min(131072,n//32)),'-O','^64bit,^metadata_csum','-J','size='+str(16 if n>1<<22 else 4),'-E','lazy_itable_init=1,root_owner=0:0',t.name],check=True)
o=open(sys.argv[2],'wb'); o.write(struct.pack('<II',0x31465354,n)); f=os.open(t.name,os.O_RDONLY); at=0; C=4096; total=0
while True:
    try: a=os.lseek(f,at,os.SEEK_DATA)
    except OSError: break
    at=os.lseek(f,a,os.SEEK_HOLE); b=os.pread(f,at-a,a) if at-a<1<<28 else sys.exit('too much'); k=0
    while k<len(b):
        z=not any(b[k:k+C]); e=k
        while e<len(b) and (not any(b[e:e+C]))==z: e+=C
        e=min(e,len(b)); o.write(struct.pack('<II',(a+k)//512,(e-k)//512|z<<31)); total+=e-k
        if not z: o.write(b[k:e])
        k=e
o.close(); print(os.path.getsize(sys.argv[2]),'bytes for',total,'written of',n*512)
