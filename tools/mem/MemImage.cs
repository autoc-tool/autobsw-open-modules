using System;
using System.IO;
using System.Text;

public static class AutoBswMemImage
{
    private static void CheckSize(int size, uint start)
    {
        if(size < 1 || size > 16777216 || (long)start + size > 0x100000000L)
            throw new InvalidDataException("Invalid address range or image size");
    }

    private static void Record(TextWriter writer, int address, int type, byte[] data, int index, int count)
    {
        int sum = count + (address >> 8) + (address & 255) + type;
        var row = new StringBuilder(":");
        row.Append(count.ToString("X2")).Append(address.ToString("X4")).Append(type.ToString("X2"));
        for(int i = 0; i < count; ++i)
        {
            byte b = data[index + i];
            row.Append(b.ToString("X2"));
            sum += b;
        }
        writer.WriteLine(row.Append(((-sum) & 255).ToString("X2")).ToString());
    }

    public static void Export(string source, string destination, uint start)
    {
        CheckSize(checked((int)new FileInfo(source).Length), start);
        byte[] data = File.ReadAllBytes(source);
        CheckSize(data.Length, start);
        using(var output = new StreamWriter(new FileStream(destination, FileMode.CreateNew), Encoding.ASCII))
        {
            int upper = -1;
            for(int i = 0; i < data.Length;)
            {
                uint address = start + (uint)i;
                int low = (int)(address & 65535);
                if((address >> 16) != upper)
                {
                    upper = (int)(address >> 16);
                    Record(output, 0, 4, new byte[]{(byte)(upper >> 8), (byte)upper}, 0, 2);
                }
                int n = Math.Min(32, Math.Min(65536 - low, data.Length - i));
                Record(output, low, 0, data, i, n);
                i += n;
            }
            Record(output, 0, 1, data, 0, 0);
        }
    }

    public static void Import(string source, string destination, int size, uint start)
    {
        CheckSize(size, start);
        byte[] data = new byte[size];
        bool[] defined = new bool[size];
        Array.Fill(data, (byte)0xFF);
        long segment = 0;
        bool end = false;
        int line = 0;
        foreach(string row in File.ReadLines(source))
        {
            ++line;
            if(row.Length == 0) continue;
            if(end || row.Length < 11 || row.Length > 521 || row.Length % 2 != 1 || row[0] != ':')
                throw new InvalidDataException("Malformed Intel HEX at line " + line);
            byte[] b = Convert.FromHexString(row.Substring(1));
            int sum = 0;
            foreach(byte value in b) sum += value;
            int n = b[0], address = (b[1] << 8) | b[2];
            if((sum & 255) != 0 || n + 5 != b.Length || (b[3] != 0 && address != 0))
                throw new InvalidDataException("Invalid HEX checksum, length or address at line " + line);
            if(b[3] == 0)
            {
                long off = segment + address - start;
                if(off < 0 || off + n > size || address + n > 65536)
                    throw new InvalidDataException("Outside image at line " + line);
                for(int i = 0; i < n; ++i)
                {
                    if(defined[off+i]) throw new InvalidDataException("Overlapping HEX records at line " + line);
                    data[off+i] = b[4+i];
                    defined[off+i] = true;
                }
            }
            else if(b[3] == 1 && n == 0) end = true;
            else if((b[3] == 2 || b[3] == 4) && n == 2)
                segment = (long)((b[4] << 8) | b[5]) << (b[3] == 2 ? 4 : 16);
            else if((b[3] != 3 && b[3] != 5) || n != 4)
                throw new InvalidDataException("Unsupported HEX record at line " + line);
        }
        if(!end) throw new InvalidDataException("Missing Intel HEX EOF");
        using(var output = new FileStream(destination, FileMode.CreateNew)) output.Write(data, 0, size);
    }
}
