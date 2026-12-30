#requires -Version 7.4
param(
    [Parameter(Mandatory)][string]$Vcos,
    [string]$Project = "$PSScriptRoot/../examples/scm7/AutoBsw.abp",
    [string]$Exe = $env:AUTOBSW_EXE
)
# C ABI regression only. No board image is built or launched.
$ErrorActionPreference='Stop'
$PSNativeCommandUseErrorActionPreference=$true
$v=(Resolve-Path -LiteralPath $Vcos).Path
$root=(Resolve-Path -LiteralPath "$PSScriptRoot/..").Path
if(!$Exe){$Exe=Join-Path $root ($IsWindows ? 'autobsw.exe' : 'autobsw')}
$app=(Resolve-Path -LiteralPath $Exe).Path
$modules=(Resolve-Path -LiteralPath ($env:AUTOBSW_MODULES ? $env:AUTOBSW_MODULES : "$root/modules")).Path
$work=Join-Path $root ('out/abi-'+[guid]::NewGuid())
$results=foreach($variant in 'A','B'){
    $run=& $app generate --project $Project --modules $modules --variant $variant --out $work | ConvertFrom-Json
    $dir=Split-Path -Parent $run.manifest
    $folder=Join-Path $work $variant
    [IO.Directory]::CreateDirectory($folder) | Out-Null
    Push-Location $dir
    try {
        $m=Get-Content -Raw manifest.json | ConvertFrom-Json
        foreach($entry in $m.sha256.psobject.Properties){
            if((Get-FileHash -LiteralPath $entry.Name).Hash -ne $entry.Value){throw $entry.Name}
        }
        if($m.platform -ne 'scm7'){throw 'The VCOS ABI reference is for SCM7 only'}
        # VCOS supplies the kernel, architecture and board port. The standalone Os
        # build adds those separately in src/nuttx and src/port/CMakeLists.txt.
        # Keep all generated files, rt_framework and every other module in this link.
        $sources=@($m.sources | Where-Object {$_ -notmatch '^runtime/os/src/(nuttx|arch|port)/'})
        $flags=@('-mcpu=cortex-m7','-mthumb','-mfpu=fpv5-sp-d16','-mfloat-abi=hard','-D__NuttX__','-Wall','-Werror','-Wno-unused-function','-Wno-attributes','-DNDEBUG')
        $flags+=@($m.include | ForEach-Object {"-I$_"})
        $flags+=@("-I$v/nuttx/sched","-isystem","$v/nuttx/include","-isystem","$v/output/rt_demo_scm7_gcc/include")
        # The reference configuration enables hooks and tracing. Exclude them for this profile.
        @('#include <nuttx/config.h>','#undef CONFIG_RT_FRAMEWORK_HOOK','#undef CONFIG_RT_FRAMEWORK_STARTUP_HOOK',
          '#undef CONFIG_RT_FRAMEWORK_SHUTDOWN_HOOK','#undef CONFIG_RT_FRAMEWORK_PROTECTION_HOOK',
          '#undef CONFIG_RT_FRAMEWORK_ERROR_HOOK','#undef CONFIG_RT_FRAMEWORK_ECUBUS_TRACE') |
            Set-Content "$folder/profile.h" -Encoding ascii
        $objects=foreach($f in $sources){
            $target=Join-Path $folder ((Split-Path -LeafBase $f)+'.o')
            arm-none-eabi-gcc @flags -include "$folder/profile.h" -MD -Os -c $f -o $target | Out-Null
            $target
        }
        $deps=(Get-Content -Raw -LiteralPath "$folder/Os_Cfg.d").Replace('\ ', ' ').Replace('\', '/')
        $config=(Resolve-Path -LiteralPath "$v/output/rt_demo_scm7_gcc/include/nuttx/config.h").Path.Replace('\', '/')
        if(!$deps.Contains($config,[StringComparison]::OrdinalIgnoreCase)){throw 'Unexpected VCOS configuration header'}
        if((Get-Content -Raw -LiteralPath "$folder/Can.d") -notmatch 'generated[/\\]Can_Cfg.h'){throw 'unexpected CAN header'}
        arm-none-eabi-gcc -nostdlib -r @objects -o "$folder/combined.o" | Out-Null
        $symbols=arm-none-eabi-nm "$folder/combined.o"
        $symbols | Set-Content "$folder/symbols.txt"
        foreach($name in 'StartOS','Can_Write','AutoBsw_InitTask','AutoBsw_PeriodicTask','AutoBsw_SysTick','os_core_cfg_ref_table','os_app_cfg_ref_table','os_schedtable_cfg_ref_table','os_task_cfg_ref_table','os_counter_cfg_ref_table','os_isr_cfg_ref_table'){
            if(-not ($symbols -match "^[0-9a-f]+ [A-Z] $name$")){throw "missing $name"}
        }
        $external=@(arm-none-eabi-nm -u "$folder/combined.o" | ForEach-Object {$_ -replace '^\s*U\s+',''})
        if($external -match '^(os_|rtfw_|Rte_|SchM_|Can_|AutoBsw_)'){throw "unresolved symbols $external"}
        [ordered]@{variant=$variant;compiled=$objects.Count;compiler=(arm-none-eabi-gcc -dumpfullversion);external=$external;sha256=(Get-FileHash "$folder/combined.o").Hash}
    } finally {Pop-Location}
}
$results | ConvertTo-Json -Depth 4 | Set-Content "$work/abi.json"
Write-Host "Passed. $work/abi.json"
