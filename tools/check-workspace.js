// Run with bun -e from AutoC. Set AUTOBSW_OPEN_MODULES_DIR for a non-sibling checkout.
// All writes go to a new sample project.
import assert from "node:assert/strict";
import { existsSync, readFileSync, writeFileSync, mkdtempSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { tmpdir } from "node:os";
import { spawnSync } from "node:child_process";
import { CombinWorkspace } from "./packages/coding-agent/src/core/combinWorkspace.ts";
import { parseArxmlString, getSimpleInfo } from "./packages/coding-agent/src/core/autosar/arxml-parser.ts";
import { applyLeafVariantWrite, reprojectLogicalTreeForVariant } from "./packages/coding-agent/src/core/autosar/variant/index.ts";

const base = mkdtempSync(join(tmpdir(),"autobsw-"));
const root = join(base,"sample");
const text = file => readFileSync(join(root,file),"utf8");
const read = file => JSON.parse(text(file));
const {AUTOBSW_EXE, AUTOBSW_MODULES, AUTOBSW_OPEN_MODULES_DIR} = process.env;
const packaged = AUTOBSW_EXE && dirname(resolve(AUTOBSW_EXE));
const repository = resolve(AUTOBSW_OPEN_MODULES_DIR ||
    (packaged && existsSync(join(packaged,"examples/scm7/AutoBsw.abp")) ? packaged : "../autocbsw-open-moduels"));
const exe = resolve(AUTOBSW_EXE || join(repository, process.platform === "win32" ? "autobsw.exe" : "autobsw"));
const moduleRoot = resolve(AUTOBSW_MODULES || join(repository,"modules"));
const examples = join(repository,"examples");
function run(...args) {
    const proc = spawnSync(exe,[...args,"--modules",moduleRoot],{cwd:base,encoding:"utf8"});
    assert.equal(proc.status,0,proc.stdout || proc.stderr || proc.error?.message);
    return JSON.parse(proc.stdout);
}
run("init","--template",join(examples,"basic/AutoBsw.abp"),"--out","basic");
const basic=run("verify","--project","basic/AutoBsw.abp","--details");
assert.equal(basic.targets.default.effective.Os.Task.PeriodMs,10);
run("init","--template",join(examples,"scm7/AutoBsw.abp"),"--out",root);
const project=read("AutoBsw.abp");
const ws = new CombinWorkspace();
ws.data={AutoBsw:{}};
ws.autosar=new Map();
for (const [name,m] of Object.entries(project.modules)) {
    const pkg=join(moduleRoot,`${(m.package ?? name).toUpperCase()}_${m.version}`);
    const definition=JSON.parse(readFileSync(join(pkg,"module.json"),"utf8")).definition;
    for (const [key,value] of parseArxmlString(readFileSync(join(pkg,definition),"utf8")).pathMap) ws.autosar.set(key,value);
    ws.data.AutoBsw[name]=read(m.config);
}
for (const [name,bindings] of Object.entries(project.variants)) {
    ws.variantRegistry.registerPredefinedVariant({id:name,name,systemConstBindings:{},...bindings,source:"inferred"});
}
const period=ws.data.AutoBsw.Os.Task.PeriodMs;
const hth=ws.data.AutoBsw.Can.Controller[0].Hth;
function select(name) {
    ws.variantRegistry.setActiveVariant(name);
    reprojectLogicalTreeForVariant(ws.data,ws.variantRegistry.getActiveVariant());
    return [period.value,hth.value];
}
assert.deepEqual(select("B"),[20,1]);
assert.deepEqual(select("A"),[10,0]);
const probe=getSimpleInfo(ws,project.modules.Os.root + "/Task/PeriodMs");
applyLeafVariantWrite({record:period,url:period["&url"],probe,registry:ws.variantRegistry,variant:"A",writeValue:25});
assert.deepEqual(select("A"),[25,0]);
assert.deepEqual(select("B"),[20,1]);
for (const [name,m] of Object.entries(project.modules)) {
    writeFileSync(join(root,m.config),JSON.stringify(ws.data.AutoBsw[name],null,2));
}
const result=run("verify","--project","sample/AutoBsw.abp","--all","--details");
assert.equal(result.targets.A.effective.Os.Task.PeriodMs,25);
assert.equal(result.targets.B.effective.Os.Task.PeriodMs,20);
assert.equal(result.targets.A.effective.Can.Controller[0].Hth,0);
assert.equal(result.targets.B.effective.Can.Controller[0].Hth,1);
for (const target of [result.targets.A,result.targets.B]) {
    const counter=target.references["/AutoBsw/Os/Periodic/CounterRef"];
    assert.equal(counter["&leafKind"],"ref");
    assert.equal(counter.value,"/AutoBsw/Os/SystemTimer");
    assert.equal(target.effective.Os.Task.CounterRef,counter.value);
    assert.deepEqual(target.resolvedRefs[counter.value],{instance:"Os",pointer:"/Counter"});
}
console.log(JSON.stringify({ok:true,periodA:result.targets.A.effective.Os.Task.PeriodMs,periodB:result.targets.B.effective.Os.Task.PeriodMs,root}));
