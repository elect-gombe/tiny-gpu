# The loop around the web placer (138K)

`page/` is the placer that runs in the browser (WebGPU, `python serve.py`, http://127.0.0.1:8790/). `loop/` is what stands around it: a netlist is taken in, placed on the page, routed by Gowin, measured, and what was measured goes into the next placement.

Not in here, on purpose: netlists, placements, bitstreams, and the list of places of the DDR3 controller (an encrypted block; its rules are made from Gowin's own timing reports with `addrules.py` / `addrest.py`). Paths are written as `C:/fpga/...`: change them to your own.

| step | scripts |
|---|---|
| take a new netlist in, carry an older placement over by connections (the numbers of generated cells shift) | `match.py`, `prep.sh`, `sitefix.mjs`, `dspfix.mjs` |
| place from nothing | `fresh.sh`, `scratch.py`, `demand.py`, `pairup.py` |
| look at a placement | `crowd.mjs` (too full?), `dens.mjs` (where), `inblock.mjs` (with what), `far.mjs`, `slowlist.mjs`, `between.mjs` |
| tell the placer what to expect | `margin.mjs`, `more.mjs`, `hotmap.mjs`, `prehot.mjs` |
| set what must sit at one place, then route | `intfix3.sh`, `rvofix.sh`, `placed2.sh`, `lapb.sh`, `slot.sh` (two Gowin runs at most) |
| judge a routed run | `atclk.py`, `groups.py`, `dspcheck.py`, `recur.py`, `unruled.py` (controller cells gone astray) |

What was learnt: for 80 MHz the crowding says more than the estimated speed. The same circuit routed from two placements: 866 tiles over the limit gave 74.0 MHz, 573 gave 78.4 MHz, although the first had the better estimate.
