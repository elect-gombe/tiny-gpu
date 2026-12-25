// gstasa : gpusa4 with a choice of timing. GSTA=1 (default): the engine of gstaeng.cs on the GPU, every GEV rounds; GSTA=0: the old one on the CPU. SEED=n: another run of chance.
// gpusa DIR OUT.pl SECONDS T0 T1 K ACTIVE NF [CLAIMTILES]: annealing on the GPU (OpenCL of the graphics driver). Soft cells only, hard blocks stand still.
// A round: load of every tile and the two outermost groups of every net are counted afresh; every group looks at K places and takes one of them, or stays,
// with the odds of the temperature (heat bath); of those that would disturb one another (same small net, same new tile) one goes, the rest wait.
using System; using System.IO; using System.Text; using System.Diagnostics; using System.Runtime.InteropServices; using System.Collections.Generic; using System.Globalization;
static class P {
 const string L="OpenCL.dll";
 [DllImport(L)] static extern int clGetPlatformIDs(uint n, IntPtr[] p, out uint c);
 [DllImport(L)] static extern int clGetDeviceIDs(IntPtr p, ulong t, uint n, IntPtr[] d, out uint c);
 [DllImport(L)] static extern IntPtr clCreateContext(IntPtr p, uint n, IntPtr[] d, IntPtr cb, IntPtr u, out int e);
 [DllImport(L)] static extern IntPtr clCreateCommandQueue(IntPtr c, IntPtr d, ulong p, out int e);
 [DllImport(L)] static extern IntPtr clCreateBuffer(IntPtr c, ulong f, IntPtr s, byte[] h, out int e);
 [DllImport(L)] static extern IntPtr clCreateProgramWithSource(IntPtr c, uint n, string[] s, IntPtr l, out int e);
 [DllImport(L)] static extern int clBuildProgram(IntPtr p, uint n, IntPtr[] d, string o, IntPtr cb, IntPtr u);
 [DllImport(L)] static extern int clGetProgramBuildInfo(IntPtr p, IntPtr d, uint w, IntPtr s, byte[] v, out IntPtr r);
 [DllImport(L)] static extern IntPtr clCreateKernel(IntPtr p, string n, out int e);
 [DllImport(L)] static extern int clSetKernelArg(IntPtr k, uint i, IntPtr s, ref IntPtr v);
 [DllImport(L, EntryPoint="clSetKernelArg")] static extern int SetU(IntPtr k, uint i, IntPtr s, ref uint v);
 [DllImport(L, EntryPoint="clSetKernelArg")] static extern int SetF(IntPtr k, uint i, IntPtr s, ref float v);
 [DllImport(L)] static extern int clEnqueueNDRangeKernel(IntPtr q, IntPtr k, uint d, IntPtr o, IntPtr[] g, IntPtr[] l, uint n, IntPtr w, IntPtr e);
 [DllImport(L)] static extern int clFinish(IntPtr q);
 [DllImport(L)] static extern int clEnqueueReadBuffer(IntPtr q, IntPtr b, uint bl, IntPtr o, IntPtr s, byte[] p, uint n, IntPtr w, IntPtr e);
 static void Ck(int e, string w){ if(e!=0) throw new Exception(w+" error "+e); }
 const string S=@"
#define WD 184
#define TL (111*WD)
typedef global const int* I;
uint h(uint x){x^=x>>16;x*=0x7feb352du;x^=x>>15;x*=0x846ca68bu;x^=x>>16;return x;}
float uf(uint x){return ((x>>8)+0.5f)*(1.0f/16777216.0f);}
int clb(int y,int x){return y>=3&&y<=108&&y%9!=1&&x>=3&&x<=180;}
kernel void clr(global int*lo,global int*fo,global int*rc,global uint*tc){int t=get_global_id(0);if(t>=TL)return;lo[t]=0;fo[t]=0;rc[t]=0;tc[t]=0;}
kernel void clrn(global uint*nc){int n=get_global_id(0);if(n<NN)nc[n]=0;}
kernel void occ(I gt0,I gtl,I gtf,I gr0,I gr,global const int*gy,global const int*gx,global int*lo,global int*fo,global int*rc,global int*rs,global int*rg){
 int g=get_global_id(0); if(g>=NG)return; int t=gy[g]*WD+gx[g]; for(int u=gt0[g];u<gt0[g+1];u++,t++){ if(gtl[u])atomic_add(lo+t,gtl[u]); if(gtf[u])atomic_add(fo+t,gtf[u]); for(int r=gr0[u];r<gr0[u+1];r++){int k=atomic_inc(rc+t);if(k<16){rs[t*16+k]=gr[r];rg[t*16+k]=g;}} } }
#define T2(V,O,A,B,v,g) if(g==O){if((v)<A)A=(v);}else if((v)<A){B=A;A=(v);O=g;}else if((v)<B)B=(v);
kernel void nbx(I np0,I np,I cg,I cd,I cy,I cx,global const int*gy,global const int*gx,global int*nb){
 int n=get_global_id(0); if(n>=NN)return; int a0=9999,b0=9999,o0=-1,a1=9999,b1=9999,o1=-1,a2=9999,b2=9999,o2=-1,a3=9999,b3=9999,o3=-1;
 for(int p=np0[n];p<np0[n+1];p++){int i=np[p],g=cg[i],y=g<0?cy[i]:gy[g],x=g<0?cx[i]:gx[g]+cd[i]; T2(v,o0,a0,b0,y,g) T2(v,o1,a1,b1,-y,g) T2(v,o2,a2,b2,x,g) T2(v,o3,a3,b3,-x,g) }
 global int*q=nb+n*12; q[0]=a0;q[1]=b0;q[2]=o0;q[3]=a1;q[4]=b1;q[5]=o1;q[6]=a2;q[7]=b2;q[8]=o2;q[9]=a3;q[10]=b3;q[11]=o3; }
float over(float o){float e=max(o-4.5f,0.0f),z=max(o-7.0f,0.0f);return e*e*2+z*z*30+o*o*0.03f;}
int ct(int t,int g,int u,I gr0,I gr,global const int*rc,global const int*rs,global const int*rg){
 int id[24],c[24],n=0,m=min(rc[t],16); for(int k=0;k<m;k++){if(rg[t*16+k]==g)continue;int z=rs[t*16+k],j=0;while(j<n&&id[j]!=z)j++;if(j==n){id[n]=z;c[n++]=0;}c[j]++;}
 if(u>=0)for(int r=gr0[u];r<gr0[u+1]&&n<24;r++){int z=gr[r],j=0;while(j<n&&id[j]!=z)j++;if(j==n){id[n]=z;c[n++]=0;}c[j]++;}
 int s=0,b=0;for(int j=0;j<n;j++){int p=(c[j]+1)/2;s+=p;b=max(b,p);} return max(0,s-min(b,2)-2);}
float crowd(int g,int oy,int ox,int y,int x,int a,int b,I gtl,I gtf,I gr0,I gr,global const int*lo,global const int*fo,global const int*rc,global const int*rs,global const int*rg){
 float d=0; for(int u=a;u<b;u++){int X=x+u-a,t=y*WD+X,l=lo[t],f=fo[t],q=X-ox; if(y==oy&&q>=0&&q<b-a){l-=gtl[a+q];f-=gtf[a+q];}
  if(gtl[u])d+=over((l+gtl[u])*0.25f)-over(l*0.25f); if(gtf[u])d+=over((f+gtf[u])*0.25f)-over(f*0.25f); if(gr0[u+1]>gr0[u])d+=6*(ct(t,g,u,gr0,gr,rc,rs,rg)-ct(t,g,-1,gr0,gr,rc,rs,rg)); } return d;}
kernel void prop(I gn0,I gnn,I gna,I gnb,global const float*qf,I gt0,I gtl,I gtf,I gr0,I gr,I np0,I np,I cg,I cd,I cy,I cx,global const int*gy,global const int*gx,global const int*lo,global const int*fo,global const int*rc,global const int*rs,global const int*rg,global const int*nb,global int*pk,global uint*nc,global uint*tc,I tn0,I tg,I tdd,global const float*tw,global const float*dt,float T,float CW,float R,uint seed,uint act,I tn1){
 int g=get_global_id(0); if(g>=NG)return; uint s=h(h((uint)g+1)+seed); pk[g]=-1; if((h(h((uint)(g>>BS)+1)+seed*31u)&255)>=act)return; int oy=gy[g],ox=gx[g],a=gn0[g],b=gn0[g+1],ta=gt0[g],tb=gt0[g+1],w=tb-ta-1; int Y[K+1],X[K+1]; float E[K+1]; Y[0]=oy;X[0]=ox;E[0]=0;
 for(int k=1;k<=K;k++){ s=h(s+0x9E3779B9u); int y,x; if(b>a&&s%3==0){s=h(s+1);int n=gnn[a+s%(uint)(b-a)];s=h(s+2);int i=np[np0[n]+s%(uint)(np0[n+1]-np0[n])],q=cg[i];y=q<0?cy[i]:gy[q];x=q<0?cx[i]:gx[q]+cd[i];s=h(s+3);y+=(int)(s%5)-2;x+=(int)((s>>8)%5)-2;}
  else if(tn1[g]>tn0[g]&&s%3==1){s=h(s+1);int p=tn0[g]+s%(uint)(tn1[g]-tn0[g]),q=tg[p];y=q<0?cy[-2-q]:gy[q];x=(q<0?cx[-2-q]:gx[q]+(tdd[p]>>8))-(tdd[p]&255);s=h(s+2);int f=1+(s&3);y=oy+(y-oy)*f/4;x=ox+(x-ox)*f/4;s=h(s+3);y+=(int)(s%5)-2;x+=(int)((s>>8)%5)-2;}
  else{int r=max(2,(int)R);s=h(s+4);y=oy+(int)(s%(uint)(2*r+1))-r;s=h(s+5);x=ox+(int)(s%(uint)(2*r+1))-r;} if(!clb(y,x)||!clb(y,x+w)||(y==oy&&x==ox)){y=-1;x=0;} Y[k]=y;X[k]=x;E[k]=0; }
 for(int p=a;p<b;p++){ int n=gnn[p]; global const int*q=nb+n*12; int y0=q[2]==g?q[1]:q[0],y1=-(q[5]==g?q[4]:q[3]),x0=q[8]==g?q[7]:q[6],x1=-(q[11]==g?q[10]:q[9]),d0=gna[p],d1=gnb[p]; float f=qf[n];
  for(int k=0;k<=K;k++) E[k]+=f*(1.4f*(max(y1,Y[k])-min(y0,Y[k]))+max(x1,X[k]+d1)-min(x0,X[k]+d0)); }
 for(int p=tn0[g];p<tn1[g];p++){ int q=tg[p],y2=q<0?cy[-2-q]:gy[q],x2=(q<0?cx[-2-q]:gx[q]+(tdd[p]>>8))-(tdd[p]&255); float f=tw[p]; for(int k=0;k<=K;k++) if(Y[k]>=0) E[k]+=f*dt[abs(Y[k]-y2)*WD+min((int)abs(X[k]-x2),WD-1)]; }
 float e0=E[0]+CW*crowd(g,oy,ox,oy,ox,ta,tb,gtl,gtf,gr0,gr,lo,fo,rc,rs,rg),best=0; int bk=0; s=h(s+6); best=-T*log(-log(uf(s)));
 for(int k=1;k<=K;k++){ if(Y[k]<0)continue; float lim=E[k]-e0; s=h(s+7); float gu=-T*log(-log(uf(s))); if(gu-lim<=best)continue; float d=lim+CW*crowd(g,oy,ox,Y[k],X[k],ta,tb,gtl,gtf,gr0,gr,lo,fo,rc,rs,rg); if(gu-d>best){best=gu-d;bk=k;} }
 if(!bk)return; pk[g]=Y[bk]*WD+X[bk]; uint pr=h((uint)g*2u+1u+seed*2654435761u)|1u; for(int p=a;p<b;p++){int n=gnn[p];if(np0[n+1]-np0[n]<=NF)atomic_max(nc+n,pr);} for(int u=0;u<=w;u++)atomic_max(tc+pk[g]+u,pr); }
kernel void app(I gn0,I gnn,I gt0,I np0,global const uint*nc,global const uint*tc,global const int*pk,global int*gy,global int*gx,global int*st,uint seed){
 int g=get_global_id(0); if(g>=NG)return; int t=pk[g]; if(t<0)return; atomic_inc(st); uint pr=h((uint)g*2u+1u+seed*2654435761u)|1u; for(int p=gn0[g];p<gn0[g+1];p++){int n=gnn[p];if(np0[n+1]-np0[n]<=NF&&nc[n]!=pr)return;} int w=gt0[g+1]-gt0[g]; if(CT)for(int u=0;u<w;u++)if(tc[t+u]!=pr)return; gy[g]=t/WD;gx[g]=t%WD;atomic_inc(st+1); }
";
 static IntPtr ctx,q; static IntPtr prog; static Dictionary<string,IntPtr> B=new Dictionary<string,IntPtr>(); static string dir;
 static int[] I(string f){var z=File.ReadAllBytes(Path.Combine(dir,f));var r=new int[z.Length/4];Buffer.BlockCopy(z,0,r,0,r.Length*4);return r;}
 static void Buf(string n,int len){int e;byte[] z=len<0?File.ReadAllBytes(Path.Combine(dir,n)):new byte[4L*len];B[n]=clCreateBuffer(ctx,1|32,(IntPtr)z.Length,z,out e);Ck(e,"buffer "+n);}
 static IntPtr Ker(string n,params string[] a){int e;var k=clCreateKernel(prog,n,out e);Ck(e,"kernel "+n);for(uint i=0;i<a.Length;i++){var b=B[a[i]];Ck(clSetKernelArg(k,i,(IntPtr)8,ref b),n+" arg "+a[i]);}return k;}
 static int LW=Env("LW",0),BS=Env("BS",0); static int Env(string n,int d){var v=Environment.GetEnvironmentVariable(n);return string.IsNullOrEmpty(v)?d:int.Parse(v);}
 static void Go(IntPtr k,int n){Ck(clEnqueueNDRangeKernel(q,k,1,IntPtr.Zero,new[]{(IntPtr)(LW>0?(n+LW-1)/LW*LW:n)},LW>0?new[]{(IntPtr)LW}:null,0,IntPtr.Zero,IntPtr.Zero),"run");}
 [DllImport(L)] static extern int clEnqueueWriteBuffer(IntPtr q, IntPtr b, uint bl, IntPtr o, IntPtr s, IntPtr p, uint n, IntPtr w, IntPtr e);
 static void Wr(string n,Array z,int len){if(len<1)return;var h=GCHandle.Alloc(z,GCHandleType.Pinned);Ck(clEnqueueWriteBuffer(q,B[n],1,IntPtr.Zero,(IntPtr)(4L*len),h.AddrOfPinnedObject(),0,IntPtr.Zero,IntPtr.Zero),"write "+n);h.Free();}
 public static double tHard,tSta,tAll,tG; static int nUp,nG; static void Up(double T,double el){ var w0=Stopwatch.StartNew(); Up_(T,el); tAll+=w0.Elapsed.TotalMilliseconds; nUp++; } static void Up_(double T,double el){ int ng=T3.NG; T3.gy=Read("gy",ng);T3.gx=Read("gx",ng); if(T3.HT>0){var w1=Stopwatch.StartNew();T3.Hard(T);tHard+=w1.Elapsed.TotalMilliseconds;Wr("cy",T3.cy,T3.cy.Length);Wr("cx",T3.cx,T3.cx.Length);} var w2=Stopwatch.StartNew(); T3.Sta(); tSta+=w2.Elapsed.TotalMilliseconds; T3.Step(el); T3.Keep(el); T3.Weights(el); Wr("tn0",T3.tn0,ng+1);{var z=new int[ng];Array.Copy(T3.tn0,1,z,0,ng);Wr("tn1",z,ng);}Wr("tg",T3.tg,T3.NE);Wr("tdd",T3.tdd,T3.NE);Wr("tw",T3.tw,T3.NE); }
 static Eng E; static int[] ix; static float[] wt; static int[] st32=new int[32]; static bool G=Env("GSTA",1)>0; static int GEV=Env("GEV",16); static uint sd0=(uint)Env("SEED",0)*1000003u;
 static void EngLoad(string stat){ E=new Eng(stat,T3.cy.Length); foreach(var z in new[]{"xps:ps"})E.Put("ps",I("xps")); E.TabData(I("xtf"),I("xta"),I("xtl"),I("xdt")); ix=I("xix"); wt=new float[E.NC]; E.FromGroups(B); }
 static void EngLists(){ int ng=T3.NG; int[] sc,sg,sd; T3.Lists(ix,out sc,out sg,out sd); Wr("tn0",T3.tn0,ng+1); E.WeightData(B,ng,sc,sg,sd,T3.W0); T3.Mar(E); }
 /// hard blocks on the CPU, with the weights of the GPU
 static void UpHard(double T){ var w0=Stopwatch.StartNew(); int ng=T3.NG; T3.gy=Read("gy",ng);T3.gx=Read("gx",ng); if(T3.HT>0){ E.Get("wt",wt); T3.TakeW(ix,wt); var w1=Stopwatch.StartNew();T3.Hard(T);tHard+=w1.Elapsed.TotalMilliseconds;Wr("cy",T3.cy,T3.cy.Length);Wr("cx",T3.cx,T3.cx.Length); } tAll+=w0.Elapsed.TotalMilliseconds; nUp++; }
 /// the same beside the running GPU (HARDBG=1): the blocks are moved by the places of 32 rounds ago, the result goes up at the next call
 static int[] cslh; static bool BG=Env("HARDBG",1)>0; static System.Threading.Tasks.Task job; static int[] gcy,gcx; static void Settle(){ if(job!=null){job.Wait();job=null;Wr("cy",T3.cy,T3.cy.Length);Wr("cx",T3.cx,T3.cx.Length);} gcy=(int[])T3.cy.Clone();gcx=(int[])T3.cx.Clone(); }
 static void UpHardB(double T){ var w0=Stopwatch.StartNew(); Settle(); int ng=T3.NG; T3.gy=Read("gy",ng);T3.gx=Read("gx",ng); if(T3.HT>0){ E.Get("wt",wt); T3.TakeW(ix,wt); bool sk=T3.SLK>0&&nUp>0; if(sk){ if(cslh==null)cslh=new int[E.NC]; E.Get("csl",cslh);E.Get("st",st32);T3.TakeS(st32,false); } job=System.Threading.Tasks.Task.Factory.StartNew(()=>{var w1=Stopwatch.StartNew();if(sk)T3.Room(ix,cslh);T3.Hard(T);tHard+=w1.Elapsed.TotalMilliseconds;}); } tAll+=w0.Elapsed.TotalMilliseconds; nUp++; }
 /// timing on the GPU: places, wires, arrival, slack, weights, lists; nothing crosses to the CPU unless the best placement is looked for
 static void UpG(double el,int every){ var w0=Stopwatch.StartNew(); E.Place(); E.Run(Eng.Src.TAB,false); T3.WeightG(E,every); if(el<0.7)T3.Step(el); else { E.Get("st",st32); T3.TakeS(st32,false); T3.Step(el); if(T3.Better()){ if(BG)T3.KeepB(Read("gy",T3.NG),Read("gx",T3.NG),gcy,gcx); else {T3.gy=Read("gy",T3.NG);T3.gx=Read("gx",T3.NG); T3.Keep(el);} } } tG+=w0.Elapsed.TotalMilliseconds; nG++; }
 static string SayG(){ E.Place();E.Run(Eng.Src.TAB,true);E.Get("st",st32); T3.TakeS(st32,true); var z=new int[T3.NG]; int[] a=T3.tn0; z=Read("tn1",T3.NG); int s=0; for(int g=0;g<z.Length;g++)s+=z[g]-a[g]; T3.NE=s; var bad=Environment.GetEnvironmentVariable("DUMPBAD"); if(!string.IsNullOrEmpty(bad)&&st32[0]<-(1<<19))Dump(bad,Read("gy",T3.NG),Read("gx",T3.NG),BG?gcy:T3.cy,BG?gcx:T3.cx); return T3.Say(); }
 static void Dump(string f,int[] gy,int[] gx,int[] cy,int[] cx){ var cg=I("cg");var cd=I("cd");var k=I("k");var sb=new StringBuilder();for(int i=0;i<k.Length;i++){int g=cg[i];sb.Append(k[i]).Append((char)32).Append(g<0?cy[i]:gy[g]).Append((char)32).Append(g<0?cx[i]:gx[g]+cd[i]).Append((char)10);}File.WriteAllText(f,sb.ToString()); }
 /// the finished placement judged by both timings, without margins
 static void Both(){ int ng=T3.NG; Wr("gy",T3.gy,ng);Wr("gx",T3.gx,ng);Wr("cy",T3.cy,T3.cy.Length);Wr("cx",T3.cx,T3.cx.Length); E.Margins(0,0,0,0); E.Place();E.Run(Eng.Src.TAB,true);E.Get("st",st32); var ci=CultureInfo.InvariantCulture; Console.WriteLine(string.Format(ci,"judge gpu-timing: gpu {0:F3} rf {1:F3} to rf {2:F3} to gpu {3:F3} below zero {4} below 1 ns {5}",st32[0]/1048576.0,st32[3]/1048576.0,st32[1]/1048576.0,st32[2]/1048576.0,st32[4]+st32[5]+st32[6]+st32[7],st32[8]+st32[9]+st32[10]+st32[11])); T3.Plain(); T3.Sta(); Console.WriteLine("judge old-timing: "+T3.Say()); }
 static int[] Read(string n,int len){var z=new byte[4*len];Ck(clEnqueueReadBuffer(q,B[n],1,IntPtr.Zero,(IntPtr)z.Length,z,0,IntPtr.Zero,IntPtr.Zero),"read");var r=new int[len];Buffer.BlockCopy(z,0,r,0,z.Length);return r;}
 static int Main(string[] a){
  var ci=CultureInfo.InvariantCulture; dir=a[0]; double sec=double.Parse(a[2],ci),T0=double.Parse(a[3],ci),T1=double.Parse(a[4],ci); int K=int.Parse(a[5]); uint act=uint.Parse(a[6]); int NF=int.Parse(a[7]); int CT=a.Length>8?int.Parse(a[8]):1;
  int e; CL.Open(); ctx=CL.ctx; q=CL.q; IntPtr dev=CL.dev;
  prog=clCreateProgramWithSource(ctx,1,new[]{S},IntPtr.Zero,out e);Ck(e,"source");e=clBuildProgram(prog,1,new[]{dev},"-cl-fast-relaxed-math -DK="+K+" -DNF="+NF+" -DCT="+CT+" -DBS="+BS+" -DNG="+I("gy").Length+" -DNN="+I("qf").Length,IntPtr.Zero,IntPtr.Zero);
  if(e!=0){var l=new byte[20000];IntPtr r;clGetProgramBuildInfo(prog,dev,0x1183,(IntPtr)20000,l,out r);Console.WriteLine(Encoding.ASCII.GetString(l).TrimEnd('\0'));return 1;}
  foreach(var f in "gn0 gnn gna gnb qf gt0 gtl gtf gr0 gr np0 np cg cd cy cx gy gx dt".Split(' '))Buf(f,-1); int ng=I("gy").Length,nn=I("qf").Length,tl=111*184;
  foreach(var f in new[]{"lo","fo","rc","tc"})Buf(f,tl); Buf("rs",tl*16);Buf("rg",tl*16);Buf("nb",nn*12);Buf("nc",nn);Buf("pk",ng);Buf("st",2); try{T3.Load(dir,a.Length>9?a[9]:"");}catch(Exception x){Console.WriteLine("cannot start: "+x.Message);return 1;} Buf("tn0",ng+1);Buf("tn1",ng);Buf("tg",2*T3.NC);Buf("tdd",2*T3.NC);Buf("tw",2*T3.NC);
  var clr=Ker("clr","lo","fo","rc","tc");var clrn=Ker("clrn","nc");var occ=Ker("occ","gt0","gtl","gtf","gr0","gr","gy","gx","lo","fo","rc","rs","rg");var nbx=Ker("nbx","np0","np","cg","cd","cy","cx","gy","gx","nb");
  var prop=Ker("prop","gn0","gnn","gna","gnb","qf","gt0","gtl","gtf","gr0","gr","np0","np","cg","cd","cy","cx","gy","gx","lo","fo","rc","rs","rg","nb","pk","nc","tc","tn0","tg","tdd","tw","dt"); {var b_=B["tn1"];Ck(clSetKernelArg(prop,37,(IntPtr)8,ref b_),"arg tn1");} var app=Ker("app","gn0","gnn","gt0","np0","nc","tc","pk","gy","gx","st"); IntPtr w4=(IntPtr)4;
  if(Env("PROF",0)>0){ float t1=1,c1=1,r1=6; uint s1=5; SetF(prop,32,w4,ref t1);SetF(prop,33,w4,ref c1);SetF(prop,34,w4,ref r1);SetU(prop,35,w4,ref s1);SetU(prop,36,w4,ref act);SetU(app,10,w4,ref s1); var ks=new[]{clr,clrn,occ,nbx,prop,app}; var ns=new[]{tl,nn,ng,nn,ng,ng}; var ps=""; Go(clr,tl);Go(clrn,nn);Go(occ,ng);Go(nbx,nn);Go(prop,ng);clFinish(q); for(int i=0;i<6;i++){ var w=Stopwatch.StartNew(); if(i==2)for(int z=0;z<60;z++){Go(clr,tl);Go(occ,ng);} else for(int z=0;z<60;z++)Go(ks[i],ns[i]); clFinish(q); ps+=string.Format(ci," {0} {1:F0}us",new[]{"clr","clrn","clr+occ","nbx","prop","app"}[i],w.Elapsed.TotalMilliseconds*1000/60);} Console.WriteLine("one round:"+ps); return 0; }
  EngLoad(Environment.GetEnvironmentVariable("STAT")??"gsta16"); if(G)EngLists(); var sw=Stopwatch.StartNew();int rd=0,rep=1;double R0=Math.Min(48,6*T0),el=0;
  while(true){ el=sw.Elapsed.TotalSeconds/sec; if(el>=1)break;
   float T=(float)(T0*Math.Pow(T1/T0,Math.Min(1,el/0.95))),R=(float)(2+R0*Math.Pow(1-el,1.5)),CW=(float)(0.1*Math.Pow(20,Math.Min(1,el/0.8)));
   if(rd%T3.EV==0){if(G){if(BG)UpHardB(T);else UpHard(T);}else Up(T,el);} for(int z=0;z<16;z++,rd++){ if(G&&rd%GEV==0)UpG(el,GEV); uint sd=(uint)rd*7919u+17u+sd0; Go(clr,tl);Go(clrn,nn);Go(occ,ng);Go(nbx,nn); SetF(prop,32,w4,ref T);SetF(prop,33,w4,ref CW);SetF(prop,34,w4,ref R);SetU(prop,35,w4,ref sd);SetU(prop,36,w4,ref act);Go(prop,ng);SetU(app,10,w4,ref sd);Go(app,ng); }
   Ck(clFinish(q),"finish");
   if(el*20>rep){rep++;var st=Read("st",2);var nb=Read("nb",nn*12);var qf=new float[nn];Buffer.BlockCopy(File.ReadAllBytes(Path.Combine(dir,"qf")),0,qf,0,nn*4);double wl=0;for(int n=0;n<nn;n++)wl+=qf[n]*(1.4*(-nb[n*12+3]-nb[n*12])-nb[n*12+9]-nb[n*12+6]);Console.WriteLine(string.Format(ci,"{0:F0}% T {1:F2} wire {2:F0} rounds {3} went {5:F1}M | {6}",el*100,T,wl,rd,(uint)st[0]/1e6,(uint)st[1]/1e6,G?SayG():T3.Say()));}
  }
  var gy=Read("gy",ng);var gx=Read("gx",ng);var cg=I("cg");var cd=I("cd");if(G&&BG)Settle();T3.gy=gy;T3.gx=gx;if(G){Console.WriteLine("last: "+SayG());T3.Keep(1);T3.Best();}else{T3.Sta();T3.Keep(1);Console.WriteLine("last: "+T3.Say());T3.Best();} Both(); Console.WriteLine(string.Format(ci,"calls: hard blocks and copying {0} times {1:F2} ms (the moves alone {2:F2}{3}), GPU timing {4} times, {5:F2} ms on the CPU side | last 30 %: mean worst slack with margins {6:F2}, below zero {7:F0} % of the time",nUp,tAll/Math.Max(1,nUp),tHard/Math.Max(1,nUp),G?"":string.Format(ci,", old timing {0:F2}",tSta/Math.Max(1,nUp)),nG,tG/Math.Max(1,nG),T3.sum/T3.cnt_,100*T3.low_/T3.cnt_)); gy=T3.gy;gx=T3.gx;var cy=T3.cy;var cx=T3.cx;var k=I("k");var sb=new StringBuilder();for(int i=0;i<k.Length;i++){int g=cg[i];sb.Append(k[i]).Append(' ').Append(g<0?cy[i]:gy[g]).Append(' ').Append(g<0?cx[i]:gx[g]+cd[i]).Append('\n');}File.WriteAllText(a[1],sb.ToString());
  Console.WriteLine(string.Format(ci,"rounds {0} = {1:F0} a second, places looked at {2:F0} million a second",rd,rd/sec,rd/sec*ng*K*act/256.0/1e6)); return 0; } }

