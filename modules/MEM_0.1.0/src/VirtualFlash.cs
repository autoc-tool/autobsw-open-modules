using System;
using System.IO;
using Antmicro.Renode.Core;
using Antmicro.Renode.Peripherals.Bus;
using Antmicro.Renode.Time;

namespace Antmicro.Renode.Peripherals.Memory
{
    // Direct read window, followed by an 8 KiB command and staging area.
    public sealed class VirtualFlash : IDoubleWordPeripheral, IKnownSize
    {
        public VirtualFlash(IMachine machine, int capacity, int pageSize, int sectorSize,
                            int writeTimeUs, int eraseTimeUs, string mode)
        {
            if(capacity < 4096 || capacity > 16777216 || capacity % 4096 != 0 ||
               pageSize < 4 || pageSize > 4096 || pageSize % 4 != 0 ||
               sectorSize < pageSize || sectorSize % pageSize != 0 || capacity % sectorSize != 0 ||
               writeTimeUs <= 0 || eraseTimeUs <= 0 ||
               !(mode == "Volatile" || mode == "Persistent" || mode == "Snapshot" || mode == "ReadOnly"))
                throw new ArgumentException("Invalid flash geometry or mode");
            this.machine = machine;
            this.mode = mode;
            page = pageSize;
            sector = sectorSize;
            programDelay = (ulong)writeTimeUs;
            eraseDelay = (ulong)eraseTimeUs;
            bytes = new byte[capacity];
            staging = new byte[page];
            for(int i = 0; i < capacity; ++i) bytes[i] = 0xFF;
            attached = mode == "Volatile";
        }

        public long Size => bytes.Length + 8192L;

        public void Attach(string path)
        {
            if(attached || status == Busy || !Path.IsPathRooted(path))
                throw new InvalidOperationException("Use an absolute BIN path once per nonvolatile device");
            path = Path.GetFullPath(path);
            if(File.Exists(path))
            {
                if(new FileInfo(path).Length != bytes.Length)
                    throw new InvalidDataException("Image capacity mismatch");
                var data = File.ReadAllBytes(path);
                if(data.Length != bytes.Length) throw new InvalidDataException("Image length changed");
                bytes = data;
            }
            else if(mode == "ReadOnly") throw new FileNotFoundException("Missing read-only image", path);
            image = path;
            attached = true;
        }

        public void SaveSnapshot()
        {
            if(!attached || mode != "Snapshot" || status == Busy)
                throw new InvalidOperationException("Expected an idle snapshot device");
            Save(bytes);
        }

        private void Save(byte[] data)
        {
            string temp = image + "." + Guid.NewGuid().ToString("N") + ".tmp";
            try
            {
                using(var f = new FileStream(temp, FileMode.CreateNew, FileAccess.Write, FileShare.None))
                {
                    f.Write(data, 0, data.Length);
                    f.Flush(true);
                }
                if(File.Exists(image)) File.Replace(temp, image, null);
                else File.Move(temp, image);
            }
            finally
            {
                if(File.Exists(temp)) File.Delete(temp);
            }
        }

        public void FailNextWrite() { failWrite = true; }
        public void FailNextErase() { failErase = true; }
        public void StallNext() { stall = true; }
        public void PowerCut()
        {
            Reset();
            if(mode == "Volatile" || mode == "Snapshot")
            {
                if(image != null && File.Exists(image))
                {
                    var saved = File.ReadAllBytes(image);
                    if(saved.Length != bytes.Length) throw new InvalidDataException("Image capacity mismatch");
                    bytes = saved;
                }
                else for(int i = 0; i < bytes.Length; ++i) bytes[i] = 0xFF;
            }
        }

        public void Reset()
        {
            ++generation;
            status = address = length = 0;
            failWrite = failErase = stall = false;
            Array.Clear(staging, 0, staging.Length);
        }

        public uint ReadDoubleWord(long offset)
        {
            if(offset < 0 || (offset & 3) != 0) return 0;
            if(offset < bytes.Length)
                return (uint)(bytes[offset] | bytes[offset+1] << 8 | bytes[offset+2] << 16 | bytes[offset+3] << 24);
            switch(offset - bytes.Length)
            {
                case 0: return attached ? 0x4D454D31u : 0u;
                case 4: return status;
                case 8: return address;
                case 12: return length;
                case 20: return (uint)bytes.Length;
                case 24: return (uint)page;
                case 28: return (uint)sector;
                default: return 0;
            }
        }

        public void WriteDoubleWord(long offset, uint value)
        {
            long reg = offset - bytes.Length;
            if(reg < 0 || (reg & 3) != 0) return;
            if(reg == 16 && value == 3) { ++generation; status = 0; return; }
            if(status == Busy) return;
            if(reg == 8) address = value;
            else if(reg == 12) length = value;
            else if(reg == 16) Begin(value);
            else if(reg >= 0x100 && reg < 0x100 + page)
            {
                for(int i = 0; i < 4; ++i) staging[reg - 0x100 + i] = (byte)(value >> (8*i));
            }
        }

        private void Begin(uint command)
        {
            bool erase = command == 2;
            int n = erase ? sector : page;
            if(!attached || (!erase && command != 1) || length != n ||
               address % n != 0 || address > bytes.Length - n) { status = Failed; return; }
            if(mode == "ReadOnly") { status = Protected; return; }
            status = Busy;
            long token = ++generation;
            if(stall) { stall = false; return; }
            bool fault = erase ? failErase : failWrite;
            if(erase) failErase = false;
            else failWrite = false;
            int start = (int)address;
            machine.ScheduleAction(TimeInterval.FromMicroseconds(erase ? eraseDelay : programDelay), _ =>
            {
                // A reset or cancellation invalidates the scheduled completion.
                if(token != generation) return;
                if(fault) { status = Failed; return; }
                if(!erase)
                    for(int i = 0; i < n; ++i)
                        if((bytes[start + i] & staging[i]) != staging[i]) { status = Failed; return; }
                var next = mode == "Persistent" ? (byte[])bytes.Clone() : bytes;
                for(int i = 0; i < n; ++i) next[start + i] = erase ? (byte)0xFF : staging[i];
                if(mode == "Persistent")
                {
                    try { Save(next); }
                    catch(IOException) { status = IoError; return; }
                    catch(UnauthorizedAccessException) { status = IoError; return; }
                }
                bytes = next;
                status = Done;
            });
        }

        private const uint Busy = 1, Done = 2, Failed = 3, Protected = 4, IoError = 5;
        private readonly IMachine machine;
        private readonly string mode;
        private readonly int page, sector;
        private readonly ulong programDelay, eraseDelay;
        private readonly byte[] staging;
        private byte[] bytes;
        private string image;
        private uint address, length, status;
        private long generation;
        private bool attached, failWrite, failErase, stall;
    }
}
