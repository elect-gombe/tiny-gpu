// anneal20 DIR OUT.pl SECONDS [T0]: placement of a GW2AR-18 netlist on the CPU, in place of the GPU placer (Windows). DIR: export20.py's arrays.
// Simulated annealing of groups (a carry chain, a tree of multiplexers, a LUT with its register ..) by NT threads (environment), each in a window of the chip of its own,
// other windows every round. Cost: wire length + crowded tiles (LUTs, registers, pairs of slots by control set) + the delay of every connection times a weight that
// grows while its slack is below MARG and falls while it is above. Block RAMs move, multipliers change places with their like.
// Then REP seconds of mending: what is still late is moved by its exact slack.
// SEED, MARG (ns aimed at), XM XM (more of it from clk_gpu to clk_ser), XN (from clk_ser to clk_gpu), START=X.pl, VW (a row's length against a column's), CAP / FCAP (where LUTs / registers of a tile begin to cost)
#include <cstdio>
#include <cstdlib>
#include <cmath>
#include <vector>
#include <array>
#include <string>
#include <chrono>
#include <algorithm>
#include <thread>
#include <atomic>
using namespace std;
const int H=56,Wd=58; const float INF=1e9f,PER=15.873f; typedef vector<int> VI; typedef vector<float> VF; string DIR;
template<class T> vector<T> rd(const char*n){ FILE*f=fopen((DIR+"/"+n).c_str(),"rb"); if(!f){fprintf(stderr,"no %s\n",n);exit(1);} fseek(f,0,SEEK_END); long k=ftell(f)/sizeof(T); rewind(f); vector<T> v(k); if(k&&fread(v.data(),sizeof(T),k,f)!=(size_t)k)exit(1); fclose(f); return v; }
double env(const char*n,double d){const char*s=getenv(n);return s?atof(s):d;}
thread_local unsigned long long rs=88172645463325252ULL; inline unsigned rnd(){rs^=rs<<13;rs^=rs>>7;rs^=rs<<17;return rs>>16;} inline double uu(){return (rnd()&0xFFFFFF)/16777216.0;}
bool clb(int y,int x){return y>=2&&y<=54&&y%9!=1&&x>=2&&x<=55;}
VI K,cg,cd,gy,gx,gt0,gtl,gtf,gr0,gr,ram,np0,np; VF qf,dt; vector<short> Y,X; int NC,NG,NN;
struct G{VI m,nt,co,ac; int w;}; vector<G> g; vector<VI> cn,cc;       // nets of a group, its connections, those that weigh something now; nets / connections of a cell
VF nc; double PT=14; int MPW=16,HM=800; double PW=12,HT=4,RA=.35; double VW,CAP,FCAP,CW=1; struct Box{unsigned char y0,y1,x0,x1;}; vector<Box> bx;       // every net's box
inline float wl(int n){int y0=99,y1=0,x0=99,x1=0;for(int j=np0[n];j<np0[n+1];j++){int i=np[j],y=Y[i],x=X[i];if(y<y0)y0=y;if(y>y1)y1=y;if(x<x0)x0=x;if(x>x1)x1=x;}return (VW*(y1-y0)+x1-x0)*qf[n];}
inline Box box(int n){int y0=99,y1=0,x0=99,x1=0;for(int j=np0[n];j<np0[n+1];j++){int i=np[j],y=Y[i],x=X[i];if(y<y0)y0=y;if(y>y1)y1=y;if(x<x0)x0=x;if(x>x1)x1=x;}return {(unsigned char)y0,(unsigned char)y1,(unsigned char)x0,(unsigned char)x1};}
inline float bl(const Box&b,int n){return (VW*(b.y1-b.y0)+b.x1-b.x0)*qf[n];}
// the box after a cell went from y0 x0 to y x: at once if it did not lie on the border
inline Box after(int n,int y0,int x0,int y,int x){Box b=bx[n];if(np0[n+1]-np0[n]<=3||y0<=b.y0||y0>=b.y1||x0<=b.x0||x0>=b.x1){if((y0<=b.y0&&y>y0)||(y0>=b.y1&&y<y0)||(x0<=b.x0&&x>x0)||(x0>=b.x1&&x<x0)||np0[n+1]-np0[n]<=3)return box(n);}b.y0=min<int>(b.y0,y);b.y1=max<int>(b.y1,y);b.x0=min<int>(b.x0,x);b.x1=max<int>(b.x1,x);return b;}
// tiles
struct Tile{int l=0,f=0,n=0,pr=0; int s[28]; unsigned char c[28];}; Tile tl[H][Wd];
inline double over(double o,double cap,double top){double e=o-cap,z=o-top;return CW*((e>0?e*e*1.5:0)+(z>0?z*z*30:0)+o*o*.02);}
inline double tc(const Tile&t){double z=t.pr-3;return over(t.l*.25,CAP,8)+over(t.f*.25,FCAP,6)+(z>0?CW*z*z*PW:0);}
inline double put(Tile&t,int k,int sg){ double a=tc(t); t.l+=sg*gtl[k]; t.f+=sg*gtf[k];
  for(int j=gr0[k];j<gr0[k+1];j++){int q=gr[j],i=0;while(i<t.n&&t.s[i]!=q)i++; if(sg>0){if(i==t.n){if(t.n==28)continue;t.s[t.n]=q;t.c[t.n++]=0;} if(!(t.c[i]&1))t.pr++; t.c[i]++;} else if(i<t.n){t.c[i]--;if(!(t.c[i]&1))t.pr--;if(!t.c[i]){t.n--;t.s[i]=t.s[t.n];t.c[i]=t.c[t.n];}}}
  return tc(t)-a; }
