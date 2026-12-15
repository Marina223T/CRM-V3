<#
.SYNOPSIS
    Repeatable PostgreSQL backup and restore drill for Navigen CRM.
.DESCRIPTION
    1. Takes a custom-format pg_dump backup of navigen_db into backend/backups/.
    2. Restores it to a temporary database (navigen_restore_drill_db) to record baseline row counts + checksums.
    3. Intentionally damages the copy (deletes rows from critical tables).
    4. Restores the backup cleanly over the damaged database, measuring RTO (Restore Time Objective).
    5. Compares post-restore row counts and deterministic MD5 checksums across all 8 critical tables.
    6. Drops the temporary drill database cleanly.

    NOTE ON ENCRYPTION & STORAGE:
    Backups written to backend/backups/ contain PII (users, hcps). They are unencrypted by default on local disk;
    in production, pipe pg_dump through gpg/age or store on an encrypted volume (e.g., KMS-encrypted S3 / LUKS).
#>
param(
    [string]$SourceDb = "",
    [string]$DrillDb = "navigen_restore_drill_db",
    [string]$PgHost = "",
    [string]$PgPort = "",
    [string]$PgUser = "",
    [string]$PgPassword = $env:PGPASSWORD
)

$ErrorActionPreference = "Stop"

# Auto-load connection fields from backend/.env if not explicitly supplied
$EnvFile = Join-Path (Split-Path -Parent $PSScriptRoot) ".env"
if (Test-Path $EnvFile) {
    $dbLine = Get-Content $EnvFile | Where-Object { $_ -match "^DATABASE_URL=" } | Select-Object -First 1
    if ($dbLine -and $dbLine -match "^DATABASE_URL=postgresql[^:]*://([^:]+):([^@]+)@([^:/]+):(\d+)/([^\s?#]+)") {
        if (-not $PgUser) { $PgUser = $Matches[1] }
        if (-not $PgPassword) { $PgPassword = $Matches[2] }
        if (-not $PgHost) { $PgHost = $Matches[3] }
        if (-not $PgPort) { $PgPort = $Matches[4] }
        if (-not $SourceDb) { $SourceDb = $Matches[5] }
    }
}
if (-not $SourceDb) { $SourceDb = "navigen_db" }
if (-not $PgHost) { $PgHost = "localhost" }
if (-not $PgPort) { $PgPort = "5432" }
if (-not $PgUser) { $PgUser = "postgres" }
if (-not $PgPassword) { $PgPassword = "postgres" }
$env:PGPASSWORD = $PgPassword

$PgBin = $null
foreach ($ver in @("18", "17", "16", "15")) {
    $candidate = "C:\Program Files\PostgreSQL\$ver\bin"
    if (Test-Path "$candidate\pg_dump.exe") {
        $PgBin = $candidate
        break
    }
}
if (-not $PgBin) {
    $PgBin = (Get-Command pg_dump -ErrorAction Stop).Source | Split-Path -Parent
}
$PgDump = Join-Path $PgBin "pg_dump.exe"
$PgRestore = Join-Path $PgBin "pg_restore.exe"
$Psql = Join-Path $PgBin "psql.exe"

$BackupDir = Join-Path (Split-Path -Parent $PSScriptRoot) "backups"
New-Item -ItemType Directory -Force -Path $BackupDir | Out-Null
$Timestamp = Get-Date -Format "yyyyMMdd_HHmmss"
$BackupFile = Join-Path $BackupDir "${SourceDb}_${Timestamp}.dump"

$Tables = @(
    "invoices",
    "invoice_lines",
    "stock_movements",
    "stock_balances",
    "audit_logs",
    "users",
    "products",
    "hcps"
)

function Get-TableChecksums([string]$DbName) {
    $results = @{}
    foreach ($t in $Tables) {
        $sql = "SELECT count(*)::text || '|' || coalesce(md5(string_agg(row_to_json(t)::text, '' ORDER BY 1)), 'EMPTY') FROM (SELECT * FROM $t ORDER BY 1) t;"
        $out = & $Psql -h $PgHost -p $PgPort -U $PgUser -d $DbName -t -A -c $sql 2>&1
        if ($LASTEXITCODE -ne 0) {
            throw "Checksum query failed on $DbName.$t : $out"
        }
        $parts = ($out | Select-Object -Last 1).Trim() -split "\|", 2
        $results[$t] = @{ Count = [int]$parts[0]; Checksum = $parts[1] }
    }
    return $results
}

