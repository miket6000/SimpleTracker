#ifndef UNIT_TEST_STDLIB_H
#define UNIT_TEST_STDLIB_H
#include_next <stdlib.h>

/* newlib provides this on the firmware target; glibc does not. */
char *itoa(int value, char *result, int base);

#endif
