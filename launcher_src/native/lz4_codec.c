#include "lz4_codec.h"
#include <stdlib.h>
#include <string.h>

#define HASH_LOG 14
#define HASH_SIZE (1 << HASH_LOG)
#define MIN_MATCH 4
#define MF_LIMIT 12
#define LAST_LITERALS 5

static inline uint32_t read_u32(const uint8_t* p) {
    uint32_t v;
    memcpy(&v, p, 4);
    return v;
}

static inline int hash4(const uint8_t* p) {
    return (int)((read_u32(p) * 2654435761U) >> (32 - HASH_LOG));
}

static int write_len(uint8_t* dst, int op, int len) {
    while (len >= 255) {
        dst[op++] = 255;
        len -= 255;
    }
    dst[op++] = (uint8_t)len;
    return op;
}

int byog_lz4_decompress(const uint8_t* src, int srcLen, uint8_t* dst, int dstCap) {
    if (!src || !dst || srcLen < 0 || dstCap < 0) return -1;
    if (dstCap == 0) return 0;

    int ip = 0;
    int op = 0;

    while (ip < srcLen) {
        uint8_t token = src[ip++];
        int litLen = token >> 4;
        if (litLen == 15) {
            uint8_t s;
            do {
                if (ip >= srcLen) return -2;
                s = src[ip++];
                litLen += s;
            } while (s == 255);
        }

        if (ip + litLen > srcLen || op + litLen > dstCap) return -3;
        if (litLen > 0) {
            memcpy(dst + op, src + ip, (size_t)litLen);
            ip += litLen;
            op += litLen;
        }

        if (ip >= srcLen) break;
        if (ip + 2 > srcLen) return -4;

        int offset = (int)src[ip] | ((int)src[ip + 1] << 8);
        ip += 2;
        if (offset == 0 || op < offset) return -5;

        int matchLen = (token & 0x0F) + MIN_MATCH;
        if ((token & 0x0F) == 15) {
            uint8_t s;
            do {
                if (ip >= srcLen) return -6;
                s = src[ip++];
                matchLen += s;
            } while (s == 255);
        }

        if (op + matchLen > dstCap) return -7;
        int matchPos = op - offset;
        if (offset >= matchLen) {
            memcpy(dst + op, dst + matchPos, (size_t)matchLen);
            op += matchLen;
        } else {
            for (int i = 0; i < matchLen; i++) {
                dst[op++] = dst[matchPos++];
            }
        }
    }

    return op;
}

int byog_lz4_compress(const uint8_t* src, int srcLen, uint8_t* dst, int dstCap) {
    if (!src || !dst || srcLen < 0 || dstCap <= 0) return -1;
    int* hashTable = (int*)malloc(sizeof(int) * HASH_SIZE);
    if (!hashTable) return -1;
    memset(hashTable, -1, sizeof(int) * HASH_SIZE);

    int ip = 0;
    int anchor = 0;
    int mfLimit = srcLen - MF_LIMIT;
    int matchLimit = srcLen - LAST_LITERALS;
    int op = 0;

    if (srcLen >= MF_LIMIT + 1) {
        hashTable[hash4(src + ip)] = ip;
        ip++;

        while (ip <= mfLimit) {
            int h = hash4(src + ip);
            int refPos = hashTable[h];
            hashTable[h] = ip;

            if (refPos < 0 || (ip - refPos) > 65535 || read_u32(src + refPos) != read_u32(src + ip)) {
                ip++;
                continue;
            }

            int matchIp = ip;
            int matchRef = refPos;
            while (matchIp > anchor && matchRef > 0 && src[matchIp - 1] == src[matchRef - 1]) {
                matchIp--;
                matchRef--;
            }

            int litLen = matchIp - anchor;
            int tokPos = op++;
            if (op + litLen + 8 >= dstCap) { free(hashTable); return 0; }
            if (litLen >= 15) {
                dst[tokPos] = 0xF0;
                op = write_len(dst, op, litLen - 15);
            } else {
                dst[tokPos] = (uint8_t)(litLen << 4);
            }
            if (litLen > 0) {
                memcpy(dst + op, src + anchor, (size_t)litLen);
                op += litLen;
            }

        encode_match:
            {
                int offset = matchIp - matchRef;
                dst[op++] = (uint8_t)(offset & 0xFF);
                dst[op++] = (uint8_t)((offset >> 8) & 0xFF);

                int mIp = matchIp + MIN_MATCH;
                int mRef = matchRef + MIN_MATCH;
                while (mIp < matchLimit && src[mIp] == src[mRef]) {
                    mIp++;
                    mRef++;
                }
                int matchLen = (mIp - matchIp) - MIN_MATCH;
                if (matchLen >= 15) {
                    dst[tokPos] |= 0x0F;
                    op = write_len(dst, op, matchLen - 15);
                } else {
                    dst[tokPos] |= (uint8_t)matchLen;
                }

                ip = mIp;
                anchor = ip;
                if (ip > mfLimit) break;

                hashTable[hash4(src + ip - 2)] = ip - 2;
                int nextH = hash4(src + ip);
                int nextRef = hashTable[nextH];
                hashTable[nextH] = ip;
                if (nextRef >= 0 && (ip - nextRef) <= 65535 && read_u32(src + nextRef) == read_u32(src + ip)) {
                    tokPos = op++;
                    if (op + 8 >= dstCap) { free(hashTable); return 0; }
                    dst[tokPos] = 0;
                    matchIp = ip;
                    matchRef = nextRef;
                    goto encode_match;
                }
                ip++;
            }
        }
    }

    int lastLit = srcLen - anchor;
    if (op + lastLit + 1 + (lastLit / 255) + 1 > dstCap) { free(hashTable); return 0; }
    if (lastLit >= 15) {
        dst[op++] = 0xF0;
        op = write_len(dst, op, lastLit - 15);
    } else {
        dst[op++] = (uint8_t)(lastLit << 4);
    }
    if (lastLit > 0) {
        memcpy(dst + op, src + anchor, (size_t)lastLit);
        op += lastLit;
    }

    free(hashTable);
    return op;
}
