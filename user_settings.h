
#ifndef WOLFSSL_USER_SETTINGS_H
#define WOLFSSL_USER_SETTINGS_H

#ifdef __cplusplus
extern "C" {
#endif

#define WOLFCRYPT_ONLY              /* no TLS */
#define SINGLE_THREADED
#define NO_FILESYSTEM
#define NO_WRITEV
#define NO_MAIN_DRIVER
#define NO_ERROR_STRINGS            /* save flash */
#define NO_WOLFSSL_DIR
#define NO_DEV_RANDOM               /* we provide our own seed via CUSTOM_RAND_GENERATE_SEED */
#define WOLFSSL_IGNORE_FILE_WARN
#define WOLFSSL_USER_IO
/* Stop WolfSSL from polluting global names like SHA256, SHA384 */
#define OPENSSL_COEXIST
#define NO_OLD_SHA_NAMES
#define NO_OLD_NAMES
#define NO_OLD_TLS
/* RISC-V rv32 is 32-bit; let WolfCrypt know */
#define SIZEOF_LONG          4
#define SIZEOF_LONG_LONG     8

/*  big-int math (RSA / DH / ECC need this)  */
#define USE_FAST_MATH
#define TFM_TIMING_RESISTANT
#define WC_RSA_BLINDING
#define FP_MAX_BITS          8192   /* enough for RSA-4096 with headroom */




/*  hashes */
#define WOLFSSL_SHA224
#define WOLFSSL_SHA384
#define WOLFSSL_SHA512
#define WOLFSSL_SHA3
/* SHA-1 and SHA-256 are on by default.  TPM 2.0 needs SHA-1 even though
 * it is deprecated for new uses; do NOT define NO_SHA. */

/*  HMAC / KDFs  */
/* HMAC is on by default. */
#define HAVE_HKDF

/*  symmetric  */
/* AES is on by default.  TPM uses ECB/CBC/CFB/CTR/OFB modes. */
#define WOLFSSL_AES_DIRECT
#define WOLFSSL_AES_COUNTER
#define WOLFSSL_AES_CFB
#define WOLFSSL_AES_OFB
#define HAVE_AES_ECB
#define HAVE_AESGCM                 /* harmless; some profiles enable it */

/* TPM 2.0 also defines optional algorithms.  Disable the ones you don't
 * care about to shrink the binary.  Camellia and SM4 are common to drop. */
#define NO_RC4
#define NO_DES3
#define NO_MD4
#define NO_MD5
#define NO_HC128
#define NO_RABBIT

/*  public key  */
/* RSA is on by default. */
#define WOLFSSL_KEY_GEN             /* needed for RSA / ECC keygen inside TPM */
#define WC_RSA_PSS

#define HAVE_ECC
#define ECC_TIMING_RESISTANT
#define HAVE_ECC256
#define HAVE_ECC384
#define HAVE_ECC521
#define ECC_SHAMIR
#define WOLFSSL_CUSTOM_CURVES       /* TPM exposes some non-NIST curves */
#define HAVE_ECC_CDH

/*   RNG  */
#define HAVE_HASHDRBG
#define CUSTOM_RAND_GENERATE_SEED   my_rng_gen_seed

/*   memory    */
#define WOLFSSL_SMALL_STACK         /* heap for big locals; we have a heap */
#define USE_SLOW_SHA                /* smaller code, slower*/
#define USE_SLOW_SHA256
#define USE_SLOW_SHA512

/*   platform plumbing   */
/* WolfCrypt asks for current time for cert checks; TPM doesn't use certs,
 * but a few code paths still call it.  So i provided a filler function in syscalls.c that does nothing */
#define NO_ASN_TIME

/* No file-backed cert/key loading. */
#define NO_CERTS


#ifdef __cplusplus
}
#endif

#endif /* WOLFSSL_USER_SETTINGS_H */
