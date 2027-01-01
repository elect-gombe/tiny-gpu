// tilesof.mjs DATA PLACE ROW COL0 COL1 : who sits in these tiles
import fs from 'fs'; const A='file:///C:/fpga/gpu-place/';
globalThis.fetch=async(u)=>{const b=fs.readFileSync(new URL(A+u));return{ok:true,json:async()=>JSON.parse(b),arrayBuffer:async()=>b.buffer.slice(b.byteOffset,b.byteOffset+b.length),text:async()=>b.toString()}};
const c=await import(A+'core.js'),[dn,pl,r,x0,x1]=process.argv.slice(2),d=await c.load('data/'+dn+'/'),nm=fs.readFileSync(new URL(A+'data/'+dn+'/names.txt'),'utf8').split('\n'),b=fs.readFileSync(pl),pos=new(d.pos0.constructor)(b.buffer.slice(b.byteOffset,b.byteOffset+b.length));
const K=Object.entries(c).filter(([k,v])=>/^[A-Z]{2,5}$/.test(k)&&typeof v==='number'&&v<16);const O=[];for(let i=0;i<pos.length;i++){const q=pos[i],x=q>>3&255;if((q>>11)===+r&&x>=+x0&&x<=+x1)O.push([x,q&7,(K.find(k=>k[1]===d.a.kind[i])||['?'])[0],d.a.ctl?.[i],nm[i].split('/').slice(-2).join('/')]);}
O.sort((a,b)=>a[0]-b[0]||a[1]-b[1]);for(const o of O)console.log(o.join(' '));
