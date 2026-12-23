#ifndef STORE_H
#define STORE_H
#include "scope_scale.h"
/* Nominal values when nothing valid is stored; false then. */
bool store_load(scope_record *r);
bool store_save(scope_record *r);
#endif
