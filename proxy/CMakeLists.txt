cmake_minimum_required(VERSION 3.20)
project(kotor2_quest_markers C CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_MSVC_RUNTIME_LIBRARY "MultiThreaded")  # /MT: static CRT, no redistributable needed

add_library(opengl32 SHARED proxy.cpp opengl32.def)
set_target_properties(opengl32 PROPERTIES
    OUTPUT_NAME "opengl32"
    RUNTIME_OUTPUT_DIRECTORY "${CMAKE_BINARY_DIR}/bin")
target_compile_definitions(opengl32 PRIVATE _CRT_SECURE_NO_WARNINGS)
if(MSVC)
    target_compile_options(opengl32 PRIVATE /W3)
    target_link_options(opengl32 PRIVATE /DEF:${CMAKE_CURRENT_SOURCE_DIR}/opengl32.def)
endif()
