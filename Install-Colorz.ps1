<#
.SYNOPSIS
  Installs the Colorz plugin (OKLCH color picker) into Krita (Windows), or removes it.
.DESCRIPTION
  Copies pykrita\ into %APPDATA%\krita\pykrita and enables the plugin in kritarc
  ([python] enable_colorz=true). Close Krita first: it rewrites kritarc on exit.
  Then show the docker: Settings > Dockers > Colorz.
  An install under the plugin's first name, oklch_picker, is replaced: its settings are
  kept, but Krita forgets where the docker was, so show it again once.
.PARAMETER Link
  For development: links the plugin folder to this repo instead of copying it, so a
  restart of Krita is enough to load a change. A linked install stays linked when the
  script runs again without -Link.
.PARAMETER Copy
  Goes back from a link to a copy.
.PARAMETER Uninstall
  Removes the plugin files and the kritarc entry.
#>
param(
    [switch]$Link,
    [switch]$Copy,
    [switch]$Uninstall,
    [string]$KritarcPath = (Join-Path $env:LOCALAPPDATA 'kritarc'),
    [string]$ResourceDir = (Join-Path $env:APPDATA 'krita')
)
$ErrorActionPreference = 'Stop'
$Here = Split-Path -Parent $MyInvocation.MyCommand.Path

if (-not $PSBoundParameters.ContainsKey('KritarcPath') -and (Get-Process krita -ErrorAction SilentlyContinue)) {
    throw 'Krita is running. Close it first (it rewrites kritarc on exit).'
}

# Removes a file or folder. A link is removed alone: Remove-Item -Recurse could reach
# through it and delete the files it points to.
function Remove-Target([string]$Path) {
    $item = Get-Item -LiteralPath $Path -Force -ErrorAction SilentlyContinue
    if (-not $item) { return }
    if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) { $item.Delete() }
    else { Remove-Item -LiteralPath $Path -Recurse -Force }
}

$pykrita = Join-Path $ResourceDir 'pykrita'
$targets = @((Join-Path $pykrita 'colorz.desktop'), (Join-Path $pykrita 'colorz'))

$oldTargets = @((Join-Path $pykrita 'oklch_picker.desktop'), (Join-Path $pykrita 'oklch_picker'))

# A linked install stays linked, also from the plugin's first name, unless -Copy.
if ($Link -and $Copy) { throw 'Use -Link or -Copy, not both.' }
foreach ($t in @($targets[1], $oldTargets[1])) {
    $item = Get-Item -LiteralPath $t -Force -ErrorAction SilentlyContinue
    if (-not $Copy -and $item -and ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) { $Link = $true }
}

# --- kritarc: [python] enable_colorz -------------------------------------
$lines = @()
$eol = "`r`n"
if (Test-Path $KritarcPath) {
    $raw = [IO.File]::ReadAllText($KritarcPath)
    if ($raw -notmatch "`r`n") { $eol = "`n" }
    $lines = [Collections.Generic.List[string]]($raw -split "\r?\n")
    Copy-Item $KritarcPath "$KritarcPath.bak-colorz-$(Get-Date -Format 'yyyyMMdd-HHmmss')"
} else {
    $lines = [Collections.Generic.List[string]]::new()
}
# The plugin's first name: rename its entries, unless there are new ones already.
foreach ($pair in @(@('[oklch_picker]', '[colorz]'),
                    @('[MainWindow][DockWidget oklch_picker]', '[MainWindow][DockWidget colorz]'))) {
    $at = $lines.IndexOf($pair[0])
    if ($at -ge 0 -and -not $lines.Contains($pair[1])) { $lines[$at] = $pair[1] }
}
for ($i = $lines.Count - 1; $i -ge 0; $i--) {
    if ($lines[$i] -like 'enable_oklch_picker=*') { $lines.RemoveAt($i) }
}

$key = 'enable_colorz'
$sec = $lines.IndexOf('[python]')
$existing = -1
if ($sec -ge 0) {
    for ($i = $sec + 1; $i -lt $lines.Count -and -not $lines[$i].StartsWith('['); $i++) {
        if ($lines[$i] -like "$key=*") { $existing = $i }
    }
}

foreach ($t in $oldTargets) {
    if (Get-Item -LiteralPath $t -Force -ErrorAction SilentlyContinue) { Remove-Target $t; Write-Host "Removed $t (old name)" }
}

if ($Uninstall) {
    foreach ($t in $targets) { if (Get-Item -LiteralPath $t -Force -ErrorAction SilentlyContinue) { Remove-Target $t; Write-Host "Removed $t" } }
    if ($existing -ge 0) { $lines.RemoveAt($existing) }
} else {
    New-Item -ItemType Directory -Force -Path $pykrita | Out-Null
    $targets | ForEach-Object { Remove-Target $_ }
    Copy-Item (Join-Path $Here 'pykrita\colorz.desktop') $targets[0] -Force
    $src = Join-Path $Here 'pykrita\colorz'
    if ($Link) {
        New-Item -ItemType Junction -Path $targets[1] -Value $src | Out-Null
        Write-Host "Linked $($targets[1]) -> $src"
    } else {
        Copy-Item $src $targets[1] -Recurse -Force
        Get-ChildItem $targets[1] -Recurse -Directory -Filter '__pycache__' | Remove-Item -Recurse -Force
        $targets | ForEach-Object { Write-Host "Installed $_" }
    }
    if ($existing -ge 0) {
        $lines[$existing] = "$key=true"
    } elseif ($sec -ge 0) {
        $at = $sec + 1
        while ($at -lt $lines.Count -and -not $lines[$at].StartsWith('[') -and $lines[$at] -ne '') { $at++ }
        $lines.Insert($at, "$key=true")
    } else {
        if ($lines.Count -gt 0 -and $lines[$lines.Count - 1] -ne '') { $lines.Add('') }
        $lines.Add('[python]'); $lines.Add("$key=true"); $lines.Add('')
    }
}

[IO.File]::WriteAllText($KritarcPath, ($lines -join $eol), (New-Object Text.UTF8Encoding $false))
Write-Host "Updated $KritarcPath"
if (-not $Uninstall) { Write-Host 'Done. Start Krita, then Settings > Dockers > Colorz.' }
