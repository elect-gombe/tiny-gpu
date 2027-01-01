import fs from 'fs'; const A='file:///C:/fpga/gpu-place/';
globalThis.fetch=async(u)=>{const b=fs.readFileSync(new URL(A+u));return{ok:true,json:async()=>JSON.parse(b),arrayBuffer:async()=>b.buffer.slice(b.byteOffset,b.byteOffset+b.length),text:async()=>b.toString()}};
const c=await import(A+'core.js'),[data,pl]=process.argv.slice(2),d=await c.load('data/'+data+'/'),b=fs.readFileSync(pl),pos=new(d.pos0.constructor)(b.buffer.slice(b.byteOffset,b.byteOffset+b.length)),m=d.crowding(pos,85).map,o={};
for(let y=3;y<108;y++)for(let x=33;x<181;x++){let s=0;for(let j=-1;j<=1;j++)for(let i=-1;i<=1;i++)s+=m[(y+j)*256+x+i]/9;if(s>118){const k=(y/12|0)+','+(x/15|0);o[k]=(o[k]||0)+1}}
console.log(data,'over 118 by 12 rows x 15 columns');for(let r=0;r<9;r++)console.log(('R'+r*12).padEnd(5),[...Array(13)].map((_,k)=>String(o[r+','+k]||'.').padStart(4)).join(''));
