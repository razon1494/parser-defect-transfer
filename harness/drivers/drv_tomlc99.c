#include "contract.h"
#include "toml.h"
int main(void) {
    char *b = slurp(NULL);
    char err[256];
    toml_table_t *t = toml_parse(b, err, sizeof(err));  /* mutates b in place */
    if (!t) { free(b); return R_REJECTED; }
    toml_free(t); free(b); return R_PARSED;
}
