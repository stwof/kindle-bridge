<#
.SYNOPSIS
  Check Authenticode signatures of executables / installers and print a verdict.

.DESCRIPTION
  Verdicts:
    Valid         - signature valid and trusted. SmartScreen will not block.
    UnknownError  - signature present but chain untrusted (self-signed / test cert).
                    Replace with an OV/EV certificate for public distribution.
    NotSigned     - no signature at all.
    HashMismatch  - file changed after signing (broken).

  Use -Expect Valid in release pipelines: exit code 1 if anything is not Valid.

  NOTE: keep this file ASCII-only (Windows PowerShell 5.1 reads .ps1 as ANSI).

.EXAMPLE
  ./_tools/verify-signature.ps1 -Path "app\src-tauri\target\release\bundle\nsis\Kindle Bridge_0.1.0_x64-setup.exe"

.EXAMPLE
  ./_tools/verify-signature.ps1 -Path "setup.exe","app.exe","kb-core.exe" -Expect Valid
#>
param(
    [Parameter(Mandatory = $true)][string[]]$Path,
    [string]$Expect = ""
)

# When invoked via "powershell -File", array parameters arrive as one
# comma-joined string, so split on commas here.
$items = $Path | ForEach-Object { $_ -split ',' } | ForEach-Object { $_.Trim() } | Where-Object { $_ }

foreach ($p in $items) {
    Write-Host ""
    Write-Host "file: $p"
    if (-not (Test-Path -LiteralPath $p)) {
        Write-Host "  MISSING - file not found"
        if ($Expect -eq "Valid") { exit 1 }
        continue
    }
    $sig = Get-AuthenticodeSignature -LiteralPath $p
    $status = $sig.Status.ToString()
    $signer = if ($sig.SignerCertificate) { $sig.SignerCertificate.Subject } else { "-" }
    $tsExpiry = if ($sig.TimeStamperCertificate) { $sig.TimeStamperCertificate.NotAfter.ToString("yyyy-MM-dd") } else { "none" }

    Write-Host ("  status: {0}" -f $status)
    Write-Host ("  signer: {0}" -f $signer)
    Write-Host ("  timestamp expires: {0}" -f $tsExpiry)

    switch ($status) {
        "Valid"        { Write-Host "  OK: trusted signature (SmartScreen will not block)." }
        "UnknownError" { Write-Host "  SIGNED but chain untrusted (self-signed / test cert). Replace with OV/EV cert." }
        "NotSigned"    { Write-Host "  NO SIGNATURE." }
        "HashMismatch" { Write-Host "  BROKEN: file modified after signing." }
        default        { Write-Host "  UNEXPECTED: $status - inspect manually." }
    }

    if ($Expect -eq "Valid" -and $status -ne "Valid") {
        Write-Host ""
        Write-Host "FAILED: expected Valid but got $status."
        exit 1
    }
}

Write-Host ""
if ($Expect -eq "Valid") {
    Write-Host "ALL PASS: every file has a trusted (Valid) signature."
}
