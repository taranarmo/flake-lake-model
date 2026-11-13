## Summary

<!-- Briefly describe what this PR changes and why. -->

## Related Issues

<!-- Link related issues using GitHub keywords, e.g. Fixes #123, Refs #45 -->

## Type of Change

- [ ] Bug fix (non-breaking change fixing an issue)
- [ ] New feature or physics/CLI enhancement
- [ ] Refactoring or performance improvement
- [ ] Build, Nix, Docker, or CI change
- [ ] Verification tests or example benchmark update
- [ ] Documentation update

## Affected Components

- [ ] Core Fortran physics (`src/*.f90`, `src/*.incf`)
- [ ] 1D interface / C ABI (`src/src_flake_interface_1D.f90`)
- [ ] CLI driver (`app/flake_cli.f90`)
- [ ] Build / packaging (`CMakeLists.txt`, `Makefile`, `flake.nix`, `Dockerfile`)
- [ ] WASM test harness (`test/build_and_test_wasm.sh`, `test/test_wasm.js`)
- [ ] Examples or docs (`examples/`, `README.md`, `.github/`)

## Compatibility & Verification

<!-- Check all verification steps you ran after your final edit. -->

- [ ] CMake build and CTest pass (`cmake -B build && cmake --build build && ctest --test-dir build --output-on-failure`)
- [ ] GNU Make build and test pass (`make && make test`)
- [ ] LFortran WASM build and Node.js verification pass (`nix build .#wasm` or `./test/build_and_test_wasm.sh`) — required when modifying `src/`
- [ ] Docker container build and test pass (`make docker && make docker-test`) — if modifying `Dockerfile`, `flake.nix`, or CLI paths
- [ ] Preserves Fortran 90 compatibility and avoids breaking changes to existing `.nml` inputs (or documents them clearly)

## Checklist

- [ ] Generated build outputs (`build/`, `result/`, `*.rslt`) are not committed
- [ ] Comments and docstrings clearly explain non-obvious physics or ABI invariants
- [ ] Commits are clean and scoped to this change
