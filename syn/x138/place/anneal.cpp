// anneal IN OUT SECONDS [LC=4] [FC=4]: global placement of a GW5AST-138 netlist by simulated annealing.
// The chip is cut into windows; NT threads (environment, 4 if not given) each take a window and anneal what lies wholly inside, what is
// outside stands still as terminals. Every round the windows lie elsewhere, so nothing stays at a border. (Large windows at first were worse.)
// Between rounds wire lengths and prices of the whole chip are made exact again.
// WT: wires that should be short, of sta.py.  VW: weight of a tile down against one across (the chip has fewer wires down). START: other places to start from. PUSH: a map of groute's,
// where its nets crowd: cells are pushed out of there.
// Results differ a little from run to run.
// Cost: half-perimeter wire length (with a fan-out factor) + crowded tiles + a price on places where the wiring demand is above TGT.
// IN: "c kind y x" a cell, "n k i.." a net, "g k i dx .." cells that move as one, dx columns right of the first, "h k i .." multipliers in a row, "p i j" two that share a site. Kinds: 0 LUT 1 FF in its LUT's slot 10 FF in one of its own 2 ALU 3 RAM16 4 BSRAM 5 DSP 6 DSP, two sites 7 MUX2 8 fixed 9 fixed DSP
#include <cstdio>
#include <cstdlib>
#include <cmath>
#include <vector>
#include <chrono>
#include <algorithm>
#include <thread>
#include <atomic>
#include <array>
using namespace std;
const int H=111,Wd=184; int BY=6,BX=8;
struct Cell{int k; short y,x;}; vector<Cell> c; vector<vector<int>> net, cn; struct Grp{vector<int> m,dx,nt; int w; vector<int> o; bool big=false;}; vector<Grp> G; vector<int> stamp; vector<float> qf; vector<float> nc;
int lo[H][Wd],fo[H][Wd]; /* quarters; a window's own while a thread has it */ float price[H][Wd],push[H][Wd]; int own[H][60]; double dem[H][Wd];
thread_local unsigned long long s=88172645463325252ULL; inline unsigned rnd(){s^=s<<13;s^=s>>7;s^=s<<17;return s>>16;} inline double u(){return (rnd()&0xFFFFFF)/16777216.0;}
double VW=1.4,LC=4,FC=4,TGT=85,PW=1.0,CW=1,TOP=7;   // CW: weight of the crowding, small at first (cells may pass through each other), full at the end. TOP: slots of the 8 to use at most
static const int LEFT=getenv("LEFT")?atoi(getenv("LEFT")):3;   // first column in use: what is left of it is kept for the DDR3 controller, that Gowin places
static const int SHR=getenv("SHR")?atoi(getenv("SHR")):0;   // columns LEFT .. SHR-1 are shared with the controller: slots 4-7 of a tile are ours, 0-3 its own, so that it spreads over the rows
static const int LEFTB=getenv("LEFTB")?atoi(getenv("LEFTB")):LEFT;   // the same for block RAMs: the controller has 16, of 32 bits, and Gowin takes two sites for each of those
bool clb(int y,int x){return y>=3&&y<=108&&y%9!=1&&x>=LEFT&&x<=180;}
// every site of the chip (340 and 298), asked of Gowin one by one (tools: a small circuit with INS_LOC for each)
bool bs(int y,int k){ if(3*k+2<LEFTB) return false; if(y==10||y==100) return k>=0&&k<=59; if(y==46||y==64) return k>=1&&k<=58; if(y==28||y==82) return k>=2&&k<=57&&!(k>=28&&k<=31); return false;}
bool ds(int y,int k){ if(k<0||k>59) return false; if(y==55) return k!=29&&k!=30; return y==19||y==37||y==73||y==91;}
float wl(int n){int y0=999,y1=-1,x0=999,x1=-1; for(int i:net[n]){auto&q=c[i]; y0=min<int>(y0,q.y);y1=max<int>(y1,q.y);x0=min<int>(x0,q.x);x1=max<int>(x1,q.x);} return (VW*(y1-y0)+x1-x0)*qf[n];}
vector<float> nwt;    // nets of WT, that only pull: their weight
// RECC (with REC): what a net costs where wires are many. UH, UV: the wires across and down over a tile if every net spreads evenly over its box (averaged over 7 x 7 tiles);
// above RECH and RECV the wire there costs more, by RECC times what is over; SH, SV: sums of that from the corner on, so a box costs four looks.
static double RECC=0,RECH=70,RECV=48; static double SH[H+1][Wd+1],SV[H+1][Wd+1];
float wlc(int n){ if(RECC<=0)return wl(n); int y0=999,y1=-1,x0=999,x1=-1; for(int i:net[n]){auto&q=c[i]; y0=min<int>(y0,q.y);y1=max<int>(y1,q.y);x0=min<int>(x0,q.x);x1=max<int>(x1,q.x);}
  double A_=(y1-y0+1.0)*(x1-x0+1); auto sm=[&](double (*S)[Wd+1]){return (S[y1+1][x1+1]-S[y0][x1+1]-S[y1+1][x0]+S[y0][x0])/A_;}; return (VW*(y1-y0)*(1+sm(SV))+(x1-x0)*(1+sm(SH)))*qf[n]; }
void crowded(double&oh,double&ov,double&mh,double&mv){ static double D[2][H+1][Wd+1],U[H+1][Wd+1]; for(auto&d:D)for(auto&r:d)for(double&v:r)v=0; oh=ov=mh=mv=0;
  for(size_t n=0;n<net.size();n++){ if(nwt[n]>0)continue; int y0=999,y1=-1,x0=999,x1=-1; for(int i:net[n]){auto&q=c[i]; y0=min<int>(y0,q.y);y1=max<int>(y1,q.y);x0=min<int>(x0,q.x);x1=max<int>(x1,q.x);}
    double A_=(y1-y0+1.0)*(x1-x0+1); for(int k=0;k<2;k++){double w=qf[n]*(k?y1-y0:x1-x0)/A_; auto&d=D[k]; d[y0][x0]+=w;d[y0][x1+1]-=w;d[y1+1][x0]-=w;d[y1+1][x1+1]+=w;} }
  for(int k=0;k<2;k++){ auto&d=D[k]; for(int y=0;y<H;y++)for(int x=0;x<Wd;x++)d[y][x]+=(y?d[y-1][x]:0)+(x?d[y][x-1]:0)-(y&&x?d[y-1][x-1]:0);
    for(int y=0;y<=H;y++)for(int x=0;x<=Wd;x++)U[y][x]=y&&x?d[y-1][x-1]+U[y-1][x]+U[y][x-1]-U[y-1][x-1]:0; auto&S=k?SV:SH; double T_=k?RECV:RECH;
    for(int y=0;y<=H;y++)for(int x=0;x<=Wd;x++){ if(!y||!x){S[y][x]=0;continue;} int a=max(0,y-4),b=min(H,y+3),e=max(0,x-4),f=min(Wd,x+3); double u=(U[b][f]-U[a][f]-U[b][e]+U[a][e])/((b-a)*(f-e)),o=max(0.0,u/T_-1);
      (k?ov:oh)+=o; (k?mv:mh)=max(k?mv:mh,u); S[y][x]=RECC*o+S[y-1][x]+S[y][x-1]-S[y-1][x-1]; } } }
