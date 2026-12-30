// The generated schedule uses the counter referenced by the periodic task.
fn validate(ctx) {
    let task = ctx.current.Task;
    let target = ctx.resolvedRefs[task.CounterRef];
    let issues = [];
    if target.instance != ctx["module"] || target.pointer != "/Counter" {
        issues.push(#{
            ruleId: "OS_COUNTER_BINDING",
            pointer: "/Task/CounterRef",
            message: "The periodic task must reference the system counter of this instance"
        });
        return issues;
    }
    let tick = ctx.effective[target.instance].Counter.TickUs;
    let period = task.PeriodMs * 1000;
    if tick <= 0 || period <= 0 || period % tick != 0 || period / tick > 1073741823 {
        issues.push(#{
            ruleId: "OS_TICK_PERIOD",
            pointer: "/Task/PeriodMs",
            related: ["/Counter/TickUs", "/Task/CounterRef"],
            message: "The period of " + period + " us cannot be represented with a tick of " + tick + " us. Check the period and counter limit."
        });
    }
    issues
}
