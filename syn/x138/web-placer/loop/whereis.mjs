// whereis.mjs DATA NAMEREGEX PLACE.. : where the matching cells stand in each placement
import fs from 'fs';const A='C:/fpga/gpu-place/',[d,r,...ps]=process.argv.slice(2),nm=fs.readFileSync(A+'data/'+d+'/names.txt','utf8').split('\n'),R=new RegExp(r);
const P=ps.map(p=>{const b=fs.readFileSync(A+'results/'+p+'.place');return new Uint32Array(b.buffer.slice(b.byteOffset,b.byteOffset+b.length))});
nm.forEach((n,i)=>{if(R.test(n))console.log(n.slice(-60).padEnd(60),...P.map(p=>'R'+(p[i]>>11)+'C'+(p[i]>>3&255)+'.'+(p[i]&7)))})
