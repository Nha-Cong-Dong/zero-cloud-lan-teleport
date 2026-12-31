cmake_minimum_required(VERSION 3.20)
project(TeleportShellExt LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

add_library(TeleportShellExt SHARED
    TeleportShellExt.cpp
    TeleportShellExt.def
)

if(MSVC)
    target_compile_options(TeleportShellExt PRIVATE /W4 /O2 /MT)
    target_link_options(TeleportShellExt PRIVATE /OPT:REF /OPT:ICF)
endif()

target_link_libraries(TeleportShellExt PRIVATE ole32 shlwapi)
