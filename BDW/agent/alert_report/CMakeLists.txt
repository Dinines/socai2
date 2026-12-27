project (alert_report)
include_directories(
  ${ZLIB_ROOT_DIR}/include
  ${OPENSSL_ROOT_DIR}/include
)
add_library(${PROJECT_NAME} src/alert_report.cc)
add_library(cle::alert_report ALIAS ${PROJECT_NAME})
target_link_libraries(${PROJECT_NAME}
        PUBLIC
        cle::stru
        cle::thread_queue
        ${OPENSSL_LIB_DIR}/libssl.a
        ${OPENSSL_LIB_DIR}/libcrypto.a
        ${ZLIB_ROOT_DIR}/lib/libz.a
        pthread
        dl
)
target_include_directories(${PROJECT_NAME}
        PUBLIC
        ${PROJECT_SOURCE_DIR}/include
        ../thread_queue/include
        ../structure/include
        ${BDW_HEADERS}/json/include
        ${BDW_HEADERS}/http/include
)
