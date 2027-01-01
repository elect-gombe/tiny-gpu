// tgl.cs: the PC's side of load.c, by FTDI's own library or a TCP port (QEMU). tgl.exe PORT COMMAND ..   PORT: ftdi:BAUD, or tcp:NUMBER
//   sync | load FILE ADDR | sum ADDR LEN | dump ADDR LEN FILE | run ADDR ARG | go KERNEL DTB | wait TEXT SECONDS | type TEXT | listen SECONDS | raw FILE | baud N | bus HZ (the circuit's clock, before fast; 50000000 if it is not given) | serve LOG COMMANDS (every line added to the file COMMANDS is typed)
using System; using System.IO; using System.Text; using System.Threading; using System.Diagnostics; using System.Runtime.InteropServices; using System.Net.Sockets; using System.Collections.Generic;
class T {
 const string L = "ftd2xx.dll";
 [DllImport(L)] static extern uint FT_CreateDeviceInfoList(out uint n); [DllImport(L)] static extern uint FT_GetDeviceInfoDetail(uint i, out uint fl, out uint ty, out uint id, out uint loc, byte[] ser, byte[] desc, out IntPtr h);
 [DllImport(L)] static extern uint FT_Open(int i, out IntPtr h); [DllImport(L)] static extern uint FT_Close(IntPtr h); [DllImport(L)] static extern uint FT_SetBaudRate(IntPtr h, uint b);
 [DllImport(L)] static extern uint FT_SetDataCharacteristics(IntPtr h, byte w, byte s, byte p); [DllImport(L)] static extern uint FT_SetFlowControl(IntPtr h, ushort f, byte a, byte b); [DllImport(L)] static extern uint FT_SetTimeouts(IntPtr h, uint r, uint w);
 [DllImport(L)] static extern uint FT_SetLatencyTimer(IntPtr h, byte ms); [DllImport(L)] static extern uint FT_GetQueueStatus(IntPtr h, out uint n); [DllImport(L)] static extern uint FT_Write(IntPtr h, byte[] b, uint n, out uint g);
 [DllImport(L)] static extern uint FT_Purge(IntPtr h, uint m); [DllImport(L)] static extern uint FT_Read(IntPtr h, byte[] b, uint n, out uint g);
 static double bus = 50e6; static IntPtr h; static NetworkStream net; static Queue<byte> q = new Queue<byte>(); static Stream so = Console.OpenStandardOutput();
 static void Die(string s) { Console.Error.WriteLine("tgl: " + s); Environment.Exit(1); }
 static void Open(string p) { string[] a = p.Split(':'); if (a[0] == "tcp") { net = new TcpClient("127.0.0.1", int.Parse(a[1])).GetStream(); return; }
  uint n; FT_CreateDeviceInfoList(out n); int pick = -1; for (uint i = 0; i < n; i++) { uint f, t, id, lo; IntPtr hh; var s = new byte[16]; var d = new byte[64]; FT_GetDeviceInfoDetail(i, out f, out t, out id, out lo, s, d, out hh); if (Encoding.ASCII.GetString(d).Split('\0')[0].EndsWith("B")) pick = (int)i; }
  if (pick < 0) Die("no serial device"); uint r = FT_Open(pick, out h); if (r != 0) Die("open: " + r); FT_SetBaudRate(h, uint.Parse(a[1])); FT_SetDataCharacteristics(h, 8, 0, 0); FT_SetFlowControl(h, 0, 0, 0); FT_SetTimeouts(h, 200, 60000); FT_SetLatencyTimer(h, 1); FT_Purge(h, 3); }
 static void Put(byte[] b) { if (net != null) { net.Write(b, 0, b.Length); return; } uint g; for (int i = 0; i < b.Length; i += 16384) { int n = Math.Min(16384, b.Length - i); var c = new byte[n]; Array.Copy(b, i, c, 0, n); if (FT_Write(h, c, (uint)n, out g) != 0 || g != n) Die("write"); } }
 static void Fill() { if (net != null) { while (net.DataAvailable) { var b = new byte[65536]; int n = net.Read(b, 0, b.Length); for (int i = 0; i < n; i++) q.Enqueue(b[i]); } return; }
  uint k, g; if (FT_GetQueueStatus(h, out k) != 0) Die("the device is gone"); if (k > 0) { var b = new byte[k]; FT_Read(h, b, k, out g); for (int i = 0; i < g; i++) q.Enqueue(b[i]); } }
 static int Get(double sec) { var w = Stopwatch.StartNew(); for (;;) { if (q.Count > 0) return q.Dequeue(); Fill(); if (q.Count > 0) continue; if (w.Elapsed.TotalSeconds > sec) return -1; Thread.Sleep(0); } }
 static uint Get32(double s) { uint v = 0; for (int i = 0; i < 4; i++) { int c = Get(s); if (c < 0) Die("no answer"); v |= (uint)c << (8 * i); } return v; }
 static byte[] Cmd(char c, params uint[] v) { var m = new MemoryStream(); m.WriteByte((byte)c); foreach (uint x in v) m.Write(BitConverter.GetBytes(x), 0, 4); return m.ToArray(); }
 static uint Sum(byte[] b, int at, int n) { uint s = 0; for (int i = 0; i < n; i++) s = s * 31 + b[at + i]; return s; }
 static uint Num(string s) { return s.StartsWith("0x") ? Convert.ToUInt32(s.Substring(2), 16) : uint.Parse(s); }
 static bool Sync(double sec) { var w = Stopwatch.StartNew(); while (w.Elapsed.TotalSeconds < sec) { Put(Cmd('?')); var s = new StringBuilder(); int c; while ((c = Get(0.15)) >= 0) s.Append((char)c); int i = s.ToString().IndexOf("TGFW"); if (i >= 0) { Console.WriteLine("firmware " + s.ToString().Substring(i)); return true; } } return false; }
 static void Block(byte[] b, int at, int n, uint a) { for (int t = 0; t < 12; t++) { while (Get(0) >= 0) ; var m = new MemoryStream(); var c = Cmd('B', a, (uint)n, ~(a + (uint)n)); m.Write(c, 0, c.Length); m.Write(b, at, n); m.Write(BitConverter.GetBytes(Sum(b, at, n)), 0, 4); Put(m.ToArray()); int r = Get(6); if (r == 'K') return; bad++; Thread.Sleep(150); if (r < 0) Sync(3); } Die("block at " + a.ToString("x") + " does not get there"); }
 static int bad;
 static void Main(string[] a) { Open(a[0]); int bs = 32768; for (int i = 1; i < a.Length; i++) switch (a[i]) {
  case "sync": if (!Sync(10)) Die("the firmware does not answer"); break;
  case "block": bs = int.Parse(a[++i]); break;
  case "bus": bus = double.Parse(a[++i], System.Globalization.CultureInfo.InvariantCulture); break;
  case "fast": { uint os = uint.Parse(a[++i]), dv = uint.Parse(a[++i]); Put(new byte[] { 85, (byte)os, 0, 0, 0, (byte)dv, 0, 0, 0 }); if (Get(1) != 'K') Die("fast: no answer"); FT_SetBaudRate(h, (uint)(bus / os / dv)); Thread.Sleep(20); break; }
  case "copy": Put(Cmd('C', Num(a[i + 1]), Num(a[i + 2]), Num(a[i + 3]))); i += 3; if (Get(10) != 'K') Die("copy: no answer"); break;
  case "back": Put(new byte[] { 0x1d }); Thread.Sleep(2600); if (!Sync(6)) Die("the kernel does not read its console any more"); break;
  case "baud": FT_SetBaudRate(h, uint.Parse(a[++i])); break;
  case "raw": Put(File.ReadAllBytes(a[++i])); break;
  case "load": { var b = File.ReadAllBytes(a[++i]); uint at = Num(a[++i]); bad = 0; var w = Stopwatch.StartNew(); for (int o = 0; o < b.Length; o += bs) Block(b, o, Math.Min(bs, b.Length - o), at + (uint)o); double s = w.Elapsed.TotalSeconds;
    Put(Cmd('S', at, (uint)b.Length)); uint g = Get32(120); if (g != Sum(b, 0, b.Length)) Die("the memory does not have what was sent"); Console.WriteLine("{0}: {1} bytes at {2:x} in {3:0.0} s ({4:0} KB/s), {5} blocks again, the memory's sum is right", Path.GetFileName(a[i - 1]), b.Length, at, s, b.Length / s / 1000, bad); break; }
  case "sum": Put(Cmd('S', Num(a[i + 1]), Num(a[i + 2]))); i += 2; Console.WriteLine("sum {0:x8}", Get32(120)); break;
  case "dump": { int n = (int)Num(a[i + 2]); Put(Cmd('R', Num(a[i + 1]), (uint)n)); var b = new byte[n]; for (int k = 0; k < n; k++) { int c = Get(3); if (c < 0) Die("dump: stopped at " + k); b[k] = (byte)c; } uint g = Get32(3); Console.WriteLine("dump " + (g == Sum(b, 0, n) ? "right" : "WRONG")); File.WriteAllBytes(a[i + 3], b); i += 3; break; }
  case "run": Put(Cmd('J', Num(a[i + 1]), Num(a[i + 2]))); i += 2; Console.WriteLine("value {0:x8}", Get32(300)); break;
  case "go": { uint k = Num(a[++i]), d = Num(a[++i]); Put(Cmd('G', k, d, ~(k + d))); int r = Get(5); if (r != 'K') Die("go: " + r); break; }
  case "type": { var t = Encoding.UTF8.GetBytes(a[++i] + "\n"); for (int j = 0; j < t.Length; j += 16) { int n = Math.Min(16, t.Length - j), g = 0; var b = new byte[n]; Array.Copy(t, j, b, 0, n); Put(b); /* (the console asks for characters only now and then, and the FIFO is small: wait for the echo) */
     var w = Stopwatch.StartNew(); while (g < n && w.Elapsed.TotalSeconds < 2.5) { int c = Get(0.02); if (c >= 0) { so.WriteByte((byte)c); g++; } } } so.Flush(); break; }
  case "listen": case "wait": { string t = a[i] == "wait" ? a[++i] : null; double s = double.Parse(a[++i]); var w = Stopwatch.StartNew(); var o = new StringBuilder(); while (w.Elapsed.TotalSeconds < s) { int c = Get(0.02); if (c < 0) { so.Flush(); continue; } so.WriteByte((byte)c); o.Append((char)c); if (t != null && c == t[t.Length - 1] && o.ToString().EndsWith(t)) break; } so.Flush(); if (t != null && w.Elapsed.TotalSeconds >= s) Die("\n\"" + t + "\" did not come"); break; }
  case "serve": { string log = a[++i], cf = a[++i]; if (!File.Exists(cf)) File.WriteAllText(cf, ""); long at = new FileInfo(cf).Length; using (var f = new FileStream(log, FileMode.Append, FileAccess.Write, FileShare.ReadWrite)) for (;;) { bool any = false; int c; while ((c = Get(0)) >= 0) { f.WriteByte((byte)c); any = true; } if (any) f.Flush();
     long n = new FileInfo(cf).Length; if (n > at) using (var r = new FileStream(cf, FileMode.Open, FileAccess.Read, FileShare.ReadWrite)) { r.Seek(at, SeekOrigin.Begin); var b = new byte[n - at]; int g = r.Read(b, 0, b.Length); at += g; foreach (byte x in b) { Put(new byte[] { x }); Thread.Sleep(2); if (x == 10) { if (Encoding.ASCII.GetString(b).StartsWith("~quit")) return; Thread.Sleep(50); } } } if (!any) Thread.Sleep(10); } }
  default: Die("what is " + a[i] + "?"); break; }
  if (h != IntPtr.Zero) FT_Close(h); } }
