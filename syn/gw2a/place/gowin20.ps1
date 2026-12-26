# gowin20.ps1 MINUTES NAME.. : Gowin's place and route of work\run\NAME, side by side, each stopped
# at the limit; then the summary
. "$PSScriptRoot\lib\env20.ps1"
$limit = [double]$args[0]
$names = @($args | Select-Object -Skip 1)
$runs = @{}
foreach ($n in $names) {
    $dir = "$here\work\run\$n"
    $start = @{
        FilePath               = $gowin
        ArgumentList           = 'run.tcl'
        WorkingDirectory       = $dir
        RedirectStandardOutput = "$dir\run.log"
        RedirectStandardError  = "$dir\run.err"
        WindowStyle            = 'Hidden'
    }
    $runs[$n] = Start-Process @start -PassThru
    $null = $runs[$n].Handle
}
$t = [Diagnostics.Stopwatch]::StartNew()
while ($runs.Count) {
    Start-Sleep 2
    foreach ($n in @($runs.Keys)) {
        $minutes = $t.Elapsed.TotalMinutes
        if ($runs[$n].HasExited) {
            '{0} ended after {1:F1} minutes' -f $n, $minutes
            $runs.Remove($n)
        } elseif ($minutes -gt $limit) {
            $runs[$n].Kill()
            "$n stopped at the limit"
            $runs.Remove($n)
        }
    }
}
Invoke-Linux ('python3 report20.py ' + (($names | ForEach-Object { "work/run/$_" }) -join ' '))
