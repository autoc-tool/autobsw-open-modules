#requires -Version 7.4
param(
    [Parameter(Mandatory)][ValidateSet('scm7','mcm7')][string]$Board,
    [Parameter(Mandatory)][string]$Build,
    [ValidateRange(1,100)][int]$PeriodMs=10
)
$ErrorActionPreference='Stop'
$PSNativeCommandUseErrorActionPreference=$true
$dir=(Resolve-Path -LiteralPath $Build).Path
$elf=Join-Path $dir 'firmware/os.elf'
$cores=if($Board -eq 'mcm7'){4}else{1}
$symbols=@{}
foreach($line in (& arm-none-eabi-nm $elf)){
    if($line -match '^([0-9a-fA-F]+) [A-Za-z] (\w+)$'){
        $symbols[$Matches[2]]=[Convert]::ToUInt32($Matches[1],16)
    }
}
foreach($name in 'OsDemo_Count','AutoBsw_Status','StartOS','nx_start','__start'){
    if(!$symbols.ContainsKey($name)){throw "Missing $name"}
}
if(& arm-none-eabi-nm -u $elf){throw 'Unresolved symbols'}
$work=Join-Path $dir 'smoke'
[IO.Directory]::CreateDirectory($work)|Out-Null
Copy-Item -LiteralPath "$PSScriptRoot/$Board/$Board.repl" -Destination $work
$lines=@('mach create',"machine LoadPlatformDescription @$Board.repl",'sysbus LoadELF @../firmware/os.elf')
if($cores -gt 1){
    Copy-Item -LiteralPath "$PSScriptRoot/$Board/autoc_core_release.py" -Destination $work
    $lines+='include @autoc_core_release.py'
    foreach($i in 0..3){$lines+="sysbus.coreid$i WriteDoubleWord 0 $i"}
    foreach($i in 0..3){$lines+="sysbus.cpu$i Reset"}
    foreach($i in 1..3){$lines+="sysbus.cpu$i IsHalted true"}
    $lines+='autoc_core_release'
}
# Allow time for RAM initialization, startup synchronization and first dispatch.
foreach($time in '0.500','0.200','0.200'){
    $lines+="emulation RunFor ""$time"""
    $lines+='echo "SAMPLE"'
    for($i=0;$i -lt $cores;$i++){
        $lines+=('sysbus ReadDoubleWord 0x{0:X}' -f ($symbols.OsDemo_Count+4*$i))
    }
    for($i=0;$i -lt $cores;$i++){
        $lines+=('sysbus ReadByte 0x{0:X}' -f ($symbols.AutoBsw_Status+$i))
    }
    $lines+='echo "END_SAMPLE"'
}
$lines+='quit'
$lines|Set-Content -Encoding ascii -LiteralPath "$work/check.resc"
$run=Start-Process -FilePath (Get-Command renode.exe).Source -WorkingDirectory $work -WindowStyle Hidden -PassThru -ArgumentList '--disable-xwt --console --plain -e "include @check.resc"' -RedirectStandardOutput "$work/run.log" -RedirectStandardError "$work/error.log"
if(!$run.WaitForExit(60000)){
    $run.Kill($true)
    throw "Simulation timed out. See $work/run.log"
}
if($run.ExitCode -ne 0){throw "Simulation failed. See $work/error.log"}
$log=Get-Content -Raw -LiteralPath "$work/run.log"
$blocks=[regex]::Matches($log,'(?ms)^SAMPLE\s+(.*?)^END_SAMPLE')
if($blocks.Count -ne 3 -or $log -match '\[(ERROR|FATAL)\]'){throw "Invalid simulation output. See $work/run.log"}
$checks=@()
foreach($block in $blocks){
    $vals=@([regex]::Matches($block.Groups[1].Value,'(?m)^0x([0-9a-fA-F]+)\s*$')|ForEach-Object {[Convert]::ToUInt32($_.Groups[1].Value,16)})
    if($vals.Count -ne 2*$cores -or ($vals[$cores..(2*$cores-1)] | Where-Object {$_ -ne 0} | Measure-Object).Count -gt 0){throw "OS reported an error. See $work/run.log"}
    $checks+=,@($vals[0..($cores-1)])
}
for($i=0;$i -lt $cores;$i++){
    foreach($j in 1..2){
        $delta=$checks[$j][$i]-$checks[$j-1][$i]
        if($delta -lt [math]::Floor(200/$PeriodMs) -or $delta -gt [math]::Ceiling(200/$PeriodMs)){
            throw "CPU $i made $delta calls in 200 ms. Expected period $PeriodMs ms"
        }
    }
}
$report=[ordered]@{board=$Board;elfSha256=(Get-FileHash -LiteralPath $elf).Hash;periodMs=$PeriodMs;timeMs=@(500,700,900);counts=$checks;status=0}
$report|ConvertTo-Json -Depth 5|Set-Content -LiteralPath "$work/result.json"
$report|ConvertTo-Json -Depth 5 -Compress
