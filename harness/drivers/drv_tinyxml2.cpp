extern "C" {
#include "contract.h"
}
#include "tinyxml2.h"
int main() {
    size_t n; char *b = slurp(&n);
    tinyxml2::XMLDocument doc;
    tinyxml2::XMLError e = doc.Parse(b, n);
    free(b);
    return (e == tinyxml2::XML_SUCCESS) ? R_PARSED : R_REJECTED;
}
