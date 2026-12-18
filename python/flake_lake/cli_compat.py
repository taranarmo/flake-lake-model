"""Files of the ``flake`` CLI: namelists, meteo forcing and ``.rslt`` output.

``run_namelist(path)`` does what ``flake path`` does (app/flake_cli.f90) and
gives the same results: the same defaults, validation, path resolution,
forcing conversions and output format.
"""

from __future__ import annotations

import math
import os
import re
import warnings
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple

from .model import T_FREEZE, Forcing, Lake, State, StepResult

# Namelist variables of the CLI: group -> {name: (type, default)}.
# Types: "r" real, "i" integer, "l" logical, "s" string; "r1" is a real array
# of size 1 (z_wind_m(1) etc.).
_NAMELIST = {
    "simulation_params": {
        "del_time_lk": ("r", 86400.0),
        "time_step_number": ("i", 100),
        "save_interval_n": ("i", 1),
        "t_wml_in": ("r", 4.0),
        "t_bot_in": ("r", 4.0),
        "h_ml_in": ("r", 3.0),
        "yearlength": ("i", 365),
        "niter_per_max": ("i", 1),
    },
    "meteo": {
        "z_wind_m": ("r1", 10.0),
        "z_taqa_m": ("r1", 2.0),
        "z_tw_m": ("r1", 0.0),
        "meteofile": ("s", "meteofile.dat"),
        "outputfile": ("s", "flake.rslt"),
        "p_a_pa": ("r", 101325.0),
    },
    "lake_params": {
        "depth_w_lk": ("r", 5.0),
        "fetch_lk": ("r", 2000.0),
        "sediments_on": ("l", True),
        "depth_bs_lk": ("r", 5.0),
        "t_bs_lk": ("r", 4.0),
        "latitude_lk": ("r", 52.0),
        "c_relax_c": ("r", 0.003),
    },
    "transparency": {
        "nband_optic": ("i", 1),
        "frac_optic": ("r", 1.0),
        "extincoef_optic": ("r", 1.0),
        "gamin": ("r", 0.0),
        "gamax": ("r", 0.0),
        "m1": ("r", 0.0),
        "m2": ("r", 0.0),
        "sigm": ("r", 0.0),
        "variablegamma": ("l", False),
        "oldreplace": ("l", False),
    },
}

_TOKEN = re.compile(
    r"""\s*(?:
        (?P<str>'(?:[^']|'')*'|"(?:[^"]|"")*")
      | (?P<eq>=)
      | (?P<comma>,)
      | (?P<word>[^\s,='"]+)
    )""",
    re.VERBOSE,
)


class NamelistError(ValueError):
    """A namelist file cannot be parsed or has invalid values."""


def _strip_comments(text: str) -> str:
    out = []
    for line in text.splitlines():
        quote = None
        for i, ch in enumerate(line):
            if quote:
                if ch == quote:
                    quote = None
            elif ch in "'\"":
                quote = ch
            elif ch == "!":
                line = line[:i]
                break
        out.append(line)
    return "\n".join(out)


def _split_groups(text: str) -> Dict[str, str]:
    """Return {group name (lower case): body} for each &GROUP ... / block."""
    groups = {}
    i, n = 0, len(text)
    while i < n:
        start = text.find("&", i)
        if start < 0:
            break
        m = re.match(r"&(\w+)", text[start:])
        if not m:
            i = start + 1
            continue
        name = m.group(1).lower()
        j = start + m.end()
        quote = None
        while j < n:
            ch = text[j]
            if quote:
                if ch == quote:
                    quote = None
            elif ch in "'\"":
                quote = ch
            elif ch == "/" or (ch == "&" and text[j:j + 4].lower() == "&end"):
                break
            j += 1
        if j >= n:
            raise NamelistError("&%s is not terminated by '/'" % m.group(1))
        groups.setdefault(name, text[start + m.end():j])
        i = j + 1
    return groups


