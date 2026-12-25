# hot.ps1 T0 SECONDS SEED NAME "VAR=val .." : one run from temperature T0 that keeps its stages in
# snap\NAME_*.pl. It runs gm6\gstasa.exe, a copy of what gmmake.ps1 builds as gm\gstasa.exe
. "$PSScriptRoot\..\lib\env.ps1"
Set-Location $s
$T = $args[0]
$sec = $args[1]
$seed = $args[2]
$n = $args[3]
$set = 'TGT=8 GAP=3 DEC=1 XM=4 RM=1.5 WM=1 SLK=100 WMAX=1000 LW=128 BS=3'
$set = "$set SEED=$seed SNAP=snap\$n $($args[4])" -split ' ' | Where-Object { $_ }

& "$PSScriptRoot\gturn.ps1" {
    foreach ($z in $set) {
        $a, $b = $z -split '=', 2
        Set-Item "env:$a" $b
    }
    & .\gm6\gstasa.exe gsta_w "w3d\$n.pl" $sec $T 0.15 8 64 12 1 w3d\casc > "snap\$n.txt"
}
foreach ($z in $set) {
    Remove-Item "env:$(($z -split '=')[0])" -ErrorAction SilentlyContinue
}

"$n T0=$T : $(Get-Content "snap\$n.txt" | Select-String 'judge gpu-timing')"
Get-Content "snap\$n.txt" | Select-String '% T' | Select-Object -First 30 |
    Where-Object { $_.Line -match '^(5|25|50|75|95)%' } |
    ForEach-Object { $_.Line.Substring(0, [Math]::Min(105, $_.Line.Length)) }
