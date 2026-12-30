// Test fixture for the two classic CAN mailboxes on the AutoBsw virtual boards.
using System;
using Antmicro.Renode.Core;
using Antmicro.Renode.Core.CAN;
using Antmicro.Renode.Peripherals.Bus;

namespace Antmicro.Renode.Peripherals.CAN
{
    public sealed class TestMailbox : ICAN, IDoubleWordPeripheral, IKnownSize
    {
        public GPIO IRQ { get; } = new GPIO();
        public long Size => 0x1000;
        public event Action<CANMessageFrame> FrameSent;

        private readonly uint[] words = new uint[15];
        private bool Running => words[0] == 3;
        private void Refresh() { IRQ.Set((words[1] & 3) != 0); }

        public void Reset()
        {
            Array.Clear(words, 0, words.Length);
            Refresh();
        }

        public uint ReadDoubleWord(long offset)
        {
            return offset < 60 ? words[offset / 4] : 0;
        }

        public void WriteDoubleWord(long offset, uint value)
        {
            switch(offset)
            {
                case 0:
                    words[0] = value & 3;
                    if(!Running) words[1] &= 1;
                    break;
                case 4:
                    if((value & 2) != 0) words[1] &= 1;
                    break;
                case 8: case 12: case 16: case 20:
                    words[offset / 4] = value;
                    break;
                case 24:
                    if(value != 1 || !Running || (words[1] & 4) != 0 ||
                       words[2] > 0x1FFFFFFF || words[3] > 8) return;
                    var data = new byte[words[3]];
                    for(int i = 0; i < data.Length; ++i)
                        data[i] = (byte)(words[4 + i / 4] >> (8 * (i % 4)));
                    words[1] |= 6;
                    FrameSent?.Invoke(new CANMessageFrame(words[2], data, extendedFormat: words[2] > 0x7FF));
                    break;
                case 48: case 52: case 56:
                    if(!Running) words[offset / 4] = value;
                    break;
                case 44:
                    if((value & 1) != 0) words[1] &= ~1u;
                    break;
            }
            Refresh();
        }

        public void OnFrameReceived(CANMessageFrame frame)
        {
            if(!Running || frame.FDFormat || frame.Data.Length > 8 || (words[1] & 1) != 0)
                return;
            if(((frame.Id ^ words[13]) & words[14]) != 0) return;
            words[7] = frame.Id;
            words[8] = (uint)frame.Data.Length;
            words[9] = words[10] = 0;
            for(int i = 0; i < frame.Data.Length; ++i)
                words[9 + i / 4] |= (uint)frame.Data[i] << (8 * (i % 4));
            words[1] |= 1;
            Refresh();
        }
    }
}
