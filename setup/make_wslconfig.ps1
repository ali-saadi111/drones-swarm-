# Writes %USERPROFILE%\.wslconfig sized to this PC (docs/DECISIONS.md D-011).
# Run in PowerShell:  powershell -ExecutionPolicy Bypass -File make_wslconfig.ps1
# If a .wslconfig already exists it is NOT overwritten: the proposal is written to
# .wslconfig.swarmsim next to it for you to merge. Apply with:  wsl --shutdown
$ramGB   = [math]::Floor((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory / 1GB)
$threads = [Environment]::ProcessorCount
$cpuName = (Get-CimInstance Win32_Processor | Select-Object -First 1).Name.Trim()
$mem  = [math]::Max(8, $ramGB - 8)
$proc = [math]::Max(4, $threads - 2)
$body = @"
# swarmsim: generated for $cpuName, $threads threads, $ramGB GB RAM
[wsl2]
memory=${mem}GB
processors=$proc
swap=16GB
guiApplications=true
localhostForwarding=true

[experimental]
autoMemoryReclaim=gradual
sparseVhd=true
"@
$target = Join-Path $env:USERPROFILE ".wslconfig"
if (Test-Path $target) { $target = "$target.swarmsim" }
Set-Content -Path $target -Value $body -Encoding ascii
Write-Output "CPU: $cpuName ($threads threads)  RAM: $ramGB GB"
Write-Output "WSL gets: memory=${mem}GB processors=$proc swap=16GB"
Write-Output "Written: $target"
