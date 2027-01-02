#!/usr/bin/env python3
"""Exercise the baked executable, including import-start ordering, inside CI images."""
import argparse
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


class NativeLauncher(unittest.TestCase):
    # Core the image under test is built on: the candidate is Hermes 1.1.2; the legacy negative control
    # is the released woow1 image (0.23.6).
    expected_version = "1.1.2"

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(prefix="paseo-launcher-")
        self.addCleanup(self.directory.cleanup)
        self.home = Path(self.directory.name)
        self.env = os.environ.copy()
        self.env.update(HOME=str(self.home), HERMES_HOME=str(self.home),
                        HERMES_DISABLE_LAZY_INSTALLS="1", PYTHONDONTWRITEBYTECODE="1",
                        PYTHONPYCACHEPREFIX=str(self.home / "cache"))
        self.env.pop("PASEO_BOOTSTRAP_TEST_GUARD", None)

    def launch(self, *arguments, payload=None):
        return subprocess.run(["/opt/hermes/bin/hermes", *arguments], input=payload,
                              text=True, capture_output=True, env=self.env, timeout=90)

    def test_native_version_baseline(self):
        result = self.launch("--version")
        self.assertEqual(result.returncode, 0, "native version invocation failed")
        self.assertIn(self.expected_version, result.stdout + result.stderr)

    def test_dashboard_help_baseline(self):
        self.assertEqual(self.launch("dashboard", "--help").returncode, 0,
                         "dashboard baseline failed before the import observer")

    def test_module_arguments_and_stdio(self):
        result = self.launch("--run-module", "json.tool", "--sort-keys", "--compact",
                             payload='{"z":2,"a":1}\n')
        self.assertEqual(result.returncode, 0, "native module forwarding failed")
        self.assertEqual(result.stdout.strip(), '{"a":1,"z":2}', "module arguments/stdin/stdout changed")

    def test_pm_bootstrap_precedes_dashboard_import(self):
        path = self.home / "import-receipt.json"
        self.env.update(PASEO_BOOTSTRAP_TEST_GUARD="1", PASEO_BOOTSTRAP_TEST_RECEIPT=str(path))
        result = self.launch("dashboard", "--help")
        self.assertTrue(path.is_file(), "native import-start observer was not loaded")
        self.assertTrue(json.loads(path.read_text())["bootstrap_ready_before_dashboard_import"],
                        "Dashboard import began before native PM bootstrap finished")
        self.assertEqual(result.returncode, 0, "bootstrap-protected dashboard invocation failed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--legacy-negative-control", action="store_true")
    args = parser.parse_args()
    if args.legacy_negative_control:
        NativeLauncher.expected_version = "0.23.6"
    result = unittest.TextTestRunner(stream=io.StringIO()).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(NativeLauncher))
    failures = sorted(test.id().rsplit(".", 1)[-1] for test, _ in result.failures)
    errors = sorted(test.id().rsplit(".", 1)[-1] for test, _ in result.errors)
    expected = ["test_module_arguments_and_stdio", "test_pm_bootstrap_precedes_dashboard_import"]
    passed = (result.testsRun == 4 and not errors and failures == expected
              if args.legacy_negative_control else result.wasSuccessful() and result.testsRun == 4)
    print(json.dumps({"lane": "native-paseo-launcher", "legacy_negative_control": args.legacy_negative_control,
                      "tests": result.testsRun, "failures": failures, "errors": errors,
                      "expected_result_passed": passed}, sort_keys=True))
    raise SystemExit(0 if passed else 1)
