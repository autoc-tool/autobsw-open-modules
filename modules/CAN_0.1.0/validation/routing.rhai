// The mailbox pair is attached to the same partition on CPU0.
fn validate(ctx) {
    let issues = [];
    let owners = #{};
    let handles = #{};
    for (ctrl,i) in ctx.current.Controller {
        for key in ["Hrh","Hth"] {
            let id=ctrl[key].to_string();
            let path="/Controller/"+i+"/"+key;
            if handles.contains(id) {
                issues.push(#{ruleId:"CAN_HOH",pointer:path,related:[handles[id]],message:"HTH and HRH share IDs 0..3. Each ID must be unique."});
            }
            handles[id]=path;
        }
    }
    let mode=ctx.instances.Can.configurationVariant;
    if mode=="postBuildLoadable" && ctx.firmwareVariants.len()>113 {
        issues.push(#{ruleId:"CAN_PB_SIZE",pointer:"",message:"The 4 KiB configuration region holds up to 113 configuration sets"});
    }
    if (mode=="postBuildSelectable" || mode=="postBuildLoadable") && ctx.instances.contains("Os") && !ctx.instances.Os.capabilities.contains("canPostBuild") {
        issues.push(#{ruleId:"CAN_STARTUP",pointer:"",message:"The post-build example requires an Os module that supports configuration pointers"});
    }
    // Without an explicit partition model, the port owns both mailboxes on CPU0.
    if !ctx.effective.contains("EcuC") { return issues; }
    let ecu = ctx.effective.EcuC;
    let core = ctx.resolvedRefs[ecu.Partition.CoreRef];
    if core.instance != "EcuC" || core.pointer != "/Core" || ecu.Core.Id != 0 {
        issues.push(#{ruleId:"CAN_IRQ_OWNER", pointer:"/Controller",
                      message:"CAN interrupts and polling require core 0"});
    }
    for (ctrl, i) in ctx.current.Controller {
        if ctrl.PartitionRef == () {
            issues.push(#{ruleId:"CAN_PARTITION", pointer:"/Controller/" + i,
                          message:"Specify the controller partition when using EcuC"});
            continue;
        }
        let target = ctx.resolvedRefs[ctrl.PartitionRef];
        if target.instance != "EcuC" || target.pointer != "/Partition" {
            issues.push(#{ruleId:"CAN_PARTITION", pointer:"/Controller/" + i + "/PartitionRef",
                          message:"The controller must reference the partition on core 0"});
        }
    }
    for dev in ecu.Partition.Device {
        if dev == () { continue; }
        let resolved = ctx.resolvedRefs[dev];
        if resolved.instance != ctx["module"] || owners.contains(dev) {
            issues.push(#{ruleId:"CAN_DEVICE_BINDING", pointer:"/Controller",
                          message:"Partition device " + dev + " is duplicated or references another driver"});
        }
        owners[dev] = true;
    }
    issues
}
