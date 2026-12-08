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
| [`src/src_flake_interface_1D.f90`](src/src_flake_interface_1D.f90#L230-L233) | 230–233 | `8b24fe4` | Preserve caller optical parameters when `nband_optic >= 1` | Identical when uninitialized; allows caller/namelist optics to take effect |
| [`src/flake_derivedtypes.f90`](src/flake_derivedtypes.f90#L59) | 59 | `4e496dc` | Default-initialize `opticpar_medium%nband_optic = 0` | Ensures uninitialized optics trigger fallback instead of reading garbage |
| [`src/flake_radflux.incf`](src/flake_radflux.incf#L130-L153) | 130–136, 146–153 | `8b24fe4` | Guard $k \to 0$ limit in integral-mean radiation flux loops | Bit-identical for $k \cdot h \ge 10^{-6}$ and $k \cdot D \ge 10^{-6}$; prevents `/ 0` |
| [`src/flake_configure.f90`](src/flake_configure.f90#L50) | 50 | `cd4d0d3` | Make `lflk_botsed_use` a mutable `LOGICAL` (default `.TRUE.`) | Identical by default; lets drivers disable bottom sediments at runtime |

---

## Detailed Changes

### 1. `src/src_flake_interface_1D.f90` (lines 230–233, commit `8b24fe4`)

**Before (original `71a3b20`):**
```fortran
! Use default values
opticpar_water = opticpar_water_ref
opticpar_ice   = opticpar_ice_opaque   ! Opaque ice
opticpar_snow  = opticpar_snow_opaque  ! Opaque snow
```

**After:**
```fortran
! Use default values only if not provided by caller
IF (opticpar_water%nband_optic < 1) opticpar_water = opticpar_water_ref
IF (opticpar_ice%nband_optic < 1)   opticpar_ice   = opticpar_ice_opaque   ! Opaque ice
IF (opticpar_snow%nband_optic < 1)  opticpar_snow  = opticpar_snow_opaque  ! Opaque snow
```

- **Why:** `opticpar_water`, `opticpar_ice`, and `opticpar_snow` are `INTENT(INOUT)` arguments to `flake_interface`. Unconditionally overwriting them discarded any water transparency configured by the driving program (e.g., the CLI `&TRANSPARENCY` namelist or WASM callers) before passing them to `flake_radflux` and `flake_driver`. Note that the file's own header states that `flake_interface` is a communication routine meant to be adapted to the driving model rather than core physics.
- **Behavioral impact:** Callers passing uninitialized `opticpar_medium` structures still receive the original reference defaults (`opticpar_water_ref`, `opticpar_ice_opaque`, `opticpar_snow_opaque`). Callers providing valid optical parameters (`nband_optic >= 1`) now have those parameters respected.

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

## Unmodified Original Files

The remaining **18 of 22 files in `src/`** — including the core model physics and surface-flux parameterizations — are completely unchanged from the original import (`71a3b20`):

- `src/flake.f90`, `src/flake_driver.incf`, `src/flake_buoypar.incf`, `src/flake_snowdensity.incf`, `src/flake_snowheatconduct.incf`
- `src/flake_parameters.f90`, `src/flake_paramoptic_ref.f90`, `src/flake_albedo_ref.f90`, `src/data_parameters.f90`
- `src/SfcFlx.f90` and all `src/SfcFlx_*.incf` files (`lwradatm`, `lwradwsfc`, `momsenlat`, `rhoair`, `roughness`, `satwvpres`, `spechum`, `wvpreswetbulb`)

All reference namelists, meteorological forcing files, and `.test` reference outputs under `examples/` are also unmodified from `71a3b20`.

---

## Repository Additions Not Part of Original FLake

The following files were added for packaging, execution, building, and testing and are not modifications to the original FLake model sources:

- `app/flake_cli.f90` — standalone namelist-driven CLI wrapper
- `CMakeLists.txt`, `Makefile`, `flake.nix`, `flake.lock` — build and Nix definitions
- `Dockerfile`, `.github/workflows/` — container and CI definitions
- `test/` — WebAssembly build and smoke-test harness
