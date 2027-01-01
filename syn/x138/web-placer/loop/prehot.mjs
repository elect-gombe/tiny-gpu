// prehot.mjs DATA PLACE BASE_HOT.json OUT.json FROM STEP LEAST : the base hot map, and less room where this placement is foreseen to be fuller than FROM (3 x 3 tiles) - for a circuit that was never routed
import fs from 'fs'; const A='file:///C:/fpga/gpu-place/';
globalThis.fetch=async(u)=>{const b=fs.readFileSync(new URL(A+u));return{ok:true,json:async()=>JSON.parse(b),arrayBuffer:async()=>b.buffer.slice(b.byteOffset,b.byteOffset+b.length),text:async()=>b.toString()}};
const c=await import(A+'core.js'),[data,pl,base,out,from,step,least]=process.argv.slice(2),d=await c.load('data/'+data+'/'),b=fs.readFileSync(pl),pos=new(d.pos0.constructor)(b.buffer.slice(b.byteOffset,b.byteOffset+b.length)),m=d.crowding(pos,85).map,J=JSON.parse(fs.readFileSync(base)),H=Array.isArray(J)?J:J.room??J.hot;
const n=H.length;let k=0,lo=1;for(let y=1;y<110;y++)for(let x=1;x<255;x++){let s=0;for(let j=-1;j<=1;j++)for(let i=-1;i<=1;i++)s+=(m[(y+j)*256+x+i]??0)/9;if(s>+from){const t=y*256+x,v=Math.max(+least,1-(s-from)*step);if(v<H[t]){H[t]=+v.toFixed(3);k++;}}}for(const v of H)lo=Math.min(lo,v);
fs.writeFileSync(out,JSON.stringify(J));console.log('entries',n,'lowered',k,'least',lo);
