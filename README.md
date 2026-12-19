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
- Python 3 (optional, standard library only) for the reference-comparison and Python binding tests
- A C compiler (optional) for the C API smoke test

### With CMake
```bash
cmake -B build
cmake --build build
ctest --test-dir build --output-on-failure
```

CMake options:
- `-DFLAKE_ENABLE_WARNINGS=ON` – compiler warnings (`-Wall -Wextra`).
- `-DFLAKE_ENABLE_CHECKS=ON` – runtime checks (`-fcheck=all`, FP traps for invalid/zero/overflow, signalling-NaN initialization). On by default for `-DCMAKE_BUILD_TYPE=Debug`.
- `-DFLAKE_BUILD_SHARED=OFF` – do not build the shared library `libflake` with the [C API](#c-api-and-python-bindings) (on by default).

`cmake --install build` installs the `flake` binary, `libflake_core.a`, the compiled Fortran module files (`include/flake/*.mod`), and with `FLAKE_BUILD_SHARED` the shared library `libflake` and its header `include/flake.h`.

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
nix build .#python     # the Python bindings (flake_lake), with libflake linked in
nix flake check        # Release and Debug (runtime checks) builds with ctest, Python package tests
# or run an interactive shell (FC is set to gfortran)
nix develop
```

### Tests
`ctest` runs each example (writing the output into the build directory, never into `examples/`), compares it with the reference output (`test/compare_reference.py`, enabled when Python 3 is found) and checks that malformed namelists are rejected. With `FLAKE_BUILD_SHARED` it also runs the C API smoke test (`test/capi_smoke.c`, when a C compiler is found) and the Python binding tests (`python/tests`, when Python 3 is found), which require the bindings to reproduce the CLI output of every example.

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

## C API and Python bindings

### C API
`libflake` (built by default, see `FLAKE_BUILD_SHARED`) exports a C interface declared in [`include/flake.h`](include/flake.h), which documents every argument, its units and the status codes. It is implemented in `app/flake_capi.f90` as `BIND(C)` wrappers around `flake_interface`; only `int`, `double` and fixed-size arrays of them cross the boundary.

```c
#include <flake.h>

int flake_step(const double forcing[FLAKE_NFORCING], const double lake[FLAKE_NLAKE],
               int sediments, const int nband[FLAKE_NMEDIA],
               const double frac[FLAKE_NMEDIA][FLAKE_NBAND_MAX],
               const double extincoef[FLAKE_NMEDIA][FLAKE_NBAND_MAX],
               const double state_in[FLAKE_NSTATE],
               double state_out[FLAKE_NSTATE], double diag[FLAKE_NDIAG]);
int flake_init_state(double depth_w, double T_wML, double T_bot, double h_ML,
                     int sediments, double depth_bs, double T_bs, double state[FLAKE_NSTATE]);
int flake_forcing(double T_a, double e_a, double p_a, double cloud,
                  double *q_a, double *Q_lw_atm);
double flake_coriolis(double latitude_deg);
int flake_api_version(void);
```

- `flake_step` advances one time step. The arrays are indexed with the `FLAKE_F_*` (forcing), `FLAKE_L_*` (lake), `FLAKE_S_*` (state) and `FLAKE_D_*` (diagnostics) constants. Units are FLake's: SI, temperatures in K, heat fluxes in W m⁻² positive downward. The diagnostics hold the CLI output columns (`ufr_a` … `Qbot`) and a few more fluxes and the albedos. Optics are given per medium (water, ice, snow); water needs 1–10 bands, and ice and snow are opaque (the FLake default) when their band count is 0.
- `flake_init_state`, `flake_forcing` (specific humidity, and incoming long-wave radiation with the total cloud cover also used as the low cloud cover) and `flake_coriolis` compute what the CLI computes, so a C caller can reproduce the CLI exactly.
- Every function that takes model input returns a status: `FLAKE_OK` (0), or a `FLAKE_ERR_*` code for invalid input, such as depth, time step, fetch, heights or pressure ≤ 0, a band count out of range, an extinction coefficient ≤ 0, or non-finite values. Invalid input is not passed to FLake.
- The library is not thread-safe, because FLake works on Fortran module variables. The whole lake state goes in and out on every call, so one thread can advance several lakes alternately.

### Python
`python/flake_lake` is a ctypes binding of the C API: standard library only, numpy optional. It looks for the library in the `FLAKE_LIB` environment variable, then next to the package, then on the system library path.

```bash
cmake -B build && cmake --build build
export FLAKE_LIB=$PWD/build/libflake.so PYTHONPATH=$PWD/python   # libflake.dylib on macOS
# or: pip install ./python (and set FLAKE_LIB), or: nix build .#python
```

```python
from flake_lake import Lake, Forcing, columns

lake = Lake(depth=5.9, fetch=2000.0, extinction=1.2, latitude=51.0, p_a=1.0e5)
r = lake.step(Forcing(I_atm=17.0139, T_a=-0.14286, e_a=5.6974, U_a=3.8429, cloud=0.66071))
print(r.T_mnw - 273.15, r.h_ML, r.Q_w)   # mean water temperature [K -> C], m, W m-2

results = lake.run(forcing_series)      # iterable of Forcing (or tuples)
cols = columns(results)                 # dict of columns, temperatures in C
                                        # (as_arrays=True for numpy arrays)

# Run a CLI namelist (same defaults, validation and results as `flake`):
from flake_lake.cli_compat import run_namelist
run = run_namelist("examples/Heiligensee80-96/Heiligensee80-96.nml", output="out.rslt")
```

Inputs use the CLI's units: `Lake` takes the namelist's parameters (C for temperatures; `extinction` can also be a list of `(fraction, coefficient)` bands), and `Forcing` takes the meteo file's units (W m⁻², C, hPa, m s⁻¹, cloud fraction). Results use FLake's units: `StepResult` holds the state after the step (K, m) and that step's fluxes. `Lake.state` can be read and assigned to save and restore a lake. Invalid input raises `FlakeError`, a `ValueError` that carries the C status code.

The tests (`python/tests`) run every example through the CLI and through the bindings. Every value the CLI prints must equal the full-precision Python value printed in the same format, allowing for a perturbation of at most 1e-9. When no value needs that tolerance, the two `.rslt` files must also be byte-identical, which is what happens: the same Fortran code computes both, so the results are bit-identical.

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
- `app/`: Drivers: the standalone CLI (`flake_cli.f90`) and the C API (`flake_capi.f90`).
- `include/`: C header of the C API (`flake.h`).
- `python/`: Python bindings (`flake_lake`) and their tests.
- `examples/`: Example namelists, meteorological forcing files, and IGB reference outputs.
- `test/`: Reference-comparison script, C API smoke test, and WebAssembly build/smoke test.

## Modifications to Original FLake Source

`src/` is derived from the original DWD/IGB FLake Fortran 90 source code. Four files in `src/` carry targeted maintenance fixes (while the core physics routines in `src/flake_driver.incf` and `src/SfcFlx*` remain untouched). These changes have not yet been reviewed or approved by the original model authors and are documented in full in [UPSTREAM_CHANGES.md](UPSTREAM_CHANGES.md).

## Related Repositories & Issues

- **Meta-Workspace & Central Issue Tracker:** [`taranarmo/flake-lake-project`](https://github.com/taranarmo/flake-lake-project) — Coordinates this repository with the WebAssembly simulator, hosts deep-dive technical documentation, observational validation, and native-vs-WASM parity tests, and serves as the [central GitHub issue tracker](https://github.com/taranarmo/flake-lake-project/issues/new/choose) for all FLake repositories.
- **WebAssembly Simulator & Portal:** [`taranarmo/flake-lake-model-wasm`](https://github.com/taranarmo/flake-lake-model-wasm) — Browser-based WASM runtime, JupyterLite notebooks, and GitHub Pages site.

## License

MIT License. See [LICENSE](LICENSE) for details.
