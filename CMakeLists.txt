cmake_minimum_required(VERSION 3.16)
project(FLake
  VERSION 1.0.0
  DESCRIPTION "Fresh-water Lake model (FLake) Fortran core library and CLI"
  HOMEPAGE_URL "https://github.com/taranarmo/flake-lake-model"
  LANGUAGES Fortran
)

if(NOT CMAKE_BUILD_TYPE)
  set(CMAKE_BUILD_TYPE Release CACHE STRING "Choose the type of build." FORCE)
endif()

# Build options. Runtime checks default to ON for Debug builds.
if(CMAKE_BUILD_TYPE STREQUAL "Debug")
  set(_flake_checks_default ON)
else()
  set(_flake_checks_default OFF)
endif()
option(FLAKE_ENABLE_WARNINGS "Enable compiler warnings (-Wall -Wextra)" OFF)
option(FLAKE_ENABLE_CHECKS
  "Enable runtime checks (bounds, FP traps, signalling-NaN initialization)"
  ${_flake_checks_default})

# Compiler flags
if(CMAKE_Fortran_COMPILER_ID MATCHES "GNU")
  add_compile_options(-fPIC -ffree-line-length-none)
  if(FLAKE_ENABLE_WARNINGS)
    add_compile_options(-Wall -Wextra)
  endif()
  if(FLAKE_ENABLE_CHECKS)
    add_compile_options(-g -fbacktrace -fcheck=all
                        -ffpe-trap=invalid,zero,overflow -finit-real=snan)
  endif()
elseif(FLAKE_ENABLE_WARNINGS OR FLAKE_ENABLE_CHECKS)
  message(WARNING "FLAKE_ENABLE_WARNINGS/FLAKE_ENABLE_CHECKS are only implemented "
                  "for gfortran; ignored for ${CMAKE_Fortran_COMPILER_ID}")
endif()

include(GNUInstallDirs)

# Core library sources (in compilation order)
set(FLAKE_SOURCES
  src/data_parameters.f90
  src/flake_derivedtypes.f90
  src/flake_parameters.f90
  src/flake_configure.f90
  src/flake_albedo_ref.f90
  src/flake_paramoptic_ref.f90
  src/flake.f90
  src/SfcFlx.f90
  src/src_flake_interface_1D.f90
)

# Core FLake library; its .mod files go to a dedicated directory so they can
# be installed for downstream Fortran consumers.
set(FLAKE_MODULE_DIR ${CMAKE_CURRENT_BINARY_DIR}/modules)
add_library(flake_core STATIC ${FLAKE_SOURCES})
set_target_properties(flake_core PROPERTIES Fortran_MODULE_DIRECTORY ${FLAKE_MODULE_DIR})
target_include_directories(flake_core
  PRIVATE
    ${CMAKE_CURRENT_SOURCE_DIR}/src   # *.incf files
  PUBLIC
    $<BUILD_INTERFACE:${FLAKE_MODULE_DIR}>
    $<INSTALL_INTERFACE:${CMAKE_INSTALL_INCLUDEDIR}/flake>
)

# FLake CLI driver executable
add_executable(flake app/flake_cli.f90)
target_link_libraries(flake PRIVATE flake_core)

# Testing. All outputs are written into the build directory.
enable_testing()

set(FLAKE_EXAMPLES Heiligensee80-96 Mueggelsee80-96 Stechlin94-98)
find_package(Python3 COMPONENTS Interpreter)
if(NOT Python3_Interpreter_FOUND)
  message(STATUS "Python3 not found: reference comparison tests are disabled")
endif()

foreach(example IN LISTS FLAKE_EXAMPLES)
  string(REGEX REPLACE "[0-9-]+$" "" _name "${example}")
  string(TOLOWER "${_name}" _name)
  set(_dir ${CMAKE_CURRENT_SOURCE_DIR}/examples/${example})
  set(_out ${CMAKE_CURRENT_BINARY_DIR}/${example}.rslt)

  add_test(
    NAME test_${_name}
    COMMAND flake ${_dir}/${example}.nml ${_out}
    WORKING_DIRECTORY ${CMAKE_CURRENT_BINARY_DIR}
  )
  set_tests_properties(test_${_name} PROPERTIES FIXTURES_SETUP run_${_name})

  if(Python3_Interpreter_FOUND)
    add_test(
      NAME compare_${_name}
      COMMAND ${Python3_EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR}/test/compare_reference.py
              --example ${example} ${_out} ${_dir}/${example}.test
    )
    set_tests_properties(compare_${_name} PROPERTIES FIXTURES_REQUIRED run_${_name})
  endif()
endforeach()

# CLI error handling: an unknown namelist variable and an invalid value must
# be rejected with a clear message.
file(WRITE ${CMAKE_CURRENT_BINARY_DIR}/cli_bad_variable.nml
  "&LAKE_PARAMS\n depth_w_lk_typo = 5.0\n/\n")
file(WRITE ${CMAKE_CURRENT_BINARY_DIR}/cli_bad_value.nml
  "&LAKE_PARAMS\n depth_w_lk = -1.0\n/\n")
add_test(NAME cli_rejects_unknown_variable
  COMMAND flake ${CMAKE_CURRENT_BINARY_DIR}/cli_bad_variable.nml)
add_test(NAME cli_rejects_invalid_value
  COMMAND flake ${CMAKE_CURRENT_BINARY_DIR}/cli_bad_value.nml)
# The regexes also match gfortran's "STOP <code>" line to check the exit code
# (in either order: the runtime may emit it before flushing stderr).
set_tests_properties(cli_rejects_unknown_variable PROPERTIES PASS_REGULAR_EXPRESSION
  "cannot read &LAKE_PARAMS.*STOP 2;STOP 2.*cannot read &LAKE_PARAMS")
set_tests_properties(cli_rejects_invalid_value PROPERTIES PASS_REGULAR_EXPRESSION
  "invalid depth_w_lk.*STOP 6;STOP 6.*invalid depth_w_lk")

# Installation rules
install(TARGETS flake flake_core
  RUNTIME DESTINATION ${CMAKE_INSTALL_BINDIR}
  LIBRARY DESTINATION ${CMAKE_INSTALL_LIBDIR}
  ARCHIVE DESTINATION ${CMAKE_INSTALL_LIBDIR}
)
install(DIRECTORY ${FLAKE_MODULE_DIR}/
  DESTINATION ${CMAKE_INSTALL_INCLUDEDIR}/flake
  FILES_MATCHING PATTERN "*.mod"
)
