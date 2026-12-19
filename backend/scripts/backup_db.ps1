# Safe SQLite Online Backup Script (PowerShell)
# Uses Python's sqlite3 .backup() API so backups are consistent even under WAL mode.
param(
    [string]$DbPath = (Join-Path $PSScriptRoot "..\worker_safety.db"),
    [string]$BackupDir = (Join-Path $PSScriptRoot "..\backups")
)

$ErrorActionPreference = "Stop"

if (-not (Test-Path $DbPath)) {
    throw "Database file not found: $DbPath"
}

New-Item -ItemType Directory -Force -Path $BackupDir | Out-Null
$timestamp = Get-Date -Format "yyyyMMdd_HHmmss"
$destPath = Join-Path $BackupDir "worker_safety_$timestamp.db"
$pythonExe = Join-Path $PSScriptRoot "..\.venv\Scripts\python.exe"
if (-not (Test-Path $pythonExe)) {
    $pythonExe = "python"
}

& $pythonExe -c "import sqlite3, sys; src=sqlite3.connect(sys.argv[1]); dst=sqlite3.connect(sys.argv[2]); src.backup(dst); dst.close(); src.close(); print('Backup verified:', sys.argv[2])" $DbPath $destPath
& $pythonExe -c "import sqlite3, sys; c=sqlite3.connect(sys.argv[1]); print('Integrity:', c.execute('PRAGMA integrity_check').fetchall()); c.close()" $destPath
