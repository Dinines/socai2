cmake_minimum_required(VERSION 3.16)
if(CMAKE_SOURCE_DIR STREQUAL CMAKE_CURRENT_SOURCE_DIR)
    project(owner_check LANGUAGES C CXX)
    include(CTest)
    include(../../cmake/BdwBpf.cmake)
endif()

add_library(bdw_owner STATIC owner.cpp)
target_compile_features(bdw_owner PUBLIC cxx_std_17)
target_include_directories(bdw_owner PUBLIC "${CMAKE_CURRENT_SOURCE_DIR}"
                           PRIVATE "../../net_detect")
if(BDW_ENABLE_EBPF)
    set(obj "${CMAKE_CURRENT_BINARY_DIR}/owner.bpf.o")
    set(skel "${CMAKE_CURRENT_BINARY_DIR}/owner.skel.h")
    add_custom_command(OUTPUT "${skel}"
        BYPRODUCTS "${obj}"
        COMMAND "${BDW_BPF_CLANG}" -g -O2 -target bpf -Wall -Werror
                "-I${BDW_BPF_HEADERS}" "-I${BDW_BPF_HEADERS}/${CMAKE_LIBRARY_ARCHITECTURE}"
                -c "${CMAKE_CURRENT_SOURCE_DIR}/owner.bpf.c" -o "${obj}"
        COMMAND "${BDW_BPFTOOL}" gen skeleton "${obj}" name bdw_owner_bpf > "${skel}.tmp"
        COMMAND "${CMAKE_COMMAND}" -E rename "${skel}.tmp" "${skel}"
        DEPENDS owner.bpf.c query.h VERBATIM)
    target_sources(bdw_owner PRIVATE loader.c "${skel}")
    target_compile_definitions(bdw_owner PRIVATE BDW_OWNER_BPF)
    target_include_directories(bdw_owner PRIVATE "${CMAKE_CURRENT_BINARY_DIR}" "${BDW_BPF_HEADERS}")
    target_link_libraries(bdw_owner PRIVATE "${BDW_LIBBPF}" "${BDW_LIBELF}" "${BDW_LIBZ}")
endif()

if(BUILD_TESTING)
    add_executable(bdw_owner_test test.cpp)
    target_include_directories(bdw_owner_test PRIVATE "../../net_detect")
    target_link_libraries(bdw_owner_test PRIVATE bdw_owner)
    if(BDW_ENABLE_EBPF)
        target_compile_definitions(bdw_owner_test PRIVATE BDW_OWNER_BPF)
        # Explicit, isolated container only. Never run this as an ordinary CTest.
        add_executable(bdw_owner_isolated EXCLUDE_FROM_ALL isolated.cpp)
        target_link_libraries(bdw_owner_isolated PRIVATE bdw_owner)
    endif()
    add_test(NAME bdw_owner_test COMMAND bdw_owner_test)
endif()
