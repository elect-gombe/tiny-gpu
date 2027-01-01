// widest.mjs DATA PLACE MORE.json [N] : which nets are crossed by the most late connections when the margins of MORE are on
import fs from 'fs'; const A='file:///C:/fpga/gpu-place/';
globalThis.fetch=async(u)=>{const b=fs.readFileSync(new URL(A+u));return{ok:true,json:async()=>JSON.parse(b),arrayBuffer:async()=>b.buffer.slice(b.byteOffset,b.byteOffset+b.length),text:async()=>b.toString()}};
const c=await import(A+'core.js'),[dn,pl,mo,N=25]=process.argv.slice(2),d=await c.load('data/'+dn+'/'),{ca,cnet,np0,cfix,cmore}=d.a,nm=fs.readFileSync(new URL(A+'data/'+dn+'/names.txt'),'utf8').split('\n'),b=fs.readFileSync(pl),pos=new(d.pos0.constructor)(b.buffer.slice(b.byteOffset,b.byteOffset+b.length));
for(const[j,ns,l]of JSON.parse(fs.readFileSync(mo))){cmore[j]=ns;d.d0[j]=l;}d.sta.run(pos,12.5);const W=new Map();
for(let j=0;j<cnet.length;j++){const n=cnet[j];if(n<0||cfix[j]>=0)continue;const s=d.sta.slack[j];if(!(s<0))continue;const f=np0[n+1]-np0[n]-1;if(f<8)continue;const w=W.get(n)??{f,k:0,s:0,w:9,a:ca[j]};w.k++;w.s+=s;w.w=Math.min(w.w,s);W.set(n,w);}
for(const w of[...W.values()].sort((p,q)=>p.w-q.w).slice(0,+N))console.log(w.w.toFixed(2).padStart(6),'late loads',String(w.k).padStart(4),'of',String(w.f).padStart(4),nm[w.a].replace(/^sys\/(gpu_instance\/)?/,''));
