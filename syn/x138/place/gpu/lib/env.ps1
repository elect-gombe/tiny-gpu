# read by the PowerShell programs: . "$PSScriptRoot\..\lib\env.ps1"
# the folder syn\x138\place\gpu, where all work data is: rt\, gw\, w3d\, gs\, snap\ ..
$s = Split-Path $PSScriptRoot
$wslRoot = '/mnt/' + $s.Substring(0, 1).ToLower() + $s.Substring(2).Replace('\', '/')
$env:WSL_UTF8 = '1'
# Gowin's shell; when it is elsewhere: set $env:GOWIN
$gowin = $env:GOWIN
if (-not $gowin) { $gowin = 'C:\Gowin\Gowin_V1.9.12.04_x64\IDE\bin\gw_sh.exe' }
