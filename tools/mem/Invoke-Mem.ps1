#requires -Version 7.4
param(
    [Parameter(Mandatory)][string]$Manifest,
    [Parameter(Mandatory)][string]$Elf,
    [Parameter(Mandatory)][string]$Images,
    [ValidateRange(1,60000)][int]$DurationMs=600,
    [switch]$Snapshot,
    [ValidateSet('None','Cold','Restart')][string]$Probe='None'
)
$ErrorActionPreference='Stop'
$PSNativeCommandUseErrorActionPreference=$true
$gen=Split-Path -Parent (Resolve-Path -LiteralPath $Manifest).Path
$cfg=Get-Content -Raw -LiteralPath $Manifest|ConvertFrom-Json -AsHashtable
$board=$cfg.platform.ToLowerInvariant()
if($board -notin 'scm7','mcm7'){throw 'Unknown board'}
$absoluteImages=$ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Images)
$imagesDir=[IO.Directory]::CreateDirectory($absoluteImages).FullName.Replace('\','/')
if($imagesDir -match '["\r\n$]'){throw 'Invalid monitor path'}
$work=[IO.Directory]::CreateTempSubdirectory('autobsw-flash-').FullName
$platform=Get-Content -LiteralPath "$PSScriptRoot/../target/$board.repl" -Raw
Copy-Item -LiteralPath "$gen/runtime/mem/src/VirtualFlash.cs" -Destination $work
Copy-Item -LiteralPath $Elf -Destination "$work/os.elf"
$lines=@('mach create','include @VirtualFlash.cs','machine LoadPlatformDescription @board.repl')
$saves=@()
$devices=@()
foreach($name in $cfg.instances.Keys){
    if($cfg.instances[$name].moduleType -ne 'Mem'){continue}
    if($name -cnotmatch '^[A-Za-z][A-Za-z0-9_]*$'){throw 'Invalid instance name'}
    $platform+="`n"+(Get-Content -Raw -LiteralPath "$gen/generated/mem/$name.repl")
    foreach($d in $cfg.effective[$name].MemInstance){
        $id=[uint16]$d.MemInstanceId
        $node="sysbus.flash_${name}_$id"
        $path="$imagesDir/${name}_$id.bin"
        $devices+=$node
        if($d.Persistence -eq 'Volatile'){continue}
        if(Test-Path -LiteralPath $path){
            if((Get-Item -LiteralPath $path).Length -ne $d.Size){throw "Invalid image size $path"}
        }elseif($d.Persistence -eq 'ReadOnly'){throw "Missing read-only image $path"}
        $lines+="$node Attach `"$path`""
        if($Snapshot -and $d.Persistence -eq 'Snapshot'){$saves+="$node SaveSnapshot"}
    }
}
if(!$devices.Count){throw 'No memory devices'}
if($Probe -ne 'None' -and $devices.Count -ne 2){throw 'Expected the two reference devices'}
if($Probe -eq 'Cold' -and (Get-ChildItem -LiteralPath $imagesDir -Filter '*.bin' -File)){
    throw 'The cold probe requires a fresh directory'
}
$platform|Set-Content -LiteralPath "$work/board.repl" -Encoding ascii
$lines+='sysbus LoadELF @os.elf'
if($board -eq 'mcm7'){
    Copy-Item -LiteralPath "$PSScriptRoot/../target/autoc_core_release.py" -Destination $work
    $lines+='include @autoc_core_release.py'
    foreach($i in 0..3){$lines+="sysbus.coreid$i WriteDoubleWord 0 $i"}
    foreach($i in 0..3){$lines+="sysbus.cpu$i Reset"}
    foreach($i in 1..3){$lines+="sysbus.cpu$i IsHalted true"}
    $lines+='autoc_core_release'
}
$seconds=($DurationMs/1000.0).ToString('F3',[cultureinfo]::InvariantCulture)
$lines+="emulation RunFor `"$seconds`""
if($Probe -ne 'None'){
    $symbols=@{}
    foreach($line in (& arm-none-eabi-nm $Elf)){
        if($line -match '^([0-9a-fA-F]+) [A-Za-z] (MemDemo_\w+)$'){$symbols[$Matches[2]]='0x'+$Matches[1]}
    }
    foreach($s in 'Phase','Failure','Command','Cycles'){
        if(!$symbols.ContainsKey("MemDemo_$s")){throw 'Expected memory reference application'}
    }
    $sample=@('echo "MEM_SAMPLE"', "sysbus ReadDoubleWord $($symbols.MemDemo_Phase)",
        "sysbus ReadDoubleWord $($symbols.MemDemo_Failure)", "sysbus ReadDoubleWord $($symbols.MemDemo_Cycles)", 'echo "END_SAMPLE"')
    $lines+=$sample
    if($Probe -eq 'Cold'){
        $expected=@(100,101,102,103,103)
        $command=0
        foreach($fault in 'FailNextWrite','FailNextErase','StallNext'){
            ++$command
            $lines+="sysbus.flash_Mem_Internal_0 $fault"
            $lines+="sysbus WriteDoubleWord $($symbols.MemDemo_Command) $command"
            $lines+='emulation RunFor "0.120"'
            $lines+=$sample
        }
        # Submit an erase while paused, then cut power before its scheduled commit.
        $dev=$cfg.effective.Mem_Internal.MemInstance[0]
        $reg=$dev.BaseAddress+$dev.Size
        $lines+=@("sysbus WriteDoubleWord $($reg+8) 0","sysbus WriteDoubleWord $($reg+12) $($dev.SectorSize)",
            "sysbus WriteDoubleWord $($reg+16) 2",'echo "CUT"', "sysbus ReadDoubleWord $($reg+4)",
            'sysbus.flash_Mem_Internal_0 PowerCut','emulation RunFor "0.060"',
            "sysbus ReadDoubleWord $($reg+4)","sysbus ReadDoubleWord $($dev.BaseAddress)",'echo "END_CUT"')
        $lines+=$sample
    }else{$expected=@(200)}
}
$lines+=$saves
$lines+=@('echo "MEM_FINISHED"','quit')
$lines|Set-Content -LiteralPath "$work/run.resc" -Encoding utf8
# Only one emulation may update a given image directory at a time.
$lock=[IO.File]::Open("$imagesDir/.mem.lock",'OpenOrCreate','ReadWrite','None')
try {
    $p=Start-Process -WindowStyle Hidden -PassThru -FilePath (Get-Command renode.exe).Source -WorkingDirectory $work -ArgumentList '--disable-xwt --console --plain -e "include @run.resc"' -RedirectStandardOutput "$work/run.log" -RedirectStandardError "$work/error.log"
    if(!$p.WaitForExit(90000)){$p.Kill($true);throw "Renode timeout $work"}
} finally { $lock.Dispose() }
# Renode's asynchronous info logger can interrupt a hexadecimal word mid-line.
$log=Get-Content -Raw -LiteralPath "$work/run.log"
$log=$log -replace '\[\d{2}:\d{2}:\d{2}\.\d+\] \[INFO\] [^\r\n]*\r?\n',''
$log=$log.Replace("`r","`n")
if($p.ExitCode -ne 0 -or $log -notmatch 'MEM_FINISHED' -or $log -match '\[(ERROR|FATAL)\]|There was an error'){throw "Renode failed $work"}
$observations=@()
if($Probe -ne 'None'){
    $samples=[regex]::Matches($log,'(?ms)^MEM_SAMPLE\s+(.*?)^END_SAMPLE')
    if($samples.Count -ne $expected.Count){throw "Incomplete samples $work"}
    $previous=0
    for($i=0;$i -lt $samples.Count;$i++){
        $values=@([regex]::Matches($samples[$i].Groups[1].Value,'(?m)^0x([0-9a-fA-F]+)\s*$')|ForEach-Object {[Convert]::ToUInt32($_.Groups[1].Value,16)})
        if($values.Count -ne 3 -or $values[0] -ne $expected[$i] -or $values[1] -ne 0 -or $values[2] -le $previous){
            throw "Unexpected phase, failure line or cycles: $values. Expected phase $($expected[$i]). See $work"
        }
        $previous=$values[2]
        $observations+=[ordered]@{phase=$values[0];failure=$values[1];cycles=$values[2]}
    }
    if($Probe -eq 'Cold'){
        $cut=[regex]::Match($log,'(?ms)^CUT\s+(.*?)^END_CUT').Groups[1].Value
        $words=@([regex]::Matches($cut,'(?m)^0x([0-9a-fA-F]+)\s*$')|ForEach-Object {[Convert]::ToUInt32($_.Groups[1].Value,16)})
        if($words.Count -ne 3 -or $words[0] -ne 1 -or $words[1] -ne 0 -or $words[2] -ne 0x463F3831){
            throw "Power cut test failed $work"
        }
    }
}
[ordered]@{board=$board;probe=$Probe;devices=$devices;images=$imagesDir;observations=$observations;log="$work/run.log"}|ConvertTo-Json -Depth 6 -Compress
