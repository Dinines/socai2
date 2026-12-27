cmake_minimum_required(VERSION 3.16)
project(bdw_packet LANGUAGES C CXX)

if(CMAKE_SOURCE_DIR STREQUAL CMAKE_CURRENT_SOURCE_DIR)
    include(CTest)
    include(../../cmake/BdwBpf.cmake)
endif()

add_library(packet_filter STATIC filter.cc)
add_library(cle::packet_filter ALIAS packet_filter)
target_include_directories(packet_filter PUBLIC "${CMAKE_CURRENT_SOURCE_DIR}")
target_compile_features(packet_filter PUBLIC cxx_std_17)

if(BDW_ENABLE_EBPF)
    set(bpf_include "${BDW_BPF_HEADERS}")
    if(EXISTS "${bpf_include}/libbpf.h")
        get_filename_component(bpf_include "${bpf_include}" DIRECTORY)
    endif()
    foreach(header bpf_helpers.h bpf_endian.h libbpf.h)
        if(NOT EXISTS "${bpf_include}/bpf/${header}")
            message(FATAL_ERROR "Missing bpf/${header} in ${bpf_include}")
        endif()
    endforeach()

    set(object "${CMAKE_CURRENT_BINARY_DIR}/filter.bpf.o")
    set(skeleton "${CMAKE_CURRENT_BINARY_DIR}/filter.skel.h")
    add_custom_command(OUTPUT "${skeleton}"
        BYPRODUCTS "${object}"
        COMMAND "${BDW_BPF_CLANG}" -target bpfel -O2 -g -Wall -Werror
            "-I${bpf_include}" "-I/usr/include/${CMAKE_LIBRARY_ARCHITECTURE}"
            -c "${CMAKE_CURRENT_SOURCE_DIR}/filter.bpf.c" -o "${object}"
        COMMAND "${CMAKE_COMMAND}" "-Dtool=${BDW_BPFTOOL}" "-Dobject=${object}"
            "-Doutput=${skeleton}" -P "${CMAKE_CURRENT_SOURCE_DIR}/skeleton.cmake"
        DEPENDS filter.bpf.c skeleton.cmake
        VERBATIM)
    target_sources(packet_filter PRIVATE loader.c "${skeleton}")
    target_include_directories(packet_filter PRIVATE "${bpf_include}" "${CMAKE_CURRENT_BINARY_DIR}")
    target_compile_definitions(packet_filter PRIVATE BDW_ENABLE_EBPF=1)
    target_link_libraries(packet_filter PRIVATE "${BDW_LIBBPF}" "${BDW_LIBELF}" "${BDW_LIBZ}")
endif()

if(BUILD_TESTING)
    add_executable(bdw_packet_test test.cc)
    target_link_libraries(bdw_packet_test PRIVATE cle::packet_filter)
    add_test(NAME bdw_packet_filter COMMAND bdw_packet_test)
    if(BDW_ENABLE_EBPF)
        add_test(NAME bdw_packet_ebpf COMMAND bdw_packet_test --require-ebpf)
        set_tests_properties(bdw_packet_ebpf PROPERTIES SKIP_RETURN_CODE 77)
    endif()
endif()
