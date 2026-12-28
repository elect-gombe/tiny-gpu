# place20.ps1 T0 SECONDS SEED NAME ["VAR=value .."] : one cooling on the GPU from temperature T0 ->
# work\pl\NAME.pl, its log work\pl\NAME.txt. data\f2 was made with 6 40 5 and older settings
# HT: exchanges of block RAMs and multipliers a turn (with 300 a multiplier stays where it began);
# WMAX, RATE: the most a late connection weighs, and how fast
# SOFT: how early a filling tile starts to cost (write the decimal point); TGT GAP: slack in ns
# that is aimed at; XM, XN: more of it (ns) from clk_gpu to clk_ser and back; INIT=work\pl\X.pl: start from there
param([double]$T0, [int]$Seconds, [int]$Seed, [string]$Name, [string]$More = '', [double]$End = 0.15)
. "$PSScriptRoot\lib\env20.ps1"
Set-Location $here
$cross = if ($half) { 'XM=0.5 XN=2.2' } else { 'XM=0.3' }
$ci = [Globalization.CultureInfo]::InvariantCulture
$set = "STAT=work\in\eng TGT=8 GAP=3 DEC=1 $cross RM=0.3 RATE=0.05 WM=1 SLK=100 WMAX=100 HT=3000 LW=128 " +
    "BS=3 MF=0.3 SOFT=4.0 SEED=$Seed SNAP=work\pl\$Name $More"
$set = $set -split ' ' | Where-Object { $_ }
foreach ($z in $set) {
    $a, $b = $z -split '=', 2
    Set-Item "env:$a" $b
}
$log = "work\pl\$Name.txt"
& .\work\gp20.exe work\in "work\pl\$Name.pl" $Seconds $T0.ToString($ci) $End.ToString($ci) 8 64 12 1 work\in\casc > $log
$code = $LASTEXITCODE
foreach ($z in $set) {
    Remove-Item "env:$(($z -split '=')[0])" -ErrorAction SilentlyContinue
}
"$Name T0=$T0 $More : $(Get-Content $log | Select-String 'judge gpu')"
Get-Content $log | Where-Object { $_ -match '^(5|25|50|75|95)%|^rounds|cannot|rror' } |
    ForEach-Object { '   ' + $_.Substring(0, [Math]::Min(170, $_.Length)) }
if ($code) { throw "the placer ended with $code" }
