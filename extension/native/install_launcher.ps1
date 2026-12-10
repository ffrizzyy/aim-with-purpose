#Requires -Version 5.1
<#
  One-time registration so the Aim with Purpose extension can start the app.

  Usage:
    install_launcher.bat                                  (finds the exe automatically)
    install_launcher.bat "C:\path\to\Aim with Purpose.exe" (custom exe)
    install_launcher.bat -ExtensionId <id>                 (custom extension id)
    install_launcher.bat -Uninstall

  Writes only to %LOCALAPPDATA% and HKCU. No admin rights needed.
#>
param(
    [Parameter(Position = 0)][string]$ExePath,
    [string]$ExtensionId,
    [switch]$Uninstall
)

$ErrorActionPreference = "Stop"
$HostName = "com.aimwithpurpose.launcher"
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$InstallDir = Join-Path $env:LOCALAPPDATA "Aim with Purpose\native"
$ManifestPath = Join-Path $InstallDir "$HostName.json"
$RegRoots = @(
    "HKCU:\Software\Microsoft\Edge\NativeMessagingHosts",
    "HKCU:\Software\Google\Chrome\NativeMessagingHosts"
)

if ($Uninstall) {
    foreach ($root in $RegRoots) {
        $key = Join-Path $root $HostName
        if (Test-Path $key) { Remove-Item $key -Recurse -Force }
    }
    if (Test-Path $ManifestPath) { Remove-Item $ManifestPath -Force }
    Write-Host "Aim with Purpose launcher removed." -ForegroundColor Green
    exit 0
}

$ExtDir = Split-Path -Parent $ScriptDir

function Find-AppExe {
    $names = @("Aim with Purpose.exe", "Aim-with-Purpose.exe")
    $folders = @("Aim with Purpose", "Aim-with-Purpose")
    $dirs = @()
    foreach ($d in @($ExtDir, (Split-Path -Parent $ExtDir), (Split-Path -Parent (Split-Path -Parent $ExtDir)))) {
        if (-not $d) { continue }
        $dirs += $d
        $dirs += (Join-Path $d "dist")
    }
    $dirs += (Join-Path $env:USERPROFILE "Downloads")
    $dirs += (Join-Path $env:USERPROFILE "Desktop")
    # Folder builds first: they start in about a second.
    foreach ($d in $dirs) {
        foreach ($f in $folders) {
            foreach ($n in $names) {
                $p = Join-Path (Join-Path $d $f) $n
                if (Test-Path $p) { return [IO.Path]::GetFullPath($p) }
            }
        }
    }
    # Legacy single-file exe.
    foreach ($d in $dirs) {
        foreach ($n in $names) {
            $p = Join-Path $d $n
            if (Test-Path $p) { return [IO.Path]::GetFullPath($p) }
        }
    }
    # Whatever was registered before, if it still exists.
    if (Test-Path $ManifestPath) {
        try {
            $old = (Get-Content $ManifestPath -Raw | ConvertFrom-Json).path
            if ($old -and (Test-Path $old)) { return $old }
        } catch {}
    }
    return $null
}

if (-not $ExePath) {
    $ExePath = Find-AppExe
    if (-not $ExePath) {
        Write-Host "Couldn't find Aim with Purpose.exe automatically. Looked in:" -ForegroundColor Red
        Write-Host "  the extension folder, its parent folders, their dist\ subfolders,"
        Write-Host "  $env:USERPROFILE\Downloads, and $env:USERPROFILE\Desktop"
        Write-Host "Pass the real path instead:"
        Write-Host "  install_launcher.bat `"C:\path\to\Aim with Purpose.exe`""
        exit 1
    }
    Write-Host "Found app: $ExePath"
} else {
    $ExePath = [IO.Path]::GetFullPath($ExePath)
    if (-not (Test-Path $ExePath)) {
        Write-Host "Aim with Purpose.exe not found at:" -ForegroundColor Red
        Write-Host "  $ExePath"
        exit 1
    }
}

# Chrome/Edge derive an unpacked extension's ID from its folder path:
# sha256(UTF-16LE absolute path), first 16 bytes, hex digits mapped 0-f -> a-p.
function Get-ExtensionId([string]$Folder) {
    $abs = [IO.Path]::GetFullPath($Folder).TrimEnd('\', '/')
    $bytes = [Text.Encoding]::Unicode.GetBytes($abs)
    $hash = [Security.Cryptography.SHA256]::Create().ComputeHash($bytes)
    $hex = -join ($hash[0..15] | ForEach-Object { $_.ToString('x2') })
    $alphabet = 'abcdefghijklmnop'
    return -join ($hex.ToCharArray() | ForEach-Object { $alphabet[[Convert]::ToInt32([string]$_, 16)] })
}

if (-not $ExtensionId) {
    if (-not (Test-Path (Join-Path $ExtDir "manifest.json"))) {
        Write-Host "Can't find the extension next to this script:" -ForegroundColor Red
        Write-Host "  $ExtDir"
        Write-Host "Pass its ID instead: install_launcher.bat -ExtensionId <id>"
        exit 1
    }
    $ExtensionId = Get-ExtensionId $ExtDir
}

New-Item -ItemType Directory -Force -Path $InstallDir | Out-Null
$manifest = [ordered]@{
    name            = $HostName
    description     = "Starts Aim with Purpose from the browser extension"
    path            = $ExePath
    type            = "stdio"
    allowed_origins = @("chrome-extension://$ExtensionId/")
}
$json = $manifest | ConvertTo-Json -Depth 4
[IO.File]::WriteAllText($ManifestPath, $json, (New-Object System.Text.UTF8Encoding($false)))

foreach ($root in $RegRoots) {
    $key = Join-Path $root $HostName
    New-Item -Path $key -Force | Out-Null
    Set-ItemProperty -Path $key -Name "(default)" -Value $ManifestPath
}

Write-Host ""
Write-Host "Aim with Purpose launcher installed." -ForegroundColor Green
Write-Host "  App       : $ExePath"
Write-Host "  Extension : $ExtensionId"
Write-Host "  Manifest  : $ManifestPath"
Write-Host ""
Write-Host "If that ID differs from the one on edge://extensions, re-run with -ExtensionId <id>."
Write-Host "Moving the extension folder changes its ID, so re-run this installer after moving it."
Write-Host ""
Write-Host "Now reload the extension (edge://extensions -> Reload) and click Run in the popup."
