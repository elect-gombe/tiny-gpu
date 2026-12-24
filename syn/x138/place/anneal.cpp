// anneal IN OUT SECONDS [LC=4] [FC=4]: global placement of a GW5AST-138 netlist by simulated annealing.
// The chip is cut into windows; NT threads (environment, 4 if not given) each take a window and anneal what lies wholly inside, what is
// outside stands still as terminals. Every round the windows lie elsewhere, so nothing stays at a border. (Large windows at first were worse.)
// Between rounds wire lengths and prices of the whole chip are made exact again.
// VW: weight of a tile down against one across (the chip has fewer wires down). START: other places to start from. PUSH: a map of groute's,
// where its nets crowd: cells are pushed out of there.
// Results differ a little from run to run.
// Cost: half-perimeter wire length (with a fan-out factor) + crowded tiles + a price on places where the wiring demand is above TGT.
// IN: "c kind y x" a cell, "n k i.." a net, "g k i dx .." cells that move as one, dx columns right of the first. Kinds: 0 LUT 1 FF in its LUT's slot 10 FF in one of its own 2 ALU 3 RAM16 4 BSRAM 5 DSP 6 DSP, two sites 7 MUX2 8 fixed 9 fixed DSP
#include <cstdio>
#include <cstdlib>
#include <cmath>
#include <vector>
#include <chrono>
#include <algorithm>
#include <thread>
#include <atomic>
using namespace std;
const int H=111,Wd=184; int BY=6,BX=8;
struct Cell{int k; short y,x;}; vector<Cell> c; vector<vector<int>> net, cn; struct Grp{vector<int> m,dx,nt; int w;}; vector<Grp> G; vector<int> stamp; vector<float> qf; vector<float> nc;
int lo[H][Wd],fo[H][Wd]; /* quarters; a window's own while a thread has it */ float price[H][Wd],push[H][Wd]; int own[H][60]; double dem[H][Wd];
thread_local unsigned long long s=88172645463325252ULL; inline unsigned rnd(){s^=s<<13;s^=s>>7;s^=s<<17;return s>>16;} inline double u(){return (rnd()&0xFFFFFF)/16777216.0;}
double VW=1.4,LC=4,FC=4,TGT=85,PW=1.0,CW=1,TOP=7;   // CW: weight of the crowding, small at first (cells may pass through each other), full at the end. TOP: slots of the 8 to use at most
bool clb(int y,int x){return y>=3&&y<=108&&y%9!=1&&x>=3&&x<=180;}
bool bs(int y,int k){ if(y==28||y==82) return k>=3&&k<=56&&!(k>=28&&k<=31); if(y==46||y==64) return k>=2&&k<=57; if(y==100) return k>=1&&k<=58; return false;}
bool ds(int y,int k){ if(y==19||y==37) return k>=3&&k<=56; if(y==55||y==73||y==91) return k>=1&&k<=58; return false;}
float wl(int n){int y0=999,y1=-1,x0=999,x1=-1; for(int i:net[n]){auto&q=c[i]; y0=min<int>(y0,q.y);y1=max<int>(y1,q.y);x0=min<int>(x0,q.x);x1=max<int>(x1,q.x);} return (VW*(y1-y0)+x1-x0)*qf[n];}
inline double over(double o,double cap){ double e=o-cap,z=o-TOP; return CW*((e>0?e*e*2:0)+(z>0?z*z*30:0)+o*o*0.03); }
int wt(int k){return k==10?4:k==3?24:k==2?5:k==7||k==1?0:4;} int wf(int k){return k==1||k==10?4:0;}
void demand(){ // wiring per tile
  static double D[H+1][Wd+1]; for(auto&r:D)for(double&v:r)v=0;
  for(size_t n=0;n<net.size();n++){int y0=999,y1=-1,x0=999,x1=-1; for(int i:net[n]){auto&q=c[i]; y0=min<int>(y0,q.y);y1=max<int>(y1,q.y);x0=min<int>(x0,q.x);x1=max<int>(x1,q.x);}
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
  FILE*f=fopen(v[1],"r"); char t; while(fscanf(f," %c",&t)==1){ if(t=='c'){int k,y,x;fscanf(f,"%d%d%d",&k,&y,&x);c.push_back({k,(short)y,(short)x});} else if(t=='g'){int k;fscanf(f,"%d",&k);Grp g;g.w=0;for(int j=0;j<k;j++){int i,d;fscanf(f,"%d%d",&i,&d);g.m.push_back(i);g.dx.push_back(d);g.w=max(g.w,d);}G.push_back(g);} else {int k;fscanf(f,"%d",&k);vector<int>q(k);for(int&i:q)fscanf(f,"%d",&i);net.push_back(q);} } fclose(f);
  if(getenv("START")){f=fopen(getenv("START"),"r");for(auto&q:c){int k,y,x;fscanf(f,"%d%d%d",&k,&y,&x);q.y=y;q.x=x;}fclose(f);}
  if(getenv("PUSH")){f=fopen(getenv("PUSH"),"r");double w=atof(getenv("PUSHW")?getenv("PUSHW"):"4");for(auto&r:push)for(float&z:r){fscanf(f,"%f",&z);z=min(z*w,30.0);}fclose(f);}
  if(getenv("VW"))VW=atof(getenv("VW")); double T=atof(v[3]); if(a>4)LC=atof(v[4]); if(a>5)FC=atof(v[5]); if(a>6)TGT=atof(v[6]);
  vector<int> pm(c.size()),iv(c.size()); for(size_t i=0;i<c.size();i++)pm[i]=i; auto key=[&](int i){return (c[i].y/6)*64+c[i].x/8;};
  stable_sort(pm.begin(),pm.end(),[&](int p,int q){return key(p)<key(q);}); for(size_t i=0;i<c.size();i++)iv[pm[i]]=i;      // all in the order of the places, for the caches
  {vector<Cell> t; for(int i:pm)t.push_back(c[i]); c=t;} for(auto&q:net){for(int&i:q)i=iv[i];sort(q.begin(),q.end());} for(auto&g:G)for(int&i:g.m)i=iv[i];
  {vector<int> o(net.size()); for(size_t i=0;i<o.size();i++)o[i]=i; sort(o.begin(),o.end(),[&](int p,int q){return net[p][net[p].size()/2]<net[q][net[q].size()/2];}); vector<vector<int>> t; for(int i:o)t.push_back(vector<int>(net[i])); net=t;}
  cn.resize(c.size()); for(size_t n=0;n<net.size();n++){int k=net[n].size(); qf.push_back(k<=3?1:1+0.08*pow(k-3,0.8)); for(int i:net[n])cn[i].push_back(n);}
  for(auto&r:own)for(int&i:r)i=-1;
  vector<int> mv,hard; vector<char> ing(c.size(),0);
  for(auto&g:G)for(int i:g.m)ing[i]=1;
  for(size_t i=0;i<c.size();i++)if(!ing[i]&&(c[i].k<=3||c[i].k==7||c[i].k==10)){Grp g;g.m={(int)i};g.dx={0};g.w=0;G.push_back(g);}
  sort(G.begin(),G.end(),[](const Grp&p,const Grp&q){return p.m[0]<q.m[0];});
  for(auto&g:G){for(int i:g.m)g.nt.insert(g.nt.end(),cn[i].begin(),cn[i].end());sort(g.nt.begin(),g.nt.end());g.nt.erase(unique(g.nt.begin(),g.nt.end()),g.nt.end());}
  for(size_t i=0;i<c.size();i++) if(c[i].k==9) own[c[i].y][(c[i].x-2)/3]=i;
  for(int pass=6;pass>=4;pass--) for(size_t i=0;i<c.size();i++) if(c[i].k==pass){ // the nearest free site
    int bd=1e9,by=0,bk=0,m=pass==6?2:1; for(int y=0;y<H;y++)for(int k=0;k<60;k++){bool ok=true;for(int j=0;j<m;j++)ok=ok&&k+j<60&&(pass==4?bs(y,k):ds(y,k+j))&&own[y][k+j]<0; int d=abs(y-c[i].y)+abs(3*k+2-c[i].x); if(ok&&d<bd){bd=d;by=y;bk=k;}}
    if(bd==1e9){puts("no site");return 1;} for(int j=0;j<m;j++)own[by][bk+j]=i; c[i].y=by;c[i].x=3*bk+2; hard.push_back(i);}
  auto okg=[&](Grp&g,int y,int x){return clb(y,x)&&clb(y,x+g.w);};
  for(auto&g:G){ long sy=0,sx=0; for(int i:g.m){sy+=c[i].y;sx+=c[i].x;} int y=sy/(long)g.m.size(),x=sx/(long)g.m.size()-g.w/2; y=max(3,min(108,y));x=max(3,min(180-g.w,x)); if(y%9==1)y++;
    for(size_t j=0;j<g.m.size();j++){auto&q=c[g.m[j]];q.y=y;q.x=x+g.dx[j];lo[q.y][q.x]+=wt(q.k);fo[q.y][q.x]+=wf(q.k);} }
  double tot=0; for(size_t n=0;n<net.size();n++){nc.push_back(wl(n));tot+=nc[n];} double mx; double h=hot(mx); printf("cells %zu nets %zu start wire %.0f peak %.0f\n",c.size(),net.size(),tot,mx);
  auto t0=chrono::steady_clock::now(); double tp=atof(getenv("T0")?getenv("T0"):"6"),T1=0.15,Ts=tp; long long it=0,acc=0; double R=50,R0=min(48.0,6*Ts); int rep=0; 
  int NT=getenv("NT")?atoi(getenv("NT")):4; atomic<long long> ita{0},acca{0}; int round=0; double CW0=atof(getenv("CW0")?getenv("CW0"):"0.1"),CW1=atof(getenv("CW1")?getenv("CW1"):"2"); CW=CW0; if(getenv("TOP"))TOP=atof(getenv("TOP")); double el0=0; vector<vector<int>> in,inh;
  while(1){ double el=0; round++;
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
        int e=own[ry][nk]; if(m==2){int e2=own[ry][nk+1]; if(e2!=e)continue; if(e==i)continue;} if(e>=0&&c[e].k!=o.k)continue; if(e==i)continue;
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
    if(int(el*40)>rep){rep=el*40; h=hot(mx); if(rep%4==0){printf("%3.0f%% T %.2f wire %.0f peak %.0f over %.1f moves %lldM acc %.2f\n",el*100,tp,tot,mx,h,it/1000000,acc/(double)it);fflush(stdout);}}
  }
  h=hot(mx); double ml=0; int nl=0; for(auto&r:lo)for(auto&z:r){double q=z/4.0;ml=max<double>(ml,q);nl+=q>8;} int hs[12]={}; for(auto&r:lo)for(auto&z:r)if(z)hs[min(11,(z+3)/4)]++; printf("tiles by slots used:");for(int i=1;i<12;i++)printf(" %d:%d",i,hs[i]);puts("");
  printf("end wire %.0f peak %.0f, tiles above 8 LUTs: %d\n",tot,mx,nl);
  for(int y=0;y<H;y+=6){for(int x=0;x<Wd;x+=8){double q=0;int n=0;for(int i=y;i<min(H,y+6);i++)for(int j=x;j<min(Wd,x+8);j++){q+=dem[i][j];n++;}printf("%4.0f",q/n);}puts("");}
  f=fopen(v[2],"w"); for(int i:iv)fprintf(f,"%d %d %d\n",c[i].k,c[i].y,c[i].x); fclose(f);
}
