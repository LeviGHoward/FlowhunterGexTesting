@echo off
setlocal
set "GEX_ARCHIVE_SOURCE=C:\Users\User\Documents\NinjaTrader 8\export"
if not "%~1"=="" set "GEX_ARCHIVE_SOURCE=%~1"

powershell.exe -NoProfile -NonInteractive -Command "$ErrorActionPreference = 'Stop'; $source = $env:GEX_ARCHIVE_SOURCE; if (-not (Test-Path -LiteralPath $source -PathType Container)) { Write-Error ('Export folder not found: ' + $source); exit 1 }; $destination = Join-Path $source (Get-Date -Format 'yyyyMMdd'); New-Item -ItemType Directory -Path $destination -Force | Out-Null; $failed = 0; foreach ($file in @(Get-ChildItem -LiteralPath $source -Filter 'ngs_*' -File)) { try { [System.IO.File]::Move($file.FullName, (Join-Path $destination $file.Name)); Write-Output ('Moved: ' + $file.Name) } catch { $failed++; [Console]::Error.WriteLine(('Failed to move {0}: {1}' -f $file.Name, $_.Exception.Message)) } }; if ($failed -gt 0) { exit 1 }"
exit /b %errorlevel%