# mkfs.ps1 RUN NAME SECONDS "SEEDS" : Gowin's run gw\RUN (placement fixed by us) -> our routing on
# it, moves only where the file can be written -> best one checked, written as .fs, checked again
param(
    [string]$Run,
    [string]$Name,
    [int]$Sec = 90,
    [string]$Seeds = '1 2 3 4 5 6',
    [switch]$Ready
)
. "$PSScriptRoot\..\lib\env.ps1"
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$cut = { $_.Substring(0, [Math]::Min(330, $_.Length)) }

if (-not $Ready) {
    "== prepare"
    $own = "~/oss/rt/own_$Run.txt"
    $commands = @(
        "cd $wslRoot"
        "[ -s ~/oss/rt/g_$Run.pickle ] || bash timing/gwown.sh $Run 60 > $own 2>&1"
        "tail -3 $own | cut -c1-250"
        "bash route/own1.sh $Run $Name"
        "python3 route/row1.py rt/$Name.block"
        "bash route/rtx2.sh $Name"
        "ls -la rt/$Name.net rt/$Name.block rt/$Name.crit0 rt/$Name.tim rt/$Name.mv"
    )
    wsl.exe -d Ubuntu-24.04 -- bash -c ($commands -join '; ') | ForEach-Object $cut
}

"== $(Get-Date -Format HH:mm:ss) route"
$r = wsl.exe -d Ubuntu -- bash $wslRoot/route/r3m.sh $Name "$Seeds" $Sec
$r | ForEach-Object { $_.Substring(0, [Math]::Min(200, $_.Length)) }
$good = "^$Name seed \d+: gpu.*shared 0, sinks not reached 0"
$g = @($r | Where-Object { $_ -match $good })
if (-not $g.Count) {
    'no clean routing'
    exit 1
}
$k = [regex]::Match($g[0], 'seed (\d+)').Groups[1].Value

"== $(Get-Date -Format HH:mm:ss) best seed $k"
$best = "m_${Name}_$k"
$in = "rt/${Name}s_in.route"
$commands = @(
    "cp ~/place16t/work/rt/$best.route $wslRoot/$in"
    "bash $wslRoot/route/v2.sh $best"
)
wsl.exe -d Ubuntu -- bash -c ($commands -join '; ') | ForEach-Object $cut
$commands = @(
    "cd $wslRoot"
    "bash bitstream/fsmprep.sh $Run $Name ${Name}s $best $in"
    "bash bitstream/fsall.sh $Run ${Name}s ${Name}s_0 sim"
)
wsl.exe -d Ubuntu-24.04 -- bash -c ($commands -join '; ') | ForEach-Object $cut
"== $(Get-Date -Format HH:mm:ss) done"
