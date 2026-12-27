project(bdw_sch)
add_executable(${PROJECT_NAME} src/bdw_sch.cc)
set(CMAKE_CXX_STANDARD 17)
include_directories(
  ${ZLIB_ROOT_DIR}/include
  ${OPENSSL_ROOT_DIR}/include
  ${RE2_ROOT_DIR}/include
  ${ABSL_ROOT_DIR}/include
)
if(TARGET cle::re2match)
    set(RE2MATCH_LIBS cle::re2match)
    set(RE2MATCH_INCLUDES ../re2match/include)
else()
    set(RE2MATCH_LIBS "")
    set(RE2MATCH_INCLUDES "")
    message(STATUS "re2match not available, building without regex matching support")
endif()

set(STATIC_FLAGS -Wall -static -lrt  -pthread -Wl,--whole-archive  -lpthread -Wl,--no-whole-archive)
target_link_libraries(${PROJECT_NAME}
        cle::thread_queue
        cle::stru
        ${RE2MATCH_LIBS}
        cle::aes
        ${OPENSSL_LIB_DIR}/libssl.a
        ${OPENSSL_LIB_DIR}/libcrypto.a
        ${ZLIB_ROOT_DIR}/lib/libz.a
        pthread
        dl
        ${STATIC_FLAGS}
)
if(RE2MATCH_INCLUDES)
target_include_directories( ${PROJECT_NAME}
        PUBLIC ${RE2MATCH_INCLUDES}
)
endif()
target_include_directories( ${PROJECT_NAME}
        PUBLIC ../net_detect
)
target_include_directories( ${PROJECT_NAME}
        PUBLIC ../pool
)
target_include_directories( ${PROJECT_NAME}
        PUBLIC ../inotify
)
target_include_directories( ${PROJECT_NAME}
        PUBLIC ../bash_command
)
target_include_directories( ${PROJECT_NAME}
        PUBLIC ../file
)
target_include_directories( ${PROJECT_NAME}
        PUBLIC ../sys
        PUBLIC ${BDW_HEADERS}/http/include
)
