<#
.SYNOPSIS
  Sign Windows executables (app.exe / NSIS installer) with Authenticode.

.DESCRIPTION
  Certificate sources (first match wins):
    1. PFX file   -> -Pfx + -PfxPassword, or KB_CERT_PFX / KB_CERT_PASSWORD
    2. Cert store -> -Thumbprint, or KB_CERT_THUMBPRINT
    3. Fallback   -> first CodeSigning cert in CurrentUser\My

  A self-signed cert produces Status=UnknownError: the signature IS written,
  but the chain is not trusted. That is expected for a local test. To clear
  SmartScreen you need an OV/EV code signing certificate from a public CA.

  NOTE: keep this file ASCII-only. Windows PowerShell 5.1 reads .ps1 as the
  system ANSI code page when there is no BOM, which garbles non-ASCII text.

.EXAMPLE
  ./_tools/sign-windows.ps1 -Path "app/src-tauri/target/release/app.exe"

.EXAMPLE
  $env:KB_CERT_PFX="C:\certs\kindle-bridge.pfx"
  $env:KB_CERT_PASSWORD="***"
  ./_tools/sign-windows.ps1 -Path "...\_setup.exe" -TimestampServer "http://timestamp.digicert.com"
#>
param(
    [Parameter(Mandatory = $true)][string]$Path,
    [string]$Thumbprint = $env:KB_CERT_THUMBPRINT,
    [string]$Pfx = $env:KB_CERT_PFX,
    [string]$PfxPassword = $env:KB_CERT_PASSWORD,
    [string]$TimestampServer = ""
)

$ErrorActionPreference = "Stop"

$resolved = Resolve-Path -LiteralPath $Path -ErrorAction SilentlyContinue
if (-not $resolved) { throw "File not found: $Path" }
$file = $resolved.Path

$cert = $null
if ($Pfx) {
    if (-not (Test-Path $Pfx)) { throw "PFX not found: $Pfx" }
    $cert = New-Object System.Security.Cryptography.X509Certificates.X509Certificate2(
        (Resolve-Path $Pfx).Path, $PfxPassword)
}
if (-not $cert) {
    $certs = Get-ChildItem Cert:\CurrentUser\My -CodeSigningCert -ErrorAction SilentlyContinue
    if ($Thumbprint) {
        $cert = $certs | Where-Object { $_.Thumbprint -eq $Thumbprint } | Select-Object -First 1
    } else {
        $cert = $certs | Select-Object -First 1
    }
}
if (-not $cert) {
    throw "No code signing certificate. Set KB_CERT_PFX + KB_CERT_PASSWORD, or KB_CERT_THUMBPRINT."
}
if (-not $cert.HasPrivateKey) {
    throw "Certificate has no private key: $($cert.Subject)"
}

Write-Host "signing: $file"
Write-Host "cert:    $($cert.Subject)"

try {
    $params = @{ FilePath = $file; Certificate = $cert }
    if ($TimestampServer) { $params.TimestampServer = $TimestampServer }
    $sig = Set-AuthenticodeSignature @params -ErrorAction Stop
} catch {
    Write-Warning "Timestamped signing failed, retrying without timestamp: $($_.Exception.Message)"
    $sig = Set-AuthenticodeSignature -FilePath $file -Certificate $cert
}

# Compare as string: $sig.Status is an enum and a bare switch on it does not
# reliably match string labels across PowerShell versions.
$status = $sig.Status.ToString()
$sig | Format-List Status, StatusMessage
if ($sig.SignerCertificate) {
    Write-Host "signer:  $($sig.SignerCertificate.Subject)"
}

switch ($status) {
    "Valid" {
        Write-Host "OK: signature is valid and trusted."
        exit 0
    }
    "UnknownError" {
        Write-Host "OK: signature written; chain not trusted (self-signed / root not imported)."
        Write-Host "    Use an OV/EV certificate to clear SmartScreen."
        exit 0
    }
    default {
        Write-Host "FAILED: $status"
        exit 1
    }
}
