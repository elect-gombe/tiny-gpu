// crowd.mjs DATA PLACE.. : how full (3 x 3 tiles; 118 is where the real wires ran out) and how fast (with 1 ns more for nets of 100 to 400 loads)
import fs from 'fs'; const A='file:///C:/fpga/gpu-place/';
globalThis.fetch=async(u)=>{const b=fs.readFileSync(new URL(A+u));return{ok:true,json:async()=>JSON.parse(b),arrayBuffer:async()=>b.buffer.slice(b.byteOffset,b.byteOffset+b.length),text:async()=>b.toString()}};
const c=await import(A+'core.js'),[data,...P]=process.argv.slice(2),d=await c.load('data/'+data+'/'),R=c.ROWS,{cnet,np0,cfix,cmore}=d.a;
for(let j=0;j<cnet.length;j++){const n=cnet[j];if(n<0||cfix[j]>=0)continue;const f=np0[n+1]-np0[n]-1;if(f>100&&f<=400)cmore[j]=1;}
for(const f of P){const b=fs.readFileSync(f),pos=new(d.pos0.constructor)(b.buffer.slice(b.byteOffset,b.byteOffset+b.length)),m=d.crowding(pos,85).map,w=d.wiring(pos),q=d.sta.run(pos,15);let a=0,e=0,g=0;for(let y=3;y<R-3;y++)for(let x=33;x<181;x++){let s=0;for(let j=-1;j<=1;j++)for(let i=-1;i<=1;i++)s+=m[(y+j)*256+x+i]/9;if(s>105)a++;if(s>118)e++;if(s>130)g++;}
console.log(f.split('/').pop(),'tiles over 105/118/130:',a,e,g,'| wire',w.sum.toFixed(0),'|',q.mhz.toFixed(1),'MHz late',q.late);}
