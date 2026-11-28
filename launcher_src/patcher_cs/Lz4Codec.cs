using System;
using System.Runtime.InteropServices;

namespace LOKByog
{
    public static class Lz4Codec
    {
        private static bool _nativeFailed = false;

        [DllImport("byogpatcher", EntryPoint = "byog_lz4_decompress", CallingConvention = CallingConvention.Cdecl)]
        private static extern int NativeDecompress(byte[] src, int srcLen, byte[] dst, int dstCap);

        [DllImport("byogpatcher", EntryPoint = "byog_lz4_compress", CallingConvention = CallingConvention.Cdecl)]
        private static extern int NativeCompress(byte[] src, int srcLen, byte[] dst, int dstCap);

        public static byte[] Decompress(byte[] src, int uncompressedSize)
        {
            if (uncompressedSize == 0) return new byte[0];
            byte[] dst = new byte[uncompressedSize];
            if (!_nativeFailed)
            {
                try
                {
                    int res = NativeDecompress(src, src.Length, dst, uncompressedSize);
                    if (res == uncompressedSize) return dst;
                    if (res >= 0) throw new InvalidOperationException("LZ4 native size mismatch: " + res + " != " + uncompressedSize);
                    throw new InvalidOperationException("LZ4 native decompress failed: " + res);
                }
                catch (DllNotFoundException)
                {
                    _nativeFailed = true;
                }
                catch (EntryPointNotFoundException)
                {
                    _nativeFailed = true;
                }
            }
            ManagedDecompress(src, 0, src.Length, dst, 0, uncompressedSize);
            return dst;
        }

        public static int CompressBound(int inputSize)
        {
            return inputSize + (inputSize / 255) + 16;
        }

        public static byte[] Compress(byte[] src, int srcOffset, int srcLen)
        {
            if (srcLen == 0) return new byte[0];
            byte[] dst = new byte[CompressBound(srcLen)];
            int compLen;
            if (!_nativeFailed)
            {
                try
                {
                    byte[] slice;
                    if (srcOffset == 0 && srcLen == src.Length)
                    {
                        slice = src;
                    }
                    else
                    {
                        slice = new byte[srcLen];
                        Buffer.BlockCopy(src, srcOffset, slice, 0, srcLen);
                    }
                    compLen = NativeCompress(slice, srcLen, dst, dst.Length);
                    if (compLen > 0)
                    {
                        byte[] trimmed = new byte[compLen];
                        Buffer.BlockCopy(dst, 0, trimmed, 0, compLen);
                        return trimmed;
                    }
                }
                catch (DllNotFoundException)
                {
                    _nativeFailed = true;
                }
                catch (EntryPointNotFoundException)
                {
                    _nativeFailed = true;
                }
            }
            compLen = ManagedCompress(src, srcOffset, srcLen, dst, 0, dst.Length);
            if (compLen <= 0) return null;
            byte[] result = new byte[compLen];
            Buffer.BlockCopy(dst, 0, result, 0, compLen);
            return result;
        }

        public static int ManagedDecompress(byte[] src, int srcOff, int srcLen, byte[] dst, int dstOff, int dstLen)
        {
            int ip = srcOff;
            int iEnd = srcOff + srcLen;
            int op = dstOff;
            int oEnd = dstOff + dstLen;

            while (ip < iEnd)
            {
                int token = src[ip++];
                int litLen = token >> 4;
                if (litLen == 15)
                {
                    int s;
                    do
                    {
                        if (ip >= iEnd) throw new InvalidOperationException("LZ4 truncated literal length");
                        s = src[ip++];
                        litLen += s;
                    } while (s == 255);
                }

                if (ip + litLen > iEnd || op + litLen > oEnd)
                    throw new InvalidOperationException("LZ4 literal overrun");

                Buffer.BlockCopy(src, ip, dst, op, litLen);
                ip += litLen;
                op += litLen;

                if (ip >= iEnd) break;

                if (ip + 2 > iEnd) throw new InvalidOperationException("LZ4 truncated offset");
                int offset = src[ip] | (src[ip + 1] << 8);
                ip += 2;
                if (offset == 0 || op - dstOff < offset)
                    throw new InvalidOperationException("LZ4 invalid match offset " + offset);

                int matchLen = (token & 0x0F) + 4;
                if ((token & 0x0F) == 15)
                {
                    int s;
                    do
                    {
                        if (ip >= iEnd) throw new InvalidOperationException("LZ4 truncated match length");
                        s = src[ip++];
                        matchLen += s;
                    } while (s == 255);
                }

                if (op + matchLen > oEnd)
                    throw new InvalidOperationException("LZ4 match overrun");

                int matchPos = op - offset;
                if (offset >= matchLen)
                {
                    Buffer.BlockCopy(dst, matchPos, dst, op, matchLen);
                    op += matchLen;
                }
                else
                {
                    for (int i = 0; i < matchLen; i++)
                        dst[op++] = dst[matchPos++];
                }
            }

            if (op - dstOff != dstLen)
                throw new InvalidOperationException("LZ4 decoded size mismatch: " + (op - dstOff) + " != " + dstLen);
            return op - dstOff;
        }

