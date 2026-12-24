// groute NL [PL] CH CV [ROUNDS] [MAP]: can all nets of a placement be brought through? A coarse router on the grid of tiles, with CH wires over a
// border to the next column and CV over one to the next row. Every net is a tree; where more nets cross a border than it has wires the price
// goes up, for this round and for good, and the nets there are taken out and laid again round it (negotiated congestion), until none is over.
// NL: see export.py (its places, or those of PL). MAP: what is still over or was dear, per tile, for anneal.cpp.
#include <cstdio>
#include <cstdlib>
#include <cmath>
#include <vector>
#include <queue>
#include <algorithm>
#include <chrono>
using namespace std;
const int H=111,W=184,N=H*W; int CH,CV; double pf=0.5;
int use[2*N]; float hist[2*N]; int st[2*N],sn[N],stp=0; float ds[N]; int fr[N],vs[N],vt=0;     // edge e: 2*t to the right of tile t, 2*t+1 below it
inline float cost(int e){ if(st[e]==stp)return 0.02f; int o=use[e]+1-(e&1?CV:CH); return (1+hist[e])*(o>0?1+pf*o:1); }
struct Net{vector<int> pin,e;}; vector<Net> net;
int main(int a,char**v){
  int ai=2; vector<int> at; vector<vector<int>> raw; FILE*f=fopen(v[1],"r"); char t;
  while(fscanf(f," %c",&t)==1){ int k; if(t=='c'){int y,x;fscanf(f,"%d%d%d",&k,&y,&x);at.push_back(y*W+x);} else if(t=='n'){fscanf(f,"%d",&k);vector<int>q(k);for(int&i:q)fscanf(f,"%d",&i);raw.push_back(q);} else {fscanf(f,"%d",&k);for(int i=0,d;i<2*k;i++)fscanf(f,"%d",&d);} } fclose(f);
  if(!(v[2][0]>='0'&&v[2][0]<='9')||a>2&&fopen(v[2],"r")){ f=fopen(v[2],"r"); int k,y,x; for(int&q:at){fscanf(f,"%d%d%d",&k,&y,&x);q=y*W+x;} fclose(f); ai=3; }
  CH=atoi(v[ai]);CV=atoi(v[ai+1]); int rounds=a>ai+2?atoi(v[ai+2]):30; const char*map=a>ai+3?v[ai+3]:0;
  for(auto&r:raw){Net n;for(int i:r)n.pin.push_back(at[i]);sort(n.pin.begin(),n.pin.end());n.pin.erase(unique(n.pin.begin(),n.pin.end()),n.pin.end());if(n.pin.size()>1)net.push_back(n);}
  auto span=[](const Net&n){int y0=999,y1=0,x0=999,x1=0;for(int p:n.pin){y0=min(y0,p/W);y1=max(y1,p/W);x0=min(x0,p%W);x1=max(x1,p%W);}return y1-y0+x1-x0;};
  sort(net.begin(),net.end(),[&](const Net&p,const Net&q){return span(p)<span(q);});
  auto t0=chrono::steady_clock::now(); long wl=0; int over=0,nr=0; typedef pair<float,int> P;
  for(int r=0;r<rounds;r++){ nr=0;
    for(auto&n:net){ if(r){bool b=false;for(int e:n.e)if(use[e]>(e&1?CV:CH)){b=true;break;} if(!b)continue; for(int e:n.e)use[e]--; n.e.clear();} nr++;
      stp++; int y0=999,y1=0,x0=999,x1=0; for(int p:n.pin){y0=min(y0,p/W);y1=max(y1,p/W);x0=min(x0,p%W);x1=max(x1,p%W);}
      int m=r==0?1:min(4+2*r,40); y0=max(0,y0-m);y1=min(H-1,y1+m);x0=max(0,x0-m);x1=min(W-1,x1+m);
      vector<int> tree={n.pin[0]}; vector<char> done(n.pin.size(),0); done[0]=1; sn[n.pin[0]]=stp; int left=n.pin.size()-1; vector<int> want(n.pin); static int isp[N],who[N]; for(size_t i=0;i<n.pin.size();i++){isp[n.pin[i]]=stp;who[n.pin[i]]=i;}
      while(left){ vt++; priority_queue<P,vector<P>,greater<P>> q; for(int p:tree){ds[p]=0;fr[p]=-1;vs[p]=vt;q.push({0,p});} int hit=-1;     // from the whole tree to the nearest pin that is not on it
        int ty=-1,tx=0; if(left==1)for(size_t i=0;i<done.size();i++)if(!done[i]){ty=n.pin[i]/W;tx=n.pin[i]%W;}
        while(!q.empty()){ float d=q.top().first; int p=q.top().second; q.pop(); int y=p/W,x=p%W; float g=ds[p]; if(ty>=0){ if(d>g+abs(y-ty)+abs(x-tx)+1e-3f)continue; } else if(d>g)continue;
          if(isp[p]==stp&&!done[who[p]]){hit=p;break;}
          auto go=[&](int z,int e){float c=g+cost(e); if(vs[z]!=vt||c<ds[z]-1e-6f){vs[z]=vt;ds[z]=c;fr[z]=e*2+(z>p);q.push({ty>=0?c+abs(z/W-ty)+abs(z%W-tx):c,z});}};
          if(x<x1)go(p+1,2*p); if(x>x0)go(p-1,2*(p-1)); if(y<y1)go(p+W,2*p+1); if(y>y0)go(p-W,2*(p-W)+1); }
        if(hit<0){printf("lost a pin\n");break;} done[who[hit]]=1;left--;
        for(int p=hit;fr[p]>=0;){int e=fr[p]>>1,up=fr[p]&1,s=e&1?W:1; if(sn[p]!=stp){sn[p]=stp;tree.push_back(p);} if(st[e]!=stp){st[e]=stp;n.e.push_back(e);} p=up?p-s:p+s;} }
      for(int e:n.e)use[e]++; }
    over=0; long tot=0; int eo=0,mh=0,mv=0; for(int e=0;e<2*N;e++){int o=use[e]-(e&1?CV:CH);if(o>0){tot+=o;eo++;hist[e]+=min(3.0,0.15*o);} (e&1?mv:mh)=max(e&1?mv:mh,use[e]);} wl=0;for(auto&n:net)wl+=n.e.size(); over=tot; pf*=1.35; if(pf>50)pf=50;
    double el=chrono::duration<double>(chrono::steady_clock::now()-t0).count(); if(r%5==0||!tot||r==rounds-1)printf("round %2d laid %6d over %6ld at %5d borders, wire %ld, most across %d down %d, %.0f s\n",r,nr,tot,eo,wl,mh,mv,el);fflush(stdout); if(!tot||el>(getenv("SEC")?atof(getenv("SEC")):60))break; }
  if(map){f=fopen(map,"w");for(int y=0;y<H;y++){for(int x=0;x<W;x++){int p=y*W+x;double d=0;for(int e:{2*p,2*p+1,x?2*(p-1):2*p,y?2*(p-W)+1:2*p+1})d=max<double>(d,hist[e]+max(0,use[e]-(e&1?CV:CH))*0.2);fprintf(f,"%.2f ",d);}fputs("\n",f);}fclose(f);}
  printf("%s %d %d: %s\n",v[1],CH,CV,over?"NOT all through":"all through"); return over>0; }
