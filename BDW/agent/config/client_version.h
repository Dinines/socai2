#pragma once

#ifdef BDW_CLIENT_VERSION
#define CLIENT_VERSION BDW_CLIENT_VERSION
#else
#define CLIENT_VERSION "ebpf1.0"
#endif
