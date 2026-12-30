*** Settings ***
Library           RenodeUnity    ${TARGET}
Suite Setup       Boot Unity Session
Suite Teardown    Stop Unity Session

*** Test Cases ***
mem devices and routes
    Run Unity Case

mem alignment and bounds
    Run Unity Case

mem erase program compare
    Run Unity Case

mem illegal reprogramming
    Run Unity Case

mem invalid arguments
    Run Unity Case

mem last byte and recovery
    Run Unity Case

mem cancel
    Run Unity Case

mem program failure
    Execute Command    sysbus.flash_Mem_0 FailNextWrite
    Run Unity Case

mem erase failure
    Execute Command    sysbus.flash_Mem_0 FailNextErase
    Run Unity Case

mem timeout
    Execute Command    sysbus.flash_Mem_0 StallNext
    Run Unity Case

mem power loss during erase
    Start Unity Case    ${TRUE}
    Execute Command    sysbus.flash_Mem_0 PowerCut
    Expect Unity Pass

mem restart readback
    Restart Unity Session
    Run Unity Case
