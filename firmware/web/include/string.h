/* WebAssembly has no C library; web.c defines these two. */
#include <stddef.h>
void *memset(void *to, int value, size_t n);
void *memcpy(void *restrict to, const void *restrict from, size_t n);
