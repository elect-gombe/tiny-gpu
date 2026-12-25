# mkfs.ps1 RUN NAME SECONDS "SEEDS" : Gowin's run gw\RUN (placement fixed by us) -> our routing on it, moves only where the file can be written -> best one checked, written as .fs, checked again
param([string]$Run,[string]$Name,[int]$Sec=90,[string]$Seeds="1 2 3 4 5 6",[switch]$Ready)
$s=$PSScriptRoot; $env:WSL_UTF8='1'; [Console]::OutputEncoding=[Text.Encoding]::UTF8; $w='/mnt/'+$PSScriptRoot.Substring(0,1).ToLower()+$PSScriptRoot.Substring(2).Replace('\','/'); $cut={ $_.Substring(0,[Math]::Min(330,$_.Length)) }
if(-not $Ready){ "== prepare"; wsl.exe -d Ubuntu-24.04 -- bash -c "cd $w; [ -s ~/oss/rt/g_$Run.pickle ] || bash gwown.sh $Run 60 > ~/oss/rt/own_$Run.txt 2>&1; tail -3 ~/oss/rt/own_$Run.txt | cut -c1-250; bash own1.sh $Run $Name; python3 row1.py rt/$Name.block; bash rtx2.sh $Name; ls -la rt/$Name.net rt/$Name.block rt/$Name.crit0 rt/$Name.tim rt/$Name.mv" | ForEach-Object $cut }
"== $(Get-Date -Format HH:mm:ss) route"
$r=wsl.exe -d Ubuntu -- bash $w/r3m.sh $Name "$Seeds" $Sec; $r | ForEach-Object { $_.Substring(0,[Math]::Min(200,$_.Length)) }
$g=@($r | Where-Object { $_ -match "^$Name seed \d+: gpu.*shared 0, sinks not reached 0" }); if(-not $g.Count){ 'no clean routing'; exit 1 }
$k=[regex]::Match($g[0],'seed (\d+)').Groups[1].Value; "== $(Get-Date -Format HH:mm:ss) best seed $k"
wsl.exe -d Ubuntu -- bash -c "cp ~/place16t/work/rt/m_${Name}_$k.route $w/rt/${Name}s_in.route; bash $w/v2.sh m_${Name}_$k" | ForEach-Object $cut
wsl.exe -d Ubuntu-24.04 -- bash -c "cd $w; bash fsmprep.sh $Run $Name ${Name}s m_${Name}_$k rt/${Name}s_in.route; bash fsall.sh $Run ${Name}s ${Name}s_0 sim" | ForEach-Object $cut
"== $(Get-Date -Format HH:mm:ss) done"