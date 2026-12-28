# setup20.ps1 [NETLIST.vg START.db] : unpacks data\, builds the placer work\gp20.exe with the C#
# compiler that is part of Windows, and writes the placer's input work\in\. Without arguments the
# circuit of data\; with them another one, and Gowin's placement table (net.db) of it
# without START.db Gowin places the circuit itself once for it; BOARD: its pads, data\board.cst if not given
param([string]$Netlist, [string]$Start, [string]$Board = "$PSScriptRoot\data\board.cst")
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\lib\env20.ps1"
New-Item -ItemType Directory -Force "$here\work" | Out-Null
Invoke-Linux 'mkdir -p work/pl; (cd data && sha256sum -c --quiet SHA256SUMS)
for f in net.vg start.db delays; do gunzip -c data/$f.gz > work/$f; done
gunzip -c data/f2.pl.gz > work/pl/f2.pl'
if ($Netlist) {
    Copy-Item $Netlist "$here\work\net.vg"
}
Copy-Item $Board "$here\work\board.cst"
# rq_a1: the register files are read at the edge between, half a cycle from one clock to the other, no exceptions
$sdc = Get-Content "$here\data\x.sdc"
Remove-Item "$here\work\half" -ErrorAction SilentlyContinue
$half = 0
if (Select-String -Path "$here\work\net.vg" -Pattern 'rq_a1' -Quiet) {
    $half = 1
    New-Item "$here\work\half" | Out-Null
    $sdc = $sdc | Where-Object { $_ -notmatch '^set_multicycle_path' }
}
[IO.File]::WriteAllLines("$here\work\x.sdc", $sdc)
if ($Start) {
    Copy-Item $Start "$here\work\start.db"
} elseif ($Netlist) {
    $st = "$here\work\st"
    New-Item -ItemType Directory -Force $st | Out-Null
    Copy-Item "$here\work\net.vg", "$here\work\x.sdc" $st
    Copy-Item "$here\work\board.cst" "$st\x.cst"
    (Get-Content "$here\data\run.tcl") -replace 'route_option 2', 'route_option 0' | Set-Content "$st\run.tcl" -Encoding ascii
    $p = Start-Process $gowin 'run.tcl' -WorkingDirectory $st -RedirectStandardOutput "$st\run.log" -RedirectStandardError "$st\run.err" -WindowStyle Hidden -PassThru
    $p.WaitForExit()
    Copy-Item "$st\prj\impl\pnr\net.db" "$here\work\start.db"
}
Invoke-Linux 'python3 gw2a.py ../../x138/place/gpu/place work/src $HALF
python3 export20.py work/net.vg work/start.db work/delays work/in'
$csc = 'C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe'
$sources = 'gstaeng.cs', 'gmsa.cs', 'gmods.cs' | ForEach-Object { "$here\work\src\$_" }
& $csc /nologo /o+ /platform:x64 /unsafe "/out:$here\work\gp20.exe" $sources
if ($LASTEXITCODE) { throw 'the placer did not compile' }
'ready: work\gp20.exe, work\in'
