// against.mjs DATA PLACE SLACKS.json : the estimate of the ends of paths against Gowin's slack
import fs from 'fs';const A='C:/fpga/gpu-place/';
globalThis.fetch=async(u)=>{const b=fs.readFileSync(A+u);return{ok:true,json:async()=>JSON.parse(b),arrayBuffer:async()=>b.buffer.slice(b.byteOffset,b.byteOffset+b.length),text:async()=>b.toString()}};
const c=await import('file:///'+A+'core.js'),[dn,pl,sj]=process.argv.slice(2),d=await c.load('data/'+dn+'/'),nm=fs.readFileSync(A+'data/'+dn+'/names.txt','utf8').split('\n'),{ca,cb}=d.a,b=fs.readFileSync(pl),pos=new(d.pos0.constructor)(b.buffer.slice(b.byteOffset,b.byteOffset+b.length));const q=d.sta.run(pos,12.5);
const at=new Map(nm.map((n,i)=>[n,i])),end=new Map();for(let j=0;j<ca.length;j++){const s=d.sta.slack[j];if(!(s>=(end.get(cb[j])??99)))end.set(cb[j],s);}
const P=[];for(const[n,s]of Object.entries(JSON.parse(fs.readFileSync(sj)))){const i=at.get(n);if(i!==undefined&&end.has(i))P.push([end.get(i),s,n]);}
const m=k=>P.reduce((t,p)=>t+p[k],0)/P.length,a=m(0),g=m(1),cov=P.reduce((t,p)=>t+(p[0]-a)*(p[1]-g),0),va=P.reduce((t,p)=>t+(p[0]-a)**2,0),vg=P.reduce((t,p)=>t+(p[1]-g)**2,0);
console.log(dn,'speed',q.mhz.toFixed(1),'late',q.late,'| ends',P.length,'mean estimate',a.toFixed(2),'Gowin',g.toFixed(2),'correlation',(cov/Math.sqrt(va*vg)).toFixed(3),'estimate better by over 3 ns:',P.filter(p=>p[0]-p[1]>3).length);
P.sort((a,b)=>b[0]-b[1]-a[0]+a[1]);const seen=new Set();for(const p of P){const k=p[2].replace(/\d+/g,'#');if(seen.has(k))continue;seen.add(k);console.log('  ',p[0].toFixed(2),p[1].toFixed(2),p[2].split('/').slice(-2).join('/'));if(seen.size>9)break;}
