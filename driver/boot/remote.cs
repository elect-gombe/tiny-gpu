// remote.cs: the board's HDMI picture (a USB capture device) in a web page of this PC, its mouse and keyboard back over the serial line (tginput.c on the board). remote.exe [PORT] [DEVICE] [ftdi:BAUD | tcp:N | none]
// http://127.0.0.1:8141 . Only this computer can reach it, and only that page: every request names the page's own secret. DEVICE: a part of the capture device's name in Windows (vid_345f), or "none".
// GET / the page; /f?SECRET&N the first picture after number N (JPEG); /png?SECRET; /log?SECRET what the board's console said; POST /i?SECRET input; POST /t?SECRET text for the shell
// Build (Windows' own compiler): see remote.sh
using System; using System.Linq; using System.IO; using System.Text; using System.Collections.Generic; using System.Threading; using System.Threading.Tasks; using System.Diagnostics; using System.Net; using System.Net.Sockets; using System.Runtime.InteropServices;
using Windows.Devices.Enumeration; using Windows.Media.Capture; using Windows.Media.Capture.Frames; using Windows.Media.MediaProperties; using Windows.Storage.Streams;
static class W {
  static async Task Wait(Windows.Foundation.IAsyncInfo i) { while (i.Status == Windows.Foundation.AsyncStatus.Started) await Task.Delay(3); if (i.Status != Windows.Foundation.AsyncStatus.Completed) throw i.ErrorCode ?? new Exception("stopped"); }
  public static async Task<X> T<X>(Windows.Foundation.IAsyncOperation<X> i) { await Wait(i); return i.GetResults(); }
  public static async Task T(Windows.Foundation.IAsyncAction i) { await Wait(i); i.GetResults(); }
}
// the serial line: pieces of input and text go out in small portions, because the board's UART holds 64 bytes and Linux empties it every 4 to 8 ms
class Line {
  const string L = "ftd2xx.dll";
  [DllImport(L)] static extern uint FT_CreateDeviceInfoList(out uint n); [DllImport(L)] static extern uint FT_GetDeviceInfoDetail(uint i, out uint fl, out uint ty, out uint id, out uint loc, byte[] ser, byte[] desc, out IntPtr h);
  [DllImport(L)] static extern uint FT_Open(int i, out IntPtr h); [DllImport(L)] static extern uint FT_SetBaudRate(IntPtr h, uint b); [DllImport(L)] static extern uint FT_SetDataCharacteristics(IntPtr h, byte w, byte s, byte p);
  [DllImport(L)] static extern uint FT_SetFlowControl(IntPtr h, ushort f, byte a, byte b); [DllImport(L)] static extern uint FT_SetTimeouts(IntPtr h, uint r, uint w); [DllImport(L)] static extern uint FT_SetLatencyTimer(IntPtr h, byte ms);
  [DllImport(L)] static extern uint FT_GetQueueStatus(IntPtr h, out uint n); [DllImport(L)] static extern uint FT_Write(IntPtr h, byte[] b, uint n, out uint g); [DllImport(L)] static extern uint FT_Read(IntPtr h, byte[] b, uint n, out uint g); [DllImport(L)] static extern uint FT_Close(IntPtr h);
  [DllImport("winmm.dll")] static extern uint timeBeginPeriod(uint ms);
  const int ROOM = 32, EVERY = 16;
  IntPtr h; NetworkStream net; object o = new object(); LinkedList<byte[]> q = new LinkedList<byte[]>(); byte[] move; string port; public volatile string state = "off"; public long sent;
  StringBuilder log = new StringBuilder(); public string Log() { lock (log) return log.ToString(); }
  public Line(string p) { port = p; if (p == "none") return; timeBeginPeriod(1); new Thread(Run) { IsBackground = true, Priority = ThreadPriority.AboveNormal }.Start(); }
  bool Open() {
    if (port.StartsWith("tcp:")) { try { var c = new TcpClient("127.0.0.1", int.Parse(port.Substring(4))); c.NoDelay = true; net = c.GetStream(); return true; } catch (SocketException) { return false; } }
    uint n; FT_CreateDeviceInfoList(out n); int pick = -1; for (uint i = 0; i < n; i++) { uint f, t, id, lo; IntPtr hh; var s = new byte[16]; var d = new byte[64]; FT_GetDeviceInfoDetail(i, out f, out t, out id, out lo, s, d, out hh); if (Encoding.ASCII.GetString(d).Split('\0')[0].EndsWith("B")) pick = (int)i; }
    if (pick < 0 || FT_Open(pick, out h) != 0) return false; FT_SetBaudRate(h, uint.Parse(port.Split(':')[1])); FT_SetDataCharacteristics(h, 8, 0, 0); FT_SetFlowControl(h, 0, 0, 0); FT_SetTimeouts(h, 200, 1000); FT_SetLatencyTimer(h, 1); return true; }
  void Run() { var b = new byte[65536]; for (;;) { state = "waiting for the serial line"; while (!Open()) Thread.Sleep(1000); state = "on"; var w = Stopwatch.StartNew(); long next = 0;
      try { for (;;) { int n = 0;
          if (net != null) { if (net.DataAvailable) n = net.Read(b, 0, b.Length); } else { uint k, g; if (FT_GetQueueStatus(h, out k) != 0) throw new IOException("gone"); if (k > 0) { FT_Read(h, b, Math.Min(k, (uint)b.Length), out g); n = (int)g; } }
          if (n > 0) lock (log) { log.Append(Encoding.ASCII.GetString(b, 0, n)); if (log.Length > 200000) log.Remove(0, log.Length - 100000); }
          if (w.ElapsedMilliseconds >= next) { var m = Take(); if (m.Length > 0) { if (net != null) net.Write(m, 0, m.Length); else { uint g; if (FT_Write(h, m, (uint)m.Length, out g) != 0 || g != m.Length) throw new IOException("write"); } sent += m.Length; next = w.ElapsedMilliseconds + EVERY; } }
          Thread.Sleep(1); } } catch (IOException) { } if (net != null) { net.Close(); net = null; } else FT_Close(h); } }
  byte[] Take() { var m = new MemoryStream(); lock (o) { while (q.Count > 0 && m.Length + q.First.Value.Length <= ROOM) { m.Write(q.First.Value, 0, q.First.Value.Length); q.RemoveFirst(); } if (q.Count == 0 && move != null && m.Length + move.Length <= ROOM) { m.Write(move, 0, move.Length); move = null; } } return m.ToArray(); }
  static byte[] Piece(char c, params int[] v) { var b = new byte[v.Length + 3]; int s = c; b[0] = 0x1e; b[1] = (byte)c; for (int i = 0; i < v.Length; i++) { b[i + 2] = (byte)(0x80 | v[i]); s += v[i]; } b[v.Length + 2] = (byte)(0x80 | s & 63); return b; }
  public void Move(int x, int y) { x = Math.Max(0, Math.Min(32767, x)); y = Math.Max(0, Math.Min(32767, y)); int v = x << 15 | y; lock (o) move = Piece('m', v >> 24 & 63, v >> 18 & 63, v >> 12 & 63, v >> 6 & 63, v & 63); }
  void Add(byte[] b) { lock (o) { if (move != null) { q.AddLast(move); move = null; } if (q.Count < 4000) q.AddLast(b); } }      // (what is pressed is pressed where the pointer is by then)
  public void Buttons(int b) { Add(Piece('b', b & 7)); } public void Wheel(int d) { Add(Piece('w', d > 0 ? 2 : 1)); } public void Key(int k, int down) { if (k > 0 && k < 248) Add(Piece('k', k >> 6, k & 63, down)); } public void Release() { Add(Piece('r')); }
  public void Text(string s) { var b = Encoding.UTF8.GetBytes(s).Where(x => x != 0x1d && x != 0x1e).ToArray(); for (int i = 0; i < b.Length; i += 16) Add(b.Skip(i).Take(16).ToArray()); }
}
class P {
  static object o = new object(); static byte[] pic; static int pw = 640, ph = 480; static long num; static byte[] jpg; static long jpgOf = -1; static string camera = "off"; static long came; static Line line; static string secret;
  static int Main(string[] a) { int port = a.Length > 0 ? int.Parse(a[0]) : 8141; string dev = a.Length > 1 ? a[1] : "vid_345f"; var r = new byte[12]; System.Security.Cryptography.RandomNumberGenerator.Create().GetBytes(r); secret = BitConverter.ToString(r).Replace("-", "").ToLower();
    var l = new TcpListener(IPAddress.Loopback, port); try { l.Start(); } catch (SocketException) { Console.WriteLine("port " + port + " is in use: is this running already?"); return 1; }
    line = new Line(a.Length > 2 ? a[2] : "ftdi:1000000"); if (dev != "none") Task.Run(() => Camera(dev)); Console.WriteLine("http://127.0.0.1:" + port); if (a.Length > 3) File.WriteAllText(a[3], secret);
    for (;;) { var c = l.AcceptTcpClient(); c.NoDelay = true; new Thread(() => { try { using (c) Serve(c.GetStream(), port); } catch (IOException) { } catch (ObjectDisposedException) { } }) { IsBackground = true }.Start(); } }
  static async Task Camera(string dev) { for (;;) { MediaCapture mc = null; try {
      var all = await W.T(DeviceInformation.FindAllAsync(DeviceClass.VideoCapture)); var d = all.FirstOrDefault(x => x.Id.ToLower().Contains(dev)); if (d == null) { camera = "no capture device"; await Task.Delay(2000); continue; }
      mc = new MediaCapture(); await W.T(mc.InitializeAsync(new MediaCaptureInitializationSettings { VideoDeviceId = d.Id, StreamingCaptureMode = StreamingCaptureMode.Video, MemoryPreference = MediaCaptureMemoryPreference.Cpu, SharingMode = MediaCaptureSharingMode.ExclusiveControl }));
      var src = mc.FrameSources.Values.First(x => x.Info.SourceKind == MediaFrameSourceKind.Color); var f = src.SupportedFormats.FirstOrDefault(x => x.VideoFormat.Width == 640 && x.VideoFormat.Height == 480 && x.Subtype == "NV12" && Math.Abs((double)x.FrameRate.Numerator / x.FrameRate.Denominator - 60) < 1);
      if (f != null) await W.T(src.SetFormatAsync(f)); var rd = await W.T(mc.CreateFrameReaderAsync(src, MediaEncodingSubtypes.Bgra8)); bool lost = false; mc.Failed += (s, e) => lost = true;
      rd.FrameArrived += (s, e) => { using (var fr = s.TryAcquireLatestFrame()) { var b = fr == null || fr.VideoMediaFrame == null ? null : fr.VideoMediaFrame.SoftwareBitmap; if (b == null) return;
          var x = new byte[4 * b.PixelWidth * b.PixelHeight]; var ib = new Windows.Storage.Streams.Buffer((uint)x.Length); b.CopyToBuffer(ib); DataReader.FromBuffer(ib).ReadBytes(x); lock (o) { came++; if (pic != null && Same(x, pic)) return; pic = x; pw = b.PixelWidth; ph = b.PixelHeight; num++; Monitor.PulseAll(o); } } };
      var st = await W.T(rd.StartAsync()); camera = st == MediaFrameReaderStartStatus.Success ? "on" : "the capture device says " + st; long was = -1; int still = 0;
      while (camera == "on" && !lost && still < 5) { await Task.Delay(1000); long n; lock (o) n = came; still = n == was ? still + 1 : 0; was = n; } await W.T(rd.StopAsync()); camera = "the capture device stopped, trying again"; }
    catch (Exception e) { camera = "the capture device can not be opened (does another program use it?): " + e.Message.Trim(); } if (mc != null) mc.Dispose(); await Task.Delay(2000); } }
  static bool Same(byte[] a, byte[] b) { if (a.Length != b.Length) return false; for (int i = 0; i < a.Length; i += 4) { int d = a[i + 1] - b[i + 1], e = a[i] - b[i], f = a[i + 2] - b[i + 2]; if (d > 8 || d < -8 || e > 24 || e < -24 || f > 24 || f < -24) return false; } return true; }
  static byte[] Encode(byte[] p, int w, int h, bool png) { using (var b = new System.Drawing.Bitmap(w, h, System.Drawing.Imaging.PixelFormat.Format32bppRgb)) { var k = b.LockBits(new System.Drawing.Rectangle(0, 0, w, h), System.Drawing.Imaging.ImageLockMode.WriteOnly, b.PixelFormat); Marshal.Copy(p, 0, k.Scan0, p.Length); b.UnlockBits(k);
      using (var m = new MemoryStream()) { if (png) b.Save(m, System.Drawing.Imaging.ImageFormat.Png); else { var q = new System.Drawing.Imaging.EncoderParameters(1); q.Param[0] = new System.Drawing.Imaging.EncoderParameter(System.Drawing.Imaging.Encoder.Quality, 92L); b.Save(m, codec, q); } return m.ToArray(); } } }
  static System.Drawing.Imaging.ImageCodecInfo codec = System.Drawing.Imaging.ImageCodecInfo.GetImageEncoders().First(c => c.MimeType == "image/jpeg");
  static void Answer(Stream s, int code, string kind, byte[] b, string more = "") { var h = Encoding.ASCII.GetBytes("HTTP/1.1 " + code + (code == 200 ? " OK" : code == 204 ? " No Content" : " No") + "\r\nContent-Type: " + kind + "\r\nContent-Length: " + b.Length + "\r\nCache-Control: no-store\r\nX-Content-Type-Options: nosniff\r\nX-Frame-Options: DENY\r\n" + more + "\r\n"); var m = new byte[h.Length + b.Length]; h.CopyTo(m, 0); b.CopyTo(m, h.Length); s.Write(m, 0, m.Length); }
  static void Serve(NetworkStream s, int port) { var none = new byte[0]; var rd = new BufferedStream(s, 65536); for (;;) {
      var head = new List<string>(); var l = new StringBuilder(); int c, room = 16384; for (;;) { c = rd.ReadByte(); if (c < 0 || --room < 0) return; if (c == '\n') { if (l.Length == 0) break; head.Add(l.ToString()); l.Clear(); } else if (c != '\r') l.Append((char)c); }
      var q = head[0].Split(' '); if (q.Length < 2) return; string host = "", len = "0"; foreach (var x in head.Skip(1)) { int i = x.IndexOf(':'); if (i < 0) continue; string n = x.Substring(0, i).ToLower(), v = x.Substring(i + 1).Trim(); if (n == "host") host = v; if (n == "content-length") len = v; }
      int size; if (!int.TryParse(len, out size) || size < 0 || size > 65536) return; var body = new byte[size]; for (int i = 0; i < size;) { int k = rd.Read(body, i, size - i); if (k <= 0) return; i += k; }
      if (host != "127.0.0.1:" + port && host != "localhost:" + port) { Answer(s, 403, "text/plain", none); return; }       // (not under another name: no other site's page may ask)
      if (q[0] == "GET" && q[1] == "/") { Answer(s, 200, "text/html; charset=utf-8", Encoding.UTF8.GetBytes(PAGE.Replace("SECRET", secret))); continue; }
      int m = q[1].IndexOf('?'); string path = m < 0 ? q[1] : q[1].Substring(0, m); var arg = m < 0 ? new string[] { "" } : q[1].Substring(m + 1).Split('&'); if (arg[0] != secret) { Answer(s, 403, "text/plain", none); continue; }
      if (q[0] == "POST" && path == "/i") { Input(Encoding.UTF8.GetString(body)); Answer(s, 204, "text/plain", none); continue; }
      if (q[0] == "POST" && path == "/t") { line.Text(Encoding.UTF8.GetString(body)); Answer(s, 204, "text/plain", none); continue; }
      if (path == "/log") { Answer(s, 200, "text/plain; charset=utf-8", Encoding.UTF8.GetBytes(line.Log())); continue; }
      if (path == "/s") { long n, k; lock (o) { n = num; k = came; } Answer(s, 200, "text/plain; charset=utf-8", Encoding.UTF8.GetBytes(camera + "\n" + line.state + "\n" + k + "\n" + n + "\n" + line.sent)); continue; }
      if (path == "/png" || path == "/f") { byte[] p; long n, last = -1; if (arg.Length > 1) long.TryParse(arg[1], out last); lock (o) { var w = Stopwatch.StartNew(); while ((pic == null || (path == "/f" && num == last)) && w.ElapsedMilliseconds < 1000) Monitor.Wait(o, 100); p = pic; n = num; if (path == "/f" && n == last) p = null; }
        if (p == null) { Answer(s, 204, "text/plain", none); continue; } if (path == "/png") { Answer(s, 200, "image/png", Encode(p, pw, ph, true)); continue; }
        byte[] j = null; lock (codec) { if (jpgOf == n) j = jpg; else { j = Encode(p, pw, ph, false); jpg = j; jpgOf = n; } } Answer(s, 200, "image/jpeg", j, "X-N: " + n + "\r\n"); continue; }
      Answer(s, 404, "text/plain", none); } }
  // a line for each: m X Y (0..32767), b HELD, w 1|-1, k CODE 0|1, r
  static void Input(string t) { foreach (var x in t.Split('\n')) { var p = x.Split(' '); int a = 0, b = 0; if (p.Length > 1 && !int.TryParse(p[1], out a) || p.Length > 2 && !int.TryParse(p[2], out b)) continue; switch (p[0]) { case "m": line.Move(a, b); break; case "b": line.Buttons(a); break; case "w": line.Wheel(a); break; case "k": line.Key(a, b & 1); break; case "r": line.Release(); break; } } }
  const string PAGE = @"<!doctype html><html lang=ja><meta charset=utf-8><title>実機のデスクトップ</title><style>
html,body{height:100%;margin:0}body{background:#17191d;color:#c4c8cf;font:13px/1.5 system-ui,sans-serif;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:10px}
#w{position:relative;width:min(96vw,calc((100vh - 70px)*4/3),1280px);aspect-ratio:4/3}canvas{width:100%;height:100%;display:block;background:#000;outline:1px solid #3b3f47;cursor:none;touch-action:none}canvas:focus{outline:2px solid #6ea8fe}
#m{position:absolute;inset:0;display:none;align-items:center;justify-content:center;text-align:center;padding:24px;background:#17191dcc;pointer-events:none;font-size:15px}
#b{display:flex;gap:14px;align-items:center;flex-wrap:wrap;justify-content:center;padding:0 12px}button{font:inherit;color:inherit;background:#2a2e35;border:1px solid #454a54;border-radius:4px;padding:4px 10px;cursor:pointer}button:hover{background:#343942}button:focus-visible{outline:2px solid #6ea8fe}</style>
<div id=w><canvas id=c width=640 height=480 tabindex=0 aria-label='実機の画面'></canvas><div id=m></div></div>
<div id=b><span id=s role=status>接続中</span><button id=f>全画面</button><button data-k='125 28'>端末を開く</button><button data-k='56 62'>窓を閉じる</button></div><script>
const K='SECRET',c=document.getElementById('c'),g=c.getContext('2d'),s=document.getElementById('s'),M=document.getElementById('m');let n=0,q=[],busy=false,last=-1,held=0;const keys=new Set();
const C={Escape:1,Minus:12,Equal:13,Backspace:14,Tab:15,BracketLeft:26,BracketRight:27,Enter:28,ControlLeft:29,Semicolon:39,Quote:40,Backquote:41,ShiftLeft:42,Backslash:43,Comma:51,Period:52,Slash:53,ShiftRight:54,NumpadMultiply:55,AltLeft:56,Space:57,CapsLock:58,NumLock:69,ScrollLock:70,Numpad7:71,Numpad8:72,Numpad9:73,NumpadSubtract:74,Numpad4:75,Numpad5:76,Numpad6:77,NumpadAdd:78,Numpad1:79,Numpad2:80,Numpad3:81,Numpad0:82,NumpadDecimal:83,F11:87,F12:88,IntlRo:89,Convert:92,KanaMode:93,NonConvert:94,NumpadEnter:96,ControlRight:97,NumpadDivide:98,PrintScreen:99,AltRight:100,Home:102,ArrowUp:103,PageUp:104,ArrowLeft:105,ArrowRight:106,End:107,ArrowDown:108,PageDown:109,Insert:110,Delete:111,Pause:119,IntlYen:124,MetaLeft:125,MetaRight:126,ContextMenu:127};
'QWERTYUIOP'.split('').forEach((k,i)=>C['Key'+k]=16+i);'ASDFGHJKL'.split('').forEach((k,i)=>C['Key'+k]=30+i);'ZXCVBNM'.split('').forEach((k,i)=>C['Key'+k]=44+i);for(let i=1;i<=9;i++)C['Digit'+i]=i+1;C.Digit0=11;for(let i=1;i<=10;i++)C['F'+i]=58+i;
const nap=t=>new Promise(f=>setTimeout(f,t));
(async()=>{for(;;){try{const r=await fetch('/f?'+K+'&'+last);if(r.status==200){last=r.headers.get('x-n');const b=await createImageBitmap(await r.blob());if(c.width!=b.width||c.height!=b.height){c.width=b.width;c.height=b.height}g.drawImage(b,0,0);b.close();n++}else if(r.status==403)location.reload()}catch(e){await nap(1000)}}})();
setInterval(async()=>{try{const[a,l]=(await(await fetch('/s?'+K)).text()).split('\n');const p=[];if(a!='on')p.push('映像が来ていません: '+a);if(l!='on')p.push('シリアル線につながっていません: '+l);M.textContent=p.join(' / ');M.style.display=p.length?'flex':'none';s.textContent=(document.activeElement==c?'操作中':'画面をクリックすると操作できます')+'　描き換え '+n+' 枚/秒';n=0}catch(e){M.textContent='PC 側のプログラムが止まっています';M.style.display='flex'}},1000);
async function go(){if(busy)return;busy=true;while(q.length){const b=q;q=[];try{await fetch('/i?'+K,{method:'POST',body:b.join('\n')})}catch(e){}}busy=false}
const put=x=>{q.push(x);go()};const at=e=>{const r=c.getBoundingClientRect();if(q.length&&q[q.length-1][0]=='m')q.pop();q.push('m '+Math.round((e.clientX-r.left)/r.width*32767)+' '+Math.round((e.clientY-r.top)/r.height*32767))};
const B=e=>{const h=e.buttons&7;at(e);if(h!=held){held=h;q.push('b '+h)}go()};c.onpointermove=B;c.onpointerdown=e=>{c.focus();try{c.setPointerCapture(e.pointerId)}catch(x){}B(e);e.preventDefault()};c.onpointerup=B;c.onpointercancel=()=>free();c.oncontextmenu=e=>e.preventDefault();
let roll=0;c.addEventListener('wheel',e=>{roll+=e.deltaMode?e.deltaY*40:e.deltaY;while(Math.abs(roll)>=100){put('w '+(roll>0?1:-1));roll-=roll>0?100:-100}e.preventDefault()},{passive:false});
c.onkeydown=e=>{const k=C[e.code];if(!k)return;e.preventDefault();if(e.repeat)return;keys.add(k);put('k '+k+' 1');if(k==92||k==93||k==94||k==58||e.code=='Backquote'&&/Zenkaku|Hankaku|Process/.test(e.key)){keys.delete(k);put('k '+k+' 0')}};
c.onkeyup=e=>{const k=C[e.code];if(!k)return;e.preventDefault();if(keys.delete(k))put('k '+k+' 0');if(!keys.size&&!held)put('r')};
function free(){keys.clear();held=0;put('r')}c.onblur=free;addEventListener('blur',free);document.addEventListener('visibilitychange',()=>{if(document.hidden)free()});
document.getElementById('f').onclick=async()=>{await document.getElementById('w').requestFullscreen();try{await navigator.keyboard.lock()}catch(e){}c.focus()};
document.querySelectorAll('[data-k]').forEach(b=>b.onclick=()=>{const k=b.dataset.k.split(' ');k.forEach(x=>q.push('k '+x+' 1'));k.reverse().forEach(x=>q.push('k '+x+' 0'));go();c.focus()});c.focus();
</script></html>";
}
