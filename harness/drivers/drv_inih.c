#include "contract.h"
#include "ini.h"
static int noop(void *u, const char *s, const char *n, const char *v) {
    (void)u; (void)s; (void)n; (void)v; return 1;
}
int main(void) {
    char *b = slurp(NULL);
    int r = ini_parse_string(b, noop, NULL);
    free(b);
    return (r == 0) ? R_PARSED : R_REJECTED;
}
