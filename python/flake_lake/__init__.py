"""Python bindings of the FLake fresh-water lake model.

Uses the C API of the shared library libflake (include/flake.h) through
ctypes; no dependencies beyond the standard library (numpy is optional, for
``columns(..., as_arrays=True)``). Set ``FLAKE_LIB`` to the path of libflake
if it is not found automatically.

Example::

    from flake_lake import Lake, Forcing, columns

    lake = Lake(depth=5.9, fetch=2000.0, extinction=1.2, latitude=51.0,
                p_a=1.0e5)
    r = lake.step(Forcing(I_atm=17.0, T_a=-0.14, e_a=5.70, U_a=3.84,
                          cloud=0.66))
    print(r.T_mnw - 273.15, r.h_ML, r.Q_w)

    results = lake.run(series)        # series: iterable of Forcing
    cols = columns(results)           # dict of columns, temperatures in degC

    from flake_lake.cli_compat import run_namelist
    run = run_namelist("examples/Heiligensee80-96/Heiligensee80-96.nml")

Inputs use the units of the CLI namelist and meteo file (degC, hPa); results
use FLake's units (K, m, W m-2, fluxes positive downward). See
``flake_lake.model`` for the details.
"""

from ._lib import LibraryNotFoundError, load as load_library
from .model import (
    DIAG_FIELDS,
    STATE_FIELDS,
    T_FREEZE,
    FlakeError,
    Forcing,
    Lake,
    State,
    StepResult,
    columns,
    coriolis,
    derived_forcing,
    run,
)

__version__ = "1.0.0"

__all__ = [
    "DIAG_FIELDS",
    "STATE_FIELDS",
    "T_FREEZE",
    "FlakeError",
    "Forcing",
    "Lake",
    "LibraryNotFoundError",
    "State",
    "StepResult",
    "columns",
    "coriolis",
    "derived_forcing",
    "load_library",
    "run",
]
