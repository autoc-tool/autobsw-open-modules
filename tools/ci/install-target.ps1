#requires -Version 7.4
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true

if ($env:GITHUB_ACTIONS -ne 'true' -or !$env:GITHUB_PATH -or !$env:RUNNER_TEMP) {
    throw 'This script requires a GitHub Actions runner.'
}

function Install-TargetArchive {
    param(
        [string]$Url,
        [string]$Sha256,
        [string]$Executable
    )

    $dir = New-Item -ItemType Directory -Path (Join-Path $env:RUNNER_TEMP ([IO.Path]::GetRandomFileName()))
    $zip = Join-Path $dir.FullName 'tool.zip'
    Write-Host "Downloading $Url"
    curl.exe --fail --silent --show-error --location --proto '=https' --proto-redir '=https' `
        --retry 3 --retry-all-errors --retry-delay 5 --connect-timeout 30 --max-time 300 `
        --output $zip $Url
    if ((Get-FileHash -Algorithm SHA256 -LiteralPath $zip).Hash -ne $Sha256) {
        throw "SHA256 mismatch for $Url"
    }

    7z.exe x -y "-o$($dir.FullName)" $zip
    $tools = @(Get-ChildItem -LiteralPath $dir.FullName -Recurse -File -Filter $Executable)
    if ($tools.Count -ne 1) {
        throw "Expected exactly one $Executable in $Url"
    }
    $bin = $tools[0].DirectoryName
    Add-Content -LiteralPath $env:GITHUB_PATH -Value $bin -Encoding utf8
    $env:PATH = "$bin;$env:PATH"
}

Install-TargetArchive `
    -Url 'https://armkeil.blob.core.windows.net/developer/Files/downloads/gnu-rm/10.3-2021.10/gcc-arm-none-eabi-10.3-2021.10-win32.zip' `
    -Sha256 'd287439b3090843f3f4e29c7c41f81d958a5323aecefcf705c203bfd8ae3f2e7' `
    -Executable 'arm-none-eabi-gcc.exe'

Install-TargetArchive `
    -Url 'https://github.com/renode/renode/releases/download/v1.17.0/renode-1.17.0.windows-portable.zip' `
    -Sha256 '18bcf145422039e8702c3e5f9864c7787561bfd5deb7a3ee6e168ecf19e2b9db' `
    -Executable 'renode.exe'
