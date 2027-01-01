#!/bin/sh
# remote.sh OUT.exe: builds remote.cs with the compiler that Windows has (Git Bash)
F=/c/Windows/Microsoft.NET/Framework64/v4.0.30319; M='C:\Windows\System32\WinMetadata'; cd "$(dirname "$0")" && MSYS2_ARG_CONV_EXCL='*' $F/csc.exe /nologo /optimize /platform:x64 "/out:$(cygpath -w "$1")" /r:System.Drawing.dll \
  "/r:C:\\Windows\\Microsoft.NET\\Framework64\\v4.0.30319\\System.Runtime.WindowsRuntime.dll" "/r:C:\\Windows\\Microsoft.NET\\Framework64\\v4.0.30319\\System.Runtime.dll" "/r:C:\\Windows\\Microsoft.NET\\Framework64\\v4.0.30319\\System.Threading.Tasks.dll" "/r:C:\\Windows\\Microsoft.NET\\Framework64\\v4.0.30319\\System.Runtime.InteropServices.WindowsRuntime.dll" \
  "/r:$M\\Windows.Foundation.winmd" "/r:$M\\Windows.Media.winmd" "/r:$M\\Windows.Devices.winmd" "/r:$M\\Windows.Storage.winmd" "/r:$M\\Windows.Graphics.winmd" remote.cs
