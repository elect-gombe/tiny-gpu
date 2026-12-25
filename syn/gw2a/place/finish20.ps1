# finish20.ps1 NAME.. : slots for work\pl\NAME.pl, the timing after it, and a Gowin project in
# work\run\NAME
# $env:REFINE: seconds for moving late groups after that (60 when not set; 0: not at all)
. "$PSScriptRoot\lib\env20.ps1"
foreach ($n in $args) {
    "== $n"
    Invoke-Linux "R=work/run/$n; mkdir -p `$R
REFINE='$env:REFINE' python3 slots20.py work/net.vg work/in work/pl/$n.pl work/pl/$n.l.pl `$R/x.cst data/board.cst
cp work/net.vg data/x.sdc data/run.tcl `$R/
python3 check20.py work/net.vg work/in/dt work/pl/$n.l.pl"
}
