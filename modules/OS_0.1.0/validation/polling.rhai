// This OS profile runs Can_MainFunction_* in the periodic task.
fn validate(ctx) {
    if !ctx.effective.contains("Can") { return []; }
    if ctx.effective.contains("Build") && !ctx.instances.Can.capabilities.contains("cmake") {
        return [#{ruleId:"OS_CAN_BUILD", pointer:"/Task", message:"The combined build requires a Can module with a CMake entry point"}];
    }
    if !ctx.effective.contains("EcuC") { return []; }
    if !ctx.current.Task.contains("PartitionRef") || ctx.current.Task.PartitionRef == () {
        return [#{ruleId:"OS_CAN_PROFILE", pointer:"/Task", message:"The CAN project requires a task partition reference"}];
    }
    let partition = ctx.current.Task.PartitionRef;
    let conflicts = [];
    for ctrl in ctx.effective.Can.Controller {
        if ctrl.PartitionRef != partition {
            conflicts.push(ctrl.Id);
        }
    }
    if conflicts.is_empty() { return []; }
    [#{
        ruleId: "OS_CAN_PARTITION",
        pointer: "/Task/PartitionRef",
        message: "CAN controllers " + conflicts.to_string() + " are in a different partition from the periodic task"
    }]
}