def _tokens(body: str) -> List[tuple]:
    tokens = []
    pos = 0
    body = body.rstrip()
    while pos < len(body):
        m = _TOKEN.match(body, pos)
        if not m or m.end() == pos:
            if body[pos:].strip() == "":
                break
            raise NamelistError("cannot parse namelist text %r" % body[pos:pos + 20])
        kind = m.lastgroup
        tokens.append((kind, m.group(kind)))
        pos = m.end()
    return tokens


def _parse_value(text: str, kind: str, name: str):
    if kind == "s":
        if text[:1] in "'\"":
            q = text[0]
            return text[1:-1].replace(q + q, q)
        return text
    if kind == "l":
        t = text.lstrip(".").upper()
        if t[:1] == "T":
            return True
        if t[:1] == "F":
            return False
        raise NamelistError("invalid logical value %r for %s" % (text, name))
    if kind == "i":
        try:
            return int(text)
        except ValueError:
            raise NamelistError("invalid integer value %r for %s" % (text, name)) from None
    try:
        return float(text.replace("d", "e").replace("D", "E"))
    except ValueError:
        raise NamelistError("invalid real value %r for %s" % (text, name)) from None


def read_namelist(path: str) -> Dict[str, Dict[str, object]]:
    """Parse the CLI's namelist groups in ``path``.

    Returns {group: {variable: value}} with lower-case names, holding only
    the variables set in the file. A variable that the CLI does not know is
    an error (the CLI exits with status 2); groups other than the four CLI
    groups are ignored.
    """
    with open(path) as fh:
        text = _strip_comments(fh.read())
    parsed: Dict[str, Dict[str, object]] = {}
    for group, body in _split_groups(text).items():
        if group not in _NAMELIST:
            continue
        spec = _NAMELIST[group]
        values: Dict[str, object] = {}
        tokens = _tokens(body)
        k = 0
        while k < len(tokens):
            kind, text_ = tokens[k]
            if kind == "comma":
                k += 1
                continue
            if kind != "word" or k + 1 >= len(tokens) or tokens[k + 1][0] != "eq":
                raise NamelistError("&%s: expected 'name = value' at %r" % (group, text_))
            m = re.fullmatch(r"(\w+)(?:\((\d+)\))?", text_)
            if not m:
                raise NamelistError("&%s: invalid variable name %r" % (group, text_))
            name = m.group(1).lower()
            if name not in spec:
                raise NamelistError("&%s: unknown variable %r" % (group, m.group(1)))
            vtype = spec[name][0]
            if m.group(2) is not None and (vtype != "r1" or m.group(2) != "1"):
                raise NamelistError("&%s: invalid index in %r" % (group, text_))
            k += 2
            raw = []
            while k < len(tokens):
                if tokens[k][0] == "comma":
                    k += 1
                    continue
                if tokens[k][0] == "word" and k + 1 < len(tokens) and tokens[k + 1][0] == "eq":
                    break
                raw.append(tokens[k][1])
                k += 1
            expanded = []
            for r in raw:
                rep = re.fullmatch(r"(\d+)\*(.*)", r)
                if rep:
                    expanded.extend([rep.group(2)] * int(rep.group(1)))
                else:
                    expanded.append(r)
            if len(expanded) != 1:
                raise NamelistError("&%s: %s needs exactly one value" % (group, name))
            values[name] = _parse_value(expanded[0], "r" if vtype == "r1" else vtype, name)
        parsed[group] = values
    return parsed


