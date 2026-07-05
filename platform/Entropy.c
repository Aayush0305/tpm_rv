/*
 * platform/Entropy.c — entropy source for the TPM and for WolfCrypt.
 */

#include <stdint.h>
#include <string.h>
#include "Tpm.h"


#define CLINT_MTIME_ADDR    0x0200BFF8u



static uint64_t s_puf_mix = 0;

void plat_set_puf_seed(const uint8_t *key, unsigned len)
{
   
    uint64_t acc = 0xCBF29CE484222325ull;  
    for (unsigned i = 0; i < len; i++) {
        acc ^= key[i];
        acc *= 0x100000001B3ull;           
    }
    s_puf_mix = acc;
}


static uint64_t read_mtime(void)
{
#if __riscv_xlen == 32
    volatile uint32_t *p = (volatile uint32_t *)CLINT_MTIME_ADDR;
    uint32_t lo, hi, hi2;
    do { hi = p[1]; lo = p[0]; hi2 = p[1]; } while (hi != hi2);
    return ((uint64_t)hi << 32) | lo;
#else
    return *(volatile uint64_t *)CLINT_MTIME_ADDR;
#endif
}

/* xorshift64*: not cryptographic, just an output mixer. */
static uint64_t splitmix(uint64_t *s)
{
    uint64_t z = (*s += 0x9E3779B97F4A7C15ull);
    z = (z ^ (z >> 30)) * 0xBF58476D1CE4E5B9ull;
    z = (z ^ (z >> 27)) * 0x94D049BB133111EBull;
    return z ^ (z >> 31);
}

static void fill_dev_random(uint8_t *out, uint32_t sz)
{
     static uint64_t state = 0xDEADBEEFCAFEBABEull;
     state ^= read_mtime() ^ s_puf_mix;    

    while (sz) {
        uint64_t v = splitmix(&state);
        state ^= read_mtime();          /* re-mix each block */
        uint32_t take = sz < 8 ? sz : 8;
        memcpy(out, &v, take);
        out += take;
        sz  -= take;
    }
}

/*   WolfCrypt seed callback   */
int my_rng_gen_seed(uint8_t *out, uint32_t sz)
{
    fill_dev_random(out, sz);
    return 0;      
}

/*   ms-tpm-20-ref Platform/Entropy.c API  
 *
 * The TPM platform layer asks us for raw entropy bytes.  Returns the
 * number of bytes provided (>= 0) or -1 on error.  -2 sometimes means
 * "no new entropy yet".  We always succeed with the requested size.
 */
LIB_EXPORT int32_t
_plat__GetEntropy(
    unsigned char *entropy,
    uint32_t       amount
)
{
    fill_dev_random(entropy, amount);
    return (int32_t)amount;
}
