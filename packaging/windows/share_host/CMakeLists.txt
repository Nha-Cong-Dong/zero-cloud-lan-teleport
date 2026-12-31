cmake_minimum_required(VERSION 3.20)
project(TeleportShareHost LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

add_executable(TeleportShareHost WIN32
    TeleportShareHost.cpp
)

if(MSVC)
    target_compile_options(TeleportShareHost PRIVATE /W4 /O2 /MT /await)
    target_link_options(TeleportShareHost PRIVATE /OPT:REF /OPT:ICF)
endif()

target_link_libraries(TeleportShareHost PRIVATE windowsapp)
