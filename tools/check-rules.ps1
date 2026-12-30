#requires -Version 7.4
param([string]$Exe=$env:AUTOBSW_EXE)
# This test changes Os rules in a private copy. The modified package requires Os authorization.
$ErrorActionPreference='Stop'
$PSNativeCommandUseErrorActionPreference=$true
$root=(Resolve-Path -LiteralPath "$PSScriptRoot/..").Path
if(!$Exe){$Exe=Join-Path $root ($IsWindows ? 'autobsw.exe' : 'autobsw')}
$app=(Resolve-Path -LiteralPath $Exe).Path
$modules=(Resolve-Path -LiteralPath ($env:AUTOBSW_MODULES ? $env:AUTOBSW_MODULES : "$root/modules")).Path
$work=Join-Path $root ("out/rules-"+[guid]::NewGuid())
$repo="$work/modules"
[IO.Directory]::CreateDirectory($repo) | Out-Null
$packages=(Get-Content -Raw -LiteralPath "$root/examples/scm7/AutoBsw.abp"|ConvertFrom-Json -AsHashtable).modules
$osFolder="OS_$($packages.Os.version)"
foreach($key in $packages.Keys){
    $name="$($key.ToUpperInvariant())_$($packages[$key].version)"
    Copy-Item -LiteralPath "$modules/$name" -Destination $repo -Recurse
}
$hostHash=(Get-FileHash -LiteralPath $app).Hash
$project="$work/demo/AutoBsw.abp"
& $app init --out "$work/demo" --modules $repo --template "$root/examples/scm7/AutoBsw.abp" | Out-Null
function Invoke-RuleGeneration([string]$Variant){
    $run=& $app generate --project $project --modules $repo --variant $Variant --out "$work/out" | ConvertFrom-Json
    if(!$run.ok){throw 'generation failed'}
    return $run.manifest
}
$first=Invoke-RuleGeneration B
# Only the disposable Os copy becomes a custom package. Keep the other packages signed.
$signature="$repo/$osFolder/module.sig"
foreach($entry in "$repo/$osFolder","$repo/$osFolder/rules.json","$repo/$osFolder/validation","$repo/$osFolder/validation/polling.rhai"){
    if((Get-Item -LiteralPath $entry).LinkType){throw "Expected a private copy of $entry"}
}
if(Test-Path -LiteralPath $signature){Remove-Item -LiteralPath $signature}
$rules="$repo/$osFolder/rules.json"
$original=[IO.File]::ReadAllBytes($rules)
$before=(Get-Content -LiteralPath $first -Raw | ConvertFrom-Json).packages.Os.rulesSha256
$checks=Get-Content -Raw -LiteralPath $rules | ConvertFrom-Json -AsHashtable -NoEnumerate
$checks+=@([ordered]@{
    id='DEMO_PERIOD'
    pointer='/Task/PeriodMs'
    when="variant == 'B' and effective.Can.Controller[0].Hth == 1"
    assert='value <= 15'
    message='Period {{ value }} exceeds the demo limit'
})
$checks | ConvertTo-Json -Depth 8 -AsArray | Set-Content -LiteralPath $rules -Encoding utf8
$after=(Get-Content -LiteralPath (Invoke-RuleGeneration A) -Raw | ConvertFrom-Json).packages.Os.rulesSha256
if($before -eq $after){throw 'rule change not detected'}
$PSNativeCommandUseErrorActionPreference=$false
$bad=& $app generate --project $project --variant B --modules $repo --out "$work/bad" | ConvertFrom-Json
if($LASTEXITCODE -ne 2 -or $bad.diagnostics[0].ruleId -ne 'DEMO_PERIOD' -or (Test-Path "$work/bad")){throw 'updated rule did not block B'}
$PSNativeCommandUseErrorActionPreference=$true
[IO.File]::WriteAllBytes($rules,$original)
if((Invoke-RuleGeneration B) -ne $first){throw 'rollback mismatch'}
$scriptPath="$repo/$osFolder/validation/polling.rhai"
$scriptBytes=[IO.File]::ReadAllBytes($scriptPath)
$code=@"
fn validate(ctx) {
    let issues = [];
    for ctrl in ctx.effective.Can.Controller {
        if ctrl.Hth == 1 && ctx.current.Task.PeriodMs > 15 {
            issues.push(#{ruleId:"DEMO_SCRIPT",pointer:"/Task/PeriodMs",message:"CAN handle 1 requires a shorter period"});
        }
    }
    issues
}
"@
[IO.File]::WriteAllText($scriptPath,$code)
$PSNativeCommandUseErrorActionPreference=$false
$scriptBad=& $app generate --project $project --variant B --modules $repo --out "$work/badscript" | ConvertFrom-Json
if($LASTEXITCODE -ne 2 -or $scriptBad.diagnostics[0].ruleId -ne 'DEMO_SCRIPT' -or $scriptBad.diagnostics[0].ruleFile -ne 'validation/polling.rhai' -or (Test-Path "$work/badscript")){throw 'script did not block B'}
$PSNativeCommandUseErrorActionPreference=$true
$null=Invoke-RuleGeneration A
[IO.File]::WriteAllBytes($scriptPath,$scriptBytes)
if((Invoke-RuleGeneration B) -ne $first){throw 'script rollback mismatch'}
if($hostHash -ne (Get-FileHash -LiteralPath $app).Hash){throw 'host executable changed'}
[ordered]@{exe=$hostHash;rulesBefore=$before;rulesAfter=$after;variantA='passed';blocked=$bad.diagnostics[0];scriptBlocked=$scriptBad.diagnostics[0];rollback=$true} |
 ConvertTo-Json -Depth 8 | Set-Content -LiteralPath "$work/result.json"
Write-Host "Passed. $work/result.json"
