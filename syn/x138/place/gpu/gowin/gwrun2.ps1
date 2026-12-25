# gwrun2.ps1 DIR [MINUTES] [OPTIONS] : Gowin place and route of net.vg with x.cst in Dir; stops
# before the long routing if a register is shut off
param([string]$Dir, [int]$LimitMin = 150, [string[]]$Opt = @())
. "$PSScriptRoot\..\lib\env.ps1"
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$p = $Dir.Replace('\', '/')
$enc = New-Object Text.UTF8Encoding($false)
$l = @(
    "create_project -name prj -dir $p -pn GW5AST-LV138PG484AC1/I0 -device_version C -force"
    "add_file -type netlist $p/net.vg"
    "add_file -type cst $p/x.cst"
    "add_file -type sdc $p/x138.sdc"
    'set_option -output_base_name prj'
    'set_option -timing_driven 1'
    'set_option -place_option 1'
    'set_option -route_option 1'
)
$l += $Opt
$l += 'run pnr'
[IO.File]::WriteAllText("$Dir\run.tcl", ($l -join "`n") + "`n", $enc)

$wslDir = '/mnt/c/' + $p.Substring(3)
$sw = [Diagnostics.Stopwatch]::StartNew()
$start = @{
    FilePath               = 'C:\Gowin\Gowin_V1.9.12.04_x64\IDE\bin\gw_sh.exe'
    ArgumentList           = "`"$Dir\run.tcl`""
    WorkingDirectory       = $Dir
    RedirectStandardOutput = "$Dir\out.log"
    RedirectStandardError  = "$Dir\err.log"
    WindowStyle            = 'Hidden'
}
$j = Start-Process @start -PassThru
$null = $j.Handle
[IO.File]::WriteAllText("$Dir\pid", "$($j.Id)")

$seen = $false
[long]$max = 0
while (-not $j.HasExited) {
    Start-Sleep 5
    $j.Refresh()
    if (-not $j.HasExited) { $max = [Math]::Max($max, $j.WorkingSet64) }
    if ($sw.Elapsed.TotalMinutes -gt $LimitMin) {
        'time is up'
        Stop-Process -Id $j.Id -Force
        break
    }
    if (-not $seen -and (Select-String -Path "$Dir\out.log" -Pattern 'Placement Phase 3' -Quiet)) {
        $seen = $true
        "placed after $([int]$sw.Elapsed.TotalSeconds) s"
        Start-Sleep 5
        $r = wsl.exe -d Ubuntu -- bash $wslRoot/gowin/gwcheck.sh $wslDir
        $r
        $r | Out-File "$Dir\placed.txt" -Encoding utf8
        if (-not ($r -match '^exit 0')) {
            'placement not good: stopped before the routing'
            if (-not $j.HasExited) { Stop-Process -Id $j.Id -Force }
            break
        }
    }
}
"end after $([int]$sw.Elapsed.TotalSeconds) s, memory $([int]($max/1MB)) MB"

# the messages, one example of each kind
Get-Content "$Dir\out.log" | Where-Object { $_ -match 'ERROR|WARN|%|unrouted|not routed' } |
    Group-Object { $_.Substring(0, [Math]::Min(14, $_.Length)) } | Select-Object -Last 25 |
    ForEach-Object {
        $g = $_.Group[0]
        "$($_.Count) x $($g.Substring(0, [Math]::Min(230, $g.Length)))"
    }
