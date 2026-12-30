*** Settings ***
Library           RenodeUnity    ${TARGET}
Suite Setup       Boot Unity Session
Suite Teardown    Stop Unity Session

*** Test Cases ***
os startup and cores
    Run Unity Case
    Check Periodic Callbacks    10    200

os task identity
    Run Unity Case

os schedule and counter
    Run Unity Case

os elapsed ticks
    Run Unity Case

os task events
    Run Unity Case

os current application
    Run Unity Case

os null outputs
    Run Unity Case

os interrupt nesting
    Run Unity Case

os schedule restart
    Run Unity Case
    Check Periodic Callbacks    10    200
