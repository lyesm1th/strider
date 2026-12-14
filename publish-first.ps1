# One-time seed publish; use Git Credential Manager, no tokens in source.
$ErrorActionPreference='Stop'
Set-Location $PSScriptRoot
py -3 publish_seed.py --source $PSScriptRoot
if ($LASTEXITCODE -ne 0) {throw 'Strider initial publication failed'}
