project(bdw_client)
add_executable(${PROJECT_NAME} src/bdw_client.cc)
set(CMAKE_CXX_STANDARD 17)
include_directories(
  ${RE2_ROOT_DIR}/include
  ${ABSL_ROOT_DIR}/include
  ${ZLIB_ROOT_DIR}/include
  ${OPENSSL_ROOT_DIR}/include
)

link_directories(
  ${RE2_ROOT_DIR}/lib
  ${ABSL_ROOT_DIR}/lib
  ${ZLIB_ROOT_DIR}/lib
  ${OPENSSL_ROOT_DIR}/lib
)
set(STATIC_FLAGS -Wall -static -lrt  -pthread -Wl,--whole-archive  -lpthread -Wl,--no-whole-archive)
target_link_libraries(${PROJECT_NAME}
        cle::thread_queue
        cle::stru
        cle::cbpf
        bdw_owner
        bdw_exec
        cle::alert_report
        cle::re2match
        ${STATIC_FLAGS}
)

target_include_directories( ${PROJECT_NAME}
        PUBLIC ../re2match/include
)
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
)