inline double putg(int k,int y,int x,int sg){double d=0;for(int o=0;o<=g[k].w;o++)d+=put(tl[y][x+o],gt0[k]+o,sg);return d;}
inline bool okg(int k,int y,int x){return clb(y,x)&&clb(y,x+g[k].w)&&(!ram[k]||y%9==5||y%9==6);}
inline void pos(int k,int y,int x){for(int i:g[k].m){Y[i]=y;X[i]=x+cd[i];}gy[k]=y;gx[k]=x;}
// timing: node = net in the order of its level; connection = net to pin
VI tdrv,ta0,tac,cs,ci,ec,ed; VF tad,cf,ca,es,lam,csl; vector<array<float,2>> at,rq,cr; int NM,NK; bool HALF=env("HALF",0)>0; double XN=env("XN",0); double MARG,XM,w[4],sum; int late; const float RANK[4]={.371f,.458f,.545f,.555f};
inline float wire(int c){return cf[c]>=0?cf[c]:dt[abs(Y[tdrv[cs[c]]]-Y[ci[c]])*184+abs(X[tdrv[cs[c]]]-X[ci[c]])]+ca[c];}
VF ta;    // cell delay of every arc now (LUTs: the latest signal takes the fastest input)
void timing(){ for(auto&v:{&at}){v->assign(NM,{-INF,-INF});} rq.assign(NM,{INF,INF}); cr.assign(NK,{INF,INF}); ta=tad;
  for(int m=0;m<NM;m++){ array<pair<float,int>,8> q; int n=0; bool lut=false; for(int j=ta0[m];j<ta0[m+1];j++){int c=tac[j];if(c<0){at[m][-1-c]=tad[j];continue;}if(tad[j]<0){lut=true;auto&a=at[cs[c]];if(n<8)q[n++]={max(a[0],a[1])+wire(c),j};}}
    if(lut){sort(q.begin(),q.begin()+n,[](auto&a,auto&b){return a.first>b.first;});for(int i=0;i<n;i++)ta[q[i].second]=RANK[min(i,3)];}
    for(int j=ta0[m];j<ta0[m+1];j++){int c=tac[j];if(c<0)continue;float z=wire(c)+ta[j];for(int k=0;k<2;k++)at[m][k]=max(at[m][k],at[cs[c]][k]+z);} }
  for(double&v:w)v=INF; late=0;sum=0;
  for(size_t e=0;e<ec.size();e++){int c=ec[e];float z=wire(c),b=INF;for(int k=0;k<2;k++){float r=((HALF?k||ed[e]:k&&ed[e])?PER/2:PER)-es[e]-(!k&&ed[e]?XM:k&&!ed[e]?XN:0);cr[c][k]=min(cr[c][k],r);if(at[cs[c]][k]>-INF/2){float s=r-at[cs[c]][k]-z;w[k*2+ed[e]]=min<double>(w[k*2+ed[e]],s);b=min(b,s);}}if(b<0){late++;sum+=b;}}
  // (a net's need is known when all it goes to is done: nets from the last level back, their connections by source)
  static VI k0,kl; if(k0.empty()){k0.assign(NM+1,0);for(int c=0;c<NK;c++)k0[cs[c]+1]++;for(int i=0;i<NM;i++)k0[i+1]+=k0[i];kl.resize(NK);VI q=k0;for(int c=0;c<NK;c++)kl[q[cs[c]]++]=c;}
  for(int m=NM-1;m>=0;m--){ for(int i=k0[m];i<k0[m+1];i++){int c=kl[i];float z=wire(c);for(int k=0;k<2;k++)rq[m][k]=min(rq[m][k],cr[c][k]-z);}
    for(int j=ta0[m];j<ta0[m+1];j++){int c=tac[j];if(c>=0)for(int k=0;k<2;k++)cr[c][k]=min(cr[c][k],rq[m][k]-ta[j]);} }
  for(int c=0;c<NK;c++){float z=wire(c),s=INF;for(int k=0;k<2;k++)if(at[cs[c]][k]>-INF/2)s=min(s,cr[c][k]-at[cs[c]][k]-z);csl[c]=s;} }
  // cost of a ns at weight 1: about what a ns is in tiles