@dataclass
class Config:
    """A CLI namelist with the CLI's defaults applied and paths resolved."""

    del_time: float
    time_step_number: int
    save_interval_n: int
    T_wML_in: float  # degC
    T_bot_in: float  # degC
    h_ML_in: float  # m
    z_wind: float  # m
    z_tq: float  # m
    meteofile: str  # resolved like the CLI
    outputfile: str  # resolved like the CLI (without an output_path argument)
    p_a: float  # Pa
    depth: float  # m
    fetch: float  # m
    sediments: bool
    depth_bs: float  # m
    T_bs: float  # degC
    latitude: float  # degrees north
    extincoef: float  # m-1

    def lake(self) -> Lake:
        """A ``Lake`` with this configuration and the CLI's initial state."""
        return Lake(
            self.depth,
            self.fetch,
            self.extincoef,
            self.latitude,
            del_time=self.del_time,
            sediments=self.sediments,
            depth_bs=self.depth_bs,
            T_bs=self.T_bs,
            z_wind=self.z_wind,
            z_tq=self.z_tq,
            p_a=self.p_a,
            T_wML=self.T_wML_in,
            T_bot=self.T_bot_in,
            h_ML=self.h_ML_in,
        )


def load_namelist(path: str) -> Config:
    """Read a CLI namelist like ``flake path`` does.

    Missing groups or variables take the CLI defaults. Invalid values raise
    ``NamelistError`` listing all of them (the CLI exits with status 6).
    Variables that the CLI accepts but ignores give a warning when set to a
    non-default value. ``meteofile`` is looked up in the current directory,
    then next to the namelist; a bare ``outputfile`` is placed next to the
    namelist.
    """
    parsed = read_namelist(path)
    v = {}
    for group, spec in _NAMELIST.items():
        for name, (_, default) in spec.items():
            v[name] = parsed.get(group, {}).get(name, default)

    errors = []

    def require(ok, name, rule):
        if not ok:
            errors.append("invalid %s = %r: %s" % (name, v[name], rule))

    require(v["time_step_number"] >= 1, "time_step_number", "must be >= 1")
    require(v["save_interval_n"] >= 1, "save_interval_n", "must be >= 1")
    require(v["del_time_lk"] > 0, "del_time_lk", "must be > 0")
    require(v["t_wml_in"] >= 0, "t_wml_in", "must be >= 0 C (initial water is liquid)")
    require(v["t_bot_in"] >= 0, "t_bot_in", "must be >= 0 C (initial water is liquid)")
    require(v["depth_w_lk"] > 0, "depth_w_lk", "must be > 0")
    require(0 <= v["h_ml_in"] <= v["depth_w_lk"], "h_ml_in", "must satisfy 0 <= h_ML_in <= depth_w_lk")
    require(v["fetch_lk"] > 0, "fetch_lk", "must be > 0")
    if v["sediments_on"]:
        require(v["depth_bs_lk"] > 0, "depth_bs_lk", "must be > 0 when sediments_on")
    require(abs(v["latitude_lk"]) <= 90, "latitude_lk", "must be within [-90, 90]")
    require(v["z_wind_m"] > 0, "z_wind_m", "must be > 0")
    require(v["z_taqa_m"] > 0, "z_taqa_m", "must be > 0")
    require(v["p_a_pa"] > 0, "p_a_pa", "must be > 0 (air pressure in Pa)")
    require(v["extincoef_optic"] > 0, "extincoef_optic", "must be > 0")
    if errors:
        raise NamelistError("%s: %s" % (path, "; ".join(errors)))

    ignored = [
        ("yearlength", 365),
        ("niter_per_max", 1),
        ("z_tw_m", 0.0),
        ("c_relax_c", 0.003),
        ("nband_optic", 1),
        ("frac_optic", 1.0),
        ("gamin", 0.0),
        ("gamax", 0.0),
        ("m1", 0.0),
        ("m2", 0.0),
        ("sigm", 0.0),
        ("variablegamma", False),
        ("oldreplace", False),
    ]
    for name, default in ignored:
        if v[name] != default:
            warnings.warn("%s is set to a non-default value but ignored by the CLI" % name)

    nml_dir = os.path.dirname(path)
    meteofile = v["meteofile"]
    if not os.path.exists(meteofile) and nml_dir:
        meteofile = os.path.join(nml_dir, v["meteofile"])
    outputfile = v["outputfile"]
    if nml_dir and "/" not in outputfile:
        outputfile = os.path.join(nml_dir, outputfile)

    return Config(
        del_time=v["del_time_lk"],
        time_step_number=v["time_step_number"],
        save_interval_n=v["save_interval_n"],
        T_wML_in=v["t_wml_in"],
        T_bot_in=v["t_bot_in"],
        h_ML_in=v["h_ml_in"],
        z_wind=v["z_wind_m"],
        z_tq=v["z_taqa_m"],
        meteofile=meteofile,
        outputfile=outputfile,
        p_a=v["p_a_pa"],
        depth=v["depth_w_lk"],
        fetch=v["fetch_lk"],
        sediments=v["sediments_on"],
        depth_bs=v["depth_bs_lk"],
        T_bs=v["t_bs_lk"],
        latitude=v["latitude_lk"],
        extincoef=v["extincoef_optic"],
    )


