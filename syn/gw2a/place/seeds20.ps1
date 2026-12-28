# seeds20.ps1 SECONDS NAME SEED.. : place20.ps1 and finish20.ps1 for each seed, then all of them ranked
# (score20.py) in work\pl\NAME.best. Short coolings from the legal placement, as mac20.sh makes
# them, did not help here: the slots undid them each time
param([int]$Seconds, [string]$Name, [Parameter(ValueFromRemainingArguments)][int[]]$Seeds)
. "$PSScriptRoot\lib\env20.ps1"
$ErrorActionPreference = 'Stop'
$checks = foreach ($s in $Seeds) {
    & "$here\place20.ps1" 6 $Seconds $s "$Name$s" | Select-Object -First 1 | Out-Host
    & "$here\finish20.ps1" "$Name$s" | Set-Content "$here\work\pl\$Name$s.check"
    "work/pl/$Name$s.check"
}
Invoke-Linux "python3 score20.py $($checks -join ' ') | tee work/pl/$Name.best"
