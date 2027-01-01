// ease.mjs DATA IN.json OUT.json NAMEREGEX NS : takes NS off the wires into the named cells, so that a path that no placement can change does not hide every other gain
import fs from 'fs'; const A='file:///C:/fpga/gpu-place/';
globalThis.fetch=async(u)=>{const b=fs.readFileSync(new URL(A+u));return{ok:true,json:async()=>JSON.parse(b),arrayBuffer:async()=>b.buffer.slice(b.byteOffset,b.byteOffset+b.length),text:async()=>b.toString()}};
const c=await import(A+'core.js'),[dn,i,o,r,ns]=process.argv.slice(2),d=await c.load('data/'+dn+'/'),nm=fs.readFileSync(new URL(A+'data/'+dn+'/names.txt'),'utf8').split('\n'),R=new RegExp(r),M=new Map(JSON.parse(fs.readFileSync(i)).map(q=>[q[0],q]));let n=0;for(let j=0;j<d.a.cb.length;j++)if(R.test(nm[d.a.cb[j]])){M.set(j,[j,-ns,1]);n++;}
fs.writeFileSync(o,JSON.stringify([...M.values()]));console.log('eased',n);