def read_meteo(path: str, max_records: Optional[int] = None) -> List[Forcing]:
    """Read a CLI meteo file: one record per line, blank lines skipped.

    Each record is ``step I_atm[W m-2] T_a[degC] e_a[hPa] U_a[m s-1]
    cloud[0-1]``, separated by blanks or commas; the step number is not used.
    """
    records = []
    with open(path) as fh:
        for line_no, line in enumerate(fh, 1):
            if max_records is not None and len(records) >= max_records:
                break
            fields = line.replace(",", " ").split()
            if not fields:
                continue
            try:
                if len(fields) < 6:
                    raise ValueError("too few values")
                int(fields[0])
                values = [float(x.replace("d", "e").replace("D", "E")) for x in fields[1:6]]
            except ValueError:
                raise ValueError(
                    "cannot parse meteo file %s, line %d: %r (expected 6 values: "
                    "step I_atm[W/m2] T_a[C] e_a[hPa] U_a[m/s] cloud[0-1])"
                    % (path, line_no, line.rstrip("\n"))
                ) from None
            records.append(Forcing(*values))
    return records


# Output format of the CLI: '(1X, I8, 23(1X, G13.5e4))'
RSLT_TITLE = "Results from FLAKE simulations."
RSLT_HEADER = (
    " No        time         Ts            Tm            Tb            ufr_a         ufr_w"
    "         Wconv         Qw            Q_se          Q_la          I_w           Q_lwa"
    "         Q_lww         h_ML          C_T           H_B1          T_B1         Qbot"
    "           H_ice        H_snow        T_ice         T_snow      Extinction_Coeff"
)
_ONE_MINUS_HALF_ULP = 1.0 - 0.5 * 1e-5


def format_g13_5e4(x: float) -> str:
    """Format ``x`` like gfortran's G13.5e4 edit descriptor.

    Values that round to [0.1, 1e5) use F editing followed by 6 blanks,
    others E editing with a 4-digit exponent. The thresholds follow
    libgfortran, the digits are correctly rounded (round half to even).
    """
    if x == 0.0:
        body = ("-" if math.copysign(1.0, x) < 0 else "") + "0.0000"
        return body.rjust(7) + " " * 6
    if not math.isfinite(x):
        text = "NaN" if x != x else ("-Infinity" if x < 0 else "Infinity")
        return text.rjust(13)
    sign = "-" if x < 0 else ""
    a = abs(x)
    if not (a < 0.1 - 0.1 * 0.5 / 1e5 or 1e-5 * (a + 0.5) >= 1.0):
        s = 0
        while s < 5 and not a < 10.0 ** s * _ONE_MINUS_HALF_ULP:
            s += 1
        body = sign + "%#.*f" % (5 - s, a)
        if len(body) > 7:  # drop the optional leading zero ("-0.12345")
            body = sign + body[len(sign) + 1:]
        return body.rjust(7) + " " * 6
    mant, exp = ("%.4e" % a).split("e")
    s = int(exp) + 1
    body = "%s0.%sE%s%04d" % (sign, mant.replace(".", ""), "-" if s < 0 else "+", abs(s))
    if len(body) > 13:
        body = sign + body[len(sign) + 1:]
    return body.rjust(13)


