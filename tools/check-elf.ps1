#requires -Version 7.4
param([Parameter(Mandatory)][string]$Manifest,[Parameter(Mandatory)][string]$Build)
$ErrorActionPreference='Stop'
$PSNativeCommandUseErrorActionPreference=$true
$model=Get-Content -LiteralPath $Manifest -Raw|ConvertFrom-Json -AsHashtable
$task=$model.effective.Os.Task
$cores=switch($model.platform){'scm7'{1} 'mcm7'{4} default{throw 'Unknown platform'}}
$expected=[ordered]@{}
for($i=0;$i -lt $cores;$i++){
    $expected["core_$i.core_id"]=$i
    $expected["core_$i.physical_id"]=$i
    $expected["app_$i.core_id"]=$i
    $expected["cfg_Periodic_$i.context.core == &core_$i"]=1
    $expected["cfg_Periodic_$i.context.arch_ctx_cfg.stack_size"]=$task.StackBytes
    $expected["sizeof(stack_Periodic_$i)"]=$task.StackBytes
    $expected["cfg_Periodic_$i.base_priority"]=$task.Priority
    $expected["cfg_Periodic_$i.task_id"]=2*$i+1
    $expected["event_$i.task"]=2*$i+1
    $expected["event_$i.mask"]=$task.EventMask
    $expected["tick_$i.arch_isr_cfg.irq"]=15
    $expected["schedule_$i.duration"]=$task.PeriodMs*1000/$model.effective.Os.Counter.TickUs
    $expected["schedule_$i.action_config.counter == &timer_$i"]=1
}
if($model.modules.Contains('Can')){
    foreach($ctrl in $model.effective.Can.Controller){
        $i=[int]$ctrl.Id
        $expected["can_cfg[$i].id"]=$i
        $expected["can_cfg[$i].base"]=0x40010000+0x1000*$i
        $expected["can_cfg[$i].irq"]=$i
        $expected["can_cfg[$i].polling"]=[int]($ctrl.Mode['$choice'] -eq 'Polling')
        $expected["can_cfg[$i].hth"]=$ctrl.Hth
        $expected["can_cfg[$i].hrh"]=$ctrl.Hrh
    }
}
# Only fixed expressions with numeric indices are passed to GDB.
$expected.Keys|ForEach-Object {"p/u $_"}|Set-Content -LiteralPath "$Build/read.gdb" -Encoding ascii
$values=@(& arm-none-eabi-gdb -nx -batch -iex 'set auto-load off' "$Build/os.elf" -x "$Build/read.gdb" 2> "$Build/gdb.log" |
    ForEach-Object {if($_ -match '^\$[0-9]+ = ([0-9]+)$'){[long]$Matches[1]}})
if($values.Count -ne $expected.Count){throw "Incomplete ELF inspection. See $Build/gdb.log"}
$i=0
foreach($key in $expected.Keys){
    if($values[$i] -ne $expected[$key]){throw "ELF mismatch for $key. Found $($values[$i]), expected $($expected[$key])"}
    $i++
}
$expected|ConvertTo-Json|Set-Content -LiteralPath "$Build/elf-fields.json"