static class T3 {
 public static int NC,NT,NG,NE,HT,EV; public static int[] gy,gx,cy,cx,tn0,tg,tdd; public static float[] tw; static int[] cg,cd,k,tdrv,ta0,tac,cs,ci,ec,ed,np0,np; static float[] tad,cf,ca,es,dt,qf,dl,sl,us; static float[][] ar,rq; static double[] w; static string dir;
 static double DEC,BETA,SCL,TGT,GAP,WMAX,WMIN; public static double W0; static uint sd=12345u+(uint)E("SEED",0)*7919u; static uint Rnd(){sd^=sd<<13;sd^=sd>>17;sd^=sd<<5;return sd;} static double U(){return (Rnd()>>8)/16777216.0;}
 static int[] I(string f){var z=File.ReadAllBytes(Path.Combine(dir,f));var r=new int[z.Length/4];Buffer.BlockCopy(z,0,r,0,r.Length*4);return r;} static float[] F(string f){var z=File.ReadAllBytes(Path.Combine(dir,f));var r=new float[z.Length/4];Buffer.BlockCopy(z,0,r,0,r.Length*4);return r;}
 static double E(string n,double d){var v=Environment.GetEnvironmentVariable(n);return string.IsNullOrEmpty(v)?d:double.Parse(v,CultureInfo.InvariantCulture);}
 static int Y(int i){int g=cg[i];return g<0?cy[i]:gy[g];} static int X(int i){int g=cg[i];return g<0?cx[i]:gx[g]+cd[i];}
 public static void Load(string d,string casc){ dir=d; cg=I("cg");cd=I("cd");cy=I("cy");cx=I("cx");gy=I("gy");gx=I("gx");k=I("k");tdrv=I("tdrv");ta0=I("ta0");tac=I("tac");tad=F("tad");cs=I("cs");ci=I("ci");cf=F("cf");ca=F("ca");ec=I("ec");ed=I("ed");es=F("es");dt=F("dt");np0=I("np0");np=I("np");qf=F("qf");
  NC=cs.Length;NT=tdrv.Length;NG=gy.Length;tn0=new int[NG+2];tg=new int[2*NC];tdd=new int[2*NC];tw=new float[2*NC];dl=new float[NC];sl=new float[NC];us=new float[tac.Length];ar=new[]{new float[NT],new float[NT]};rq=new[]{new float[NT],new float[NT]};
  BETA=E("BETA",0.2);SCL=E("SCL",1);TGT=E("TGT",1.5);GAP=E("GAP",2);WMAX=E("WMAX",400);WMIN=E("WMIN",1);DEC=E("DEC",0.25);W0=E("W0",10);HT=(int)E("HT",300);EV=16*(int)E("EV",2); w=new double[NC]; for(int c=0;c<NC;c++)w[c]=W0; if(E("NOT",0)>0){WMAX=0;}
  var ps=new List<int[]>(); var inch=new bool[k.Length]; foreach(var l in File.ReadAllLines(casc)){var q=l.Split(new[]{' '},StringSplitOptions.RemoveEmptyEntries);if(q.Length<2)continue;var z=new int[q.Length];for(int j=0;j<z.Length;j++){z[j]=int.Parse(q[j]);inch[z[j]]=true;}ps.Add(z);}
  for(int i=0;i<k.Length;i++)if(k[i]>=4&&k[i]<=6&&!inch[i])ps.Add(new[]{i}); un=ps.ToArray(); own=new int[111,64]; for(int y=0;y<111;y++)for(int x=0;x<64;x++)own[y,x]=-1;
  for(int i=0;i<k.Length;i++)if(k[i]==9)own[cy[i],(cx[i]-2)/3]=1<<30; for(int u=0;u<un.Length;u++){int L=Len(u),y=cy[un[u][0]],s=(cx[un[u][0]]-2)/3;for(int j=0;j<L;j++){if(own[y,s+j]!=-1||!(k[un[u][0]]==4?Bs(y,s+j):Ds(y,s+j)))throw new Exception("hard block "+un[u][0]+" at a bad or taken site "+y+" "+(s+j));own[y,s+j]=u;}}
  var cl=new List<int>[k.Length]; for(int c=0;c<NC;c++)if(cf[c]<0)foreach(int i in new[]{tdrv[cs[c]],ci[c]})if(cg[i]<0){if(cl[i]==null)cl[i]=new List<int>();cl[i].Add(c);}
  var nl=new List<int>[k.Length]; for(int n=0;n+1<np0.Length;n++)for(int p=np0[n];p<np0[n+1];p++)if(cg[np[p]]<0&&k[np[p]]!=8){int i=np[p];if(nl[i]==null)nl[i]=new List<int>();nl[i].Add(n);}
  uc=new int[un.Length][];ut=new int[un.Length][]; for(int u=0;u<un.Length;u++){var a=new HashSet<int>();var b=new HashSet<int>();foreach(int i in un[u]){if(nl[i]!=null)foreach(int n in nl[i])a.Add(n);if(cl[i]!=null)foreach(int c in cl[i])b.Add(c);}uc[u]=new int[a.Count];a.CopyTo(uc[u]);ut[u]=new int[b.Count];b.CopyTo(ut[u]);}
  var S=new List<int>[2];S[0]=new List<int>();S[1]=new List<int>(); for(int y=0;y<111;y++)for(int s=0;s<60;s++){if(Bs(y,s))S[0].Add(y*64+s);if(Ds(y,s))S[1].Add(y*64+s);} site=new[]{S[0].ToArray(),S[1].ToArray()}; }
 // ---- hard blocks: units (a block, or a chain of DSPs side by side), as in annealr.cpp
 static int[][] un,uc,ut,site; static int[,] own; static long ht,ha; static int Len(int u){return un[u].Length>1?un[u].Length:k[un[u][0]]==6?2:1;}
 static bool Bs(int y,int s){if(y==28||y==82)return s>=3&&s<=56&&!(s>=28&&s<=31);if(y==46||y==64)return s>=2&&s<=57;if(y==100)return s>=1&&s<=58;return false;}
 static bool Ds(int y,int s){if(y==55&&(s==29||s==30))return false;if(y==19||y==37)return s>=3&&s<=56;if(y==55||y==73||y==91)return s>=1&&s<=58;return false;}
 static double Wl(int n){int y0=999,y1=-1,x0=999,x1=-1;for(int p=np0[n];p<np0[n+1];p++){int i=np[p],y=Y(i),x=X(i);if(y<y0)y0=y;if(y>y1)y1=y;if(x<x0)x0=x;if(x>x1)x1=x;}return qf[n]*(1.4*(y1-y0)+x1-x0);}
 static float D(int c){if(cf[c]>=0)return cf[c];int a=tdrv[cs[c]],b=ci[c];return dt[Math.Abs(Y(a)-Y(b))*184+Math.Min(183,Math.Abs(X(a)-X(b)))]+ca[c];}
 static void Go(int u,int y,int s){for(int j=0;j<un[u].Length;j++){cy[un[u][j]]=y;cx[un[u][j]]=3*(s+j)+2;}} static void Own(int u,int y,int s,bool on){int L=Len(u);for(int j=0;j<L;j++)own[y,s+j]=on?u:-1;}
 /// fixed lists for the GPU: the connections of every group by distance, whatever their weight (ix: connection of the engine -> connection here)
 public static void Lists(int[] ix,out int[] sc,out int[] sg,out int[] sdd){ var cnt=tn0; Array.Clear(cnt,0,cnt.Length); for(int c=0;c<NC;c++){ if(cf[c]>=0)continue; int a=cg[tdrv[cs[c]]],b=cg[ci[c]]; if(a==b&&a>=0)continue; if(a>=0)cnt[a+1]++; if(b>=0)cnt[b+1]++; }
  for(int g=0;g<NG;g++)cnt[g+1]+=cnt[g]; int n=cnt[NG]; var at=new int[NG]; Array.Copy(cnt,at,NG); sc=new int[n];sg=new int[n];sdd=new int[n];
  for(int e=0;e<NC;e++){ int c=ix[e]; if(cf[c]>=0)continue; int i=tdrv[cs[c]],j=ci[c],a=cg[i],b=cg[j]; if(a==b&&a>=0)continue; if(a>=0){int p=at[a]++;sc[p]=e;sg[p]=b<0?-2-j:b;sdd[p]=cd[i]|(b<0?0:cd[j]<<8);} if(b>=0){int p=at[b]++;sc[p]=e;sg[p]=a<0?-2-i:a;sdd[p]=cd[j]|(a<0?0:cd[i]<<8);} } }
 public static double SLK=E("SLK",0); static float[] rm; static double Tc(int c){ float d=D(c); double z=w[c]>2*WMIN?w[c]*d:0; if(rm!=null&&d>rm[c])z+=SLK*(d-rm[c]); return z; }
 /// the longest delay every connection may take: what it has now and its slack above the aim
 public static void Room(int[] ix,int[] csl){ if(rm==null)rm=new float[NC]; double ws=Math.Min(Math.Min(wn[0],wn[1]),Math.Min(wn[2],wn[3])),St=Math.Min(TGT,ws+GAP); for(int e=0;e<NC;e++){ int c=ix[e]; rm[c]=csl[e]>=1<<30?1e9f:D(c)+(float)Math.Max(0,csl[e]/1048576.0-St); } }
 public static void TakeW(int[] ix,float[] v){ for(int e=0;e<NC;e++)w[ix[e]]=v[e]; }
 public static void TakeS(int[] st,bool all){ for(int j=0;j<4;j++){wn[j]=(float)(st[j]/1048576.0);if(all)neg[j]=st[4+j];} }
 public static void KeepB(int[] a,int[] b,int[] c,int[] d){ bs=Math.Min(Math.Min(wn[0],wn[3]),Math.Min(wn[1],wn[2])); by1=a;bx1=b;by2=c;bx2=d; }
 public static double BC=E("BCOOL",0),Cool=1,sum,cnt_,low_; public static void Step(double el){ Cool=BC>0?Math.Pow(Math.Max(0.05,1-el),BC):1; if(el>=0.7){double a=Math.Min(Math.Min(wn[0],wn[3]),Math.Min(wn[1],wn[2]));sum+=a;cnt_++;if(wn[0]<0)low_++;} }
 public static bool Better(){ return Math.Min(Math.Min(wn[0],wn[3]),Math.Min(wn[1],wn[2]))>bs; }
 public static void Mar(Eng E){ E.Margins(0,XM,0,RM); } public static void Plain(){ XM=RM=0; }
 /// WM=1: the weight follows the slack of now, ((aim - slack)/(aim - worst))^EXP of WMAX, taken over by RATE per 32 rounds; WM=0: the old growing and shrinking
 static double WM=E("WM",0),RATE=E("RATE",0.2),EXP=E("EXP",2); public static void WeightG(Eng E,int every){ E.Weights(BETA*Cool*every/EV,SCL,TGT,GAP,DEC,WMIN,WMAX,WM>0?1-Math.Pow(1-RATE,every/32.0):0,EXP); }
 public static void Hard(double T){ var oc=new List<int[]>();var ns=new HashSet<int>();var cc=new HashSet<int>();
  for(int b=0;b<HT;b++){ int u=(int)(Rnd()%un.Length),i=un[u][0],L=Len(u),oy=cy[i],k0=(cx[i]-2)/3,kd=k[i]==4?0:1,y,s; var S=site[kd]; int z=(int)(Rnd()%4);
   if(z==0){int v=S[Rnd()%S.Length];y=v/64;s=v%64;} else if(z==1&&L==1){y=oy;s=k0+(int)(Rnd()%9)-4;if(s<0||s>59)continue;}
   else { int j; if(z==2&&ut[u].Length>0){int c=ut[u][Rnd()%ut[u].Length];int a=tdrv[cs[c]];j=cy[a]==oy&&cg[a]<0&&Array.IndexOf(un[u],a)>=0?ci[c]:a;} else {if(uc[u].Length==0)continue;int n=uc[u][Rnd()%uc[u].Length];j=np[np0[n]+Rnd()%(np0[n+1]-np0[n])];} int py=Y(j)+(int)(Rnd()%25)-12,px=X(j)+(int)(Rnd()%25)-12,best=1<<30;y=s=0;foreach(int v in S){int d=Math.Abs(v/64-py)+Math.Abs(3*(v%64)+2-px);if(d<best){best=d;y=v/64;s=v%64;}} }
   if(y==oy&&s==k0||s+L>60)continue; bool ok=true; for(int j=0;j<L&&ok;j++)ok=kd==0?Bs(y,s+j):Ds(y,s+j); if(!ok)continue; bool lap=y==oy&&Math.Abs(s-k0)<L; oc.Clear();
   for(int j=0;j<L&&ok;j++){int q=s+j,e=own[y,q];if(e<0||e==u)continue;if(e==1<<30){ok=false;break;}int ek=(cx[un[e][0]]-2)/3,em=Len(e);if(oc.Count>0&&oc[oc.Count-1][0]==e)continue;if(ek<s||ek+em>s+L||(lap&&s>k0&&ek<k0+L)||(lap&&s<k0&&ek+em>k0)){ok=false;break;}oc.Add(new[]{e,ek,lap?(s>k0?ek-L:ek+L):k0+ek-s});}
   if(!ok)continue; foreach(var o in oc)for(int j=0;j<Len(o[0]);j++)if(!(kd==0?Bs(oy,o[2]+j):Ds(oy,o[2]+j)))ok=false; if(!ok)continue; ht++;
   ns.Clear();cc.Clear();ns.UnionWith(uc[u]);cc.UnionWith(ut[u]);foreach(var o in oc){ns.UnionWith(uc[o[0]]);cc.UnionWith(ut[o[0]]);}
   double d0=0;foreach(int n in ns)d0-=Wl(n);if(WMAX>0)foreach(int c in cc)d0-=Tc(c); Go(u,y,s);foreach(var o in oc)Go(o[0],oy,o[2]); foreach(int n in ns)d0+=Wl(n);if(WMAX>0)foreach(int c in cc)d0+=Tc(c);
   if(d0<=0||U()<Math.Exp(-d0/(T*4))){ha++;Own(u,oy,k0,false);foreach(var o in oc)Own(o[0],y,o[1],false);Own(u,y,s,true);foreach(var o in oc)Own(o[0],oy,o[2],true);} else {Go(u,oy,k0);foreach(var o in oc)Go(o[0],y,o[1]);} } }
 // ---- timing: arrival and requirement per launching clock; the latest input of a LUT gets its fastest pin
 static readonly float[] LD={.26f,.457f,.511f,.521f}; static float XM=(float)E("XM",0),RM=(float)E("RM",0); static float Rel(int a,int b){return a==b?(a==0?20f:10f-RM):a==0?19.965f-XM:19.965f;} static float[] wn=new float[4]; static int[] neg=new int[4]; static double tns; const float N=-1e9f;
 public static void Sta(){ int W=System.Environment.ProcessorCount>8?6:2; System.Threading.Tasks.Parallel.For(0,W,j=>{for(int c=(int)((long)NC*j/W);c<(int)((long)NC*(j+1)/W);c++)dl[c]=D(c);}); float[] A=ar[0],B=ar[1],Q=rq[0],R=rq[1]; var v=new float[4];
  for(int t=0;t<NT;t++){ float a=N,b=N; int p0=ta0[t],p1=ta0[t+1]; if(p1>p0&&tad[p0]<0){ int m=p1-p0; for(int j=0;j<m;j++){int c=tac[p0+j];v[j]=Math.Max(A[cs[c]],B[cs[c]])+dl[c];} for(int j=0;j<m;j++){int r=0;for(int q=0;q<m;q++)if(v[q]>v[j]||v[q]==v[j]&&q<j)r++;us[p0+j]=LD[r];} }
   else for(int p=p0;p<p1;p++)us[p]=tad[p];
   for(int p=p0;p<p1;p++){int c=tac[p];float d=us[p];if(c==-1)a=Math.Max(a,d);else if(c==-2)b=Math.Max(b,d);else{d+=dl[c];int s=cs[c];a=Math.Max(a,A[s]+d);b=Math.Max(b,B[s]+d);}} A[t]=a<-1e8f?N:a;B[t]=b<-1e8f?N:b;Q[t]=R[t]=1e9f; }
  for(int c=0;c<NC;c++)sl[c]=1e9f; for(int j=0;j<4;j++){wn[j]=1e9f;neg[j]=0;} tns=0;
  for(int e=0;e<ec.Length;e++){ int c=ec[e],s=cs[c]; for(int m=0;m<2;m++){float a=ar[m][s];if(a<-1e8f)continue;float r=Rel(m,ed[e])-es[e]-dl[c],z=r-a;if(z<rq[m][s]+0)rq[m][s]=Math.Min(rq[m][s],r);if(r<rq[m][s])rq[m][s]=r;if(z<sl[c])sl[c]=z;int h=m*2+ed[e];if(z<wn[h])wn[h]=z;if(z<0){neg[h]++;tns+=z;}} }
  for(int t=NT-1;t>=0;t--)for(int p=ta0[t];p<ta0[t+1];p++){int c=tac[p];if(c<0)continue;int s=cs[c];float d=us[p]+dl[c];for(int m=0;m<2;m++){float a=ar[m][s];if(a<-1e8f)continue;float r=rq[m][t]-d;if(r<rq[m][s])rq[m][s]=r;if(r-a<sl[c])sl[c]=r-a;}} }
 static double bs=-1e9; static int[] by1,bx1,by2,bx2; public static double Kept(){return bs;}
 public static void Keep(double el){ if(el<0.7)return; double a=Math.Min(Math.Min(wn[0],wn[3]),Math.Min(wn[1],wn[2])); if(a<=bs)return; bs=a; by1=(int[])gy.Clone();bx1=(int[])gx.Clone();by2=(int[])cy.Clone();bx2=(int[])cx.Clone(); }
 public static void Best(){ if(by1==null)return; gy=by1;gx=bx1;cy=by2;cx=bx2; }
 public static string Say(){return string.Format(CultureInfo.InvariantCulture,"slack gpu {0:F2} rf {1:F2} to rf {2:F2} to gpu {3:F2}, below zero {4}, sum {5:F0}, weighted ends {6}, blocks moved {7}k of {8}k",wn[0],wn[3],wn[1],wn[2],neg[0]+neg[1]+neg[2]+neg[3],tns,NE,ha/1000,ht/1000);}
 public static void Weights(double el){ NE=0; if(WMAX<=0){Array.Clear(tn0,0,tn0.Length);return;} double ws=Math.Min(Math.Min(wn[0],wn[1]),Math.Min(wn[2],wn[3])),St=Math.Min(TGT,ws+GAP); double cut=2*WMIN; var cnt=tn0; Array.Clear(cnt,0,cnt.Length);
  for(int c=0;c<NC;c++){ if(cf[c]>=0||sl[c]>1e8f)continue; double z=(St-sl[c])/SCL; z=z>1?1:z<-1?-1:z; if(z<0)z*=DEC; double q=WM>0?w[c]+RATE*(WMIN+(WMAX-WMIN)*Math.Pow(Math.Max(0,Math.Min(1,(St-sl[c])/Math.Max(St-ws,0.1))),EXP)-w[c]):w[c]*Math.Exp(BETA*Cool*z); w[c]=q<WMIN?WMIN:q>WMAX?WMAX:q; if(w[c]<=cut)continue; int a=cg[tdrv[cs[c]]],b=cg[ci[c]]; if(a==b&&a>=0)continue; if(a>=0)cnt[a+1]++; if(b>=0)cnt[b+1]++; }
  for(int g=0;g<NG;g++)cnt[g+1]+=cnt[g]; NE=cnt[NG]; var at=new int[NG]; Array.Copy(cnt,at,NG);
  for(int c=0;c<NC;c++){ if(cf[c]>=0||w[c]<=cut||sl[c]>1e8f)continue; int i=tdrv[cs[c]],j=ci[c],a=cg[i],b=cg[j]; if(a==b&&a>=0)continue; if(a>=0){int p=at[a]++;tg[p]=b<0?-2-j:b;tdd[p]=cd[i]|(b<0?0:cd[j]<<8);tw[p]=(float)w[c];} if(b>=0){int p=at[b]++;tg[p]=a<0?-2-i:a;tdd[p]=cd[j]|(a<0?0:cd[i]<<8);tw[p]=(float)w[c];} } }
}
