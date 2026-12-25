# gturn.ps1 {script} : waits until no placement run is on the GPU, then runs the block; gall.ps1
# waits meanwhile by itself
param([scriptblock]$B)
while (Get-Process gstasa, gpusa4, gsta, gmsa -ErrorAction SilentlyContinue) {
    Start-Sleep -Milliseconds 700
}
& $B
