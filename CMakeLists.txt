cmake_minimum_required(VERSION 3.16)

project(
  rk3566_gba
  VERSION 0.1.0
  DESCRIPTION "RK3566 handheld validation project"
  LANGUAGES CXX
)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

add_executable(rk3566-gba
  src/gba_validation.cpp
  src/main.cpp
  src/platform_probe.cpp
)

target_compile_features(rk3566-gba PRIVATE cxx_std_17)

if(MSVC)
  target_compile_options(rk3566-gba PRIVATE /W4)
else()
  target_compile_options(rk3566-gba PRIVATE -Wall -Wextra -Wpedantic)
endif()

install(TARGETS rk3566-gba RUNTIME DESTINATION bin)

include(CTest)
if(BUILD_TESTING)
  add_test(NAME rk3566-gba-help COMMAND rk3566-gba --help)
  add_test(NAME rk3566-gba-check COMMAND rk3566-gba gba-check)
  add_test(NAME rk3566-gba-probe COMMAND rk3566-gba probe)
  if(CMAKE_SYSTEM_NAME STREQUAL "Linux")
    find_package(Python3 3.10 QUIET COMPONENTS Interpreter)
    if(Python3_Interpreter_FOUND)
      add_test(NAME rk3566-gba-launcher
        COMMAND "${Python3_EXECUTABLE}" -B "${CMAKE_CURRENT_SOURCE_DIR}/tests/test_launcher.py")
      set_tests_properties(rk3566-gba-launcher PROPERTIES TIMEOUT 20)
      execute_process(COMMAND "${Python3_EXECUTABLE}" -c "import PyQt5.QtWidgets"
        RESULT_VARIABLE PYQT5_STATUS ERROR_QUIET)
      if(PYQT5_STATUS EQUAL 0)
        add_test(NAME rk3566-gba-menu
          COMMAND "${Python3_EXECUTABLE}" -B "${CMAKE_CURRENT_SOURCE_DIR}/tests/test_menu.py")
        set_tests_properties(rk3566-gba-menu PROPERTIES TIMEOUT 20)
      endif()
    endif()
  endif()
endif()
 
