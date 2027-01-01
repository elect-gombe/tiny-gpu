// crowdmap.mjs DATA PLACE.. : where the crowded tiles (3 x 3 mean over 118) lie, in blocks of 9 rows x 12 columns, and whose wires run there (modules by the parts that stand in those tiles)
import fs from 'fs'; const A='file:///C:/fpga/gpu-place/';
globalThis.fetch=async(u)=>{const b=fs.readFileSync(new URL(A+u));return{ok:true,json:async()=>JSON.parse(b),arrayBuffer:async()=>b.buffer.slice(b.byteOffset,b.byteOffset+b.length),text:async()=>b.toString()}};
const c=await import(A+'core.js'),[data,...P]=process.argv.slice(2),d=await c.load('data/'+data+'/'),R=c.ROWS,nm=fs.readFileSync(new URL(A+'data/'+data+'/names.txt'),'utf8').split('\n');
const mod=(n)=>n.replace(/^sys\/(gpu_instance\/)?/,'').replace(/cores\[\d\]\.(wide\.core_instance|rast\.raster_instance)\//,(_,a)=>a.startsWith('w')?'c/':'rast/').replace(/k[cd]\d+_/g,'').replace(/\d+/g,'#').replace(/_(s#|RAM\w*|[#_]+).*$/,'').slice(0,26);
for(const f of P){const b=fs.readFileSync(f),pos=new(d.pos0.constructor)(b.buffer.slice(b.byteOffset,b.byteOffset+b.length)),m=d.crowding(pos,85).map,hot=new Set(),B={};
for(let y=3;y<R-3;y++)for(let x=33;x<181;x++){let s=0;for(let j=-1;j<=1;j++)for(let i=-1;i<=1;i++)s+=m[(y+j)*256+x+i]/9;if(s>118){hot.add(y*256+x);const k=(y/9|0)*100+(x/12|0);B[k]=(B[k]??0)+1;}}
console.log(f.split('/').pop(),'columns from',Array.from({length:13},(_,i)=>String((i+2)*12).padStart(4)).join(''));
for(let r=0;r<12;r++)console.log('rows from',String(r*9).padStart(3),' '.repeat(8),Array.from({length:13},(_,i)=>String(B[r*100+i+2]??'.').padStart(4)).join(''));
const M={};for(let i=0;i<pos.length;i++){const p=pos[i],t=(p>>>11)*256+(p>>>3&255);if(hot.has(t)){const k=mod(nm[i]);M[k]=(M[k]??0)+1;}}console.log(Object.entries(M).sort((a,b)=>b[1]-a[1]).slice(0,22).map(([k,v])=>k+' '+v).join(', '));}
