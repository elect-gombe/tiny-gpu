// dspfix.mjs DATA IN.place OUT.place : moves every multiplier that sits right behind a MULT27X36 (rule AFTER of core.js) to the nearest free site
import fs from 'fs'; const A='file:///C:/fpga/gpu-place/';
globalThis.fetch=async(u)=>{const b=fs.readFileSync(new URL(A+u));return{ok:true,json:async()=>JSON.parse(b),arrayBuffer:async()=>b.buffer.slice(b.byteOffset,b.byteOffset+b.length),text:async()=>b.toString()}};
const c=await import(A+'core.js'),[data,I,O]=process.argv.slice(2),d=await c.load('data/'+data+'/'),b=fs.readFileSync(I),pos=new(d.pos0.constructor)(b.buffer.slice(b.byteOffset,b.byteOffset+b.length)),{rowOf,colOf,DSP}=c,K=1<<30,T=d.head?.types;
const say=(t)=>console.log(t,d.check(pos).length,d.check(pos).slice(0,4)); say('broken before'); await d.text('data/'+data+'/').catch(()=>0); const nm=(await d.names)??[];
const D=[...d.site.keys()].filter(i=>d.a.kind[i]===DSP),W=new Set(D.filter(i=>d.a.typ[i]===d.wide).map(i=>(pos[i]&~3)+48));
for(const i of D){if(d.a.typ[i]===d.wide||d.a.typ[i]===d.half||!W.has(pos[i]&~3))continue;const m=d.taken(pos,[i]),p=pos[i],f=q=>Math.abs(rowOf(q)-rowOf(p))+Math.abs(colOf(q)-colOf(p));let q=[...d.siteName.keys()].filter(q=>d.fits(i,q)&&!d.covers(i,q).some(([t,b])=>m.get(t)&b)).sort((a,b)=>f(a)-f(b))[0];console.log(nm[i],d.siteName.get(p),'->',d.siteName.get(q),d.tied.has(i)?'TIED':'');pos[i]=q;}
say('broken after'); if(O)fs.writeFileSync(O,Buffer.from(pos.buffer,pos.byteOffset,pos.byteLength));
