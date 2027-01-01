// slowmore.mjs DATA PLACE NS N MORE.json : slowlist.mjs with the margins of a list
// slowlist.mjs DATA PLACE PERIOD N : the estimate's late ends in groups, with and without 1 ns more for nets of 100 to 400 loads; step by step for the worst group
import fs from 'fs'; const A='file:///C:/fpga/gpu-place/';
globalThis.fetch=async(u)=>{const b=fs.readFileSync(new URL(A+u));return{ok:true,json:async()=>JSON.parse(b),arrayBuffer:async()=>b.buffer.slice(b.byteOffset,b.byteOffset+b.length),text:async()=>b.toString()}};
const c=await import(A+'core.js'),[dn,pl,per,N]=process.argv.slice(2),d=await c.load('data/'+dn+'/'),nm=fs.readFileSync(new URL(A+'data/'+dn+'/names.txt'),'utf8').split('\n'),b=fs.readFileSync(pl),pos=new(d.pos0.constructor)(b.buffer.slice(b.byteOffset,b.byteOffset+b.length)),{cnet,np0,cfix,cmore}=d.a;
const S=(i)=>nm[i].replace(/\d+/g,'#').replace(/sys\/|gpu_instance\/|u_instance\/|cores\[#\]\.|wide\.core_instance\/|raster_instance\//g,'').slice(-40),W=new Map();
const groups=()=>{const r=d.sta.run(pos,+per),G=new Map();for(const e of r.ends.slice(0,6000)){const p=d.sta.path(e),k=S(p.hops[0].cell)+' -> '+S(p.hops.at(-1).cell),g=G.get(k);if(g)g.n++;else G.set(k,{s:p.slack,n:1,p});}return[r,G];};
const[r0,G0]=groups();for(let j=0;j<cnet.length;j++){const n=cnet[j];if(n<0||cfix[j]>=0)continue;const f=np0[n+1]-np0[n]-1;if(f>100&&f<=400)cmore[j]=1.0;}for(const[j,ns,l]of JSON.parse(fs.readFileSync(process.argv[6]))){cmore[j]=ns;d.d0[j]=l;}
const[r1,G1]=groups();console.log(pl.split(/[\\/]/).pop(),'plain',r0.mhz.toFixed(1),'MHz late',r0.late,'| with wide',r1.mhz.toFixed(1),'late',r1.late);
for(const[k,g]of[...G1].sort((a,b)=>a[1].s-b[1].s).slice(0,+N))console.log(g.s.toFixed(2).padStart(6),('('+(G0.get(k)?.s.toFixed(2)??'-')+')').padStart(8),'x'+String(g.n).padEnd(4),String(g.p.hops.length).padStart(2)+' steps',k);
const load=new Map();for(let j=0;j<d.a.ca.length;j++)load.set(d.a.ca[j],(load.get(d.a.ca[j])||0)+1);const w=[...G1].sort((a,b)=>a[1].s-b[1].s)[0];console.log('the worst, step by step:');for(const h of w[1].p.hops)console.log('  R'+(pos[h.cell]>>11)+'C'+(pos[h.cell]>>3&255),'wire',h.wire.toFixed(2),'loads',load.get(h.cell)||0,nm[h.cell]);
