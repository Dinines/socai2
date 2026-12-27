cmake_minimum_required(VERSION 3.16)
if(CMAKE_SOURCE_DIR STREQUAL CMAKE_CURRENT_SOURCE_DIR)
    project(bdw_exec_check LANGUAGES C)
    if(BDW_ENABLE_EBPF OR EXISTS "${CMAKE_CURRENT_SOURCE_DIR}/../../cmake/BdwBpf.cmake")
        include(../../cmake/BdwBpf.cmake)
    endif()
endif()

add_library(bdw_exec STATIC exec_source.c)
target_include_directories(bdw_exec PUBLIC "${CMAKE_CURRENT_SOURCE_DIR}")
if(BDW_ENABLE_EBPF)
    set(obj "${CMAKE_CURRENT_BINARY_DIR}/exec.bpf.o")
    set(skel "${CMAKE_CURRENT_BINARY_DIR}/exec.skel.h")
    add_custom_command(OUTPUT "${skel}"
        BYPRODUCTS "${obj}"
        COMMAND "${BDW_BPF_CLANG}" -g -O2 -target bpf -Wall -Werror
                "-I${BDW_BPF_HEADERS}" "-I/usr/include/${CMAKE_LIBRARY_ARCHITECTURE}"
                -c "${CMAKE_CURRENT_SOURCE_DIR}/exec.bpf.c" -o "${obj}"
        COMMAND "${BDW_BPFTOOL}" gen skeleton "${obj}" name bdw_exec_bpf > "${skel}.tmp"
        COMMAND "${CMAKE_COMMAND}" -E rename "${skel}.tmp" "${skel}"
        DEPENDS exec.bpf.c exec_record.h VERBATIM)
    target_sources(bdw_exec PRIVATE "${skel}")
    target_compile_definitions(bdw_exec PRIVATE BDW_EXEC_BPF=1)
    target_include_directories(bdw_exec PRIVATE "${CMAKE_CURRENT_BINARY_DIR}" "${BDW_BPF_HEADERS}")
    target_link_libraries(bdw_exec PRIVATE "${BDW_LIBBPF}" "${BDW_LIBELF}" "${BDW_LIBZ}")
endif()
