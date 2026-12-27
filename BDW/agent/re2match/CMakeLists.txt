cmake_minimum_required(VERSION 3.10)
project(re2match)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED True)



include_directories(
  ${RE2_ROOT_DIR}/include
  ${ABSL_ROOT_DIR}/include
  ${ZLIB_ROOT_DIR}/include
)

link_directories(
  ${RE2_ROOT_DIR}/lib
  ${ABSL_ROOT_DIR}/lib
  ${ZLIB_ROOT_DIR}/lib
)
add_library(${PROJECT_NAME} src/re2match.cc)
add_library(cle::re2match ALIAS ${PROJECT_NAME})
target_include_directories(re2match
        PUBLIC ${BDW_HEADERS}/json/include
)
target_include_directories(re2match
        PUBLIC ${BDW_HEADERS}/spdlog/include
)
target_include_directories(re2match
        PUBLIC ../base64/include
)
target_link_libraries(re2match
        PRIVATE
        ${RE2_ROOT_DIR}/lib/libre2.a
        ${ZLIB_ROOT_DIR}/lib/libz.a
        pthread
        ${ABSL_ROOT_DIR}/lib/libabsl_strings.a
        ${ABSL_ROOT_DIR}/lib/libabsl_base.a
        ${ABSL_ROOT_DIR}/lib/libabsl_throw_delegate.a
        PUBLIC
        cle::base64
)
