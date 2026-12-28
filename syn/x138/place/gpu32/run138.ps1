# run138.ps1 EXE IN OUT [INIT] [T0] [SECONDS] [SEED] [WMAX] : one placement of the 32-thread circuit on the GPU
# IN: the folder export138.py wrote; OUT: the placement it writes (.pl); INIT: an earlier OUT to go on from
param([string]$Exe,[string]$In,[string]$Out,[string]$Init,[double]$T0=12,[int]$Seconds=280,[int]$Seed=72,[int]$Wmax=120)
$env:STAT="$In\eng"; $env:TGT=8; $env:GAP=3; $env:DEC=1; $env:XM=0; $env:RM=0; $env:WM=1; $env:SLK=100; $env:LW=128; $env:BS=3; $env:MF=0.3
if($Init){ $env:INIT=$Init; $env:RATE=0.05 } else { Remove-Item env:INIT,env:RATE -ErrorAction Ignore }
$env:SEED=$Seed; $env:WMAX=$Wmax; $env:SNAP=$Out -replace '\.pl$',''
$ci=[Globalization.CultureInfo]::InvariantCulture
& $Exe $In $Out $Seconds $T0.ToString($ci) 0.15 8 64 12 1 "$In\casc"
exit $LASTEXITCODE
