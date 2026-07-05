/*
 * uart.h — NS16550A UART on QEMU virt at 0x10000000
 */

#ifndef UART_H
#define UART_H

#include <stdint.h>

void     uart_init(void);
void     uart_putc(char c);
int      uart_getc(void);          /* blocking */
int      uart_getc_nb(void);       /* non-blocking, -1 if empty */

void     uart_write(const void *buf, uint32_t len);
void     uart_read (void       *buf, uint32_t len);   /* blocks until full */

uint32_t uart_read_be32(void);
void     uart_write_be32(uint32_t v);

#endif
