execute_process(COMMAND "${tool}" gen skeleton "${object}" name bdw_packet
                OUTPUT_FILE "${output}.tmp" RESULT_VARIABLE result)
if(NOT result STREQUAL "0")
    message(FATAL_ERROR "bpftool gen skeleton failed: ${result}")
endif()
file(RENAME "${output}.tmp" "${output}")
