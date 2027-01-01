// mendslot.mjs DATA IN.place OUT.place MORE.json NS NAME [RADIUS] : puts one cell that sits in a slot it may not have into the best empty place with its own slot number near by
import fs from 'fs'; const A='file:///C:/fpga/gpu-place/';
globalThis.fetch=async(u)=>{const b=fs.readFileSync(new URL(A+u));return{ok:true,json:async()=>JSON.parse(b),arrayBuffer:async()=>b.buffer.slice(b.byteOffset,b.byteOffset+b.length),text:async()=>b.toString()}};
const c=await import(A+'core.js'),[dn,pl,out,mj,ns,name,rad='12']=process.argv.slice(2),d=await c.load('data/'+dn+'/'),nm=fs.readFileSync(new URL(A+'data/'+dn+'/names.txt'),'utf8').split('\n'),b=fs.readFileSync(pl),pos=new(d.pos0.constructor)(b.buffer.slice(b.byteOffset,b.byteOffset+b.length)),i=nm.indexOf(name),xy=p=>`R${p>>11}C${p>>3&255}.${p&7}`;
for(const[j,g,l]of JSON.parse(fs.readFileSync(mj))){d.a.cmore[j]=g;if(l)d.d0[j]=l;}
const score=()=>{const r=d.sta.run(pos,+ns);let s=0;for(const v of d.sta.cell)if(v<.25)s+=(.25-v)**2;return[s,r.worst,r.mhz];};
console.log('before',d.check(pos),score().map(v=>v.toFixed(2)).join(' '));const was=pos[i],slot=d.pos0[i]&7,used=new Set();for(let k=0;k<pos.length;k++)if(d.a.s[k]<8)used.add(pos[k]);
let best=null,n=0;for(let y=(was>>11)-+rad;y<=(was>>11)+ +rad;y++)for(let x=(was>>3&255)-+rad;x<=(was>>3&255)+ +rad;x++){if(y<1||y>109||x<1||x>180)continue;const p=y<<11|x<<3|slot;if(used.has(p))continue;pos[i]=p;const q=score();if((!best||q[0]<best[0][0])&&!d.check(pos).length)best=[q,p];n++;}
if(!best){console.log('no place among',n);process.exit(1);}pos[i]=best[1];console.log(xy(was),'->',xy(best[1]),'tried',n,best[0].map(v=>v.toFixed(2)).join(' '),'rules broken',d.check(pos).length);fs.writeFileSync(out,Buffer.from(pos.buffer,pos.byteOffset,pos.byteLength));
