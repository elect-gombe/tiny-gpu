# jr.ps1 SECONDS SEEDS NAME.. : placements of the GPU, really routed and improved for SECONDS; five
# placements prepared at a time -> jr.txt
. "$PSScriptRoot\..\lib\env.ps1"
$sec = $args[0]
$sd = $args[1]
$n = @($args[2..($args.Count - 1)])

# already routed ones: show the lines of jr.txt again
$have = @(if (Test-Path "$s\jr.txt") { Get-Content "$s\jr.txt" })
foreach ($q in $n) { $have | Where-Object { $_ -like "$q seed *" } }
$n = @($n | Where-Object { $q = $_; -not ($have | Where-Object { $_ -like "$q seed *" }) })
if ($n.Count -eq 0) { return }

for ($i = 0; $i -lt $n.Count; $i += 5) {
    $g = @($n[$i..([Math]::Min($i + 4, $n.Count - 1))])
    wsl.exe -d Ubuntu -- bash $wslRoot/slots/newpl.sh @g | Out-Null
    wsl.exe -d Ubuntu-24.04 -- bash $wslRoot/route/newpl2.sh @g | Out-Null
    foreach ($q in $g) {
        $o = wsl.exe -d Ubuntu -- bash $wslRoot/route/r3m.sh $q $sd $sec
        foreach ($l in $o) {
            $z = $l.Substring(0, [Math]::Min(170, $l.Length))
            Add-Content "$s\jr.txt" $z -Encoding utf8
            $z
        }
    }
}
