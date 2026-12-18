# Thin convenience wrapper around CMake (the only real build system).
#
#   make / make build     configure + build (Release) in $(BUILD_DIR)
#   make test             build and run ctest (incl. reference comparison)
#   make debug            Debug build with runtime checks in $(DEBUG_BUILD_DIR)
#   make test-debug       run ctest on the Debug build
#   make install          install into $(PREFIX) (honours DESTDIR)
#   make clean            remove build directories and example outputs
#
# Pass extra CMake options with CMAKE_ARGS="-DFLAKE_ENABLE_WARNINGS=ON".
# `make FC=gfortran` selects the Fortran compiler on the first configure.

CMAKE ?= cmake
CTEST ?= ctest
BUILD_DIR ?= build
DEBUG_BUILD_DIR ?= build-debug
BUILD_TYPE ?= Release
PREFIX ?= /usr/local
CMAKE_ARGS ?=

# GNU make predefines FC=f77, so only forward FC given on the make command line
# (CMake itself already honours an FC environment variable).
ifneq ($(filter command line override,$(origin FC)),)
  CMAKE_ARGS += -DCMAKE_Fortran_COMPILER=$(FC)
endif

.PHONY: all build test debug test-debug install clean wasm test-wasm docker docker-stream docker-test

all: build

build:
	$(CMAKE) -S . -B $(BUILD_DIR) -DCMAKE_BUILD_TYPE=$(BUILD_TYPE) $(CMAKE_ARGS)
	$(CMAKE) --build $(BUILD_DIR) --parallel

test: build
	cd $(BUILD_DIR) && $(CTEST) --output-on-failure

debug:
	$(MAKE) build BUILD_DIR=$(DEBUG_BUILD_DIR) BUILD_TYPE=Debug

test-debug:
	$(MAKE) test BUILD_DIR=$(DEBUG_BUILD_DIR) BUILD_TYPE=Debug

install: build
	DESTDIR=$(DESTDIR) $(CMAKE) --install $(BUILD_DIR) --prefix $(PREFIX)

clean:
	rm -rf $(BUILD_DIR) $(DEBUG_BUILD_DIR)
	rm -f examples/*/*.rslt

wasm:
	./test/build_and_test_wasm.sh

test-wasm: wasm

docker:
	nix build .#docker
	docker load < result && rm -f result

docker-stream:
	nix run .#dockerStream | docker load

docker-test: docker
	@echo "=== Running FLake Container Verification Test ==="
	docker run --rm flake:latest /opt/flake/examples/Heiligensee80-96/Heiligensee80-96.nml /workspace/
