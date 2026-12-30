#requires -Version 7.4
param(
    [Parameter(Mandatory)][string]$From,
    [Parameter(Mandatory)][string]$To,
    [uint32]$BaseAddress=0,
    [int]$Size=0
)
$ErrorActionPreference='Stop'
if(!('AutoBswMemImage' -as [type])){Add-Type -Path "$PSScriptRoot/MemImage.cs"}
$src=(Resolve-Path -LiteralPath $From).Path
$dst=$ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($To)
if($src -match '\.bin$' -and $dst -match '\.hex$'){
    [AutoBswMemImage]::Export($src,$dst,$BaseAddress)
}elseif($src -match '\.hex$' -and $dst -match '\.bin$' -and $Size -gt 0){
    [AutoBswMemImage]::Import($src,$dst,$Size,$BaseAddress)
}else{
    throw 'Use BIN to HEX, or HEX to BIN with -Size in bytes'
}
