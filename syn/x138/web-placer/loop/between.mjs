// between.mjs DATA PLACE FROM_RE TO_RE PERIOD : the slowest registers of FROM whose paths reach TO: place, slack; and the fan-in depth of TO's cells
import fs from 'fs'; const A='file:///C:/fpga/gpu-place/';
globalThis.fetch=async(u)=>{const b=fs.readFileSync(new URL(A+u));return{ok:true,json:async()=>JSON.parse(b),arrayBuffer:async()=>b.buffer.slice(b.byteOffset,b.byteOffset+b.length),text:async()=>b.toString()}};
const c=await import(A+'core.js'),[dn,pl,F,T,per]=process.argv.slice(2),d=await c.load('data/'+dn+'/'),nm=fs.readFileSync(new URL(A+'data/'+dn+'/names.txt'),'utf8').split('\n'),b=fs.readFileSync(pl),pos=new(d.pos0.constructor)(b.buffer.slice(b.byteOffset,b.byteOffset+b.length));
const r=d.sta.run(pos,+per),{ca,cb}=d.a,f=new RegExp(F),t=new RegExp(T),xy=p=>`R${p>>11}C${p>>3&255}`,m=new Map();
for(let j=0;j<ca.length;j++)if(f.test(nm[ca[j]])&&t.test(nm[cb[j]])){const k=nm[ca[j]];(m.get(k)??m.set(k,[ca[j],0,new Set]).get(k))[2].add(nm[cb[j]]);}
const L=[...m.values()].map(([i,,s])=>[d.sta.cell[i],nm[i],xy(pos[i]),s.size,[...s].slice(0,3).map(x=>x.split('/').pop()+' '+xy(pos[nm.indexOf(x)])).join(' | ')]).sort((a,b)=>a[0]-b[0]);console.log(dn,r.mhz.toFixed(1),'crossing nets',L.length);for(const q of L.slice(0,12))console.log(q[0].toFixed(2),q[2],q[1],'->',q[3],q[4]);
