#include <stdint.h>
#include <stddef.h>
#include <string.h>
#include "Tpm.h"

#ifndef NV_MEMORY_SIZE
#error "NV_MEMORY_SIZE not defined"
#endif

static uint8_t s_NV[NV_MEMORY_SIZE];
static int     s_NvIsAvailable = 0;

LIB_EXPORT int  _plat__NVEnable(void *p, size_t sz)            { (void)p; (void)sz; s_NvIsAvailable=1; return 0; }
LIB_EXPORT void _plat__NVDisable(int del)                      { if(del) memset(s_NV,0,sizeof s_NV); s_NvIsAvailable=0; }
LIB_EXPORT int  _plat__IsNvAvailable(void)                     { return s_NvIsAvailable ? 0 : 1; }

LIB_EXPORT int  _plat__NvMemoryRead(unsigned int o, unsigned int n, void *d)
                                                               { memcpy(d,&s_NV[o],n); return 0; }
LIB_EXPORT int  _plat__NvIsDifferent(unsigned int o, unsigned int n, void *d)
                                                               { return memcmp(&s_NV[o],d,n) != 0; }
LIB_EXPORT int  _plat__NvMemoryWrite(unsigned int o, unsigned int n, void *d)
                                                               { if(o+n > sizeof s_NV) return 0; memcpy(&s_NV[o],d,n); return 1; }
LIB_EXPORT int  _plat__NvMemoryClear(unsigned int o, unsigned int n)
                                                               { memset(&s_NV[o],0,n); return 0; }
LIB_EXPORT int  _plat__NvMemoryMove(unsigned int s, unsigned int d, unsigned int n)
                                                               { memmove(&s_NV[d],&s_NV[s],n); return 0; }
LIB_EXPORT int  _plat__NvCommit(void)                          { return 0; }
LIB_EXPORT void _plat__SetNvAvail(void)                        { s_NvIsAvailable = 1; }
LIB_EXPORT void _plat__ClearNvAvail(void)                      { s_NvIsAvailable = 0; }

LIB_EXPORT int _plat__GetNvReadyState(void)
{
    return s_NvIsAvailable ? 0 : 1;
}
LIB_EXPORT int _plat__NvGetChangedStatus(
    unsigned int startOffset,  // IN: read start
    unsigned int size,         // IN: size of bytes to read
    void*        data          // IN: data buffer
)
{
    (void)startOffset; (void)size;
    return 1;   
}
