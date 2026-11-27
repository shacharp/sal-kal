# Run in elevated Windows PowerShell, with Sal-Kal stopped. Never elevate the app itself.
# Restricts inbound connections for this installation's Python binaries only.
param([switch]$Remove)
$ErrorActionPreference = 'Stop'
$root = if ($env:SAL_HOME) { $env:SAL_HOME } else { Join-Path $env:LOCALAPPDATA 'Sal-Kal-Personal' }
$root = [IO.Path]::GetFullPath($root).TrimEnd('\')
$principal = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) { throw 'Run this firewall script in an elevated PowerShell window.' }
$sha = [Security.Cryptography.SHA256]::Create()
try { $id = [BitConverter]::ToString($sha.ComputeHash([Text.Encoding]::UTF8.GetBytes($root.ToLowerInvariant()))).Replace('-','').Substring(0,16) } finally { $sha.Dispose() }
$group = "Sal-Kal Personal inbound $id"
if ($Remove) {
  Get-NetFirewallRule -Group $group -ErrorAction SilentlyContinue | Remove-NetFirewallRule
  Write-Host 'Sal-Kal firewall rules removed.'
  exit 0
}
if (-not (Test-Path (Join-Path $root 'venv\Scripts\python.exe'))) { throw "Installation not found: $root" }
$profiles = Get-NetFirewallProfile -PolicyStore ActiveStore
if (@($profiles | Where-Object { -not $_.Enabled }).Count) { throw 'A Windows Firewall profile is disabled. Enable all profiles before continuing.' }
$programs = @(Get-ChildItem -LiteralPath (Join-Path $root 'python'), (Join-Path $root 'venv\Scripts') -File -Recurse | Where-Object { $_.Name -in @('python.exe','pythonw.exe') } | Select-Object -ExpandProperty FullName -Unique)
if (-not $programs.Count) { throw 'No installed Python executables found.' }
# Exclude IPv4 loopback; the Sal-Kal server binds IPv4 loopback only. Block IPv6 inbound for these programs.
$remote = 'Any'
Get-NetFirewallRule -Group $group -ErrorAction SilentlyContinue | Remove-NetFirewallRule
$i = 0
foreach ($program in $programs) {
  $i++
  New-NetFirewallRule -Name "SalKalPersonal-$id-$i" -DisplayName "Sal-Kal Personal inbound ($i)" -Group $group -Direction Inbound -Action Block -Enabled True -Profile Any -Program $program -RemoteAddress $remote | Out-Null
}
$active = @(Get-NetFirewallRule -PolicyStore ActiveStore -Group $group -ErrorAction SilentlyContinue | Where-Object { $_.Enabled -eq 'True' -and $_.Action -eq 'Block' })
if ($active.Count -ne $programs.Count) { throw 'Not all requested rules appear in the active firewall policy.' }
$active | Get-NetFirewallApplicationFilter | Select-Object Program
Write-Host 'Inbound block rules created. Outbound traffic is not restricted. Re-run after Python updates.'
