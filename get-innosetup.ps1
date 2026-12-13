# Gets Inno Setup (the installer builder) in portable mode into .tools\innosetup.
# Nothing is installed system-wide.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$tools = Join-Path $PSScriptRoot '.tools'
$dest  = Join-Path $tools 'innosetup'
$setup = Join-Path $tools 'innosetup-setup.exe'
New-Item -ItemType Directory -Force $tools | Out-Null

function Test-Exe($path) {
  # A real Windows program is over 1 MB here and starts with the bytes "MZ"
  if (-not (Test-Path $path)) { return $false }
  if ((Get-Item $path).Length -lt 1MB) { return $false }
  $fs = [IO.File]::OpenRead($path); $buf = New-Object byte[] 2
  [void]$fs.Read($buf, 0, 2); $fs.Close()
  return ($buf[0] -eq 0x4D -and $buf[1] -eq 0x5A)
}

if (-not (Test-Exe $setup)) {
  if (Test-Path $setup) { Remove-Item $setup -Force }   # remove a broken earlier download

  $urls = @()
  try {
    $rel = Invoke-RestMethod 'https://api.github.com/repos/jrsoftware/issrc/releases/latest' -UseBasicParsing
    $asset = $rel.assets | Where-Object { $_.name -like 'innosetup-*.exe' } | Select-Object -First 1
    if ($asset) { $urls += $asset.browser_download_url }
  } catch { Write-Host "  Could not check GitHub: $($_.Exception.Message)" }
  $urls += 'https://jrsoftware.org/download.php/is.exe?site=1'
  $urls += 'https://jrsoftware.org/download.php/is.exe?site=2'

  foreach ($u in $urls) {
    Write-Host "Downloading Inno Setup from $u"
    try { Invoke-WebRequest $u -OutFile $setup -UseBasicParsing } catch { Write-Host "  Failed: $($_.Exception.Message)" }
    if (Test-Exe $setup) { break }
    Write-Host '  That download was not a valid program, trying the next source...'
    if (Test-Path $setup) { Remove-Item $setup -Force }
  }
}

if (-not (Test-Exe $setup)) {
  throw @"
Could not download Inno Setup automatically (your network may block it).
Fix: download the installer manually from https://jrsoftware.org/isdl.php ,
save it as  $setup
and run build.bat again.
"@
}

Unblock-File $setup
Write-Host 'Unpacking Inno Setup into .tools\innosetup ...'
$p = Start-Process -Wait -PassThru -FilePath $setup -ArgumentList @(
  '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', '/CURRENTUSER', '/PORTABLE=1', "/DIR=""$dest""")
if (-not (Test-Path (Join-Path $dest 'ISCC.exe'))) {
  throw "Inno Setup did not unpack to $dest (exit code $($p.ExitCode))."
}
Remove-Item $setup -Force
Write-Host 'Inno Setup ready.'
