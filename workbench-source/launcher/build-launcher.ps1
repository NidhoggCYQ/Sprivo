$ErrorActionPreference = 'Stop'
$launcherDir = $PSScriptRoot
$sourceDir = Split-Path -Parent $launcherDir
$rootDir = Split-Path -Parent $sourceDir

$csc = 'C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe'
if (-not (Test-Path -LiteralPath $csc)) {
    throw "未找到 Windows .NET Framework 编译器：$csc"
}

$srcFile = Join-Path $launcherDir 'SprivoLauncher.cs'
$icoFile = Join-Path $sourceDir 'assets\brand\sprivo.ico'
$outExe = Join-Path $rootDir 'Sprivo.exe'

& $csc /nologo /target:winexe /optimize+ `
    /win32icon:"$icoFile" `
    /out:"$outExe" `
    /reference:System.dll `
    /reference:System.Drawing.dll `
    /reference:System.Windows.Forms.dll `
    "$srcFile"

if ($LASTEXITCODE -ne 0) { throw "编译 Sprivo.exe 失败" }
$info = Get-Item -LiteralPath $outExe
Write-Host "已生成正式启动器：$($info.FullName) ($([math]::Round($info.Length / 1KB, 1)) KB)" -ForegroundColor Green
