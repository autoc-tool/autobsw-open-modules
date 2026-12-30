#requires -Version 7.4
param(
    [Parameter(Mandatory)][string]$Manifest,
    [Parameter(Mandatory)][string]$Build
)
$ErrorActionPreference='Stop'
$PSNativeCommandUseErrorActionPreference=$true
$Manifest=(Resolve-Path -LiteralPath $Manifest).Path
$gen=Split-Path -Parent $Manifest
$cfg=Get-Content -LiteralPath $Manifest -Raw|ConvertFrom-Json -AsHashtable
$source="$gen/runtime/os/src"
if($cfg.modules.Contains('Build')){
    $profile=$cfg.effective.Build.Profile
    if(!$cfg.modules.Contains('Os') -or
       $profile.Output -ne 'Elf' -or $profile.Application -ne 'Demo' -or $profile.LinkerScript -ne 'Board'){
        throw 'The reference check needs Build, Os and Elf/Demo/Board'
    }
    $source="$gen/generated/build"
}elseif(!$cfg.modules.Contains('Os') -or $cfg.modules.Count -ne 1){
    throw 'Select Build for a combined Os project'
}
if(Test-Path -LiteralPath $Build){throw "Build directory exists: $Build"}
$dir=(New-Item -ItemType Directory -Path $Build).FullName
$log=Join-Path $dir 'build.log'
try {
    cmake -S $source -B $dir -G Ninja *> $log
    cmake --build $dir --parallel 12 >> $log 2>&1
} catch {
    throw "Target build failed. See $log. $_"
}
& "$PSScriptRoot/check-elf.ps1" -Manifest $Manifest -Build $dir
& "$PSScriptRoot/observe-target.ps1" -Manifest $Manifest -Build $dir
