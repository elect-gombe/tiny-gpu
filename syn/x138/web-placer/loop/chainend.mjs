// chainend.mjs DATA PLACE.. : what sits right behind the end of every carry chain
import fs from 'fs'; const A='file:///C:/fpga/gpu-place/';
globalThis.fetch=async(u)=>{const b=fs.readFileSync(new URL(A+u));return{ok:true,json:async()=>JSON.parse(b),arrayBuffer:async()=>b.buffer.slice(b.byteOffset,b.byteOffset+b.length),text:async()=>b.toString()}};
const c=await import(A+'core.js'),[dn,...P]=process.argv.slice(2),d=await c.load('data/'+dn+'/'),nm=fs.readFileSync(new URL(A+'data/'+dn+'/names.txt'),'utf8').split('\n');
for(const pl of P){const b=fs.readFileSync(pl),pos=new(d.pos0.constructor)(b.buffer.slice(b.byteOffset,b.byteOffset+b.length)),K=d.a.kind,at=new Map(),alu=new Set();for(let i=0;i<pos.length;i++){const q=pos[i];if(K[i]===c.ALU)alu.add(q);if(K[i]!==c.BRAM&&K[i]!==c.DSP){let l=at.get(q);if(!l)at.set(q,l=[]);l.push(i);}}
const n={},ex=[];for(const q of alu){const s=q&7;if(s===5||alu.has(q+1))continue;const l=at.get(q+1)??[],k=(s&1?'odd':'even')+':'+(l.map(i=>['LUT','FF','MUX','ALU'].find(x=>c[x]===K[i])??K[i]).sort().join('+')||'free');n[k]=(n[k]??0)+1;if((s&1)&&/MUX/.test(k))ex.push(nm[at.get(q).find(i=>K[i]===c.ALU)].split('/').slice(-2).join('/')+' <- '+l.map(i=>nm[i].split('/').pop()));}
console.log(pl.split('/').pop(),JSON.stringify(n));console.log('   ',ex.slice(0,8).join(' | '));}
