#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
#include <time.h>
#include <libtpms/tpm_types.h>
#include <libtpms/tpm_library.h>
#include <libtpms/tpm_error.h>

// Helper to get time in milliseconds
double get_time_ms() {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (ts.tv_sec * 1000.0) + (ts.tv_nsec / 1000000.0);
}

// ── TPM 2.0 Command Packets ──────────────────────────────────────────

// TPM2_Startup(SU_CLEAR)
unsigned char cmd_startup[] = {
    0x80, 0x01, 0x00, 0x00, 0x00, 0x0c, 0x00, 0x00, 0x01, 0x44, 0x00, 0x00
};

// TPM2_GetRandom(32 bytes)
unsigned char cmd_getrandom[] = {
    0x80, 0x02, 0x00, 0x00, 0x00, 0x43, 0x00, 0x00, 0x01, 0x31, 0x40, 0x00, 
    0x00, 0x01, 0x00, 0x00, 0x00, 0x09, 0x40, 0x00, 0x00, 0x09, 0x00, 0x00, 
    0x00, 0x00, 0x00, 0x00, 0x04, 0x00, 0x00, 0x00, 0x00, 0x00, 0x1a, 0x00, 
    0x01, 0x00, 0x0b, 0x00, 0x03, 0x00, 0x72, 0x00, 0x00, 0x00, 0x06, 0x00, 
    0x80, 0x00, 0x43, 0x00, 0x10, 0x08, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00
};
int main() {
    TPM_RESULT res;
    unsigned char *resp = NULL;
    uint32_t resp_size = 0;
    uint32_t resp_buf_size = 0;

    printf("============================================================\n");
    printf("  Direct libtpms Benchmark (Zero OS IPC Overhead)\n");
    printf("============================================================\n\n");

    // 1. Initialize TPM 2.0 in memory
    TPMLIB_ChooseTPMVersion(TPMLIB_TPM_VERSION_2);
    res = TPMLIB_MainInit();
    if (res != TPM_SUCCESS) {
        printf("Failed to initialize libtpms: 0x%04x\n", res);
        return 1;
    }

    // 2. Send Startup Command
    res = TPMLIB_Process(&resp, &resp_size, &resp_buf_size, cmd_startup, sizeof(cmd_startup));
    if (res != TPM_SUCCESS) {
        printf("Startup failed.\n");
        return 1;
    }
    printf("TPM Initialized successfully.\n\n");

    // 3. Benchmark GetRandom
    int iterations = 20;
    double start_time = get_time_ms();

    for (int i = 0; i < iterations; i++) {
        res = TPMLIB_Process(&resp, &resp_size, &resp_buf_size, cmd_getrandom, sizeof(cmd_getrandom));
        if (res != TPM_SUCCESS) {
            printf("Command failed on iteration %d\n", i);
            break;
        }
    }

    double end_time = get_time_ms();
    double total_ms = end_time - start_time;
    double avg_ms = total_ms / iterations;

    printf("Command: tpm2_createprimary -C o -G rsa2048 -c /tmp/rsap.ctx\n");
    printf("Iterations: %d\n", iterations);
    printf("Total time: %.2f ms\n", total_ms);
    printf("Average time per command: %.4f ms\n\n", avg_ms);

    // Teardown
    free(resp);
    TPMLIB_Terminate();
    
    return 0;
}
