/*
 * syscalls.c — it has newlib functions for bare-metal RISC-V
 *
 * Newlib's libc expects many of POSIX syscalls.  here I
 * wrote just enough that printf, malloc etc work.
 *
 *   _sbrk grows the heap inside the .heap region defined in linker.ld
 *  _write goes to UART
 *  _read returns zero (use uart_getc directly if you need input)
 *  the rest are just fillers that fail or do nothing
 */

#include <errno.h>
#include <sys/stat.h>
#include <sys/types.h>
#include <sys/times.h>
#include <unistd.h>

#include "uart.h"

/* Provided by linker.ld */
extern char _heap_start;
extern char _heap_end;

/*  heap   */
void *_sbrk(ptrdiff_t incr)
{
    static char *brk = 0;
    char        *prev;

    if (brk == 0)
        brk = &_heap_start;

    if (brk + incr > &_heap_end) {
        errno = ENOMEM;
        return (void *)-1;
    }

    prev = brk;
    brk += incr;
    return prev;
}

/*   stdio   */
int _write(int fd, const char *buf, int len)
{
    (void)fd;
    for (int i = 0; i < len; i++)
        uart_putc(buf[i]);
    return len;
}

int _read(int fd, char *buf, int len)
{
    (void)fd; (void)buf; (void)len;
    return 0;   /* main loop reads UART directly */
}


int _close(int fd)             { (void)fd; return -1; }
int _fstat(int fd, struct stat *st) { (void)fd; st->st_mode = S_IFCHR; return 0; }
int _isatty(int fd)            { (void)fd; return 1; }
int _lseek(int fd, int o, int w){ (void)fd; (void)o; (void)w; return 0; }
int _open(const char *p, int f, int m){ (void)p;(void)f;(void)m; return -1; }
int _stat(const char *p, struct stat *s){ (void)p;(void)s; return -1; }
int _link(const char *o, const char *n){ (void)o;(void)n; return -1; }
int _unlink(const char *p)     { (void)p; return -1; }
void _exit(int code)           { (void)code; for (;;) __asm__ volatile("wfi"); }
int  _kill(int pid, int sig)   { (void)pid; (void)sig; errno = EINVAL; return -1; }
int  _getpid(void)             { return 1; }
int  _wait(int *s)             { (void)s; errno = ECHILD; return -1; }
int  _execve(const char *p, char *const a[], char *const e[])
{ (void)p;(void)a;(void)e; errno = ENOMEM; return -1; }
int  _fork(void)               { errno = EAGAIN; return -1; }
clock_t _times(struct tms *buf){ (void)buf; return -1; }
int     _gettimeofday(struct timeval *tv, void *tz)
{ (void)tv; (void)tz; return -1; }
