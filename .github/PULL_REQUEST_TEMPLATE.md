## Summary

<!-- Briefly describe what this PR changes and why. -->

## Related Issues

<!-- Link related central issues in flake-lake-project using GitHub cross-repo keywords:
     - Fixes taranarmo/flake-lake-project#123  (auto-closes on merge to master)
     - Refs taranarmo/flake-lake-project#45    (use Refs when follow-up PRs are needed in another repo) -->

## Type of Change

- [ ] Bug fix (non-breaking change fixing an issue)
- [ ] New feature or physics / CLI / C API / Python enhancement
- [ ] Refactoring or performance improvement
- [ ] Build, Nix, Docker, or CI change
- [ ] Verification tests or example benchmark update
- [ ] Documentation update

## Affected Components

- [ ] Core Fortran physics (`src/*.f90`, `src/*.incf`)
- [ ] 1D Fortran interface (`src/src_flake_interface_1D.f90`)
- [ ] C API & shared library (`include/flake.h`, `app/flake_capi.f90`, `test/capi_smoke.c`)
- [ ] Python bindings (`python/flake_lake/`, `python/tests/`)
- [ ] CLI driver (`app/flake_cli.f90`)
- [ ] Build / packaging (`CMakeLists.txt`, `Makefile`, `flake.nix`, `Dockerfile`)
- [ ] WASM test harness (`test/build_and_test_wasm.sh`, `test/test_wasm.js`)
- [ ] Examples or docs (`examples/`, `README.md`, `UPSTREAM_CHANGES.md`, `.github/`)

## Compatibility & Verification

<!-- Check all verification steps you ran after your final edit. -->

- [ ] CMake build and CTest pass, including C API smoke test and Python binding tests (`cmake -B build && cmake --build build && ctest --test-dir build --output-on-failure`)
- [ ] Debug build with runtime checks passes (`make test-debug` / `-DFLAKE_ENABLE_CHECKS=ON`)
- [ ] `nix flake check` passes (Release + Debug builds and Python package tests)
- [ ] LFortran WASM build and Node.js verification pass (`nix build .#wasm` or `./test/build_and_test_wasm.sh`) — required when modifying `src/`
- [ ] Docker container build and test pass (`make docker && make docker-test`) — if modifying `Dockerfile`, `flake.nix`, or CLI paths
- [ ] `UPSTREAM_CHANGES.md` updated — required when modifying `src/`
- [ ] Preserves Fortran 90 compatibility and avoids breaking changes to existing `.nml` inputs and C ABI (or documents them clearly)

## Checklist

- [ ] Generated build outputs (`build/`, `build-debug/`, `result`, `result-*`, `*.rslt`) are not committed
- [ ] Comments and docstrings clearly explain non-obvious physics or ABI invariants
- [ ] Commits are clean and scoped to this change
