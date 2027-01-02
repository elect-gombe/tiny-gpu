#include "Vtb.h"
#include <cstdio>
#include <deque>
int main(){Vtb d;unsigned f,x;int n=0;auto s=[&](unsigned f,unsigned x){d.fn=f;d.x=x;d.clk=0;d.eval();d.clk=1;d.eval();if(++n>=7)printf("%08x\n",d.y);};while(scanf("%u %x",&f,&x)==2)s(f,x);for(int i=0;i<6;i++)s(0,0);}
