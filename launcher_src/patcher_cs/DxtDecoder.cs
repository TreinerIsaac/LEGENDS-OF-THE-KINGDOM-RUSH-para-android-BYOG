using System;

namespace LOKByog
{
    public static class DxtDecoder
    {
        public static bool IsDesktopCompressedFormat(int fmt)
        {
            return fmt == 10 || fmt == 12 || (fmt >= 24 && fmt <= 29);
        }

        public static byte[] DecodeToRgba32(byte[] src, int width, int height, int textureFormat)
        {
            if (textureFormat == 10)
                return DecodeDxt1(src, width, height);
            if (textureFormat == 12)
                return DecodeDxt5(src, width, height);
            throw new NotSupportedException("Unsupported desktop texture format: " + textureFormat);
        }

        private static void UnpackRgb565(ushort c, out byte r, out byte g, out byte b)
        {
            int r5 = (c >> 11) & 0x1F;
            int g6 = (c >> 5) & 0x3F;
            int b5 = c & 0x1F;
            r = (byte)((r5 << 3) | (r5 >> 2));
            g = (byte)((g6 << 2) | (g6 >> 4));
            b = (byte)((b5 << 3) | (b5 >> 2));
        }

        private static byte[] DecodeDxt1(byte[] src, int width, int height)
        {
            byte[] dst = new byte[width * height * 4];
            int bxCount = (width + 3) / 4;
            int byCount = (height + 3) / 4;
            int pos = 0;

            byte[] cr = new byte[4];
            byte[] cg = new byte[4];
            byte[] cb = new byte[4];
            byte[] ca = new byte[4];

            for (int by = 0; by < byCount; by++)
            {
                for (int bx = 0; bx < bxCount; bx++)
                {
                    if (pos + 8 > src.Length) return dst;
                    ushort c0 = (ushort)(src[pos] | (src[pos + 1] << 8));
                    ushort c1 = (ushort)(src[pos + 2] | (src[pos + 3] << 8));
                    uint code = (uint)(src[pos + 4] | (src[pos + 5] << 8) | (src[pos + 6] << 16) | (src[pos + 7] << 24));
                    pos += 8;

                    UnpackRgb565(c0, out cr[0], out cg[0], out cb[0]);
                    UnpackRgb565(c1, out cr[1], out cg[1], out cb[1]);
                    ca[0] = 255;
                    ca[1] = 255;

                    if (c0 > c1)
                    {
                        cr[2] = (byte)((2 * cr[0] + cr[1]) / 3);
                        cg[2] = (byte)((2 * cg[0] + cg[1]) / 3);
                        cb[2] = (byte)((2 * cb[0] + cb[1]) / 3);
                        ca[2] = 255;
                        cr[3] = (byte)((cr[0] + 2 * cr[1]) / 3);
                        cg[3] = (byte)((cg[0] + 2 * cg[1]) / 3);
                        cb[3] = (byte)((cb[0] + 2 * cb[1]) / 3);
                        ca[3] = 255;
                    }
                    else
                    {
                        cr[2] = (byte)((cr[0] + cr[1]) / 2);
                        cg[2] = (byte)((cg[0] + cg[1]) / 2);
                        cb[2] = (byte)((cb[0] + cb[1]) / 2);
                        ca[2] = 255;
                        cr[3] = 0; cg[3] = 0; cb[3] = 0; ca[3] = 0;
                    }

                    for (int py = 0; py < 4; py++)
                    {
                        int y = by * 4 + py;
                        for (int px = 0; px < 4; px++)
                        {
                            int ci = (int)((code >> (2 * (4 * py + px))) & 0x03);
                            int x = bx * 4 + px;
                            if (x < width && y < height)
                            {
                                int o = (y * width + x) * 4;
                                dst[o] = cr[ci];
                                dst[o + 1] = cg[ci];
                                dst[o + 2] = cb[ci];
                                dst[o + 3] = ca[ci];
                            }
                        }
                    }
                }
            }
            return dst;
        }

        private static byte[] DecodeDxt5(byte[] src, int width, int height)
        {
            byte[] dst = new byte[width * height * 4];
            int bxCount = (width + 3) / 4;
            int byCount = (height + 3) / 4;
            int pos = 0;

            byte[] alphas = new byte[8];
            byte[] cr = new byte[4];
            byte[] cg = new byte[4];
            byte[] cb = new byte[4];

            for (int by = 0; by < byCount; by++)
            {
                for (int bx = 0; bx < bxCount; bx++)
                {
                    if (pos + 16 > src.Length) return dst;

                    byte a0 = src[pos];
                    byte a1 = src[pos + 1];
                    alphas[0] = a0;
                    alphas[1] = a1;
                    if (a0 > a1)
                    {
                        for (int i = 1; i <= 6; i++)
                            alphas[1 + i] = (byte)(((7 - i) * a0 + i * a1) / 7);
                    }
                    else
                    {
                        for (int i = 1; i <= 4; i++)
                            alphas[1 + i] = (byte)(((5 - i) * a0 + i * a1) / 5);
                        alphas[6] = 0;
                        alphas[7] = 255;
                    }

                    ulong alphaBits = 0;
                    for (int i = 0; i < 6; i++)
                        alphaBits |= ((ulong)src[pos + 2 + i]) << (8 * i);

                    ushort c0 = (ushort)(src[pos + 8] | (src[pos + 9] << 8));
                    ushort c1 = (ushort)(src[pos + 10] | (src[pos + 11] << 8));
                    uint code = (uint)(src[pos + 12] | (src[pos + 13] << 8) | (src[pos + 14] << 16) | (src[pos + 15] << 24));
                    pos += 16;

                    UnpackRgb565(c0, out cr[0], out cg[0], out cb[0]);
                    UnpackRgb565(c1, out cr[1], out cg[1], out cb[1]);
                    cr[2] = (byte)((2 * cr[0] + cr[1]) / 3);
                    cg[2] = (byte)((2 * cg[0] + cg[1]) / 3);
                    cb[2] = (byte)((2 * cb[0] + cb[1]) / 3);
                    cr[3] = (byte)((cr[0] + 2 * cr[1]) / 3);
                    cg[3] = (byte)((cg[0] + 2 * cg[1]) / 3);
                    cb[3] = (byte)((cb[0] + 2 * cb[1]) / 3);

                    for (int py = 0; py < 4; py++)
                    {
                        int y = by * 4 + py;
                        for (int px = 0; px < 4; px++)
                        {
                            int pidx = 4 * py + px;
                            int ai = (int)((alphaBits >> (3 * pidx)) & 0x07);
                            int ci = (int)((code >> (2 * pidx)) & 0x03);
                            int x = bx * 4 + px;
                            if (x < width && y < height)
                            {
                                int o = (y * width + x) * 4;
                                dst[o] = cr[ci];
                                dst[o + 1] = cg[ci];
                                dst[o + 2] = cb[ci];
                                dst[o + 3] = alphas[ai];
                            }
                        }
                    }
                }
            }
            return dst;
        }
    }
}
