# setup20.ps1 [NETLIST.vg START.db] : unpacks data\, builds the placer work\gp20.exe with the C#
# compiler that is part of Windows, and writes the placer's input work\in\. Without arguments the
# circuit of data\; with them another one, and Gowin's placement table (net.db) of it
param([string]$Netlist, [string]$Start)
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\lib\env20.ps1"
New-Item -ItemType Directory -Force "$here\work" | Out-Null
Invoke-Linux 'mkdir -p work/pl; (cd data && sha256sum -c --quiet SHA256SUMS)
for f in net.vg start.db delays; do gunzip -c data/$f.gz > work/$f; done
gunzip -c data/f2.pl.gz > work/pl/f2.pl'
if ($Netlist) {
    if (Select-String -Path $Netlist -Pattern 'rq_a1' -Quiet) {
        throw 'this circuit reads its register files half a cycle later: place20.ps1 and data\x.sdc do not know that, use mac20.sh (README.md)'
    }
    Copy-Item $Netlist "$here\work\net.vg"
    Copy-Item $Start "$here\work\start.db"
}
Invoke-Linux 'python3 gw2a.py ../../x138/place/gpu/place work/src
python3 export20.py work/net.vg work/start.db work/delays work/in'
$csc = 'C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe'
$sources = 'gstaeng.cs', 'gmsa.cs', 'gmods.cs' | ForEach-Object { "$here\work\src\$_" }
& $csc /nologo /o+ /platform:x64 /unsafe "/out:$here\work\gp20.exe" $sources
if ($LASTEXITCODE) { throw 'the placer did not compile' }
'ready: work\gp20.exe, work\in'
