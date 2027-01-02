// around.mjs DATA PLACE NAME.. : every wire into and out of a cell: where the other end stands, wire time, slack
import fs from 'fs';const A='C:/fpga/gpu-place/';
globalThis.fetch=async(u)=>{const b=fs.readFileSync(A+u);return{ok:true,json:async()=>JSON.parse(b),arrayBuffer:async()=>b.buffer.slice(b.byteOffset,b.byteOffset+b.length),text:async()=>b.toString()}};
const c=await import('file:///'+A+'core.js'),[dn,pl,...U]=process.argv.slice(2),d=await c.load('data/'+dn+'/'),nm=fs.readFileSync(A+'data/'+dn+'/names.txt','utf8').split('\n'),{ca,cb}=d.a,b=fs.readFileSync(pl),pos=new(d.pos0.constructor)(b.buffer.slice(b.byteOffset,b.byteOffset+b.length));d.sta.run(pos,12.5);
const xy=k=>`R${pos[k]>>11}C${pos[k]>>3&255}.${pos[k]&7}`,s=k=>nm[k].split('/').slice(-2).join('/');
for(const u of U){const i=nm.indexOf(u);if(i<0){console.log('no cell',u);continue;}console.log(s(i),xy(i));for(let j=0;j<ca.length;j++)if(ca[j]===i||cb[j]===i){const o=ca[j]===i?cb[j]:ca[j];console.log(ca[j]===i?'   ->':'   <-',s(o),xy(o),'wire',d.sta.w[j].toFixed(2),'slack',d.sta.slack[j].toFixed(2));}}