inline double over(double o,double cap){ double e=o-cap,z=o-TOP; return CW*((e>0?e*e*2:0)+(z>0?z*z*30:0)+o*o*0.03); }
static const bool SW=getenv("SWAP")&&atoi(getenv("SWAP")); int wt(int k){return k==10?4:k==3?24:k==2?5:k==7||k==1?0:4;} int wf(int k){return k==1||k==10?4:0;}
vector<array<int,2>> pairs; vector<int> k0;      // p: two small multipliers on one site; the kinds as they came
vector<vector<int>> chain; vector<char> inch;    // multipliers side by side (h), and who is in one
// TG (sta.py): timing. The delays are worked out anew TN times in a run, and every wire pulls with a weight that grows while the slack through it is below MARG
// and falls while it is above, so that paths do not take turns at being late.
struct Arc{int d,i; float fix,t,lam; bool end;}; vector<Arc> A; vector<int> topo,fst,lst; vector<char> k2; vector<float> lau; vector<array<float,2>> at,rq; size_t NB=0; vector<int> bc,bg; double TGAIN=8,MARG=.7,TSTEP=.05;
inline float dly(const Arc&a){ if(a.fix>=0)return a.fix; int d=abs(c[a.d].y-c[a.i].y)+abs(c[a.d].x-c[a.i].x); return d==0?(a.fix==-2||a.fix<-12?.02:.1):d<3?.2+.05*d:(.3+.053*d)*(a.fix==-3||a.fix==-13?1.2:a.fix==-4||a.fix==-14?1.6:a.fix==-5||a.fix==-15?2:1); }
void tprep(){ int n=c.size(); stable_sort(A.begin(),A.end(),[](const Arc&p,const Arc&q){return p.d<q.d;}); fst.assign(n+1,0); for(auto&a:A)fst[a.d+1]++; for(int i=0;i<n;i++)fst[i+1]+=fst[i];
  vector<int> dg(n,0); for(auto&a:A)if(!a.end&&lau[a.i]<0)dg[a.i]++; topo.clear(); for(int i=0;i<n;i++)if(!dg[i])topo.push_back(i);
  for(size_t k=0;k<topo.size();k++)for(int j=fst[topo[k]];j<fst[topo[k]+1];j++)if(!A[j].end&&lau[A[j].i]<0&&--dg[A[j].i]==0)topo.push_back(A[j].i); }
void timing(bool first,double&w0,double&w1,int&late,double&sum){ const float I=1e9; int n=c.size(); at.assign(n,{-I,-I}); rq.assign(n,{I,I}); for(int i=0;i<n;i++)if(lau[i]>=0)at[i][k2[i]]=lau[i];
  for(int i:topo)for(int j=fst[i];j<fst[i+1];j++){auto&a=A[j];if(a.end||lau[a.i]>=0)continue;float w=dly(a)+a.t;for(int k=0;k<2;k++)at[a.i][k]=max(at[a.i][k],at[i][k]+w);}
  vector<float> es(n,0); w0=w1=I; for(auto it=topo.rbegin();it!=topo.rend();++it){int i=*it;for(int j=fst[i];j<fst[i+1];j++){auto&a=A[j];float w=dly(a)+a.t;for(int k=0;k<2;k++){
    float r=a.end?((SW?k||k2[a.i]:k&&k2[a.i])?10:20)-w:lau[a.i]>=0?I:rq[a.i][k]-w; rq[i][k]=min(rq[i][k],r); if(a.end&&at[i][k]>-I/2){float s=r-at[i][k];(k&&k2[a.i]?w1:w0)=min<double>(k&&k2[a.i]?w1:w0,s);if(s<es[a.i])es[a.i]=s;}}}}
  late=0;sum=0;for(float e:es)if(e<0){late++;sum+=e;}
  for(auto&a:A){ if(a.fix>=0)continue; float w=dly(a)+a.t,s=I; for(int k=0;k<2;k++)if(at[a.d][k]>-I/2){float r=a.end?((SW?k||k2[a.i]:k&&k2[a.i])?10:20)-w:lau[a.i]>=0?I:rq[a.i][k]-w;s=min(s,r-at[a.d][k]);}
    if(first)a.lam=TGAIN*pow(max(0.0,min(1.0,1-(s-w0)/20)),8); else a.lam=max(.02,min(TGAIN*4,a.lam*exp(max(-.3,min(.3,-(s-MARG)*TSTEP))))); }
}
void demand(){ // wiring per tile
  static double D[H+1][Wd+1]; for(auto&r:D)for(double&v:r)v=0;
  for(size_t n=0;n<net.size();n++){if(nwt[n]>0)continue; int y0=999,y1=-1,x0=999,x1=-1; for(int i:net[n]){auto&q=c[i]; y0=min<int>(y0,q.y);y1=max<int>(y1,q.y);x0=min<int>(x0,q.x);x1=max<int>(x1,q.x);}
    double w=nc[n]/((y1-y0+1.0)*(x1-x0+1)); D[y0][x0]+=w; D[y0][x1+1]-=w; D[y1+1][x0]-=w; D[y1+1][x1+1]+=w;}
  for(int y=0;y<H;y++){double r=0;for(int x=0;x<Wd;x++){r+=D[y][x];dem[y][x]=r+(y?dem[y-1][x]:0);}}
}
double hot(double&mx){ // bins; sets the prices
  demand(); mx=0; double sm=0; 
  for(int y=0;y<H;y+=BY)for(int x=0;x<Wd;x+=BX){double a=0;int n=0;for(int i=y;i<min(H,y+BY);i++)for(int j=x;j<min(Wd,x+BX);j++){a+=dem[i][j];n++;} a/=n; mx=max(mx,a); double e=max(0.0,a/TGT-1); sm+=e;
    for(int i=y;i<min(H,y+BY);i++)for(int j=x;j<min(Wd,x+BX);j++) price[i][j]=0.6*price[i][j]+PW*(e>0?e*20:-min<double>(price[i][j]*0.2,1));}
  for(int y=0;y<H;y++)for(int x=0;x<Wd;x++)price[y][x]=max(price[y][x],push[y][x]);
  return sm;}
