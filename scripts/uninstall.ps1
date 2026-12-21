# Removes the KOTOR II quest markers overlay and restores the ORIGINAL (pre-mod) files recorded at first install.
# Only touches the files the mod owns (opengl32.dll, quest_markers.ini, quests.json). Backups are kept.
param(
    [string]$GameDir = 'C:\program files (x86)\steam\steamapps\common\Knights of the Old Republic II'
)
$ErrorActionPreference = 'Stop'

if (Get-Process -Name swkotor2 -ErrorAction SilentlyContinue) { throw 'swkotor2.exe is running. Close the game first.' }
$backupRoot = Join-Path $GameDir '_kq_qm_backup'
if (-not (Test-Path $backupRoot)) { throw "No backup folder at $backupRoot; nothing to restore." }

$statePath = Join-Path $backupRoot 'state.json'
if (Test-Path $statePath) {
    $original = (Get-Content $statePath -Raw | ConvertFrom-Json).original
} else {
    $oldest = Get-ChildItem $backupRoot -Directory | Sort-Object Name | Select-Object -First 1
    if (-not $oldest) { throw 'No install backup found.' }
    $original = $oldest.Name
}
$dir = Join-Path $backupRoot $original
$manifest = Get-Content (Join-Path $dir 'manifest.json') -Raw | ConvertFrom-Json
$displaced = @($manifest.displaced.PSObject.Properties.Name)

foreach ($name in @('opengl32.dll', 'quest_markers.ini', 'quests.json')) {
    $target = Join-Path $GameDir $name
    $saved = Join-Path $dir $name
    if ($displaced -contains $name -and (Test-Path $saved)) {
        Copy-Item $saved $target -Force
        Write-Output "Restored original $name"
    } elseif (Test-Path $target) {
        Remove-Item $target -Force
        Write-Output "Removed $name (it did not exist before the mod)"
    }
}
# opengl32_reshade.dll is only ours if install.ps1 -ReShadeDll created or displaced it. If it was displaced,
# restore the original; if we created it, remove it; otherwise (someone else's ReShade) leave it alone.
$rs = Join-Path $GameDir 'opengl32_reshade.dll'
$rsSaved = Join-Path $dir 'opengl32_reshade.dll'
if ($displaced -contains 'opengl32_reshade.dll' -and (Test-Path $rsSaved)) {
    Copy-Item $rsSaved $rs -Force
    Write-Output 'Restored original opengl32_reshade.dll'
} elseif (@($manifest.created) -contains 'opengl32_reshade.dll' -and (Test-Path $rs)) {
    Remove-Item $rs -Force
    Write-Output 'Removed opengl32_reshade.dll (installed by -ReShadeDll)'
}
Write-Output "Restored from original backup '$original'. Backups kept in $backupRoot."