void weigh(bool first,double gain,double step){ timing(); for(int c=0;c<NK;c++)if(cf[c]<0){double s=csl[c]; if(first)lam[c]=gain*pow(max(0.0,min(1.0,1-(s-min(w[0],w[1]))/PER)),8); else lam[c]=max(.02,min(gain*5,lam[c]*exp(max(-.3,min(.3,-(s-MARG)*step)))));}
  for(auto&q:g){q.ac.clear();for(int c:q.co)if(lam[c]>.1)q.ac.push_back(c);} }
inline double tw(int c){return lam[c]*PT*wire(c);}
// The arrangement at large, before the annealing: wire lengths as springs (each pin to the net's outermost two), solved for all groups at once; then spread so that no part of
// the chip is over-full, and solved again with a pull to the places after the spreading, stronger every time.
struct Spread{ vector<double>&py,&px; VI L,F; double u; static int cap(int y0,int y1,int x0,int x1){int n=0;for(int y=y0;y<y1;y++)for(int x=x0;x<x1;x++)n+=clb(y,x);return n;}
  void go(VI&id,int y0,int y1,int x0,int x1){ if(id.empty())return; int h=y1-y0,wd=x1-x0; if(h<=1&&wd<=1){for(int k:id){py[k]=min(max(py[k],y0+0.),y1-1+.99);px[k]=min(max(px[k],x0+0.),x1-1+.99);}return;}
    bool v=h>=wd; int m=v?(y0+y1)/2:(x0+x1)/2; auto&p=v?py:px; double c[2]={(double)(v?cap(y0,m,x0,x1):cap(y0,y1,x0,m)),(double)(v?cap(m,y1,x0,x1):cap(y0,y1,m,x1))};
    VI s[2]; double l[2]={0,0},f[2]={0,0}; sort(id.begin(),id.end(),[&](int i,int j){return p[i]<p[j];}); for(int k:id){int q=p[k]>=m;s[q].push_back(k);l[q]+=L[k]/4.;f[q]+=F[k]/4.;}
    double tl=l[0]+l[1],tf=f[0]+f[1],U=max(u,max(tl/8,tf/6)/(c[0]+c[1])*1.02); for(int q=0;q<2;q++){ VI mv; auto over=[&]{return l[q]>c[q]*8*U||f[q]>c[q]*6*U;}; while(over()&&!s[q].empty()){int k=q?s[1].front():s[0].back();if(q)s[1].erase(s[1].begin());else s[0].pop_back();mv.push_back(k);l[q]-=L[k]/4.;f[q]-=F[k]/4.;l[!q]+=L[k]/4.;f[!q]+=F[k]/4.;}
      for(int k:mv){p[k]=q?m-.01:m+.01;s[!q].push_back(k);} if(!mv.empty())break; }
    if(v){go(s[0],y0,m,x0,x1);go(s[1],m,y1,x0,x1);}else{go(s[0],y0,y1,x0,m);go(s[1],y0,y1,m,x1);} } };
