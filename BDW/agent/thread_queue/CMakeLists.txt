project (thread_queue)
set(CMAKE_CXX_STANDARD 17)

add_library(${PROJECT_NAME} INTERFACE)
add_library(cle::thread_queue ALIAS ${PROJECT_NAME})
target_include_directories(${PROJECT_NAME} INTERFACE
        ${PROJECT_SOURCE_DIR}/include
        ${BDW_HEADERS}/json/include
        ${BDW_HEADERS}/spdlog/include
)
