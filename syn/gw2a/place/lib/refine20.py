"""refine20.py: after every tile works out, the groups on late connections move or swap (small ones
only, and every tile keeps working out)."""

import collections
import time

from graph20 import PERIOD, Timing

GOAL, CROSS = 4.5, 2.0  # slack aimed at, and so much more for gpu -> ser


def connection_slacks(T):
    need = {'gpu': {}, 'ser': {}}
    con = {}

    def note(n, i, s):
        con[n, i] = min(con.get((n, i), 99.0), s)

    for s, c, e, n, i, _ in T.end_slacks():
        if c == 'gpu' and e == 'ser':
            s -= CROSS
        need[c][n] = min(need[c].get(n, 99), s + T.at[c][n])
        note(n, i, s)
    for n in reversed(T.nodes):
        i = T.g.drv[n][0]
        for c, R in need.items():
            if n in R and n in T.at[c]:
                for a, w in T.use.get(n, ()):
                    if a in T.at[c]:
                        R[a] = min(R.get(a, 99), R[n] - w)
                        note(a, i, R[n] - w - T.at[c][a])
    return con


def refine(g, P, dt, groups, small, tile, gy, gx, works, is_clb, seconds):
    """P: places of all cells, changed here with tile, gy and gx. A group moves when the least slack
    of the ways through it grows; what it changes places with stays above the worst. Groups that are
    wired to one that moved wait a round, and a round that made the worst slack worse is undone."""
    of = {i: k for k, m in enumerate(groups) for i in m}
    end = time.time() + seconds
    moved = rounds = stale = 0
    batch, best, hold = 40, None, {}
    while True:
        T = Timing(g, P, dt)
        worst = collections.defaultdict(lambda: 99.0)
        margin = []
        for s, c, e, *_ in T.end_slacks():
            worst[c, e] = min(worst[c, e], s)
            margin.append(s - (CROSS if (c, e) == ('gpu', 'ser') else 0))
        margin.sort()
        score = (round(margin[0], 3), sum(margin[:300]))
        state = {'%s->%s' % k: round(v, 2) for k, v in sorted(worst.items())}
        if rounds % 20 == 0:
            print('   refine', rounds, 'moved', moved, 'at once', batch, state, flush=True)
        if best is None or score > best[0]:
            best = (score, list(P), {t: set(v) for t, v in tile.items()}, list(gy), list(gx), state)
            con = connection_slacks(T)
            batch = min(80, batch + 4)
            stale = 0
        else:  # undone, and those that moved wait for a while
            for k in went:
                hold[k] = rounds + 6
            P[:], gy[:], gx[:] = best[1], best[3], best[4]
            tile.clear()
            tile.update({t: set(v) for t, v in best[2].items()})
            batch = max(1, batch // 2)
            stale += 1
        if time.time() > end or stale > 25 or best[0][0] > GOAL:
            break
        rounds += 1
        low = min(con.values())
        into, outof = collections.defaultdict(list), collections.defaultdict(list)
        slack = {}
        for (n, i), s in con.items():
            d = g.drv[n][0]
            a, b = of.get(d), of.get(i)
            if a is not None and a == b:
                continue
            w = dt[abs(P[d][0] - P[i][0]) * 184 + abs(P[d][1] - P[i][1])]
            if a is not None:
                outof[a].append((i, s, w))
                slack[a] = min(slack.get(a, 99.0), s)
            if b is not None:
                into[b].append((d, s, w))
                slack[b] = min(slack.get(b, 99.0), s)

        def after(k, t):
            """least slack of the ways through group k when it is at t"""

            def side(v):
                r = []
                for j, s, w in v:
                    q = P[j]
                    r.append((s, dt[abs(t[0] - q[0]) * 184 + abs(t[1] - q[1])] - w))
                return r

            a, b = side(into[k]), side(outof[k])
            r = min([s - x for s, x in a + b])
            if a and b and r > low - 1:
                b.sort(key=lambda q: -q[1])
                for s, x in a:
                    for z, y in b:
                        if s - x - y >= r:
                            break
                        r = min(r, max(s, z) - x - y)
            return r

        def go(k, t):
            for i in groups[k]:
                P[i] = t
            gy[k], gx[k] = t
            went.append(k)
            near.add(k)
            near.update(of.get(j) for j, _, _ in into[k] + outof[k])

        went, near = [], set()
        late = min(GOAL, low + 0.8)
        order = [k for k in slack if small(k) and slack[k] < late and hold.get(k, 0) <= rounds]
        for k in sorted(order, key=slack.get):
            if len(went) >= batch:
                break
            if k in near:
                continue
            t0 = (gy[k], gx[k])
            s0 = slack[k]
            far_end = min(into[k] + outof[k], key=lambda q: q[1])[0]
            tries = {
                (y + dy, x + dx)
                for y, x in (t0, tuple(P[far_end]))
                for dy in range(-4, 5)
                for dx in range(-5, 6)
            }
            tries = [(after(k, t), t) for t in tries if t != t0 and is_clb(*t)]
            tries.sort(reverse=True)
            for s, t in tries[:16]:
                if s < s0 + 0.04:
                    break
                rest = list(tile[t])
                if works(rest + [(k, 0)]):
                    tile[t0].discard((k, 0))
                    tile[t].add((k, 0))
                    go(k, t)
                    break
                here = [z for z in tile[t0] if z[0] != k]
                others = [
                    z
                    for z in rest
                    if small(z[0]) and z[0] not in near and slack.get(z[0], 99.0) > low + 1
                ]
                done = False
                for z in sorted(others, key=lambda z: -slack.get(z[0], 99.0))[:5]:
                    u = z[0]
                    if (into[u] or outof[u]) and after(u, t0) < low + 1:
                        continue
                    if works([q for q in rest if q != z] + [(k, 0)]) and works(here + [z]):
                        tile[t].discard(z)
                        tile[t0].discard((k, 0))
                        tile[t].add((k, 0))
                        tile[t0].add(z)
                        go(k, t)
                        go(u, t0)
                        done = True
                        break
                if done:
                    break
        moved += len(went)
        if not went:
            stale += 5
            hold.clear()
            if stale > 25:
                break
    P[:], gy[:], gx[:] = best[1], best[3], best[4]
    tile.clear()
    tile.update(best[2])
    print('refined in', rounds, 'rounds:', best[5])
