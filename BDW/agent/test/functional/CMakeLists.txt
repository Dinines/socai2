find_package(Threads REQUIRED)

function(bdw_functional_test module)
    set(name "bdw_test_${module}")
    add_executable(${name} "${module}.cpp")
    target_compile_features(${name} PRIVATE cxx_std_17)
    target_include_directories(${name} PRIVATE
        "${CMAKE_SOURCE_DIR}/structure/include"
        "${CMAKE_SOURCE_DIR}/thread_queue/include"
        "${CMAKE_SOURCE_DIR}/schedule/src"
        "${CMAKE_SOURCE_DIR}/sys"
        "${BDW_HEADERS}/json/include"
        "${BDW_HEADERS}/spdlog/include")
    target_link_libraries(${name} PRIVATE Threads::Threads)
    add_test(NAME ${name} COMMAND ${name})
    set_tests_properties(${name} PROPERTIES TIMEOUT 15)
endfunction()

bdw_functional_test(host)
bdw_functional_test(network_report)
bdw_functional_test(adapters)
bdw_functional_test(schedule_exit)
bdw_functional_test(file_wait)
target_include_directories(bdw_test_file_wait PRIVATE "${CMAKE_SOURCE_DIR}/file")
bdw_functional_test(file_short_read)
target_include_directories(bdw_test_file_short_read PRIVATE "${CMAKE_SOURCE_DIR}/file")
target_link_libraries(bdw_test_file_short_read PRIVATE -Wl,--wrap=read)
bdw_functional_test(http_wait)
target_include_directories(bdw_test_http_wait PRIVATE "${BDW_HEADERS}/http/include")

bdw_functional_test(queue)
bdw_functional_test(periodic)
bdw_functional_test(config)
file(MAKE_DIRECTORY "${CMAKE_CURRENT_BINARY_DIR}/config-work/logs")
set_tests_properties(bdw_test_config PROPERTIES
    WORKING_DIRECTORY "${CMAKE_CURRENT_BINARY_DIR}/config-work")
bdw_functional_test(rules)
target_include_directories(bdw_test_rules PRIVATE
    "${CMAKE_SOURCE_DIR}/re2match/include"
    "${RE2_ROOT_DIR}/include"
    "${ABSL_ROOT_DIR}/include")
target_link_libraries(bdw_test_rules PRIVATE cle::re2match
    -pthread -Wl,--whole-archive -lpthread -Wl,--no-whole-archive)
file(MAKE_DIRECTORY "${CMAKE_CURRENT_BINARY_DIR}/rules-work")
set_tests_properties(bdw_test_rules PROPERTIES
    WORKING_DIRECTORY "${CMAKE_CURRENT_BINARY_DIR}/rules-work")

# Exercise the actual RE2 snapshot, command callback and alert queue.
# The test supplies synthetic argv and metadata and never opens an exec source.
bdw_functional_test(exec_match)
target_include_directories(bdw_test_exec_match PRIVATE
    "${CMAKE_SOURCE_DIR}/bash_command"
    "${CMAKE_SOURCE_DIR}/re2match/include"
    "${RE2_ROOT_DIR}/include"
    "${ABSL_ROOT_DIR}/include")
target_link_libraries(bdw_test_exec_match PRIVATE cle::re2match bdw_exec
    -pthread -Wl,--whole-archive -lpthread -Wl,--no-whole-archive)
file(MAKE_DIRECTORY "${CMAKE_CURRENT_BINARY_DIR}/exec-match-work/logs")
set_tests_properties(bdw_test_exec_match PROPERTIES
    WORKING_DIRECTORY "${CMAKE_CURRENT_BINARY_DIR}/exec-match-work")

bdw_functional_test(delivery)
target_include_directories(bdw_test_delivery PRIVATE "${CMAKE_SOURCE_DIR}/inotify")
target_link_libraries(bdw_test_delivery PRIVATE
    -pthread -Wl,--whole-archive -lpthread -Wl,--no-whole-archive)
file(MAKE_DIRECTORY "${CMAKE_CURRENT_BINARY_DIR}/delivery-work/logs")
set_tests_properties(bdw_test_delivery PROPERTIES
    WORKING_DIRECTORY "${CMAKE_CURRENT_BINARY_DIR}/delivery-work")

bdw_functional_test(shutdown)
target_include_directories(bdw_test_shutdown PRIVATE "${CMAKE_SOURCE_DIR}/client/src")
target_link_libraries(bdw_test_shutdown PRIVATE
    -pthread -Wl,--whole-archive -lpthread -Wl,--no-whole-archive)
file(MAKE_DIRECTORY "${CMAKE_CURRENT_BINARY_DIR}/shutdown-work")
set_tests_properties(bdw_test_shutdown PROPERTIES
    WORKING_DIRECTORY "${CMAKE_CURRENT_BINARY_DIR}/shutdown-work")

foreach(module inv_workers inv_deadline periodic_reports)
    bdw_functional_test(${module})
    target_include_directories(bdw_test_${module} PRIVATE "${CMAKE_SOURCE_DIR}/pool")
    target_link_libraries(bdw_test_${module} PRIVATE
        -pthread -Wl,--whole-archive -lpthread -Wl,--no-whole-archive)
endforeach()

# Exercise the live decision and queue with synthetic owner providers only.
bdw_functional_test(owner_integration)
target_include_directories(bdw_test_owner_integration PRIVATE
    "${CMAKE_SOURCE_DIR}/net_detect"
    "${CMAKE_SOURCE_DIR}/re2match/include"
    "${RE2_ROOT_DIR}/include"
    "${ABSL_ROOT_DIR}/include")
target_link_libraries(bdw_test_owner_integration PRIVATE cle::re2match
    -pthread -Wl,--whole-archive -lpthread -Wl,--no-whole-archive)
file(MAKE_DIRECTORY "${CMAKE_CURRENT_BINARY_DIR}/owner-work/logs")
set_tests_properties(bdw_test_owner_integration PROPERTIES
    WORKING_DIRECTORY "${CMAKE_CURRENT_BINARY_DIR}/owner-work")

if(BDW_ENABLE_EBPF)
    # Explicitly isolated kernel check. Do not register with ordinary CTest.
    add_executable(bdw_owner_short EXCLUDE_FROM_ALL owner_short.cpp)
    target_include_directories(bdw_owner_short PRIVATE
        "${CMAKE_SOURCE_DIR}/net_detect" "${CMAKE_SOURCE_DIR}/re2match/include"
        "${CMAKE_SOURCE_DIR}/sys" "${CMAKE_SOURCE_DIR}/ebpf/packet"
        "${RE2_ROOT_DIR}/include" "${ABSL_ROOT_DIR}/include")
    target_link_libraries(bdw_owner_short PRIVATE cle::cbpf bdw_owner cle::re2match
        -pthread -Wl,--whole-archive -lpthread -Wl,--no-whole-archive)
    add_executable(bdw_owner_cost EXCLUDE_FROM_ALL owner_cost.cpp)
    target_include_directories(bdw_owner_cost PRIVATE
        "${CMAKE_SOURCE_DIR}/net_detect" "${CMAKE_SOURCE_DIR}/re2match/include"
        "${CMAKE_SOURCE_DIR}/sys" "${CMAKE_SOURCE_DIR}/ebpf/packet"
        "${RE2_ROOT_DIR}/include" "${ABSL_ROOT_DIR}/include")
    target_link_libraries(bdw_owner_cost PRIVATE cle::cbpf bdw_owner cle::re2match
        -pthread -Wl,--whole-archive -lpthread -Wl,--no-whole-archive)
endif()
