"""Lake model objects on top of the FLake C API.

Units
-----
Inputs use the units of the ``flake`` CLI namelist and meteo file:

==============  ===========================================================
``Lake``        depth, fetch, depth_bs, h_ML, z_wind, z_tq [m];
                extinction [m-1]; latitude [degrees north];
                T_bs, T_wML, T_bot [degC]; del_time [s]; p_a [Pa]
``Forcing``     I_atm [W m-2], T_a [degC], e_a [hPa], U_a [m s-1],
                cloud [0..1], dMsnowdt [kg m-2 s-1]
==============  ===========================================================

Outputs (``State``, ``StepResult``) use FLake's units: temperatures in K,
thicknesses in m, heat fluxes in W m-2, positive downward (into the lake).
``columns()`` converts temperatures to degC as the CLI output does
(``T - 273.15``).

The conversions are done exactly as in the CLI, so a ``Lake`` built from a
namelist gives the CLI's results to the last bit (see
``flake_lake.cli_compat.run_namelist``).
"""

from __future__ import annotations

import ctypes
import math
from typing import Iterable, List, NamedTuple, Optional, Sequence, Tuple, Union

from . import _lib

#: Freezing point of fresh water [K] (tpl_T_f in src/flake_parameters.f90).
T_FREEZE = 273.15

#: State variables, in the order of the C API (FLAKE_S_*).
STATE_FIELDS = (
    "T_snow",  # temperature at the air-snow interface [K]
    "T_ice",  # temperature at the snow-ice or air-ice interface [K]
    "T_mnw",  # mean temperature of the water column [K]
    "T_wML",  # mixed-layer temperature [K]
    "T_bot",  # temperature at the water-sediment interface [K]
    "T_B1",  # temperature at the bottom of the upper sediment layer [K]
    "C_T",  # thermocline shape factor [-]
    "h_snow",  # snow thickness [m]
    "h_ice",  # ice thickness [m]
    "h_ML",  # mixed-layer thickness [m]
    "H_B1",  # thickness of the upper sediment layer [m]
    "T_sfc",  # surface temperature [K] (ice/snow surface under ice)
)

#: Diagnostics of a step, in the order of the C API (FLAKE_D_*). The first
#: ten are the CLI output columns ufr_a, ufr_w, Wconv, Qw, Q_se, Q_la, I_w,
#: Q_lwa, Q_lww and Qbot.
DIAG_FIELDS = (
    "u_star_a",  # friction velocity in the air [m s-1]
    "u_star_w",  # friction velocity in the water [m s-1]
    "w_star",  # convective velocity scale [m s-1]
    "Q_w",  # heat flux through the ice-water or air-water interface [W m-2]
    "Q_sens",  # sensible heat flux [W m-2]
    "Q_lat",  # latent heat flux [W m-2]
    "I_w",  # solar radiation into the water [W m-2]
    "Q_lw_atm",  # long-wave radiation from the atmosphere [W m-2]
    "Q_lw_sfc",  # long-wave radiation of the surface [W m-2]
    "Q_bot",  # heat flux through the water-sediment interface [W m-2]
    "Q_ice",  # heat flux through the snow-ice or air-ice interface [W m-2]
    "Q_snow",  # heat flux through the air-snow interface [W m-2]
    "I_h",  # solar radiation at the mixed-layer base [W m-2]
    "I_bot",  # solar radiation at the lake bottom [W m-2]
    "albedo_water",  # water albedo used [-]
    "albedo_ice",  # ice (and snow) albedo used [-]
)

_TEMPERATURE_FIELDS = frozenset(n for n in STATE_FIELDS if n.startswith("T_"))

STATUS_MESSAGES = {
    1: "lake depth must be > 0",
    2: "time step must be > 0",
    3: "wind fetch must be > 0",
    4: "measurement heights must be > 0",
    5: "air pressure must be > 0",
    6: "number of optical bands out of range (water 1..10, ice/snow 0..10)",
    7: "optical bands need extinction coefficients > 0 and fractions >= 0",
    8: "with sediments, depth_bs must be > 0 and T_bs > 0 K",
    9: "invalid lake state (non-finite value, temperature <= 0 K, negative "
    "thickness, h_ML outside [0, depth] or initial water below freezing)",
    10: "invalid forcing (non-finite value, T_a <= 0 K, U_a < 0, humidity < 0, "
    "vapour pressure < 0 or cloud cover outside [0, 1])",
    11: "invalid argument (non-finite lake parameter)",
}


