# gmmake.ps1 : builds the placer gm\gstasa.exe with the C# compiler that is part of Windows
. "$PSScriptRoot\..\lib\env.ps1"
Set-Location $s
New-Item -ItemType Directory -Force gm | Out-Null
$csc = 'C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe'
$sources = 'place\gstaeng.cs', 'place\gmsa.cs', 'place\gmods.cs'
& $csc /nologo /o+ /platform:x64 /unsafe /out:gm\new.exe $sources | Select-Object -First 20
if (Test-Path gm\new.exe) {
    Move-Item -Force gm\new.exe gm\gstasa.exe
    "built"
}