def _row(step: int, values: Sequence[float]) -> str:
    return " %8d" % step + "".join(" " + format_g13_5e4(v) for v in values)


def rslt_rows(initial: State, results: Sequence[StepResult], extincoef: float,
              save_interval: int = 1) -> List[Tuple[int, List[float]]]:
    """The rows of a CLI ``.rslt`` file as ``[(step, values), ...]``.

    Row 0 is the initial state; then one row per saved step (``step`` a
    multiple of ``save_interval``). ``values`` are the CLI's columns after
    "No": time [days], Ts, Tm, Tb [degC], ufr_a, ufr_w, Wconv, Qw, Q_se,
    Q_la, I_w, Q_lwa, Q_lww, h_ML, C_T, H_B1, T_B1 [degC], Qbot, H_ice,
    H_snow, T_ice, T_snow [degC], Extinction_Coeff.
    """
    s = initial
    rows = [(0, [0.0, s.T_sfc - T_FREEZE, s.T_mnw - T_FREEZE, s.T_bot - T_FREEZE]
             + [0.0] * 9
             + [s.h_ML, s.C_T, s.H_B1, s.T_B1 - T_FREEZE, 0.0, s.h_ice, s.h_snow, 0.0, 0.0,
                extincoef])]
    for r in results:
        if r.step % save_interval:
            continue
        rows.append((r.step, [
            r.time, r.T_sfc - T_FREEZE, r.T_mnw - T_FREEZE, r.T_bot - T_FREEZE,
            r.u_star_a, r.u_star_w, r.w_star, r.Q_w, r.Q_sens, r.Q_lat,
            r.I_w, r.Q_lw_atm, r.Q_lw_sfc, r.h_ML, r.C_T, r.H_B1, r.T_B1 - T_FREEZE,
            r.Q_bot, r.h_ice, r.h_snow, r.T_ice - T_FREEZE, r.T_snow - T_FREEZE, extincoef,
        ]))
    return rows


def write_rslt(path: str, initial: State, results: Sequence[StepResult], extincoef: float,
               save_interval: int = 1) -> None:
    """Write ``results`` in the CLI's ``.rslt`` format (see ``rslt_rows``)."""
    with open(path, "w") as fh:
        fh.write(RSLT_TITLE + "\n" + RSLT_HEADER + "\n")
        for step, values in rslt_rows(initial, results, extincoef, save_interval):
            fh.write(_row(step, values) + "\n")


@dataclass
class NamelistRun:
    """Result of ``run_namelist``."""

    config: Config
    initial: State
    results: List[StepResult]

    def rows(self):
        """The rows of the CLI's output file (see ``rslt_rows``)."""
        return rslt_rows(self.initial, self.results, self.config.extincoef,
                         self.config.save_interval_n)


def run_namelist(path: str, output: Optional[str] = None) -> NamelistRun:
    """Run a CLI namelist through the Python bindings, like ``flake path``.

    Returns the configuration, the initial state and every step's result.
    ``output``: write a ``.rslt`` file there (the CLI's format and content);
    by default nothing is written. If the meteo file has fewer records than
    ``time_step_number``, the run stops early with a warning, as in the CLI.
    """
    config = load_namelist(path)
    forcing = read_meteo(config.meteofile, max_records=config.time_step_number)
    if not forcing:
        raise ValueError("meteo file contains no records: %s" % config.meteofile)
    if len(forcing) < config.time_step_number:
        warnings.warn(
            "meteo file %s ended after %d records but time_step_number = %d; "
            "simulation stopped early." % (config.meteofile, len(forcing), config.time_step_number)
        )
    lake = config.lake()
    initial = lake.state
    results = lake.run(forcing)
    run = NamelistRun(config, initial, results)
    if output is not None:
        write_rslt(output, initial, results, config.extincoef, config.save_interval_n)
    return run