class FlakeError(ValueError):
    """Invalid input rejected by the FLake C API.

    ``code`` is the FLAKE_ERR_* status code of include/flake.h.
    """

    def __init__(self, code: int, where: str = ""):
        self.code = code
        message = STATUS_MESSAGES.get(code, "unknown status %d" % code)
        if where:
            message = "%s: %s" % (where, message)
        super().__init__(message)


def _check(status: int, where: str) -> None:
    if status != 0:
        raise FlakeError(status, where)


class State(NamedTuple):
    """FLake state variables (temperatures in K, thicknesses in m)."""

    T_snow: float
    T_ice: float
    T_mnw: float
    T_wML: float
    T_bot: float
    T_B1: float
    C_T: float
    h_snow: float
    h_ice: float
    h_ML: float
    H_B1: float
    T_sfc: float


class Forcing(NamedTuple):
    """Atmospheric forcing of one time step, in the units of the CLI meteo file.

    I_atm     incident solar radiation [W m-2]
    T_a       air temperature at height z_tq [degC]
    e_a       water vapour pressure at height z_tq [hPa]
    U_a       wind speed at height z_wind [m s-1]
    cloud     total cloud cover [0..1]
    dMsnowdt  snow accumulation rate [kg m-2 s-1] (the CLI always uses 0)
    """

    I_atm: float
    T_a: float
    e_a: float
    U_a: float
    cloud: float
    dMsnowdt: float = 0.0


class StepResult(NamedTuple):
    """Result of one time step.

    ``step`` counts the steps of the lake (1 for the first), ``time`` is
    ``step * del_time / 86400`` [days]. The state fields (``STATE_FIELDS``,
    K and m) are the state after the step; the diagnostics (``DIAG_FIELDS``)
    are the fluxes computed during the step, from the state at its start.
    """

    step: int
    time: float
    T_snow: float
    T_ice: float
    T_mnw: float
    T_wML: float
    T_bot: float
    T_B1: float
    C_T: float
    h_snow: float
    h_ice: float
    h_ML: float
    H_B1: float
    T_sfc: float
    u_star_a: float
    u_star_w: float
    w_star: float
    Q_w: float
    Q_sens: float
    Q_lat: float
    I_w: float
    Q_lw_atm: float
    Q_lw_sfc: float
    Q_bot: float
    Q_ice: float
    Q_snow: float
    I_h: float
    I_bot: float
    albedo_water: float
    albedo_ice: float

    @property
    def state(self) -> State:
        """The state after the step."""
        return State(*self[2 : 2 + len(STATE_FIELDS)])


Bands = Sequence[Tuple[float, float]]


def _bands(value, name: str, allow_none: bool) -> Optional[List[Tuple[float, float]]]:
    """Normalize optics to a list of (fraction, extinction coefficient)."""
    if value is None:
        if allow_none:
            return None
        raise ValueError("%s is required" % name)
    if isinstance(value, (int, float)):
        bands = [(1.0, float(value))]
    else:
        bands = [(float(f), float(k)) for f, k in value]
    if not 1 <= len(bands) <= _lib.NBAND_MAX:
        raise FlakeError(6, name)
    for frac, k in bands:
        if not (math.isfinite(frac) and math.isfinite(k)) or frac < 0.0 or k <= 0.0:
            raise FlakeError(7, name)
    return bands


def coriolis(latitude: float) -> float:
    """Coriolis parameter [s-1] at ``latitude`` [degrees north], as in the CLI."""
    return _lib.load().flake_coriolis(float(latitude))


