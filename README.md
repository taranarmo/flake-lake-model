# FLake: Fresh-water Lake Model

[![JupyterLite](https://jupyterlite.rtfd.io/en/latest/_static/badge.svg)](https://taranarmo.github.io/flake-lake-model-wasm/jupyter/lab/index.html?path=01_FLake_Fortran_Playground.ipynb)

FLake is a 1D thermodynamic bulk lake parameterization scheme designed for numerical weather prediction, climate models, and limnological applications. It simulates the evolving vertical temperature profile and energy budget of fresh-water lakes of varying depths.

### Try in Your Browser (Zero Installation)
- **Interactive WebAssembly Simulator:** [Live Simulator](https://taranarmo.github.io/flake-lake-model-wasm/model/) via [flake-lake-model-wasm](https://github.com/taranarmo/flake-lake-model-wasm)
- **JupyterLite Notebooks (Fortran & Python):** [Launch JupyterLite Lab](https://taranarmo.github.io/flake-lake-model-wasm/jupyter/lab/index.html?path=01_FLake_Fortran_Playground.ipynb) featuring interactive Fortran 90 (`xeus-lfortran`) and Python (`xeus-python` with `numpy` & `matplotlib`) notebooks with FLake examples, forcing data generation, and visualization.

## Model Overview

FLake uses a two-layer representation of the lake water column:
- An upper mixed layer with uniform temperature.
- A stratified thermocline extending from the base of the mixed layer to the lake bottom, parameterised through the concept of self-similarity of the temperature-depth curve.
- Thermodynamic modules for ice and snow cover.
- A thermally active sediment layer module.

## Building

### Requirements
- Fortran 90 compiler (`gfortran` 9+)
- CMake 3.16+
- Python 3 (optional, standard library only) for the reference-comparison tests

### With CMake
```bash
cmake -B build
cmake --build build
ctest --test-dir build --output-on-failure
```

CMake options:
- `-DFLAKE_ENABLE_WARNINGS=ON` – compiler warnings (`-Wall -Wextra`).
- `-DFLAKE_ENABLE_CHECKS=ON` – runtime checks (`-fcheck=all`, FP traps for invalid/zero/overflow, signalling-NaN initialization). On by default for `-DCMAKE_BUILD_TYPE=Debug`.

`cmake --install build` installs the `flake` binary, `libflake_core.a` and the compiled Fortran module files (`include/flake/*.mod`).

### With GNU Make
The `Makefile` is a thin wrapper around CMake (it uses the same `build/` directory):
```bash
make            # configure + build (Release) in build/
make test       # build and run ctest
make debug      # Debug build with runtime checks in build-debug/
make test-debug # ctest on the Debug build
make install PREFIX=/usr/local
make clean
```
Use `make FC=gfortran` to pick the compiler and `CMAKE_ARGS="-D..."` for extra CMake options.

### With Nix
```bash
nix build              # builds and runs ctest
nix flake check        # Release and Debug (runtime checks) builds, both with ctest
# or run an interactive shell (FC is set to gfortran)
nix develop
```

### Tests
`ctest` runs each example (writing the output into the build directory, never into `examples/`), compares it with the reference output (`test/compare_reference.py`, enabled when Python 3 is found) and checks that malformed namelists are rejected.

The reference outputs `examples/*/*.test` come from the IGB online FLake setup. That setup is **not** identical to upstream FLake (its binaries use a modified thermocline shape function, see below), so the comparison is a regression guard with tolerances just above the currently measured differences, not a validation. It compares the mean water-column temperature `Tm` and the bottom temperature `Tb`:
- over all steps: median and 95th percentile of |difference| (e.g. Mueggelsee: median 0.0007 °C, p95 0.11 °C; Heiligensee and Stechlin: median 0.11–0.17 °C, p95 0.8–3.3 °C);
- over the steps where the reference is fully mixed (`C_T` = 0.5): median |difference| (Mueggelsee 0.0006 °C; Heiligensee 0.04 °C, Stechlin 0.08 °C because earlier stratified periods carry over through the model state).

Fluxes and `Ts` are not compared because the reference uses different output conventions (see [Output](#output)).

## Running Simulations

The CLI binary accepts a Fortran namelist (`.nml`) file and an optional output path:

```bash
flake [namelist_file.nml [output_path]]

./build/flake examples/Heiligensee80-96/Heiligensee80-96.nml          # writes examples/Heiligensee80-96/Heiligensee80-96.rslt
./build/flake examples/Heiligensee80-96/Heiligensee80-96.nml /tmp/    # writes /tmp/Heiligensee80-96.rslt
./build/flake examples/Heiligensee80-96/Heiligensee80-96.nml out.rslt # writes ./out.rslt
```

Without `output_path`, `outputfile` from `&METEO` is used; a bare file name is placed next to the namelist file. If `output_path` is an existing directory (or ends in `/`), the output goes there under the `outputfile` name; otherwise `output_path` is the output file itself (relative to the current directory). `meteofile` is looked up relative to the current directory first, then next to the namelist file.

Namelist variables are listed by `flake --help`. Besides the upstream FLake/IGB variables, `&METEO` accepts `p_a_pa`, the surface air pressure in Pa (default 101325; the IGB setup and the bundled examples use `1.0E5`). `yearlength`, `niter_per_max`, `z_Tw_m`, `c_relax_c`, `nband_optic`, `frac_optic` and `gamin`, `gamax`, `m1`, `m2`, `sigm`, `variablegamma`, `oldreplace` are left over from the IGB driver. They are still accepted so that IGB namelists load, but they have no effect, and setting one to a non-default value prints a warning.

### Error handling and exit codes
Errors, warnings and notices go to stderr; the run summary goes to stdout.

| Code | Meaning |
|---|---|
| 0 | Success (also when the meteo file has fewer records than `time_step_number`, see below) |
| 1 | Usage error or namelist file not found |
| 2 | Namelist file cannot be opened, or a namelist group cannot be parsed (e.g. a misspelled variable name). A group that is missing entirely falls back to the defaults, with a notice |
| 3 / 4 | Meteo forcing file not found / cannot be opened |
| 5 | Output file cannot be opened |
| 6 | Invalid parameter value (e.g. `depth_w_lk <= 0`, `del_time_lk <= 0`, `fetch_lk <= 0`, `h_ML_in` outside `[0, depth_w_lk]`, `time_step_number < 1`, `extincoef_optic <= 0`, initial water temperature below 0 °C). Every invalid value is reported |
| 7 | Meteo file line cannot be parsed (the line number and content are reported), or the file has no records |

If the meteo file ends before `time_step_number` steps, the simulation stops after the last record it has. The output holds the steps that were computed, a warning on stderr gives the counts, and the exit code is 0.

### Output
`.rslt` files are whitespace-separated: two header lines (title, column names), then one row per saved step. The step counter is 8 digits wide. Row `k` holds the state after `k` steps and the fluxes computed during step `k`. All heat fluxes (`Qw`, `Q_se`, `Q_la`, `I_w`, `Q_lwa`, `Q_lww`, `Qbot`) are positive downward (into the lake), so `Qw = Q_lwa + Q_lww + Q_se + Q_la` over open water. `Ts` is the surface temperature (the ice/snow surface when ice is present).

The IGB reference outputs (`*.test`) differ in a few conventions. Their `Ts` is the mixed-layer temperature (0 °C under ice). Their row `k` holds the state after `k` steps but the fluxes of step `k+1`. Their `Q_lwa` is always 0 (a bug in the IGB output). Their initial bottom temperature is 3.98 °C even though the namelist says 4 °C.

### Example cases
Three lake setups from the IGB Berlin online FLake service are included under `examples/`, with the IGB outputs as `*.test` references:
- `Heiligensee80-96` (shallow polymictic lake)
- `Mueggelsee80-96` (shallow lake with wind fetch)
- `Stechlin94-98` (deep dimictic lake)

The IGB binaries use a modified, unpublished thermocline shape function: in stratified periods `C_T` stays at or below about 0.718 (e^-2), whereas upstream FLake allows up to `C_T_max = 0.8`. This repository follows upstream FLake, so results in stratified periods differ from the references.

## Docker Container Runtime

A reproducible, minimal OCI container image is provided for running simulations without needing local Fortran or CMake toolchains.

### Quick Start with Docker

Run a local simulation by mounting your working directory into `/workspace`:

```bash
docker run --rm -v $(pwd):/workspace ghcr.io/taranarmo/flake-lake-model:latest lake.nml
```

Run one of the built-in example cases directly from the container's `/opt/flake/examples`, writing the result into the mounted working directory:

```bash
docker run --rm -v $(pwd):/workspace ghcr.io/taranarmo/flake-lake-model:latest /opt/flake/examples/Heiligensee80-96/Heiligensee80-96.nml /workspace/
```

Images are tagged `latest` (default branch), `sha-<commit>` and `<git tag>` for releases.

Display CLI usage and options:

```bash
docker run --rm ghcr.io/taranarmo/flake-lake-model:latest --help
```

### Reproducible Build with Nix

The primary container image is built hermetically using Nix (`dockerTools.buildLayeredImage` / `streamLayeredImage`), providing fine-grained reproducible layers with zero non-deterministic timestamps:

```bash
# Build tarball and load into Docker daemon
make docker
# or: nix build .#docker && docker load < result

# Or stream layers directly into Docker without intermediate disk tarball:
make docker-stream
# or: nix run .#dockerStream | docker load

# Test container execution
make docker-test
```

### Build with Standard Dockerfile

For environments without Nix, a multi-stage Alpine-based `Dockerfile` is also included. Its build stage runs `ctest`, and the final image runs as the unprivileged user `flake`. When you mount a host directory, pass `--user "$(id -u):$(id -g)"` so the container can write to it:

```bash
docker build -t flake:alpine .
docker run --rm flake:alpine /opt/flake/examples/Stechlin94-98/Stechlin94-98.nml
docker run --rm --user "$(id -u):$(id -g)" -v $(pwd):/workspace flake:alpine lake.nml
```

## Repository Structure

- `src/`: Core Fortran 90 modules and boundary flux parameterizations.
- `app/`: Standalone CLI driver executable.
- `examples/`: Example namelists, meteorological forcing files, and IGB reference outputs.
- `test/`: Reference-comparison script and WebAssembly build/smoke test.

## Modifications to Original FLake Source

`src/` is derived from the original DWD/IGB FLake Fortran 90 source code. Four files in `src/` carry targeted maintenance fixes (while the core physics routines in `src/flake_driver.incf` and `src/SfcFlx*` remain untouched). These changes have not yet been reviewed or approved by the original model authors and are documented in full in [UPSTREAM_CHANGES.md](UPSTREAM_CHANGES.md).

## License

MIT License. See [LICENSE](LICENSE) for details.