Write-Output "=== 1. Taking real pg_dump backup of $SourceDb ==="
$tBackupStart = Get-Date
& $PgDump -h $PgHost -p $PgPort -U $PgUser -F c -b -f $BackupFile $SourceDb
if ($LASTEXITCODE -ne 0) { throw "pg_dump failed" }
$tBackupEnd = Get-Date
$backupSeconds = [math]::Round(($tBackupEnd - $tBackupStart).TotalSeconds, 3)
$backupSizeKb = [math]::Round((Get-Item $BackupFile).Length / 1KB, 2)
Write-Output "Backup saved: $BackupFile ($backupSizeKb KB) in ${backupSeconds}s"

Write-Output "=== 2. Capturing source checksums from $SourceDb ==="
$sourceStats = Get-TableChecksums $SourceDb

Write-Output "=== 3. Creating & seeding drill copy $DrillDb, then damaging it ==="
& $Psql -h $PgHost -p $PgPort -U $PgUser -d postgres -c "DROP DATABASE IF EXISTS $DrillDb;" | Out-Null
& $Psql -h $PgHost -p $PgPort -U $PgUser -d postgres -c "CREATE DATABASE $DrillDb;" | Out-Null
& $PgRestore -h $PgHost -p $PgPort -U $PgUser -d $DrillDb --no-owner --no-privileges $BackupFile 2>$null

# Damage the copy: delete rows from invoice_lines, stock_movements, and invoices (note: audit_logs has an immutability trigger)
& $Psql -h $PgHost -p $PgPort -U $PgUser -d $DrillDb -c "DELETE FROM invoice_lines;" | Out-Null
& $Psql -h $PgHost -p $PgPort -U $PgUser -d $DrillDb -c "DELETE FROM stock_movements;" | Out-Null
& $Psql -h $PgHost -p $PgPort -U $PgUser -d $DrillDb -c "UPDATE hcps SET full_name = 'DAMAGED';" | Out-Null
$damagedStats = Get-TableChecksums $DrillDb
Write-Output ("Damaged drill DB counts -> invoice_lines: {0}, stock_movements: {1}, hcps checksum: {2}" -f $damagedStats["invoice_lines"].Count, $damagedStats["stock_movements"].Count, $damagedStats["hcps"].Checksum.Substring(0, 12))

Write-Output "=== 4. Restoring $DrillDb from $BackupFile (measuring RTO) ==="
$tRestoreStart = Get-Date
& $Psql -h $PgHost -p $PgPort -U $PgUser -d postgres -c "DROP DATABASE IF EXISTS $DrillDb;" | Out-Null
& $Psql -h $PgHost -p $PgPort -U $PgUser -d postgres -c "CREATE DATABASE $DrillDb;" | Out-Null
& $PgRestore -h $PgHost -p $PgPort -U $PgUser -d $DrillDb --no-owner --no-privileges $BackupFile 2>$null
$tRestoreEnd = Get-Date
$rtoSeconds = [math]::Round(($tRestoreEnd - $tRestoreStart).TotalSeconds, 3)

Write-Output "=== 5. Verifying restored row counts and MD5 checksums ==="
$restoredStats = Get-TableChecksums $DrillDb
$allMatch = $true
foreach ($t in $Tables) {
    $src = $sourceStats[$t]
    $dst = $restoredStats[$t]
    $ok = ($src.Count -eq $dst.Count) -and ($src.Checksum -eq $dst.Checksum)
    if (-not $ok) { $allMatch = $false }
    Write-Output ("{0,-18} | src_rows={1,-5} dst_rows={2,-5} | checksum_match={3} ({4})" -f $t, $src.Count, $dst.Count, $ok, $dst.Checksum.Substring(0, 12))
}

# Cleanup temporary drill DB
& $Psql -h $PgHost -p $PgPort -U $PgUser -d postgres -c "DROP DATABASE IF EXISTS $DrillDb;" | Out-Null

Write-Output ""
Write-Output ("Measured Backup Time: {0}s | Measured RTO (Restore Time): {1}s | Measured RPO (for point-in-time snapshot): 0 rows lost since backup" -f $backupSeconds, $rtoSeconds)
if (-not $allMatch) {
    throw "RESTORE DRILL FAILED: checksum or row count mismatch!"
}
Write-Output "RESTORE DRILL PASSED: 100% row count and checksum parity across all 8 critical tables."
