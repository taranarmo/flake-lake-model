"""The Python bindings must reproduce the ``flake`` CLI.

Each example namelist is run by the CLI (into a temporary directory) and by
``flake_lake.cli_compat.run_namelist``. The CLI prints 5 significant digits,
so every printed CLI value is checked against the full-precision Python value:
the Python value, or a value within 1e-9 (relative, absolute below 1) of it,
must print exactly as the CLI's value. With bit-identical results (expected:
the same Fortran code computes both) the files are byte-identical, which is
checked as well.

Environment:
  FLAKE_CLI       path of the flake executable (default: ``flake`` on PATH;
                  the tests are skipped if there is none)
  FLAKE_EXAMPLES  directory with the examples (default: ../../examples)
  FLAKE_LIB       path of libflake (see flake_lake._lib)
"""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import warnings

HERE = os.path.dirname(os.path.abspath(__file__))
try:  # an installed package (or PYTHONPATH) wins over the source tree
    import flake_lake  # noqa: F401
except ImportError:
    sys.path.insert(0, os.path.dirname(HERE))

from flake_lake.cli_compat import format_g13_5e4, run_namelist, write_rslt  # noqa: E402

EXAMPLES = ("Heiligensee80-96", "Mueggelsee80-96", "Stechlin94-98")
TOLERANCE = 1e-9


def _examples_dir():
    return os.environ.get("FLAKE_EXAMPLES") or os.path.join(HERE, "..", "..", "examples")


def _cli():
    path = os.environ.get("FLAKE_CLI")
    if path:
        if not os.path.exists(path):
            raise unittest.SkipTest("FLAKE_CLI=%s does not exist" % path)  # pragma: no cover
        return path
    return shutil.which("flake")


class chdir:
    """contextlib.chdir for Python < 3.11."""

    def __init__(self, path):
        self.path = path

    def __enter__(self):
        self.old = os.getcwd()
        os.chdir(self.path)

    def __exit__(self, *exc):
        os.chdir(self.old)


def matches(value, token):
    """True if ``value`` (or a value within TOLERANCE of it) prints as ``token``."""
    if format_g13_5e4(value).strip() == token:
        return True
    tol = TOLERANCE * max(1.0, abs(value))
    return any(format_g13_5e4(value + d).strip() == token for d in (-tol, tol))


class CliParityTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cli = _cli()
        if not cls.cli:
            raise unittest.SkipTest("flake CLI not found (set FLAKE_CLI)")
        cls.examples = os.path.abspath(_examples_dir())
        cls.tmp = tempfile.mkdtemp(prefix="flake-parity-")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def _compare(self, example):
        nml = os.path.join(self.examples, example, example + ".nml")
        work = os.path.join(self.tmp, example)
        os.makedirs(work)
        cli_out = os.path.join(work, "cli.rslt")
        py_out = os.path.join(work, "python.rslt")
        subprocess.run([self.cli, nml, cli_out], cwd=work, check=True,
                       stdout=subprocess.DEVNULL)
        with chdir(work), warnings.catch_warnings():
            warnings.simplefilter("error")  # the examples must not trigger CLI warnings
            run = run_namelist(nml)
        write_rslt(py_out, run.initial, run.results, run.config.extincoef,
                   run.config.save_interval_n)

        with open(cli_out) as fh:
            cli_lines = fh.read().splitlines()
        rows = run.rows()
        self.assertEqual(len(cli_lines), len(rows) + 2, "number of output rows")
        self.assertEqual(len(rows), run.config.time_step_number + 1)

        max_abs = 0.0
        tolerance_matches = 0
        for line, (step, values) in zip(cli_lines[2:], rows):
            tokens = line.split()
            self.assertEqual(int(tokens[0]), step)
            self.assertEqual(len(tokens) - 1, len(values))
            for col, (token, value) in enumerate(zip(tokens[1:], values)):
                if format_g13_5e4(value).strip() != token:
                    tolerance_matches += 1
                    self.assertTrue(
                        matches(value, token),
                        "%s step %d column %d: CLI %s, Python %r"
                        % (example, step, col + 1, token, value),
                    )
                max_abs = max(max_abs, abs(value - float(token.replace("E", "e"))))
        sys.stderr.write(
            "\n%s: %d rows, max |Python - printed CLI| = %.3g (CLI prints 5 digits), "
            "%d value(s) matched only within %g\n"
            % (example, len(rows), max_abs, tolerance_matches, TOLERANCE)
        )
        if tolerance_matches == 0:
            with open(py_out) as fh:
                self.assertEqual(fh.read().splitlines(), cli_lines)

    def test_heiligensee(self):
        self._compare("Heiligensee80-96")

    def test_mueggelsee(self):
        self._compare("Mueggelsee80-96")

    def test_stechlin(self):
        self._compare("Stechlin94-98")


if __name__ == "__main__":
    unittest.main()
