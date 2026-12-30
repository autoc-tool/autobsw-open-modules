#requires -Version 7.4
param([string]$Model)
if(!$Model){
    $package=(Get-Content "$PSScriptRoot/../unity/modules.json" -Raw|ConvertFrom-Json).packages.Mem
    $Model="$PSScriptRoot/../../modules/$package/src/VirtualFlash.cs"
}
$ErrorActionPreference='Stop'
$work=[IO.Directory]::CreateTempSubdirectory('flash-modes-').FullName.Replace('\','/')
Copy-Item -LiteralPath $Model -Destination $work
$initial=[byte[]]::new(4096)
[Array]::Fill[byte]($initial,255)
[IO.File]::WriteAllBytes("$work/ReadOnly.bin",$initial)
$modes='Persistent','Snapshot','Volatile','ReadOnly'
$lines=@('mach create','include @VirtualFlash.cs','machine LoadPlatformDescription @devices.repl')
$platform=@()
foreach($i in 0..3){
    $mode=$modes[$i]
    $address=0x10000000+0x10000*$i
    $platform+=@("mem$i`: Memory.VirtualFlash @ sysbus $address",
        "    capacity: 4096","    pageSize: 4","    sectorSize: 4096",
        "    writeTimeUs: 100","    eraseTimeUs: 1000","    mode: `"$mode`"")
    if($mode -ne 'Volatile'){$lines+="sysbus.mem$i Attach `"$work/$mode.bin`""}
}
$lines+='echo "MODE_START"'
foreach($i in 0..3){
    $node="sysbus.mem$i"
    $lines+=@("$node WriteDoubleWord 0x1100 0x12345678","$node WriteDoubleWord 0x100C 4",
        "$node WriteDoubleWord 0x1010 1",'emulation RunFor "0.002"',
        "$node ReadDoubleWord 0x1004","$node ReadDoubleWord 0","$node PowerCut","$node ReadDoubleWord 0")
}
$lines+=@('sysbus.mem1 WriteDoubleWord 0x1100 0xDEADBEEF','sysbus.mem1 WriteDoubleWord 0x100C 4',
    'sysbus.mem1 WriteDoubleWord 0x1010 1','emulation RunFor "0.002"','sysbus.mem1 SaveSnapshot',
    'sysbus.mem1 PowerCut','sysbus.mem1 ReadDoubleWord 0','echo "MODE_END"','quit')
$lines|Set-Content "$work/run.resc" -Encoding utf8
$platform|Set-Content "$work/devices.repl" -Encoding ascii
$p=Start-Process -WindowStyle Hidden -PassThru -FilePath (Get-Command renode.exe).Source -WorkingDirectory $work -ArgumentList '--disable-xwt --console --plain -e "include @run.resc"' -RedirectStandardOutput "$work/run.log" -RedirectStandardError "$work/error.log"
if(!$p.WaitForExit(60000)){$p.Kill($true);throw "Timeout $work"}
# Renode's asynchronous info logger can interrupt a hexadecimal word mid-line.
$log=Get-Content "$work/run.log" -Raw
$log=$log -replace '\[\d{2}:\d{2}:\d{2}\.\d+\] \[INFO\] [^\r\n]*\r?\n',''
$log=$log.Replace("`r","`n")
$values=@([regex]::Matches($log,'(?m)^0x([0-9a-fA-F]+)\s*$')|ForEach-Object {$_.Groups[1].Value})
$expected='00000002 12345678 12345678 00000002 12345678 FFFFFFFF 00000002 12345678 FFFFFFFF 00000004 FFFFFFFF FFFFFFFF DEADBEEF'
if($p.ExitCode -ne 0 -or $log -notmatch 'MODE_END' -or ($values -join ' ') -ne $expected){throw "Flash mode mismatch $work $values"}
if(Test-Path "$work/Volatile.bin"){throw 'Unexpected volatile image'}
foreach($mode in 'Persistent','Snapshot','ReadOnly'){
    $word=[BitConverter]::ToString([IO.File]::ReadAllBytes("$work/$mode.bin"),0,4)
    $want=@{Persistent='78-56-34-12';Snapshot='EF-BE-AD-DE';ReadOnly='FF-FF-FF-FF'}[$mode]
    if($word -ne $want){throw "Unexpected bytes in $mode image"}
}
# Exercise nonzero bases, extended linear addresses, invalid checksum and size.
$base=0x1000FFF1
& "$PSScriptRoot/Convert-MemImage.ps1" -From "$work/Snapshot.bin" -To "$work/saved.hex" -BaseAddress $base
& "$PSScriptRoot/Convert-MemImage.ps1" -From "$work/saved.hex" -To "$work/reloaded.bin" -Size 4096 -BaseAddress $base
if((Get-FileHash "$work/reloaded.bin").Hash -ne (Get-FileHash "$work/Snapshot.bin").Hash){throw 'HEX roundtrip failed'}
$lines=Get-Content "$work/saved.hex"
$lines[-1]=':00000001FE'
$lines|Set-Content "$work/bad.hex" -Encoding ascii
foreach($name in 'bad','saved'){
    $rejected=$false
    $size=if($name -eq 'bad'){4096}else{4095}
    try { & "$PSScriptRoot/Convert-MemImage.ps1" -From "$work/$name.hex" -To "$work/bad.bin" -Size $size -BaseAddress $base }
    catch { $rejected=$true }
    if(!$rejected -or (Test-Path "$work/bad.bin")){throw "Invalid HEX accepted $name"}
}
[ordered]@{ok=$true;modes=$modes;results=$values;hexRoundtrip=$true}|ConvertTo-Json -Compress
