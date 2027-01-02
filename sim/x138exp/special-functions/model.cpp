#include "Vtb.h"
#include "sfu_model.h"
#include <cstdio>
#include <deque>
int main(){Vtb d;std::deque<std::pair<int,uint32_t>>q;uint32_t r=7;long n=0,bad=0;for(long i=0;i<60000000;i++){r=r*1664525u+1013904223u;uint32_t x=(r^r>>13)&~63u;int f=i/5000000%7;if(i&1)x=(x&0x807fffc0)|(uint32_t)(100+(r>>9)%40)<<23;if(i%64==3)x&=0xff800000;d.fn=f;d.x=x;d.clk=0;d.eval();d.clk=1;d.eval();q.push_back({f,x});if(q.size()<7)continue;auto p=q.front();q.pop_front();n++;if(d.y!=sfu(p.first,p.second)&&bad++<6)printf("fn %d x %08x unit %08x model %08x\n",p.first,p.second,d.y,sfu(p.first,p.second));}printf("model against unit: %ld numbers, unlike %ld\n",n,bad);}
