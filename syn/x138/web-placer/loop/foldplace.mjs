// foldplace.mjs COPIED PLACE PLAIN OUT.place : the placement of a circuit with copies, for the same circuit without them (by names), so that the next version can start from a placement that passed
import fs from 'fs';const A='C:/fpga/gpu-place/';
globalThis.fetch=async(u)=>{const b=fs.readFileSync(A+u);return{ok:true,json:async()=>JSON.parse(b),arrayBuffer:async()=>b.buffer.slice(b.byteOffset,b.byteOffset+b.length),text:async()=>b.toString()}};
const c=await import('file:///'+A+'core.js'),[k,pl,p,out]=process.argv.slice(2),nm=n=>fs.readFileSync(A+'data/'+n+'/names.txt','utf8').split('\n'),K=nm(k),P=nm(p),d=await c.load('data/'+p+'/'),b=fs.readFileSync(pl),T=d.pos0.constructor,o=new T(b.buffer.slice(b.byteOffset,b.byteOffset+b.length)),at=new Map(K.map((n,i)=>[n,o[i]])),pos=new T(d.pos0);
let miss=[];for(let i=0;i<pos.length;i++){const q=at.get(P[i]);if(q===undefined)miss.push(P[i]);else pos[i]=q;}
const q=d.sta.run(pos,12.5);console.log('cells',pos.length,'without a place there',miss.length,miss.slice(0,4),'broken',d.check(pos).length,'speed',(1000/(12.5-q.worst)).toFixed(1));fs.writeFileSync(out,Buffer.from(pos.buffer,pos.byteOffset,pos.byteLength));
