// SPDX-License-Identifier: MIT
// gjs in the guest: tg.run=gjs,-m,/h/gjs.js. The language, GLib and D-Bus, everything that gnome-shell imports at its start, a window of GTK 4 that is really drawn
import GLib from 'gi://GLib'; import Gio from 'gi://Gio'; import GObject from 'gi://GObject'; import gi from 'gi'; import System from 'system'; import Cairo from 'cairo';
let bad = 0, n = 0; const ok = (what, x) => { n++; if (!x) { bad++; print(`WRONG: ${what}`); } }, t0 = GLib.get_monotonic_time();
print(`gjs ${System.version}, ${(t0 / 1e6).toFixed(2)} s after the start`);
ok('big numbers', 2n ** 100n === 1267650600228229401496703205376n); ok('regular expression', 'GNOME auf rv32'.replace(/(?<a>\w+)$/u, '<$<a>>') === 'GNOME auf <rv32>'); ok('sort', [3, 1, 2].toSorted().join() === '1,2,3'); ok('double', 0.1 + 0.2 === 0.30000000000000004 && Math.fround(1 / 3) === 0.3333333432674408);
let s = 0; for (let i = 0; i < 3e5; i++) s = (s * 31 + i) >>> 0; let e = 0; for (let i = 0n; i < 3000n; i++) e = Number((BigInt(e) * 31n + i) & 0xffffffffn); ok('loop', s > 0 && e > 0);
const A = GObject.registerClass({ GTypeName: 'TgA', Properties: { 'big': GObject.ParamSpec.int64('big', '', '', GObject.ParamFlags.READWRITE, -(2 ** 53), 2 ** 53 - 1, 0) }, Signals: { 'hello': { param_types: [GObject.TYPE_DOUBLE, GObject.TYPE_STRING] } } }, class A extends GObject.Object {});
const a = new A({ big: 2 ** 40 + 5 }); ok('64-bit property', a.big === 2 ** 40 + 5); let got; a.connect('hello', (_, x, y) => { got = [x, y]; }); a.emit('hello', 1.5, 'x'); ok('signal', got?.[0] === 1.5 && got[1] === 'x');
const v = new GLib.Variant('(xtdas)', [-5, 2 ** 45, 0.25, ['a', 'b']]).deepUnpack(); ok('variant', v[0] === -5 && v[1] === 2 ** 45 && v[2] === 0.25 && v[3][1] === 'b');
Gio._promisify(Gio.File.prototype, 'load_contents_async'); const [c] = await Gio.File.new_for_path('/proc/cpuinfo').load_contents_async(null); ok('file', new TextDecoder().decode(c).includes('rv32')); 
await new Promise(r => { const t = GLib.get_monotonic_time(); GLib.timeout_add(GLib.PRIORITY_DEFAULT, 50, () => { ok('timer', GLib.get_monotonic_time() - t >= 49000); r(); return GLib.SOURCE_REMOVE; }); });
const ids = Gio.DBus.session.call_sync('org.freedesktop.DBus', '/org/freedesktop/DBus', 'org.freedesktop.DBus', 'GetId', null, new GLib.VariantType('(s)'), 0, 5000, null); ok('D-Bus', ids.deepUnpack()[0].length === 32);
const cs = new Cairo.ImageSurface(Cairo.Format.ARGB32, 64, 64), cr = new Cairo.Context(cs); cr.setSourceRGBA(1, 0, 0, 1); cr.paint(); ok('cairo', cr.status?.() ?? true); cr.$dispose();
for (const [m, w] of Object.entries({ AccountsService: '1.0', Atk: '1.0', Atspi: '2.0', Gcr: '4', Gdk: '4.0', Gdm: '1.0', Geoclue: '2.0', GioUnix: '2.0', GDesktopEnums: '3.0', GdkPixbuf: '2.0', GnomeBG: '4.0', GnomeQR: '4.0', GnomeDesktop: '4.0', Graphene: '1.0', GUdev: '1.0', GWeather: '4.0', IBus: '1.0', Pango: '1.0', Polkit: '1.0', PolkitAgent: '1.0', Rsvg: '2.0', Soup: '3.0', UPowerGlib: '1.0', Gtk: '4.0', Adw: '1' })) { try { gi.require(m, w); ok(m, true); } catch (x) { ok(`${m}: ${x.message}`, false); } }
try {
  const Rsvg = gi.require('Rsvg', '2.0'), h = Rsvg.Handle.new_from_data(new TextEncoder().encode('<svg xmlns="http://www.w3.org/2000/svg" width="32" height="32"><circle cx="16" cy="16" r="12" fill="#00ff00"/></svg>')); const p = h.get_pixbuf(), b = p.get_pixels(), k = 16 * p.rowstride + 64; ok('a circle by librsvg', b[k] === 0 && b[k + 1] === 255 && b[k + 3] === 255 && b[3] === 0);
} catch (x) { ok(`librsvg: ${x.message}`, false); }
print(`${n - bad} of ${n} right, ${((GLib.get_monotonic_time() - t0) / 1e6).toFixed(2)} s`);
try {
  const Gtk = gi.require('Gtk', '4.0'), app = new Gtk.Application({ application_id: 'org.tinygpu.Test' });
  app.connect('activate', () => { const w = new Gtk.ApplicationWindow({ application: app, title: 'JavaScript', default_width: 360, default_height: 200 }), b = new Gtk.Box({ orientation: Gtk.Orientation.VERTICAL, spacing: 12, margin_top: 16, margin_start: 16, margin_end: 16 }); b.append(new Gtk.Label({ label: `GTK ${Gtk.get_major_version()}.${Gtk.get_minor_version()} from gjs on rv32` })); b.append(new Gtk.Button({ label: 'A button' })); b.append(new Gtk.ProgressBar({ fraction: .6 })); w.set_child(b); w.present(); w.connect('map', () => print('window mapped')); GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, 15, () => { app.quit(); return false; }); });
  await app.runAsync([]);
} catch (x) { print(`WRONG: GTK: ${x.message}`); }
