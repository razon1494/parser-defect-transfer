#include "contract.h"
#include "cJSON.h"
int main(void) {
    size_t n; char *b = slurp(&n);
    cJSON *j = cJSON_ParseWithLength(b, n);
    if (!j) { free(b); return R_REJECTED; }
    cJSON_Delete(j); free(b); return R_PARSED;
}
