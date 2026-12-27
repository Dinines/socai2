#pragma once

#include "client_version.h"
#include <cstdio>
#include <cstring>

namespace bdw_version {
inline bool print_if_requested(int argc, char* const argv[], const char* program) {
    if (argc != 2 || std::strcmp(argv[1], "--version") != 0) return false;
    std::printf("%s %s\n", program, CLIENT_VERSION);
    return true;
}
}
