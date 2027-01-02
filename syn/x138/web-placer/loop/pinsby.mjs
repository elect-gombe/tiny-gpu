// pinsby.mjs DATA1 DATA2 : cells and signal pins of every module group in two circuits, biggest growth first
import fs from 'fs'; const A='file:///C:/fpga/gpu-place/';
globalThis.fetch=async(u)=>{const b=fs.readFileSync(new URL(A+u));return{ok:true,json:async()=>JSON.parse(b),arrayBuffer:async()=>b.buffer.slice(b.byteOffset,b.byteOffset+b.length),text:async()=>b.toString()}};
const c=await import(A+'core.js'),get=async dn=>{const d=await c.load('data/'+dn+'/'),{cb,cnet}=d.a,nm=fs.readFileSync(new URL(A+'data/'+dn+'/names.txt'),'utf8').split('\n'),M=new Map(),g=s=>s.replace(/^sys\/(gpu_instance\/)?/,'').replace(/cores\[0\]\.(wide\.core|rast\.raster)_instance\//,(m,x)=>x[0]=='w'?'c/':'rast/').replace(/kc\d+_/g,'').replace(/\d+/g,'#').slice(0,46);
 const K=nm.map(g);K.forEach((k,i)=>{if(!k)return;const m=M.get(k)??[0,0];m[0]++;M.set(k,m);});for(let j=0;j<cb.length;j++){const m=M.get(K[cb[j]]);if(m)m[1]++;}return M;};
const a=await get(process.argv[2]),b=await get(process.argv[3]),R=[];let x=0,y=0;for(const k of new Set([...a.keys(),...b.keys()])){const p=a.get(k)??[0,0],q=b.get(k)??[0,0];x+=p[1];y+=q[1];R.push([q[1]-p[1],q[0]-p[0],k,p,q]);}
R.sort((p,q)=>q[0]-p[0]);console.log('pins in all',x,y);for(const r of[...R.slice(0,22),...R.slice(-6)])console.log('pins',r[0],'cells',r[1],r[2],r[3].join('/'),'->',r[4].join('/'));
