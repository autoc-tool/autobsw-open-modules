#requires -Version 7.4
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
if (!$env:RUNNER_TEMP -or !$env:GITHUB_ENV) { throw 'Missing GitHub Actions environment' }
$url = 'https://github.com/autoc-tool/autobsw-open-modules/releases/download/ci-cli-v0.1.0/autobsw-0.1.0-windows-x64.zip'
$expected = 'b3e8539b12be1b56b30dbb111ab8216a7842ef8a637c58e99fa195aa50fa2ae4'
$zip = Join-Path $env:RUNNER_TEMP 'cli.zip'
$bin = Join-Path $env:RUNNER_TEMP 'cli'
curl.exe --fail --silent --show-error --location --proto '=https' --proto-redir '=https' --retry 3 --retry-all-errors --connect-timeout 30 --max-time 180 --output $zip $url
if ((Get-FileHash -Algorithm SHA256 -LiteralPath $zip).Hash -ne $expected) {
    throw 'AutoBsw CLI archive SHA256 mismatch'
}
Expand-Archive -LiteralPath $zip -DestinationPath $bin
$exe = (Get-Item -LiteralPath (Join-Path $bin 'autobsw.exe')).FullName
Add-Content -LiteralPath $env:GITHUB_ENV -Value "AUTOBSW_EXE=$exe" -Encoding utf8
