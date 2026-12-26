"""Copies the sources into DIR in the form Gowin's synthesis wants: RAM styles as its own attributes, the top's parameter
defaults replaced (its tool has no parameter override). Usage: rtl_src.py DIR NAME=VALUE ...  Prints the files."""
import glob, os, re, sys
out = sys.argv[1]
par = dict(a.split('=') for a in sys.argv[2:])
os.makedirs(out, exist_ok=True)
STY = {'ram_style = "block"': 'syn_ramstyle="block_ram"', 'ram_style = "distributed"': 'syn_ramstyle="distributed_ram"',
       'rom_style = "block"': 'syn_romstyle="block_rom"'}
for f in sorted(glob.glob('src/*.sv')) + ['syn/host/' + n + '.sv' for n in ('spi_host', 'dmem_sd', 'band_host_system', 'fpga_band_host')]:
    t = open(f).read()
    def conv(m):
        a = next((g for s, g in STY.items() if re.search(r'\b' + re.escape(s), m[1])), None)
        if a is None and 'no_rw_check' in m[1]: a = 'syn_ramstyle="no_rw_check"'
        return m[0] if a is None else '%s /* synthesis %s */;' % (m[2], a)
    t = re.sub(r'\(\*([^*]*)\*\)\s*([^;]*?\]);', conv, t)
    # a port that reads and writes one address: this chip has no read-first mode, and nobody uses a write cycle's read
    # (Yosys's builds already rely on that: no_rw_check)
    t = re.sub(r'(if \([^\n]*\) (\w+\[\w+\]) <= [^\n]*;\n\s*)(\w+ <= \2;)', r'\1else \3', t)
    # arrays over the lanes are registers, never a RAM
    def lanes(m):
        return '\n'.join('%s%s%s /* synthesis syn_ramstyle="registers" */;' % (m[1], m[2], d.strip()) for d in m[3].split(','))
    t = re.sub(r'(?m)^( *)(reg \[[^\]]*\] )((?:\w+ \[T-1:0\](?:, )?)+);', lanes, t)
    if f.endswith(('ram_be2.sv', 'frcp_tab.sv', 'tmds_tab.sv')): t = '`define TG_GOWIN\n' + t
    if f.endswith('fpga_band_host.sv'):
        for k, v in par.items():
            t, n = re.subn(r'(parameter %s = )\d+' % k, r'\g<1>' + v, t)
            assert n == 1, k
    p = os.path.join(out, os.path.basename(f))
    open(p, 'w').write(t)
    print(p)
