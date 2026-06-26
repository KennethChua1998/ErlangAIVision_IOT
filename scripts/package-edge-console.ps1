param(
    [string]$Name = "SentinelEdgeEdgeConsole",
    [switch]$OneFile
)

$ErrorActionPreference = "Stop"
$RepoRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
Set-Location $RepoRoot

if (-not (Get-Command pyinstaller -ErrorAction SilentlyContinue)) {
    Write-Error "PyInstaller was not found on PATH. Install it with: python -m pip install pyinstaller"
}

$ModeArgs = @("--onedir")
if ($OneFile) {
    $ModeArgs = @("--onefile")
}

pyinstaller @ModeArgs `
    --clean `
    --name $Name `
    --add-data "receiver;receiver" `
    receiver\edge_console.py

Write-Host "Built $Name under dist\. Local config and edge tokens are not bundled."
