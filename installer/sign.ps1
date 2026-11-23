<#
.SYNOPSIS
  给 Kindle Bridge 的主程序与安装包做 Authenticode 签名。

.DESCRIPTION
  需要 Windows SDK 里的 signtool.exe，以及以下任一证书来源：
    · 已导入当前用户证书存储（用 -Subject 或 -Thumbprint 指定）
    · PFX 文件（-Pfx + -Password）
  没配置证书时脚本会直接退出并提示，不会产出「看起来签过」的文件。

.EXAMPLE
  .\installer\sign.ps1 -Path dist\kindle-bridge.exe

.EXAMPLE
  .\installer\sign.ps1 -Path installer\output\kindle-bridge-2.3.0-setup.exe `
      -Pfx C:\keys\kb.pfx -Password "***"
#>
param(
    [Parameter(Mandatory = $true)][string[]]$Path,
    [string]$Thumbprint = "",
    [string]$Subject = "Kindle Bridge",
    [string]$Pfx = "",
    [string]$Password = "",
    [string]$Timestamp = "http://timestamp.digicert.com"
)

$ErrorActionPreference = "Stop"

function Find-SignTool {
    $cmd = Get-Command signtool.exe -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    $roots = @("${env:ProgramFiles(x86)}\Windows Kits\10\bin",
               "$env:ProgramFiles\Windows Kits\10\bin")
    foreach ($root in $roots) {
        if (-not (Test-Path $root)) { continue }
        $hit = Get-ChildItem $root -Recurse -Filter signtool.exe -ErrorAction SilentlyContinue |
               Where-Object { $_.FullName -match 'x64' } |
               Sort-Object FullName -Descending | Select-Object -First 1
        if ($hit) { return $hit.FullName }
    }
    return $null
}

$signTool = Find-SignTool
if (-not $signTool) {
    Write-Error "找不到 signtool.exe，请安装 Windows SDK（含 Signing Tools）。"
    exit 2
}

$targets = @()
foreach ($p in $Path) {
    $items = Get-ChildItem $p -ErrorAction SilentlyContinue
    if (-not $items) { Write-Error "文件不存在：$p"; exit 2 }
    $targets += $items
}

foreach ($file in $targets) {
    $signArgs = @("sign", "/fd", "SHA256", "/tr", $Timestamp, "/td", "SHA256")
    if ($Thumbprint) {
        $signArgs += @("/sha1", $Thumbprint)
    } elseif ($Pfx) {
        $signArgs += @("/f", $Pfx)
        if ($Password) { $signArgs += @("/p", $Password) }
    } else {
        $signArgs += @("/n", $Subject)
    }
    $signArgs += $file.FullName

    Write-Host "签名：$($file.Name)"
    & $signTool @signArgs
    if ($LASTEXITCODE -ne 0) {
        Write-Error "签名失败（exit=$LASTEXITCODE）：$($file.FullName)"
        exit $LASTEXITCODE
    }
    & $signTool verify /pa /v $file.FullName | Out-Null
    if ($LASTEXITCODE -ne 0) {
        Write-Error "验签失败：$($file.FullName)"
        exit $LASTEXITCODE
    }
    Write-Host "  验签通过"
}

Write-Host "完成：$($targets.Count) 个文件已签名。"
