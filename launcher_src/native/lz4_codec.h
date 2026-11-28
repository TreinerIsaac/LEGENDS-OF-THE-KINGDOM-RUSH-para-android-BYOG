#ifndef LOK_LZ4_CODEC_H
#define LOK_LZ4_CODEC_H

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

int byog_lz4_decompress(const uint8_t* src, int srcLen, uint8_t* dst, int dstCap);
int byog_lz4_compress(const uint8_t* src, int srcLen, uint8_t* dst, int dstCap);
void byog_report_progress(int percent, const char* message);

#ifdef __cplusplus
}
#endif

#endif