void global(int rounds,VI&hb,int site[H][Wd]){ int n=NG+hb.size(); VI var(NC,-1); for(int i=0;i<NC;i++)var[i]=cg[i]>=0?cg[i]:-1; for(size_t j=0;j<hb.size();j++)var[hb[j]]=NG+j;
  vector<double> p[2],an[2]; p[0].resize(n);p[1].resize(n); for(int k=0;k<NG;k++){p[0][k]=gy[k];p[1][k]=gx[k];} for(size_t j=0;j<hb.size();j++){p[0][NG+j]=Y[hb[j]];p[1][NG+j]=X[hb[j]];}
  VI L(n,0),F(n,0);for(int k=0;k<NG;k++)for(int j=gt0[k];j<gt0[k+1];j++){L[k]+=gtl[j];F[k]+=gtf[j];}
  for(int it=0;it<=rounds;it++){ for(int ax=0;ax<2;ax++){ vector<double>&x=p[ax]; vector<double> D(n,1e-6),B(n,0); vector<array<int,2>> E;VF W; for(int k=0;k<n;k++)B[k]=1e-6*x[k];
      auto at_=[&](int i){int q=var[i];return q<0?(double)(ax?X[i]:Y[i]):x[q]+(ax&&q<NG?cd[i]:0);};
      auto con=[&](int i,int j,double w){int q=var[i],r_=var[j];if(q==r_)return;double oi=ax&&q>=0&&q<NG?cd[i]:0,oj=ax&&r_>=0&&r_<NG?cd[j]:0;if(q>=0&&r_>=0){E.push_back({q,r_});W.push_back(w);D[q]+=w;D[r_]+=w;B[q]+=w*(oj-oi);B[r_]+=w*(oi-oj);}else if(q>=0){D[q]+=w;B[q]+=w*(at_(j)-oi);}else if(r_>=0){D[r_]+=w;B[r_]+=w*(at_(i)-oj);}};
      for(int m=0;m<NN;m++){int a0=np0[m],a1=np0[m+1],lo=np[a0],hi=np[a0];double vl=1e9,vh=-1e9;for(int j=a0;j<a1;j++){double z=at_(np[j]);if(z<vl){vl=z;lo=np[j];}if(z>vh){vh=z;hi=np[j];}}if(lo==hi)hi=np[a0]==lo?np[a1-1]:np[a0];
        double c=qf[m]*(ax?1:VW)*2/(a1-a0-1);for(int j=a0;j<a1;j++){int i=np[j];double z=at_(i);if(i!=lo&&i!=hi){con(i,lo,c/max(1.,z-vl));con(i,hi,c/max(1.,vh-z));}}con(lo,hi,c/max(1.,vh-vl));}
      if(it>2)for(int c=0;c<NK;c++)if(cf[c]<0&&lam[c]>.1){int i=tdrv[cs[c]],j=ci[c];double z=fabs(at_(i)-at_(j));con(i,j,2*lam[c]/max(1.,z));}
      if(it)for(int k=0;k<n;k++){double w=.012*it*(L[k]+F[k]+(k>=NG?80:0))/4./max(1.,fabs(x[k]-an[ax][k]));D[k]+=w;B[k]+=w*an[ax][k];}
      vector<double> R_(n),z(n),d(n),q(n); auto mul=[&](vector<double>&u,vector<double>&o){for(int k=0;k<n;k++)o[k]=D[k]*u[k];for(size_t e=0;e<E.size();e++){o[E[e][0]]-=W[e]*u[E[e][1]];o[E[e][1]]-=W[e]*u[E[e][0]];}};
      mul(x,q);double rz=0,r0=0;for(int k=0;k<n;k++){R_[k]=B[k]-q[k];z[k]=R_[k]/D[k];d[k]=z[k];rz+=R_[k]*z[k];} r0=rz; for(int i=0;i<200&&rz>r0*1e-8&&rz>1e-9;i++){mul(d,q);double dq=0;for(int k=0;k<n;k++)dq+=d[k]*q[k];double al=rz/dq,z2=0;for(int k=0;k<n;k++){x[k]+=al*d[k];R_[k]-=al*q[k];z[k]=R_[k]/D[k];z2+=R_[k]*z[k];}double be=z2/rz;rz=z2;for(int k=0;k<n;k++)d[k]=z[k]+be*d[k];}
      for(int k=0;k<n;k++)x[k]=min(max(x[k],2.),55.9); }
    an[0]=p[0];an[1]=p[1]; Spread s{an[0],an[1],L,F,.8}; VI id(NG);for(int k=0;k<NG;k++)id[k]=k; s.go(id,2,55,2,56);
    // block RAMs: the nearest free site, those furthest out first
    { vector<array<double,3>> o; for(size_t j=0;j<hb.size();j++)o.push_back({-fabs(p[1][NG+j]-28),(double)j,0});sort(o.begin(),o.end()); for(auto&r:*(array<array<int,Wd>,H>*)site)for(int&z:r)if(z>=0)z=-1; for(auto&e:o){int j=e[1],by=0,bx=0;double b=1e9;for(int y:{10,28,46})for(int x=2;x<54;x+=3)if(site[y][x]==-1){double q=fabs(y-p[0][NG+j])+fabs(x-p[1][NG+j]);if(q<b){b=q;by=y;bx=x;}}site[by][bx]=hb[j];an[0][NG+j]=by;an[1][NG+j]=bx;} }
    vector<short> sy=Y,sx=X; for(int k=0;k<NG;k++){int y=an[0][k],x=min(an[1][k],55.-g[k].w);if(ram[k]){int b=99,c=y;for(int q=2;q<55;q++)if((q%9==5||q%9==6)&&abs(q-y)<b){b=abs(q-y);c=q;}y=c;}if(y%9==1)y++;pos(k,y,x);} for(size_t j=0;j<hb.size();j++){Y[hb[j]]=an[0][NG+j];X[hb[j]]=an[1][NG+j];}
    double s1=0;for(int m=0;m<NN;m++)s1+=wl(m); weigh(it<3,env("TGAIN",8),env("TSTEP",.02)*2); if(it%5==0||it==rounds)printf("springs %d: wire %.0f slack %.2f %.2f %.2f %.2f\n",it,s1,w[0],w[1],w[2],w[3]); } }
