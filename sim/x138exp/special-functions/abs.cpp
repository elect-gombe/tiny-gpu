// how wrong the special functions are, in the sizes that matter: the unit against what the driver's shaders compute today (single steps with 17 digits, each rounded), against exact values
#include "Vtb.h"
#include <cmath>
#include <cstdio>
#include <cstring>
#include <cstdint>
#include <deque>
#include <functional>
#include <vector>
typedef long double L; static float F(uint32_t a){float f;memcpy(&f,&a,4);return f;} static uint32_t U(float f){uint32_t a;memcpy(&a,&f,4);return a;}
static float r(L x){ if(x==0||!std::isfinite((double)x))return (float)x; int e; L m=frexpl(x,&e); return (float)ldexpl(rintl(ldexpl(m,18)),e-18);}
static float fa(float a,float b){return r((L)a+b);} static float fm(float a,float b){return r((L)a*b);}
static float flr(float x){return floorf(x);}
static float rsq(float x,bool root){float y=F((0x5f120800-(U(x)>>1))&~63u),q=fm(x,y),t=fm(q,y);return fm(root?q:y,fa(fm(fa(t,-2.2540708f),t),2.2830416f));}
static float sn(float t){t=fa(t,-flr(fa(t,.5f)));bool n=t<0;float u=fabsf(t);if(u>.25f)u=fa(.5f,-u);u=fm(u,r(6.28318530718));float q=fm(u,u),y=fa(fm(q,r(2.7557319e-6)),r(-1.98412698e-4));y=fa(fm(y,q),r(8.3333333e-3));y=fa(fm(y,q),r(-1.66666667e-1));y=fa(fm(y,q),1);y=fm(y,u);return n?-y:y;}
static float ex(float x){int t=(int)floorf(x+127)-127;float f=fa(x,-t),y=r(1.35341679e-2);for(float k:{5.20114606e-2f,2.41442757e-1f,6.93003834e-1f,1.00000259f})y=fa(fm(y,f),r(k));return ldexpf(y,t);}
static float lg(float x){uint32_t q=(U(x)+0x4afb0d);int e=(int)(q>>23)-127;float m=F(((q&0x7fffff)+0x3f3504f3)&~63u);float s=fm(fa(m,-1),r(1/(L)fa(m,1))),y=fa(fm(fm(s,s),r(.983534546)),r(2.88522857));return fa(fm(y,s),e);}
int main(){Vtb d;struct T{const char*n;int fn;L lo,hi;std::function<L(L)>f;std::function<float(float)>s;bool rel;};L p=2*M_PIl;
 std::vector<T>v={{"1/sqrt(x), 1..4, relative",1,1,4,[](L x){return 1/sqrtl(x);},[](float x){return rsq(x,0);},1},{"sqrt(x), 1..4, relative",2,1,4,[](L x){return sqrtl(x);},[](float x){return rsq(x,1);},1},
 {"2^x, -8..8, relative",3,-8,8,[](L x){return exp2l(x);},ex,1},{"log2(x), 0.7..1.4, absolute",4,.7,1.4,[](L x){return log2l(x);},lg,0},{"log2(x), 0.001..0.7, absolute",4,.001,.7,[](L x){return log2l(x);},lg,0},
 {"sin(x turns), -0.5..0.5, absolute",5,-.5,.5,[p](L x){return sinl(p*x);},sn,0},{"sin(x turns), 0..0.01, relative",5,1e-4,.01,[p](L x){return sinl(p*x);},sn,1},{"cos(x turns), -0.5..0.5, absolute",6,-.5,.5,[p](L x){return cosl(p*x);},[](float x){return sn(fa(x,.25f));},0}};
 for(auto&t:v){std::deque<float>q;L wu=0,ws=0,su=0,ss=0;int n=0;for(int i=0;i<1000006;i++){float x=r(t.lo+(t.hi-t.lo)*i/1000000.0L);d.fn=t.fn;d.x=U(x);d.clk=0;d.eval();d.clk=1;d.eval();q.push_back(x);if(q.size()<7)continue;x=q.front();q.pop_front();L e=t.f(x),a=fabsl(F(d.y)-e),b=fabsl(t.s(x)-e);if(t.rel){a/=fabsl(e);b/=fabsl(e);}wu=fmaxl(wu,a);ws=fmaxl(ws,b);su+=a*a;ss+=b*b;n++;}
  printf("%-36s unit: worst %.2Le (2^%.1Lf), usual %.2Le | instructions: worst %.2Le (2^%.1Lf), usual %.2Le\n",t.n,wu,log2l(wu),sqrtl(su/n),ws,log2l(ws),sqrtl(ss/n));}}