int main(int a,char**v){
  FILE*f=fopen(v[1],"r"); char t; while(fscanf(f," %c",&t)==1){ if(t=='c'){int k,y,x;fscanf(f,"%d%d%d",&k,&y,&x);c.push_back({k,(short)y,(short)x});} else if(t=='h'){int k;fscanf(f,"%d",&k);vector<int>q(k);for(int&j:q)fscanf(f,"%d",&j);chain.push_back(q);} else if(t=='p'){int i,j;fscanf(f,"%d%d",&i,&j);pairs.push_back({i,j});} else if(t=='g'){int k;fscanf(f,"%d",&k);Grp g;g.w=0;for(int j=0;j<k;j++){int i,d;fscanf(f,"%d%d",&i,&d);g.m.push_back(i);g.dx.push_back(d);g.w=max(g.w,d);}G.push_back(g);} else {int k;fscanf(f,"%d",&k);vector<int>q(k);for(int&i:q)fscanf(f,"%d",&i);net.push_back(q);} } fclose(f);
  lau.assign(c.size(),-1); k2.assign(c.size(),0); if(getenv("TGAIN"))TGAIN=atof(getenv("TGAIN")); if(getenv("MARG"))MARG=atof(getenv("MARG")); if(getenv("TSTEP"))TSTEP=atof(getenv("TSTEP"));
  if(getenv("TG")){f=fopen(getenv("TG"),"r");char t;int i,j;float x,y;while(fscanf(f," %c %d %d %f %f",&t,&i,&j,&x,&y)==5){if(t=='o'){lau[i]=y;k2[i]=j;}else if(t=='c')k2[i]=1;else A.push_back({i,j,x,y,0,t=='e'});}fclose(f);}
  if(getenv("NOCHAIN"))chain.clear();
  for(auto&q:c)k0.push_back(q.k); { vector<int> to(c.size()); for(size_t i=0;i<to.size();i++)to[i]=i; for(auto&p:pairs){to[p[1]]=p[0];c[p[1]].k=8;lau[p[0]]=max(lau[p[0]],lau[p[1]]);lau[p[1]]=-1;}      // the second is the first from here on
    if(!pairs.empty()){for(auto&q:net){for(int&i:q)i=to[i];sort(q.begin(),q.end());q.erase(unique(q.begin(),q.end()),q.end());} for(auto&a:A){a.d=to[a.d];a.i=to[a.i];}} }
  if(getenv("START")){f=fopen(getenv("START"),"r");for(auto&q:c){int k,y,x;fscanf(f,"%d%d%d",&k,&y,&x);q.y=y;q.x=x;}fclose(f);}
  nwt.assign(net.size(),0); if(getenv("WT")){f=fopen(getenv("WT"),"r");int i,j;float w;while(fscanf(f," w %d %d %f",&i,&j,&w)==3){net.push_back({i,j});nwt.push_back(w);}fclose(f);}
  if(getenv("PUSH")){f=fopen(getenv("PUSH"),"r");double w=atof(getenv("PUSHW")?getenv("PUSHW"):"4");for(auto&r:push)for(float&z:r){fscanf(f,"%f",&z);z=min(z*w,30.0);}fclose(f);}
  if(getenv("VW"))VW=atof(getenv("VW")); double T=atof(v[3]); if(a>4)LC=atof(v[4]); if(a>5)FC=atof(v[5]); if(a>6)TGT=atof(v[6]);
  vector<int> pm(c.size()),iv(c.size()); for(size_t i=0;i<c.size();i++)pm[i]=i; auto key=[&](int i){return (c[i].y/6)*64+c[i].x/8;};
  stable_sort(pm.begin(),pm.end(),[&](int p,int q){return key(p)<key(q);}); for(size_t i=0;i<c.size();i++)iv[pm[i]]=i;      // all in the order of the places, for the caches
  {vector<Cell> t; for(int i:pm)t.push_back(c[i]); c=t;} for(auto&q:net){for(int&i:q)i=iv[i];sort(q.begin(),q.end());} for(auto&a:A){a.d=iv[a.d];a.i=iv[a.i];} {auto l=lau;auto k=k2;for(size_t i=0;i<c.size();i++){lau[iv[i]]=l[i];k2[iv[i]]=k[i];}} for(auto&g:G)for(int&i:g.m)i=iv[i]; for(auto&q:chain)for(int&i:q)i=iv[i];
  {vector<int> o(net.size()); for(size_t i=0;i<o.size();i++)o[i]=i; sort(o.begin(),o.end(),[&](int p,int q){return net[p][net[p].size()/2]<net[q][net[q].size()/2];}); vector<vector<int>> t; vector<float> z; for(int i:o){t.push_back(vector<int>(net[i]));z.push_back(nwt[i]);} net=t;nwt=z;}
  cn.resize(c.size()); for(size_t n=0;n<net.size();n++){int k=net[n].size(); qf.push_back(nwt[n]>0?nwt[n]:k<=3?1:1+0.08*pow(k-3,0.8)); for(int i:net[n])cn[i].push_back(n);}
  for(auto&r:own)for(int&i:r)i=-1;
  vector<int> mv,hard; vector<char> ing(c.size(),0);
  for(auto&g:G)for(int i:g.m)ing[i]=1;
  for(size_t i=0;i<c.size();i++)if(!ing[i]&&(c[i].k<=3||c[i].k==7||c[i].k==10)){Grp g;g.m={(int)i};g.dx={0};g.w=0;G.push_back(g);}
  sort(G.begin(),G.end(),[](const Grp&p,const Grp&q){return p.m[0]<q.m[0];});
  for(auto&g:G){for(int i:g.m)g.nt.insert(g.nt.end(),cn[i].begin(),cn[i].end());sort(g.nt.begin(),g.nt.end());g.nt.erase(unique(g.nt.begin(),g.nt.end()),g.nt.end());}
  for(size_t i=0;i<c.size();i++) if(c[i].k==9) own[c[i].y][(c[i].x-2)/3]=i;
  inch.assign(c.size(),0);
  for(auto&q:chain){ int L=q.size(),bd=1e9,by=0,bk=0,sy=0,sx=0; for(int i:q){sy+=c[i].y;sx+=c[i].x;inch[i]=1;} sy/=L;sx=sx/L-3*(L-1)/2;
    for(int y=0;y<H;y++)for(int k=0;k+L<=60;k++){bool ok=true;for(int j=0;j<L;j++)ok=ok&&ds(y,k+j)&&own[y][k+j]<0;int d=abs(y-sy)+abs(3*k+2-sx);if(ok&&d<bd){bd=d;by=y;bk=k;}}
    if(bd==1e9){puts("no place for a chain");return 1;} for(int j=0;j<L;j++){own[by][bk+j]=q[j];c[q[j]].y=by;c[q[j]].x=3*(bk+j)+2;} }
  for(int pass=6;pass>=4;pass--) for(size_t i=0;i<c.size();i++) if(c[i].k==pass&&!inch[i]){ // the nearest free site
    int bd=1e9,by=0,bk=0,m=pass==6?2:1; for(int y=0;y<H;y++)for(int k=0;k<60;k++){bool ok=true;for(int j=0;j<m;j++)ok=ok&&k+j<60&&(pass==4?bs(y,k):ds(y,k+j))&&own[y][k+j]<0; int d=abs(y-c[i].y)+abs(3*k+2-c[i].x); if(ok&&d<bd){bd=d;by=y;bk=k;}}
    if(bd==1e9){puts("no site");return 1;} for(int j=0;j<m;j++)own[by][bk+j]=i; c[i].y=by;c[i].x=3*bk+2; hard.push_back(i);}
  for(auto&g:G){int w=0;for(int i:g.m){w+=wt(c[i].k);g.big|=c[i].k==2||c[i].k==3||c[i].k==7;}g.big|=g.w>0||w>16;}      // (what does not go into slots 4-7)
  auto okg=[&](Grp&g,int y,int x){return clb(y,x)&&clb(y,x+g.w)&&(x>=SHR||!g.big);};
  auto base=[&](){for(int y=0;y<H;y++)for(int x=0;x<Wd;x++)lo[y][x]=fo[y][x]=x>=LEFT&&x<SHR?12:0;}; base();
  for(auto&g:G){ long sy=0,sx=0; for(int i:g.m){sy+=c[i].y;sx+=c[i].x;} int y=sy/(long)g.m.size(),x=sx/(long)g.m.size()-g.w/2; y=max(3,min(108,y));x=max(g.big?max(LEFT,SHR):LEFT,min(180-g.w,x)); if(y%9==1)y++;
    for(size_t j=0;j<g.m.size();j++){auto&q=c[g.m[j]];q.y=y;q.x=x+g.dx[j];lo[q.y][q.x]+=wt(q.k);fo[q.y][q.x]+=wf(q.k);} }
  double tot=0; for(size_t n=0;n<net.size();n++){nc.push_back(wl(n));tot+=nc[n];} double mx; double h=hot(mx); printf("cells %zu nets %zu start wire %.0f peak %.0f\n",c.size(),net.size(),tot,mx);
  auto t0=chrono::steady_clock::now(); double tp=atof(getenv("T0")?getenv("T0"):"6"),T1=0.15,Ts=tp; long long it=0,acc=0; double R=50,R0=min(48.0,6*Ts); int rep=0; 
  int NT=getenv("NT")?atoi(getenv("NT")):4; atomic<long long> ita{0},acca{0}; int round=0; double CW0=atof(getenv("CW0")?getenv("CW0"):"0.1"),CW1=atof(getenv("CW1")?getenv("CW1"):"2"); CW=CW0; if(getenv("TOP"))TOP=atof(getenv("TOP")); double el0=0; vector<vector<int>> in,inh;
  auto cost=[&](vector<int>&ns,vector<float>&nw){sort(ns.begin(),ns.end());ns.erase(unique(ns.begin(),ns.end()),ns.end());nw.clear();double d=0;for(int n:ns){float z=wl(n);nw.push_back(z);d+=z-nc[n];}return d;};
  vector<int> gof(c.size(),-1); for(size_t i=0;i<G.size();i++){bg.push_back(G[i].nt.size());for(int j:G[i].m)gof[j]=i;} for(auto&q:cn)bc.push_back(q.size()); NB=net.size(); int tn=0,TN=getenv("TN")?atoi(getenv("TN")):150; double w0,w1,sum; int late;
  auto retime=[&](bool first){ timing(first,w0,w1,late,sum); for(size_t n=NB;n<net.size();n++)for(int i:net[n]){cn[i].resize(bc[i]);if(gof[i]>=0)G[gof[i]].nt.resize(bg[gof[i]]);} net.resize(NB);nwt.resize(NB);qf.resize(NB);nc.resize(NB);
    for(auto&a:A)if(a.fix<0&&a.lam>.1&&a.d!=a.i&&(gof[a.d]<0||gof[a.d]!=gof[a.i])){int n=net.size();net.push_back({a.d,a.i});nwt.push_back(a.lam);qf.push_back(a.lam);nc.push_back(wl(n));for(int i:net[n]){cn[i].push_back(n);if(gof[i]>=0)G[gof[i]].nt.push_back(n);}} };
  if(!A.empty()){tprep();retime(true);}
  while(1){ double el=0; round++;
    // hard blocks and rows of multipliers over the whole chip: a row to other sites, the multipliers there to the sites it leaves
    { vector<int> ns; vector<float> nw; int nh=hard.size();
      for(int b=0;b<4000;b++){ bool ch=!chain.empty()&&rnd()%16==0; if(ch){ auto&q=chain[rnd()%chain.size()]; int L=q.size(),y=c[q[0]].y,k0=(c[q[0]].x-2)/3,ry,nk;
          if(rnd()%2){ry=y;nk=k0+int(rnd()%21)-10;}else{ry=19+18*(rnd()%5);nk=rnd()%60;} if(ry==y&&nk==k0||nk<0||nk+L>60)continue; bool ok=true; vector<int> ev,va;
          for(int j=0;j<L&&ok;j++){ok=ds(ry,nk+j);int e=ok?own[ry][nk+j]:-1;if(e>=0&&find(q.begin(),q.end(),e)==q.end()){if(c[e].k!=5||inch[e])ok=false;else ev.push_back(e);}} if(!ok)continue;
          for(int j=0;j<L;j++)if(!(ry==y&&k0+j>=nk&&k0+j<nk+L))va.push_back(k0+j); vector<Cell> oq,oe; for(int i:q)oq.push_back(c[i]); for(int e:ev)oe.push_back(c[e]); ns.clear();
          for(int j=0;j<L;j++){c[q[j]].y=ry;c[q[j]].x=3*(nk+j)+2;ns.insert(ns.end(),cn[q[j]].begin(),cn[q[j]].end());} for(size_t j=0;j<ev.size();j++){c[ev[j]].y=y;c[ev[j]].x=3*va[j]+2;ns.insert(ns.end(),cn[ev[j]].begin(),cn[ev[j]].end());}
          double d=cost(ns,nw); if(d<=0||u()<exp(-d/(tp*8))){for(size_t j=0;j<ns.size();j++)nc[ns[j]]=nw[j];for(int j=0;j<L;j++)own[y][k0+j]=-1;for(int j=0;j<L;j++)own[ry][nk+j]=q[j];for(size_t j=0;j<ev.size();j++)own[y][va[j]]=ev[j];}
          else{for(int j=0;j<L;j++)c[q[j]]=oq[j];for(size_t j=0;j<ev.size();j++)c[ev[j]]=oe[j];} continue; }
        if(!nh)continue; int i=hard[rnd()%nh]; Cell o=c[i]; if(cn[i].empty())continue; auto&q=net[cn[i][rnd()%cn[i].size()]]; auto&p=c[q[rnd()%q.size()]]; int st=o.k==4?9:18,m=o.k==6?2:1,ok0=(o.x-2)/3;
        int ry=o.k==4?10+18*((p.y-1)/18):19+18*max(0,min(4,(p.y-10)/18)),nk=(p.x-2)/3+int(rnd()%7)-3; if(ry>=H||nk<0||nk+m>60)continue; bool ok=true; for(int j=0;j<m;j++)ok=ok&&(o.k==4?bs(ry,nk+j):ds(ry,nk+j)); if(!ok)continue;
        int e=own[ry][nk]; if(m==2&&own[ry][nk+1]!=e||e==i||e>=0&&(c[e].k!=o.k||inch[e]))continue;
        c[i].y=ry;c[i].x=3*nk+2;if(e>=0){c[e].y=o.y;c[e].x=o.x;} ns=cn[i];if(e>=0)ns.insert(ns.end(),cn[e].begin(),cn[e].end()); double d=cost(ns,nw);
        if(d<=0||u()<exp(-d/(tp*4))){for(size_t j=0;j<ns.size();j++)nc[ns[j]]=nw[j];for(int j=0;j<m;j++)own[o.y][ok0+j]=e;for(int j=0;j<m;j++)own[ry][nk+j]=i;}
        else{c[i]=o;if(e>=0){c[e].y=ry;c[e].x=3*nk+2;}} } }
    // this round's windows, somewhere
    int wy=19, wx=31, oy=rnd()%wy,ox=rnd()%wx, ny_=(H+oy)/wy+1,nx_=(Wd+ox)/wx+1; in.assign(ny_*nx_,{}); inh.assign(ny_*nx_,{});
    auto wid=[&](int y,int x){return (y+oy)/wy*nx_+(x+ox)/wx;};
    for(size_t i=0;i<G.size();i++){auto&q=c[G[i].m[0]];int x0=q.x-G[i].dx[0],w=wid(q.y,x0);if(w==wid(q.y,x0+G[i].w))in[w].push_back(i);}
    for(int i:hard){int w=wid(c[i].y,c[i].x);if(c[i].k!=6||w==wid(c[i].y,c[i].x+3))inh[w].push_back(i);}
    vector<int> od; for(int i=0;i<ny_*nx_;i++)if(in[i].size()>20)od.push_back(i); sort(od.begin(),od.end(),[&](int p,int q){return in[p].size()>in[q].size();}); atomic<int> nextw{0};
    auto work=[&](int id){ s=0x9E3779B97F4A7C15ULL*(round*64ULL+id+1);for(int j=0;j<8;j++)rnd(); vector<int> ns; vector<float> nw; long long it=0,acc=0; double tot=0;
    for(int wi;(wi=nextw++)<(int)od.size();){ int W=od[wi]; auto&L=in[W]; auto&LH=inh[W];
    for(int b=0,be=L.size()*8;b<be;b++){ it++;
      bool hd=!LH.empty()&&(rnd()%200)==0; Grp*g=hd?0:&G[L[rnd()%L.size()]]; int i=hd?LH[rnd()%LH.size()]:g->m[0]; Cell o=c[i]; int ny,nx;
      if(rnd()%3==0&&!(hd?cn[i]:g->nt).empty()){ auto&N=hd?cn[i]:g->nt; // to a neighbour's place
        auto&q=net[N[rnd()%N.size()]]; auto&p=c[q[rnd()%q.size()]]; ny=p.y+int(rnd()%5)-2; nx=p.x+int(rnd()%5)-2; }
      else { int r=max(2,(int)R); ny=o.y+int(rnd()%(2*r+1))-r; nx=o.x+int(rnd()%(2*r+1))-r; }
      if(!hd){ if(!okg(*g,ny,nx)||wid(ny,nx)!=W||wid(ny,nx+g->w)!=W||(ny==o.y&&nx==o.x))continue; double d=0; int M=g->m.size();
        auto put=[&](int y,int x,int s){for(int j=0;j<M;j++){auto&q=c[g->m[j]];int w=wt(q.k)*s,z=wf(q.k)*s;int X=x+g->dx[j]; if(w){double L=lo[y][X]/4.0;lo[y][X]+=w;d+=over(L+w/4.0,LC)-over(L,LC);} if(z){double F=fo[y][X]/4.0;fo[y][X]+=z;d+=over(F+z/4.0,FC)-over(F,FC);} d+=s*price[y][X];}};
        auto pos=[&](int y,int x){for(int j=0;j<M;j++){auto&q=c[g->m[j]];q.y=y;q.x=x+g->dx[j];}};
        put(o.y,o.x,-1);put(ny,nx,1);pos(ny,nx); nw.clear(); double dw=0; for(int n:g->nt){float z=wl(n);nw.push_back(z);dw+=z-nc[n];} d+=dw;
        if(d<=0||u()<exp(-d/tp)){acc++;tot+=dw;for(size_t j=0;j<nw.size();j++)nc[g->nt[j]]=nw[j];} else {pos(o.y,o.x);put(ny,nx,-1);put(o.y,o.x,1);}
      } else { // a hard block: to a free site or a swap of the same size
        int m=o.k==6?2:1,ok0=(o.x-2)/3,st=o.k==4?9:18; int ry=o.y+(int(rnd()%3)-1)*18; if(o.k==4&&ry%18!=10&&ry%18!=0)continue; int nk=(nx-2)/3; if(ry<0||ry>=H||nk<0||nk+m>60)continue; bool ok=true; for(int j=0;j<m;j++)ok=ok&&wid(ry,3*(nk+j)+2)==W&&(o.k==4?bs(ry,nk+j):ds(ry,nk+j)); if(!ok||(ry==o.y&&nk==ok0))continue;
        int e=own[ry][nk]; if(m==2){int e2=own[ry][nk+1]; if(e2!=e)continue; if(e==i)continue;} if(e>=0&&(c[e].k!=o.k||inch[e]))continue; if(e==i)continue;
        c[i].y=ry;c[i].x=3*nk+2; if(e>=0){c[e].y=o.y;c[e].x=o.x;}
        ns=cn[i]; if(e>=0)ns.insert(ns.end(),cn[e].begin(),cn[e].end()); sort(ns.begin(),ns.end()); ns.erase(unique(ns.begin(),ns.end()),ns.end()); nw.clear(); double dw=0; for(int n:ns){float z=wl(n);nw.push_back(z);dw+=z-nc[n];}
        if(dw<=0||u()<exp(-dw/(tp*4))){tot+=dw;for(size_t j=0;j<ns.size();j++)nc[ns[j]]=nw[j]; for(int j=0;j<m;j++)own[o.y][ok0+j]=e; for(int j=0;j<m;j++)own[ry][nk+j]=i;}
        else {c[i]=o; if(e>=0){c[e].y=ry;c[e].x=3*nk+2;}}
      } } }
      ita+=it; acca+=acc; };
    vector<thread> th; for(int j=1;j<NT;j++)th.emplace_back(work,j); work(0); for(auto&t:th)t.join(); it=ita; acc=acca;
    tot=0; for(size_t n=0;n<net.size();n++)tot+=nc[n]=wl(n);
    el=chrono::duration<double>(chrono::steady_clock::now()-t0).count()/T; el0=el; if(el>=1)break;
    tp=Ts*pow(T1/Ts,min(1.0,el/0.95)); R=2+R0*pow(1-el,1.5); CW=CW0*pow(CW1/CW0,min(1.0,el/0.8));
    if(!A.empty()&&int(el*TN)>tn){tn=el*TN;retime(false);}
    if(int(el*40)>rep){rep=el*40; h=hot(mx); if(rep%4==0){printf("%3.0f%% T %.2f wire %.0f peak %.0f over %.1f moves %lldM acc %.2f\n",el*100,tp,tot,mx,h,it/1000000,acc/(double)it);if(!A.empty())printf("     slack clk_gpu %.2f clk_rf %.2f, late %d, in all %.0f, pulling %zu\n",w0,w1,late,sum,net.size()-NB);fflush(stdout);}}
  }
  // REP=SECONDS (with TG): then the paths still late are mended: a cell on one goes to where it and its neighbours on the path are in time, by exact slacks (nothing beside it moves in the
  // same round); a few LUTs of thousands are always left far from their paths by the annealing, each worth some ns
  if(!A.empty()&&getenv("REP")){ auto r0=chrono::steady_clock::now(); double lim=atof(getenv("REP")),WQ=getenv("REPW")?atof(getenv("REPW")):40,GM=getenv("REPM")?atof(getenv("REPM")):.6; const float I=1e9; int n=c.size();
    vector<vector<int>> fi(n); for(size_t j=0;j<A.size();j++)fi[A[j].i].push_back(j); vector<int> lk(n,-1); vector<float> gs(G.size()); vector<Cell> best; double bs_=-I; int since=0;
    auto lim_=[&](const Arc&q){return array<float,2>{(SW?k2[q.i]:0)?10.f:20.f,(SW||k2[q.i])?10.f:20.f};};
    auto rqa=[&](const Arc&q,int k,float w){float r=q.end?lim_(q)[k]-w:lau[q.i]>=0?I:rq[q.i][k]-w;return r;};
    vector<Grp> HG; for(int i:hard){Grp g;g.m={i};g.dx={0};g.w=0;gof[i]=G.size()+HG.size();HG.push_back(g);} vector<float> hs_;
    // what is late through group g as it stands: arcs from and to outside
    // (inside a group the times go from cell to cell, in the order of topo: with the old times of its inner cells a tree of multiplexers seemed to gain
    // by every step to its load, and went there with eight long wires for one)
    vector<int> rk(n,0); for(size_t k=0;k<topo.size();k++)rk[topo[k]]=k; vector<array<float,2>> la(n),lr(n);
    auto srt=[&](Grp&g){g.o=g.m;sort(g.o.begin(),g.o.end(),[&](int p,int q){return rk[p]<rk[q];});}; for(auto&g:G)srt(g); for(auto&g:HG)srt(g);
    auto pen=[&](Grp&g,float&ws){ double P=0; ws=I; auto add=[&](float s){ws=min(ws,s);if(s<GM){float z=(GM-s)/GM;z*=z;P+=z*z;}};
      for(int i:g.o){ if(lau[i]>=0){la[i]=at[i];continue;} la[i]={-I,-I}; for(int j:fi[i])if(!A[j].end){int d=A[j].d;float w=dly(A[j])+A[j].t;auto&q=gof[d]==gof[i]?la[d]:at[d];for(int k=0;k<2;k++)if(q[k]>-I/2)la[i][k]=max(la[i][k],q[k]+w);} }
      for(int z=(int)g.o.size()-1;z>=0;z--){ int i=g.o[z]; lr[i]={I,I}; for(int j=fst[i];j<fst[i+1];j++){auto&q=A[j];float w=dly(q)+q.t;for(int k=0;k<2;k++){float r=q.end?lim_(q)[k]-w:lau[q.i]>=0?I:(gof[q.i]==gof[i]?lr:rq)[q.i][k]-w;lr[i][k]=min(lr[i][k],r);
          if((gof[q.i]!=gof[i]||q.end)&&la[i][k]>-I/2)add(r-la[i][k]);}} }
      for(int i:g.o)for(int j:fi[i]){auto&q=A[j];if(gof[q.d]==gof[i])continue;float w=dly(q)+q.t;for(int k=0;k<2;k++)if(at[q.d][k]>-I/2){if(q.end)add(lim_(q)[k]-w-at[q.d][k]);else if(lau[i]<0)add(lr[i][k]-w-at[q.d][k]);}}
      return P; };
    for(int rd=0;;rd++){ timing(false,w0,w1,late,sum); double q=min(w0,w1)*200+sum; if(q>bs_+.5){bs_=q;best=c;since=0;}else since++;
      double t=chrono::duration<double>(chrono::steady_clock::now()-r0).count(); if(rd%20==0||since>60||t>lim)printf("mend %d: slack clk_gpu %.2f clk_rf %.2f, late %d, in all %.0f ns, %.0f s\n",rd,w0,w1,late,sum,t); if(t>lim||since>60||(late==0&&min(w0,w1)>GM))break;
      gs.assign(G.size()+HG.size(),I); for(auto&a_:A){float w=dly(a_)+a_.t,sl=I;for(int k=0;k<2;k++)if(at[a_.d][k]>-I/2)sl=min(sl,rqa(a_,k,w)-at[a_.d][k]);if(sl<GM){if(gof[a_.d]>=0)gs[gof[a_.d]]=min(gs[gof[a_.d]],sl);if(gof[a_.i]>=0)gs[gof[a_.i]]=min(gs[gof[a_.i]],sl);}}
      hs_.assign(gs.begin()+G.size(),gs.end());
      vector<pair<float,int>> o; for(size_t g=0;g<G.size();g++)if(gs[g]<GM)o.push_back({gs[g]+(float)u()*1.5f,(int)g}); sort(o.begin(),o.end()); if(o.size()>6000)o.resize(6000); int moved=0;
      for(auto&e:o){ Grp&g=G[e.second]; bool ok=true; for(int i:g.m)ok=ok&&lk[i]!=rd; if(!ok)continue; int M=g.m.size(); int y0=c[g.m[0]].y,x0=c[g.m[0]].x-g.dx[0]; float w_; double P0=pen(g,w_); if(P0<=0)continue;
        vector<array<int,2>> nb; for(int i:g.m){ for(int j:fi[i])if(A[j].fix<0&&gof[A[j].d]!=gof[i]){float w=dly(A[j])+A[j].t;for(int k=0;k<2;k++)if(at[A[j].d][k]>-I/2&&(A[j].end?lim_(A[j])[k]:rq[i][k])-w-at[A[j].d][k]<GM){nb.push_back({c[A[j].d].y,c[A[j].d].x});break;}}
          for(int j=fst[i];j<fst[i+1];j++)if(A[j].fix<0&&gof[A[j].i]!=gof[i]){float w=dly(A[j])+A[j].t;for(int k=0;k<2;k++)if(at[i][k]>-I/2&&rqa(A[j],k,w)-at[i][k]<GM){nb.push_back({c[A[j].i].y,c[A[j].i].x});break;}} }
        if(nb.empty())continue; auto pos=[&](int y,int x){for(int j=0;j<M;j++){auto&q_=c[g.m[j]];q_.y=y;q_.x=x+g.dx[j];}};
        vector<array<double,3>> cd; for(int z=0;z<70;z++){ auto&p=nb[rnd()%nb.size()],&q_=nb[rnd()%nb.size()]; double f_=z%3==0?0:u(); int J=z<35?2:5,ny=int(p[0]+(q_[0]-p[0])*f_)+int(rnd()%(2*J+1))-J,nx=int(p[1]+(q_[1]-p[1])*f_)-g.w/2+int(rnd()%(2*J+1))-J;
          if(z>=60){ny=y0+int(rnd()%9)-4;nx=x0+int(rnd()%9)-4;} if(!okg(g,ny,nx)||(ny==y0&&nx==x0))continue; pos(ny,nx); double P=pen(g,w_); pos(y0,x0); if(P<P0-.0005)cd.push_back({P,(double)ny,(double)nx}); }
        sort(cd.begin(),cd.end()); if(cd.size()>8)cd.resize(8); double be=-.01; int by=-1,bx=-1;
        auto crowd=[&](int y,int x,int sg){double d=0;for(int j=0;j<M;j++){auto&q_=c[g.m[j]];int w=wt(q_.k)*sg,z=wf(q_.k)*sg,X=x+g.dx[j];if(w){double L=lo[y][X]/4.0;lo[y][X]+=w;d+=over(L+w/4.0,LC)-over(L,LC);}if(z){double F=fo[y][X]/4.0;fo[y][X]+=z;d+=over(F+z/4.0,FC)-over(F,FC);}}return d;};
        double off=crowd(y0,x0,-1); for(auto&k_:cd){ int ny=k_[1],nx=k_[2]; double d=off+crowd(ny,nx,1); crowd(ny,nx,-1); pos(ny,nx); for(int n_:g.nt)if(n_<(int)NB)d+=wl(n_)-nc[n_]; pos(y0,x0); double E=WQ*(k_[0]-P0)+d; if(E<be){be=E;by=ny;bx=nx;} }
        if(by<0){crowd(y0,x0,1);continue;} crowd(by,bx,1); pos(by,bx); moved++; for(int n_:g.nt)if(n_<(int)NB)nc[n_]=wl(n_);
        for(int i:g.m){lk[i]=rd;for(int j:fi[i])lk[A[j].d]=rd;for(int j=fst[i];j<fst[i+1];j++)lk[A[j].i]=rd;} }
      // block RAMs and multipliers: to a site of their kind, changing places with what is there
      for(auto&g:HG){ int i=g.m[0]; if(lk[i]==rd||hs_[gof[i]-G.size()]>=GM)continue; Cell o_=c[i]; int m=o_.k==6?2:1,k0=(o_.x-2)/3; float w_; double P0=pen(g,w_),be=-.01; int by=-1,bk=-1; if(P0<=0)continue;
        for(int y=0;y<H;y++)for(int k=0;k+m<=60;k++){ bool ok=true; for(int j=0;j<m;j++)ok=ok&&(o_.k==4?bs(y,k+j):ds(y,k+j)); if(!ok||(y==o_.y&&k==k0))continue; int e=own[y][k]; if(m==2&&own[y][k+1]!=e||e==i)continue; if(e>=0&&(c[e].k!=o_.k||inch[e]||lk[e]==rd))continue;
          double Q0=0,Q1=0,d=0; if(e>=0)Q0=pen(HG[gof[e]-G.size()],w_); c[i].y=y;c[i].x=3*k+2; double P=pen(g,w_); if(P<P0-.0005){ if(e>=0){c[e].y=o_.y;c[e].x=o_.x;Q1=pen(HG[gof[e]-G.size()],w_);} double E=WQ*(P-P0+Q1-Q0);
            if(E<be){for(int n_:cn[i])if(n_<(int)NB)d+=wl(n_)-nc[n_]; if(e>=0)for(int n_:cn[e])if(n_<(int)NB)d+=wl(n_)-nc[n_]; if(E+d<be){be=E+d;by=y;bk=k;}} if(e>=0){c[e].y=y;c[e].x=3*k+2;} } c[i]=o_; }
        if(by<0)continue; int e=own[by][bk]; c[i].y=by;c[i].x=3*bk+2; if(e>=0){c[e].y=o_.y;c[e].x=o_.x;} for(int j=0;j<m;j++)own[o_.y][k0+j]=e; for(int j=0;j<m;j++)own[by][bk+j]=i; moved++;
        for(int q_:{i,e})if(q_>=0){lk[q_]=rd;for(int n_:cn[q_])if(n_<(int)NB)nc[n_]=wl(n_);for(int j:fi[q_])lk[A[j].d]=rd;for(int j=fst[q_];j<fst[q_+1];j++)lk[A[j].i]=rd;} }
      if(!moved&&since>5)break; }
    c=best; base(); for(auto&g:G)for(int i:g.m){lo[c[i].y][c[i].x]+=wt(c[i].k);fo[c[i].y][c[i].x]+=wf(c[i].k);} tot=0; for(size_t n_=0;n_<NB;n_++)tot+=nc[n_]=wl(n_);
    timing(false,w0,w1,late,sum); printf("mended: slack clk_gpu %.2f clk_rf %.2f, late %d, in all %.0f ns\n",w0,w1,late,sum); 
    // REC=SECONDS: then the wiring is taken back: any group goes to where its wires are shorter, as long as no path through it falls under RECM ns (or gets worse, if it is there already)
    if(getenv("REC")){ GM=getenv("RECM")?atof(getenv("RECM")):.8; if(getenv("RECC"))RECC=atof(getenv("RECC")); if(getenv("RECH"))RECH=atof(getenv("RECH")); if(getenv("RECV"))RECV=atof(getenv("RECV")); double oh=0,ov=0,mh=0,mv_=0; double lim2=atof(getenv("REC")),flo=min(min(w0,w1),.25),b0=tot; auto r1=chrono::steady_clock::now(); vector<int> od(G.size()); for(size_t i=0;i<od.size();i++)od[i]=i; size_t nx_t=od.size(); long mv=0; int back=0,rd=1<<20; vector<Cell> keep=c; fill(lk.begin(),lk.end(),-1);
      auto fill_=[&](){base();for(auto&g:G)for(int i:g.m){lo[c[i].y][c[i].x]+=wt(c[i].k);fo[c[i].y][c[i].x]+=wf(c[i].k);}tot=0;for(size_t n_=0;n_<NB;n_++)tot+=nc[n_]=wlc(n_);};
      for(;;rd++){ timing(false,w0,w1,late,sum); double t=chrono::duration<double>(chrono::steady_clock::now()-r1).count(); bool bad=min(w0,w1)<flo; if(bad){c=keep;fill_();back++;timing(false,w0,w1,late,sum);} else keep=c; if(RECC>0&&!bad&&(rd&3)==0){crowded(oh,ov,mh,mv_);tot=0;for(size_t n_=0;n_<NB;n_++)tot+=nc[n_]=wlc(n_);}
        if((rd&255)==0||t>lim2)printf("back %d: slack clk_gpu %.2f clk_rf %.2f, late %d, wire %.0f of %.0f, moves %ld, rounds undone %d, %.0f s; crowding across %.0f (most %.0f) down %.0f (most %.0f)\n",rd-(1<<20),w0,w1,late,tot,b0,mv,back,t,oh,mh,ov,mv_); if(t>lim2)break;
        for(int b=0;b<1500;b++){ if(nx_t>=od.size()){for(size_t i=od.size()-1;i>0;i--)swap(od[i],od[rnd()%(i+1)]);nx_t=0;} Grp&g=G[od[nx_t++]]; bool ok=!g.nt.empty(); for(int i:g.m)ok=ok&&lk[i]!=rd; if(!ok)continue; int M=g.m.size(),y0=c[g.m[0]].y,x0=c[g.m[0]].x-g.dx[0];
          vector<int> ys,xs; for(int n_:g.nt){ if(n_>=(int)NB)continue; int a0=999,a1=-1,b0_=999,b1=-1; for(int i:net[n_])if(gof[i]!=gof[g.m[0]]){a0=min<int>(a0,c[i].y);a1=max<int>(a1,c[i].y);b0_=min<int>(b0_,c[i].x);b1=max<int>(b1,c[i].x);} if(a1>=0){ys.push_back(a0);ys.push_back(a1);xs.push_back(b0_);xs.push_back(b1);} }
          if(ys.empty())continue; nth_element(ys.begin(),ys.begin()+ys.size()/2,ys.end()); nth_element(xs.begin(),xs.begin()+xs.size()/2,xs.end()); int my=ys[ys.size()/2],mx_=xs[xs.size()/2]-g.w/2; if(RECC<=0&&abs(my-y0)+abs(mx_-x0)<2)continue;
          auto pos=[&](int y,int x){for(int j=0;j<M;j++){auto&q_=c[g.m[j]];q_.y=y;q_.x=x+g.dx[j];}};
          auto crowd=[&](int y,int x,int sg){double d=0;for(int j=0;j<M;j++){auto&q_=c[g.m[j]];int w=wt(q_.k)*sg,z=wf(q_.k)*sg,X=x+g.dx[j];if(w){double L=lo[y][X]/4.0;lo[y][X]+=w;d+=over(L+w/4.0,LC)-over(L,LC);}if(z){double F=fo[y][X]/4.0;fo[y][X]+=z;d+=over(F+z/4.0,FC)-over(F,FC);}}return d;};
          float w_; double off=crowd(y0,x0,-1); vector<array<double,3>> cd; for(int z=0;z<(RECC>0?22:14);z++){ double f_=z<6?1:z<9?.75:z<12?.5:z<14?.25:0; int J=z<6?2:z<14?3:z<18?5:14,ny=y0+int((my-y0)*f_)+int(rnd()%(2*J+1))-J,nx=x0+int((mx_-x0)*f_)+int(rnd()%(2*J+1))-J; if((ny==y0&&nx==x0)||!okg(g,ny,nx))continue;
            double d=off+crowd(ny,nx,1); crowd(ny,nx,-1); pos(ny,nx); for(int n_:g.nt)if(n_<(int)NB)d+=wlc(n_)-nc[n_]; if(d<-.5)cd.push_back({d,(double)ny,(double)nx}); }
          pos(y0,x0); bool done=false; if(!cd.empty()){ sort(cd.begin(),cd.end()); double P0=pen(g,w_); for(auto&k_:cd){pos(k_[1],k_[2]);if(pen(g,w_)<=P0+1e-5){done=true;crowd(k_[1],k_[2],1);break;}} }
          if(!done){pos(y0,x0);crowd(y0,x0,1);continue;} mv++; for(int n_:g.nt)if(n_<(int)NB){float z=wlc(n_);tot+=z-nc[n_];nc[n_]=z;}
          for(int i:g.m){lk[i]=rd;for(int j:fi[i])lk[A[j].d]=rd;for(int j=fst[i];j<fst[i+1];j++)lk[A[j].i]=rd;} } }
      RECC=0; fill_(); timing(false,w0,w1,late,sum); printf("wiring back: slack clk_gpu %.2f clk_rf %.2f, late %d, wire %.0f, was %.0f\n",w0,w1,late,tot,b0); } }
  h=hot(mx); double ml=0; int nl=0; for(auto&r:lo)for(auto&z:r){double q=z/4.0;ml=max<double>(ml,q);nl+=q>8;} int hs[12]={}; for(auto&r:lo)for(auto&z:r)if(z)hs[min(11,(z+3)/4)]++; printf("tiles by slots used:");for(int i=1;i<12;i++)printf(" %d:%d",i,hs[i]);puts("");
  printf("end wire %.0f peak %.0f, tiles above 8 LUTs: %d\n",tot,mx,nl);
  for(int y=0;y<H;y+=6){for(int x=0;x<Wd;x+=8){double q=0;int n=0;for(int i=y;i<min(H,y+6);i++)for(int j=x;j<min(Wd,x+8);j++){q+=dem[i][j];n++;}printf("%4.0f",q/n);}puts("");}
  for(auto&p:pairs){c[iv[p[1]]].y=c[iv[p[0]]].y;c[iv[p[1]]].x=c[iv[p[0]]].x;}
  f=fopen(v[2],"w"); for(size_t i=0;i<iv.size();i++)fprintf(f,"%d %d %d\n",k0[i],c[iv[i]].y,c[iv[i]].x); fclose(f);
}
