#include "contract.h"
#include "parson.h"
int main(void) {
    char *b = slurp(NULL);
    JSON_Value *v = json_parse_string(b);
    if (!v) { free(b); return R_REJECTED; }
    json_value_free(v); free(b); return R_PARSED;
}
