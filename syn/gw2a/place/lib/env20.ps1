# read by the PowerShell programs: . "$PSScriptRoot\lib\env20.ps1"
# Other places: set $env:GOWIN (Gowin's gw_sh.exe) and $env:WSL_DISTRO (a Linux with Python 3)
$here = Split-Path $PSScriptRoot
$gowin = $env:GOWIN
if (-not $gowin) { $gowin = 'C:\Gowin\Gowin_V1.9.12.04_x64\IDE\bin\gw_sh.exe' }
$distro = $env:WSL_DISTRO
if (-not $distro) { $distro = 'Ubuntu-24.04' }
$wslHere = '/mnt/' + $here.Substring(0, 1).ToLower() + $here.Substring(2).Replace('\', '/')
# work\half is there when the circuit reads its register files half a cycle later (setup20.ps1)
$half = [int](Test-Path "$here\work\half")
$env:WSL_UTF8 = '1'
[Console]::OutputEncoding = [Text.Encoding]::UTF8

# Invoke-Linux "COMMAND": in the folder of these programs; stops the script if it fails
function Invoke-Linux([string]$Command) {
    $name = "cmd_$PID.sh"
    $text = "cd '$wslHere' || exit 1`nset -e`nexport HALF=$half`n$Command`n".Replace("`r", '')
    [IO.File]::WriteAllText("$here\work\$name", $text)
    wsl.exe -d $distro -- bash "$wslHere/work/$name"
    $code = $LASTEXITCODE
    Remove-Item "$here\work\$name"
    if ($code) { throw "failed ($code): $Command" }
}
