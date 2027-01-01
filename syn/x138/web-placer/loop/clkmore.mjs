// clkmore.mjs DATA PLACE FFS.txt NS IN.json OUT.json : NS more for every wire into these registers (a clock faster than the page's own)
import fs from 'fs';const A='file:///C:/fpga/gpu-place/';
globalThis.fetch=async(u)=>{const b=fs.readFileSync(new URL(A+u));return{ok:true,json:async()=>JSON.parse(b),arrayBuffer:async()=>b.buffer.slice(b.byteOffset,b.byteOffset+b.length),text:async()=>b.toString()}};
const c=await import(A+'core.js'),[dn,pl,ff,ns,i0,out]=process.argv.slice(2),d=await c.load('data/'+dn+'/'),nm=fs.readFileSync(new URL(A+'data/'+dn+'/names.txt'),'utf8').split('\n'),b=fs.readFileSync(pl),pos=new Uint32Array(b.buffer.slice(b.byteOffset,b.byteOffset+b.length)),{ca,cb,kind}=d.a,S=new Set(fs.readFileSync(ff,'utf8').split('\n')),I=new Set();nm.forEach((n,i)=>{if(n&&S.has(n))I.add(i);});
const len=j=>Math.abs((pos[ca[j]]>>11)-(pos[cb[j]]>>11))+Math.abs((pos[ca[j]]>>3&255)-(pos[cb[j]]>>3&255)),M=new Map(JSON.parse(fs.readFileSync(i0)).map(q=>[q[0],q[1]]));let n=0;const J=[];
for(let j=0;j<ca.length;j++)if(I.has(cb[j])&&!/rst|por/.test(nm[ca[j]])){M.set(j,(M.get(j)??0)+ +ns);n++;J.push(j);}
for(const[j,g]of M)d.a.cmore[j]=g;const r=d.sta.run(pos,12.5);console.log('registers',I.size,'wires',n,'late all',r.late,'worst',r.worst.toFixed(2));J.sort((p,q)=>d.sta.slack[p]-d.sta.slack[q]);for(const j of J.slice(0,6))console.log(' ',d.sta.slack[j].toFixed(2),len(j),'tiles',nm[ca[j]].slice(-45),'->',nm[cb[j]].slice(-45));
if(out&&out!=='-')fs.writeFileSync(out,JSON.stringify([...M].map(([j,g])=>[j,+g.toFixed(3),len(j)])));
