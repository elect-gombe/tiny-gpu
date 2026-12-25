# gwtry.ps1 NAME DIR [OPTION] : placement w3d\NAME through Gowin with all reports, then the summary
param([string]$Name,[string]$Dir,[int]$Opt=0,[int]$LimitMin=150,[string]$Sdc="x138x.sdc",[string]$Cst="",[string[]]$More=@())
$s=$PSScriptRoot; $env:WSL_UTF8='1'; [Console]::OutputEncoding=[Text.Encoding]::UTF8; $w='/mnt/'+$PSScriptRoot.Substring(0,1).ToLower()+$PSScriptRoot.Substring(2).Replace('\','/')
wsl.exe -d Ubuntu-24.04 -- bash -c "cd $w; python3 mkcst3.py $Name gw/$Dir"; Copy-Item "$s\$Sdc" "$s\gw\$Dir\x138.sdc" -Force -ErrorAction SilentlyContinue
if($Cst){ [IO.File]::AppendAllText("$s\gw\$Dir\x.cst","`n"+[IO.File]::ReadAllText("$s\$Cst")) }
& "$s\gwrun2.ps1" -Dir "$s\gw\$Dir" -LimitMin $LimitMin -Opt (@("set_option -route_option $Opt",'set_option -gen_verilog_sim_netlist 1','set_option -gen_sdf 1')+$More) | Select-String 'end after|ERROR|registers|100%'
wsl.exe -d Ubuntu-24.04 -- bash -c "cd $w; python3 trsum.py $Dir"

