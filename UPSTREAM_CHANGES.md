# Modifications to Original FLake Fortran Source Files

The [`src/`](src/) directory contains the original FLake Fortran 90 model source code (Version 1.00, 2005-11-17, DWD — Dmitrii Mironov, Georgiy Kirillin, and FLake contributors), imported unmodified in commit `71a3b20`.

This document records **every change made to those original `src/` files** in this repository. Repository additions that are not part of the original FLake model sources (such as the standalone CLI driver, build scripts, container definitions, and tests) are listed separately at the end.

> **Upstream Review Status:** These modifications are community maintenance fixes and have **not yet been reviewed or approved by the original FLake authors**. You can inspect the exact diff against the unmodified import at any time with:
> ```bash
> git diff 71a3b20 -- src/
> ```

---

## Summary of Modified `src/` Files

Only **4 of the 22 files** in `src/` have been modified:

| File | Lines | Commit | Summary | Impact on Original FLake Behavior |
|---|---|---|---|---|
| [`src/src_flake_interface_1D.f90`](src/src_flake_interface_1D.f90#L230-L238) | 230–238 | `8b24fe4`, `598600c` | Preserve caller optical parameters when `1 <= nband_optic <= nband_optic_max`; fall back to the reference optics otherwise | Identical when uninitialized or valid; out-of-range band counts no longer index past the optics arrays |
| [`src/flake_derivedtypes.f90`](src/flake_derivedtypes.f90#L59) | 59 | `4e496dc` | Default-initialize `opticpar_medium%nband_optic = 0` | Ensures uninitialized optics trigger fallback instead of reading garbage |
| [`src/flake_radflux.incf`](src/flake_radflux.incf#L130-L153) | 130–136, 146–153 | `8b24fe4` | Guard $k \to 0$ limit in integral-mean radiation flux loops | Bit-identical for $k \cdot h \ge 10^{-6}$ and $k \cdot D \ge 10^{-6}$; prevents `/ 0` |
| [`src/flake_configure.f90`](src/flake_configure.f90#L50) | 50 | `cd4d0d3` | Make `lflk_botsed_use` a mutable `LOGICAL` (default `.TRUE.`) | Identical by default; lets drivers disable bottom sediments at runtime |

---

## Detailed Changes

### 1. `src/src_flake_interface_1D.f90` (lines 230–238, commits `8b24fe4`; bounds check in `598600c`)

**Before (original `71a3b20`):**
```fortran
! Use default values
opticpar_water = opticpar_water_ref
opticpar_ice   = opticpar_ice_opaque   ! Opaque ice
opticpar_snow  = opticpar_snow_opaque  ! Opaque snow
```

**After (`8b24fe4`):**
```fortran
! Use default values only if not provided by caller
IF (opticpar_water%nband_optic < 1) opticpar_water = opticpar_water_ref
IF (opticpar_ice%nband_optic < 1)   opticpar_ice   = opticpar_ice_opaque   ! Opaque ice
IF (opticpar_snow%nband_optic < 1)  opticpar_snow  = opticpar_snow_opaque  ! Opaque snow
```

**After (bounds check, `598600c`):**
```fortran
! Use default values only if not provided by caller. A band count outside
! 1..nband_optic_max is treated as "not provided" so that flake_radflux never
! loops past the end of the frac_optic/extincoef_optic arrays.
IF (opticpar_water%nband_optic < 1 .OR. opticpar_water%nband_optic > nband_optic_max) &
  opticpar_water = opticpar_water_ref
IF (opticpar_ice%nband_optic < 1 .OR. opticpar_ice%nband_optic > nband_optic_max)     &
  opticpar_ice   = opticpar_ice_opaque   ! Opaque ice
IF (opticpar_snow%nband_optic < 1 .OR. opticpar_snow%nband_optic > nband_optic_max)   &
  opticpar_snow  = opticpar_snow_opaque  ! Opaque snow
```

- **Why:** `opticpar_water`, `opticpar_ice`, and `opticpar_snow` are `INTENT(INOUT)` arguments to `flake_interface`. Unconditionally overwriting them discarded any water transparency configured by the driving program (e.g., the CLI `&TRANSPARENCY` namelist or WASM callers) before passing them to `flake_radflux` and `flake_driver`. Note that the file's own header states that `flake_interface` is a communication routine meant to be adapted to the driving model rather than core physics.
- **Why (bounds check):** once caller optics are honoured, a caller-supplied `nband_optic` larger than `nband_optic_max` (10) would make the band loops in `flake_radflux` read `frac_optic(i)`/`extincoef_optic(i)` past the end of the fixed-size arrays (out-of-bounds memory read; detected by `-fcheck=bounds`). `flake_interface` has no status argument, so the safe choice is to treat such input as "not provided" and use the reference optics, as already done for `nband_optic < 1`. Direct callers of `flake_radflux` (bypassing `flake_interface`) are still not checked.
- **Behavioral impact:** Callers passing uninitialized `opticpar_medium` structures still receive the original reference defaults (`opticpar_water_ref`, `opticpar_ice_opaque`, `opticpar_snow_opaque`). Callers providing valid optical parameters (`1 <= nband_optic <= nband_optic_max`) have those parameters respected. Verified: the three example outputs are byte-identical before and after the bounds check (Release and Debug/`-fcheck=all` builds), and the LFortran WASM build and smoke test still pass.

**Reviewed and intentionally not changed: albedo arguments.** `albedo_water`, `albedo_ice` and `albedo_snow` are `INTENT(INOUT)`, but `flake_interface` always overwrites them: water gets `albedo_water_ref`, and ice and snow get the Mironov–Ritter (2004) temperature-dependent ice albedo. The caller's values are ignored. This is the original upstream code (`71a3b20`), and in effect the arguments return the albedos that were used. It is left unchanged on purpose. Honouring caller albedos would change results for existing callers: the WASM engine passes 0.07/0.60/0.75 in place of the computed ice albedo. A caller who wants custom albedos should adapt `flake_interface`, as its header suggests.

---

### 2. `src/flake_derivedtypes.f90` (line 59, commit `4e496dc`)

**Before (original `71a3b20`):**
```fortran
TYPE opticpar_medium
  INTEGER (KIND = iintegers)                        ::   & 
    nband_optic                                            ! Number of wave-length bands
```

**After:**
```fortran
TYPE opticpar_medium
  INTEGER (KIND = iintegers)                        ::   & 
    nband_optic = 0_iintegers                              ! Number of wave-length bands
```

- **Why:** Once `flake_interface` checked `opticpar_*%nband_optic < 1` instead of overwriting unconditionally, an uninitialized `TYPE(opticpar_medium)` variable passed by an external caller could contain indeterminate memory in `nband_optic`. Default-initializing `nband_optic = 0_iintegers` makes the fallback in `flake_interface` deterministic.
- **Behavioral impact:** None when `nband_optic` is explicitly assigned; prevents undefined behavior for uninitialized instances.

---

### 3. `src/flake_radflux.incf` (lines 130–136 and 146–153, commit `8b24fe4`)

**Before (original `71a3b20`):**
```fortran
  IF(h_ML_p_flk.GE.h_ML_min_flk) THEN           ! Integral-mean radiation flux over the mixed layer
    I_intm_0_h_flk = 0._ireals
    DO i=1, opticpar_water%nband_optic
      I_intm_0_h_flk = I_intm_0_h_flk +                                &
      opticpar_water%frac_optic(i)/opticpar_water%extincoef_optic(i)*  &
      (1._ireals - EXP(-opticpar_water%extincoef_optic(i)*h_ML_p_flk))
    END DO 
    I_intm_0_h_flk = I_w_flk*I_intm_0_h_flk/h_ML_p_flk
  ELSE
    I_intm_0_h_flk = I_h_flk
  END IF

  IF(h_ML_p_flk.LE.depth_w-h_ML_min_flk) THEN   ! Integral-mean radiation flux over the thermocline
    I_intm_h_D_flk = 0._ireals 
    DO i=1, opticpar_water%nband_optic
      I_intm_h_D_flk = I_intm_h_D_flk +                                &
      opticpar_water%frac_optic(i)/opticpar_water%extincoef_optic(i)*  &
      ( EXP(-opticpar_water%extincoef_optic(i)*h_ML_p_flk)             &
      - EXP(-opticpar_water%extincoef_optic(i)*depth_w) )
    END DO 
    I_intm_h_D_flk = I_w_flk*I_intm_h_D_flk/(depth_w-h_ML_p_flk)
  ELSE
    I_intm_h_D_flk = I_h_flk
  END IF
```

**After:**
```fortran
  IF(h_ML_p_flk.GE.h_ML_min_flk) THEN           ! Integral-mean radiation flux over the mixed layer
    I_intm_0_h_flk = 0._ireals
    DO i=1, opticpar_water%nband_optic
      IF (opticpar_water%extincoef_optic(i)*h_ML_p_flk < 1.0E-6_ireals) THEN
        I_intm_0_h_flk = I_intm_0_h_flk + opticpar_water%frac_optic(i)*h_ML_p_flk
      ELSE
        I_intm_0_h_flk = I_intm_0_h_flk +                                &
          opticpar_water%frac_optic(i)/opticpar_water%extincoef_optic(i)* &
          (1._ireals - EXP(-opticpar_water%extincoef_optic(i)*h_ML_p_flk))
      END IF
    END DO 
    I_intm_0_h_flk = I_w_flk*I_intm_0_h_flk/h_ML_p_flk
  ELSE
    I_intm_0_h_flk = I_h_flk
  END IF

  IF(h_ML_p_flk.LE.depth_w-h_ML_min_flk) THEN   ! Integral-mean radiation flux over the thermocline
    I_intm_h_D_flk = 0._ireals 
    DO i=1, opticpar_water%nband_optic
      IF (opticpar_water%extincoef_optic(i)*depth_w < 1.0E-6_ireals) THEN
        I_intm_h_D_flk = I_intm_h_D_flk + opticpar_water%frac_optic(i)*(depth_w - h_ML_p_flk)
      ELSE
        I_intm_h_D_flk = I_intm_h_D_flk +                                &
          opticpar_water%frac_optic(i)/opticpar_water%extincoef_optic(i)* &
          ( EXP(-opticpar_water%extincoef_optic(i)*h_ML_p_flk)           &
          - EXP(-opticpar_water%extincoef_optic(i)*depth_w) )
      END IF
    END DO 
    I_intm_h_D_flk = I_w_flk*I_intm_h_D_flk/(depth_w-h_ML_p_flk)
  ELSE
    I_intm_h_D_flk = I_h_flk
  END IF
```

- **Why:** If a caller supplies $k = 0$ (clear-water limit) or a very small extinction coefficient, dividing by `extincoef_optic(i)` produces `Inf`/`NaN` or catastrophic cancellation. Replacing those cases with the exact analytical $k \to 0$ limits ($\lim_{k\to 0} \frac{1 - e^{-kh}}{k} = h$ and $\lim_{k\to 0} \frac{e^{-kh} - e^{-kD}}{k} = D - h$) keeps the integral-mean radiation flux smooth and finite.
- **Behavioral impact:** Bit-identical to original FLake whenever $k \cdot h_{\mathrm{ML}} \ge 10^{-6}$ and $k \cdot D \ge 10^{-6}$ (all standard IGB validation cases use $k \ge 0.3\text{ m}^{-1}$).

---

### 4. `src/flake_configure.f90` (line 50, commit `cd4d0d3`)

**Before (original `71a3b20`):**
```fortran
LOGICAL, PARAMETER :: &
  lflk_botsed_use   = .TRUE.         ! .TRUE. indicates that the bottom-sediment scheme is used
```

**After:**
```fortran
LOGICAL :: &
  lflk_botsed_use   = .TRUE.         ! .TRUE. indicates that the bottom-sediment scheme is used
```

- **Why:** In the original file, `lflk_botsed_use` was a compile-time `PARAMETER`, making it impossible for a runtime driver (such as the CLI's `sediments_on = .FALSE.` namelist option) to disable the bottom-sediment scheme without editing `src/` and recompiling.
- **Behavioral impact:** Default behavior is unchanged (`.TRUE.`). Drivers that explicitly set `lflk_botsed_use = .FALSE.` now engage the sediment-off branch already built into `flake_driver.incf`.

---

## Known Issues in the Core Model (not fixed)

These were found during the 2026-12 review. They are left unchanged in `src/` because fixing them
would change upstream physics or the binary interface; drivers work around them instead.
The C API (`app/flake_capi.f90`, see the repository additions below) is such a driver.

| Issue | Where | Workaround |
|---|---|---|
| A water extinction coefficient of 0 divides by zero (`conv_equil_h_scale/extincoef_water_typ`): Inf, or an FP trap with `-ffpe-trap` | `src/flake_driver.incf:465` | The CLI rejects `extincoef_optic <= 0`; the C API returns `FLAKE_ERR_OPTICS` for any used band with an extinction coefficient <= 0; the WASM engine clamps it to >= 0.001 m⁻¹ |
| Drivers that call `flake_radflux` directly bypass the `nband_optic` bounds check added to `flake_interface` | `src/flake_radflux.incf` | Call through `flake_interface`, or validate `nband_optic` yourself (the C API returns `FLAKE_ERR_NBAND`) |
| `flake_interface` is not `BIND(C)`: the symbol is compiler-mangled (`flake_interface_` with gfortran) and the `opticpar_medium` layout is compiler-dependent | `src/src_flake_interface_1D.f90` | **Addressed by a wrapper** (`app/flake_capi.f90`, `include/flake.h`, library `libflake`): `BIND(C)` functions that take the optics as plain `nband`/`frac`/`extincoef` arrays and build `opticpar_medium` on the Fortran side. `flake_interface` itself is unchanged and still not `BIND(C)`, because the WASM engine calls it positionally and relies on LFortran's layout (`flake-engine.js` `allocOptic`) |
| `c_relax_C` is a compile-time `PARAMETER`, so a namelist cannot change it | `src/flake_parameters.f90:60` | The CLI warns when the namelist sets it |
| With daily steps and no snow, the ice-surface temperature can reach −40 to −58 °C under −11 °C air (seen identically in the IGB binaries, e.g. Müggelsee rows 740 and 1844). Unclear whether it is a bug or an explicit-step instability | ice/snow heat balance in `src/flake_driver.incf` | Do not benchmark `T_ice`/`Ts` under ice; prefer sub-daily steps |
| Albedo arguments are `INTENT(INOUT)` but always overwritten | `src/src_flake_interface_1D.f90:218–224` | Original upstream design; see section 1 above |

---

## Unmodified Original Files

The remaining **18 of 22 files in `src/`** — including the core model physics and surface-flux parameterizations — are completely unchanged from the original import (`71a3b20`):

- `src/flake.f90`, `src/flake_driver.incf`, `src/flake_buoypar.incf`, `src/flake_snowdensity.incf`, `src/flake_snowheatconduct.incf`
- `src/flake_parameters.f90`, `src/flake_paramoptic_ref.f90`, `src/flake_albedo_ref.f90`, `src/data_parameters.f90`
- `src/SfcFlx.f90` and all `src/SfcFlx_*.incf` files (`lwradatm`, `lwradwsfc`, `momsenlat`, `rhoair`, `roughness`, `satwvpres`, `spechum`, `wvpreswetbulb`)

All meteorological forcing files and `.test` reference outputs under `examples/` are unmodified from `71a3b20`. Each example namelist (`examples/*/*.nml`) has one added line, `p_a_pa = 1.0E5`, in `&METEO`. This reproduces the 1000 hPa surface air pressure of the IGB online setup that produced the `.test` references (the CLI default is 101325 Pa).

---

## Repository Additions Not Part of Original FLake

The following files were added for packaging, execution, building, and testing and are not modifications to the original FLake model sources:

- `app/flake_cli.f90` — standalone namelist-driven CLI wrapper. Where it knowingly differs from the IGB driver that produced the `.test` references:
  - `Q_se` and `Q_la` are written positive downward (into the lake), as in the IGB output (`Qw = Q_lwa + Q_lww + Q_se + Q_la`). Earlier versions of this CLI wrote SfcFlx's upward-positive values.
  - `Ts` is the surface temperature (the ice surface under ice). IGB writes the mixed-layer temperature (0 °C under ice).
  - Row `k` holds the state after `k` steps together with the fluxes of step `k`. IGB row `k` holds the fluxes of step `k+1`, and its `Q_lwa` column is always 0.
  - The initial `T_bot` is taken from the namelist. IGB starts from 3.98 °C (the temperature of maximum density) when the namelist says 4 °C.
  - The thermocline shape function is upstream FLake's (`C_T_max = 0.8`). The IGB binaries use a modified, unpublished one (`C_T` ≤ e^-2 ≈ 0.718 in stratified periods). This is a deviation on the IGB side, so `src/` is deliberately not changed to match it.
  - Surface air pressure is the namelist variable `p_a_pa` (default 101325 Pa; IGB used 1.0E5).
- `app/flake_capi.f90` and `include/flake.h` — C API (shared library `libflake`): `BIND(C)` wrappers around `flake_interface` that use only interoperable types and return a status code for invalid input. `flake_step` makes the same `flake_interface` call as the CLI and returns the CLI's diagnostics. `flake_init_state`, `flake_forcing` and `flake_coriolis` reproduce the CLI's initial state and derived forcing. The file is in `app/`, not `src/`: like the CLI it is a driver with no physics, and `src/` holds only the original FLake sources tracked by this document. Adding it changed nothing in `src/`; `flake_interface` keeps its signature and symbol.
- `python/` — Python bindings (`flake_lake`, ctypes over the C API) with unit tests and a test that the bindings reproduce the CLI output of every example
- `CMakeLists.txt`, `Makefile`, `flake.nix`, `flake.lock` — build and Nix definitions (CMake option `FLAKE_BUILD_SHARED` builds `libflake`; the flake has a `python` package and check)
- `Dockerfile`, `.github/workflows/` — container and CI definitions
- `test/` — WebAssembly build and smoke-test harness, `compare_reference.py` (ctest regression comparison against the `.test` references), and `capi_smoke.c` (C API smoke test)
