#include "Vtb.h"
#include <cmath>
#include <cstdio>
#include <cstring>
#include <cstdint>
#include <cstdlib>
#include <deque>
typedef long double L; static float F(uint32_t a){float f;memcpy(&f,&a,4);return f;}
static const char*N[]={"1/x","1/sqrt","sqrt","exp2","log2","sin","cos"};
static L ref(int f,L x){L p=2*M_PIl;switch(f){case 0:return 1/x;case 1:return 1/sqrtl(x);case 2:return sqrtl(x);case 3:return exp2l(x);case 4:return log2l(x);case 5:return sinl(p*(x-roundl(x)));default:return cosl(p*(x-roundl(x)));}}
int main(int c,char**v){int fn=atoi(v[1]);Vtb d;std::deque<uint32_t>q;uint64_t n=0,bad=0,far=0,spec=0;L wu=0,wa=0,sq=0;uint32_t wx=0,ax=0;uint64_t near=0;
 auto step=[&](uint32_t x){d.fn=fn;d.x=x;d.clk=0;d.eval();d.clk=1;d.eval();q.push_back(x);if(q.size()<7)return;uint32_t a=q.front();q.pop_front();uint32_t y=d.y;n++;
  if(fn==0){if(y!=d.yr&&bad++<4)printf("  1/x unlike frcp: %08x -> %08x, frcp %08x\n",a,y,d.yr);}
  float xf=F(a);int e=a>>23&255;L t;if(e==0)xf=copysignf(0,xf);t=ref(fn,xf);if(fn==2&&xf<0)t=0;if(fn==4&&xf<0)t=-INFINITY;float g=F(y);
  if(e==255||e==0||std::isnan((double)t)||(fn<5?0:fabsf(xf)>=2048)){ spec++;bool ok=std::isnan((double)t)||(e==255&&(a<<9)&&1)?std::isnan(g)||(fn>4&&fabsf(xf)>=2048&&e<255):(float)t==g; if(fn>4&&e<255&&fabsf(xf)>=2048)ok=1; if(!ok&&bad++<8)printf("  special %08x (%g) -> %08x (%g), right %Lg\n",a,xf,y,g,t);return;}
  if(fabsl(t)<0x1p-126L){if(g!=0&&!(fabsl(t)>0x1.ffff8p-127L&&g==copysignf(0x1p-126f,t))&&bad++<8)printf("  small %08x -> %08x\n",a,y);return;} if(fabsl(t)>=0x1.ffffcp127L){if(!std::isinf(g)&&bad++<8)printf("  big %08x -> %08x\n",a,y);return;}
  L er=fabsl((L)g-t),u=er/ldexpl(1,ilogbl(t)-17); if(er>wa){wa=er;ax=a;} if(u>wu){wu=u;wx=a;} sq+=u<=.5000001L;near++;};
 // every mantissa, both signs, for the exponents that matter
 int lo=fn==0?100:fn<3?120:fn==3?100:fn==4?60:104,hi=fn==0?103:fn<3?123:fn==3?135:fn==4?190:138; 
 for(int s=0;s<2;s++)for(int e=lo;e<=hi;e++){int st=fn==4&&e!=126&&e!=127?37:1;for(uint32_t m=0;m<1<<17;m+=st)step((uint32_t)s<<31|e<<23|m<<6);}
 uint32_t r=1;for(int i=0;i<6000000;i++){r=r*1664525u+1013904223u;{uint32_t x=(r^r>>13)&~63u;if(!(x>>23&255))x=0;step(x);}}
 for(int s=0;s<2;s++)for(int e=0;e<256;e++)for(uint32_t m:{0u,1u,0x10000u,0x1ffffu})if((e||!m)&&!(fn==1&&s&&!e))step((uint32_t)s<<31|e<<23|m<<6); for(int i=0;i<8;i++)step(0x3f800000);
 printf("%-7s %9llu inputs (%llu special), wrong %llu; worst %.3Lf units of the last of 17 digits (x %08x), nearest in %.1Lf %%; worst absolute 2^%.2Lf (x %08x)\n",N[fn],(unsigned long long)n,(unsigned long long)spec,(unsigned long long)bad,wu,wx,100*sq/near,log2l(wa),ax);}