def derived_forcing(T_a: float, e_a: float, p_a: float, cloud: float) -> Tuple[float, float]:
    """Specific humidity [kg kg-1] and incoming long-wave radiation [W m-2].

    Computed as by the CLI: ``SfcFlx_spechum(e_a, p_a)`` and
    ``-SfcFlx_lwradatm(T_a, e_a, cloud, cloud)`` (positive downward).
    Arguments in FLake units: T_a [K], e_a [Pa], p_a [Pa], cloud [0..1].
    """
    q_a = ctypes.c_double()
    q_lw = ctypes.c_double()
    status = _lib.load().flake_forcing(
        float(T_a), float(e_a), float(p_a), float(cloud), ctypes.byref(q_a), ctypes.byref(q_lw)
    )
    _check(status, "flake_forcing")
    return q_a.value, q_lw.value


class Lake:
    """A lake advanced by FLake, one ``step()`` per time step.

    Parameters (units of the CLI namelist; defaults are the CLI defaults):

    depth       lake depth [m] (depth_w_lk)
    fetch       typical wind fetch [m] (fetch_lk)
    extinction  water extinction coefficient [m-1] (extincoef_optic), or a
                sequence of up to 10 (fraction, extinction coefficient [m-1])
                bands; the first band is FLake's typical extinction coefficient
    latitude    geographical latitude [degrees north] (latitude_lk)
    del_time    time step [s] (del_time_lk)
    sediments   use the bottom-sediment scheme (sediments_on)
    depth_bs    depth of the thermally active sediment layer [m] (depth_bs_lk)
    T_bs        temperature at the outer edge of that layer [degC] (T_bs_lk)
    z_wind      height of the wind measurement [m] (z_wind_m)
    z_tq        height of the temperature/humidity measurement [m] (z_Taqa_m)
    p_a         surface air pressure [Pa] (p_a_pa; IGB setup: 1.0E5)
    T_wML, T_bot, h_ML
                initial mixed-layer temperature [degC], bottom temperature
                [degC] and mixed-layer thickness [m] (T_wML_in, T_bot_in,
                h_ML_in), used to build the CLI's initial state
    ice_optics, snow_optics
                None (opaque, as in FLake and the CLI) or bands as for
                ``extinction``
    state       initial ``State`` (FLake units) instead of T_wML/T_bot/h_ML

    Invalid values raise ``FlakeError`` (a ``ValueError``): optics and the
    initial state when the lake is created, the other parameters at the
    first step.

    FLake works on Fortran module variables, so lakes must not be stepped from
    several threads at once; they may be stepped alternately from one thread.
    """

    def __init__(
        self,
        depth: float,
        fetch: float,
        extinction: Union[float, Bands],
        latitude: float,
        *,
        del_time: float = 86400.0,
        sediments: bool = True,
        depth_bs: float = 5.0,
        T_bs: float = 4.0,
        z_wind: float = 10.0,
        z_tq: float = 2.0,
        p_a: float = 101325.0,
        T_wML: float = 4.0,
        T_bot: float = 4.0,
        h_ML: float = 3.0,
        ice_optics: Optional[Bands] = None,
        snow_optics: Optional[Bands] = None,
        state: Optional[State] = None,
    ):
        lib = _lib.load()
        self._lib = lib
        self.depth = float(depth)
        self.fetch = float(fetch)
        self.latitude = float(latitude)
        self.del_time = float(del_time)
        self.sediments = bool(sediments)
        self.depth_bs = float(depth_bs)
        self.T_bs = float(T_bs)
        self.z_wind = float(z_wind)
        self.z_tq = float(z_tq)
        self.p_a = float(p_a)
        self.coriolis = lib.flake_coriolis(self.latitude)

        self.water_optics = _bands(extinction, "extinction", allow_none=False)
        self.ice_optics = _bands(ice_optics, "ice_optics", allow_none=True)
        self.snow_optics = _bands(snow_optics, "snow_optics", allow_none=True)

        # Same conversion as the CLI (T_bs_lk + tpl_T_f).
        T_bs_K = self.T_bs + T_FREEZE
        self._lake = (ctypes.c_double * _lib.NLAKE)(
            self.depth,
            self.fetch,
            self.depth_bs,
            T_bs_K,
            self.coriolis,
            self.del_time,
            self.z_wind,
            self.z_tq,
        )
        self._nband = (ctypes.c_int * _lib.NMEDIA)()
        self._frac = (ctypes.c_double * (_lib.NMEDIA * _lib.NBAND_MAX))()
        self._extincoef = (ctypes.c_double * (_lib.NMEDIA * _lib.NBAND_MAX))()
        for m, bands in enumerate((self.water_optics, self.ice_optics, self.snow_optics)):
            if bands is None:
                continue  # nband 0: opaque
            self._nband[m] = len(bands)
            for i, (frac, k) in enumerate(bands):
                self._frac[m * _lib.NBAND_MAX + i] = frac
                self._extincoef[m * _lib.NBAND_MAX + i] = k

        self._state = (ctypes.c_double * _lib.NSTATE)()
        self._state_out = (ctypes.c_double * _lib.NSTATE)()
        self._diag = (ctypes.c_double * _lib.NDIAG)()
        self._forcing = (ctypes.c_double * _lib.NFORCING)()
        if state is None:
            status = lib.flake_init_state(
                self.depth,
                float(T_wML) + T_FREEZE,
                float(T_bot) + T_FREEZE,
                float(h_ML),
                int(self.sediments),
                self.depth_bs,
                T_bs_K,
                self._state,
            )
            _check(status, "initial state")
        else:
            self.state = state
        self.steps = 0

    @property
    def state(self) -> State:
        """Current state (FLake units: K, m). Assign a ``State`` to restore one."""
        return State(*self._state)

    @state.setter
    def state(self, value: Sequence[float]) -> None:
        values = [float(v) for v in value]
        if len(values) != _lib.NSTATE:
            raise ValueError("state needs %d values, got %d" % (_lib.NSTATE, len(values)))
        for i, v in enumerate(values):
            self._state[i] = v

    def step(self, forcing: Union[Forcing, Sequence[float]]) -> StepResult:
        """Advance the lake by one time step and return the result.

        ``forcing`` is a ``Forcing`` or a sequence
        ``(I_atm, T_a, e_a, U_a, cloud[, dMsnowdt])`` in the units of
        ``Forcing`` (as in the CLI meteo file, without the step number).
        On error (``FlakeError``) the lake state is unchanged.
        """
        f = forcing if isinstance(forcing, Forcing) else Forcing(*forcing)
        # Same conversions as the CLI (T_a_c + tpl_T_f, e_a_hPa * 100).
        T_a = float(f.T_a) + T_FREEZE
        e_a = float(f.e_a) * 100.0
        q_a, q_lw = derived_forcing(T_a, e_a, self.p_a, float(f.cloud))
        fc = self._forcing
        fc[0] = float(f.I_atm)
        fc[1] = q_lw
        fc[2] = float(f.U_a)
        fc[3] = T_a
        fc[4] = q_a
        fc[5] = self.p_a
        fc[6] = float(f.dMsnowdt)
        status = self._lib.flake_step(
            fc,
            self._lake,
            int(self.sediments),
            self._nband,
            self._frac,
            self._extincoef,
            self._state,
            self._state_out,
            self._diag,
        )
        _check(status, "flake_step (step %d)" % (self.steps + 1))
        self._state, self._state_out = self._state_out, self._state
        self.steps += 1
        return StepResult(
            self.steps,
            self.steps * self.del_time / 86400.0,
            *self._state,
            *self._diag,
        )

    def run(self, series: Iterable[Union[Forcing, Sequence[float]]]) -> List[StepResult]:
        """Step through ``series`` (one forcing per step); return all results."""
        return [self.step(f) for f in series]


def run(lake: Lake, series: Iterable[Union[Forcing, Sequence[float]]]) -> List[StepResult]:
    """Advance ``lake`` through ``series`` (see ``Lake.run``)."""
    return lake.run(series)


def columns(results: Sequence[StepResult], celsius: bool = True, as_arrays: bool = False):
    """Turn step results into a dict of columns (field name -> values).

    ``celsius``: convert the temperatures to degC (``T - 273.15``, as in the
    CLI output). ``as_arrays``: return numpy arrays (needs numpy) instead of
    lists.
    """
    cols = {}
    for i, name in enumerate(StepResult._fields):
        values = [r[i] for r in results]
        if celsius and name in _TEMPERATURE_FIELDS:
            values = [v - T_FREEZE for v in values]
        cols[name] = values
    if as_arrays:
        import numpy as np

        cols = {k: np.asarray(v) for k, v in cols.items()}
    return cols
