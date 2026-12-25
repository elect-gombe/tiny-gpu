# cyc.ps1 PREFIX START.pl ITS_ESTIMATE SECONDS "PEAKS" MF : up and down with the temperature; every
# turn starts from the best placement so far, a worse one is dropped -> cyc.txt
param([string]$P, [string]$Start, [double]$Est, [int]$Sec, [string]$Peaks, [string]$MF = '0.3')
. "$PSScriptRoot\..\lib\env.ps1"
$ci = [Globalization.CultureInfo]::InvariantCulture
$num = '(-?[\d.]+)'
$best = $Start
$b = $Est
$i = 0
foreach ($T in $Peaks -split ' ') {
    $i++
    $n = "$($P)_$i"
    $o = & "$PSScriptRoot\hot.ps1" $T $Sec $i $n "MF=$MF INIT=$best" | Select-Object -First 1
    if ($o -notmatch "gpu-timing: gpu $num rf $num to rf $num to gpu $num") {
        "$n failed: $o"
        continue
    }
    $g = [double]::Parse($Matches[1], $ci)
    $rf = [double]::Parse($Matches[2], $ci)
    $ok = $g -gt $b
    $from = [IO.Path]::GetFileNameWithoutExtension($best)
    $verdict = if ($ok) { 'better, taken' } else { 'dropped' }
    $l = "$(Get-Date -Format HH:mm:ss) $n peak $T from $from ($b): estimate $g rf $rf -> $verdict"
    $l
    Add-Content "$s\cyc.txt" $l -Encoding utf8
    if ($ok) {
        $best = "w3d\$n.pl"
        $b = $g
    }
}
"best $best $b"
