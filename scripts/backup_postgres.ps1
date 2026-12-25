# Automated PostgreSQL backup script for Windows (PowerShell 5.1+).
param(
    [string]$PgBinDir = "C:\Users\Asus\Desktop\gym_2\.local\pgsql\pgsql\bin",
    [string]$DbHost = "127.0.0.1",
    [int]$Port = 5433,
    [string]$User = "royal",
    [string]$Database = "royal_gym",
    [string]$BackupDir = "C:\Users\Asus\Desktop\gym_2\.local\backups",
    [int]$RetentionDays = 30
)

$ErrorActionPreference = "Stop"
$pgDump = Join-Path $PgBinDir "pg_dump.exe"
$pgRestore = Join-Path $PgBinDir "pg_restore.exe"
if (-not (Test-Path $pgDump)) { $pgDump = "pg_dump" }
if (-not (Test-Path $pgRestore)) { $pgRestore = "pg_restore" }

New-Item -ItemType Directory -Force -Path $BackupDir | Out-Null
$stamp = (Get-Date).ToUniversalTime().ToString("yyyyMMddTHHmmssZ")
$outFile = Join-Path $BackupDir "${Database}_${stamp}.dump"
$sumFile = "${outFile}.sha256"

# Use -w / --no-password so unattended backup jobs fail fast instead of hanging.
& $pgDump --format=custom --no-owner --no-acl --no-password -h $DbHost -p $Port -U $User -f $outFile $Database
if ($LASTEXITCODE -ne 0) { throw "pg_dump failed with exit code $LASTEXITCODE" }

# Verify archive table of contents is readable.
& $pgRestore --list $outFile | Out-Null
if ($LASTEXITCODE -ne 0) { throw "pg_restore --list verification failed" }

$hash = (Get-FileHash -Algorithm SHA256 -Path $outFile).Hash.ToLowerInvariant()
"$hash  $(Split-Path -Leaf $outFile)" | Set-Content -Encoding ASCII -Path $sumFile

# Retention cleanup.
$cutoff = (Get-Date).AddDays(-$RetentionDays)
Get-ChildItem -Path $BackupDir -File | Where-Object {
    ($_.Name -like "${Database}_*.dump" -or $_.Name -like "${Database}_*.dump.sha256") -and $_.LastWriteTime -lt $cutoff
} | Remove-Item -Force

Write-Output "Backup verified: $outFile (sha256=$hash)"
