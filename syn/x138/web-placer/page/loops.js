// loops.js : placement runs driven from the page's console (open ?data=f8l, whose second list entry holds the ranges kept for the DDR3 controller). LOOSE: three steps from hot to cold; NEAR: steps of one's own, with measured extra times. One at a time on the GPU
export async function start(shut) {
  const wait = (ms) => new Promise((r) => setTimeout(r, ms)), get = (u) => fetch(u, { cache: 'no-store' });
  const mk = async (data, ver) => {
    const k = { log: [], res: [], saved: [], shut }, w = k.w = new Worker('engine.js?' + ver, { type: 'module' });
    w.onmessage = ({ data }) => { if (data.type === 'round') { k.f = data.f; k.best = data.best; } else if (data.type === 'done') k.done = data; else if (data.type === 'ready') k.ready = data; else if (data.type === 'error') k.err = data.text; };
    w.postMessage({ type: 'load', base: new URL('data/' + data + '/', location.href).href, period: 12.5 }); while (!k.ready && !k.err) await wait(300); if (k.err) throw k.err;
    k.one = async (pos, o, name, hotName) => {
      const hot = await (await get('/results/' + hotName + '.json')).json(); k.done = null;
      w.postMessage({ type: 'run', pos: pos.slice(), o: { pins: [40, 41, 42, 43], shut: k.shut, hot, wide: [100, 400, 1.0], goal: 'timing', period: 12.5, parts: 255, T1: 0.05, calm: true, ...o } });
      while (!k.done && !k.err) await wait(200); if (k.err) throw k.err; const m = k.done.m, p = k.done.pos; k.res.push(p);
      k.log.push([name, hotName, m.mhz.toFixed(1), 'late ' + m.late, 'over ' + m.over.toFixed(0), 'peak ' + m.peak.toFixed(2), 'sum ' + m.sum.toFixed(0), 'bad ' + k.done.bad.length].join(' | '));
      const r = await fetch('/results/' + name + '.place', { method: 'PUT', headers: { 'X-Gpu-Place': '1' }, body: new Uint8Array(p.buffer, p.byteOffset, p.byteLength) }); k.saved.push(r.status); if (!r.ok) k.log.push('NOT SAVED ' + name + ' (' + r.status + ': the name is taken?), it is in k.res[' + (k.res.length - 1) + ']'); return p;
    }; return k;
  };
  const NEAR = globalThis.NEAR = (tag, data, from, steps, ver, hot, more) => {
    const y = globalThis[tag] = { state: 'running' };
    y.all = (async () => { while (globalThis.GPUbusy) await wait(500); globalThis.GPUbusy = tag; for (const [n] of steps) if ((await get('/results/' + n + '.place')).ok) throw Error('the name ' + n + ' is taken'); let p = new Uint32Array(await (await get('/results/' + from + '.place')).arrayBuffer()); const m = more ? await (await get('/results/' + more + '.json')).json() : undefined; if (m?.some((q) => q.length !== 3 || q.some((v) => !Number.isFinite(v)))) throw Error('every line of ' + more + ' needs wire, ns, length'); const k = y.k = await mk(data, ver); for (const [name, o] of steps) p = await k.one(p, m ? { ...o, more: m } : o, name, hot); k.w.terminate(); y.state = 'done'; })()
      .catch((e) => { y.err = String(e?.message ?? e); y.state = 'failed'; }).finally(() => { globalThis.GPUbusy = null; });
  };
  // SOFT: for a placement that is already cold and has many paths that are only late with their margins: little heat, short turns, the plain pull. (With the pull for bad starts, kt 160, the wires grew by 7 % and nothing was ever kept.)
  globalThis.SOFT = (seconds, T0, radius, calmRoom, period, tw, turn, more = {}) => ({ pins: [44, 45, 46, 47], seconds, T0, radius, calmRoom, period, turn, tune: { tw, far: null, kh: 160, kt: 20, ...more } });
  globalThis.LOOSE = (tag, data, from, names, ver, hot, rooms, pers, secs) => { const T = [[8, 30], [4, 16], [2, 10]]; NEAR(tag, data, from, names.map((n, i) => [n, { seconds: secs[i], T0: T[i][0], radius: T[i][1], calmRoom: rooms[i], period: pers[i] }]), ver, hot); };
}
