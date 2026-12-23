/* Small test helpers: every failed expectation is printed, and the program ends with 1. */
#ifndef CHECK_H
#define CHECK_H
#include <stdio.h>
static int check_count, check_failed;
#define CHECK(ok) do { check_count++; if (!(ok)) { check_failed++; printf("FAIL %s:%d %s\n", __FILE__, __LINE__, #ok); } } while (0)
#define CHECK_NEAR(a, b, by) do { double a_ = (a), b_ = (b); check_count++; if (!(a_ - b_ <= (by) && b_ - a_ <= (by))) { \
    check_failed++; printf("FAIL %s:%d %s = %g, expected %g +- %g\n", __FILE__, __LINE__, #a, a_, b_, (double)(by)); } } while (0)
#define CHECK_END(name) (printf("%s %s: %d of %d checks\n", check_failed ? "FAIL" : "PASS", name, check_count - check_failed, check_count), check_failed != 0)
#endif
