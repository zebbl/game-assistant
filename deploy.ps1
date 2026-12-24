# Game Assistant: Installation nach Home Assistant
#
# Kopiert ausschließlich nach  <Config>\custom_components\game_assistant
# <Config> = SMB-Freigabe der HA-Konfiguration, z. B. \\homeassistant.local\config:
# per -Config, sonst aus der Datei deploy.config (eine Zeile, nicht im Repo).
# Ohne -Ausfuehren werden nur die Änderungen angezeigt (Trockenlauf).
# Mit -Ausfuehren: Sicherung des alten Stands nach claude\archive\game_assistant_<Datum>\,
# dann kopieren und im Ziel nicht mehr vorhandene Dateien entfernen.
#
#   .\deploy.ps1              # nur anzeigen
#   .\deploy.ps1 -Ausfuehren  # nach Freigabe

param([switch]$Ausfuehren, [string]$Config)

$ErrorActionPreference = "Stop"
$Quelle = Join-Path $PSScriptRoot "custom_components\game_assistant"
if (-not $Config) {
    $Datei = Join-Path $PSScriptRoot "deploy.config"
    if (-not (Test-Path $Datei)) { throw "Ziel fehlt: -Config \\host\config angeben oder deploy.config anlegen" }
    $Config = (Get-Content $Datei -TotalCount 1).Trim()
}
$Ziel = Join-Path $Config "custom_components\game_assistant"
$Sicherung = Join-Path $Config ("claude\archive\game_assistant_" + (Get-Date -Format "yyyy-MM-dd_HHmmss"))

function Get-Dateiliste([string]$Wurzel) {
    $liste = @{}
    if (-not (Test-Path $Wurzel)) { return $liste }
    Get-ChildItem -Path $Wurzel -Recurse -File |
        Where-Object { $_.FullName -notmatch '\\__pycache__\\' -and $_.Extension -ne ".pyc" } |
        ForEach-Object {
            $relativ = $_.FullName.Substring($Wurzel.Length).TrimStart("\")
            $liste[$relativ] = (Get-FileHash -Algorithm SHA256 -Path $_.FullName).Hash
        }
    return $liste
}

if (-not (Test-Path (Join-Path $Quelle "manifest.json"))) { throw "Quelle nicht gefunden: $Quelle" }
if (-not (Test-Path (Join-Path $Config "configuration.yaml"))) { throw "HA-Config nicht erreichbar: $Config" }

$version = (Get-Content (Join-Path $Quelle "manifest.json") -Raw | ConvertFrom-Json).version
$neu = Get-Dateiliste $Quelle
$alt = Get-Dateiliste $Ziel

$hinzu = @($neu.Keys | Where-Object { -not $alt.ContainsKey($_) } | Sort-Object)
$geaendert = @($neu.Keys | Where-Object { $alt.ContainsKey($_) -and $alt[$_] -ne $neu[$_] } | Sort-Object)
$entfernt = @($alt.Keys | Where-Object { -not $neu.ContainsKey($_) } | Sort-Object)

Write-Host "Game Assistant $version"
Write-Host "Quelle: $Quelle"
Write-Host "Ziel:   $Ziel"
Write-Host ""
foreach ($d in $hinzu) { Write-Host "  + $d" -ForegroundColor Green }
foreach ($d in $geaendert) { Write-Host "  ~ $d" -ForegroundColor Yellow }
foreach ($d in $entfernt) { Write-Host "  - $d" -ForegroundColor Red }
Write-Host ""
Write-Host ("Neu: {0}  Geändert: {1}  Entfernt: {2}  Unverändert: {3}" -f $hinzu.Count, $geaendert.Count, $entfernt.Count, ($neu.Count - $hinzu.Count - $geaendert.Count))

if (($hinzu.Count + $geaendert.Count + $entfernt.Count) -eq 0) {
    Write-Host "Keine Änderungen."
    exit 0
}
if (-not $Ausfuehren) {
    Write-Host "Trockenlauf. Zum Installieren: .\deploy.ps1 -Ausfuehren"
    exit 0
}

# Sicherung des alten Stands außerhalb von custom_components
if (Test-Path $Ziel) {
    New-Item -ItemType Directory -Force -Path $Sicherung | Out-Null
    foreach ($d in $alt.Keys) {
        $nach = Join-Path $Sicherung $d
        New-Item -ItemType Directory -Force -Path (Split-Path $nach) | Out-Null
        Copy-Item -LiteralPath (Join-Path $Ziel $d) -Destination $nach
    }
    Write-Host "Sicherung: $Sicherung"
} else {
    Write-Host "Erstinstallation, keine Sicherung nötig."
}

foreach ($d in $hinzu + $geaendert) {
    $nach = Join-Path $Ziel $d
    New-Item -ItemType Directory -Force -Path (Split-Path $nach) | Out-Null
    Copy-Item -LiteralPath (Join-Path $Quelle $d) -Destination $nach -Force
}
foreach ($d in $entfernt) {
    Remove-Item -LiteralPath (Join-Path $Ziel $d) -Force
}

# Prüfen
$pruef = Get-Dateiliste $Ziel
$fehler = @($neu.Keys | Where-Object { $pruef[$_] -ne $neu[$_] })
if ($fehler.Count -or $pruef.Count -ne $neu.Count) {
    throw ("Abweichung nach dem Kopieren: " + ($fehler -join ", "))
}
Write-Host "Installiert und geprüft ($($pruef.Count) Dateien). Home Assistant muss neu gestartet werden."
