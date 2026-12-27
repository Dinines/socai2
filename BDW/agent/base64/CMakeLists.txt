project (base64)

add_library(${PROJECT_NAME} src/base64.cc)
add_library(cle::base64 ALIAS ${PROJECT_NAME})
target_include_directories( ${PROJECT_NAME}
        PUBLIC ${PROJECT_SOURCE_DIR}/include
)
target_include_directories( ${PROJECT_NAME}
        PUBLIC ../thread_queue/include
)
target_include_directories( ${PROJECT_NAME}
        PUBLIC ../structure/include
)
target_include_directories( ${PROJECT_NAME}
        PUBLIC ${BDW_HEADERS}/json/include
)
