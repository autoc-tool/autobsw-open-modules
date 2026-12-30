# Renode monitor helper. Only used by instrumented test builds.
from System import Convert

def mc_unity_snapshot(address, length):
    data = monitor.Machine.SystemBus.ReadBytes(int(address), int(length))
    print(Convert.ToBase64String(data))
