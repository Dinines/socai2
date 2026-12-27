project (aes)

add_library(${PROJECT_NAME} src/AES.cpp)
add_library(cle::aes ALIAS ${PROJECT_NAME})
target_include_directories( ${PROJECT_NAME}
        PUBLIC ${PROJECT_SOURCE_DIR}/include
)