        private const int HashLog = 14;
        private const int HashSize = 1 << HashLog;
        private const int MinMatch = 4;
        private const int MfLimit = 12;
        private const int LastLiterals = 5;

        private static int Hash4(byte[] buf, int pos)
        {
            uint val = (uint)(buf[pos] | (buf[pos + 1] << 8) | (buf[pos + 2] << 16) | (buf[pos + 3] << 24));
            return (int)((val * 2654435761u) >> (32 - HashLog));
        }

        private static bool Match4(byte[] buf, int a, int b)
        {
            return buf[a] == buf[b] && buf[a + 1] == buf[b + 1] && buf[a + 2] == buf[b + 2] && buf[a + 3] == buf[b + 3];
        }

        private static int WriteLen(byte[] dst, int op, int len)
        {
            while (len >= 255)
            {
                dst[op++] = 255;
                len -= 255;
            }
            dst[op++] = (byte)len;
            return op;
        }

        [ThreadStatic]
        private static int[] _hashTable;

        public static int ManagedCompress(byte[] src, int srcOff, int srcLen, byte[] dst, int dstOff, int dstCap)
        {
            int[] hashTable = _hashTable;
            if (hashTable == null)
            {
                hashTable = new int[HashSize];
                _hashTable = hashTable;
            }
            for (int i = 0; i < HashSize; i++) hashTable[i] = -1;

            int ip = srcOff;
            int anchor = srcOff;
            int iEnd = srcOff + srcLen;
            int mfLimit = iEnd - MfLimit;
            int matchLimit = iEnd - LastLiterals;
            int op = dstOff;
            int oEnd = dstOff + dstCap;

            if (srcLen >= MfLimit + 1)
            {
                hashTable[Hash4(src, ip)] = ip;
                ip++;

                while (ip <= mfLimit)
                {
                    int h = Hash4(src, ip);
                    int refPos = hashTable[h];
                    hashTable[h] = ip;

                    if (refPos < srcOff || (ip - refPos) > 65535 || !Match4(src, refPos, ip))
                    {
                        ip++;
                        continue;
                    }

                    // Extend backwards within anchor
                    int matchIp = ip;
                    int matchRef = refPos;
                    while (matchIp > anchor && matchRef > srcOff && src[matchIp - 1] == src[matchRef - 1])
                    {
                        matchIp--;
                        matchRef--;
                    }

                    // Encode literal + token
                    int litLen = matchIp - anchor;
                    int tokPos = op++;
                    if (op + litLen + 8 >= oEnd) return 0;
                    if (litLen >= 15)
                    {
                        dst[tokPos] = 0xF0;
                        op = WriteLen(dst, op, litLen - 15);
                    }
                    else
                    {
                        dst[tokPos] = (byte)(litLen << 4);
                    }
                    if (litLen > 0)
                    {
                        Buffer.BlockCopy(src, anchor, dst, op, litLen);
                        op += litLen;
                    }

                encodeMatch:
                    int offset = matchIp - matchRef;
                    dst[op++] = (byte)(offset & 0xFF);
                    dst[op++] = (byte)((offset >> 8) & 0xFF);

                    int mIp = matchIp + MinMatch;
                    int mRef = matchRef + MinMatch;
                    while (mIp < matchLimit && src[mIp] == src[mRef])
                    {
                        mIp++;
                        mRef++;
                    }
                    int matchLen = (mIp - matchIp) - MinMatch;
                    if (matchLen >= 15)
                    {
                        dst[tokPos] |= 0x0F;
                        op = WriteLen(dst, op, matchLen - 15);
                    }
                    else
                    {
                        dst[tokPos] |= (byte)matchLen;
                    }

                    ip = mIp;
                    anchor = ip;
                    if (ip > mfLimit) break;

                    hashTable[Hash4(src, ip - 2)] = ip - 2;
                    int nextH = Hash4(src, ip);
                    int nextRef = hashTable[nextH];
                    hashTable[nextH] = ip;
                    if (nextRef >= srcOff && (ip - nextRef) <= 65535 && Match4(src, nextRef, ip))
                    {
                        tokPos = op++;
                        if (op + 8 >= oEnd) return 0;
                        dst[tokPos] = 0;
                        matchIp = ip;
                        matchRef = nextRef;
                        goto encodeMatch;
                    }
                    ip++;
                }
            }

            // Encode remaining last literals
            int lastLit = iEnd - anchor;
            if (op + lastLit + 1 + (lastLit / 255) + 1 > oEnd) return 0;
            if (lastLit >= 15)
            {
                dst[op++] = 0xF0;
                op = WriteLen(dst, op, lastLit - 15);
            }
            else
            {
                dst[op++] = (byte)(lastLit << 4);
            }
            Buffer.BlockCopy(src, anchor, dst, op, lastLit);
            op += lastLit;
            return op - dstOff;
        }
    }
}
