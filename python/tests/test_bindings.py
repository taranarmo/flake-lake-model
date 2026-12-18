"""Unit tests of the flake_lake bindings (no CLI needed)."""

import math
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
try:  # an installed package (or PYTHONPATH) wins over the source tree
    import flake_lake  # noqa: F401
except ImportError:
    sys.path.insert(0, os.path.dirname(HERE))

import flake_lake  # noqa: E402
from flake_lake import FlakeError, Forcing, Lake, State, columns, run  # noqa: E402
from flake_lake.cli_compat import (  # noqa: E402
    NamelistError,
    format_g13_5e4,
    load_namelist,
    read_meteo,
    read_namelist,
)

# First records of examples/Heiligensee80-96/Potsdam80-96.dat (without the step)
SERIES = [
    (17.0139, -0.14286, 5.6974, 3.8429, 0.66071),
    (16.4352, -0.5, 5.2349, 4.375, 0.92188),
    (37.6157, -4.375, 3.9987, 3.1, 0.4375),
    (36.2269, -8.5714, 2.9433, 2.9429, 0.51786),
    (9.7222, -3.375, 4.5007, 2.3, 1.0),
]


def heiligensee(**kw):
    args = dict(depth=5.9, fetch=2000.0, extinction=1.2, latitude=51.0, p_a=1.0e5)
    args.update(kw)
    return Lake(**args)


class BindingsTest(unittest.TestCase):
    def test_library(self):
        lib = flake_lake.load_library()
        self.assertEqual(lib.flake_api_version(), 1)
        self.assertAlmostEqual(flake_lake.coriolis(90.0), 2 * 7.292115e-5, places=15)

    def test_initial_state(self):
        s = heiligensee(T_wML=6.0, T_bot=4.0, h_ML=3.0).state
        self.assertIsInstance(s, State)
        self.assertEqual(s.T_wML, 6.0 + 273.15)
        self.assertEqual(s.T_sfc, s.T_wML)
        self.assertEqual(s.C_T, 0.5)
        self.assertAlmostEqual(s.T_mnw, s.T_wML - (1 - 3.0 / 5.9) * 0.5 * 2.0, places=12)
        self.assertEqual((s.h_ice, s.h_snow, s.H_B1), (0.0, 0.0, 5.0))
        s = heiligensee(sediments=False).state
        self.assertEqual((s.H_B1, s.T_B1), (0.0, 273.15))

    def test_first_step_matches_cli(self):
        # First row of the CLI output for Heiligensee80-96
        r = heiligensee().step(SERIES[0])
        self.assertEqual(r.step, 1)
        self.assertEqual(r.time, 1.0)
        self.assertEqual(format_g13_5e4(r.T_mnw - 273.15).strip(), "3.6143")
        self.assertEqual(format_g13_5e4(r.Q_w).strip(), "-126.43")
        self.assertEqual(format_g13_5e4(r.Q_sens).strip(), "-29.545")
        self.assertEqual(format_g13_5e4(r.u_star_w).strip(), "0.50174E-0002")
        self.assertEqual(r.h_ML, 5.9)
        self.assertEqual(r.state.T_mnw, r.T_mnw)

    def test_forcing_forms(self):
        a = heiligensee().step(SERIES[0])
        b = heiligensee().step(Forcing(*SERIES[0]))
        c = heiligensee().step(Forcing(*SERIES[0], dMsnowdt=0.0))
        self.assertEqual(a, b)
        self.assertEqual(a, c)

    def test_run_and_no_hidden_state(self):
        seq = run(heiligensee(), SERIES)
        self.assertEqual([r.step for r in seq], [1, 2, 3, 4, 5])
        # Two lakes stepped alternately give the same results as separately.
        a, b = heiligensee(), heiligensee(depth=12.0, extinction=0.5)
        ref_b = heiligensee(depth=12.0, extinction=0.5).run(SERIES)
        ra, rb = [], []
        for f in SERIES:
            ra.append(a.step(f))
            rb.append(b.step(f))
        self.assertEqual(ra, seq)
        self.assertEqual(rb, ref_b)
        self.assertNotEqual(ra, rb)

    def test_state_roundtrip(self):
        lake = heiligensee()
        lake.run(SERIES[:3])
        saved = lake.state
        rest = lake.run(SERIES[3:])
        other = heiligensee(state=saved)
        self.assertEqual([r[2:] for r in other.run(SERIES[3:])], [r[2:] for r in rest])
        with self.assertRaises(ValueError):
            lake.state = (1.0, 2.0)

    def test_optics(self):
        two_band = heiligensee(extinction=[(0.1, 2.0), (0.9, 0.2)])
        r = two_band.step(SERIES[0])
        self.assertTrue(math.isfinite(r.I_bot))
        self.assertNotEqual(r.I_bot, heiligensee().step(SERIES[0]).I_bot)
        heiligensee(ice_optics=[(1.0, 17.1)], snow_optics=[(1.0, 25.0)]).step(SERIES[0])

    def test_invalid_input(self):
        cases = [
            (dict(depth=0.0), 1),
            (dict(h_ML=7.0), 9),
            (dict(T_wML=-1.0), 9),
            (dict(depth_bs=0.0), 8),
            (dict(extinction=0.0), 7),
            (dict(extinction=[]), 6),
            (dict(extinction=[(0.1, 1.0)] * 11), 6),
            (dict(ice_optics=[(1.0, -1.0)]), 7),
        ]
        for kw, code in cases:
            with self.subTest(kw=kw), self.assertRaises(FlakeError) as cm:
                heiligensee(**kw)
            self.assertEqual(cm.exception.code, code)
        step_cases = [
            (dict(del_time=0.0), SERIES[0], 2),
            (dict(fetch=0.0), SERIES[0], 3),
            (dict(z_tq=0.0), SERIES[0], 4),
            (dict(p_a=0.0), SERIES[0], 5),
            (dict(), (17.0, -0.1, 5.7, -1.0, 0.5), 10),  # U_a < 0
            (dict(), (17.0, -0.1, 5.7, 3.8, 1.5), 10),  # cloud > 1
            (dict(), (float("nan"), -0.1, 5.7, 3.8, 0.5), 10),
            (dict(latitude=float("nan")), SERIES[0], 11),
        ]
        for kw, forcing, code in step_cases:
            lake = heiligensee(**kw)
            before = lake.state
            with self.subTest(kw=kw, forcing=forcing), self.assertRaises(FlakeError) as cm:
                lake.step(forcing)
            self.assertEqual(cm.exception.code, code)
            self.assertEqual(lake.state, before)
            self.assertEqual(lake.steps, 0)

    def test_columns(self):
        results = heiligensee().run(SERIES)
        cols = columns(results)
        self.assertEqual(cols["step"], [1, 2, 3, 4, 5])
        self.assertAlmostEqual(cols["T_mnw"][0], results[0].T_mnw - 273.15)
        self.assertEqual(columns(results, celsius=False)["T_mnw"][0], results[0].T_mnw)
        try:
            import numpy  # noqa: F401
        except ImportError:
            return
        arrays = columns(results, as_arrays=True)
        self.assertEqual(arrays["Q_w"].shape, (5,))


class CliFilesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, name, text):
        path = os.path.join(self.tmp.name, name)
        with open(path, "w") as fh:
            fh.write(text)
        return path

    def test_namelist_parsing(self):
        path = self.write(
            "lake.nml",
            "! comment\n&SIMULATION_PARAMS\n del_time_lk = 3600.0, time_step_number = 2,\n"
            " T_wML_in = 4.  ! trailing comment\n/\n"
            "&METEO\n z_wind_m(1) = 10.0, meteofile = 'sub/dir/m.dat' outputfile = \"o.rslt\"\n"
            " p_a_pa = 1.0D5\n/\n"
            "&LAKE_PARAMS depth_w_lk = 2.0E+01, sediments_on = .false. /\n",
        )
        raw = read_namelist(path)
        self.assertEqual(raw["meteo"]["meteofile"], "sub/dir/m.dat")
        self.assertEqual(raw["meteo"]["p_a_pa"], 1.0e5)
        self.assertIs(raw["lake_params"]["sediments_on"], False)
        cfg = load_namelist(path)
        self.assertEqual(cfg.del_time, 3600.0)
        self.assertEqual(cfg.time_step_number, 2)
        self.assertEqual(cfg.depth, 20.0)
        self.assertEqual(cfg.extincoef, 1.0)  # missing group: CLI default
        self.assertEqual(cfg.meteofile, os.path.join(self.tmp.name, "sub/dir/m.dat"))
        self.assertEqual(cfg.outputfile, os.path.join(self.tmp.name, "o.rslt"))

    def test_namelist_errors(self):
        bad_var = self.write("v.nml", "&LAKE_PARAMS\n depth_w_lk_typo = 5.0\n/\n")
        with self.assertRaises(NamelistError):
            read_namelist(bad_var)
        bad_val = self.write("w.nml", "&LAKE_PARAMS\n depth_w_lk = -1.0\n/\n")
        with self.assertRaisesRegex(NamelistError, "depth_w_lk"):
            load_namelist(bad_val)

    def test_meteo(self):
        path = self.write("m.dat", "1\t17.0\t-0.1\t5.7\t3.8\t0.6\n\n2, 16.0, 0.5, 5.2, 4.3, 0.9\n")
        recs = read_meteo(path)
        self.assertEqual(recs, [Forcing(17.0, -0.1, 5.7, 3.8, 0.6), Forcing(16.0, 0.5, 5.2, 4.3, 0.9)])
        self.assertEqual(len(read_meteo(path, max_records=1)), 1)
        bad = self.write("b.dat", "1 17.0 -0.1 5.7\n")
        with self.assertRaisesRegex(ValueError, "line 1"):
            read_meteo(bad)

    def test_format(self):
        # gfortran G13.5e4 output of these values (see app/flake_cli.f90)
        expected = [
            (0.0, "  0.0000      "),
            (-0.0, " -0.0000      "),
            (4.0, "  4.0000      "),
            (0.5, " 0.50000      "),
            (-0.14174, " -.14174      "),
            (0.0050174, " 0.50174E-0002"),
            (-1.7891e-10, " -.17891E-0009"),
            (-126.43, " -126.43      "),
            (12345.5, "  12346.      "),
            (1.03125, "  1.0312      "),
            (0.999995, "  1.0000      "),
            (0.0999995, " 0.10000      "),
            (99999.5, " 0.10000E+0006"),
            (5e-324, " 0.49407E-0323"),
        ]
        for value, text in expected:
            with self.subTest(value=value):
                self.assertEqual(" " + format_g13_5e4(value), text)


if __name__ == "__main__":
    unittest.main()
