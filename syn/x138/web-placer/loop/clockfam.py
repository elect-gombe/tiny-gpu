# the one rule for copying a register: everything that reaches it comes from its own clock; clk_g, its double clk2x and the CPU's bus outputs (timed against clk_g in Gowin's report) count as one
import re
GPU=re.compile(r'^(\??clk_g|clk2x)$'); CPU=re.compile(r'^\?(haddr|paddr|pwdata|penable|pwrite|psel|htrans|hsize|hwrite)$')
def own(k): return all(GPU.match(x) or CPU.match(x) for x in k[1]) if GPU.match(k[0]) else all(x==k[0] for x in k[1])
def foreign(k): return [x for x in k[1] if not (GPU.match(x) or CPU.match(x))] if GPU.match(k[0]) else [k[0]+'<-'+x for x in k[1] if x!=k[0]]
