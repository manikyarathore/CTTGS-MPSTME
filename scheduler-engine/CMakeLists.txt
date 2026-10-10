cmake_minimum_required(VERSION 3.15)
project(cttgs_scheduler_engine CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

find_package(Threads REQUIRED)

# httplib.h and json.hpp are header-only libraries vendored into third_party/.
# See README.md in this folder for exactly where to get them.
include_directories(${CMAKE_SOURCE_DIR}/third_party)

add_executable(scheduler_engine
    src/main.cpp
    src/SlotUnitBuilder.cpp
    src/Solver.cpp
)

target_link_libraries(scheduler_engine PRIVATE Threads::Threads)
