# read by the PowerShell programs: . "$PSScriptRoot\..\lib\env.ps1"
# the folder syn\x138\place\gpu, where all work data is: rt\, gw\, w3d\, gs\, snap\ ..
$s = Split-Path $PSScriptRoot
$wslRoot = '/mnt/' + $s.Substring(0, 1).ToLower() + $s.Substring(2).Replace('\', '/')
$env:WSL_UTF8 = '1'
