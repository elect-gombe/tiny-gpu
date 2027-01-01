// hotmap.mjs OUT.json DIR.. : how much of a tile's room the next placement may use, from the real wires of one or more routed ones (later ones count most)
import fs from 'fs'; const[out,...D]=process.argv.slice(2),R=new Float32Array(111*256);
for(const f of D){const h=JSON.parse(fs.readFileSync(f+'/hot.json')),{W,H,use}=h,g=(y,x)=>use[y*W+x]??0;for(let t=0;t<R.length;t++)R[t]*=.6;for(let y=1;y<Math.min(H,111);y++)for(let x=1;x<W;x++){let s=0,n=0;for(let j=-2;j<=2;j++)for(let i=-2;i<=2;i++)if(y+j>0&&y+j<H&&x+i>0&&x+i<W){s+=g(y+j,x+i);n++;}const m=s/n;if(m>84)R[y*256+x]+=(m-84)*.018;}}
const c=[...R].map(v=>+(1-Math.min(.42,v)).toFixed(3));fs.writeFileSync(out,JSON.stringify(c));console.log('tiles with less room',c.filter(v=>v<1).length,'least',Math.min(...c));
