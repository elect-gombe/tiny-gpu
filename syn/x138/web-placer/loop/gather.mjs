// gather.mjs DATA IN.place OUT.place ROW COL UNIT.. : each UNIT = name[,name:+k ..] moves as one to the free slots nearest to ROW,COL that break no rule (name:+k sits k slots higher than the first)
import fs from 'fs';const A='file:///C:/fpga/gpu-place/';
globalThis.fetch=async(u)=>{const b=fs.readFileSync(new URL(A+u));return{ok:true,json:async()=>JSON.parse(b),arrayBuffer:async()=>b.buffer.slice(b.byteOffset,b.byteOffset+b.length),text:async()=>b.toString()}};
const c=await import(A+'core.js'),[dn,pl,out,R0,C0,...U]=process.argv.slice(2),d=await c.load('data/'+dn+'/'),nm=fs.readFileSync(new URL(A+'data/'+dn+'/names.txt'),'utf8').split('\n'),b=fs.readFileSync(pl),pos=new(d.pos0.constructor)(b.buffer.slice(b.byteOffset,b.byteOffset+b.length)),used=new Map();
pos.forEach((p,k)=>used.set(p,(used.get(p)??0)+1));const b0=d.check(pos).length;console.log('rules broken before',b0);
for(const u of U){const m=u.split(',').map(s=>{const[n,k]=s.split(':+');const i=nm.indexOf(n);if(i<0)throw n;return[i,+(k??0)];}),was=m.map(([i])=>pos[i]);for(const w of was)used.set(w,used.get(w)-1);const T=[];
 for(let y=Math.max(2,+R0-6);y<+R0+12;y++)for(let x=+C0-14;x<=+C0+14;x++)for(let s=0;s<8;s++)T.push([Math.abs(y-R0)+Math.abs(x-C0),y<<11|x<<3|s]);T.sort((a,b)=>a[0]-b[0]);let ok=0,t=0;
 for(const[l,p]of T){if(m.some(([,k])=>(p&7)+k>7||used.get(p+k)>0))continue;t++;m.forEach(([i,k])=>pos[i]=p+k);if(d.check(pos).length<=b0){ok=1;for(const[,k]of m)used.set(p+k,(used.get(p+k)??0)+1);console.log(m.map(([i])=>nm[i].split('/').pop()).join('+'),'->',`R${p>>11}C${p>>3&255}.${p&7}`,'tried',t);break;}if(t>400)break;}
 if(!ok){m.forEach(([i],k)=>{pos[i]=was[k];used.set(was[k],used.get(was[k])+1);});console.log(u,'stays');}}
const q=d.sta.run(pos,13.33);console.log('rules broken',d.check(pos).length,'worst',q.worst.toFixed(2),'late',q.late,'soc',d.sta.cell[nm.indexOf('sys/mc.chip.cpu/soc')].toFixed(2));fs.writeFileSync(out,Buffer.from(pos.buffer,pos.byteOffset,pos.byteLength));
