project (cbpf)

add_library(${PROJECT_NAME} src/cbpf.cc)
add_library(cle::cbpf ALIAS ${PROJECT_NAME})
target_link_libraries(${PROJECT_NAME}  PUBLIC cle::stru cle::thread_queue PRIVATE cle::packet_filter)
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
