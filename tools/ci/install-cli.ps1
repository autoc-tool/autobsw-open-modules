#requires -Version 7.4
param([Parameter(Mandatory)][string]$Tag)
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
if (!$env:RUNNER_TEMP -or !$env:GITHUB_ENV) { throw 'Missing GitHub Actions environment' }
$bin = Join-Path $env:RUNNER_TEMP 'cli'
$exe = python -B "$PSScriptRoot/cli_release.py" install $Tag $bin
if ($exe -ne (Join-Path $bin 'autobsw.exe') -or !(Test-Path -LiteralPath $exe -PathType Leaf)) {
    throw 'Unexpected CLI installation path'
}
Add-Content -LiteralPath $env:GITHUB_ENV -Value "AUTOBSW_EXE=$exe" -Encoding utf8
