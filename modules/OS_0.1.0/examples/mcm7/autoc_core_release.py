from Antmicro.Renode.Peripherals.Bus import Access, SysbusAccessWidth

def mc_autoc_core_release():
    machine = monitor.Machine
    bus = machine.SystemBus
    cpus = {}
    for c in bus.GetCPUs():
        name = machine.GetLocalName(c)
        cpus[name] = c

    def release_core(cpu, address, width, value):
        core = int(value) & 0xFF
        target = cpus.get("cpu%d" % core)
        if target is not None:
            target.IsHalted = False

    bus.AddWatchpointHook(0x40001000, SysbusAccessWidth.DoubleWord,
                          Access.Write, release_core)