int main(int a,char**v){ DIR=v[1]; double T=atof(v[3]),T0=a>4?atof(v[4]):2; VW=env("VW",1); CAP=env("CAP",6.3); FCAP=env("FCAP",4.5); MARG=env("MARG",3); XM=env("XM",.6); int seed=env("SEED",1),NT=env("NT",6); MPW=env("MPW",16); HM=env("HM",800); RA=env("RA",.35); PW=env("PW",12); HT=env("HT",4); PT=env("PT",14); double gain=env("TGAIN",8),step=env("TSTEP",.02);
  K=rd<int>("k");cg=rd<int>("cg");cd=rd<int>("cd");gy=rd<int>("gy");gx=rd<int>("gx");gt0=rd<int>("gt0");gtl=rd<int>("gtl");gtf=rd<int>("gtf");gr0=rd<int>("gr0");gr=rd<int>("gr");ram=rd<int>("ram");np0=rd<int>("np0");np=rd<int>("np");qf=rd<float>("qf");dt=rd<float>("dt");
  tdrv=rd<int>("tdrv");ta0=rd<int>("ta0");tac=rd<int>("tac");cs=rd<int>("cs");ci=rd<int>("ci");ec=rd<int>("ec");ed=rd<int>("ed");tad=rd<float>("tad");cf=rd<float>("cf");ca=rd<float>("ca");es=rd<float>("es");
  auto cy=rd<int>("cy"),cx=rd<int>("cx"); NC=K.size();NG=gy.size();NN=qf.size();NM=tdrv.size();NK=cs.size(); Y.resize(NC);X.resize(NC);for(int i=0;i<NC;i++){Y[i]=cy[i];X[i]=cx[i];} lam.assign(NK,0);csl.assign(NK,0);
  g.resize(NG); for(int k=0;k<NG;k++)g[k].w=gt0[k+1]-gt0[k]-1; for(int i=0;i<NC;i++)if(cg[i]>=0)g[cg[i]].m.push_back(i); for(int k=0;k<NG;k++)pos(k,gy[k],gx[k]);
  if(const char*s=getenv("START")){FILE*f=fopen(s,"r");int k,y,x;for(int i=0;i<NC;i++){if(fscanf(f,"%d%d%d",&k,&y,&x)!=3)return 1;Y[i]=y;X[i]=x;}fclose(f);for(int k=0;k<NG;k++){int i=g[k].m[0];pos(k,Y[i],X[i]-cd[i]);}}
  cn.resize(NC);cc.resize(NC);for(int n=0;n<NN;n++)for(int j=np0[n];j<np0[n+1];j++)cn[np[j]].push_back(n);
  for(int c=0;c<NK;c++){int p=tdrv[cs[c]],q=ci[c];if(cf[c]>=0||p==q||(cg[p]>=0&&cg[p]==cg[q]))continue;cc[p].push_back(c);cc[q].push_back(c);}
  auto uniq=[](VI&q){sort(q.begin(),q.end());q.erase(unique(q.begin(),q.end()),q.end());};
  for(auto&q:g){for(int i:q.m){q.nt.insert(q.nt.end(),cn[i].begin(),cn[i].end());q.co.insert(q.co.end(),cc[i].begin(),cc[i].end());}uniq(q.nt);uniq(q.co);}
  // hard blocks: the block RAMs' sites, and multipliers by their kind and size
  int site[H][Wd];for(auto&r:site)for(int&z:r)z=-2; for(int y:{10,28,46})for(int x=2;x<54;x+=3)if(y==28?(!(x>=26&&x<=29)&&x<=47):(x>=5&&x<=50))site[y][x]=-1;
  VI hb,hd; for(int i=0;i<NC;i++){if(K[i]==4){if(site[Y[i]][X[i]]!=-1){fprintf(stderr,"block RAM off its sites: %d %d\n",Y[i],X[i]);return 1;}site[Y[i]][X[i]]=i;hb.push_back(i);}else if(K[i]==6||K[i]==9)hd.push_back(i);}
  if(int n=env("GP",30))global(n,hb,site);
  for(int k=0;k<NG;k++)putg(k,gy[k],gx[k],1);
  vector<string> nm; {FILE*f=fopen((DIR+"/kinds").c_str(),"r");char b[64];while(f&&fscanf(f,"%63s",b)==1)nm.push_back(b);if(f)fclose(f);}
  nc.resize(NN);bx.resize(NN);double tot=0;auto fresh=[&]{tot=0;for(int n=0;n<NN;n++){bx[n]=box(n);tot+=nc[n]=bl(bx[n],n);}};fresh();
  VI cap(NK); auto t0=chrono::steady_clock::now(); double tp=T0,T1=env("T1",min(.15,T0)),R=20; atomic<long long> ita{0},aca{0},itr{0},acr{0};
  weigh(true,gain,step); printf("cells %d groups %d nets %d connections %d: start wire %.0f slack %.2f %.2f %.2f %.2f\n",NC,NG,NN,NK,tot,w[0],w[1],w[2],w[3]);
  int rep=0,tn=0,TN=env("TN",400); double c0=env("CW0",.1),c1=env("CW1",2); CW=c0; rs=seed*0x9E3779B97F4A7C15ULL+1;for(int i=0;i<9;i++)rnd();
  for(int round=0;T>0;round++){ if(round)fresh();
    { VI ns,ks;VF nw; for(int b=0;b<HM;b++){ int i,j; bool br=rnd()%4!=0||hd.empty(); i=br?hb[rnd()%hb.size()]:hd[rnd()%hd.size()]; int oy=Y[i],ox=X[i],ny,nx;
        if(br){ ny=10+18*(rnd()%3);if(rnd()%2)ny=oy;nx=2+3*(rnd()%18);if(rnd()%2)nx=ox+3*(int(rnd()%5)-2);if(nx<2||nx>53||site[ny][nx]==-2||(ny==oy&&nx==ox))continue;j=site[ny][nx]; }
        else { j=hd[rnd()%hd.size()];if(j==i||K[j]!=K[i]||nm.size()!=(size_t)NC||nm[i]!=nm[j])continue;ny=Y[j];nx=X[j];if(ny==oy&&nx==ox)continue; }
        ns=cn[i];ks=cc[i];if(j>=0){ns.insert(ns.end(),cn[j].begin(),cn[j].end());ks.insert(ks.end(),cc[j].begin(),cc[j].end());}uniq(ns);uniq(ks); double d=0;for(int c:ks)d-=tw(c);
        Y[i]=ny;X[i]=nx;if(j>=0){Y[j]=oy;X[j]=ox;} nw.clear();for(int n:ns){float z=wl(n);nw.push_back(z);d+=z-nc[n];}for(int c:ks)d+=tw(c);
        if(d<=0||uu()<exp(-d/(tp*HT))){for(size_t q=0;q<ns.size();q++)nc[ns[q]]=nw[q];if(br){site[ny][nx]=i;site[oy][ox]=j;}}else{Y[i]=oy;X[i]=ox;if(j>=0){Y[j]=ny;X[j]=nx;}} } }
    int wy=round%3?15:27,wx=round%3?16:29,oy=rnd()%wy,ox=rnd()%wx,nx_=(Wd+ox)/wx+1,ny_=(H+oy)/wy+1; vector<VI> in(nx_*ny_); auto wid=[&](int y,int x){return (y+oy)/wy*nx_+(x+ox)/wx;};
    for(int k=0;k<NG;k++){int q=wid(gy[k],gx[k]);if(q==wid(gy[k],gx[k]+g[k].w))in[q].push_back(k);}
    VI od;for(size_t i=0;i<in.size();i++)if(in[i].size()>5)od.push_back(i);sort(od.begin(),od.end(),[&](int p,int q){return in[p].size()>in[q].size();}); atomic<int> nx{0};
    auto work=[&](int id){ rs=(seed*1000003ULL+round)*0x9E3779B97F4A7C15ULL+id*77777ULL+1;for(int j=0;j<8;j++)rnd(); long long it=0,ac=0,nr=0,ar=0; float nw[4096];Box nb[4096];
      for(int q_;(q_=nx++)<(int)od.size();){ int W=od[q_];VI&L=in[W]; for(int b=0,be=L.size()*MPW;b<be;b++){ it++; int k=L[rnd()%L.size()];G&q=g[k]; int y0=gy[k],x0=gx[k],y,x;bool rl=false;
          int z=rnd()%4; if(z==0&&!q.nt.empty()){int n=q.nt[rnd()%q.nt.size()],i=np[np0[n]+rnd()%(np0[n+1]-np0[n])];y=Y[i]+int(rnd()%5)-2;x=X[i]+int(rnd()%5)-2;}
          else if(z==1&&!q.ac.empty()){int c=q.ac[rnd()%q.ac.size()],i=cg[ci[c]]==k?tdrv[cs[c]]:ci[c];y=Y[i]+int(rnd()%5)-2;x=X[i]+int(rnd()%5)-2;}
          else{rl=true;nr++;int r=max(1,(int)(R+uu()));y=y0+int(rnd()%(2*r+1))-r;x=x0+int(rnd()%(2*r+1))-r;}
          if((y==y0&&x==x0)||!okg(k,y,x)||wid(y,x)!=W||wid(y,x+q.w)!=W||q.nt.size()>4096)continue;
          double d=0; for(int c:q.ac)d-=tw(c); d+=putg(k,y0,x0,-1)+putg(k,y,x,1); pos(k,y,x); for(size_t j=0;j<q.nt.size();j++){int n=q.nt[j];nb[j]=q.w?box(n):after(n,y0,x0,y,x);nw[j]=bl(nb[j],n);d+=nw[j]-nc[n];} for(int c:q.ac)d+=tw(c);
          if(d<=0||uu()<exp(-d/tp)){ac++;ar+=rl;for(size_t j=0;j<q.nt.size();j++){nc[q.nt[j]]=nw[j];bx[q.nt[j]]=nb[j];}}else{pos(k,y0,x0);putg(k,y,x,-1);putg(k,y0,x0,1);} } }
      ita+=it;aca+=ac;itr+=nr;acr+=ar; };
    vector<thread> th;for(int j=1;j<NT;j++)th.emplace_back(work,j);work(0);for(auto&t:th)t.join();
    double el=chrono::duration<double>(chrono::steady_clock::now()-t0).count()/T; if(el>=1)break;
    tp=T0*pow(T1/T0,min(1.0,el/.95));if(itr>1000)R=max(1.0,min(25.0,R*(1-RA+acr/(double)itr)));itr=0;acr=0;CW=c0*pow(c1/c0,min(1.0,el/.8)); if(int(el*TN)>tn){tn=el*TN;weigh(false,gain,step);}
    if(int(el*10)>rep){rep=el*10;printf("%3.0f%% T %.2f wire %.0f moves %lldM taken %.2f R %.1f slack gpu %.2f gpu>ser %.2f ser>gpu %.2f ser %.2f late %d %.0f ns\n",el*100,tp,tot,(long long)ita/1000000,aca/(double)ita,R,w[0],w[1],w[2],w[3],late,sum);fflush(stdout);} }
  CW=c1; fresh();
  // mending
  { double lim=env("REP",20),WQ=env("REPW",60),GM=env("REPM",3); auto r0=chrono::steady_clock::now(); double bs=-INF; vector<short> bY,bX;  int since=0; VI lk(NC,-1); vector<VI> an(NC); for(int m=0;m<NM;m++)an[tdrv[m]].push_back(m);
    auto pen=[&](int k,const VI&m,const VI&co){ double P=0; auto add=[&](float s){if(s<GM){float z=(GM-s)/GM;z*=z;P+=z*z;}}; (void)k;
      // what arrives at a net of the group, and is needed at its pins, with the wires as they are now
      static thread_local vector<pair<int,array<float,2>>> A,B; A.clear();B.clear();
      for(int i:m)for(int n:an[i]){array<float,2> z={-INF,-INF},r={INF,INF};for(int j=ta0[n];j<ta0[n+1];j++){int c=tac[j];if(c<0)z[-1-c]=max(z[-1-c],tad[j]);else{float u=wire(c)+ta[j];for(int q=0;q<2;q++)z[q]=max(z[q],at[cs[c]][q]+u);}}A.push_back({n,z});(void)r;}
      for(int c:co){float u=wire(c);int n=cs[c];array<float,2> z=at[n];for(auto&q:A)if(q.first==n)z=q.second;float s=INF;for(int q=0;q<2;q++)if(z[q]>-INF/2)s=min(s,cr[c][q]-z[q]-u);add(s);}
      return P; };
    for(int r=0;;r++){ timing();double lo=INF;for(double z:w)lo=min(lo,z);double q=min(lo,GM)*200+sum;if(q>bs+.5){bs=q;bY=Y;bX=X;since=0;}else since++; double t=chrono::duration<double>(chrono::steady_clock::now()-r0).count(); bool end=t>lim||since>40;
      if(r==0||end)printf("mend %d: slack gpu %.2f gpu>ser %.2f ser>gpu %.2f ser %.2f late %d %.0f ns, %.0f s\n",r,w[0],w[1],w[2],w[3],late,sum,t); if(end)break;
      vector<pair<float,int>> o; for(int k=0;k<NG;k++){float s=INF;for(int c:g[k].co)s=min(s,csl[c]);if(s<GM)o.push_back({s+(float)uu()*1.2f,k});} for(int i:hb){float s=INF;for(int c:cc[i])s=min(s,csl[c]);if(s<GM)o.push_back({s,-1-i});} sort(o.begin(),o.end()); if(o.size()>3000)o.resize(3000);
      for(auto&e:o){ int k=e.second; bool blk=k<0; VI one; if(blk)one={-1-k}; const VI&m=blk?one:g[k].m;const VI&co=blk?cc[-1-k]:g[k].co; const VI&nt=blk?cn[-1-k]:g[k].nt; bool ok=true;for(int i:m)ok=ok&&lk[i]!=r;if(!ok)continue; double P0=pen(k,m,co);if(P0<=0)continue;
        int y0=blk?Y[m[0]]:gy[k],x0=blk?X[m[0]]:gx[k]; double be=-.02;int by=-1,bx=-1; auto dw=[&]{double d=0;for(int n:nt)d+=wl(n)-nc[n];return d;};
        if(blk){ int i=m[0]; for(int y:{10,28,46})for(int x=2;x<54;x+=3)if(site[y][x]==-1){Y[i]=y;X[i]=x;double E=WQ*(pen(k,m,co)-P0)+dw();if(E<be){be=E;by=y;bx=x;}} Y[i]=y0;X[i]=x0; if(by<0)continue; site[y0][x0]=-1;site[by][bx]=i;Y[i]=by;X[i]=bx; }
        else { vector<array<int,2>> nb;for(int c:co)if(csl[c]<GM){int i=cg[ci[c]]==k?tdrv[cs[c]]:ci[c];nb.push_back({Y[i],X[i]});} if(nb.empty())continue; double off=putg(k,y0,x0,-1);
          for(int z=0;z<60;z++){ auto&p=nb[rnd()%nb.size()];auto&s=nb[rnd()%nb.size()];double f=z%3?uu():0;int J=z<30?1:3,y=p[0]+(s[0]-p[0])*f+int(rnd()%(2*J+1))-J,x=p[1]+(s[1]-p[1])*f+int(rnd()%(2*J+1))-J;if(z>=45){y=y0+int(rnd()%7)-3;x=x0+int(rnd()%7)-3;}
            if(!okg(k,y,x)||(y==y0&&x==x0))continue;pos(k,y,x);double E=WQ*(pen(k,m,co)-P0);if(E<be){double c=putg(k,y,x,1);putg(k,y,x,-1);E+=off+c+dw();if(E<be){be=E;by=y;bx=x;}}}
          if(by<0){pos(k,y0,x0);putg(k,y0,x0,1);continue;} pos(k,by,bx);putg(k,by,bx,1); }
        for(int n:nt)nc[n]=wl(n);for(int i:m)lk[i]=r;for(int c:co){lk[ci[c]]=r;lk[tdrv[cs[c]]]=r;} } }
    Y=bY;X=bX;for(int k=0;k<NG;k++){int i=g[k].m[0];gy[k]=Y[i];gx[k]=X[i]-cd[i];} }
  for(auto&r:tl)for(auto&t:r)t=Tile(); for(int k=0;k<NG;k++)putg(k,gy[k],gx[k],1); int o1=0,o2=0,o3=0;for(auto&r:tl)for(auto&t:r){o1+=t.l>32;o2+=t.f>24;o3+=t.pr>3;}
  timing();tot=0;for(int n=0;n<NN;n++)tot+=wl(n); double wst=INF;for(int i=0;i<3;i++)wst=min(wst,w[i]+(i==1?XM:0));
  printf("end wire %.0f slack gpu %.2f gpu>ser %.2f (with XM %.1f) ser>gpu %.2f ser %.2f late %d: %.1f MHz; too full: LUTs %d registers %d pairs %d\n",tot,w[0],w[1],XM,w[2],w[3],late,1000/(PER-wst),o1,o2,o3);
  FILE*f=fopen(v[2],"w");for(int i=0;i<NC;i++)fprintf(f,"%d %d %d\n",K[i],Y[i],X[i]);fclose(f); }
