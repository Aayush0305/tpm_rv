/*
 * uart.c — NS16550A driver for QEMU virt
 *
 * QEMU virt maps a basic 16550 at 0x10000000.  Registers are 1-byte each,
 * accessed as MMIO.  We only need polling I/O.
 *
 * FIX: the spin-wait loops in uart_putc / uart_getc were missing their
 * empty-statement body (`;`), so the following statement became the loop
 * body.  In uart_putc that meant the character write happened *inside* the
 * spin instead of after it, so the byte was never sent once the line was
 * ready.  Each loop now has an explicit `{ }` body.
 */

#include "uart.h"

#define UART_BASE   0x10000000u

#define UART_THR    0       /* W: TX holding,  R: RX buffer */
#define UART_RBR    0
#define UART_IER    1
#define UART_FCR    2
#define UART_LCR    3
#define UART_MCR    4
#define UART_LSR    5

#define LSR_DR      0x01    /* data ready */
#define LSR_THRE    0x20    /* TX holding empty */

#define LCR_8N1     0x03

static volatile uint8_t *const UART = (volatile uint8_t *)UART_BASE;

static inline uint8_t r(int o)           { return UART[o]; }
static inline void    w(int o, uint8_t v){ UART[o] = v; }

void uart_init(void)
{
    /* QEMU's 16550 is mostly preconfigured, but be explicit. */
    w(UART_IER, 0x00);              /* no interrupts (poll) */
    w(UART_LCR, LCR_8N1);           /* 8 data, no parity, 1 stop */
    w(UART_FCR, 0x07);              /* enable + clear FIFOs */
    w(UART_MCR, 0x00);
}

void uart_putc(char c)
{
    /* Wait until the TX holding register is empty, THEN write. */
    while (!(r(UART_LSR) & LSR_THRE)) {
        /* spin */
    }
    w(UART_THR, (uint8_t)c);
}

int uart_getc(void)
{
    /* Wait until a byte is available, THEN read it. */
    while (!(r(UART_LSR) & LSR_DR)) {
        /* spin */
    }
    return r(UART_RBR);
}

int uart_getc_nb(void)
{
    if (!(r(UART_LSR) & LSR_DR))
        return -1;
    return r(UART_RBR);
}

void uart_write(const void *buf, uint32_t len)
{
    const uint8_t *p = buf;
    while (len--) uart_putc(*p++);
}

void uart_read(void *buf, uint32_t len)
{
    uint8_t *p = buf;
    while (len--) *p++ = (uint8_t)uart_getc();
}

uint32_t uart_read_be32(void)
{
    uint32_t v = 0;
    v |= ((uint32_t)(uint8_t)uart_getc()) << 24;
    v |= ((uint32_t)(uint8_t)uart_getc()) << 16;
    v |= ((uint32_t)(uint8_t)uart_getc()) <<  8;
    v |= ((uint32_t)(uint8_t)uart_getc());
    return v;
}

void uart_write_be32(uint32_t v)
{
    uart_putc((char)((v >> 24) & 0xff));
    uart_putc((char)((v >> 16) & 0xff));
    uart_putc((char)((v >>  8) & 0xff));
    uart_putc((char)( v        & 0xff));
}
