fn validate(ctx) {
    let issues = [];
    let windows = [];
    for name in ctx.instances.keys() {
        if ctx.instances[name].moduleType != "Mem" { continue; }
        for (d, index) in ctx.effective[name].MemInstance {
            if !d.contains("BaseAddress") || !d.contains("Size") {
                return [#{ruleId:"MEM_WINDOW", pointer:"/MemInstance", message:name + "/MemInstance/" + index + " requires BaseAddress and Size to check for address conflicts"}];
            }
            windows.push(#{name:name, index:index, start:d.BaseAddress, endAddr:d.BaseAddress + d.Size + 8192});
        }
    }
    for (d, i) in ctx.current.MemInstance {
        let path = "/MemInstance/" + i;
        let count = 0;
        for batch in d.MemSectorBatch { count += batch.MemNumberOfSectors; }
        if count * d.SectorSize != d.Size {
            issues.push(#{ruleId:"MEM_CAPACITY", pointer:path + "/MemSectorBatch",
                message:"The total capacity of all sector batches must equal the device capacity"});
        }
        for w in windows {
            if w.name == ctx["module"] && w.index == i { continue; }
            if w.start < d.BaseAddress + d.Size + 8192 && w.endAddr > d.BaseAddress {
                issues.push(#{ruleId:"MEM_OVERLAP", pointer:path + "/BaseAddress",
                    message:"The memory or register address range overlaps " + w.name + "/MemInstance/" + w.index});
                break;
            }
        }
    }
    issues
}
