#include "contract.h"
#include "jsmn.h"
/* jsmn is header-only and allocation-free: the caller sizes the token array.
 * A fixed array would make "too many tokens" indistinguishable from a parse
 * error, so grow until jsmn stops asking for more. */
int main(void) {
    size_t n; char *b = slurp(&n);
    unsigned cap = 256;
    for (;;) {
        jsmntok_t *toks = (jsmntok_t *)malloc(sizeof(jsmntok_t) * cap);
        if (!toks) { free(b); return R_REJECTED; }
        jsmn_parser p; jsmn_init(&p);
        int r = jsmn_parse(&p, b, n, toks, cap);
        free(toks);
        if (r == JSMN_ERROR_NOMEM) {
            if (cap > (1u << 24)) { free(b); return R_REJECTED; }
            cap *= 4; continue;
        }
        free(b);
        return (r < 0) ? R_REJECTED : R_PARSED;
    }
}
