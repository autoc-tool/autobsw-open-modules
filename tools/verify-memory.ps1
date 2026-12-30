#requires -Version 7.4
param(
    [Parameter(Mandatory)][string]$Manifest,
    [Parameter(Mandatory)][string]$Build
)
$ErrorActionPreference='Stop'
$PSNativeCommandUseErrorActionPreference=$true
$Manifest=(Resolve-Path -LiteralPath $Manifest).Path
$gen=Split-Path -Parent $Manifest
$model=Get-Content -LiteralPath $Manifest -Raw|ConvertFrom-Json -AsHashtable
if(!$model.modules.Build -or !$model.modules.Os -or
   !$model.modules.Mem_Internal -or !$model.modules.Mem_External -or
   !$model.modules.MemAcc -or $model.modules.Count -ne 5 -or
   $model.effective.Build.Profile.Application -ne 'External' -or $model.effective.Build.Profile.Output -ne 'Elf'){
    throw 'This runner requires the supplied memory reference profile'
}
if(Test-Path -LiteralPath $Build){throw 'Expected a new build directory'}
$dir=(New-Item -ItemType Directory -Path $Build).FullName
$log="$dir/build.log"
try {
    cmake -S "$gen/generated/build" -B $dir -G Ninja "-DBSW_APP:FILEPATH=$PSScriptRoot/mem/MemDemo.c" *> $log
    cmake --build $dir --parallel 10 >> $log 2>&1
} catch { throw "Build failed. See $log. $_" }
$elf="$dir/os.elf"
& "$PSScriptRoot/check-elf.ps1" -Manifest $Manifest -Build $dir
$images="$dir/images"
$run=@{Manifest=$Manifest;Elf=$elf;Images=$images}
$observations=[ordered]@{}
$hashes=[ordered]@{}
foreach($probe in 'Cold','Restart'){
    $result=& "$PSScriptRoot/mem/Invoke-Mem.ps1" @run -Probe $probe |ConvertFrom-Json
    Copy-Item -LiteralPath $result.log -Destination "$dir/$probe.log"
    $observations[$probe]=$result.observations
    foreach($name in 'Mem_Internal','Mem_External'){
        $cfg=$model.effective[$name].MemInstance[0]
        $file="$images/${name}_0"
        $hash=(Get-FileHash -LiteralPath "$file.bin").Hash
        if($probe -eq 'Restart'){
            if($hash -ne $hashes[$name]){throw "Unexpected change after restart: $name"}
            continue
        }
        # Independently reconstruct every byte, including erased gaps.
        $expected=[byte[]]::new($cfg.Size)
        [Array]::Fill[byte]($expected,255)
        $i=[int]($name -eq 'Mem_External')
        for($j=0;$j -lt 2*$cfg.PageSize;$j++){
            $expected[4096*$i+$j]=[byte]((49+79*$i+7*$j) -band 255)
        }
        if([Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($expected)) -ne $hash){
            throw "Unexpected image content: $name"
        }
        $hashes[$name]=$hash
        & "$PSScriptRoot/mem/Convert-MemImage.ps1" -From "$file.bin" -To "$file.hex" -BaseAddress $cfg.BaseAddress
        & "$PSScriptRoot/mem/Convert-MemImage.ps1" -From "$file.hex" -To "$file.restored.bin" -BaseAddress $cfg.BaseAddress -Size $cfg.Size
        if((Get-FileHash -LiteralPath "$file.restored.bin").Hash -ne $hash){throw "HEX mismatch: $name"}
    }
}
$report=[ordered]@{
    ok=$true; board=$model.platform; variant=$model.variant; elf='os.elf'
    manifestSha256=(Get-FileHash -LiteralPath $Manifest).Hash.ToLowerInvariant()
    elfSha256=(Get-FileHash -LiteralPath $elf).Hash.ToLowerInvariant()
    imageSha256=$hashes; observations=$observations
}
$report|ConvertTo-Json -Depth 8|Set-Content -LiteralPath "$dir/result.json" -Encoding utf8
$report|ConvertTo-Json -Depth 8 -Compress
