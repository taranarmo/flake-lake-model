#!/usr/bin/env python3
"""Compare FLake CLI output (.rslt) against an example reference (.test).

This is a regression guard, not a validation against observations. The
references were produced by the IGB online FLake setup, whose binaries use a
modified (unpublished) thermocline shape function: in stratified periods its
C_T never exceeds ~0.718 (e-2) whereas upstream FLake allows C_T_max = 0.8.
Upstream FLake is treated as correct, so Tm/Tb differ in stratified periods and
the effect carries over into later periods through the model state.

Two checks per compared column, matched by step number ("No"):
  * overall: median and 95th percentile of |difference| over all steps, with
    per-example tolerances just above the measured values, so gross regressions
    (broken optics, wrong depth, sign errors) fail;
  * mixed: steps where the reference C_T is exactly 0.5 (fully mixed column,
    the shape function plays no role). The median there is small and is held
    to a tight per-example tolerance.

Compared columns: Tm (mean water-column temperature) and Tb (bottom
temperature). Not compared:
  * fluxes (ufr_a, Q_se, Q_la, Q_lwa, ...): IGB row k holds the state after k
    steps but the fluxes of step k+1, and its Q_lwa column is always 0;
  * Ts: the IGB "Ts" column is the mixed-layer temperature (0 C under ice),
    the CLI writes the surface temperature (ice surface under ice).
Step 0 is skipped: the IGB driver starts with T_bot = 3.98 C (the
temperature of maximum density) where the namelist says 4 C.

Usage: compare_reference.py [--example NAME] OUTPUT.rslt REFERENCE.test
Exit status 0 when all statistics are within tolerance, 1 otherwise.
"""

import argparse
import math
import os
import statistics
import sys

COLUMNS = ("Tm", "Tb")

# Tolerances in degC on the absolute difference.
# Overall: (median, 95th percentile). Mixed: median over reference C_T == 0.5.
# Measured with gfortran 16 (Release and Debug identical), examples run with
# p_a_pa = 1.0E5 as in the IGB setup:
#                     overall median / p95             mixed median
#   Heiligensee80-96  Tm 0.168 / 1.170  Tb 0.161 / 1.512   Tm 0.042  Tb 0.065
#   Mueggelsee80-96   Tm 0.0007 / 0.115 Tb 0.0009 / 0.316  Tm 0.0006 Tb 0.0008
#   Stechlin94-98     Tm 0.113 / 0.819  Tb 0.132 / 3.276   Tm 0.084  Tb 0.092
TOLERANCES = {
    "Heiligensee80-96": {"Tm": (0.30, 1.60), "Tb": (0.30, 2.00)},
    "Mueggelsee80-96": {"Tm": (0.01, 0.25), "Tb": (0.01, 0.50)},
    "Stechlin94-98": {"Tm": (0.20, 1.10), "Tb": (0.25, 4.00)},
}
MIXED_TOLERANCES = {
    "Heiligensee80-96": {"Tm": 0.06, "Tb": 0.09},
    "Mueggelsee80-96": {"Tm": 0.001, "Tb": 0.0015},
    "Stechlin94-98": {"Tm": 0.12, "Tb": 0.13},
}
DEFAULT_TOLERANCE = {"Tm": (0.30, 1.60), "Tb": (0.30, 4.00)}
DEFAULT_MIXED_TOLERANCE = {"Tm": 0.12, "Tb": 0.13}
MIN_COMMON_STEPS = 100


def parse_float(token):
    # Fortran G editing may emit 4-digit exponents without "E" for some
    # magnitudes (e.g. "0.1234-100"); handle that as well.
    try:
        return float(token)
    except ValueError:
        for sign in "+-":
            pos = token.rfind(sign)
            if pos > 0 and token[pos - 1].isdigit():
                return float(token[:pos] + "E" + token[pos:])
        raise


def load(path):
    """Return ({column: index}, {step: [values]}) for a FLake result file."""
    with open(path, encoding="utf-8") as fh:
        lines = fh.read().splitlines()
    header = None
    rows = {}
    for lineno, line in enumerate(lines, 1):
        tokens = line.split()
        if not tokens:
            continue
        if header is None:
            if tokens[0] == "No":
                header = {name: i for i, name in enumerate(tokens)}
            continue
        try:
            values = [parse_float(t) for t in tokens]
        except ValueError:
            sys.exit(f"{path}:{lineno}: cannot parse line: {line!r}")
        rows[int(values[0])] = values
    if header is None:
        sys.exit(f"{path}: no header line starting with 'No' found")
    return header, rows


def percentile(sorted_values, q):
    k = (len(sorted_values) - 1) * q
    lo, hi = math.floor(k), math.ceil(k)
    return sorted_values[lo] + (sorted_values[hi] - sorted_values[lo]) * (k - lo)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("output", help="CLI result file (.rslt)")
    parser.add_argument("reference", help="reference result file (.test)")
    parser.add_argument("--example", help="example name used to select tolerances")
    args = parser.parse_args()

    name = args.example or os.path.splitext(os.path.basename(args.reference))[0]
    tolerance = TOLERANCES.get(name, DEFAULT_TOLERANCE)
    mixed_tolerance = MIXED_TOLERANCES.get(name, DEFAULT_MIXED_TOLERANCE)

    out_header, out_rows = load(args.output)
    ref_header, ref_rows = load(args.reference)
    # Step 0 is the initial state, which the reference driver set up differently.
    steps = sorted(k for k in ref_rows if k > 0 and k in out_rows)
    if len(steps) < MIN_COMMON_STEPS:
        print(f"FAIL {name}: only {len(steps)} common steps", file=sys.stderr)
        return 1

    if "C_T" not in ref_header:
        print(f"FAIL {name}: column C_T missing in reference", file=sys.stderr)
        return 1
    ict = ref_header["C_T"]
    mixed_steps = [k for k in steps if ref_rows[k][ict] == 0.5]

    failed = False
    for col in COLUMNS:
        if col not in out_header or col not in ref_header:
            print(f"FAIL {name}: column {col} missing", file=sys.stderr)
            return 1
        io, ir = out_header[col], ref_header[col]
        errors = sorted(abs(out_rows[k][io] - ref_rows[k][ir]) for k in steps)
        if any(math.isnan(e) for e in errors):
            print(f"FAIL {name} {col}: NaN in output", file=sys.stderr)
            failed = True
            continue
        median = statistics.median(errors)
        p95 = percentile(errors, 0.95)
        tol_median, tol_p95 = tolerance[col]
        ok = median <= tol_median and p95 <= tol_p95
        failed |= not ok
        print(f"{'ok  ' if ok else 'FAIL'} {name} {col} overall: n={len(steps)} "
              f"median={median:.4f} (tol {tol_median}) p95={p95:.4f} (tol {tol_p95}) "
              f"max={errors[-1]:.4f}")

        mixed = [abs(out_rows[k][io] - ref_rows[k][ir]) for k in mixed_steps]
        if mixed:
            mixed_median = statistics.median(mixed)
            ok = mixed_median <= mixed_tolerance[col]
            failed |= not ok
            print(f"{'ok  ' if ok else 'FAIL'} {name} {col} mixed (ref C_T=0.5): "
                  f"n={len(mixed)} median={mixed_median:.5f} (tol {mixed_tolerance[col]})")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
