*** Settings ***
Library           RenodeUnity    ${TARGET}
Library           can_external.py
Suite Setup       Boot CAN Tests
Suite Teardown    Stop CAN Tests

*** Keywords ***
Boot CAN Tests
    ${machine}    ${port}=    Boot Unity Session
    ${tester}=    Renode Keyword    CreateCANTester    canHub    8
    Set Suite Variable    ${tester}
    Connect Can External    127.0.0.1    ${port}    ${machine}    sysbus.can_external

Stop CAN Tests
    Run Keyword And Ignore Error    Disconnect Can External
    Stop Unity Session

Expect Bus Frame
    [Arguments]    ${id}    ${first}    ${second}
    ${data}=    Renode Keyword    WaitForFrameWithId    ${id}    timeout=8    testerId=${tester}
    Length Should Be    ${data}    2
    Should Be Equal As Integers    ${data}[0]    ${first}
    Should Be Equal As Integers    ${data}[1]    ${second}

Send Frame From Peer
    [Arguments]    ${id}    ${data}
    Execute Command    sysbus.peer WriteDoubleWord 0x0 0
    Execute Command    sysbus.peer WriteDoubleWord 0x0 3
    Execute Command    sysbus.peer WriteDoubleWord 0x08 ${id}
    Execute Command    sysbus.peer WriteDoubleWord 0x0C 1
    Execute Command    sysbus.peer WriteDoubleWord 0x10 ${data}
    # The CAN hub only forwards events while the emulation is running.
    Execute Command    start
    TRY
        Execute Command    sysbus.peer WriteDoubleWord 0x18 1
    FINALLY
        Execute Command    pause
    END

*** Test Cases ***
can init configuration contract
    Run Unity Case

can poll tx
    Run Unity Case
    Expect Bus Frame    0x123    0xAA    0xBB

can poll busy
    Run Unity Case

can poll rx
    Start Unity Case    ${TRUE}
    Send Frame From Peer    0x456    0xAB
    Expect Unity Pass

can poll stop
    Run Unity Case

can irq tx
    Run Unity Case
    Expect Bus Frame    0x321    0xCC    0xDD

can irq rx
    Start Unity Case    ${TRUE}
    Send Frame From Peer    0x789    0xCD
    Expect Unity Pass

can poll sends to irq
    Run Unity Case

can external rx
    Clear Can External Frames
    Start Unity Case    ${TRUE}
    Execute Command    start
    TRY
        Send Can External Frame    0x654    0x5A
    FINALLY
        Execute Command    pause
    END
    Expect Unity Pass

can external tx
    Clear Can External Frames
    Run Unity Case
    ${data}=    Wait For Can External Frame    0x222    timeout=8
    Length Should Be    ${data}    2
    Should Be Equal As Integers    ${data}[0]    0x10
    Should Be Equal As Integers    ${data}[1]    0x20

can irq sends to poll
    Run Unity Case

can invalid requests
    Run Unity Case

can sleep wake transitions
    Run Unity Case

can poll confirmation and reuse
    Run Unity Case
