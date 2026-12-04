/* Exit-code contract shared by every driver.
 *   0  parsed      input accepted
 *   1  rejected    parser refused it, cleanly -- NOT a bug
 *   signal/abort   sanitizer or crash -- a bug
 * ASAN_OPTIONS=abort_on_error=1 is set by the runner so sanitizer findings
 * arrive as SIGABRT; ASan's own exit code 1 would collide with "rejected". */
#define R_PARSED   0
#define R_REJECTED 1

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

/* Read all of stdin into a NUL-terminated buffer. Several targets require a
 * C string rather than a pointer+length, so the NUL is always appended. */
static char *slurp(size_t *out_len) {
    size_t cap = 1 << 16, len = 0;
    char *buf = (char *)malloc(cap);
    if (!buf) exit(R_REJECTED);
    for (;;) {
        if (len + 4096 + 1 > cap) {
            cap *= 2;
            char *nb = (char *)realloc(buf, cap);
            if (!nb) { free(buf); exit(R_REJECTED); }
            buf = nb;
        }
        size_t n = fread(buf + len, 1, 4096, stdin);
        len += n;
        if (n < 4096) break;
    }
    buf[len] = '\0';
    if (out_len) *out_len = len;
    return buf;
}
