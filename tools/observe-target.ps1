#requires -Version 7.4
param(
    [Parameter(Mandatory)][string]$Manifest,
    [Parameter(Mandatory)][string]$Build,
    [int]$SetIndex=-1,
    [switch]$RejectInvalid
)
$ErrorActionPreference='Stop'
$PSNativeCommandUseErrorActionPreference=$true
$Manifest=(Resolve-Path -LiteralPath $Manifest).Path
$gen=Split-Path -Parent $Manifest
$cfg=Get-Content -LiteralPath $Manifest -Raw | ConvertFrom-Json -AsHashtable
$board=$cfg.platform.ToLowerInvariant()
$cores=switch($board){'scm7'{1} 'mcm7'{4} default{throw "Unknown board $board"}}
$can=$cfg.modules.Contains('Can')
$mode=$cfg.instances.Can.configurationVariant
$pb=$can -and $mode -in 'postBuildSelectable','postBuildLoadable'
if($pb -and $SetIndex -lt 0){
    $observed=@()
    $identity=(Get-FileHash -LiteralPath "$Build/os.elf").Hash.ToLowerInvariant()
    for($idx=0;$idx -lt $cfg.configurationSets.Count;$idx++){
        $r=& $PSCommandPath -Manifest $Manifest -Build $Build -SetIndex $idx | ConvertFrom-Json -AsHashtable
        if(!$r.ok -or $r.elfSha256 -ne $identity){throw "Inconsistent ELF for set $idx"}
        $observed+=$r
    }
    if(!$observed.Count){throw 'Missing configuration sets'}
    $rejected=$null
    if($mode -eq 'postBuildLoadable' -or $observed.Count -gt 1){
        $bad=& $PSCommandPath -Manifest $Manifest -Build $Build -SetIndex 0 -RejectInvalid | ConvertFrom-Json
        if(!$bad.rejected){throw 'Invalid configuration accepted'}
        $rejected=$true
    }
    if((Get-FileHash -LiteralPath "$Build/os.elf").Hash.ToLowerInvariant() -ne $identity){throw 'ELF changed'}
    $report=[ordered]@{ok=$true;board=$board;mode=$mode;elf='os.elf';elfSha256=$identity;manifestSha256=(Get-FileHash -LiteralPath $Manifest).Hash.ToLowerInvariant();invalidRejected=$rejected;sets=$observed}
    $report|ConvertTo-Json -Depth 12|Set-Content -LiteralPath "$Build/result.json"
    $report|ConvertTo-Json -Depth 12 -Compress
    return
}
if($pb){
    $set=$cfg.configurationSets[$SetIndex]
    $cfg.variant=$set.name
    $cfg.effective=$set.effective
}
if(!$cfg.modules.Contains('Os')){throw 'Missing Os'}
foreach($name in $cfg.modules.Keys){
    if($name -notin 'Os','Can','EcuC','Build'){ throw "No simulation checks for $name" }
}
$period=[int]$cfg.effective.Os.Task.PeriodMs
if($period -lt 1 -or $period -gt 1000){throw 'Target test supports periods from 1 to 1000 ms'}
$window=[Math]::Max(5,[Math]::Ceiling(200/$period))*$period
$warmup=500+2*$period
$steps=[int]($window/$period)
$dir=(Resolve-Path -LiteralPath $Build).Path
$elf=Join-Path $dir 'os.elf'
if(& arm-none-eabi-nm -u $elf){throw 'Unresolved symbols'}
$symbols=@{}
foreach($line in (& arm-none-eabi-nm $elf)){
    if($line -match '^([0-9a-fA-F]+) [A-Za-z] (\w+)$'){
        $symbols[$Matches[2]]=[Convert]::ToUInt32($Matches[1],16)
    }
}
$fields=[ordered]@{OsDemo_Count=$cores;AutoBsw_Status=$cores}
if($can){
    foreach($name in 'Demo_Tx','Demo_Confirm','Demo_Rx','Demo_TxIrq','Demo_RxIrq'){$fields[$name]=2}
    $fields.Demo_Errors=1
    $fields.Demo_Route=4
}
foreach($name in @($fields.Keys)+@('StartOS','nx_start','__start',$cfg.effective.Os.Task.Callback)){
    if(!$symbols.ContainsKey($name)){throw "Missing $name"}
}
$work=Join-Path $dir 'smoke'
if($pb){$work=Join-Path $dir "set-$SetIndex"}
if($RejectInvalid){$work=Join-Path $dir 'invalid'}
$registers=[ordered]@{}
$blocked=@($false,$false)
if($can){
    foreach($ctrl in $cfg.effective.Can.Controller){
        $i=[int]$ctrl.Id
        $rate=$ctrl.CanControllerBaudRate ?? 500
        $mask=$ctrl.CanHwFilterMask ?? 0
        $code=$ctrl.CanHwFilterCode ?? 0
        $id=if($i -eq 0){0x18DAF110}else{0x321}
        $blocked[$i]=(($id -bxor $code) -band $mask) -ne 0
        foreach($item in @(@(48,$rate),@(52,$code),@(56,$mask))){
            $addr=0x40010000+4096*$i+$item[0]
            $registers["$addr"]=$item[1]
        }
    }
}
[IO.Directory]::CreateDirectory($work)|Out-Null
$platform=Get-Content -Raw -LiteralPath "$PSScriptRoot/target/$board.repl"
$lines=@('mach create')
if($can){
    Copy-Item -LiteralPath "$PSScriptRoot/target/TestMailbox.cs" -Destination $work
    $lines+='include @TestMailbox.cs'
    $nvic=if($cores -eq 1){'nvic'}else{'nvic0'}
    $platform+="`ncan0: CAN.TestMailbox @ sysbus 0x40010000`n    -> $nvic@0`ncan1: CAN.TestMailbox @ sysbus 0x40011000`n    -> $nvic@1`n"
}
if($pb){$platform+="`nvariantSelector: Memory.MappedMemory @ sysbus 0x40012000`n    size: 0x400`n"}
$platform|Set-Content -LiteralPath "$work/board.repl" -Encoding ascii
$lines+=@('machine LoadPlatformDescription @board.repl','sysbus LoadELF @../os.elf')
if($pb){
    if($cfg.configurationSets.Count -gt 1){
        $choice=if($RejectInvalid -and $mode -eq 'postBuildSelectable'){$cfg.configurationSets.Count}else{$SetIndex}
        $lines+="sysbus WriteDoubleWord 0x40012000 $choice"
    }
    if($mode -eq 'postBuildLoadable'){
        $offset=0
        foreach($item in $cfg.configurationSets){
            $image=if($cfg.Contains('firmwareVariants')){"generated/Can_PBcfg_$($item.name).bin"}else{"generated/Can_PBcfg.bin"}
            if($item.name -notmatch '^[A-Za-z0-9_]+$' -or (Get-FileHash -LiteralPath "$gen/$image").Hash -ne $cfg.sha256[$image]){throw 'Invalid PB image'}
            $bytes=[IO.File]::ReadAllBytes("$gen/$image")
            if($bytes.Length -ne 36){throw 'Wrong image size'}
            if($RejectInvalid -and $offset -eq 0){$bytes[8]=$bytes[8] -bxor 1}
            [IO.File]::WriteAllBytes("$work/can$offset.bin",$bytes)
            $lines+=('sysbus LoadBinary @can{0}.bin 0x{1:X}' -f $offset,(0x007FF000+$offset))
            $offset+=36
        }
    }
}
if($cores -gt 1){
    Copy-Item -LiteralPath "$PSScriptRoot/target/autoc_core_release.py" -Destination $work
    $lines+='include @autoc_core_release.py'
    foreach($i in 0..3){$lines+="sysbus.coreid$i WriteDoubleWord 0 $i"}
    foreach($i in 0..3){$lines+="sysbus.cpu$i Reset"}
    foreach($i in 1..3){$lines+="sysbus.cpu$i IsHalted true"}
    $lines+='autoc_core_release'
}
if($can){
    $lines+=@('emulation CreateCANHub "bus"','connector Connect sysbus.can0 bus','connector Connect sysbus.can1 bus')
}
foreach($ms in $warmup,$window,$window){
    $time=($ms/1000.0).ToString('F3',[cultureinfo]::InvariantCulture)
    $lines+="emulation RunFor ""$time"""
    $lines+='echo "SAMPLE"'
    foreach($key in $fields.Keys){
        for($i=0;$i -lt $fields[$key];$i++){
            if($key -eq 'AutoBsw_Status'){
                $lines+=('sysbus ReadByte 0x{0:X}' -f ($symbols[$key]+$i))
            }else{
                $lines+=('sysbus ReadDoubleWord 0x{0:X}' -f ($symbols[$key]+4*$i))
            }
        }
    }
    foreach($addr in $registers.Keys){$lines+="sysbus ReadDoubleWord $addr"}
    $lines+='echo "END_SAMPLE"'
}
$lines+='quit'
$lines|Set-Content -Encoding ascii -LiteralPath "$work/check.resc"
# Renode's console saves a per-user history file without interprocess locking.
$mutex=[Threading.Mutex]::new($false,'Local\AutoBswRenodeConsole')
$locked=$false
try {
    try { $locked=$mutex.WaitOne([TimeSpan]::FromMinutes(5)) }
    catch [Threading.AbandonedMutexException] { $locked=$true }
    if(!$locked){throw 'Timed out waiting for the Renode console'}
    $run=Start-Process -FilePath (Get-Command renode.exe).Source -WorkingDirectory $work -WindowStyle Hidden -PassThru -ArgumentList '--disable-xwt --console --plain -e "include @check.resc"' -RedirectStandardOutput "$work/run.log" -RedirectStandardError "$work/error.log"
    if(!$run.WaitForExit(180000)){
        $run.Kill($true)
        throw "Simulation timed out. See $work/run.log"
    }
} finally {
    if($locked){$mutex.ReleaseMutex()}
    $mutex.Dispose()
}
if($run.ExitCode -ne 0){throw "Simulation failed. See $work/error.log"}
$log=Get-Content -Raw -LiteralPath "$work/run.log"
$blocks=[regex]::Matches($log,'(?ms)^SAMPLE\s+(.*?)^END_SAMPLE')
if($blocks.Count -ne 3 -or $log -match '\[(ERROR|FATAL)\]'){throw "Invalid simulation output. See $work/run.log"}
$checks=@()
foreach($block in $blocks){
    $values=@([regex]::Matches($block.Groups[1].Value,'(?m)^0x([0-9a-fA-F]+)\s*$')|ForEach-Object {[Convert]::ToUInt32($_.Groups[1].Value,16)})
    if($values.Count -ne (($fields.Values|Measure-Object -Sum).Sum+$registers.Count)){throw 'Incomplete observation'}
    $sample=[ordered]@{}
    $off=0
    foreach($key in $fields.Keys){
        $next=$off+$fields[$key]
        $sample[$key]=@($values[$off..($next-1)])
        $off=$next
    }
    $sample.Registers=@()
    foreach($addr in $registers.Keys){
        $expected=if($RejectInvalid){0}else{$registers[$addr]}
        if($values[$off] -ne $expected){throw "CAN register $addr expected $expected, found $($values[$off])"}
        $sample.Registers+=$values[$off++]
    }
    $checks+=$sample
}
$checks | ConvertTo-Json -Depth 6|Set-Content -LiteralPath "$work/observations.json"
if($RejectInvalid){
    foreach($sample in $checks){
        if(!$sample.AutoBsw_Status[0] -or ($sample.Demo_Tx|Measure-Object -Sum).Sum -ne 0){throw 'Startup did not reject bad configuration'}
    }
    @{rejected=$true}|ConvertTo-Json -Compress
    return
}
foreach($sample in $checks){
    if(($sample.AutoBsw_Status | Measure-Object -Sum).Sum -ne 0){throw 'OS reported an error'}
    if(!$can){continue}
    if($sample.Demo_Errors[0] -ne 0){throw "CAN frame or callback mismatch $($sample.Demo_Errors[0])"}
    foreach($ctrl in $cfg.effective.Can.Controller){
        $i=[int]$ctrl.Id
        if($sample.Demo_Route[$i] -ne $ctrl.Hth -or $sample.Demo_Route[$i+2] -ne $ctrl.Hrh){throw "CAN $i routing mismatch"}
        foreach($pair in @('Demo_Confirm Demo_TxIrq','Demo_Rx Demo_RxIrq')){
            $n,$irq=$pair.Split(' ')
            $count=$sample[$n][$i]
            $expected=if($ctrl.Mode['$choice'] -eq 'Interrupt'){$count}else{0}
            if($sample[$irq][$i] -ne $expected){throw "CAN $i wrong callback context $n"}
            if($n -eq 'Demo_Rx' -and $blocked[$i]){
                if($count -ne 0){throw "Filtered CAN $i frame delivered"}
                continue
            }
            if([Math]::Abs([long]$count-[long]$sample.OsDemo_Count[0]) -gt 1){throw "CAN $i $n missing callbacks"}
        }
    }
}
for($j=1;$j -lt $checks.Count;$j++){
    foreach($name in 'OsDemo_Count','Demo_Tx','Demo_Confirm','Demo_Rx'){
        if(!$fields.Contains($name)){continue}
        for($i=0;$i -lt $fields[$name];$i++){
            $delta=$checks[$j][$name][$i]-$checks[$j-1][$name][$i]
            $required=if($name -eq 'Demo_Rx' -and $blocked[$i]){0}else{$steps}
            if($delta -ne $required){throw "$name index $i made $delta calls in $window ms, expected $required"}
        }
    }
}
$report=[ordered]@{ok=$true;board=$board;variant=$cfg.variant;manifestSha256=(Get-FileHash -LiteralPath $Manifest).Hash.ToLowerInvariant();elf='os.elf';elfSha256=(Get-FileHash -LiteralPath $elf).Hash.ToLowerInvariant();periodMs=$period;warmupMs=$warmup;windowMs=$window;observations=$checks}
$report|ConvertTo-Json -Depth 8|Set-Content -LiteralPath "$work/result.json"
$report|ConvertTo-Json -Depth 8 -Compress
