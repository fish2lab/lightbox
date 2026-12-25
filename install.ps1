# Installs Lightbox for the current user on Windows. Safe to run again.
$ErrorActionPreference = 'Stop'
$repo = $PSScriptRoot
$bin = Join-Path $HOME '.local\bin'
$env:Path = "$bin;$env:Path"
if (-not (Get-Command uv -ErrorAction SilentlyContinue)) { Invoke-RestMethod https://astral.sh/uv/install.ps1 | Invoke-Expression }
uv sync --quiet --project $repo
if ($LASTEXITCODE) { throw 'uv sync failed' }
New-Item -ItemType Directory -Force $bin | Out-Null
Set-Content (Join-Path $bin 'lightbox.cmd') "@echo off`r`n`"$repo\.venv\Scripts\lightbox.exe`" %*" -Encoding Default
foreach ($base in '.claude', '.agents') {
  $dir = Join-Path $HOME "$base\skills\lightbox"
  New-Item -ItemType Directory -Force $dir | Out-Null
  Copy-Item (Join-Path $repo 'skills\lightbox\SKILL.md') $dir -Force
}
& "$repo\.venv\Scripts\lightbox.exe" doctor
Write-Host "Installed. Next: lightbox look <folder of photos>"
